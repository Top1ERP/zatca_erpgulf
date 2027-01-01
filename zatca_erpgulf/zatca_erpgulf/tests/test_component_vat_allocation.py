"""Native mixed-rate components through current shared fiscal XML and QR."""

from decimal import Decimal as D
from lxml import etree
import pytest

from .test_calculation_precision import upstream16
from .test_field_rounding import framework
from .test_baseline_tax_compatibility import MODULES, input_snapshot
from .native_component_allocation_fixture import allocated_case
from .native_component_allocation_fixture import prepare_allocated_components
from .test_native_financial_calculation import calculate
from .test_financial_xml_validation import validate
from zatca_erpgulf.zatca_erpgulf import historical_financial_xml
from zatca_erpgulf.zatca_erpgulf.artifact_evidence import NS
from zatca_erpgulf.ksa_compliance.qr_amounts import phase2_xml_amounts


@pytest.mark.parametrize('major', [15, 16])
@pytest.mark.parametrize('family', ['sales', 'pos'])
@pytest.mark.parametrize('currency,fx', [('SAR', 1), ('USD', 3.123456)])
@pytest.mark.parametrize('has_template', [False, True])
@pytest.mark.parametrize('split_accounts', [False, True])
@pytest.mark.parametrize('role', ['Charge', 'Allowance'])
@pytest.mark.parametrize('returned', [False, True])
@pytest.mark.parametrize('discount', ['none', 'net'])
@pytest.mark.parametrize('kind,value', [('Actual', 20), ('On Net Total', 2), ('On Item Quantity', 3)])
def test_native_mixed_rates_receive_conserved_document_adjustments_in_their_actual_vat_groups(
        monkeypatch, upstream16, major, family, currency, fx, has_template, split_accounts, role, returned, discount, kind, value):
    flt = framework(major, upstream16, monkeypatch, 'Commercial Rounding').flt
    rates = (5, 15) if has_template else (15, 15)
    doc, records, runtime = allocated_case(major, flt, rates=rates, family=family, currency=currency, conversion_rate=fx,
        has_template=has_template, split_accounts=split_accounts, role=role, returned=returned,
        discount=discount, kind=kind, value=value)
    for module in MODULES:
        monkeypatch.setattr(module, 'frappe', runtime)
        monkeypatch.setattr(module, '_', str)
    before = input_snapshot((doc, records))
    content = historical_financial_xml.render_current_financial_xml(doc, runtime=runtime)
    validate(content, doc, records)
    root = etree.fromstring(content)
    adjustments = root.findall('cac:AllowanceCharge', NS)
    assert len(adjustments) == (2 if has_template else 1)
    amounts = [D(node.find('cbc:Amount', NS).text) for node in adjustments]
    assert sum(amounts) == abs(D(str(doc.taxes[0].tax_amount_after_discount_amount)))
    assert [D(node.find('cac:TaxCategory/cbc:Percent', NS).text) for node in adjustments] == ([5, 15] if has_template else [15])
    per_group = 10 if kind == 'Actual' else (D(2) if discount == 'none' else D('1.80')) if kind == 'On Net Total' else 3
    assert amounts == ([per_group, per_group] if has_template else [2*per_group])
    vat = sum(abs(D(str(row.tax_amount_after_discount_amount))) for row in doc.taxes[1:])
    qr = phase2_xml_amounts(root)
    assert D(qr.vat_total) == vat and D(qr.invoice_total) == abs(D(str(doc.grand_total)))
    if kind == 'Actual' and discount == 'none':
        expected = ((22, 242) if role == 'Charge' else (18, 198)) if has_template else (
            (33, 253) if role == 'Charge' else (27, 207))
        assert (vat, D(qr.invoice_total)) == expected
    assert input_snapshot((doc, records)) == before
    doc.save.assert_not_called(); doc.db_set.assert_not_called()


@pytest.mark.parametrize('major', [15, 16])
@pytest.mark.parametrize('role', ['Charge', 'Allowance'])
@pytest.mark.parametrize('row_round', [False, True])
@pytest.mark.parametrize('rounding', ['Commercial Rounding', "Banker's Rounding"])
def test_native_percent_half_cent_budget_keeps_recorded_money_under_both_rounding_policies(
        monkeypatch, upstream16, major, role, row_round, rounding):
    flt = framework(major, upstream16, monkeypatch, rounding).flt
    doc, records, runtime = allocated_case(major, flt, has_template=True, small=True,
        kind='On Net Total', value=50, role=role, row_round=row_round)
    for module in MODULES: monkeypatch.setattr(module, 'frappe', runtime)
    before = input_snapshot((doc, records))
    content = historical_financial_xml.render_current_financial_xml(doc, runtime=runtime)
    validate(content, doc, records)
    root = etree.fromstring(content)
    total = sum(D(row.find('cbc:Amount', NS).text) for row in root.findall('cac:AllowanceCharge', NS))
    assert total == abs(D(str(doc.taxes[0].tax_amount_after_discount_amount)))
    assert total == D('.04' if row_round else '.03')
    assert input_snapshot((doc, records)) == before


@pytest.mark.parametrize('major', [15, 16])
@pytest.mark.parametrize('kind,value,fee_rates,expected', [
    ('On Net Total', 2, (2, 4), (D(2), D(4))),
    ('On Item Quantity', 3, None, (D(3), D(9))),
])
def test_allocation_uses_actual_consumed_component_rates_or_quantity_instead_of_one_net_ratio(
        monkeypatch, upstream16, major, kind, value, fee_rates, expected):
    flt = framework(major, upstream16, monkeypatch, 'Commercial Rounding').flt
    raw = prepare_allocated_components(major=major, kind=kind, value=value, fee_rates=fee_rates)
    def configure(doc, records, runtime, maps):
        bindings = raw(doc, records, runtime, maps)
        if kind == 'On Item Quantity':
            doc.items[1].qty, doc.items[1].rate, doc.items[1].price_list_rate = 3, 100/3, 100/3
        return bindings
    doc, records, runtime = calculate(major, flt, rates=(5, 15), has_template=True, prepare_source=configure)
    for module in MODULES: monkeypatch.setattr(module, 'frappe', runtime)
    content = historical_financial_xml.render_current_financial_xml(doc, runtime=runtime)
    validate(content, doc, records)
    root = etree.fromstring(content)
    assert tuple(D(row.find('cbc:Amount', NS).text) for row in root.findall('cac:AllowanceCharge', NS)) == expected


@pytest.mark.parametrize('major', [15, 16])
def test_invoice_template_cannot_drop_another_active_native_vat_account(monkeypatch, upstream16, major):
    from zatca_erpgulf.ksa_compliance.component_financials import ComponentFinancialError, prepare_component_financials
    flt = framework(major, upstream16, monkeypatch, 'Commercial Rounding').flt
    raw = prepare_allocated_components(major=major, split_accounts=True)
    def configure(doc, records, runtime, maps):
        bindings = raw(doc, records, runtime, maps)
        doc.taxes[1].rate, doc.taxes[2].rate = 5, 15
        doc.items[1].custom_zatca_vat_account = 'TAX-ACCOUNT-1'
        return bindings
    doc, records, runtime = calculate(major, flt, has_template=False, prepare_source=configure)
    assert (D(str(doc.taxes[1].tax_amount_after_discount_amount)),
        D(str(doc.taxes[2].tax_amount_after_discount_amount))) == (11, 33)
    with pytest.raises(ComponentFinancialError, match='^financial_tax_component_line_rate$'):
        prepare_component_financials(doc, read_doc=runtime.get_doc)


def test_single_group_contract_does_not_activate_retained_per_item_override_fields(monkeypatch, upstream16):
    from .native_tax_component_fixture import component_case
    flt = framework(16, upstream16, monkeypatch, 'Commercial Rounding').flt
    doc, records, runtime = component_case(16, flt, classification=True)
    for module in MODULES: monkeypatch.setattr(module, 'frappe', runtime)
    original = historical_financial_xml.render_current_financial_xml(doc, runtime=runtime)
    for item in doc.items:
        item.custom_zatca_vat_account, item.custom_zatca_tax_category = 'INACTIVE', 'INACTIVE'
    assert historical_financial_xml.render_current_financial_xml(doc, runtime=runtime) == original


def test_tie_reconciliation_cannot_borrow_a_cent_from_a_worse_proportion():
    from zatca_erpgulf.ksa_compliance.component_allocation import ComponentAllocation, reconcile_allocation_ties
    from zatca_erpgulf.ksa_compliance.component_financials import DocumentAdjustment
    plan = ComponentAllocation((None, None), (D(1), D(2)), (D(0), D('.01')), D('.01'))
    rows = tuple(DocumentAdjustment('FEE', 'VAT', 'Charge', amount, 'Standard', 'S', D(15), None, 'Fee')
        for amount in plan.amounts)
    assert reconcile_allocation_ties([(0, plan)], rows,
        lambda candidate: candidate[0].amount == D('.01')) is None
    assert tuple(row.amount for row in rows) == (0, D('.01'))


@pytest.mark.parametrize('major', [15, 16])
@pytest.mark.parametrize('split_accounts', [False, True])
@pytest.mark.parametrize('currency,fx', [('SAR', 1), ('USD', 3.123456)])
def test_equal_remainder_cent_can_preserve_native_vat_without_changing_the_fee_or_tax(
        monkeypatch, upstream16, major, split_accounts, currency, fx):
    flt = framework(major, upstream16, monkeypatch, 'Commercial Rounding').flt
    doc, records, runtime = allocated_case(major, flt, has_template=True, small=True,
        split_accounts=split_accounts, currency=currency, conversion_rate=fx, value=.01)
    for module in MODULES: monkeypatch.setattr(module, 'frappe', runtime)
    before = input_snapshot((doc, records))
    content = historical_financial_xml.render_current_financial_xml(doc, runtime=runtime)
    validate(content, doc, records)
    root = etree.fromstring(content)
    amounts = [D(node.find('cbc:Amount', NS).text) for node in root.findall('cac:AllowanceCharge', NS)]
    assert amounts == [D('0'), D('.01')]
    qr = phase2_xml_amounts(root)
    assert D(qr.vat_total) == D('.01') and D(qr.invoice_total) == D('.08')
    assert abs(D(str(doc.taxes[0].tax_amount_after_discount_amount))) == D('.01')
    assert input_snapshot((doc, records)) == before


@pytest.mark.parametrize('major', [15, 16])
@pytest.mark.parametrize('split_accounts', [False, True])
def test_zero_net_actual_fee_retains_the_native_last_item_residual(monkeypatch, upstream16, major, split_accounts):
    flt = framework(major, upstream16, monkeypatch, 'Commercial Rounding').flt
    raw = prepare_allocated_components(major=major, split_accounts=split_accounts)
    def configure(doc, records, runtime, maps):
        bindings = raw(doc, records, runtime, maps)
        for item in doc.items: item.rate = item.price_list_rate = 0
        return bindings
    doc, records, runtime = calculate(major, flt, has_template=True, rates=(5, 15), prepare_source=configure)
    for module in MODULES: monkeypatch.setattr(module, 'frappe', runtime)
    assert doc.net_total == 0 and doc.grand_total == 23
    before = input_snapshot((doc, records))
    content = historical_financial_xml.render_current_financial_xml(doc, runtime=runtime)
    validate(content, doc, records)
    root = etree.fromstring(content)
    assert [D(row.find('cbc:Amount', NS).text) for row in root.findall('cac:AllowanceCharge', NS)] == [0, 20]
    assert input_snapshot((doc, records)) == before


@pytest.mark.parametrize('major', [15, 16])
@pytest.mark.parametrize('currency,fx', [('SAR', '1'), ('USD', '3.75')])
@pytest.mark.parametrize('split_accounts', [False, True])
@pytest.mark.parametrize('role', ['Charge', 'Allowance'])
def test_allocated_groups_retain_actual_native_gl_vat_and_ple_units(
        monkeypatch, upstream16, major, currency, fx, split_accounts, role):
    from .test_advance_financial_pipeline import environment
    from .test_native_rounding_accounting import amount, vector
    flt = framework(major, upstream16, monkeypatch, 'Commercial Rounding').flt
    c = environment(monkeypatch, major, flt, currency=currency, rate=fx,
        party_currency=currency, template=True, calculation_options=dict(rates=(5, 15),
            prepare_source=prepare_allocated_components(major=major, split_accounts=split_accounts, role=role)))
    c.currencies['ADJUSTMENT'] = c.currencies['TAX-ACCOUNT-1'] = 'SAR'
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
    base_vat = -sum((vector(gl, row.account_head) for row in c.doc.taxes[1:]), D(0))
    doc_vat = -sum((vector(gl, row.account_head, '_in_transaction_currency') for row in c.doc.taxes[1:]), D(0))
    detailed = next(row for row in root.findall('cac:TaxTotal', NS) if row.findall('cac:TaxSubtotal', NS))
    summary = next(row for row in root.findall('cac:TaxTotal', NS) if not row.findall('cac:TaxSubtotal', NS))
    assert D(detailed.find('cbc:TaxAmount', NS).text) == doc_vat
    assert D(summary.find('cbc:TaxAmount', NS).text) == base_vat
    if currency == 'USD' and split_accounts:
        assert base_vat == D('82.51' if role == 'Charge' else '67.51')
    assert vector(gl, 'AR', '_in_transaction_currency') == D(root.find('cac:LegalMonetaryTotal/cbc:PayableAmount', NS).text)
    assert sum((amount(row.debit)-amount(row.credit) for row in gl), D(0)) == 0
    ple = c.methods['get_payment_ledger_entries'](gl)
    assert len(ple) == 1 and amount(ple[0].amount_in_account_currency) == amount(c.doc.grand_total)
    assert input_snapshot((c.doc, c.records)) == before
