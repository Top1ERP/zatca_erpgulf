"""Recorded vectors conserve each currency and dimension, not just map balance."""

from decimal import Decimal as D, localcontext

import pytest

from zatca_erpgulf.ksa_compliance.advance_ledger_budget import (
    AdvanceLedgerBudgetError, ComponentKey, LedgerMovement,
    plan_component_release, remaining_components,
)


def key(role, *, currency='SAR', cost='COST', account=None):
    return ComponentKey(role, account or role.upper(), currency,
        (('cost_center', cost), ('project', None), ('finance_book', None)))


def movement(role, base, transaction, *, currency='SAR', cost='COST', account=None):
    return LedgerMovement(key(role, currency=currency, cost=cost, account=account),
        D(base), D(base if currency == 'SAR' else transaction), D(transaction))


def original(*, split=False, party='USD'):
    income = [movement('income', '312.35', '100', cost=cost) for cost in ('C1', 'C2')] if split else [
        movement('income', '624.70', '200')]
    return tuple(income + [movement('vat', '93.70', '30'),
        movement('receivable', '-718.39', '-230', currency=party),
        movement('rounding', '-.01', '0')])


def plan(pool, used=(), *, net='100', vat='15', gross='115', **kwargs):
    return plan_component_release(pool, used, net=D(net), vat=D(vat), gross=D(gross),
        company_currency='SAR', transaction_currency='USD', **kwargs)


def role_base(rows, role):
    return sum((row.base for row in rows if row.key.role == role), D(0))


@pytest.mark.parametrize('party', ['SAR', 'USD'])
@pytest.mark.parametrize('split', [False, True])
def test_two_partial_releases_close_every_original_component(party, split):
    pool = original(split=split, party=party)
    first = plan(pool)
    second = plan(pool, first)
    assert role_base(first, 'receivable') == D('-359.20')
    assert role_base(second, 'receivable') == D('-359.19')
    assert role_base(first, 'income') == D('312.36' if split else '312.35')
    assert role_base(second, 'income') == D('312.34' if split else '312.35')
    assert role_base(first, 'rounding') == D('-.01' if split else '0')
    assert role_base(second, 'rounding') == D('0' if split else '-.01')
    assert all(row.base == row.account == row.transaction == 0 for row in remaining_components(
        pool, first+second, company_currency='SAR', transaction_currency='USD'))


@pytest.mark.parametrize('party', ['SAR', 'USD'])
def test_recorded_old_partial_can_close_without_recomputing_it(party):
    pool = original(split=True, party=party)
    previous = tuple([movement('income', '156.17', '50', cost=cost) for cost in ('C1', 'C2')] + [
        movement('vat', '46.85', '15'), movement('receivable', '-359.20', '-115', currency=party),
        movement('rounding', '.01', '0')])
    last = plan(pool, previous)
    assert role_base(last, 'income') == D('312.36')
    assert role_base(last, 'vat') == D('46.85')
    assert role_base(last, 'receivable') == D('-359.19')
    assert role_base(last, 'rounding') == D('-.02')
    assert all(row.base == row.account == row.transaction == 0 for row in remaining_components(
        pool, previous+last, company_currency='SAR', transaction_currency='USD'))


@pytest.mark.parametrize('party', ['SAR', 'USD'])
@pytest.mark.parametrize('split', [False, True])
def test_two_partial_returns_reverse_exact_recorded_allocation(party, split):
    issued = plan(original(split=split, party=party))
    pool = tuple(row.negate() for row in issued)
    first = plan(pool, net='50', vat='7.50', gross='57.50', direction=-1, rounding_key=key('rounding'))
    last = plan(pool, first, net='50', vat='7.50', gross='57.50', direction=-1, rounding_key=key('rounding'))
    assert all(row.base == row.account == row.transaction == 0 for row in remaining_components(
        pool, first+last, company_currency='SAR', transaction_currency='USD', direction=-1))


@pytest.mark.parametrize('count', [2, 4, 10, 200])
def test_many_partial_requests_cannot_drift_by_a_cent(count):
    pool = original(split=True)
    used = ()
    for _ in range(count):
        used += plan(pool, used, net=str(D('200')/count), vat=str(D('30')/count),
            gross=str(D('230')/count))
    assert all(row.base == row.account == row.transaction == 0 for row in remaining_components(
        pool, used, company_currency='SAR', transaction_currency='USD'))


def test_apportion_remaining_components_does_not_subtract_hamilton_totals():
    pool = tuple(movement('income', '.01', '.01', cost='C'+str(index)) for index in range(4)) + (
        movement('receivable', '-.04', '-.04'),)
    first = plan(pool, net='.02', vat='0', gross='.02')
    second = plan(pool, first, net='.02', vat='0', gross='.02')
    assert [(row.key.dimensions[0][1], row.transaction) for row in first if row.key.role == 'income'] == [
        ('C0', D('.01')), ('C1', D('.01'))]
    assert [(row.key.dimensions[0][1], row.transaction) for row in second if row.key.role == 'income'] == [
        ('C2', D('.01')), ('C3', D('.01'))]


def test_full_closure_retains_old_and_new_rounding_dimensions():
    pool = original(split=True)
    previous = tuple([movement('income', '156.17', '50', cost=cost) for cost in ('C1', 'C2')] + [
        movement('vat', '46.85', '15'), movement('receivable', '-359.20', '-115', currency='USD'),
        movement('rounding', '.01', '0', cost='NEW')])
    last = plan(pool, previous)
    assert {(row.key.dimensions[0][1], row.base) for row in last if row.key.role == 'rounding'} == {
        ('COST', D('-.01')), ('NEW', D('-.01'))}


def test_foreign_income_account_keeps_transaction_account_amount():
    pool = original()
    pool = (movement('income', '624.70', '200', currency='USD'), *pool[1:])
    first = plan(pool)
    row = next(row for row in first if row.key.role == 'income')
    assert (row.base, row.account, row.transaction) == (D('312.35'), D('100'), D('100'))


def test_planning_is_independent_of_ambient_decimal_precision():
    pool = original(split=True)
    with localcontext() as context:
        context.prec = 3
        first = plan(pool)
        last = plan(pool, first)
    assert role_base(first+last, 'receivable') == D('-718.39')


@pytest.mark.parametrize('change', ['income', 'vat', 'receivable'])
def test_target_cannot_overdraw_any_recorded_transaction_pool(change):
    values = dict(net='200', vat='30', gross='230')
    values[dict(income='net', vat='vat', receivable='gross')[change]] = str(
        D(values[dict(income='net', vat='vat', receivable='gross')[change]]) + D('.01'))
    with pytest.raises(AdvanceLedgerBudgetError, match='advance_component_overdrawn'):
        plan(original(), **values)


def test_excess_return_cannot_restore_more_than_the_original_pool():
    pool = original()
    used = tuple(row.negate() for row in plan(pool))
    with pytest.raises(AdvanceLedgerBudgetError, match='advance_component_overdrawn'):
        plan(pool, used)


def test_unknown_nonrounding_history_requires_review():
    previous = plan(original())
    changed = tuple(LedgerMovement(key('income', account='OTHER'), row.base, row.account, row.transaction)
        if row.key.role == 'income' else row for row in previous)
    with pytest.raises(AdvanceLedgerBudgetError, match='advance_component_unknown'):
        plan(original(), changed)


def test_missing_original_or_currency_disagreement_cannot_use_current_rate():
    with pytest.raises(AdvanceLedgerBudgetError, match='advance_component_original_missing'):
        plan(())
    pool = original()
    bad = LedgerMovement(pool[0].key, pool[0].base, pool[0].account+D('.01'), pool[0].transaction)
    with pytest.raises(AdvanceLedgerBudgetError, match='advance_component_account_currency'):
        plan((bad, *pool[1:]))


def test_missing_transaction_rounding_cannot_be_filled_from_base_roundoff():
    with pytest.raises(AdvanceLedgerBudgetError, match='advance_component_rounding'):
        plan(original(), net='100', vat='15', gross='115.01')
