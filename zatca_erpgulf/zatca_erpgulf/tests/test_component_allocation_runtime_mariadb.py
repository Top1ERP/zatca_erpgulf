"""Allocated fiscal groups through actual entries, owned SQL and intercepted HTTP."""

from decimal import Decimal as D
from lxml import etree
import pytest

from .test_calculation_precision import upstream16
from .test_field_rounding import framework
from .native_component_allocation_fixture import allocated_case
from .native_financial_runtime_fixture import bind_financial
from .test_canonical_runtime_mariadb import (
    canonical, case, boundary, materials, connections, isolated_server, tables,
)
from .test_component_financial_runtime_mariadb import MATRIX, exercise_component_runtime
from .test_financial_runtime_admission_mariadb import pytestmark
from zatca_erpgulf.zatca_erpgulf.artifact_evidence import NS
from zatca_erpgulf.ksa_compliance.qr_amounts import phase2_xml_amounts


@pytest.mark.parametrize(('case', 'canonical', 'operation'), MATRIX, indirect=['case', 'canonical'])
@pytest.mark.parametrize('role', ['Charge', 'Allowance'])
@pytest.mark.parametrize('fault', [None, 'allocation-mode'])
@pytest.mark.parametrize('show_discount', [False, True])
@pytest.mark.parametrize('discount', ['none', 'net'])
def test_mixed_group_allocation_reaches_every_entry_and_invalid_mode_never_issues(
        canonical, monkeypatch, upstream16, request, operation, role, fault, show_discount, discount):
    c = canonical
    major = request.node.callspec.params['canonical'][2]
    flt = framework(major, upstream16, monkeypatch, 'Commercial Rounding').flt
    doc, records, _ = allocated_case(major, flt, has_template=True, split_accounts=True,
        role=role, discount=discount, currency=c.source.currency,
        family='pos' if c.source.doctype == 'POS Invoice' else 'sales')
    c.company.custom_submit_line_item_discount_to_zatca = int(show_discount)
    if fault: doc.taxes[0].custom_zatca_vat_allocation = 'PRIVATE-UNKNOWN'
    bind_financial(c, monkeypatch, doc, records)
    def assert_content(content):
        root = etree.fromstring(content)
        adjustments = root.findall('cac:AllowanceCharge', NS)
        assert [D(row.find('cbc:Amount', NS).text) for row in adjustments] == [10, 10]
        assert [D(row.find('cac:TaxCategory/cbc:Percent', NS).text) for row in adjustments] == [5, 15]
        assert len(root.findall('cac:TaxTotal/cac:TaxSubtotal', NS)) == 2
        qr = phase2_xml_amounts(root)
        expected = {'Charge': (22, 242), 'Allowance': (18, 198)} if discount == 'none' else {
            'Charge': (20, 220), 'Allowance': (16, 176)}
        assert (D(qr.vat_total), D(qr.invoice_total)) == expected[role]
        for node in root.findall('cac:InvoiceLine/cac:Price', NS):
            base = node.find('cbc:BaseQuantity', NS)
            assert (base is not None) == show_discount
            allowance = node.find('cac:AllowanceCharge', NS)
            assert (allowance is not None) == (show_discount and discount == 'net')
            if allowance is not None:
                assert D(allowance.find('cbc:Amount', NS).text) == 10
                assert D(allowance.find('cbc:BaseAmount', NS).text) == 100
    exercise_component_runtime(c, monkeypatch, operation=operation, fault=fault, assert_content=assert_content)
