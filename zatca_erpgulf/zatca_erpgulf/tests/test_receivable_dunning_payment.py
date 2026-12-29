"""Current selected principal is independent of historical Dunning totals."""

from copy import deepcopy
from decimal import Decimal as D
import ast
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock
import inspect
import hashlib
import json

import frappe
import pytest

from zatca_erpgulf.zatca_erpgulf import receivable_dunning_claim as claim
from zatca_erpgulf.zatca_erpgulf import receivable_dunning_fee as fees
from zatca_erpgulf.zatca_erpgulf import receivable_dunning_payment as service
from zatca_erpgulf.ksa_compliance.advance_ledger_budget import AdvanceLedgerBudgetError
from .test_advance_financial_pipeline import ROOTS


def source(monkeypatch, *, due=10, count=1):
    doc = frappe._dict(overdue_payments=[frappe._dict(sales_invoice='SOURCE', payment_schedule='TERM-'+str(i),
        outstanding=50/count, due_date='2026-01-01') for i in range(count)])
    headers = {'SOURCE': frappe._dict(account='AR')}
    terms = {'SOURCE': {row.payment_schedule: frappe._dict(due_date='2026-01-01', outstanding=D(due)/count)
        for row in doc.overdue_payments}}
    monkeypatch.setattr(claim, 'current_source', lambda doc, allow_zero: (headers, {'SOURCE': D(due)}, terms))
    return doc, headers, terms


@pytest.mark.parametrize('count', [1, 2])
def test_current_amount_not_historical_total_owns_selected_principal(monkeypatch, count):
    doc, headers, terms = source(monkeypatch, count=count)
    before = deepcopy(doc)
    value = claim.principal(doc)
    assert value.account == 'AR' and value.principal == 10
    assert sum(row['outstanding'] for row in value.rows) == 10
    assert doc == before


def test_paid_claim_keeps_an_account_for_fee_only_without_fabricating_principal(monkeypatch):
    doc, headers, terms = source(monkeypatch, due=0)
    result = claim.principal(doc)
    assert result.principal == 0 and result.rows == () and result.account == 'AR'


@pytest.mark.parametrize('fault', ['duplicate', 'term', 'date', 'negative', 'more-than-current'])
def test_ambiguous_historical_or_current_terms_do_not_authorize_payment(monkeypatch, fault):
    doc, headers, terms = source(monkeypatch, count=2)
    if fault == 'duplicate': doc.overdue_payments.append(deepcopy(doc.overdue_payments[0]))
    elif fault == 'term': doc.overdue_payments[0].payment_schedule = 'MISSING'
    elif fault == 'date': doc.overdue_payments[0].due_date = '2025-01-01'
    elif fault == 'negative': terms['SOURCE']['TERM-0'].outstanding = -1
    else: terms['SOURCE']['TERM-0'].outstanding = terms['SOURCE']['TERM-1'].outstanding = 6
    before = deepcopy(doc)
    with pytest.raises(AdvanceLedgerBudgetError): claim.principal(doc)
    assert doc == before


@pytest.mark.parametrize('rate,doc,base,paid,remaining', [(1, 10, 10, 4, 6),
    ('3.123456', 10, '31.23', 0, '31.23'), (1, 10, 10, 10, 0)])
def test_fee_budget_keeps_original_valuation_and_current_company_paid_units(rate, doc, base, paid, remaining):
    result = fees.budget(doc, base, rate, paid, same_currency=rate == 1)
    assert result.remaining_base == D(str(remaining)) and result.total_base == D(str(base))
    assert result.paid_base == D(str(paid))


@pytest.mark.parametrize('fault', ['paid-too-much', 'paid-negative', 'wrong-base', 'local-rate',
    'zero-rate', 'boolean-rate', 'nan-rate', 'invalid-rate', 'bad-money', 'fractional-cent'])
def test_fee_budget_rejects_unowned_money_or_invalid_saved_units(fault):
    values = dict(document_amount=10, base_amount=10, rate=1, paid_amount=0, same_currency=True)
    if fault == 'paid-too-much': values['paid_amount'] = 11
    elif fault == 'paid-negative': values['paid_amount'] = -1
    elif fault == 'wrong-base': values['base_amount'] = 9
    elif fault == 'local-rate': values['rate'] = 2
    elif fault == 'zero-rate': values['rate'] = 0
    elif fault == 'boolean-rate': values['rate'] = True
    elif fault == 'nan-rate': values['rate'] = 'NaN'
    elif fault == 'invalid-rate': values['rate'] = 'INVALID'
    elif fault == 'bad-money': values['base_amount'] = 'INVALID'
    else: values['paid_amount'] = '.001'
    with pytest.raises(AdvanceLedgerBudgetError): fees.budget(**values)


@pytest.mark.parametrize('rows,expected', [({}, None), ({'dunning': 'D'}, 'D'),
    ({'custom_zatca_dunning': 'D'}, 'D'), ({'dunning': 'D', 'custom_zatca_dunning': 'D'}, 'D')])
def test_native_custom_or_matching_upgrade_alias_has_one_owner(rows, expected):
    assert fees.reference(rows) == expected


@pytest.mark.parametrize('value', [['D'], {'name': 'D'}, True, 1, [], {}, False, 0])
def test_client_shapes_cannot_be_fee_ownership_aliases(value):
    with pytest.raises(AdvanceLedgerBudgetError): fees.reference({'dunning': value})


def test_conflicting_native_and_legacy_aliases_never_double_count_or_pick_a_winner():
    with pytest.raises(AdvanceLedgerBudgetError): fees.reference({'dunning': 'D', 'custom_zatca_dunning': 'OTHER'})


def test_setup_uses_standard_dunning_equivalent_before_creating_a_custom_link():
    path = Path(__file__).resolve().parents[2]/'setup_customizations.py'
    node = next(row for row in ast.parse(path.read_bytes()).body if isinstance(row, ast.AnnAssign)
        and row.target.id == 'CRITICAL_CUSTOM_FIELDS')
    values = eval(compile(ast.Expression(node.value), str(path), 'eval'), {'MODULE_NAME': 'Zatca Erpgulf'})
    record, = values['Payment Entry Deduction']
    assert record['_alternatives'] == ['dunning', 'custom_zatca_dunning']
    assert record['_preserve_existing'] is True
    assert record['no_copy'] == record['search_index'] == 1
    assert (record['fieldtype'], record['options'], record['read_only']) == ('Link', 'Dunning', 1)
    for aliases in (('dunning',), ('custom_zatca_dunning',), fees.ALIASES):
        meta = SimpleNamespace(get_field=lambda name: SimpleNamespace(fieldtype='Link', options='Dunning')
            if name in aliases else None)
        assert fees.fields(SimpleNamespace(get_meta=lambda dt: meta)) == aliases


def test_native_quote_rounding_never_removes_an_unrepresentable_base_cent_from_the_capacity():
    observed = fees.budget(10, '31.23', '3.123456', '15.62', same_currency=False)
    assert observed.remaining_base == D('15.61') and observed.remaining_document == 5
    assert (observed.remaining_document*observed.rate).quantize(D('.01')) == D('15.62')


@pytest.mark.parametrize('dt,enabled', [('Sales Invoice', True), ('Purchase Invoice', True), ('Dunning', False)])
def test_other_native_modes_keep_arguments_return_identity_and_no_supplemental_discovery(monkeypatch, dt, enabled):
    original = Mock(return_value=object())
    monkeypatch.setattr(service, 'native', SimpleNamespace(get_payment_entry=original))
    monkeypatch.setattr(service, 'supports_advance_deduction_schema', lambda: enabled)
    monkeypatch.setattr(service, 'frappe', SimpleNamespace(get_doc=Mock(side_effect=AssertionError('unexpected read'))))
    result = inspect.unwrap(service.get_payment_entry)(dt, 'NAME', bank_amount=77, ignore_permissions=True)
    assert result is original.return_value
    original.assert_called_once_with(dt, 'NAME', bank_amount=77, ignore_permissions=True)


def test_payment_create_denial_precedes_supplemental_dunning_source_reads(monkeypatch):
    denied = Mock(side_effect=PermissionError('OWNED CREATE DENIAL'))
    get_doc = Mock(side_effect=AssertionError('unexpected source read'))
    monkeypatch.setattr(service, 'frappe', SimpleNamespace(has_permission=denied, get_doc=get_doc))
    monkeypatch.setattr(service, 'supports_advance_deduction_schema', lambda: True)
    with pytest.raises(PermissionError): inspect.unwrap(service.get_payment_entry)('Dunning', 'SOURCE')
    get_doc.assert_not_called()


def test_unattributed_native_payment_does_not_acquire_a_dunning_fraction_policy(monkeypatch):
    payment = frappe._dict(deductions=[frappe._dict(account='BANK-FEES', amount=3)],
        unallocated_amount='0.003')
    monkeypatch.setattr(service, 'frappe', SimpleNamespace(get_meta=Mock(side_effect=AssertionError('unexpected metadata')),
        get_doc=Mock(side_effect=AssertionError('unexpected source read'))))
    monkeypatch.setattr(service, 'supports_advance_deduction_schema', Mock(side_effect=AssertionError('unexpected schema read')))
    service.validate_fees(payment, lock=True)
    assert payment.unallocated_amount == '0.003'


@pytest.mark.parametrize('operation', ['validate_fees', 'restore_fee_links'])
def test_partial_schema_retains_native_validation_and_amendment_without_source_discovery(monkeypatch, operation):
    payment = frappe._dict(amended_from='CANCELLED', deductions=[frappe._dict(dunning=['INVALID-SHAPE'], amount=-6)],
        unallocated_amount='0.003')
    before = deepcopy(payment)
    monkeypatch.setattr(service, 'supports_advance_deduction_schema', lambda: False)
    monkeypatch.setattr(service, 'frappe', SimpleNamespace(
        get_doc=Mock(side_effect=AssertionError('unexpected source read')),
        has_permission=Mock(side_effect=AssertionError('unexpected supplemental permission')),
        get_meta=Mock(side_effect=AssertionError('unexpected ownership metadata'))))
    assert getattr(service, operation)(payment) is None
    assert payment == before


@pytest.mark.parametrize('native_before', [False, True])
def test_actual_payment_override_preserves_native_validation_then_rechecks_fees_before_submit(native_before):
    events = []
    class Parent:
        def validate(self): events.append('native-validate'); return 'VALIDATED'
    if native_before:
        def before(self): events.append('native-before'); return 'NATIVE'
        Parent.before_submit = before
    def verify(doc, *, lock=False): events.append(('fees', lock))
    path = Path(__file__).resolve().parents[2]/'overrides/payment_entry.py'
    node = next(row for row in ast.parse(path.read_bytes()).body if isinstance(row, ast.ClassDef))
    scope = dict(PaymentEntry=Parent, receivable_dunning_payment=SimpleNamespace(validate_fees=verify,
        restore_fee_links=lambda doc: events.append('restore')))
    exec(compile(ast.fix_missing_locations(ast.Module(body=[node], type_ignores=[])), str(path), 'exec'), scope)
    doc = scope['ZatcaPaymentEntry']()
    assert doc.validate() == 'VALIDATED'
    assert events == ['restore', 'native-validate', ('fees', False)]
    events.clear()
    assert doc.before_submit() == ('NATIVE' if native_before else None)
    assert events == (['native-before'] if native_before else [])+[('fees', True)]


@pytest.mark.parametrize('major', [15, 16])
def test_fallback_link_matches_actual_native_version_metadata_without_copying_paid_state(major):
    oracle = json.loads((Path(__file__).with_name('fixtures')/'dunning_payment_native_oracle.json').read_text())[str(major)]
    raw = (ROOTS[major]/'accounts/doctype/payment_entry_deduction/payment_entry_deduction.json').read_bytes()
    assert hashlib.sha256(raw).hexdigest() == oracle['deduction_meta_sha256']
    source = next((row for row in json.loads(raw)['fields'] if row['fieldname'] == 'dunning'), None)
    assert source == oracle['native_dunning_field']
    if major == 15: assert source is None
    else: assert (source['fieldtype'], source['options'], source['no_copy'], source['read_only']) == ('Link', 'Dunning', 1, 1)
