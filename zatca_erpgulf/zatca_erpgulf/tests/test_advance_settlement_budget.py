"""Funding-history invariants, independent of ERP/source authenticity."""

from dataclasses import replace
from decimal import Decimal as D

import pytest

from zatca_erpgulf.ksa_compliance.advance_ledger_budget import (
    AdvanceLedgerBudgetError, SettlementPart, require_same_recorded_release,
)
from zatca_erpgulf.ksa_compliance.advance_settlement_budget import (
    AllocationSettlement, join_settlement_parts, plan_funded_settlement, validate_funding_history,
)
from zatca_erpgulf.zatca_erpgulf.tests.test_advance_ledger_budget import movement


CURRENCIES = dict(company_currency='SAR', transaction_currency='USD')


def pool(cash='225', write_off='5'):
    return tuple(SettlementPart(kind, (movement('receivable', '-'+amount, '-'+amount, currency='USD'),))
        for kind, amount in (('cash', cash), ('write_off', write_off)) if D(amount))


def allocate(resources, history=(), *, name='FINAL', gross='115', returned=False, original=None, **fiscal_bounds):
    parts = plan_funded_settlement(resources, history, detail_name=name+'-ROW', voucher_name=name,
        gross=D(gross), is_return=returned, return_against=original, **CURRENCIES, **fiscal_bounds)
    return AllocationSettlement(name+'-ROW', name, returned, original, D(gross), parts, True)


@pytest.mark.parametrize('cash,write_off', [('225', '5'), ('50', '5'), ('0', '5'), ('0', '0')])
def test_allocations_partial_returns_and_reuse_conserve_each_funding_kind(cash, write_off):
    resources = pool(cash, write_off)
    first = allocate(resources)
    second = allocate(resources, (first,), name='SECOND')
    returned1 = allocate(resources, (first, second), name='RETURN1', gross='57.50', returned=True, original=first.voucher_name)
    returned2 = allocate(resources, (first, second, returned1), name='RETURN2', gross='57.50', returned=True, original=first.voucher_name)
    history = (first, second, returned1, returned2)
    current = allocate(resources, history, name='REUSE')
    for kind in ('cash', 'write_off'):
        require_same_recorded_release(tuple(row for part in first.parts if part.kind == kind for row in part.movements),
            tuple(row for part in current.parts if part.kind == kind for row in part.movements))
    validate_funding_history(resources, (*history, current), **CURRENCIES)
    assert allocate(resources, (*history, current), name='REUSE') == current


def test_checked_unfunded_second_allocation_is_distinct_from_ambiguous_legacy_history():
    resources = pool('50', '0')
    first = allocate(resources)
    second = allocate(resources, (first,), name='SECOND')
    assert second.parts == ()
    validate_funding_history(resources, (first, second), **CURRENCIES)
    with pytest.raises(AdvanceLedgerBudgetError, match='advance_settlement_unattributed_history'):
        validate_funding_history(resources, (first, replace(second, attributed=False)), **CURRENCIES)


@pytest.mark.parametrize('fault', ['source-overdrawn', 'fiscal-overdrawn', 'duplicate-voucher', 'duplicate-detail',
    'missing-original', 'original-is-return', 'return-overdrawn', 'changed-kind', 'foreign-key',
    'wrong-direction', 'negative-fiscal', 'subcent', 'non-decimal', 'not-allocation'])
def test_conflicting_recorded_pairs_never_authorize_a_new_transfer(fault):
    resources = pool('50', '5')
    first = allocate(resources)
    history = (first,)
    if fault == 'source-overdrawn': history += (replace(first, voucher_name='OTHER', detail_name='OTHER-ROW'),)
    elif fault == 'fiscal-overdrawn': history = (replace(first, gross=D(54)),)
    elif fault == 'duplicate-voucher': history += (replace(first, detail_name='OTHER-ROW'),)
    elif fault == 'duplicate-detail': history += (replace(first, voucher_name='OTHER'),)
    elif fault == 'missing-original': history += (AllocationSettlement('R-ROW', 'R', True, 'MISSING', D(1), ()),)
    elif fault == 'original-is-return': history += (AllocationSettlement('R-ROW', 'R', True, 'R', D(1), ()),)
    elif fault == 'return-overdrawn':
        history += (AllocationSettlement('R-ROW', 'R', True, first.voucher_name, D(116), ()),)
    elif fault == 'changed-kind': history = (replace(first, parts=pool('0', '55')),)
    elif fault == 'foreign-key': history = (replace(first, parts=(SettlementPart('cash', (
        movement('receivable', '-50', '-50', currency='USD', cost='OTHER'),)),)),)
    elif fault == 'wrong-direction': history = (replace(first, parts=tuple(SettlementPart(part.kind,
        tuple(row.negate() for row in part.movements)) for part in first.parts)),)
    elif fault == 'negative-fiscal': history = (replace(first, gross=D(-1)),)
    elif fault == 'subcent': history = (replace(first, gross=D('.001')),)
    elif fault == 'non-decimal': history = (replace(first, gross=115),)
    else: history = (object(),)
    with pytest.raises(AdvanceLedgerBudgetError):
        validate_funding_history(resources, history, **CURRENCIES)


def test_fully_returned_allocation_cannot_leave_its_collected_portion_behind():
    resources = pool('50', '5')
    first = allocate(resources)
    unbound_return = AllocationSettlement('R-ROW', 'R', True, first.voucher_name, D(115), ())
    with pytest.raises(AdvanceLedgerBudgetError, match='advance_cash_reversal_overdrawn'):
        validate_funding_history(resources, (first, unbound_return), **CURRENCIES)


@pytest.mark.parametrize('change', ['detail_name', 'gross', 'is_return', 'return_against'])
def test_replay_remains_bound_to_the_actual_fiscal_identity(change):
    resources = pool()
    first = allocate(resources)
    values = dict(detail_name=first.detail_name, voucher_name=first.voucher_name, gross=first.gross,
        is_return=first.is_return, return_against=first.return_against)
    values[change] = dict(detail_name='OTHER', gross=D(114), is_return=True, return_against='OTHER')[change]
    with pytest.raises(AdvanceLedgerBudgetError, match='advance_settlement_history_identity'):
        plan_funded_settlement(resources, (first,), **values, **CURRENCIES)


def test_net_returns_cannot_move_a_write_off_into_the_cash_pool():
    resources = pool('225', '5')
    first = allocate(resources)
    returned = allocate(resources, (first,), name='RETURN', gross='57.50', returned=True, original=first.voucher_name)
    net = join_settlement_parts(first.parts, returned.parts)
    assert [(part.kind, sum(row.transaction for row in part.movements)) for part in net] == [
        ('cash', D('-56.25')), ('write_off', D('-1.25'))]


def test_new_collection_cannot_silently_fund_already_used_fiscal_principal():
    first = allocate(())  # Verified new-writer allocation, originally unfunded.
    with pytest.raises(AdvanceLedgerBudgetError, match='advance_settlement_unassigned_funding'):
        allocate(pool('230', '0'), (first,), name='SECOND', fiscal_capacity=D(230), fiscal_remaining=D(115))
    second = allocate(pool('50', '0'), (first,), name='SECOND', fiscal_capacity=D(230), fiscal_remaining=D(115))
    assert sum(row.transaction for part in second.parts for row in part.movements) == D(-50)


def test_original_overpayment_remains_available_as_customer_credit_after_full_fiscal_use():
    resources = pool('231', '0')
    first = allocate(resources, fiscal_capacity=D(230), fiscal_remaining=D(230))
    second = allocate(resources, (first,), name='SECOND', fiscal_capacity=D(230), fiscal_remaining=D(115))
    used = join_settlement_parts(first.parts, second.parts)
    assert -sum(row.transaction for part in used for row in part.movements) == D(230)
    assert -sum(row.transaction for part in resources for row in part.movements)+sum(
        row.transaction for part in used for row in part.movements) == D(1)


@pytest.mark.parametrize('capacity,remaining', [(None, D(1)), (D(1), None), (D(1), D(2)),
    (D(1), D(-1)), (D(1), D('.001')), (1, D(1))])
def test_optional_fiscal_origin_bounds_are_complete_exact_and_consistent(capacity, remaining):
    with pytest.raises(AdvanceLedgerBudgetError):
        allocate((), fiscal_capacity=capacity, fiscal_remaining=remaining)
