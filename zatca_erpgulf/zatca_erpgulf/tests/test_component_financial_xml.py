"""Native component source through shared actual Sales/POS financial XML.

No installed lifecycle, complete signed SDK/scanner or authority acceptance.
Only raw role/classification inputs are supplied before native calculation.
"""

from decimal import Decimal as D
from lxml import etree
import pytest

from .test_calculation_precision import upstream16
from .test_field_rounding import framework
from .test_baseline_tax_compatibility import MODULES, input_snapshot
from .native_tax_component_fixture import component_case
from .native_tax_component_fixture import prepare_components
from .test_advance_financial_pipeline import environment
from .test_native_rounding_accounting import amount, vector
from .test_financial_xml_validation import validate
from zatca_erpgulf.zatca_erpgulf.financial_xml_validation import FinancialXMLValidationError
from zatca_erpgulf.zatca_erpgulf.component_financial_xml import render_component_section, REVIEW
from zatca_erpgulf.zatca_erpgulf.template_vat_source import DeclaredVatError
from zatca_erpgulf.zatca_erpgulf import historical_financial_xml
from zatca_erpgulf.zatca_erpgulf.artifact_evidence import NS
from zatca_erpgulf.ksa_compliance.qr_amounts import phase2_xml_amounts


@pytest.mark.parametrize('major', [15, 16])
@pytest.mark.parametrize('family', ['sales', 'pos'])
@pytest.mark.parametrize('currency', ['SAR', 'USD'])
@pytest.mark.parametrize('role', ['Charge', 'Allowance'])
@pytest.mark.parametrize('returned', [False, True])
@pytest.mark.parametrize('discount', ['none', 'net'])
@pytest.mark.parametrize('has_template', [False, True])
@pytest.mark.parametrize('kind,value,inclusive', [('Actual', 20, False),
    ('On Net Total', 2, False), ('On Net Total', 2, True)])
def test_native_declared_adjustments_keep_line_nets_vat_groups_and_source_due(
        monkeypatch, upstream16, major, family, currency, role, returned, discount, kind, value, inclusive, has_template):
    flt = framework(major, upstream16, monkeypatch, 'Commercial Rounding').flt
    doc, records, runtime = component_case(major, flt, classification=True, family=family,
        currency=currency, role=role, returned=returned, discount=discount, kind=kind, value=value,
        inclusive=inclusive, has_template=has_template)
    for module in MODULES:
        monkeypatch.setattr(module, 'frappe', runtime)
        monkeypatch.setattr(module, '_', str)
    before = input_snapshot((doc, records))
    content = historical_financial_xml.render_current_financial_xml(doc, runtime=runtime)
    validate(content, doc, records)
    root = etree.fromstring(content)
    direction = -1 if returned else 1
    net = sum((D(str(item.net_amount))*direction for item in doc.items), D(0))
    adjustment = abs(D(str(doc.taxes[0].tax_amount_after_discount_amount)))
    vat = D(str(doc.taxes[1].tax_amount_after_discount_amount))*direction
    def field(path): return D(root.find(path, NS).text)
    assert field('cac:LegalMonetaryTotal/cbc:LineExtensionAmount') == net
    assert field('cac:AllowanceCharge/cbc:Amount') == adjustment
    assert field('cac:LegalMonetaryTotal/cbc:TaxExclusiveAmount') == net+adjustment*(1 if role == 'Charge' else -1)
    assert field('cac:TaxTotal/cac:TaxSubtotal/cbc:TaxAmount') == vat
    assert field('cac:LegalMonetaryTotal/cbc:TaxInclusiveAmount') == abs(D(str(doc.grand_total)))
    assert field('cac:LegalMonetaryTotal/cbc:PayableAmount') == abs(D(str(doc.grand_total)))
    summary = next(row for row in root.findall('cac:TaxTotal', NS) if not row.findall('cac:TaxSubtotal', NS))
    assert D(summary.find('cbc:TaxAmount', NS).text) == abs(D(str(doc.taxes[1].base_tax_amount_after_discount_amount)))
    if kind == 'Actual' and discount == 'none':
        assert (field('cac:LegalMonetaryTotal/cbc:TaxExclusiveAmount'), vat,
            abs(D(str(doc.grand_total)))) == ((D(220), D(33), D(253)) if role == 'Charge' else (D(180), D(27), D(207)))
    qr = phase2_xml_amounts(root)
    assert D(qr.invoice_total) == abs(D(str(doc.grand_total))) and D(qr.vat_total) == vat
    assert content == historical_financial_xml.render_current_financial_xml(doc, runtime=runtime)
    assert input_snapshot((doc, records)) == before
    doc.save.assert_not_called(); doc.db_set.assert_not_called()


@pytest.mark.parametrize('fault', ['amount', 'direction', 'rate', 'category', 'drop', 'duplicate',
    'description', 'vat', 'accounting-vat', 'net', 'payable'])
def test_adjustment_or_total_tampering_is_held_even_if_another_sum_could_balance(
        monkeypatch, upstream16, fault):
    flt = framework(16, upstream16, monkeypatch, 'Commercial Rounding').flt
    doc, records, runtime = component_case(16, flt, classification=True)
    for module in MODULES: monkeypatch.setattr(module, 'frappe', runtime)
    content = historical_financial_xml.render_current_financial_xml(doc, runtime=runtime)
    root = etree.fromstring(content)
    node = root.find('cac:AllowanceCharge', NS)
    if fault == 'drop': root.remove(node)
    elif fault == 'duplicate': root.append(etree.fromstring(etree.tostring(node)))
    else:
        path, value = {
            'amount': ('cac:AllowanceCharge/cbc:Amount', '19.99'),
            'direction': ('cac:AllowanceCharge/cbc:ChargeIndicator', 'false'),
            'rate': ('cac:AllowanceCharge/cac:TaxCategory/cbc:Percent', '5'),
            'category': ('cac:AllowanceCharge/cac:TaxCategory/cbc:ID', 'Z'),
            'description': ('cac:AllowanceCharge/cbc:AllowanceChargeReason', 'REPLACED'),
            'vat': ('cac:TaxTotal/cac:TaxSubtotal/cbc:TaxAmount', '32.99'),
            'accounting-vat': ('cac:TaxTotal[2]/cbc:TaxAmount', '53'),
            'net': ('cac:LegalMonetaryTotal/cbc:TaxExclusiveAmount', '200'),
            'payable': ('cac:LegalMonetaryTotal/cbc:PayableAmount', '230'),
        }[fault]
        root.find(path, NS).text = value
    before = input_snapshot((doc, records))
    with pytest.raises(FinancialXMLValidationError): validate(etree.tostring(root), doc, records)
    assert input_snapshot((doc, records)) == before


@pytest.mark.parametrize('language', ['en', 'ar'])
@pytest.mark.parametrize('fault', ['missing-rate', 'wrong-account', 'native-vat', 'no-description', 'presentation'])
def test_invalid_component_source_reports_one_localized_outcome_before_appending_xml(
        monkeypatch, upstream16, language, fault):
    import csv
    from pathlib import Path
    import xml.etree.ElementTree as ET
    flt = framework(16, upstream16, monkeypatch, 'Commercial Rounding').flt
    doc, records, runtime = component_case(16, flt, classification=True)
    if fault == 'missing-rate': doc.taxes[0].custom_zatca_vat_rate = None
    elif fault == 'wrong-account': doc.taxes[0].custom_zatca_vat_account = 'PRIVATE-UNKNOWN'
    elif fault == 'native-vat': doc.taxes[1].tax_amount_after_discount_amount += .01
    elif fault == 'no-description': doc.taxes[0].description = ''
    else:
        records['Company', doc.company].custom_submit_line_item_discount_to_zatca = 1
        doc.taxes[0].included_in_print_rate = 1
    catalog = dict(csv.reader((Path(__file__).parents[2]/'translations/ar.csv').open()))
    expected = catalog[REVIEW] if language == 'ar' else REVIEW
    translate = lambda text: catalog.get(text, text) if language == 'ar' else text
    messages = []
    def throwing(message, *, exc=None, **options):
        messages.append(message)
        raise exc
    runtime.throw = throwing
    root = ET.Element('Invoice')
    with pytest.raises(DeclaredVatError):
        render_component_section(root, doc, section='complete', runtime=runtime, translate=translate)
    assert messages == [expected] and len(root) == 0
    runtime.log_error.assert_called_once()
    assert 'financial_tax_component' in runtime.log_error.call_args.kwargs['message']
    assert 'PRIVATE-UNKNOWN' not in runtime.log_error.call_args.kwargs['message']


@pytest.mark.parametrize('major', [15, 16])
@pytest.mark.parametrize('currency,fx', [('SAR', '1'), ('USD', '3.123456')])
@pytest.mark.parametrize('role', ['Charge', 'Allowance'])
@pytest.mark.parametrize('kind,value', [('Actual', 20), ('On Net Total', 2), ('On Item Quantity', 3)])
@pytest.mark.parametrize('discount', ['none', 'net'])
@pytest.mark.parametrize('returned', [False, True])
def test_fiscal_component_totals_match_actual_native_ar_tax_adjustment_income_and_ple(
        monkeypatch, upstream16, major, currency, fx, role, kind, value, discount, returned):
    flt = framework(major, upstream16, monkeypatch, 'Commercial Rounding').flt
    c = environment(monkeypatch, major, flt, currency=currency, rate=fx,
        party_currency=currency, calculation_options=dict(discount=discount, returned=returned,
            prepare_source=prepare_components(major=major, role=role, kind=kind, value=value, classification=True)))
    c.currencies['ADJUSTMENT'] = 'SAR'
    for row in c.doc.taxes: row.cost_center = 'COST'
    before = input_snapshot((c.doc, c.records))
    content = historical_financial_xml.render_current_financial_xml(c.doc, runtime=c.runtime)
    validate(content, c.doc, c.records)
    root = etree.fromstring(content)
    gl = []
    for method in ('make_customer_gl_entry', 'make_tax_gl_entries', 'make_item_gl_entries', 'make_precision_loss_gl_entry'):
        c.methods[method](c.doc, gl)
    c.methods['process_debit_credit_difference'](gl)
    c.doc.set_transaction_currency_and_rate_in_gl_map(gl)
    sign = -1 if returned else 1
    vat = next(row for row in root.findall('cac:TaxTotal', NS) if row.findall('cac:TaxSubtotal', NS))
    summary = next(row for row in root.findall('cac:TaxTotal', NS) if not row.findall('cac:TaxSubtotal', NS))
    assert vector(gl, 'TAX-ACCOUNT-0', '_in_transaction_currency')*sign == -D(vat.find('cbc:TaxAmount', NS).text)
    assert vector(gl, 'TAX-ACCOUNT-0')*sign == -D(summary.find('cbc:TaxAmount', NS).text)
    adjustment = D(root.find('cac:AllowanceCharge/cbc:Amount', NS).text)
    assert vector(gl, 'ADJUSTMENT', '_in_transaction_currency')*sign == adjustment*(1 if role == 'Allowance' else -1)
    assert vector(gl, 'AR', '_in_transaction_currency')*sign == D(root.find('cac:LegalMonetaryTotal/cbc:PayableAmount', NS).text)
    assert sum((amount(row.debit)-amount(row.credit) for row in gl), D(0)) == 0
    ple = c.methods['get_payment_ledger_entries'](gl)
    assert len(ple) == 1 and amount(ple[0].amount_in_account_currency) == amount(c.doc.grand_total)
    assert input_snapshot((c.doc, c.records)) == before


@pytest.mark.parametrize('major', [15, 16])
@pytest.mark.parametrize('family', ['sales', 'pos'])
@pytest.mark.parametrize('returned', [False, True])
@pytest.mark.parametrize('has_template', [False, True])
@pytest.mark.parametrize('category,reason,code', [('Zero Rated', 'VATEX-SA-32', 'Z'),
    ('Exempted', 'VATEX-SA-29', 'E'), ('Services outside scope of tax / Not subject to VAT', 'VATEX-SA-OOS', 'O')])
def test_zero_exempt_and_outside_scope_do_not_turn_a_negative_mixed_header_into_vat(
        monkeypatch, upstream16, major, family, returned, has_template, category, reason, code):
    flt = framework(major, upstream16, monkeypatch, 'Commercial Rounding').flt
    doc, records, runtime = component_case(major, flt, classification=True, role='Allowance',
        vat_rate=0, category=category, reason=reason, family=family, returned=returned, has_template=has_template)
    for module in MODULES: monkeypatch.setattr(module, 'frappe', runtime)
    before = input_snapshot((doc, records))
    content = historical_financial_xml.render_current_financial_xml(doc, runtime=runtime)
    validate(content, doc, records)
    root = etree.fromstring(content)
    group = root.find('cac:TaxTotal/cac:TaxSubtotal', NS)
    assert group.find('cac:TaxCategory/cbc:ID', NS).text == code
    assert group.find('cac:TaxCategory/cbc:TaxExemptionReasonCode', NS).text == reason
    assert group.find('cac:TaxCategory/cbc:TaxExemptionReason', NS).text
    assert D(group.find('cbc:TaxableAmount', NS).text) == 180
    qr = phase2_xml_amounts(root)
    assert D(qr.invoice_total) == 180 and D(qr.vat_total) == 0
    assert D(str(doc.total_taxes_and_charges))*(-1 if returned else 1) == -20
    assert input_snapshot((doc, records)) == before


@pytest.mark.parametrize('has_template', [False, True])
@pytest.mark.parametrize('fault', [None, 'classification'])
def test_complete_component_preflight_uses_saved_vat_instead_of_the_first_fee_rate(
        monkeypatch, upstream16, has_template, fault):
    from zatca_erpgulf.zatca_erpgulf import tax_error
    from types import SimpleNamespace
    flt = framework(16, upstream16, monkeypatch, 'Commercial Rounding').flt
    doc, records, runtime = component_case(16, flt, classification=True,
        has_template=has_template, kind='On Net Total', value=2)
    company = records['Company', doc.company]
    company.custom_phase_1_or_2 = 'Phase-2'
    company.custom_zatca_invoice_enabled = 1
    company.custom_enforce_zatca_tax_table_validation = 1
    company.custom_enforce_zatca_tax_category_rate_validation = 1
    runtime.local = SimpleNamespace(lang='en')
    monkeypatch.setattr(tax_error, 'frappe', runtime)
    monkeypatch.setattr(tax_error, '_', str)
    if fault: doc.taxes[0].custom_zatca_vat_rate = None
    def throwing(message, *, exc=None, **options): raise exc
    runtime.throw = throwing
    for method in (lambda: tax_error._validate_tax_metadata_for_phase(doc, company, enforce_source_consistency=True),
            lambda: tax_error.validate_zatca_tax_category_and_exemption_reason(doc, company),
            lambda: tax_error.validate_zatca_tax_table(doc, company_doc=company),
            lambda: tax_error.validate_zatca_zero_rate_categories(doc, company)):
        if fault:
            with pytest.raises(DeclaredVatError, match='declared VAT'): method()
        else: method()
    doc.save.assert_not_called(); doc.db_set.assert_not_called()


@pytest.mark.parametrize('fault', ['initial-advance', 'wrong-exemption', 'missing-oos-text', 'foreign-account'])
def test_unqualified_component_modes_and_classifications_do_not_acquire_xml(
        monkeypatch, upstream16, fault):
    import xml.etree.ElementTree as ET
    flt = framework(16, upstream16, monkeypatch, 'Commercial Rounding').flt
    category, reason = ('Exempted', 'VATEX-SA-32') if fault == 'wrong-exemption' else (
        'Services outside scope of tax / Not subject to VAT', 'VATEX-SA-OOS')
    doc, records, runtime = component_case(16, flt, classification=True,
        vat_rate=0, category=category, reason=reason)
    if fault == 'initial-advance':
        doc.is_advance_payment = 1
        present = doc.meta.has_field
        doc.meta.has_field = lambda field: field == 'is_advance_payment' or present(field)
    elif fault == 'missing-oos-text': doc.custom_exemption_reason = None
    elif fault == 'foreign-account': records['Account', 'ADJUSTMENT'].company = 'OTHER'
    def throwing(message, *, exc=None, **options): raise exc
    runtime.throw = throwing
    root = ET.Element('Invoice')
    with pytest.raises(DeclaredVatError):
        render_component_section(root, doc, section='complete', runtime=runtime, translate=str)
    assert len(root) == 0


def test_absent_physical_declarations_do_not_consume_legacy_source_getters():
    from types import SimpleNamespace
    from zatca_erpgulf.ksa_compliance.component_financials import prepare_component_financials
    def forbidden(*args, **options): pytest.fail('Unused legacy getter/master')
    assert prepare_component_financials(SimpleNamespace(get=forbidden,
        taxes=[SimpleNamespace(get=forbidden)]), read_doc=forbidden) is None


def test_final_scope_gate_holds_initial_component_advances_even_for_a_custom_builder(monkeypatch, upstream16):
    from types import SimpleNamespace
    from unittest.mock import Mock
    from zatca_erpgulf.zatca_erpgulf import financial_xml_gate
    flt = framework(16, upstream16, monkeypatch, 'Commercial Rounding').flt
    doc, records, runtime = component_case(16, flt, classification=True)
    for module in MODULES: monkeypatch.setattr(module, 'frappe', runtime)
    content = historical_financial_xml.render_current_financial_xml(doc, runtime=runtime)
    doc.is_advance_payment = 1
    present = doc.meta.has_field
    doc.meta.has_field = lambda field: field == 'is_advance_payment' or present(field)
    def throwing(message, *, exc=None, **options): raise exc
    runtime.throw = throwing
    scope = SimpleNamespace(runtime=runtime, prepared_source=doc,
        company=records['Company', doc.company], require_runtime=Mock(), confirm_current=Mock(), translate=str)
    with pytest.raises(DeclaredVatError) as caught:
        financial_xml_gate._CANONICAL_REQUIRE_FINANCIAL_XML(content, scope)
    assert caught.value.code == 'financial_xml_reconciliation'
    assert 'financial_tax_component_advance_contract' in runtime.log_error.call_args.kwargs['message']
    runtime.log_error.assert_called_once()


@pytest.mark.parametrize('discount,apply_on,held', [('net', 'Net Total', False),
    ('none', 'Grand Total', False), ('grand', 'Grand Total', True)])
def test_cash_discount_flag_is_consumed_only_for_actual_grand_total_discount(
        monkeypatch, upstream16, discount, apply_on, held):
    from .test_native_financial_calculation import calculate
    from zatca_erpgulf.ksa_compliance.component_financials import ComponentFinancialError, prepare_component_financials
    flt = framework(16, upstream16, monkeypatch, 'Commercial Rounding').flt
    components = prepare_components(major=16, classification=True)
    def configure(doc, records, runtime, maps):
        bindings = components(doc, records, runtime, maps)
        doc.is_cash_or_non_trade_discount, doc.apply_discount_on = 1, apply_on
        return bindings
    doc, records, runtime = calculate(16, flt, discount=discount, has_template=False, prepare_source=configure)
    if held:
        with pytest.raises(ComponentFinancialError, match='^financial_tax_component_special_transaction$'):
            prepare_component_financials(doc, read_doc=runtime.get_doc)
    else:
        assert prepare_component_financials(doc, read_doc=runtime.get_doc).vat == D(30 if discount == 'net' else 33)


@pytest.mark.parametrize('major', [15, 16])
@pytest.mark.parametrize('family', ['sales', 'pos'])
@pytest.mark.parametrize('currency', ['SAR', 'USD'])
@pytest.mark.parametrize('has_template', [False, True])
@pytest.mark.parametrize('category,reason,code', [('Exempted', 'VATEX-SA-29', 'E'), ('Zero Rated', 'VATEX-SA-32', 'Z')])
def test_adjustment_has_its_separate_category_instead_of_inheriting_standard_item_vat(
        monkeypatch, upstream16, major, family, currency, has_template, category, reason, code):
    from .test_native_financial_calculation import calculate
    flt = framework(major, upstream16, monkeypatch, 'Commercial Rounding').flt
    components = prepare_components(major=major, classification=True)
    def configure(doc, records, runtime, maps):
        bindings = components(doc, records, runtime, maps)
        fee, vat = doc.taxes
        fee.custom_zatca_tax_category, fee.custom_zatca_vat_rate = category, 0
        fee.custom_exemption_reason_code = reason
        # Native VAT applies to the actual goods, not this explicitly untaxed
        # fee. Every amount below is still calculated by the original engine.
        vat.charge_type, vat.row_id = 'On Net Total', ''
        return bindings
    doc, records, runtime = calculate(major, flt, currency=currency, family=family,
        has_template=has_template, prepare_source=configure)
    for module in MODULES: monkeypatch.setattr(module, 'frappe', runtime)
    before = input_snapshot((doc, records))
    content = historical_financial_xml.render_current_financial_xml(doc, runtime=runtime)
    validate(content, doc, records)
    root = etree.fromstring(content)
    groups = {node.find('cac:TaxCategory/cbc:ID', NS).text: node
        for node in root.findall('cac:TaxTotal/cac:TaxSubtotal', NS)}
    assert set(groups) == {'S', code}
    assert D(groups['S'].find('cbc:TaxableAmount', NS).text) == 200
    assert D(groups['S'].find('cbc:TaxAmount', NS).text) == 30
    assert D(groups[code].find('cbc:TaxableAmount', NS).text) == 20
    assert D(groups[code].find('cbc:TaxAmount', NS).text) == 0
    assert root.find('cac:AllowanceCharge/cac:TaxCategory/cbc:ID', NS).text == code
    qr = phase2_xml_amounts(root)
    assert D(qr.invoice_total) == 250 and D(qr.vat_total) == 30
    assert input_snapshot((doc, records)) == before


@pytest.mark.parametrize('major', [15, 16])
@pytest.mark.parametrize('role', ['Charge', 'Allowance'])
def test_outside_scope_allowance_rule_does_not_become_a_blanket_charge_prohibition(
        monkeypatch, upstream16, major, role):
    from .test_native_financial_calculation import calculate
    import xml.etree.ElementTree as ET
    flt = framework(major, upstream16, monkeypatch, 'Commercial Rounding').flt
    components = prepare_components(major=major, classification=True, role=role, vat_rate=0,
        category='Exempted', reason='VATEX-SA-29')
    def configure(doc, records, runtime, maps):
        bindings = components(doc, records, runtime, maps)
        template = records['Item Tax Template', doc.items[0].item_tax_template]
        template.custom_zatca_tax_category = 'Services outside scope of tax / Not subject to VAT'
        template.custom_exemption_reason_code = 'VATEX-SA-OOS'
        return bindings
    doc, records, runtime = calculate(major, flt, rates=(0, 0), has_template=True, prepare_source=configure)
    for module in MODULES: monkeypatch.setattr(module, 'frappe', runtime)
    def throwing(message, *, exc=None, **options): raise exc
    runtime.throw = throwing
    if role == 'Allowance':
        root = ET.Element('Invoice')
        with pytest.raises(DeclaredVatError) as caught:
            render_component_section(root, doc, section='complete', runtime=runtime, translate=str)
        assert caught.value.code == 'financial_tax_component_outside_scope_allowance'
        assert len(root) == 0
    else:
        content = historical_financial_xml.render_current_financial_xml(doc, runtime=runtime)
        validate(content, doc, records)
