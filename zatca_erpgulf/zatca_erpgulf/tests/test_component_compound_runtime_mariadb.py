"""Compound bases through original runtime entries and fixture-owned SQL."""

from decimal import Decimal as D
from lxml import etree
import pytest

from .test_calculation_precision import upstream16
from .test_field_rounding import framework
from .native_compound_component_fixture import compound_case
from .native_financial_runtime_fixture import bind_financial
from .test_canonical_runtime_mariadb import (
    canonical, case, boundary, materials, connections, isolated_server, tables,
)
from .test_component_financial_runtime_mariadb import MATRIX, exercise_component_runtime
from .test_financial_runtime_admission_mariadb import pytestmark
from zatca_erpgulf.zatca_erpgulf.artifact_evidence import NS
from zatca_erpgulf.ksa_compliance.qr_amounts import phase2_xml_amounts


@pytest.mark.parametrize(('case', 'canonical', 'operation'), MATRIX, indirect=['case', 'canonical'])
@pytest.mark.parametrize('kind', ['On Previous Row Amount', 'On Previous Row Total'])
@pytest.mark.parametrize('show_discount', [False, True])
@pytest.mark.parametrize('fault', [None, 'precision', 'reference', 'group-vat'])
def test_compound_native_money_and_unproved_dependencies_reach_every_entry(
        canonical, monkeypatch, upstream16, request, operation, kind, show_discount, fault):
    c = canonical
    major = request.node.callspec.params['canonical'][2]
    flt = framework(major, upstream16, monkeypatch, 'Commercial Rounding').flt
    doc, records, _ = compound_case(major, flt, kind=kind, currency=c.source.currency,
        family='pos' if c.source.doctype == 'POS Invoice' else 'sales',
        base_kind='On Item Quantity' if fault == 'group-vat' else 'On Net Total',
        split_accounts=fault != 'group-vat',
        compound_rate=.123 if fault == 'precision' else 50 if fault == 'group-vat' else 20)
    if fault == 'reference': doc.taxes[1].row_id = '2'
    c.company.custom_submit_line_item_discount_to_zatca = int(show_discount)
    bind_financial(c, monkeypatch, doc, records)
    vat = sum((D(str(row.tax_amount_after_discount_amount)) for row in doc.taxes[2:]), D(0))
    def assert_content(content):
        root = etree.fromstring(content)
        qr = phase2_xml_amounts(root)
        assert D(qr.vat_total) == vat and D(qr.invoice_total) == D(str(doc.grand_total))
        assert D(root.find('cac:LegalMonetaryTotal/cbc:LineExtensionAmount', NS).text) == D(str(doc.net_total))
        for node in root.findall('cac:InvoiceLine/cac:Price', NS):
            assert (node.find('cbc:BaseQuantity', NS) is not None) == show_discount
    exercise_component_runtime(c, monkeypatch, operation=operation, fault=fault, assert_content=assert_content)
