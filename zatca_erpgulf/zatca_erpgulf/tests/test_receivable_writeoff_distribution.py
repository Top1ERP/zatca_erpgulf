"""Independent prior cent allocator and exact native-slice transaction proof."""

from copy import deepcopy
from decimal import Decimal as D
import hashlib
from pathlib import Path

import pytest

from zatca_erpgulf.ksa_compliance.advance_ledger_budget import AdvanceLedgerBudgetError
from zatca_erpgulf.ksa_compliance.money_apportionment import apportion_money, apportion_rows
from zatca_erpgulf.zatca_erpgulf import receivable_writeoff_distribution as projection
from zatca_erpgulf.zatca_erpgulf.receivable_writeoff_posting import _tagged, TAG


def row(base, account, transaction, *, currency='SAR', account_currency='USD'):
    return dict(company='OWNED', account='AR', account_currency=account_currency,
        transaction_currency=currency, transaction_exchange_rate=1 if currency == 'SAR' else (
            abs(D(str(base))/D(str(transaction))).quantize(D('1e-9')) if transaction else D(4)),
        debit=max(D(str(base)), 0), credit=max(-D(str(base)), 0),
        debit_in_account_currency=max(D(str(account)), 0), credit_in_account_currency=max(-D(str(account)), 0),
        debit_in_transaction_currency=max(D(str(transaction)), 0), credit_in_transaction_currency=max(-D(str(transaction)), 0))


def test_default_cent_apportionment_is_identical_to_the_prior_pinned_allocator():
    path = Path(__file__).with_name('fixtures')/'money_apportionment_0b88195.py'
    source = path.read_bytes()
    assert hashlib.sha256(source).hexdigest() == '362f3ddb7df928c7a128758c3a29e4a4fdb72111d47d6f5c85295558a7e20591'
    previous = {}; exec(compile(source, str(path), 'exec'), previous)
    for cents in range(101):
        for weights in ([D(1), D(1)], [D(1), D(2), D(7)], [D(0), D(10)], [D('.001'), D('99999')]):
            total = D(cents)/100
            assert apportion_money(total, weights) == previous['apportion_money'](total, weights)


@pytest.mark.parametrize('precision', range(10))
def test_explicit_native_quantum_conserves_even_the_smallest_amount(precision):
    unit = D(1).scaleb(-precision)
    result = apportion_money(unit*7, [D(1), D(2), D(4)], quantum=unit)
    assert result == [unit, unit*2, unit*4] and sum(result) == unit*7


@pytest.mark.parametrize('bad', [True, D(0), D('-0.01'), D('.05'), D('1e-10'), D('10'), D('NaN')])
def test_invalid_quantum_cannot_silently_change_field_scale(bad):
    with pytest.raises(ValueError): apportion_money(D(1), [D(1)], quantum=bad)


@pytest.mark.parametrize('currency,transaction,expected', [('SAR', -359.19, [-179.59, -179.60]),
    ('USD', -115, [-57.5, -57.5]), ('EUR', -95.79, [-47.89, -47.90])])
def test_recorded_unit_uses_native_base_account_or_exact_third_unit_shares(currency, transaction, expected):
    source = row(-359.19, -115, transaction, currency=currency)
    children = [row(-179.59, -57.5, transaction, currency=currency),
        row(-179.60, -57.5, transaction, currency=currency)]
    original = deepcopy(children)
    projection.distribute([source], [children], company_currency='SAR', precision=2)
    assert [float(projection.vector(item)[2]) for item in children] == expected
    assert [projection.vector(item)[:2] for item in children] == [projection.vector(item)[:2] for item in original]


@pytest.mark.parametrize('fault', ['base-cent', 'account-cent', 'source-scale', 'wrong-side'])
def test_native_monetary_drift_or_unrepresentable_history_holds_before_any_transaction_update(fault):
    source = row(-359.19, -115, -359.19)
    children = [row(-179.59, -57.5, -359.19), row(-179.60, -57.5, -359.19)]
    precision = 2
    if fault == 'base-cent': children[0]['credit'] += D('.01')
    elif fault == 'account-cent': children[0]['credit_in_account_currency'] += D('.01')
    elif fault == 'source-scale': precision = 1
    else: children[0]['debit'] = D(1)
    before = deepcopy(children)
    with pytest.raises(AdvanceLedgerBudgetError): projection.distribute([source], [children], company_currency='SAR', precision=precision)
    assert children == before


def test_native_offset_axes_each_balance_without_residual_transaction_cents():
    sources = [row(-100, -25, -.01, currency='EUR'), row(-100, -25, -.01, currency='EUR'),
        row(200, 200, .02, currency='EUR', account_currency='SAR')]
    additions = []
    for source in sources:
        base, account, transaction = projection.vector(source)
        additions.append([dict(row(-base/2, -base/2, transaction, currency='EUR', account_currency='SAR'),
            account='OFFSET-'+str(axis), remarks='NATIVE-AXIS-'+str(axis)) for axis in range(2)])
    projection.offsets(sources, additions, company_currency='SAR', precision=2)
    assert [[projection.vector(item)[2] for item in rows] for rows in additions] == [[D('.01'), D(0)], [D(0), D('.01')], [D('-.01'), D('-.01')]]
    assert all(sum(projection.vector(rows[axis])[2] for rows in additions) == 0 for axis in range(2))


def test_source_tags_are_removed_from_inputs_and_native_copies_even_after_denial():
    sources = [row(-100, -25, -100)]
    returned = []
    def native(rows):
        returned.extend(deepcopy(rows)*2)
        return returned
    def deny(*args): raise AdvanceLedgerBudgetError('OWNED DENIAL')
    with pytest.raises(AdvanceLedgerBudgetError): _tagged(sources, native, deny)
    assert all(TAG not in item for item in [*sources, *returned])


@pytest.mark.parametrize('currency,transaction', [('SAR', -359.18), ('USD', -114.99)])
def test_same_currency_cannot_represent_different_recorded_amounts(currency, transaction):
    source = row(-359.19, -115, transaction, currency=currency)
    children = [row(-179.59, -57.5, transaction, currency=currency),
        row(-179.60, -57.5, transaction, currency=currency)]
    before = deepcopy(children)
    with pytest.raises(AdvanceLedgerBudgetError):
        projection.distribute([source], [children], company_currency='SAR', precision=2)
    assert children == before


@pytest.mark.parametrize('precision', range(10))
def test_matrix_keeps_each_source_and_each_axis_without_many_small_row_bias(precision):
    unit = D(1).scaleb(-precision)
    totals = [unit]*99
    result = apportion_rows(totals, [unit*33]*3, quantum=unit)
    assert [sum(values) for values in result] == totals
    assert [sum(values[axis] for values in result) for axis in range(3)] == [unit*33]*3
    assert all(value in (0, unit) for values in result for value in values)


@pytest.mark.parametrize('totals,targets', [([D(1)], [D('.99')]),
    ([D('.001')], [D('.001')]), ([D(-1)], [D(-1)])])
def test_invalid_matrix_margins_never_change_input_budgets(totals, targets):
    before = deepcopy((totals, targets))
    with pytest.raises(ValueError): apportion_rows(totals, targets)
    assert (totals, targets) == before


def test_fractional_offsets_conserve_multiple_positive_and_negative_sources_and_axes():
    sources = [row(-D('359.19'), -115, -D('359.19')),
        row(-D('562.22'), -180, -D('562.22')), row(300, 300, 300, account_currency='SAR'),
        row(D('621.41'), D('621.41'), D('621.41'), account_currency='SAR')]
    additions = []
    for source in sources:
        base, account, transaction = projection.vector(source)
        native = -float(base)/2
        additions.append([dict(row(native, native, transaction, account_currency='SAR'),
            account='OFFSET-'+str(axis), remarks='NATIVE-AXIS-'+str(axis)) for axis in range(2)])
    projection.offsets(sources, additions, company_currency='SAR', precision=2)
    assert [[projection.vector(item)[0] for item in rows] for rows in additions] == [
        [D('179.60'), D('179.59')], [D('281.11'), D('281.11')],
        [D('-150.00'), D('-150.00')], [D('-310.71'), D('-310.70')]]
    assert all(sum(projection.vector(rows[axis])[0] for rows in additions) == 0 for axis in range(2))
    assert [sum(projection.vector(item)[0] for item in rows) for rows in additions] == [
        -projection.vector(source)[0] for source in sources]


def test_declared_native_rounding_residue_is_conserved_without_changing_unknown_slices():
    def native_round(value, precision=None):
        from decimal import ROUND_HALF_UP
        result = D(str(value))
        return float(result.quantize(D(1).scaleb(-precision), rounding=ROUND_HALF_UP)) if precision is not None else float(result)
    source = row(-359.19, -115, -359.19)
    children = [dict(row(-179.60, -57.5, -359.19), cost_center='A'),
        dict(row(-179.60, -57.5, -359.19), cost_center='B')]
    projection.distribute([source], [children], company_currency='SAR', precision=2,
        allocations=[[('A', 50.0), ('B', 50.0)]], round_field=native_round)
    assert [projection.vector(item) for item in children] == [
        (D('-179.60'), D('-57.5'), D('-179.60')), (D('-179.59'), D('-57.5'), D('-179.59'))]


def test_altered_native_slice_is_not_disguised_as_a_rounding_residue():
    def native_round(value, precision=None):
        from decimal import ROUND_HALF_UP
        result = D(str(value))
        return float(result.quantize(D(1).scaleb(-precision), rounding=ROUND_HALF_UP)) if precision is not None else float(result)
    source = row(-359.19, -115, -359.19)
    children = [dict(row(-179.61, -57.5, -359.19), cost_center='A'),
        dict(row(-179.60, -57.5, -359.19), cost_center='B')]
    before = deepcopy(children)
    with pytest.raises(AdvanceLedgerBudgetError):
        projection.distribute([source], [children], company_currency='SAR', precision=2,
            allocations=[[('A', 50.0), ('B', 50.0)]], round_field=native_round)
    assert children == before


def test_already_conserved_bankers_slices_keep_their_native_four_fields():
    def native_round(value, precision=None):
        from decimal import ROUND_HALF_EVEN
        result = D(str(value))
        return float(result.quantize(D(1).scaleb(-precision), rounding=ROUND_HALF_EVEN)) if precision is not None else float(result)
    source = row(.04, .04, .04, account_currency='SAR')
    children = [dict(row(.02, .02, .04, account_currency='SAR'), cost_center=name) for name in ('A', 'B')]
    projection.distribute([source], [children], company_currency='SAR', precision=2,
        allocations=[[('A', 62.5), ('B', 37.5)]], round_field=native_round)
    assert [projection.vector(item) for item in children] == [(D('.02'), D('.02'), D('.02'))]*2


def test_noncanonical_native_offset_intermediate_is_rejected_without_partial_correction():
    sources = [row(-359.19, -115, -359.19), row(359.19, 359.19, 359.19, account_currency='SAR')]
    additions = [[dict(row(-float(projection.vector(source)[0])/2,
        -float(projection.vector(source)[0])/2, 0, account_currency='SAR'),
        account='OFFSET-'+str(axis), remarks='AXIS-'+str(axis)) for axis in range(2)] for source in sources]
    additions[0][0]['debit'] += D('.001')
    before = deepcopy(additions)
    with pytest.raises(AdvanceLedgerBudgetError): projection.offsets(sources, additions, company_currency='SAR', precision=2)
    assert additions == before
