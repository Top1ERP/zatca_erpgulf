"""Recorded vectors conserve each currency and dimension, not just map balance."""

from decimal import Decimal as D, localcontext
from fractions import Fraction
import hashlib
from pathlib import Path

import pytest
from zatca_erpgulf.ksa_compliance import advance_ledger_budget as ledger_budget
from zatca_erpgulf.ksa_compliance.money_apportionment import round_cent_shares

from zatca_erpgulf.ksa_compliance.advance_ledger_budget import (
    AdvanceLedgerBudgetError, ComponentKey, LedgerMovement,
    plan_component_release, remaining_components, plan_collected_cash_transfer,
    plan_collected_cash_reversal, SettlementPart, plan_settlement_resources,
    plan_settlement_resources_reversal,
    bridge_receivable, SettlementTarget,
)


def cash_plan(pool, consumed=(), gross='115', *, direction=1):
    return plan_collected_cash_transfer(pool, consumed, gross=D(gross),
        company_currency='SAR', transaction_currency='USD', direction=direction)


@pytest.mark.parametrize('party', ['SAR', 'USD'])
def test_collected_cash_preserves_its_last_recorded_base_cent(party):
    cash = (movement('receivable', '-718.39', '-230', currency=party),)
    first = cash_plan(cash)
    second = cash_plan(cash, first)
    assert first[0].base == D('-359.20') and second[0].base == D('-359.19')
    assert first[0].account == (D('-359.20') if party == 'SAR' else D(-115))
    assert second[0].account == (D('-359.19') if party == 'SAR' else D(-115))
    assert sum(row.base for row in first+second) == cash[0].base
    assert cash_plan(cash, first+second) == ()


@pytest.mark.parametrize('party', ['SAR', 'USD'])
@pytest.mark.parametrize('cash', ['0', '50', '115', '230'])
def test_fiscal_release_cannot_supply_missing_actual_cash(party, cash):
    amount = D(cash)
    base = (amount*D('3.123456')).quantize(D('.01'), rounding='ROUND_HALF_UP')
    pool = (movement('receivable', str(-base), str(-amount), currency=party),) if amount else ()
    observed = cash_plan(pool)
    assert sum((row.transaction for row in observed), D(0)) == -min(amount, D(115))
    assert all(row.key.role == 'receivable' for row in observed)


@pytest.mark.parametrize('party', ['SAR', 'USD'])
def test_partial_cash_returns_reverse_the_recorded_transfer_not_a_new_rate(party):
    original = (movement('receivable', '-359.19', '-115', currency=party),)
    pool = tuple(row.negate() for row in original)
    first = cash_plan(pool, gross='57.50', direction=-1)
    last = cash_plan(pool, first, gross='57.50', direction=-1)
    assert first[0].base == D('179.60') and last[0].base == D('179.59')
    assert sum(row.base for row in first+last) == D('359.19')
    assert cash_plan(pool, first+last, direction=-1) == ()


def test_recorded_cash_return_restores_availability_without_changing_the_original():
    pool = (movement('receivable', '-718.39', '-230', currency='USD'),)
    first = cash_plan(pool)
    returned = tuple(row.negate() for row in first)
    assert cash_plan(pool, first+returned) == first
    assert pool[0].base == D('-718.39')


def test_collected_cash_keeps_dimension_keys_and_deterministic_cent_shares():
    pool = tuple(movement('receivable', '-.01', '-.01', currency='USD', cost=cost) for cost in ('C2', 'C1'))
    first = cash_plan(pool, gross='.01')
    last = cash_plan(pool, first, gross='.01')
    assert first[0].key.dimensions[0] == ('cost_center', 'C1')
    assert last[0].key.dimensions[0] == ('cost_center', 'C2')


@pytest.mark.parametrize('fault', ['overdrawn', 'unknown', 'role', 'currency', 'account', 'base-tail', 'return-sign'])
def test_invalid_cash_attribution_is_not_fixed_by_a_fiscal_budget(fault):
    pool = (movement('receivable', '-718.39', '-230', currency='USD'),)
    consumed, direction = (), 1
    if fault == 'overdrawn': consumed = (movement('receivable', '-800', '-240', currency='USD'),)
    elif fault == 'unknown': consumed = (movement('receivable', '-1', '-1', currency='USD', cost='OTHER'),)
    elif fault == 'role': pool = (movement('vat', '-1', '-1', currency='USD'),)
    elif fault == 'currency': pool = (movement('receivable', '-1', '-1', currency='EUR'),)
    elif fault == 'account': pool = (LedgerMovement(key('receivable', currency='USD'), D('-1'), D('-2'), D('-1')),)
    elif fault == 'base-tail': pool = (movement('receivable', '-.01', '0', currency='USD'),)
    else: direction = -1
    with pytest.raises(AdvanceLedgerBudgetError): cash_plan(pool, consumed, direction=direction)


@pytest.mark.parametrize('value', [1, True, D('-1'), D('.001'), D('NaN'), D('Infinity'), D('1E70')])
def test_cash_target_requires_exact_nonnegative_decimal_cents(value):
    with pytest.raises(AdvanceLedgerBudgetError, match='advance_cash_target'):
        plan_collected_cash_transfer((), (), gross=value, company_currency='SAR', transaction_currency='USD')


def test_cash_plan_is_independent_of_the_process_decimal_precision():
    pool = (movement('receivable', '-718.39', '-230', currency='USD'),)
    expected = cash_plan(pool)
    with localcontext() as context:
        context.prec = 3
        assert cash_plan(pool) == expected


@pytest.mark.parametrize('party', ['SAR', 'USD'])
@pytest.mark.parametrize('funded,gross,base', [('50', '115', '156.17'), ('.01', '.03', '.03'), ('115', '115', '359.19')])
def test_fiscal_returns_reverse_only_their_actual_funded_share(party, funded, gross, base):
    original = (movement('receivable', '-'+base, '-'+funded, currency=party),)
    requested = (D(gross)/2).quantize(D('.01'), rounding='ROUND_HALF_UP')
    first = plan_collected_cash_reversal(original, (), gross=requested,
        original_fiscal_gross=D(gross), reversed_fiscal_gross=D(0), company_currency='SAR', transaction_currency='USD')
    last = plan_collected_cash_reversal(original, first, gross=D(gross)-requested,
        original_fiscal_gross=D(gross), reversed_fiscal_gross=requested, company_currency='SAR', transaction_currency='USD')
    assert sum(row.transaction for row in first+last) == D(funded)
    assert sum(row.base for row in first+last) == D(base)
    if funded == '50': assert first[0].transaction == D(25) and first[0].base == D('78.09')


@pytest.mark.parametrize('original,reversed_fiscal,requested', [('0', '0', '0'), ('115', '116', '0'),
    ('115', '0', '116'), ('115', '115', '0'), ('115', '0', '-1')])
def test_cash_reversal_requires_a_consistent_fiscal_and_actual_cash_budget(original, reversed_fiscal, requested):
    issued = (movement('receivable', '-156.17', '-50', currency='USD'),)
    with pytest.raises(AdvanceLedgerBudgetError):
        plan_collected_cash_reversal(issued, (), gross=D(requested), original_fiscal_gross=D(original),
            reversed_fiscal_gross=D(reversed_fiscal), company_currency='SAR', transaction_currency='USD')


@pytest.mark.parametrize('previous_fiscal,previous_cash', [('0', '25'), ('114', '0')])
def test_recorded_cash_reversal_cannot_exceed_its_prior_or_remaining_fiscal_portion(previous_fiscal, previous_cash):
    original = (movement('receivable', '-50', '-50', currency='USD'),)
    previous = (movement('receivable', previous_cash, previous_cash, currency='USD'),)
    with pytest.raises(AdvanceLedgerBudgetError, match='advance_cash_reversal_overdrawn'):
        plan_collected_cash_reversal(original, previous, gross=D(1), original_fiscal_gross=D(115),
            reversed_fiscal_gross=D(previous_fiscal), company_currency='SAR', transaction_currency='USD')


def resource_plan(pool, consumed=(), gross='115'):
    return plan_settlement_resources(pool, consumed, gross=D(gross),
        company_currency='SAR', transaction_currency='USD')


def joined_parts(*parts):
    return tuple(SettlementPart(kind, tuple(row for group in parts for part in group if part.kind == kind
        for row in part.movements)) for kind in ('cash', 'write_off'))


@pytest.mark.parametrize('party', ['SAR', 'USD'])
def test_cash_and_write_off_share_a_single_target_and_close_their_own_recorded_vectors(party):
    pool = (SettlementPart('cash', (movement('receivable', '-702.79', '-225', currency=party),)),
        SettlementPart('write_off', (movement('receivable', '-15.61', '-5', currency=party),)))
    first = resource_plan(pool)
    last = resource_plan(pool, first)
    assert [(part.kind, sum(row.transaction for row in part.movements)) for part in first] == [
        ('cash', D('-112.50')), ('write_off', D('-2.50'))]
    for kind in ('cash', 'write_off'):
        expected = tuple(row for part in pool if part.kind == kind for row in part.movements)
        actual = tuple(row for part in joined_parts(first, last) if part.kind == kind for row in part.movements)
        from zatca_erpgulf.ksa_compliance.advance_ledger_budget import require_same_recorded_release
        require_same_recorded_release(expected, actual)
    assert resource_plan(pool, joined_parts(first, last)) == ()
    assert resource_plan(tuple(reversed(pool))) == first


@pytest.mark.parametrize('cash,write_off', [('.01', '.01'), ('.01', '.02'), ('.02', '.03'), ('50', '5')])
@pytest.mark.parametrize('party', ['SAR', 'USD'])
def test_fiscal_returns_round_total_funding_once_before_sharing_cash_and_write_off(cash, write_off, party):
    original = (SettlementPart('cash', (movement('receivable', '-'+cash, '-'+cash, currency=party),)),
        SettlementPart('write_off', (movement('receivable', '-'+write_off, '-'+write_off, currency=party),)))
    fiscal = D(cash)+D(write_off)
    previous, fiscal_used = (), D(0)
    # One-cent fiscal returns include the .01cash+.01writeoff counterexample.
    # Every return must preserve its own total, then close each separate pool.
    steps = [D('.01')]*(int(fiscal*100) if fiscal < 1 else 2)
    if fiscal >= 1: steps.append(fiscal-sum(steps))
    for requested in steps:
        result = plan_settlement_resources_reversal(original, previous, gross=requested,
            original_fiscal_gross=fiscal, reversed_fiscal_gross=fiscal_used,
            company_currency='SAR', transaction_currency='USD')
        assert sum((row.transaction for part in result for row in part.movements), D(0)) == requested
        previous, fiscal_used = joined_parts(previous, result), fiscal_used+requested
    assert [(part.kind, sum(row.transaction for row in part.movements)) for part in previous] == [
        ('cash', D(cash)), ('write_off', D(write_off))]


def test_underfunded_resource_returns_do_not_mistake_write_off_for_cash():
    original = (SettlementPart('cash', (movement('receivable', '-156.17', '-50', currency='USD'),)),
        SettlementPart('write_off', (movement('receivable', '-15.61', '-5', currency='USD'),)))
    first = plan_settlement_resources_reversal(original, (), gross=D('57.50'),
        original_fiscal_gross=D(115), reversed_fiscal_gross=D(0), company_currency='SAR', transaction_currency='USD')
    last = plan_settlement_resources_reversal(original, first, gross=D('57.50'),
        original_fiscal_gross=D(115), reversed_fiscal_gross=D('57.50'), company_currency='SAR', transaction_currency='USD')
    assert [(part.kind, sum(row.transaction for row in part.movements)) for part in first] == [
        ('cash', D(25)), ('write_off', D('2.50'))]
    assert sum(row.base for part in first+last for row in part.movements) == D('171.78')


@pytest.mark.parametrize('fault', ['duplicate', 'unknown', 'cross-kind', 'foreign-key', 'negative', 'list', 'not-part'])
def test_resource_labels_and_consumption_cannot_supply_new_funding(fault):
    cash = SettlementPart('cash', (movement('receivable', '-1', '-1', currency='USD'),))
    pool, consumed = (cash,), ()
    with pytest.raises(AdvanceLedgerBudgetError):
        if fault == 'duplicate': pool = (cash, cash)
        elif fault == 'unknown': pool = (SettlementPart('loyalty', cash.movements),)
        elif fault == 'cross-kind': consumed = (SettlementPart('write_off', cash.movements),)
        elif fault == 'foreign-key': consumed = (SettlementPart('cash', (
            movement('receivable', '-1', '-1', currency='USD', cost='OTHER'),)),)
        elif fault == 'negative': pool = (SettlementPart('cash', tuple(row.negate() for row in cash.movements)),)
        elif fault == 'list': pool = [cash]
        else: pool = (object(),)
        resource_plan(pool, consumed)


def test_resource_planning_ignores_ambient_decimal_precision():
    pool = (SettlementPart('cash', (movement('receivable', '-702.79', '-225', currency='USD'),)),
        SettlementPart('write_off', (movement('receivable', '-15.61', '-5', currency='USD'),)))
    expected = resource_plan(pool)
    with localcontext() as context:
        context.prec = 3
        assert resource_plan(pool) == expected


def key(role, *, currency='SAR', cost='COST', account=None):
    return ComponentKey(role, account or role.upper(), currency,
        (('cost_center', cost), ('project', None), ('finance_book', None)))


def movement(role, base, transaction, *, currency='SAR', cost='COST', account=None):
    return LedgerMovement(key(role, currency=currency, cost=cost, account=account),
        D(base), D(base if currency == 'SAR' else transaction), D(transaction))


@pytest.mark.parametrize('source_currency', ['SAR', 'USD'])
@pytest.mark.parametrize('target_currency', ['SAR', 'USD'])
@pytest.mark.parametrize('direction', [1, -1])
def test_account_bridge_conserves_both_recorded_vectors_and_roundtrips_exactly(
        source_currency, target_currency, direction):
    source = movement('receivable', '-359.20', '-115', currency=source_currency, account='ORIGINAL')
    if direction == -1: source = source.negate()
    target = bridge_receivable(source, account='FINAL', currency=target_currency,
        company_currency='SAR', transaction_currency='USD')
    assert target.base == source.base and target.transaction == source.transaction
    assert target.account == (source.base if target_currency == 'SAR' else source.transaction)
    assert target.key.account == 'FINAL' and target.key.dimensions == source.key.dimensions
    assert bridge_receivable(target, account='ORIGINAL', currency=source_currency,
        company_currency='SAR', transaction_currency='USD') == source


@pytest.mark.parametrize('fault', ['source-currency', 'target-currency', 'source-account-amount', 'role', 'account', 'type'])
def test_account_bridge_never_converts_an_unknown_currency_or_inconsistent_source(fault):
    source = movement('receivable', '-359.20', '-115', currency='USD')
    account, currency = 'FINAL', 'SAR'
    if fault == 'source-currency': source = movement('receivable', '-359.20', '-115', currency='EUR')
    elif fault == 'target-currency': currency = 'EUR'
    elif fault == 'source-account-amount': source = LedgerMovement(source.key, source.base, D(-116), source.transaction)
    elif fault == 'role': source = movement('vat', '-359.20', '-115')
    elif fault == 'account': account = None
    else: source = object()
    with pytest.raises(AdvanceLedgerBudgetError, match='advance_settlement_account_bridge'):
        bridge_receivable(source, account=account, currency=currency, company_currency='SAR', transaction_currency='USD')


@pytest.mark.parametrize('field,value', [('name', None), ('name', ''), ('account', True),
    ('currency', ' SAR'), ('account', 'x'*141)])
def test_target_descriptor_requires_bounded_exact_identity(field, value):
    values = dict(name='FINAL', account='AR2', currency='SAR')
    values[field] = value
    with pytest.raises(AdvanceLedgerBudgetError, match='advance_settlement_target'):
        SettlementTarget(**values)


def test_account_bridge_is_independent_of_ambient_decimal_precision():
    source = movement('receivable', '-359.20', '-115', currency='USD')
    with localcontext() as context:
        context.prec = 3
        result = bridge_receivable(source, account='AR2', currency='SAR', company_currency='SAR', transaction_currency='USD')
    assert result.account == D('-359.20') and result.transaction == D(-115)


def previous_base_planner():
    content = (Path(__file__).with_name('fixtures')/'advance_settlement_base_933b943.py').read_bytes()
    assert hashlib.sha256(content).hexdigest() == 'd18891ef53ab6896a711622f05bf1680dfece5fbc2cacc5c0f698fc4c8edf580'
    namespace = dict(vars(ledger_budget))
    exec(compile(content, 'frozen-settlement-base/933b943', 'exec'), namespace)
    return namespace['plan_settlement_resources']


@pytest.mark.parametrize('currency', ['USD', 'SAR'])
def test_funded_return_rounds_recorded_base_once_across_cash_and_write_off(currency):
    original = (SettlementPart('cash', (movement('receivable', '-351.39', '-112.50', currency=currency),)),
        SettlementPart('write_off', (movement('receivable', '-7.81', '-2.50', currency=currency),)))
    pool = tuple(SettlementPart(part.kind, tuple(row.negate() for row in part.movements)) for part in original)
    old = previous_base_planner()(pool, (), gross=D('57.50'), direction=-1,
        company_currency='SAR', transaction_currency='USD')
    first = plan_settlement_resources_reversal(original, (), gross=D('57.50'), original_fiscal_gross=D(115),
        reversed_fiscal_gross=D(0), company_currency='SAR', transaction_currency='USD')
    last = plan_settlement_resources_reversal(original, first, gross=D('57.50'), original_fiscal_gross=D(115),
        reversed_fiscal_gross=D('57.50'), company_currency='SAR', transaction_currency='USD')
    assert sum(row.base for part in old for row in part.movements) == D('179.61')
    assert [row.base for part in first for row in part.movements] == [D('175.70'), D('3.90')]
    assert [row.base for part in last for row in part.movements] == [D('175.69'), D('3.91')]
    # A recorded old first half is kept, and its exact last remaining base closes.
    old_last = plan_settlement_resources_reversal(original, old, gross=D('57.50'), original_fiscal_gross=D(115),
        reversed_fiscal_gross=D('57.50'), company_currency='SAR', transaction_currency='USD')
    assert sum(row.base for part in old_last for row in part.movements) == D('179.59')


@pytest.mark.parametrize('direction', [1, -1])
def test_single_resource_dimensions_use_the_same_joint_base_cent_rule(direction):
    pool = tuple(movement('receivable', '-.01', '-.02', currency='USD', cost=cost) for cost in ('C1', 'C2'))
    if direction == -1: pool = tuple(row.negate() for row in pool)
    one = plan_collected_cash_transfer(pool, (), gross=D('.02'), company_currency='SAR', transaction_currency='USD', direction=direction)
    many = plan_settlement_resources((SettlementPart('cash', pool),), (), gross=D('.02'),
        company_currency='SAR', transaction_currency='USD', direction=direction)
    assert one == many[0].movements
    assert sum(row.base for row in one) == D('-.01')*direction
    last = plan_collected_cash_transfer(pool, one, gross=D('.02'), company_currency='SAR', transaction_currency='USD', direction=direction)
    assert sum(row.base for row in last) == D('-.01')*direction


def test_exact_cent_shares_keep_whole_source_amounts_and_half_up_boundaries():
    assert round_cent_shares([Fraction(100000), Fraction(26, 100), Fraction(26, 100)]) == [100000, 1, 0]
    assert round_cent_shares([Fraction(1, 2), Fraction(1, 2)]) == [1, 0]
    assert round_cent_shares([Fraction(1, 2)-Fraction(1, 10**80)]) == [0]
    assert round_cent_shares([Fraction(1, 2)+Fraction(1, 10**80)]) == [1]
    assert round_cent_shares([]) == []


@pytest.mark.parametrize('share', [1, D('.5'), Fraction(-1, 2), None])
def test_exact_cent_share_reader_rejects_nonfraction_or_negative_values(share):
    with pytest.raises(ValueError, match='money_cent_shares'):
        round_cent_shares([share])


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
