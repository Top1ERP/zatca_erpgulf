"""Actual reference builders/final admission and custody with synthetic saved rows.

The already-submitted allocation/schema reader is an explicit seam. Source/VAT
reads, reference generation, admission, signing and custody execute normally;
HTTP and the CA remain intercepted. No real site/authority is contacted.
"""

import copy
from decimal import Decimal
import os
from unittest.mock import Mock

from lxml import etree
import pytest

from zatca_erpgulf.zatca_erpgulf import advance_deduction, create_xml_final_part, native_dispatch, zatca_runtime
from zatca_erpgulf.zatca_erpgulf.artifact_evidence import NS
from zatca_erpgulf.zatca_erpgulf.tests.test_canonical_runtime_mariadb import (
    case, canonical, boundary, materials, connections, isolated_server, tables,
)
from zatca_erpgulf.zatca_erpgulf.tests.test_legacy_publication_mariadb import NativeRecord

pytestmark = pytest.mark.skipif(os.environ.get('ZATCA_RUN_ISOLATED_MARIADB') != '1', reason='Owned Unix SQL only')


def attach(c, monkeypatch):
    saved = c.runtime.get_doc(c.source.doctype, c.source.name)
    advance = NativeRecord(**copy.deepcopy(saved.as_dict()))
    advance.name, advance.doctype, advance.docstatus = 'SYNTHETIC-ADVANCE', 'Sales Invoice', 1
    advance.is_advance_payment, advance.is_return = 1, 0
    advance.custom_zatca_status = 'PHASE-1 QR GENERATED'
    advance.custom_uuid = '40000000-0000-4000-8000-000000000001'
    advance.custom_zatca_advance_deduction_details = []
    names = {}
    for field in ('items', 'taxes', 'item_wise_tax_details'):
        for row in advance.get(field) or []:
            old = row.name; row.name = 'ADV-'+old; names[old] = row.name
            row.parent = advance.name
    for row in advance.get('item_wise_tax_details') or []:
        row.item_row, row.tax_row = names[row.item_row], names[row.tax_row]
    advance.save, advance.db_set = Mock(), Mock()
    c.source.is_advance_payment = 0
    net = Decimal(str(advance.net_total))/2
    tax = Decimal(str(advance.total_taxes_and_charges))/2
    c.source.custom_zatca_advance_deduction_details = [NativeRecord(name='SYNTHETIC-ALLOCATION', idx=1,
        doctype=advance_deduction.DETAIL_DOCTYPE, parent=c.source.name, parenttype=c.source.doctype,
        parentfield=advance_deduction.DETAIL_FIELD, advance_invoice=advance.name,
        allocated_taxable_amount=net, allocated_tax_amount=tax, allocated_total_amount=net+tax)]
    read = c.runtime.get_doc
    monkeypatch.setattr(c.runtime, 'get_doc', lambda dt, name=None, **kw:
        advance if dt == 'Sales Invoice' and name == advance.name else read(dt, name, **kw))
    for module in (create_xml_final_part, zatca_runtime):
        monkeypatch.setattr(module, 'supports_advance_deduction_schema', lambda doc=None: True)
    monkeypatch.setattr(advance_deduction, 'get_direct_advance_prepaid_amount',
        lambda source, strict=False: sum(Decimal(str(row.allocated_total_amount))
            for row in source.custom_zatca_advance_deduction_details))
    return advance


@pytest.mark.parametrize('case', [(0, owner, 'Live', b2c) for owner in ('company', 'device', 'linked')
    for b2c in (False, True)], indirect=True)
@pytest.mark.parametrize('canonical', [(financial, currency, major)
    for financial in ('invoice-template-15', 'item-template-mixed-rates')
    for currency in ('SAR', 'USD') for major in (15, 16)], indirect=True)
def test_source_bound_references_reach_exact_native_custody(canonical, monkeypatch):
    c = canonical; advance = attach(c, monkeypatch)
    assert c.run()['accepted']
    retained = native_dispatch.read_retained_invoice(c.source.doctype, c.source.name, runtime=c.runtime)
    assert retained.original_xml == c.requests[0][2] and c.head() == '1' and len(c.requests) == 1
    root = etree.fromstring(retained.original_xml)
    refs = root.xpath('./cac:InvoiceLine[cac:DocumentReference]', namespaces=NS)
    expected = {'15.00'} if c.source.total_taxes_and_charges == 30 else {'5.00', '15.00'}
    assert {node.find('cac:TaxTotal/cac:TaxSubtotal/cac:TaxCategory/cbc:Percent', NS).text for node in refs} == expected
    assert len(refs) == len(expected)
    assert {node.find('cac:DocumentReference/cbc:ID', NS).text for node in refs} == {advance.name}
    advance.save.assert_not_called(); advance.db_set.assert_not_called(); c.b.request.assert_not_called()


@pytest.mark.parametrize('case', [(0, 'company', 'Live', True)], indirect=True)
@pytest.mark.parametrize('canonical', [('invoice-template-15', currency, major)
    for currency in ('SAR', 'USD') for major in (15, 16)], indirect=True)
def test_saved_phase1_midnight_duration_is_valid_in_the_scoped_reference(canonical, monkeypatch):
    from datetime import timedelta
    c = canonical
    advance = attach(c, monkeypatch)
    advance.posting_time = timedelta(0)
    assert c.run()['accepted']
    retained = native_dispatch.read_retained_invoice('Sales Invoice', c.source.name, runtime=c.runtime)
    root = etree.fromstring(retained.original_xml)
    assert root.xpath('./cac:InvoiceLine/cac:DocumentReference/cbc:IssueTime/text()', namespaces=NS) == ['00:00:00']
    assert c.head() == '1' and len(c.requests) == 1


@pytest.mark.parametrize('case', [(0, owner, 'Live', True) for owner in ('company', 'device', 'linked')], indirect=True)
@pytest.mark.parametrize('canonical', [('item-template-mixed-rates', currency, major)
    for currency in ('SAR', 'USD') for major in (15, 16)], indirect=True)
@pytest.mark.parametrize('fault', ['allocation', 'forged-reference'])
def test_invalid_reference_is_held_before_original_counter_or_transport(canonical, monkeypatch, fault):
    from zatca_erpgulf.zatca_erpgulf.template_vat_source import DeclaredVatError
    c = canonical; attach(c, monkeypatch)
    if fault == 'allocation':
        row = c.source.custom_zatca_advance_deduction_details[0]
        row.allocated_taxable_amount, row.allocated_tax_amount = Decimal(105), Decimal(5)
    else:
        append = create_xml_final_part._append_direct_advance_reference_lines
        def forged(invoice, source):
            append(invoice, source)
            refs = [node for node in create_xml_final_part._invoice_line_nodes(invoice)
                if create_xml_final_part._nested_child_text(node, 'DocumentReference', 'ID') == 'SYNTHETIC-ADVANCE']
            assert len(refs) == 2
            subtotal = create_xml_final_part._child_local(create_xml_final_part._child_local(refs[0], 'TaxTotal'), 'TaxSubtotal')
            for field, value in (('TaxableAmount', '100.00'), ('TaxAmount', '10.00')):
                create_xml_final_part._child_local(subtotal, field).text = value
            create_xml_final_part._child_local(create_xml_final_part._child_local(subtotal, 'TaxCategory'), 'Percent').text = '10.00'
            create_xml_final_part._child_local(create_xml_final_part._child_local(
                create_xml_final_part._child_local(refs[0], 'Item'), 'ClassifiedTaxCategory'), 'Percent').text = '10.00'
            invoice.remove(refs[1])
            return invoice
        monkeypatch.setattr(create_xml_final_part, '_append_direct_advance_reference_lines', forged)
    before = c.runtime.get_doc(c.source.doctype, c.source.name).as_dict()
    with pytest.raises(DeclaredVatError) as caught: c.run()
    assert caught.value.code == ('advance_reference_source' if fault == 'allocation' else 'financial_xml_reconciliation')
    assert c.head() == '0' and not c.requests
    assert native_dispatch.read_retained_invoice(c.source.doctype, c.source.name, runtime=c.runtime) is None
    assert c.runtime.get_doc(c.source.doctype, c.source.name).as_dict() == before
    c.source.save.assert_not_called(); c.source.db_set.assert_not_called(); c.b.request.assert_not_called()
