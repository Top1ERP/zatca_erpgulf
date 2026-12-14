"""Nominal source valuation through actual builders and intercepted custody.

No installed posting/GL, real CA or authority is used. Retained originals and
mocked acceptance are not a fiscal verdict. No previous original is repaired.
"""

import os

from lxml import etree
import pytest

from zatca_erpgulf.zatca_erpgulf.artifact_evidence import NS
from zatca_erpgulf.zatca_erpgulf import native_dispatch, historical_financial_xml
from zatca_erpgulf.zatca_erpgulf.template_vat_source import DeclaredVatError
from zatca_erpgulf.zatca_erpgulf.tests.test_item_template_mode import ROUTES as ADAPTERS
from zatca_erpgulf.zatca_erpgulf.tests.test_canonical_runtime_mariadb import (
    ROUTES, canonical, case, boundary, materials, connections, isolated_server, tables,
    test_actual_collector_commit_and_fixed_worker_use_full_validators_and_real_builders as qualified_worker,
    test_actual_debug_after_issuance_preserves_native_custody_and_uses_same_financial_builders as qualified_debug,
)


pytestmark = pytest.mark.skipif(os.environ.get('ZATCA_RUN_ISOLATED_MARIADB') != '1', reason='Owned Unix SQL only')
MATRIX = [((route, owner, 'Live', b2c), (financial, currency, major))
    for route, owner in ROUTES if ADAPTERS[route][2] == 'Sales Invoice'
    for b2c in (False, True) if b2c or hasattr(ADAPTERS[route][0], 'clearance_api')
    for financial in ('invoice-template-15', 'item-template-mixed-rates')
    for currency in ('SAR', 'USD') for major in (15, 16)]


def retained_nominal(c):
    retained = native_dispatch.read_retained_invoice(c.source.doctype, c.source.name, runtime=c.runtime)
    root = etree.fromstring(retained.original_xml)
    assert root.find('cbc:InvoiceTypeCode', NS).get('name')[3] == '1'
    assert retained.icv == '1' and c.head() == '1' and len(c.requests) == 1
    assert retained.original_xml == c.requests[0][2]
    return retained, root


@pytest.mark.parametrize(('case', 'canonical'), MATRIX, indirect=True)
@pytest.mark.parametrize('is_pos', [False, True])
def test_source_valuation_is_preserved_in_every_sales_generator_and_owner(canonical, is_pos):
    c = canonical
    c.source.custom_zatca_nominal_invoice = 1
    c.source.is_pos = int(is_pos)
    before = c.runtime.get_doc(c.source.doctype, c.source.name)
    expected = historical_financial_xml.render_current_financial_xml(before, runtime=c.runtime)
    assert c.run()['accepted']
    retained, root = retained_nominal(c)
    assert historical_financial_xml.compare_financial_xml(retained.original_xml, expected).status in ('IDENTICAL', 'VALUE_EQUIVALENT')
    assert root.find('cac:LegalMonetaryTotal/cbc:TaxExclusiveAmount', NS).text == '200.00'
    assert root.find('cac:LegalMonetaryTotal/cbc:TaxInclusiveAmount', NS).text in ('230.00', '220.00')
    assert not root.xpath('./cac:AllowanceCharge[cac:TaxCategory/cbc:ID="O"]', namespaces=NS)
    # Accepted native issuance projects its existing identity/status fields;
    # every other source field, including all financial data, stays unchanged.
    projected = {'custom_uuid', 'custom_zatca_icv', 'custom_zatca_issuing_unit',
        'custom_zatca_status', 'custom_zatca_full_response'}
    after = c.runtime.get_doc(c.source.doctype, c.source.name).as_dict()
    assert {key: value for key, value in after.items() if key not in projected} == {
        key: value for key, value in before.as_dict().items() if key not in projected}
    c.source.save.assert_not_called(); c.source.db_set.assert_not_called(); c.b.request.assert_not_called()


@pytest.mark.parametrize('case', [(0, 'company', 'Live', True)], indirect=True)
@pytest.mark.parametrize('canonical', [('invoice-template-15', currency, major)
    for currency in ('SAR', 'USD') for major in (15, 16)], indirect=True)
def test_hundred_percent_discount_has_no_automatic_taxable_valuation_or_issuance(canonical):
    c = canonical
    c.source.custom_zatca_nominal_invoice = 1
    c.source.additional_discount_percentage = 100
    c.source.discount_amount, c.source.base_discount_amount = 200, 200 * c.source.conversion_rate
    for field in ('net_total', 'base_net_total', 'total_taxes_and_charges', 'base_total_taxes_and_charges',
            'grand_total', 'base_grand_total', 'rounded_total'):
        setattr(c.source, field, 0)
    for item in c.source.items:
        item.net_amount = item.base_net_amount = item.net_rate = item.base_net_rate = 0
        item.distributed_discount_amount = 100
    for tax in c.source.taxes:
        for field in ('tax_amount', 'base_tax_amount', 'tax_amount_after_discount_amount', 'base_tax_amount_after_discount_amount'):
            setattr(tax, field, 0)
    before = c.runtime.get_doc(c.source.doctype, c.source.name).as_dict()
    with pytest.raises(DeclaredVatError, match='saved taxable valuation') as caught:
        c.run()
    assert caught.value.code == 'financial_xml_reconciliation'
    assert c.head() == '0' and not c.requests
    assert native_dispatch.read_retained_invoice(c.source.doctype, c.source.name, runtime=c.runtime) is None
    assert c.runtime.get_doc(c.source.doctype, c.source.name).as_dict() == before
    c.source.save.assert_not_called(); c.source.db_set.assert_not_called(); c.b.request.assert_not_called()


@pytest.mark.parametrize('case', [(0, owner, 'Background', True) for owner in ('company', 'device', 'linked')], indirect=True)
@pytest.mark.parametrize('canonical', [('invoice-template-15', currency, 16) for currency in ('SAR', 'USD')], indirect=True)
@pytest.mark.parametrize('origin', ['manual', 'scheduled'])
@pytest.mark.parametrize('is_pos', [False, True])
def test_nominal_collectors_and_fixed_worker_keep_current_source_money(canonical, monkeypatch, origin, is_pos):
    canonical.source.custom_zatca_nominal_invoice = 1
    canonical.source.is_pos = int(is_pos)
    qualified_worker(canonical, monkeypatch, origin)
    retained_nominal(canonical)


@pytest.mark.parametrize('case', [(0, 'company', 'Live', b2c) for b2c in (False, True)], indirect=True)
@pytest.mark.parametrize('canonical', [('invoice-template-15', currency, major)
    for currency in ('SAR', 'USD') for major in (15, 16)], indirect=True)
def test_nominal_debug_matches_the_retained_finance_without_reissuing(canonical, monkeypatch):
    canonical.source.custom_zatca_nominal_invoice = 1
    qualified_debug(canonical, monkeypatch)
    retained_nominal(canonical)
