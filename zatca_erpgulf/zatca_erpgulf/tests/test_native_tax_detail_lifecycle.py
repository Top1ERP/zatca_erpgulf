"""Native16 pre-projection validation and post-projection financial parity.

Original controller and physical-projection bodies execute under pinned source
hashes. ORM insertion itself is an owned fixture service, not an installed
save/submit lifecycle. No site, source write, SDK, scanner or authority call.
"""

import copy
import json
from decimal import Decimal as D
from types import SimpleNamespace

import pytest

from .test_calculation_precision import upstream16
from .test_field_rounding import framework
from .test_baseline_tax_compatibility import MODULES, input_snapshot
from .native_component_allocation_fixture import allocated_case
from .native_tax_applicability_fixture import applicability_case, project_details
from .test_nonproduction_isolation import Document
from .test_financial_xml_validation import validate
from zatca_erpgulf.ksa_compliance.account_tax_rates import AccountTaxRateError, index_item_account_rates
from zatca_erpgulf.ksa_compliance.component_financials import ComponentFinancialError, prepare_component_financials
from zatca_erpgulf.zatca_erpgulf import historical_financial_xml, tax_error
from zatca_erpgulf.zatca_erpgulf.template_vat_source import DeclaredVatError
from zatca_erpgulf.zatca_erpgulf.pos_financial_xml import PosFinancialError


def pending_case(flt, *, status=0, **options):
    doc, records, runtime = allocated_case(16, flt, **options)
    # calculate() adds a convenience physical projection for existing tests.
    # Discard only that projection: the actual controller already populated
    # these pending object pairs and cleared the table during calculation.
    assert doc._item_wise_tax_details and doc.update_item_wise_tax_details
    doc.item_wise_tax_details, doc.docstatus = [], status
    return doc, records, runtime


def bind_preflight(monkeypatch, doc, records, runtime):
    company = records['Company', doc.company]
    company.custom_phase_1_or_2 = 'Phase-2'
    company.custom_zatca_invoice_enabled = 1
    company.custom_enforce_zatca_tax_table_validation = 1
    company.custom_enforce_zatca_tax_category_rate_validation = 1
    runtime.local = SimpleNamespace(lang='en')
    def throwing(message, *, exc=None, **options):
        raise exc if isinstance(exc, Exception) else ValueError(message)
    runtime.throw = throwing
    monkeypatch.setattr(tax_error, 'frappe', runtime)
    monkeypatch.setattr(tax_error, '_', str)
    for module in MODULES:
        monkeypatch.setattr(module, 'frappe', runtime)
        monkeypatch.setattr(module, '_', str)
    return company


@pytest.mark.parametrize('family', ['sales', 'pos'])
@pytest.mark.parametrize('currency', ['SAR', 'USD'])
@pytest.mark.parametrize('role', ['Charge', 'Allowance'])
@pytest.mark.parametrize('allocation', [False, True])
@pytest.mark.parametrize('kind,value', [('Actual', 20), ('On Net Total', 2), ('On Item Quantity', 3)])
@pytest.mark.parametrize('discount', ['none', 'net'])
@pytest.mark.parametrize('returned', [False, True])
@pytest.mark.parametrize('has_template', [False, True])
def test_preflight_sees_the_same_native_money_as_later_physical_projection(
        monkeypatch, upstream16, family, currency, role, allocation, kind, value,
        discount, returned, has_template):
    flt = framework(16, upstream16, monkeypatch, 'Commercial Rounding').flt
    doc, records, runtime = pending_case(flt, family=family, currency=currency,
        role=role, allocation=allocation, kind=kind, value=value,
        rates=(5, 15) if allocation and has_template else (15, 15),
        split_accounts=allocation, discount=discount, returned=returned, has_template=has_template)
    company = bind_preflight(monkeypatch, doc, records, runtime)
    read = lambda dt, name: records[dt, name]
    before = input_snapshot((doc, records))
    prepared = prepare_component_financials(doc, read_doc=read, allow_pending_details=True)
    for validate_metadata in (
            lambda: tax_error._validate_tax_metadata_for_phase(doc, company, enforce_source_consistency=True),
            lambda: tax_error.validate_zatca_tax_category_and_exemption_reason(doc, company),
            lambda: tax_error.validate_zatca_tax_table(doc, company_doc=company),
            lambda: tax_error.validate_zatca_zero_rate_categories(doc, company)):
        validate_metadata()
    assert input_snapshot((doc, records)) == before
    assert doc.item_wise_tax_details == [] and doc.update_item_wise_tax_details is True
    # Preflight permission never becomes permission to render/issue from an
    # empty saved table, even when the same pending pointers are still present.
    with pytest.raises(ComponentFinancialError, match='account_rate_v16_empty'):
        prepare_component_financials(doc, read_doc=read)
    with pytest.raises((DeclaredVatError, PosFinancialError)) as rejected:
        historical_financial_xml.render_current_financial_xml(doc, runtime=runtime)
    assert rejected.value.code == 'financial_tax_component_source:account_rate_v16_empty'
    assert input_snapshot((doc, records)) == before
    project_details(doc)
    projected = input_snapshot((doc, records))
    assert prepare_component_financials(doc, read_doc=read) == prepared
    content = historical_financial_xml.render_current_financial_xml(doc, runtime=runtime)
    validate(content, doc, records)
    assert content == historical_financial_xml.render_current_financial_xml(doc, runtime=runtime)
    assert input_snapshot((doc, records)) == projected
    doc.save.assert_not_called(); doc.db_set.assert_not_called()


@pytest.mark.parametrize('status', [0, 1])
@pytest.mark.parametrize('currency', ['SAR', 'USD'])
@pytest.mark.parametrize('family', ['sales', 'pos'])
def test_pending_numeric_zero_and_native_not_applicable_retain_distinct_pairs(
        monkeypatch, upstream16, status, currency, family):
    flt = framework(16, upstream16, monkeypatch, 'Commercial Rounding').flt
    doc, records, runtime = applicability_case(flt, currency=currency, family=family, rates=(0, 15))
    # Restore the controller's original pre-on_update phase, not its amounts.
    doc.item_wise_tax_details, doc.update_item_wise_tax_details, doc.docstatus = [], True, status
    before = input_snapshot(doc)
    pending = index_item_account_rates(doc, allow_pending_details=True)
    assert pending.source == 'v16-pending-object-tax-pairs-and-explicit-not-applicable'
    assert pending.rate(doc.items[0], 'NATIVE-VAT-0') == D(0)
    assert pending.applicable(doc.items[0], 'NATIVE-VAT-0')
    assert not pending.applicable(doc.items[0], 'NATIVE-VAT-1')
    assert not pending.has_physical_pair(doc.items[0], 'NATIVE-VAT-1')
    assert pending.has_physical_pair(doc.items[0], 'NATIVE-VAT-0')
    assert input_snapshot(doc) == before
    details = project_details(doc, docstatus=status)
    assert all(row.docstatus == status for row in details)
    saved = index_item_account_rates(doc)
    assert saved._rates == pending._rates and saved._physical_pairs == pending._physical_pairs
    assert saved._not_applicable == pending._not_applicable


@pytest.mark.parametrize('fault,code', [
    ('no-update', 'account_rate_v16_empty'), ('string-update', 'account_rate_v16_empty'),
    ('cancelled', 'account_rate_v16_empty'), ('string-status', 'account_rate_v16_empty'),
    ('bool-status', 'account_rate_v16_empty'), ('other-doctype', 'account_rate_v16_empty'),
    ('empty-pending', 'account_rate_pending_shape'), ('mapping-pending', 'account_rate_pending_shape'),
    ('copied-item', 'account_rate_pending_reference'), ('copied-tax', 'account_rate_pending_reference'),
    ('foreign-item', 'account_rate_pending_reference'), ('foreign-tax', 'account_rate_pending_reference'),
    ('duplicate', 'account_rate_duplicate_pair'), ('missing', 'account_rate_missing_pair'),
    ('nan-rate', 'account_rate_value'), ('bool-rate', 'account_rate_value'),
    ('malformed-row', 'account_rate_shape'),
])
def test_pending_shape_phase_identity_and_pair_completeness_cannot_fallback(
        monkeypatch, upstream16, fault, code):
    flt = framework(16, upstream16, monkeypatch, 'Commercial Rounding').flt
    doc, records, runtime = pending_case(flt)
    row = doc._item_wise_tax_details[0]
    if fault == 'no-update': doc.update_item_wise_tax_details = False
    elif fault == 'string-update': doc.update_item_wise_tax_details = '1'
    elif fault == 'cancelled': doc.docstatus = 2
    elif fault == 'string-status': doc.docstatus = '0'
    elif fault == 'bool-status': doc.docstatus = False
    elif fault == 'other-doctype': doc.doctype = 'Purchase Invoice'
    elif fault == 'empty-pending': doc._item_wise_tax_details = []
    elif fault == 'mapping-pending': doc._item_wise_tax_details = {'row': row}
    elif fault == 'copied-item': row.item = copy.deepcopy(row.item)
    elif fault == 'copied-tax': row.tax = copy.deepcopy(row.tax)
    elif fault == 'foreign-item': row.item = Document(name='FOREIGN-ITEM')
    elif fault == 'foreign-tax': row.tax = Document(name='FOREIGN-TAX')
    elif fault == 'duplicate': doc._item_wise_tax_details.append(row)
    elif fault == 'missing': doc._item_wise_tax_details.pop()
    elif fault == 'nan-rate': row.rate = 'NaN'
    elif fault == 'bool-rate': row.rate = True
    elif fault == 'malformed-row': doc._item_wise_tax_details[0] = None
    before = input_snapshot(doc)
    with pytest.raises(AccountTaxRateError, match='^'+code+'$'):
        index_item_account_rates(doc, allow_pending_details=True)
    assert input_snapshot(doc) == before


@pytest.mark.parametrize('fault', ['partial', 'duplicate', 'complete'])
def test_nonempty_physical_table_keeps_ownership_over_pending_objects(monkeypatch, upstream16, fault):
    flt = framework(16, upstream16, monkeypatch, 'Commercial Rounding').flt
    doc, records, runtime = allocated_case(16, flt)
    doc.docstatus = 0
    if fault == 'partial': doc.item_wise_tax_details.pop()
    elif fault == 'duplicate': doc.item_wise_tax_details.append(doc.item_wise_tax_details[0])
    # Stale/invalid temporary rows cannot override the present physical source.
    doc._item_wise_tax_details = [None]
    before = input_snapshot(doc)
    if fault == 'complete':
        assert index_item_account_rates(doc, allow_pending_details=True).source == 'v16-physical-item-tax-pairs'
    else:
        with pytest.raises(AccountTaxRateError):
            index_item_account_rates(doc, allow_pending_details=True)
    assert input_snapshot(doc) == before


def test_pending_amounts_never_supply_fiscal_or_currency_shares(monkeypatch, upstream16):
    flt = framework(16, upstream16, monkeypatch, 'Commercial Rounding').flt
    doc, records, runtime = pending_case(flt, currency='USD', split_accounts=True)
    read = lambda dt, name: records[dt, name]
    expected = prepare_component_financials(doc, read_doc=read, allow_pending_details=True)
    for row in doc._item_wise_tax_details:
        row.amount, row.taxable_amount = 'UNCONSUMED', object()
    before = input_snapshot(doc)
    assert prepare_component_financials(doc, read_doc=read, allow_pending_details=True) == expected
    assert input_snapshot(doc) == before
    assert tuple(row.amount for row in expected.adjustments) == (D(10), D(10))


def test_actual_pending_omission_does_not_acquire_an_allocation_from_native_not_applicable(
        monkeypatch, upstream16):
    flt = framework(16, upstream16, monkeypatch, 'Commercial Rounding').flt
    doc, records, runtime = pending_case(flt, kind='Actual')
    item = doc.items[0]
    doc._item_wise_tax_details = [row for row in doc._item_wise_tax_details
        if not (row.item is item and row.tax is doc.taxes[0])]
    rates = json.loads(item.item_tax_rate)
    rates['ADJUSTMENT'] = 'N/A'
    item.item_tax_rate = json.dumps(rates)
    before = input_snapshot(doc)
    # The omission has a native sentinel, so the scoped VAT index can explain
    # it. The fiscal Actual policy still cannot claim applicability to all items.
    observed = index_item_account_rates(doc, rate_accounts={'TAX-ACCOUNT-0'}, allow_pending_details=True)
    assert not observed.has_physical_pair(item, 'ADJUSTMENT')
    with pytest.raises(ComponentFinancialError, match='^financial_tax_component_actual_applicability$'):
        prepare_component_financials(doc, read_doc=lambda dt, name: records[dt, name], allow_pending_details=True)
    assert input_snapshot(doc) == before


@pytest.mark.parametrize('permission', [1, '1', 'true', [], None])
def test_pending_projection_requires_the_explicit_boolean_preflight_option(
        monkeypatch, upstream16, permission):
    flt = framework(16, upstream16, monkeypatch, 'Commercial Rounding').flt
    doc, records, runtime = pending_case(flt)
    with pytest.raises(AccountTaxRateError, match='^account_rate_v16_empty$'):
        index_item_account_rates(doc, allow_pending_details=permission)


@pytest.mark.parametrize('family', ['sales', 'pos'])
@pytest.mark.parametrize('currency', ['SAR', 'USD'])
@pytest.mark.parametrize('returned', [False, True])
@pytest.mark.parametrize('discount', ['none', 'net'])
@pytest.mark.parametrize('role', ['Charge', 'Allowance'])
def test_pending_component_price_profile_keeps_the_same_source_frame_after_projection(
        monkeypatch, upstream16, family, currency, returned, discount, role):
    from .test_component_price_presentation import priced_case
    flt = framework(16, upstream16, monkeypatch, 'Commercial Rounding').flt
    doc, records, runtime = priced_case(16, flt, family=family, currency=currency,
        returned=returned, discount=discount, role=role, line_discount=10)
    doc.item_wise_tax_details, doc.docstatus = [], 0
    records['Company', doc.company].custom_submit_line_item_discount_to_zatca = 1
    company = bind_preflight(monkeypatch, doc, records, runtime)
    before = input_snapshot((doc, records))
    read = lambda dt, name: records[dt, name]
    pending = prepare_component_financials(doc, read_doc=read, allow_pending_details=True)
    tax_error._validate_tax_metadata_for_phase(doc, company, enforce_source_consistency=True)
    assert input_snapshot((doc, records)) == before and doc.item_wise_tax_details == []
    with pytest.raises(ComponentFinancialError, match='account_rate_v16_empty'):
        prepare_component_financials(doc, read_doc=read)
    project_details(doc)
    assert prepare_component_financials(doc, read_doc=read) == pending
    projected = input_snapshot((doc, records))
    validate(historical_financial_xml.render_current_financial_xml(doc, runtime=runtime), doc, records)
    assert input_snapshot((doc, records)) == projected
    doc.save.assert_not_called(); doc.db_set.assert_not_called()
