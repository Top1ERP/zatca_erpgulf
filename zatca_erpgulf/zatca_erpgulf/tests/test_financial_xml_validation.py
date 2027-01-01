"""Final generated money is checked against source; old oracle stays unchanged."""

import copy
from decimal import localcontext
import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock
import xml.etree.ElementTree as ET

from lxml import etree
import pytest

from zatca_erpgulf.zatca_erpgulf import financial_xml_validation as gate, historical_financial_xml
from zatca_erpgulf.zatca_erpgulf.artifact_evidence import NS
from zatca_erpgulf.zatca_erpgulf.pos_financial_xml import PosFinancialError
from zatca_erpgulf.zatca_erpgulf.tests.test_baseline_tax_compatibility import CASES, MODULES, fixture_data, input_snapshot
from zatca_erpgulf.zatca_erpgulf.tests.test_nonproduction_isolation import fail
from zatca_erpgulf.zatca_erpgulf.tests.test_pos_vat_accounts import model, PATTERNS


def prepare(monkeypatch, *, scenario='invoice-template-15', family='sales', major=16, currency='SAR', discount=False):
    doc, records, _mode = fixture_data(scenario, major, currency, discount)
    doc.doctype = 'POS Invoice' if family == 'pos' else 'Sales Invoice'
    doc.custom_zatca_nominal_invoice = int(family == 'nominal')
    def throwing(message, *args, exc=None, **options):
        raise exc if isinstance(exc, Exception) else ValueError(message)
    runtime = SimpleNamespace(get_doc=lambda dt, name: records[dt, name], get_installed_apps=lambda: [],
        log_error=Mock(), throw=throwing)
    for module in MODULES:
        monkeypatch.setattr(module, 'frappe', runtime)
        monkeypatch.setattr(module, '_', str)
    return doc, records, runtime


def validate(content, doc, records):
    return gate.validate_financial_xml(content, doc, company_currency='SAR',
        read_template=lambda dt, name: records[dt, name],
        read_advance=lambda name: records['Sales Invoice', name])


@pytest.fixture(scope='session')
def fiscal_report():
    rows = []
    yield rows
    Path('/tmp/zatca-axis3-final-financial-gate-240.json').write_text(json.dumps(dict(
        scope='Synthetic current financial fragments; old 240-case oracle untouched; no installed/SDK/authority approval.',
        cases=rows), indent=2) + '\n')


@pytest.mark.parametrize('scenario', CASES)
@pytest.mark.parametrize('family', ['sales', 'nominal', 'pos'])
@pytest.mark.parametrize('major', [15, 16])
@pytest.mark.parametrize('currency', ['SAR', 'USD'])
@pytest.mark.parametrize('discount', [False, True])
def test_current_240_fragments_receive_a_separate_source_admission_result(
        monkeypatch, fiscal_report, scenario, family, major, currency, discount):
    doc, records, runtime = prepare(monkeypatch, scenario=scenario, family=family, major=major,
        currency=currency, discount=discount)
    before = input_snapshot((doc, records))
    row = dict(scenario=scenario, family=family, major=major, currency=currency, discount=discount)
    if family == 'pos' and scenario in ('invoice-template-two-taxes', 'item-template-two-taxes',
            'zero-then-fifteen', 'fifteen-then-zero'):
        with pytest.raises(PosFinancialError):
            historical_financial_xml.render_current_financial_xml(doc, runtime=runtime)
        fiscal_report.append(dict(row, status='BUILDER_HELD'))
    else:
        content = historical_financial_xml.render_current_financial_xml(doc, runtime=runtime)
        if scenario in ('invoice-template-two-taxes', 'item-template-two-taxes', 'zero-then-fifteen', 'fifteen-then-zero'):
            with pytest.raises(gate.FinancialXMLValidationError) as caught:
                validate(content, doc, records)
            fiscal_report.append(dict(row, status='FINAL_GATE_HELD', issues=caught.value.issues))
        else:
            validate(content, doc, records)
            fiscal_report.append(dict(row, status='SOURCE_MATCHED'))
        assert content == historical_financial_xml.render_current_financial_xml(doc, runtime=runtime)
    assert input_snapshot((doc, records)) == before
    doc.save.assert_not_called(); doc.db_set.assert_not_called()


@pytest.mark.parametrize('path,value', [
    ('./cac:LegalMonetaryTotal/cbc:TaxInclusiveAmount', '230.01'),
    ('./cac:LegalMonetaryTotal/cbc:PayableAmount', '229.99'),
    ('./cac:InvoiceLine/cbc:LineExtensionAmount', '100.01'),
    ('./cac:InvoiceLine/cac:Price/cbc:PriceAmount', '99.99'),
    ('./cac:InvoiceLine/cbc:InvoicedQuantity', '2'),
    ('./cac:InvoiceLine/cac:Item/cac:ClassifiedTaxCategory/cbc:Percent', '0'),
    ('./cac:TaxTotal/cac:TaxSubtotal/cbc:TaxAmount', '29.99'),
    ('./cac:TaxTotal/cac:TaxSubtotal/cbc:TaxableAmount', '199.99'),
])
def test_actual_output_tampering_is_held_without_rewriting_source_or_xml(monkeypatch, path, value):
    doc, records, runtime = prepare(monkeypatch)
    content = historical_financial_xml.render_current_financial_xml(doc, runtime=runtime)
    root = etree.fromstring(content)
    root.find(path, NS).text = value
    changed = etree.tostring(root)
    before = input_snapshot((doc, records))
    with pytest.raises(gate.FinancialXMLValidationError):
        validate(changed, doc, records)
    assert changed == etree.tostring(root) and input_snapshot((doc, records)) == before


@pytest.mark.parametrize('major', [15, 16])
@pytest.mark.parametrize('family', ['sales', 'pos'])
@pytest.mark.parametrize('currency', ['SAR', 'USD'])
@pytest.mark.parametrize('fault', [None, 'amount', 'base', 'indicator', 'charge',
    'negative', 'currency', 'duplicate', 'missing', 'duplicate-amount', 'nan', 'scale'])
def test_price_discount_gate_checks_unit_price_without_reapplying_it_to_line_net(
        monkeypatch, major, family, currency, fault):
    doc, records, runtime = prepare(monkeypatch, major=major, family=family, currency=currency)
    original = historical_financial_xml.render_current_financial_xml(doc, runtime=runtime)
    root = etree.fromstring(original)
    price = root.find('cac:InvoiceLine/cac:Price', NS)
    node = etree.SubElement(price, '{'+NS['cac']+'}AllowanceCharge')
    def amount(tag, value):
        child = etree.SubElement(node, '{'+NS['cbc']+'}'+tag, currencyID=currency)
        child.text = value
        return child
    indicator = etree.SubElement(node, '{'+NS['cbc']+'}ChargeIndicator')
    indicator.text = 'false'
    discount = amount('Amount', '20.123456789012')
    gross = amount('BaseAmount', '120.123456789012')
    if fault == 'amount': discount.text = '20.123456789011'
    elif fault == 'base': gross.text = '120.123456789013'
    elif fault == 'indicator': indicator.text = 'yes'
    elif fault == 'charge': indicator.text = 'true'
    elif fault == 'negative': discount.text, gross.text = '-20', '80'
    elif fault == 'currency': gross.set('currencyID', 'EUR')
    elif fault == 'duplicate': price.append(copy.deepcopy(node))
    elif fault == 'missing': node.remove(discount)
    elif fault == 'duplicate-amount': node.append(copy.deepcopy(discount))
    elif fault == 'nan': discount.text = 'NaN'
    elif fault == 'scale': discount.text = '20.1234567890123'
    candidate = etree.tostring(root)
    before = input_snapshot((doc, records))
    if fault:
        with pytest.raises(gate.FinancialXMLValidationError):
            validate(candidate, doc, records)
    else:
        validate(candidate, doc, records)
    assert candidate == etree.tostring(root) and input_snapshot((doc, records)) == before
    assert original == historical_financial_xml.render_current_financial_xml(doc, runtime=runtime)
    doc.save.assert_not_called(); doc.db_set.assert_not_called()


@pytest.mark.parametrize('base_quantity', ['1', '2'])
@pytest.mark.parametrize('gross', [None, '120.123456789012'])
def test_price_discount_gate_keeps_optional_gross_and_base_quantity_semantics(
        monkeypatch, base_quantity, gross):
    from decimal import Decimal
    doc, records, runtime = prepare(monkeypatch)
    content = historical_financial_xml.render_current_financial_xml(doc, runtime=runtime)
    root = etree.fromstring(content)
    price = root.find('cac:InvoiceLine/cac:Price', NS)
    unit_price = Decimal(100)*Decimal(base_quantity)
    price.find('cbc:PriceAmount', NS).text = str(unit_price)
    base = etree.SubElement(price, '{'+NS['cbc']+'}BaseQuantity', unitCode=str(doc.items[0].uom))
    base.text = base_quantity
    node = etree.SubElement(price, '{'+NS['cac']+'}AllowanceCharge')
    etree.SubElement(node, '{'+NS['cbc']+'}ChargeIndicator').text = 'false'
    etree.SubElement(node, '{'+NS['cbc']+'}Amount', currencyID=doc.currency).text = '20.123456789012'
    if gross is not None:
        etree.SubElement(node, '{'+NS['cbc']+'}BaseAmount', currencyID=doc.currency).text = str(
            Decimal(gross)+unit_price-100)
    candidate = etree.tostring(root)
    before = input_snapshot((doc, records))
    validate(candidate, doc, records)
    assert candidate == etree.tostring(root) and input_snapshot((doc, records)) == before


def test_missing_source_money_and_false_currency_are_not_repaired(monkeypatch):
    doc, records, runtime = prepare(monkeypatch)
    content = historical_financial_xml.render_current_financial_xml(doc, runtime=runtime)
    for field in ('net_amount', 'base_net_amount'):
        setattr(doc.items[0], field, None)
    with pytest.raises(gate.FinancialXMLValidationError, match='financial_source_number'):
        validate(content, doc, records)
    with pytest.raises(gate.FinancialXMLValidationError, match='financial_company_currency'):
        gate.validate_financial_xml(content, doc, company_currency='USD', read_template=runtime.get_doc)


def test_full_decimal_comparison_does_not_depend_on_process_precision(monkeypatch):
    doc, records, runtime = prepare(monkeypatch, scenario='item-template-mixed-rates', currency='USD', discount=True)
    content = historical_financial_xml.render_current_financial_xml(doc, runtime=runtime)
    with localcontext() as context:
        context.prec = 3
        validate(content, doc, records)


@pytest.mark.parametrize('fault', ['duplicate', 'currency', 'doctype', 'missing', 'entity'])
def test_ambiguous_or_external_xml_never_gets_financial_admission(monkeypatch, fault):
    doc, records, runtime = prepare(monkeypatch)
    content = historical_financial_xml.render_current_financial_xml(doc, runtime=runtime)
    root = etree.fromstring(content)
    if fault == 'duplicate': root.append(copy.deepcopy(root.find('cac:LegalMonetaryTotal', NS)))
    elif fault == 'currency': root.find('cac:TaxTotal/cbc:TaxAmount', NS).set('currencyID', 'USD')
    elif fault == 'missing': root.remove(root.find('cac:LegalMonetaryTotal', NS))
    content = etree.tostring(root)
    if fault in ('doctype', 'entity'): content = b'<!DOCTYPE Invoice [<!ENTITY x SYSTEM "file:///blocked.invalid">]>' + content
    with pytest.raises(gate.FinancialXMLValidationError):
        validate(content, doc, records)


@pytest.mark.parametrize('pattern', PATTERNS)
@pytest.mark.parametrize('major', [15, 16])
@pytest.mark.parametrize('currency', ['SAR', 'USD'])
@pytest.mark.parametrize('discount', [False, True])
@pytest.mark.parametrize('returned', [False, True])
@pytest.mark.parametrize('inclusive', [False, True])
@pytest.mark.parametrize('quantity', [1, 3])
@pytest.mark.parametrize('family', ['sales', 'nominal', 'pos'])
@pytest.mark.parametrize('show_discount', [False, True])
def test_declared_multiple_accounts_and_duplicate_item_codes_match_actual_financial_output(
        monkeypatch, pattern, major, currency, discount, returned, inclusive, quantity, family, show_discount):
    doc, records = model(major, currency, pattern=pattern, discount=discount, returned=returned,
        inclusive=inclusive, quantity=quantity)
    doc.doctype = 'POS Invoice' if family == 'pos' else 'Sales Invoice'
    doc.custom_zatca_nominal_invoice = int(family == 'nominal')
    records['Company', doc.company].custom_submit_line_item_discount_to_zatca = int(show_discount)
    runtime = SimpleNamespace(get_doc=lambda dt, name: records[dt, name], get_installed_apps=lambda: [],
        log_error=Mock(), throw=fail)
    for module in MODULES:
        monkeypatch.setattr(module, 'frappe', runtime)
        monkeypatch.setattr(module, '_', str)
    before = input_snapshot((doc, records))
    content = historical_financial_xml.render_current_financial_xml(doc, runtime=runtime)
    validate(content, doc, records)
    assert input_snapshot((doc, records)) == before


@pytest.mark.parametrize('returned', [False, True])
@pytest.mark.parametrize('fault', [None, 'allocation-split', 'nonzero-reference', 'wrong-reference', 'duplicate-source', 'source-sign', 'reference-quantity', 'reference-rate'])
def test_actual_386_reference_builder_keeps_allocations_separate_from_invoice_line_money(
        monkeypatch, returned, fault):
    from zatca_erpgulf.zatca_erpgulf import create_xml_final_part as lines
    from zatca_erpgulf.zatca_erpgulf.tests.test_nonproduction_isolation import Document
    doc, records, runtime = prepare(monkeypatch)
    if returned:
        doc.is_return = 1
        for item in doc.items:
            for field in ('qty', 'net_amount', 'base_net_amount', 'amount', 'base_amount'):
                setattr(item, field, -getattr(item, field))
        for tax in doc.taxes:
            for field in ('tax_amount', 'base_tax_amount', 'tax_amount_after_discount_amount', 'base_tax_amount_after_discount_amount'):
                setattr(tax, field, -getattr(tax, field))
        for field in ('net_total', 'base_net_total', 'total_taxes_and_charges', 'base_total_taxes_and_charges', 'grand_total', 'base_grand_total', 'rounded_total'):
            setattr(doc, field, -getattr(doc, field))
    root = etree.fromstring(historical_financial_xml.render_current_financial_xml(doc, runtime=runtime))
    sign = -1 if returned else 1
    doc.custom_zatca_advance_deduction_details = [Document(advance_invoice=name,
        allocated_taxable_amount=100 * sign, allocated_tax_amount=15 * sign,
        allocated_total_amount=115 * sign) for name in ('ADV-A', 'ADV-B')]
    doc.customer = 'SYNTHETIC-CUSTOMER'
    advances = {}
    for name in ('ADV-A', 'ADV-B'):
        original, _, _ = prepare(monkeypatch)
        original.name, original.docstatus, original.is_advance_payment = name, 1, 1
        original.customer = doc.customer
        original.posting_date, original.posting_time = '2026-10-01', '09:05:42'
        original.custom_uuid = '40000000-0000-4000-8000-000000000001'
        advances[name] = records['Sales Invoice', name] = original
    for module in MODULES:
        monkeypatch.setattr(module, 'frappe', runtime)
    # Actual reference appender with a declared framework/schema boundary.
    literal = ET.fromstring(etree.tostring(root))
    literal.set('xmlns:cac', NS['cac'])
    literal.set('xmlns:cbc', NS['cbc'])
    monkeypatch.setattr(lines, 'supports_advance_deduction_schema', lambda source: True)
    monkeypatch.setattr(lines, 'is_advance_payment_invoice', lambda source: source.name in advances)
    get_doc = runtime.get_doc
    runtime.get_doc = lambda dt, name: advances[name] if dt == 'Sales Invoice' else get_doc(dt, name)
    lines._append_direct_advance_reference_lines(literal, doc)
    root = etree.fromstring(ET.tostring(literal))
    totals = root.find('cac:LegalMonetaryTotal', NS)
    etree.SubElement(totals, '{' + NS['cbc'] + '}PrepaidAmount', currencyID='SAR').text = '230.00'
    totals.find('cbc:PayableAmount', NS).text = '0.00'
    if fault == 'allocation-split':
        ref = root.findall('cac:InvoiceLine', NS)[-1]
        ref.find('cac:TaxTotal/cac:TaxSubtotal/cbc:TaxableAmount', NS).text = '105.00'
        ref.find('cac:TaxTotal/cac:TaxSubtotal/cbc:TaxAmount', NS).text = '10.00'
    elif fault == 'nonzero-reference':
        root.findall('cac:InvoiceLine', NS)[-1].find('cbc:LineExtensionAmount', NS).text = '1.00'
    elif fault == 'wrong-reference':
        root.findall('cac:InvoiceLine', NS)[-1].find('cac:DocumentReference/cbc:ID', NS).text = 'OTHER'
    elif fault == 'duplicate-source':
        doc.custom_zatca_advance_deduction_details.append(copy.deepcopy(doc.custom_zatca_advance_deduction_details[0]))
    elif fault == 'source-sign':
        for field in ('allocated_total_amount', 'allocated_taxable_amount', 'allocated_tax_amount'):
            row = doc.custom_zatca_advance_deduction_details[0]
            setattr(row, field, -getattr(row, field))
    elif fault == 'reference-quantity':
        root.findall('cac:InvoiceLine', NS)[-1].find('cbc:InvoicedQuantity', NS).text = '1'
    elif fault == 'reference-rate':
        root.findall('cac:InvoiceLine', NS)[-1].find('cac:TaxTotal/cac:TaxSubtotal/cac:TaxCategory/cbc:Percent', NS).text = '0'
    content = etree.tostring(root)
    if fault:
        with pytest.raises(gate.FinancialXMLValidationError): validate(content, doc, records)
    else:
        validate(content, doc, records)


@pytest.mark.parametrize('native_disabled', [True, False])
@pytest.mark.parametrize('checkbox', [0, False, '0'])
def test_native_boolean_rounding_controls_and_zero_checkbox_values_keep_their_own_semantics(
        monkeypatch, native_disabled, checkbox):
    doc, records, runtime = prepare(monkeypatch)
    doc.is_return = doc.custom_zatca_nominal_invoice = checkbox
    doc.is_rounded_total_disabled = lambda: native_disabled
    content = historical_financial_xml.render_current_financial_xml(doc, runtime=runtime)
    validate(content, doc, records)


def test_row_rounded_source_cannot_silently_adopt_a_different_group_tax(monkeypatch):
    from zatca_erpgulf.zatca_erpgulf.tests.test_group_vat_rounding import model as rounding_model, CASES as rounding_cases
    doc, records = rounding_model(rounding_cases[1], 16, 'SAR', False, False)
    runtime = SimpleNamespace(get_doc=lambda dt, name: records[dt, name], get_installed_apps=lambda: [],
        log_error=Mock(), throw=fail)
    for module in MODULES:
        monkeypatch.setattr(module, 'frappe', runtime)
        monkeypatch.setattr(module, '_', str)
    # Actual source rows are internally row-rounded to zero; group-rounded XML
    # is one cent. The new gate must hold rather than modifying either source.
    doc.total_taxes_and_charges = doc.base_total_taxes_and_charges = 0
    doc.grand_total = doc.rounded_total = doc.net_total
    for row in doc.taxes:
        row.tax_amount = row.tax_amount_after_discount_amount = 0
        row.base_tax_amount = row.base_tax_amount_after_discount_amount = 0
    content = historical_financial_xml.render_current_financial_xml(doc, runtime=runtime)
    before = input_snapshot((doc, records))
    with pytest.raises(gate.FinancialXMLValidationError) as caught:
        validate(content, doc, records)
    assert any('financial_document_vat' in issue for issue in caught.value.issues)
    assert input_snapshot((doc, records)) == before


@pytest.mark.parametrize('fallback', ['category', 'reason'])
def test_invoice_category_and_reason_keep_their_independent_template_precedence(monkeypatch, fallback):
    doc, records, runtime = prepare(monkeypatch, scenario='invoice-template-zero', family='pos')
    template = records['Sales Taxes and Charges Template', doc.taxes_and_charges]
    if fallback == 'category':
        doc.custom_zatca_tax_category = None
        template.custom_exemption_reason_code = 'VATEX-SA-33'
    else:
        doc.custom_exemption_reason_code = None
    content = historical_financial_xml.render_current_financial_xml(doc, runtime=runtime)
    validate(content, doc, records)


def test_pos_profile_template_remains_the_fallback_when_invoice_tax_source_fields_are_blank(monkeypatch):
    doc, records, runtime = prepare(monkeypatch, scenario='invoice-template-zero', family='pos')
    doc.taxes_and_charges = doc.custom_zatca_tax_category = doc.custom_exemption_reason_code = None
    before = input_snapshot((doc, records))
    content = historical_financial_xml.render_current_financial_xml(doc, runtime=runtime)
    validate(content, doc, records)
    assert input_snapshot((doc, records)) == before


def test_changed_quantity_unit_cannot_be_hidden_by_matching_line_and_header_amounts(monkeypatch):
    doc, records, runtime = prepare(monkeypatch)
    root = etree.fromstring(historical_financial_xml.render_current_financial_xml(doc, runtime=runtime))
    root.find('cac:InvoiceLine/cbc:InvoicedQuantity', NS).set('unitCode', 'KG')
    with pytest.raises(gate.FinancialXMLValidationError, match='financial_line_unit'):
        validate(etree.tostring(root), doc, records)


@pytest.mark.parametrize('language', ['en', 'ar'])
@pytest.mark.parametrize('fault', ['vat', 'missing-nominal-valuation', 'components'])
def test_scoped_financial_failure_has_one_translated_display_and_english_diagnostic(monkeypatch, language, fault):
    import csv
    from zatca_erpgulf.zatca_erpgulf import financial_xml_gate as scoped
    from zatca_erpgulf.zatca_erpgulf.template_vat_source import DeclaredVatError
    doc, records, runtime = prepare(monkeypatch)
    content = historical_financial_xml.render_current_financial_xml(doc, runtime=runtime)
    if fault == 'vat':
        doc.total_taxes_and_charges += 1
        message, issue = scoped.REVIEW, 'financial_document_vat'
    elif fault == 'missing-nominal-valuation':
        doc.custom_zatca_nominal_invoice = 1
        doc.net_total = doc.base_net_total = 0
        message, issue = scoped.NOMINAL_REVIEW, 'financial_nominal_valuation_missing'
    else:
        assert fault == 'components'
        from zatca_erpgulf.ksa_compliance.tax_components import ROLE_FIELD
        setattr(doc.taxes[0], ROLE_FIELD, 'Charge')
        message, issue = scoped.COMPONENT_REVIEW, 'financial_tax_components'
    with (Path(__file__).resolve().parents[2] / 'translations/ar.csv').open() as stream:
        catalog = {row[0]: row[1] for row in csv.reader(stream) if len(row) > 1}
    translated = (lambda text: catalog.get(text, text)) if language == 'ar' else str
    def throwing(message, *, exc):
        raise exc
    runtime.throw = Mock(side_effect=throwing)
    scope = SimpleNamespace(runtime=runtime, translate=translated, prepared_source=doc,
        company=records['Company', doc.company], require_runtime=Mock(), confirm_current=Mock())
    with pytest.raises(DeclaredVatError) as caught:
        scoped._CANONICAL_REQUIRE_FINANCIAL_XML(content, scope)
    assert caught.value.code == 'financial_xml_reconciliation' and caught.value.diagnostic_logged
    runtime.throw.assert_called_once_with(translated(message), exc=caught.value)
    runtime.log_error.assert_called_once()
    assert issue in runtime.log_error.call_args.kwargs['message']
    assert str(caught.value).startswith(message)


@pytest.mark.parametrize('representation', [None, '', {}, '{}', ' { } '])
def test_v16_empty_default_distinguishes_empty_maps_from_real_item_overrides(monkeypatch, representation):
    doc, records, runtime = prepare(monkeypatch)
    content = historical_financial_xml.render_current_financial_xml(doc, runtime=runtime)
    for item in doc.items:
        item.item_tax_rate = representation
    before = input_snapshot((doc, records))
    validate(content, doc, records)
    assert input_snapshot((doc, records)) == before


@pytest.mark.parametrize('representation', ['{"TAX-ACCOUNT-0":0}', '{"x":0,"x":15}', '[]'])
def test_v16_empty_table_cannot_claim_a_default_over_nonempty_or_malformed_maps(monkeypatch, representation):
    doc, records, runtime = prepare(monkeypatch)
    content = historical_financial_xml.render_current_financial_xml(doc, runtime=runtime)
    doc.items[0].item_tax_rate = representation
    with pytest.raises(gate.FinancialXMLValidationError, match='financial_native_rate'):
        validate(content, doc, records)
