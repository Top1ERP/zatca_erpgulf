"""Actual fiscal source admission before committed issuance and transport.

Actual builders, signing, native SQL custody and intercepted replies execute.
Framework/master/CA inputs remain synthetic. Accepted below means acceptance
of a synthetic receipt, never authority validation or installed ERP accounting.
The original unguarded Sales outcomes are retained in the prior committed
qualification report; this suite now requires the common final gate to hold.
"""

from decimal import Decimal
import json
import os
from pathlib import Path
from unittest.mock import Mock

from lxml import etree
import pytest

from zatca_erpgulf.zatca_erpgulf import tax_error, native_dispatch, collection_intent, submission_intent_worker
from zatca_erpgulf.zatca_erpgulf.artifact_evidence import NS
from zatca_erpgulf.zatca_erpgulf.pos_financial_xml import PosFinancialError
from zatca_erpgulf.zatca_erpgulf.template_vat_source import DeclaredVatError
from zatca_erpgulf.zatca_erpgulf.tests.test_canonical_runtime_mariadb import (
    canonical, case, boundary, materials, connections, isolated_server, tables,
)
from zatca_erpgulf.zatca_erpgulf.tests.test_legacy_runtime_reuse_mariadb import collection_parent
from zatca_erpgulf.zatca_erpgulf.tests.test_calculation_precision import upstream16


@pytest.mark.parametrize(('case', 'canonical'), [
    ((route, 'company', 'Live', True), ('invoice-template-15', currency, major))
    for route in (0, 1) for currency in ('SAR', 'USD') for major in (15, 16)], indirect=True)
@pytest.mark.parametrize('role', ['VAT', 'Charge', 'Allowance'])
def test_declared_roles_cannot_turn_a_non_vat_component_into_legacy_vat(
        canonical, monkeypatch, upstream16, request, role):
    from .test_native_financial_calculation import calculate
    from .native_financial_runtime_fixture import bind_financial
    from .test_field_rounding import framework
    from zatca_erpgulf.ksa_compliance.tax_components import ROLE_FIELD
    c = canonical
    major = request.node.callspec.params['canonical'][2]
    flt = framework(major, upstream16, monkeypatch, 'Commercial Rounding').flt
    computed, records, _ = calculate(major, flt, currency=c.source.currency,
        family='pos' if c.source.doctype == 'POS Invoice' else 'sales', has_template=False)
    setattr(computed.taxes[0], ROLE_FIELD, role)
    bind_financial(c, monkeypatch, computed, records)
    if role == 'VAT':
        assert c.run()['accepted'] and c.head() == '1' and len(c.requests) == 1
    else:
        with pytest.raises(DeclaredVatError) as caught: c.run()
        expected = 'tax_components_vat_missing' if role == 'Charge' else 'tax_components_native_role'
        assert caught.value.code == 'financial_tax_components:'+expected
        assert caught.value.diagnostic_logged
        assert c.head() == '0' and not c.requests
        assert native_dispatch.read_retained_invoice(c.source.doctype, c.source.name, runtime=c.runtime) is None
    c.b.request.assert_not_called()
    c.source.save.assert_not_called(); c.source.db_set.assert_not_called()


pytestmark = pytest.mark.skipif(os.environ.get('ZATCA_RUN_ISOLATED_MARIADB') != '1',
    reason='Fixture-owned Unix SQL only')

FINANCIAL_CASES = ('invoice-template-15', 'invoice-template-two-taxes',
    'item-template-two-taxes', 'zero-then-fifteen', 'fifteen-then-zero')
MATRIX = [((route, 'company', 'Live', True), (financial, 'SAR', major))
    for route in (0, 1) for financial in FINANCIAL_CASES for major in (15, 16)]


@pytest.fixture(scope='session')
def admission_report():
    rows = []
    yield rows
    target = Path('/tmp/zatca-axis3-financial-runtime-admission.json')
    target.write_text(json.dumps(dict(
        scope='Actual application source with synthetic framework/CA/replies and private Unix SQL; no authority or installed ERP proof.',
        accepted_for_release=False, cases=rows), indent=2) + '\n')


@pytest.mark.parametrize(('case', 'canonical'), MATRIX, indirect=True)
def test_current_canonical_generation_admits_controls_and_holds_diagnosed_inputs(
        canonical, request, admission_report):
    c = canonical
    financial, _, major = request.node.callspec.params['canonical']
    held = financial != 'invoice-template-15'
    before = c.runtime.get_doc(c.source.doctype, c.source.name)
    original_amounts = (before.net_total, before.total_taxes_and_charges, before.grand_total)
    if held:
        with pytest.raises((DeclaredVatError, PosFinancialError, native_dispatch.NativeDispatchError)) as caught:
            c.run()
        assert c.head() == '0' and not c.requests
        assert native_dispatch.read_retained_invoice(c.source.doctype, c.source.name, runtime=c.runtime) is None
        admission_report.append(dict(doctype=c.source.doctype, financial=financial, major=major,
            result='HELD', code=caught.value.code))
    else:
        result = c.run()
        assert result['accepted'] and c.head() == '1' and len(c.requests) == 1
        retained = native_dispatch.read_retained_invoice(c.source.doctype, c.source.name, runtime=c.runtime)
        root = etree.fromstring(retained.original_xml)
        detailed = next(row for row in root.findall('cac:TaxTotal', NS) if row.findall('cac:TaxSubtotal', NS))
        vat = Decimal(detailed.find('cbc:TaxAmount', NS).text)
        gross = Decimal(root.find('cac:LegalMonetaryTotal/cbc:TaxInclusiveAmount', NS).text)
        assert vat == Decimal(str(before.total_taxes_and_charges))
        assert gross == Decimal(str(before.grand_total))
        zero_standard = root.xpath(".//cac:ClassifiedTaxCategory[cbc:ID='S']/cbc:Percent[text()='0.00']", namespaces=NS)
        assert not zero_standard
        admission_report.append(dict(doctype=c.source.doctype, financial=financial, major=major,
            result='SYNTHETIC_RECEIPT_ACCEPTED', icv=retained.icv,
            source_vat=str(before.total_taxes_and_charges), xml_vat=str(vat),
            source_gross=str(before.grand_total), xml_gross=str(gross),
            amount_mismatch=False, standard_zero=False))
    after = c.runtime.get_doc(c.source.doctype, c.source.name)
    assert (after.net_total, after.total_taxes_and_charges, after.grand_total) == original_amounts
    c.source.save.assert_not_called(); c.source.db_set.assert_not_called()
    c.b.request.assert_not_called()


@pytest.mark.parametrize(('case', 'canonical'), MATRIX, indirect=True)
@pytest.mark.parametrize('enabled', [True, False])
@pytest.mark.parametrize('entry', ['table', 'tax-metadata-sequence'])
def test_actual_tax_table_preflight_does_not_by_itself_prove_xml_reconciliation(
        canonical, monkeypatch, enabled, entry, request, admission_report):
    c = canonical
    financial, _, major = request.node.callspec.params['canonical']
    monkeypatch.setattr(tax_error, 'frappe', c.runtime)
    monkeypatch.setattr(tax_error, '_', str)
    c.company.custom_enforce_zatca_tax_table_validation = int(enabled)
    get_value = c.database.get_value
    def value(dt, name, fields, **options):
        if dt == 'Account':
            assert fields == ['account_type', 'root_type'] and options == {'as_dict': True}
            return dict(account_type='Tax', root_type='Liability')
        return get_value(dt, name, fields, **options)
    monkeypatch.setattr(c.database, 'get_value', value)
    monkeypatch.setattr(c.database, 'get_single_value', Mock(return_value=0), raising=False)
    exists = c.database.exists
    monkeypatch.setattr(c.database, 'exists', lambda dt, name:
        bool(c.runtime.get_doc(dt, name)) if dt == 'Sales Taxes and Charges Template' else exists(dt, name))
    def throwing(message, *args, exc=None, **options):
        raise exc if isinstance(exc, Exception) else c.runtime.ValidationError(message)
    c.runtime.throw = Mock(side_effect=throwing)
    doc = c.runtime.get_doc(c.source.doctype, c.source.name)
    # These are actual matching source/template/account rows. The validator
    # checks those relationships; it is not supposed to render financial XML.
    held = enabled and financial in ('zero-then-fifteen', 'fifteen-then-zero')
    def validate():
        if entry == 'table':
            return tax_error.validate_zatca_tax_table(doc, company_doc=c.company)
        return tax_error._validate_tax_metadata_for_phase(doc, c.company, enforce_source_consistency=True)
    if held:
        with pytest.raises(c.runtime.ValidationError, match='Tax amount mismatch'):
            validate()
    else:
        validate()
    assert c.head() == '0' and not c.requests
    admission_report.append(dict(doctype=c.source.doctype, financial=financial, major=major,
        table_validation_enabled=enabled, entry=entry,
        result='PREFLIGHT_HELD' if held else 'PREFLIGHT_RETURNED',
        proves_financial_xml_agreement=False))
    c.b.request.assert_not_called()


@pytest.mark.parametrize(('case', 'canonical'), MATRIX, indirect=True)
def test_actual_committed_worker_preserves_the_same_financial_admission_evidence(
        canonical, monkeypatch, request, admission_report):
    c = canonical
    financial, _, major = request.node.callspec.params['canonical']
    held = financial != 'invoice-template-15'
    c.runtime.flags = {}
    c.no_build = Mock(side_effect=AssertionError('Unused synthetic builder'))
    with collection_parent(c, monkeypatch):
        permission = c.runtime.has_permission
        c.runtime.has_permission = lambda dt, operation, *, doc, user, raise_exception=True: (
            dt == 'Customer' and operation == 'read'
            or permission(dt, operation, doc=doc, user=user, raise_exception=raise_exception))
        command = collection_intent.register_native_collection(
            c.runtime.get_doc(c.source.doctype, c.source.name), runtime=c.runtime, translate=str, intent='manual')
        c.database.commit()
        result = submission_intent_worker.run_submission_intent(command['request_id'],
            runtime=c.runtime, translate=str,
            build=lambda source: c.module._process_submitted_invoice(source, bypass_background_check=True))
        assert result['status'] == ('REVIEW' if held else 'COMPLETE'), result
        assert c.head() == ('0' if held else '1') and len(c.requests) == (0 if held else 1)
        admission_report.append(dict(doctype=c.source.doctype, financial=financial, major=major,
            result='WORKER_' + result['status'], proves_financial_xml_agreement=False))
        c.b.request.assert_not_called()


@pytest.mark.parametrize('case', [(n, 'company', 'Live', True) for n in (0, 1)], indirect=True)
@pytest.mark.parametrize('canonical', [('invoice-template-15', currency, major)
    for currency in ('SAR', 'USD') for major in (15, 16)], indirect=True)
@pytest.mark.parametrize('fault', ['line-price', 'price-gross', 'price-discount',
    'price-currency', 'price-duplicate', 'price-negative'])
def test_final_native_handoff_rechecks_finance_after_an_integrations_formatter_changes_it(canonical, monkeypatch, fault):
    c = canonical
    formatter = c.module.xml_structuring
    def altered(root):
        xml = formatter(root)
        tree = etree.fromstring(xml.encode())
        price = tree.find('cac:InvoiceLine/cac:Price', NS)
        if fault == 'line-price':
            price.find('cbc:PriceAmount', NS).text = '1.00'
        else:
            net = Decimal(price.find('cbc:PriceAmount', NS).text)
            adjustment = etree.SubElement(price, '{'+NS['cac']+'}AllowanceCharge')
            etree.SubElement(adjustment, '{'+NS['cbc']+'}ChargeIndicator').text = 'false'
            discount = etree.SubElement(adjustment, '{'+NS['cbc']+'}Amount', currencyID=c.source.currency)
            gross = etree.SubElement(adjustment, '{'+NS['cbc']+'}BaseAmount', currencyID=c.source.currency)
            discount.text, gross.text = '20', str(net+20)
            if fault == 'price-gross': gross.text = str(net+Decimal('20.01'))
            elif fault == 'price-discount': discount.text = '19.99'
            elif fault == 'price-currency': discount.set('currencyID', 'EUR')
            elif fault == 'price-duplicate': price.append(etree.fromstring(etree.tostring(adjustment)))
            elif fault == 'price-negative': discount.text, gross.text = '-20', str(net-20)
        return etree.tostring(tree).decode()
    monkeypatch.setattr(c.module, 'xml_structuring', altered)
    with pytest.raises(DeclaredVatError) as caught:
        c.run()
    assert caught.value.code == 'financial_xml_reconciliation'
    expected = {'line-price': 'financial_line_price_equation',
        'price-currency': 'financial_xml_currency'}.get(fault, 'financial_price_discount')
    assert expected in str(caught.value)
    assert c.head() == '0' and not c.requests
    assert native_dispatch.read_retained_invoice(c.source.doctype, c.source.name, runtime=c.runtime) is None
    c.b.request.assert_not_called()
    c.source.save.assert_not_called(); c.source.db_set.assert_not_called()


@pytest.mark.parametrize('case', [(1, 'company', 'Live', True)], indirect=True)
@pytest.mark.parametrize('canonical', [('invoice-template-zero', currency, major)
    for currency in ('SAR', 'USD') for major in (15, 16)], indirect=True)
def test_real_pos_generation_preserves_profile_tax_source_fallback_when_invoice_fields_are_blank(canonical):
    c = canonical
    c.source.taxes_and_charges = c.source.custom_zatca_tax_category = c.source.custom_exemption_reason_code = None
    assert c.run()['accepted'] and c.head() == '1' and len(c.requests) == 1
    retained = native_dispatch.read_retained_invoice(c.source.doctype, c.source.name, runtime=c.runtime)
    root = etree.fromstring(retained.original_xml)
    assert root.xpath('./cac:TaxTotal/cac:TaxSubtotal/cac:TaxCategory/cbc:ID/text()', namespaces=NS) == ['Z']
    assert root.xpath('./cac:TaxTotal/cac:TaxSubtotal/cac:TaxCategory/cbc:TaxExemptionReasonCode/text()', namespaces=NS) == ['VATEX-SA-32']
    assert c.source.taxes_and_charges is None and c.source.custom_zatca_tax_category is None
    c.b.request.assert_not_called()
