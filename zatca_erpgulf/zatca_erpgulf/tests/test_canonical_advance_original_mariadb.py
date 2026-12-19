"""Two real canonical generations and retained originals in NEW owned SQL only.

Source business ORM/masters and CA/HTTP replies are synthetic boundaries. The
actual builders, scoped financial gate, storage authentication and receipts run;
no site, installed rehearsal or authority endpoint is used.
"""

import copy
import inspect
from decimal import Decimal as D
import os

from lxml import etree
import pytest

from zatca_erpgulf.zatca_erpgulf import native_dispatch, create_xml_final_part, advance_deduction, zatca_runtime
from zatca_erpgulf.zatca_erpgulf.artifact_evidence import NS
from zatca_erpgulf.zatca_erpgulf.tests.test_canonical_runtime_mariadb import (
    case, canonical, boundary, materials, connections, isolated_server, tables,
)
from zatca_erpgulf.zatca_erpgulf.tests.test_legacy_publication_mariadb import NativeRecord
from zatca_erpgulf.zatca_erpgulf.tests.test_canonical_nonproduction_mariadb import (
    debug_file, legacy_counter_reads, compliance_runtime,
)
from zatca_erpgulf.zatca_erpgulf.template_vat_source import DeclaredVatError

pytestmark = pytest.mark.skipif(os.environ.get('ZATCA_RUN_ISOLATED_MARIADB') != '1', reason='Owned Unix SQL only')


def prepare_pair(c, monkeypatch, *, issue=True):
    c.source.is_advance_payment, c.source.is_return = 1, 0
    c.source.custom_zatca_advance_deduction_details = []
    if issue: assert c.run()['accepted']
    else: assert c.run()['status'] == 'PREPARED'
    original = c.runtime.get_doc(c.source.doctype, c.source.name)
    retained = native_dispatch.read_retained_invoice(c.source.doctype, c.source.name, runtime=c.runtime)
    assert etree.fromstring(retained.original_xml).find('cbc:InvoiceTypeCode', NS).text == '386'
    final = NativeRecord(**copy.deepcopy(original.as_dict()))
    final.name, final.is_advance_payment = 'FINAL-'+original.name, 0
    for field in ('custom_uuid', 'custom_zatca_icv', 'custom_zatca_issuing_unit', 'custom_zatca_full_response'):
        setattr(final, field, None)
    final.custom_zatca_status = 'Not Submitted'
    final.custom_zatca_advance_deduction_details = [NativeRecord(name='FINAL-ADVANCE', idx=1,
        doctype=advance_deduction.DETAIL_DOCTYPE, parent=final.name, parenttype=final.doctype,
        parentfield=advance_deduction.DETAIL_FIELD, advance_invoice=original.name,
        allocated_taxable_amount=D(str(original.net_total))/2,
        allocated_tax_amount=D(str(original.total_taxes_and_charges))/2,
        allocated_total_amount=D(str(original.grand_total))/2)]
    with c.connection.cursor() as cursor:
        cursor.execute('INSERT INTO `tabSales Invoice` (name,docstatus,company) VALUES (%s,1,%s)', (final.name, final.company))
    c.connection.commit()
    get_doc = c.runtime.get_doc
    def saved(dt, name, **options):
        if dt == 'Sales Invoice' and name == final.name:
            suffix = ' FOR UPDATE NOWAIT' if options.get('for_update') else ''
            row = c.runtime.db.sql('SELECT * FROM `tabSales Invoice` WHERE name=%s'+suffix, (name,), as_dict=True)[0]
            record = NativeRecord(**(final.as_dict() | row))
            def check_permission(operation):
                assert c.runtime.has_permission('Sales Invoice', operation, doc=record, user=c.runtime.session.user)
            record.check_permission = check_permission
            return record
        return get_doc(dt, name, **options)
    monkeypatch.setattr(c.runtime, 'get_doc', saved)
    for module in (create_xml_final_part, zatca_runtime):
        monkeypatch.setattr(module, 'supports_advance_deduction_schema', lambda doc=None: True)
    monkeypatch.setattr(advance_deduction, 'get_direct_advance_prepaid_amount', lambda source, strict=False:
        sum(D(str(row.allocated_total_amount)) for row in source.custom_zatca_advance_deduction_details))
    return original, final, retained


def run_final(c, final):
    return getattr(c.module, c.fn)(final.name)


@pytest.mark.parametrize('case', [(0, owner, 'Live', b2c) for owner in ('company', 'device', 'linked')
    for b2c in (False, True)], indirect=True)
@pytest.mark.parametrize('canonical', [(financial, currency, major)
    for financial in ('invoice-template-15', 'item-template-mixed-rates', 'item-template-zero')
    for currency in ('SAR', 'USD') for major in (15, 16)], indirect=True)
def test_native_original_groups_and_clock_are_used_inside_final_preparation(canonical, monkeypatch):
    c = canonical
    advance, final, original = prepare_pair(c, monkeypatch)
    if advance.total_taxes_and_charges == 0:
        for item in advance.items:
            template = c.runtime.get_doc('Item Tax Template', item.item_tax_template)
            template.custom_zatca_tax_category, template.custom_exemption_reason_code = 'Exempted', 'VATEX-SA-29'
    assert run_final(c, final)['accepted']
    assert c.head() == '2' and len(c.requests) == 2
    current = native_dispatch.read_retained_invoice('Sales Invoice', final.name, runtime=c.runtime)
    root = etree.fromstring(current.original_xml)
    references = root.xpath('./cac:InvoiceLine[cac:DocumentReference]', namespaces=NS)
    old_root = etree.fromstring(original.original_xml)
    old_groups = old_root.xpath('./cac:TaxTotal/cac:TaxSubtotal/cac:TaxCategory', namespaces=NS)
    expected = {(row.find('cbc:ID', NS).text, row.find('cbc:Percent', NS).text) for row in old_groups}
    if advance.total_taxes_and_charges == 0:
        ordinary = root.xpath('./cac:InvoiceLine[not(cac:DocumentReference)]', namespaces=NS)
        assert {row.find('cac:Item/cac:ClassifiedTaxCategory/cbc:ID', NS).text for row in ordinary} == {'E'}
    assert {(row.find('cac:TaxTotal/cac:TaxSubtotal/cac:TaxCategory/cbc:ID', NS).text,
        row.find('cac:TaxTotal/cac:TaxSubtotal/cac:TaxCategory/cbc:Percent', NS).text) for row in references} == expected
    assert {row.find('cac:DocumentReference/cbc:IssueTime', NS).text for row in references} == {
        old_root.find('cbc:IssueTime', NS).text}
    assert {row.find('cac:DocumentReference/cbc:UUID', NS).text for row in references} == {original.invoice_uuid}
    assert native_dispatch.read_retained_invoice('Sales Invoice', advance.name, runtime=c.runtime).original_xml == original.original_xml
    c.b.request.assert_not_called()


@pytest.mark.parametrize('case', [(0, 'company', 'Batches', True)], indirect=True)
def test_status_or_qr_cannot_replace_the_native_accepted_receipt(canonical, monkeypatch):
    c = canonical
    advance, final, _ = prepare_pair(c, monkeypatch, issue=False)
    with c.connection.cursor() as cursor:
        cursor.execute('UPDATE `tabSales Invoice` SET custom_zatca_status=%s WHERE name=%s', ('REPORTED', advance.name))
    c.connection.commit()
    with pytest.raises(DeclaredVatError, match='advance invoice VAT groups'):
        run_final(c, final)
    assert c.head() == '1' and not c.requests
    assert native_dispatch.read_retained_invoice('Sales Invoice', final.name, runtime=c.runtime) is None


@pytest.mark.parametrize('case', [(0, 'company', 'Live', b2c) for b2c in (False, True)], indirect=True)
def test_current_timezone_cannot_reinterpret_the_retained_advance_clock(canonical, monkeypatch):
    from zatca_erpgulf.zatca_erpgulf import qr_timestamp
    c = canonical
    advance, final, original = prepare_pair(c, monkeypatch)
    monkeypatch.setattr(qr_timestamp, 'get_system_timezone', lambda: 'Asia/Riyadh')
    assert run_final(c, final)['accepted']
    root = etree.fromstring(c.requests[-1][2])
    prior = etree.fromstring(original.original_xml).find('cbc:IssueTime', NS).text
    refs = root.xpath('./cac:InvoiceLine[cac:DocumentReference]', namespaces=NS)
    assert root.find('cbc:IssueTime', NS).text != prior
    assert {row.find('cac:DocumentReference/cbc:IssueTime', NS).text for row in refs} == {prior}


@pytest.mark.parametrize('fault', ['source-money', 'source-clock', 'read-access'])
def test_invalid_original_binding_is_held_before_final_original_or_transport(canonical, monkeypatch, fault):
    c = canonical
    advance, final, _ = prepare_pair(c, monkeypatch)
    if fault == 'source-money': c.source.net_total += 1
    elif fault == 'source-clock': c.source.posting_time = '11:00:00'
    else:
        permission = c.runtime.has_permission
        c.runtime.has_permission = lambda dt, operation, *, doc, user, raise_exception=True: (
            False if dt == 'Sales Invoice' and operation == 'read' and doc.name == advance.name
            else permission(dt, operation, doc=doc, user=user, raise_exception=raise_exception))
    with pytest.raises(DeclaredVatError, match='advance invoice VAT groups'):
        run_final(c, final)
    assert c.head() == '1' and len(c.requests) == 1
    assert native_dispatch.read_retained_invoice('Sales Invoice', final.name, runtime=c.runtime) is None


@pytest.mark.parametrize('case', [(0, 'company', 'Live', b2c) for b2c in (False, True)], indirect=True)
@pytest.mark.parametrize('canonical', [('item-template-zero', currency, 16) for currency in ('SAR', 'USD')], indirect=True)
@pytest.mark.parametrize('fault', ['clock', 'uuid', 'exemption-text'])
def test_final_admission_requires_the_original_reference_metadata(canonical, monkeypatch, fault):
    c = canonical
    advance, final, original = prepare_pair(c, monkeypatch)
    append = create_xml_final_part._append_direct_advance_reference_lines
    child = create_xml_final_part._child_local
    def altered(invoice, source):
        append(invoice, source)
        line = next(row for row in create_xml_final_part._invoice_line_nodes(invoice)
            if create_xml_final_part._nested_child_text(row, 'DocumentReference', 'ID') == advance.name)
        reference = child(line, 'DocumentReference')
        if fault == 'clock': child(reference, 'IssueTime').text = '01:02:03Z'
        elif fault == 'uuid': child(reference, 'UUID').text = '40000000-0000-4000-8000-000000000099'
        else:
            category = child(child(child(line, 'TaxTotal'), 'TaxSubtotal'), 'TaxCategory')
            child(category, 'TaxExemptionReason').text = 'Changed current exemption description'
        return invoice
    monkeypatch.setattr(create_xml_final_part, '_append_direct_advance_reference_lines', altered)
    with pytest.raises(DeclaredVatError) as caught: run_final(c, final)
    assert caught.value.code == 'financial_xml_reconciliation'
    assert c.head() == '1' and len(c.requests) == 1
    assert native_dispatch.read_retained_invoice('Sales Invoice', final.name, runtime=c.runtime) is None
    assert native_dispatch.read_retained_invoice('Sales Invoice', advance.name, runtime=c.runtime).original_xml == original.original_xml


@pytest.mark.parametrize('case', [(0, 'company', 'Live', True)], indirect=True)
@pytest.mark.parametrize('canonical', [(financial, currency, major)
    for financial in ('item-template-mixed-rates', 'item-template-zero')
    for currency in ('SAR', 'USD') for major in (15, 16)], indirect=True)
@pytest.mark.parametrize('operation', ['debug', 'single', 'all'])
def test_nonproduction_uses_the_retained_original_without_issuing_a_final(
        canonical, monkeypatch, operation):
    from zatca_erpgulf.zatca_erpgulf import sign_invoice
    c = canonical
    advance, final, original = prepare_pair(c, monkeypatch)
    if advance.total_taxes_and_charges == 0:
        for item in advance.items:
            template = c.runtime.get_doc('Item Tax Template', item.item_tax_template)
            template.custom_zatca_tax_category, template.custom_exemption_reason_code = 'Exempted', 'VATEX-SA-29'
    before = c.runtime.get_doc('Sales Invoice', final.name).as_dict()
    if operation == 'debug':
        legacy_counter_reads(c, monkeypatch)
        module, files = debug_file(c, monkeypatch)
        result = inspect.unwrap(module.debug_call)(final.name)
        assert result['status'] == 'success', result
        roots = [etree.fromstring(files[0].content.encode())]
    else:
        compliance_runtime(c, monkeypatch)
        from zatca_erpgulf.zatca_erpgulf.issuing_attempt import IssuingAttempt
        reviews, review = [], IssuingAttempt.review
        def capture_review(scope, code):
            reviews.append(code)
            return review(scope, code)
        monkeypatch.setattr(IssuingAttempt, 'review', capture_review)
        method = sign_invoice.run_single_compliance_summary if operation == 'single' else sign_invoice.run_all_compliance_summary
        result = inspect.unwrap(method)(c.company.name, final.name)
        assert len(result['results']) == (1 if operation == 'single' else 6)
        assert all(row['status'] == 'PASS' for row in result['results']), reviews or result
        roots = [root for _url, _payload, root in c.compliance_requests]
    old_root = etree.fromstring(original.original_xml)
    categories = old_root.xpath('./cac:TaxTotal/cac:TaxSubtotal/cac:TaxCategory', namespaces=NS)
    expected = {(row.find('cbc:ID', NS).text, row.find('cbc:Percent', NS).text) for row in categories}
    for root in roots:
        references = root.xpath('./cac:InvoiceLine[cac:DocumentReference]', namespaces=NS)
        assert {(row.find('cac:TaxTotal/cac:TaxSubtotal/cac:TaxCategory/cbc:ID', NS).text,
            row.find('cac:TaxTotal/cac:TaxSubtotal/cac:TaxCategory/cbc:Percent', NS).text) for row in references} == expected
        assert {row.find('cac:DocumentReference/cbc:IssueTime', NS).text for row in references} == {old_root.find('cbc:IssueTime', NS).text}
        assert {row.find('cac:DocumentReference/cbc:UUID', NS).text for row in references} == {original.invoice_uuid}
    assert c.head() == '1' and len(c.requests) == 1
    assert c.runtime.get_doc('Sales Invoice', final.name).as_dict() == before
    # Compliance owns pending counter writes. Observe without ending its parent
    # transaction merely to open another custody reader.
    assert c.database.sql('SELECT COUNT(*) AS total FROM `tabZATCA Issuance` WHERE chain=%s',
        (c.identifier,), as_dict=True) == [{'total': 1}]
