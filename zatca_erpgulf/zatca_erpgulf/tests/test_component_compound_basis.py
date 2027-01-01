"""Compound DOC bases against unchanged native15/16 controller bodies."""

from decimal import Decimal as D
import copy
import json
from types import SimpleNamespace
from lxml import etree
import pytest

from .test_calculation_precision import upstream16
from .test_field_rounding import framework
from .test_baseline_tax_compatibility import MODULES, input_snapshot
from .native_compound_component_fixture import compound_case, prepare_compound_components
from .test_financial_xml_validation import validate
from zatca_erpgulf.ksa_compliance.component_financials import ComponentFinancialError, prepare_component_financials
from zatca_erpgulf.ksa_compliance.component_compound_basis import (
    CompoundBasisError, compound_rate_accounts, compound_item_weights,
)
from zatca_erpgulf.ksa_compliance.account_tax_rates import index_item_account_rates
from zatca_erpgulf.ksa_compliance.qr_amounts import phase2_xml_amounts
from zatca_erpgulf.zatca_erpgulf import historical_financial_xml
from zatca_erpgulf.zatca_erpgulf.artifact_evidence import NS


@pytest.mark.parametrize('major', [15, 16])
@pytest.mark.parametrize('family', ['sales', 'pos'])
@pytest.mark.parametrize('currency', ['SAR', 'USD'])
@pytest.mark.parametrize('split_accounts', [False, True])
@pytest.mark.parametrize('base_kind', ['Actual', 'On Net Total', 'On Item Quantity'])
@pytest.mark.parametrize('kind', ['On Previous Row Amount', 'On Previous Row Total'])
@pytest.mark.parametrize('returned', [False, True])
@pytest.mark.parametrize('discount', ['none', 'net'])
@pytest.mark.parametrize('role', ['Charge', 'Allowance'])
def test_cent_exact_compound_dependencies_preserve_native_money_and_owned_vat(
        monkeypatch, upstream16, major, family, currency, split_accounts, base_kind, kind, returned, discount, role):
    flt = framework(major, upstream16, monkeypatch, 'Commercial Rounding').flt
    doc, records, runtime = compound_case(major, flt, family=family, currency=currency,
        split_accounts=split_accounts, base_kind=base_kind, kind=kind, returned=returned,
        discount=discount, role=role, compound_rate=20)
    for module in MODULES:
        monkeypatch.setattr(module, 'frappe', runtime)
        monkeypatch.setattr(module, '_', str)
    sign = -1 if returned else 1
    vat = sum((D(str(row.tax_amount_after_discount_amount))*sign for row in doc.taxes[2:]), D(0))
    for enabled in (0, 1):
        records['Company', doc.company].custom_submit_line_item_discount_to_zatca = enabled
        snapshot = input_snapshot((doc, records))
        prepared = prepare_component_financials(doc, read_doc=runtime.get_doc)
        content = historical_financial_xml.render_current_financial_xml(doc, runtime=runtime)
        validate(content, doc, records)
        root = etree.fromstring(content)
        qr = phase2_xml_amounts(root)
        assert D(qr.vat_total) == vat == prepared.vat
        assert D(qr.invoice_total) == D(str(doc.grand_total))*sign
        grouped = {}
        for row in root.findall('cac:AllowanceCharge', NS):
            name = row.find('cbc:AllowanceChargeReason', NS).text
            grouped[name] = grouped.get(name, D(0))+D(row.find('cbc:Amount', NS).text)
        for row in doc.taxes[:2]:
            assert grouped[row.description] == abs(D(str(row.tax_amount_after_discount_amount)))
        assert input_snapshot((doc, records)) == snapshot
        doc.save.assert_not_called(); doc.db_set.assert_not_called()


@pytest.mark.parametrize('major', [15, 16])
@pytest.mark.parametrize('kind', ['On Previous Row Amount', 'On Previous Row Total'])
@pytest.mark.parametrize('fault,code', [
    ('fraction', 'financial_tax_component_compound_precision'),
    ('self', 'financial_tax_component_compound_reference'),
    ('future', 'financial_tax_component_compound_reference'),
    ('bool', 'financial_tax_component_compound_reference'),
    ('unknown', 'financial_tax_component_compound_basis'),
    ('budget', 'financial_tax_component_compound_budget'),
])
def test_unproved_dependency_cannot_acquire_a_rounding_or_reference_fallback(
        monkeypatch, upstream16, major, kind, fault, code):
    flt = framework(major, upstream16, monkeypatch, 'Commercial Rounding').flt
    doc, records, runtime = compound_case(major, flt, kind=kind,
        compound_rate=.123 if fault == 'fraction' else 50)
    if fault in ('self', 'future', 'bool'):
        doc.taxes[1].row_id = {'self': '2', 'future': '3', 'bool': True}[fault]
    if fault == 'unknown':
        doc.taxes[0].charge_type = 'Custom base'
    if fault == 'budget':
        # Exercise the pure dependency observer independently of the earlier
        # whole-document cumulative/total checks which would also reject this.
        doc.taxes[0].tax_amount_after_discount_amount += .01
    snapshot = input_snapshot((doc, records))
    from zatca_erpgulf.ksa_compliance.component_financials import money, number
    lines = [SimpleNamespace(item=item, net=D(str(item.net_amount)), qty=D(str(item.qty))) for item in doc.items]
    with pytest.raises(CompoundBasisError, match='^'+code+'$'):
        compound_rate_accounts(doc, ['COMPOUND-ROW'])
        native = index_item_account_rates(doc, signed_accounts={'ADJUSTMENT', 'COMPOUND'})
        compound_item_weights(doc, doc.taxes[1], lines, native, number=number, money=money, returned=False)
    assert input_snapshot((doc, records)) == snapshot


@pytest.mark.parametrize('major', [15, 16])
@pytest.mark.parametrize('kind', ['On Previous Row Amount', 'On Previous Row Total'])
def test_quantity_dependency_uses_native_quantity_instead_of_one_document_net_ratio(
        monkeypatch, upstream16, major, kind):
    flt = framework(major, upstream16, monkeypatch, 'Commercial Rounding').flt
    def configure(doc, records, runtime, maps):
        doc.items[1].qty, doc.items[1].rate, doc.items[1].price_list_rate = 3, 100/3, 100/3
    doc, records, runtime = compound_case(major, flt, kind=kind, base_kind='On Item Quantity',
        compound_rate=20, configure=configure)
    prepared = prepare_component_financials(doc, read_doc=runtime.get_doc)
    values = [row.amount for row in prepared.adjustments if row.identity == 'COMPOUND-ROW']
    assert values == ([D('.60'), D('1.80')] if kind == 'On Previous Row Amount' else [D('20.60'), D('21.80')])


def test_compound_scope_is_bounded_and_inactive_without_targets():
    doc = {'taxes': [{'name': str(index), 'charge_type': 'On Net Total', 'account_head': str(index)} for index in range(65)]}
    assert compound_rate_accounts(doc, []) == set()
    with pytest.raises(CompoundBasisError, match='financial_tax_component_compound_complexity'):
        compound_rate_accounts(doc, ['64'])


@pytest.mark.parametrize('kind,expected', [
    ('On Previous Row Amount', {'FIRST', 'THIRD'}),
    ('On Previous Row Total', {'FIRST', 'UNRELATED', 'THIRD'}),
])
def test_dependency_projection_distinguishes_one_amount_from_the_entire_prefix(kind, expected):
    doc = {'taxes': [
        {'name': '1', 'account_head': 'FIRST', 'charge_type': 'On Net Total'},
        {'name': '2', 'account_head': 'UNRELATED', 'charge_type': 'On Item Quantity'},
        {'name': '3', 'account_head': 'THIRD', 'charge_type': kind, 'row_id': '1' if kind.endswith('Amount') else '2'},
    ]}
    assert compound_rate_accounts(doc, ['3']) == expected


@pytest.mark.parametrize('major', [15, 16])
@pytest.mark.parametrize('kind,discount', [('On Previous Row Amount', 23.69), ('On Previous Row Total', 35.19)])
def test_exact_grand_total_compound_money_uses_original_and_current_dependency_windows(
        monkeypatch, upstream16, major, kind, discount):
    flt = framework(major, upstream16, monkeypatch, 'Commercial Rounding').flt
    def configure(doc, records, runtime, maps):
        doc.discount_amount = discount
        doc.taxes[2].rate = 15
    doc, records, runtime = compound_case(major, flt, kind=kind, compound_rate=50,
        rates=(15, 15), split_accounts=False, discount='grand', configure=configure)
    assert [D(str(item.net_amount)) for item in doc.items] == [D(90), D(90)]
    for module in MODULES:
        monkeypatch.setattr(module, 'frappe', runtime)
        monkeypatch.setattr(module, '_', str)
    for enabled in (0, 1):
        records['Company', doc.company].custom_submit_line_item_discount_to_zatca = enabled
        snapshot = input_snapshot((doc, records))
        content = historical_financial_xml.render_current_financial_xml(doc, runtime=runtime)
        validate(content, doc, records)
        assert input_snapshot((doc, records)) == snapshot


@pytest.mark.parametrize('major', [15, 16])
@pytest.mark.parametrize('kind', ['On Previous Row Amount', 'On Previous Row Total'])
def test_native_mixed_group_half_cent_vat_disagreement_remains_held(monkeypatch, upstream16, major, kind):
    flt = framework(major, upstream16, monkeypatch, 'Commercial Rounding').flt
    doc, records, runtime = compound_case(major, flt, kind=kind, base_kind='On Item Quantity',
        split_accounts=False, compound_rate=50)
    snapshot = input_snapshot((doc, records))
    with pytest.raises(ComponentFinancialError, match='financial_tax_component_allocation_reconciliation'):
        prepare_component_financials(doc, read_doc=runtime.get_doc)
    assert input_snapshot((doc, records)) == snapshot


@pytest.mark.parametrize('major', [15, 16])
@pytest.mark.parametrize('currency,fx', [('SAR', '1'), ('USD', '3.75')])
@pytest.mark.parametrize('kind', ['On Previous Row Amount', 'On Previous Row Total'])
@pytest.mark.parametrize('role', ['Charge', 'Allowance'])
def test_compound_xml_retains_native_gl_vat_charge_and_receivable_units(
        monkeypatch, upstream16, major, currency, fx, kind, role):
    from .test_advance_financial_pipeline import environment
    from .test_native_rounding_accounting import amount, vector
    flt = framework(major, upstream16, monkeypatch, 'Commercial Rounding').flt
    c = environment(monkeypatch, major, flt, currency=currency, rate=fx,
        party_currency=currency, template=True, calculation_options=dict(rates=(5, 15),
            prepare_source=prepare_compound_components(major=major, kind=kind, role=role, compound_rate=20)))
    for account in ('ADJUSTMENT', 'COMPOUND', 'TAX-ACCOUNT-1'):
        c.currencies[account] = 'SAR'
    for row in c.doc.taxes: row.cost_center = 'COST'
    snapshot = input_snapshot((c.doc, c.records))
    content = historical_financial_xml.render_current_financial_xml(c.doc, runtime=c.runtime)
    validate(content, c.doc, c.records)
    root = etree.fromstring(content)
    gl = []
    for method in ('make_customer_gl_entry', 'make_tax_gl_entries', 'make_item_gl_entries', 'make_precision_loss_gl_entry'):
        c.methods[method](c.doc, gl)
    c.methods['process_debit_credit_difference'](gl)
    c.doc.set_transaction_currency_and_rate_in_gl_map(gl)
    assert sum((amount(row.debit)-amount(row.credit) for row in gl), D(0)) == 0
    for tax in c.doc.taxes:
        assert -vector(gl, tax.account_head) == amount(tax.base_tax_amount_after_discount_amount)
        assert -vector(gl, tax.account_head, '_in_transaction_currency') == amount(tax.tax_amount_after_discount_amount)
    detailed = next(row for row in root.findall('cac:TaxTotal', NS) if row.findall('cac:TaxSubtotal', NS))
    summary = next(row for row in root.findall('cac:TaxTotal', NS) if not row.findall('cac:TaxSubtotal', NS))
    assert D(detailed.find('cbc:TaxAmount', NS).text) == -sum((
        vector(gl, row.account_head, '_in_transaction_currency') for row in c.doc.taxes[2:]), D(0))
    assert D(summary.find('cbc:TaxAmount', NS).text) == -sum((
        vector(gl, row.account_head) for row in c.doc.taxes[2:]), D(0))
    assert vector(gl, 'AR', '_in_transaction_currency') == D(root.find('cac:LegalMonetaryTotal/cbc:PayableAmount', NS).text)
    ple = c.methods['get_payment_ledger_entries'](gl)
    assert len(ple) == 1 and amount(ple[0].amount_in_account_currency) == amount(c.doc.grand_total)
    assert input_snapshot((c.doc, c.records)) == snapshot


@pytest.mark.parametrize('major', [15, 16])
@pytest.mark.parametrize('currency', ['SAR', 'USD'])
@pytest.mark.parametrize('kind', ['On Previous Row Amount', 'On Previous Row Total'])
@pytest.mark.parametrize('third_kind', ['On Previous Row Amount', 'On Previous Row Total'])
def test_nested_dependency_preserves_each_native_budget_without_a_net_ratio_shortcut(
        monkeypatch, upstream16, major, currency, kind, third_kind):
    flt = framework(major, upstream16, monkeypatch, 'Commercial Rounding').flt
    def configure(doc, records, runtime, maps):
        from .test_native_financial_calculation import NativeRecord
        third = copy.deepcopy(doc.taxes[1])
        third.name, third.idx, third.account_head = 'THIRD-ROW', 3, 'THIRD'
        third.charge_type, third.row_id, third.rate, third.description = third_kind, '2', 50, 'Third fee'
        for tax in doc.taxes[2:]: tax.idx, tax.row_id = tax.idx+1, '3'
        doc.taxes.insert(2, third)
        records['Sales Taxes and Charges Template', doc.taxes_and_charges].taxes = doc.taxes
        records['Account', 'THIRD'] = NativeRecord(company=doc.company,
            account_currency='SAR', account_type='Income Account', root_type='Income')
        for item in doc.items:
            rates = json.loads(item.item_tax_rate)
            rates['THIRD'] = 50
            item.item_tax_rate = json.dumps(rates)
            maps[item.item_tax_template] = rates
            records['Item Tax Template', item.item_tax_template].taxes.append(
                NativeRecord(tax_type='THIRD', tax_rate=50))
    doc, records, runtime = compound_case(major, flt, kind=kind, compound_rate=20,
        currency=currency, configure=configure)
    for module in MODULES:
        monkeypatch.setattr(module, 'frappe', runtime)
        monkeypatch.setattr(module, '_', str)
    snapshot = input_snapshot((doc, records))
    prepared = prepare_component_financials(doc, read_doc=runtime.get_doc)
    expected = (D('.20') if kind.endswith('Amount') else D('10.20')) if third_kind.endswith('Amount') else (
        D('51.20') if kind.endswith('Amount') else D('61.20'))
    assert [row.amount for row in prepared.adjustments if row.identity == 'THIRD-ROW'] == [expected, expected]
    validate(historical_financial_xml.render_current_financial_xml(doc, runtime=runtime), doc, records)
    assert input_snapshot((doc, records)) == snapshot


@pytest.mark.parametrize('flag,code', [
    ('included_in_print_rate', 'financial_tax_component_compound_inclusive'),
    ('is_tax_withholding_account', 'financial_tax_component_compound_basis'),
    ('dont_recompute_tax', 'financial_tax_component_compound_basis'),
])
def test_unqualified_inclusion_and_recalculation_modes_do_not_enter_the_compound_model(monkeypatch, upstream16, flag, code):
    from zatca_erpgulf.ksa_compliance.component_financials import money, number
    flt = framework(16, upstream16, monkeypatch, 'Commercial Rounding').flt
    doc, records, runtime = compound_case(16, flt)
    setattr(doc.taxes[0], flag, 1)
    snapshot = input_snapshot((doc, records))
    native = index_item_account_rates(doc, signed_accounts={'ADJUSTMENT', 'COMPOUND'})
    lines = [SimpleNamespace(item=item, net=D(str(item.net_amount)), qty=D(str(item.qty))) for item in doc.items]
    with pytest.raises(CompoundBasisError, match='^'+code+'$'):
        compound_item_weights(doc, doc.taxes[1], lines, native, number=number, money=money, returned=False)
    assert input_snapshot((doc, records)) == snapshot


def test_oversized_reference_is_rejected_before_numeric_conversion():
    doc = {'taxes': [{'name': '1', 'account_head': 'FIRST', 'charge_type': 'On Net Total'},
        {'name': '2', 'account_head': 'SECOND', 'charge_type': 'On Previous Row Amount', 'row_id': '9'*10000}]}
    with pytest.raises(CompoundBasisError, match='financial_tax_component_compound_reference'):
        compound_rate_accounts(doc, ['2'])
