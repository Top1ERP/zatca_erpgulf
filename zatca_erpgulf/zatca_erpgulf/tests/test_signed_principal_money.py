"""Conserved signed principal cents, with default positive contracts intact."""

from decimal import Decimal as D, localcontext
import itertools
import pytest

from zatca_erpgulf.ksa_compliance.money_apportionment import apportion_money, apportion_signed_money
from zatca_erpgulf.ksa_compliance.advance_ledger_budget import (
    AdvanceLedgerBudgetError, ComponentKey, LedgerMovement, principal_offset_keys,
    plan_component_release, remaining_components,
)


@pytest.mark.parametrize('weights', [(D(2), D('-.20')), (D('.01'), D('.02'), D('-.01')),
    (D('.05'), D('-.03'), D('.02')), (D(1), D(1), D('-.25'), D('-.10'))])
def test_every_cent_target_preserves_sign_capacity_total_and_full_closure(weights):
    available = sum(weights)
    for units in range(int(available*100)+1):
        total = D(units)/100
        result = apportion_signed_money(total, weights)
        assert sum(result) == total
        assert all(value == value.quantize(D('.01')) and value*weight >= 0 and abs(value) <= abs(weight)
            for value, weight in zip(result, weights))
        assert result == apportion_signed_money(total, weights)
    assert apportion_signed_money(available, weights) == list(weights)


@pytest.mark.parametrize('weights', tuple(itertools.product((D(0), D('.01'), D('.03')), repeat=3)))
def test_all_positive_cent_outcomes_keep_the_existing_allocator(weights):
    for units in range(int(sum(weights)*100)+1):
        total = D(units)/100
        assert apportion_signed_money(total, weights) == apportion_money(total, weights)


@pytest.mark.parametrize('precision', [3, 28, 160])
def test_exact_signed_budget_is_independent_of_process_decimal_precision(precision):
    with localcontext() as context:
        context.prec = precision
        values = apportion_signed_money(D('61728.39'), [D('123476.78'), D('-20.00')])
    assert values == [D('61738.39'), D('-10.00')]


@pytest.mark.parametrize('total,weights', [(D(1), [D('-.01')]), (D(1), [D(1), D(-1)]),
    (D(2), [D(2), D(-1)]), (D('-.01'), [D(2), D(-1)]),
    (D('.001'), [D(2), D(-1)]), (D(1), [D(2), D('-.001')]),
    (D('NaN'), [D(1)]), (D(1), [True])])
def test_unproved_scale_sign_or_capacity_is_not_normalized(total, weights):
    with pytest.raises(ValueError): apportion_signed_money(total, weights)


def pool(currency='SAR'):
    def row(account, role, base, transaction):
        return LedgerMovement(ComponentKey(role, account, currency if role == 'receivable' else 'SAR'),
            D(base), D(transaction) if role == 'receivable' and currency != 'SAR' else D(base), D(transaction))
    return (row('DEFERRED', 'income', '750.00', '200.00'),
        row('OFFSET', 'income', '-75.00', '-20.00'), row('VAT', 'vat', '101.25', '27.00'),
        row('AR', 'receivable', '-776.25', '-207.00'))


def test_only_declared_net_negative_principal_keys_gain_an_offset_projection():
    original = pool('USD')
    offsets = principal_offset_keys(original, {'OFFSET'})
    assert offsets == frozenset([original[1].key])
    assert not principal_offset_keys(original, set())
    with pytest.raises(AdvanceLedgerBudgetError, match='advance_component_overdrawn'):
        remaining_components(original, [], company_currency='SAR', transaction_currency='USD')
    with pytest.raises(AdvanceLedgerBudgetError, match='advance_component_offsets'):
        remaining_components(original, [], company_currency='SAR', transaction_currency='USD',
            principal_offsets={original[2].key})


def test_two_signed_partial_releases_close_actual_base_account_and_transaction_vectors():
    original = pool('USD')
    arguments = dict(company_currency='SAR', transaction_currency='USD',
        principal_offsets=principal_offset_keys(original, {'OFFSET'}))
    first = plan_component_release(original, [], net=D(90), vat=D('13.50'), gross=D('103.50'), **arguments)
    last = plan_component_release(original, first, net=D(90), vat=D('13.50'), gross=D('103.50'), **arguments)
    assert next(row for row in first if row.key.account == 'OFFSET').transaction == -10
    assert next(row for row in first if row.key.account == 'VAT').base == D('50.63')
    assert next(row for row in last if row.key.account == 'VAT').base == D('50.62')
    assert all(not any((row.base, row.account, row.transaction)) for row in
        remaining_components(original, (*first, *last), **arguments))
    reversed_pool = tuple(row.negate() for row in first)
    reverse = plan_component_release(reversed_pool, [], net=D(90), vat=D('13.50'), gross=D('103.50'),
        direction=-1, **arguments)
    assert reverse == reversed_pool


def test_a_positive_merged_income_allowance_key_keeps_its_positive_contract():
    key = ComponentKey('income', 'SAME', 'SAR')
    original = [LedgerMovement(key, D(200), D(200), D(200)), LedgerMovement(key, D(-20), D(-20), D(-20))]
    assert not principal_offset_keys(original, {'SAME'})


def test_vat_cannot_cover_net_principal_overdrawn_within_individual_key_capacities():
    original = pool('USD')
    def movement(account, transaction, base):
        key = next(row.key for row in original if row.key.account == account)
        return LedgerMovement(key, D(base), D(transaction) if key.currency == 'USD' else D(base), D(transaction))
    # Each used key is below its original amount, and the map balances, but
    # consumed net principal195 exceeds the original net principal180.
    used = (movement('DEFERRED', '195', '731.25'), movement('AR', '-195', '-731.25'))
    with pytest.raises(AdvanceLedgerBudgetError, match='advance_component_overdrawn'):
        remaining_components(original, used, company_currency='SAR', transaction_currency='USD',
            principal_offsets=principal_offset_keys(original, {'OFFSET'}))


@pytest.mark.parametrize('accounts', ['OFFSET', ["OFFSET"], {None}, {True}])
def test_allowance_account_scope_does_not_accept_a_scalar_or_untyped_collection(accounts):
    with pytest.raises(AdvanceLedgerBudgetError, match='advance_component_offsets'):
        principal_offset_keys(pool('USD'), accounts)


def test_zero_doc_offset_tail_waits_for_the_complete_principal_target():
    def row(role, account, base, transaction):
        return LedgerMovement(ComponentKey(role, account, 'SAR'), D(base), D(base), D(transaction))
    original = (row('income', 'DEFERRED', '3.76', '1.00'), row('income', 'OFFSET', '-.01', '0'),
        row('vat', 'VAT', '.56', '.15'), row('receivable', 'AR', '-4.31', '-1.15'))
    arguments = dict(company_currency='SAR', transaction_currency='USD',
        principal_offsets=principal_offset_keys(original, {'OFFSET'}))
    rounding = ComponentKey('rounding', 'ROUND', 'SAR')
    first = plan_component_release(original, [], net=D('.50'), vat=D('.08'), gross=D('.58'),
        rounding_key=rounding, **arguments)
    assert not any(row.key.account == 'OFFSET' for row in first)
    last = plan_component_release(original, first, net=D('.50'), vat=D('.07'), gross=D('.57'),
        rounding_key=rounding, **arguments)
    assert next(row for row in last if row.key.account == 'OFFSET').base == D('-.01')
    assert all(not any((row.base, row.account, row.transaction)) for row in
        remaining_components(original, (*first, *last), **arguments))
