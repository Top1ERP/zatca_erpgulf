"""Original pinned native discount windows, not reconstructed matching totals.

A read-only wrapper snapshots the actual controller at the entry to its real
apply_discount_amount body. The body and all tax/price methods execute unchanged.
Only raw fixture inputs precede computation. No installed lifecycle or authority.
"""

from decimal import Decimal as D, ROUND_HALF_UP
from lxml import etree
import pytest

from .test_calculation_precision import upstream16
from .test_field_rounding import framework
from .test_baseline_tax_compatibility import MODULES, input_snapshot
from . import test_native_financial_calculation as calculator
from .native_component_allocation_fixture import prepare_allocated_components
from .test_financial_xml_validation import validate
from zatca_erpgulf.ksa_compliance.account_tax_rates import index_item_account_rates
from zatca_erpgulf.ksa_compliance.component_financials import (
    ComponentFinancialError, money, number, flag, prepare_component_financials,
)
from zatca_erpgulf.ksa_compliance.component_discount_source import ComponentDiscountError, observe_component_discount
from zatca_erpgulf.ksa_compliance.tax_components import observe_tax_components
from zatca_erpgulf.ksa_compliance.qr_amounts import phase2_xml_amounts
from zatca_erpgulf.zatca_erpgulf import historical_financial_xml
from zatca_erpgulf.zatca_erpgulf.artifact_evidence import NS


SCENARIOS = [('Actual', 20, False), ('On Net Total', 2, False),
    ('On Net Total', 2, True), ('On Item Quantity', 3, False), ('On Item Quantity', 3, True)]


def discount_case(monkeypatch, major, flt, *, kind='On Net Total', value=2, included=False,
        role='Charge', line_discount=0, rates=(15, 15), quantity=1, invoice_rate=None,
        has_template=True, split_accounts=False, discount_value=None, **options):
    raw = prepare_allocated_components(major=major, role=role, kind=kind, value=value,
        allocation=True, rates=rates, split_accounts=split_accounts)
    before = {}
    def prepare(doc, records, runtime, maps):
        bindings = raw(doc, records, runtime, maps)
        if discount_value is not None:
            doc.discount_amount = (-1 if doc.is_return else 1)*discount_value
        for tax in doc.taxes:
            tax.included_in_print_rate = int(included)
        if invoice_rate is not None:
            for index, tax in enumerate(doc.taxes[1:]):
                # Invoice defaults apply to every item without templates.
                # Keep the second explicitly inactive VAT account at zero;
                # two active defaults would be a different ambiguous source.
                tax.rate = invoice_rate if has_template or index == 0 else 0
        for item in doc.items:
            item.rate_with_margin = item.price_list_rate
            item.rate = flt(item.price_list_rate*(1-line_discount/100), item.precision('rate'))
            item.discount_percentage = line_discount
            item.discount_amount = flt(item.price_list_rate-item.rate, item.precision('discount_amount'))
        return bindings
    original_factory = calculator.controller_class
    def observed_factory(*args, **kwargs):
        cls = original_factory(*args, **kwargs)
        apply = cls.apply_discount_amount
        def observed_apply(controller):
            doc = controller.doc
            sign = -1 if doc.is_return else 1
            before.update(net=D(str(doc.net_total))*sign, gross=D(str(doc.grand_total))*sign,
                items={item.name: D(str(item.net_amount))*sign for item in doc.items},
                taxes={tax.name: D(str(tax.tax_amount))*sign for tax in doc.taxes})
            return apply(controller)
        cls.apply_discount_amount = observed_apply
        return cls
    with monkeypatch.context() as patch:
        patch.setattr(calculator, 'controller_class', observed_factory)
        doc, records, runtime = calculator.calculate(major, flt, rates=rates, quantity=quantity,
            has_template=has_template, prepare_source=prepare, **options)
    return doc, records, runtime, before


@pytest.mark.parametrize('major', [15, 16])
@pytest.mark.parametrize('currency', ['SAR', 'USD'])
@pytest.mark.parametrize('role', ['Charge', 'Allowance'])
@pytest.mark.parametrize('discount', ['none', 'net', 'grand'])
@pytest.mark.parametrize('kind,value,included', SCENARIOS)
@pytest.mark.parametrize('invoice_rate', [None, 15])
def test_native_before_window_and_current_xml_keep_original_and_final_money(
        monkeypatch, upstream16, major, currency, role, discount, kind, value, included, invoice_rate):
    flt = framework(major, upstream16, monkeypatch, 'Commercial Rounding').flt
    doc, records, runtime, before = discount_case(monkeypatch, major, flt, currency=currency,
        role=role, discount=discount, kind=kind, value=value, included=included, invoice_rate=invoice_rate)
    for module in MODULES:
        monkeypatch.setattr(module, 'frappe', runtime)
        monkeypatch.setattr(module, '_', str)
    native = index_item_account_rates(doc, signed_accounts={'ADJUSTMENT'})
    components = observe_tax_components(doc, amount=money, sign=1, include_accounting=True)
    delta = D(str(doc.grand_total))-D(str(doc.net_total))-components.taxes_and_charges
    original_budget_matches = discount != 'grand' or before['gross']-D(str(doc.discount_amount)) == D(str(doc.grand_total))
    if not original_budget_matches or abs(delta) > D('.01'):
        # Native template/default-rate interactions can leave larger cash
        # differences. Matching its requested gross alone cannot authorize an
        # arbitrary BT-114 budget without the independent accounting contract.
        code = 'financial_tax_component_discount_residual' if original_budget_matches else 'financial_tax_component_discount_original_budget'
        with pytest.raises(ComponentDiscountError, match=code):
            observe_component_discount(doc, components, native, number=number, money=money, flag=flag)
        for enabled in (0, 1):
            records['Company', doc.company].custom_submit_line_item_discount_to_zatca = enabled
            snapshot = input_snapshot((doc, records))
            with pytest.raises(ComponentFinancialError, match=code):
                prepare_component_financials(doc, read_doc=lambda dt, name: records[dt, name])
            assert input_snapshot((doc, records)) == snapshot
        return
    try:
        observed = observe_component_discount(doc, components, native, number=number, money=money, flag=flag)
    except ValueError as error:
        pytest.fail(str(error)+'; native fixture money='+repr(dict(before=before,
            net=doc.net_total, gross=doc.grand_total, mixed=components.taxes_and_charges,
            items=[(item.net_amount, item.distributed_discount_amount) for item in doc.items],
            taxes=[(tax.tax_amount, tax.tax_amount_after_discount_amount, tax.total) for tax in doc.taxes])))
    assert {name: item.net_before for name, item in observed.items.items()} == before['items']
    if discount == 'grand':
        assert observed.original_components is not None
        assert {row.identity: row.amount*(-1 if row.role == 'Allowance' else 1)
            for row in observed.original_components.components} == before['taxes']
        assert before['gross']-D(str(doc.discount_amount)) == D(str(doc.grand_total))
    else:
        assert observed.original_components is None and observed.payable_adjustment == delta
    company = records['Company', doc.company]
    for enabled in (0, 1):
        company.custom_submit_line_item_discount_to_zatca = enabled
        snapshot = input_snapshot((doc, records))
        prepared = prepare_component_financials(doc, read_doc=lambda dt, name: records[dt, name])
        content = historical_financial_xml.render_current_financial_xml(doc, runtime=runtime)
        validate(content, doc, records)
        root = etree.fromstring(content)
        net = D(root.find('cac:LegalMonetaryTotal/cbc:TaxExclusiveAmount', NS).text)
        vat = D(root.find('cac:TaxTotal/cbc:TaxAmount', NS).text)
        assert net == prepared.net and vat == prepared.vat
        assert D(root.find('cac:LegalMonetaryTotal/cbc:PayableAmount', NS).text) == D(str(doc.grand_total))
        assert D(phase2_xml_amounts(root).invoice_total) == D(str(doc.grand_total))
        assert input_snapshot((doc, records)) == snapshot
        doc.save.assert_not_called(); doc.db_set.assert_not_called()


@pytest.mark.parametrize('major', [15, 16])
@pytest.mark.parametrize('currency', ['SAR', 'USD'])
@pytest.mark.parametrize('family', ['sales', 'pos'])
@pytest.mark.parametrize('discount', ['none', 'net', 'grand'])
@pytest.mark.parametrize('included', [False, True])
@pytest.mark.parametrize('returned', [False, True])
@pytest.mark.parametrize('line_discount', [0, 10])
def test_mixed_account_source_window_preserves_native_money_in_both_price_modes(
        monkeypatch, upstream16, major, currency, family, discount, included, returned, line_discount):
    flt = framework(major, upstream16, monkeypatch, 'Commercial Rounding').flt
    doc, records, runtime, before = discount_case(monkeypatch, major, flt,
        rates=(5, 15), split_accounts=True, currency=currency, family=family,
        discount=discount, included=included, returned=returned, line_discount=line_discount)
    for module in MODULES:
        monkeypatch.setattr(module, 'frappe', runtime)
        monkeypatch.setattr(module, '_', str)
    sign = -1 if returned else 1
    company = records['Company', doc.company]
    for enabled in (0, 1):
        company.custom_submit_line_item_discount_to_zatca = enabled
        snapshot = input_snapshot((doc, records))
        prepared = prepare_component_financials(doc, read_doc=lambda dt, name: records[dt, name])
        content = historical_financial_xml.render_current_financial_xml(doc, runtime=runtime)
        validate(content, doc, records)
        qr = phase2_xml_amounts(etree.fromstring(content))
        assert D(qr.invoice_total) == D(str(doc.grand_total))*sign
        assert D(qr.vat_total) == prepared.vat
        assert abs(prepared.source_payable_adjustment) <= D('.01')
        assert input_snapshot((doc, records)) == snapshot
        doc.save.assert_not_called(); doc.db_set.assert_not_called()


@pytest.mark.parametrize('major', [15, 16])
def test_original_account_swap_is_held_even_when_original_and_current_header_sums_match(
        monkeypatch, upstream16, major):
    flt = framework(major, upstream16, monkeypatch, 'Commercial Rounding').flt
    doc, records, runtime, before = discount_case(monkeypatch, major, flt,
        rates=(5, 15), split_accounts=True, discount='grand')
    doc.taxes[1].tax_amount = str(D(str(doc.taxes[1].tax_amount))+D('.01'))
    doc.taxes[2].tax_amount = str(D(str(doc.taxes[2].tax_amount))-D('.01'))
    snapshot = input_snapshot((doc, records))
    with pytest.raises(ComponentFinancialError, match='financial_tax_component_allocation_reconciliation'):
        prepare_component_financials(doc, read_doc=lambda dt, name: records[dt, name])
    assert input_snapshot((doc, records)) == snapshot


def test_guard_projection_prepares_once_for_all_item_templates(monkeypatch, upstream16):
    from zatca_erpgulf.zatca_erpgulf import component_financial_xml, template_vat_source
    flt = framework(16, upstream16, monkeypatch, 'Commercial Rounding').flt
    doc, records, runtime, _ = discount_case(monkeypatch, 16, flt,
        rates=(5, 15), split_accounts=True, included=True, discount='grand')
    checked, calls = component_financial_xml.checked_component_financials, []
    def observed(*args, **kwargs):
        calls.append(True)
        return checked(*args, **kwargs)
    monkeypatch.setattr(component_financial_xml, 'checked_component_financials', observed)
    before = input_snapshot((doc, records))
    projection = template_vat_source.prepare_component_templates(doc, runtime=runtime, translate=str)
    for item in doc.items:
        template = records['Item Tax Template', item.item_tax_template]
        rows = template_vat_source.item_vat_rows(template, runtime=runtime, translate=str, projection=projection)
        assert len(rows) == 1 and rows[0].tax_type == template.custom_zatca_vat_account
    assert calls == [True] and input_snapshot((doc, records)) == before


@pytest.mark.parametrize('fault', ['foreign-template', 'changed-account', 'untyped-projection'])
def test_guard_projection_cannot_select_an_unowned_template_row(monkeypatch, upstream16, fault):
    from zatca_erpgulf.zatca_erpgulf import template_vat_source
    from zatca_erpgulf.zatca_erpgulf.template_vat_source import DeclaredVatError
    flt = framework(16, upstream16, monkeypatch, 'Commercial Rounding').flt
    doc, records, runtime, _ = discount_case(monkeypatch, 16, flt)
    def throwing(message, *, exc=None, **options): raise exc
    runtime.throw = throwing
    projection = template_vat_source.prepare_component_templates(doc, runtime=runtime, translate=str)
    template = records['Item Tax Template', doc.items[0].item_tax_template]
    if fault == 'foreign-template': template.name = 'UNOWNED'
    elif fault == 'changed-account': template.taxes[-1].tax_type = 'UNOWNED'
    else: projection = {'NATIVE-TEMPLATE-1': 'TAX-ACCOUNT-0'}
    with pytest.raises(DeclaredVatError):
        template_vat_source.item_vat_rows(template, runtime=runtime, translate=str, projection=projection)
    runtime.log_error.assert_called_once()


def test_guard_preparation_keeps_legacy_sources_lazy():
    from .test_nonproduction_isolation import Document
    from zatca_erpgulf.zatca_erpgulf import template_vat_source
    assert template_vat_source.prepare_component_templates(Document(taxes=[]), runtime=object(), translate=str) is None


@pytest.mark.parametrize('currency', ['SAR', 'USD'])
@pytest.mark.parametrize('family', ['sales', 'pos'])
@pytest.mark.parametrize('discount', ['none', 'net', 'grand'])
@pytest.mark.parametrize('included', [False, True])
@pytest.mark.parametrize('returned', [False, True])
@pytest.mark.parametrize('role', ['Charge', 'Allowance'])
def test_native_pending_discount_window_is_identical_after_physical_projection(
        monkeypatch, upstream16, currency, family, discount, included, returned, role):
    from .native_tax_applicability_fixture import project_details
    from .test_native_tax_detail_lifecycle import bind_preflight
    from zatca_erpgulf.zatca_erpgulf import tax_error
    flt = framework(16, upstream16, monkeypatch, 'Commercial Rounding').flt
    doc, records, runtime, _ = discount_case(monkeypatch, 16, flt,
        rates=(5, 15), split_accounts=True, currency=currency, family=family,
        discount=discount, included=included, returned=returned, role=role, line_discount=10)
    doc.item_wise_tax_details, doc.docstatus = [], 0
    records['Company', doc.company].custom_submit_line_item_discount_to_zatca = 1
    company = bind_preflight(monkeypatch, doc, records, runtime)
    read = lambda dt, name: records[dt, name]
    snapshot = input_snapshot((doc, records))
    pending = prepare_component_financials(doc, read_doc=read, allow_pending_details=True)
    tax_error._validate_tax_metadata_for_phase(doc, company, enforce_source_consistency=True)
    assert input_snapshot((doc, records)) == snapshot and doc.item_wise_tax_details == []
    with pytest.raises(ComponentFinancialError, match='account_rate_v16_empty'):
        prepare_component_financials(doc, read_doc=read)
    project_details(doc)
    projected = input_snapshot((doc, records))
    assert prepare_component_financials(doc, read_doc=read) == pending
    validate(historical_financial_xml.render_current_financial_xml(doc, runtime=runtime), doc, records)
    assert input_snapshot((doc, records)) == projected
    doc.save.assert_not_called(); doc.db_set.assert_not_called()


@pytest.mark.parametrize('major', [15, 16])
@pytest.mark.parametrize('rounding', ['Commercial Rounding', "Banker's Rounding", "Banker's Rounding (legacy)"])
@pytest.mark.parametrize('row_round', [False, True])
@pytest.mark.parametrize('discount', ['none', 'net', 'grand'])
@pytest.mark.parametrize('included', [False, True])
@pytest.mark.parametrize('returned', [False, True])
def test_native_half_cent_policies_keep_final_nets_and_hold_vat_disagreement(
        monkeypatch, upstream16, major, rounding, row_round, discount, included, returned):
    flt = framework(major, upstream16, monkeypatch, rounding).flt
    doc, records, runtime, before = discount_case(monkeypatch, major, flt,
        discount=discount, included=included, returned=returned, row_round=row_round,
        discount_value=0 if discount == 'none' else .01, small=True)
    for module in MODULES:
        monkeypatch.setattr(module, 'frappe', runtime)
        monkeypatch.setattr(module, '_', str)
    records['Company', doc.company].custom_submit_line_item_discount_to_zatca = 1
    sign = -1 if returned else 1
    vat = D(str(doc.taxes[1].tax_amount_after_discount_amount))*sign
    base = D(str(doc.net_total))*sign+D(str(doc.taxes[0].tax_amount_after_discount_amount))*sign
    expected_vat = (base*D('.15')).quantize(D('.01'), rounding=ROUND_HALF_UP)
    original_base = before['net']+before['taxes'][doc.taxes[0].name]
    original_vat = (original_base*D('.15')).quantize(D('.01'), rounding=ROUND_HALF_UP)
    coherent = expected_vat == vat and (discount != 'grand' or original_vat == before['taxes'][doc.taxes[1].name])
    snapshot = input_snapshot((doc, records))
    if coherent:
        content = historical_financial_xml.render_current_financial_xml(doc, runtime=runtime)
        validate(content, doc, records)
        qr = phase2_xml_amounts(etree.fromstring(content))
        assert D(qr.invoice_total) == D(str(doc.grand_total))*sign and D(qr.vat_total) == vat
    else:
        with pytest.raises(ComponentFinancialError):
            prepare_component_financials(doc, read_doc=lambda dt, name: records[dt, name])
    assert input_snapshot((doc, records)) == snapshot
    doc.save.assert_not_called(); doc.db_set.assert_not_called()


@pytest.mark.parametrize('major', [15, 16])
@pytest.mark.parametrize('currency', ['SAR', 'USD'])
@pytest.mark.parametrize('family', ['sales', 'pos'])
@pytest.mark.parametrize('included', [False, True])
@pytest.mark.parametrize('discount', ['net', 'grand'])
@pytest.mark.parametrize('role', ['Charge', 'Allowance'])
def test_invoice_template_discount_window_preserves_native_money_without_item_templates(
        monkeypatch, upstream16, major, currency, family, included, discount, role):
    flt = framework(major, upstream16, monkeypatch, 'Commercial Rounding').flt
    doc, records, runtime, before = discount_case(monkeypatch, major, flt,
        has_template=False, invoice_rate=15, currency=currency, family=family,
        included=included, discount=discount, role=role, line_discount=10)
    for module in MODULES:
        monkeypatch.setattr(module, 'frappe', runtime)
        monkeypatch.setattr(module, '_', str)
    records['Company', doc.company].custom_submit_line_item_discount_to_zatca = 1
    snapshot = input_snapshot((doc, records))
    content = historical_financial_xml.render_current_financial_xml(doc, runtime=runtime)
    validate(content, doc, records)
    assert D(phase2_xml_amounts(etree.fromstring(content)).invoice_total) == D(str(doc.grand_total))
    assert input_snapshot((doc, records)) == snapshot
