"""Conserve attributed settlement resources across recorded fiscal allocations.

No database, payment authorization or voucher writer belongs here. The runtime
reader must bind every input to locked source documents and actual ledger rows.
Cash and non-cash write-off never share interchangeable resource identities.
"""

from dataclasses import dataclass
from decimal import Decimal, localcontext

from .advance_ledger_budget import (
    AdvanceLedgerBudgetError, CENT, ZERO, SETTLEMENT_KINDS, SettlementPart,
    _combine, _settlement_parts, remaining_settlement_vectors,
    plan_settlement_resources, plan_settlement_resources_reversal,
)


def _gross(value):
    if (type(value) is not Decimal or not value.is_finite() or value < 0
            or len(value.as_tuple().digits) > 64 or abs(value.as_tuple().exponent) > 64
            or value != value.quantize(CENT)):
        raise AdvanceLedgerBudgetError('advance_settlement_fiscal_amount')
    return value


@dataclass(frozen=True, repr=False)
class AllocationSettlement:
    """Recorded vectors and fiscal bounds; never a posting authorization token."""
    detail_name: str
    voucher_name: str
    is_return: bool
    return_against: str | None
    gross: Decimal
    parts: tuple[SettlementPart, ...]
    attributed: bool = False


def join_settlement_parts(*groups):
    """Combine actual vectors by kind/key, retaining signed recorded returns."""
    with localcontext() as context:
        context.prec = 160
        indexed = [_settlement_parts(group) for group in groups]
        result = []
        for kind in SETTLEMENT_KINDS:
            rows = _combine(row for group in indexed for row in group.get(kind, ()))
            combined = tuple(row for key, row in sorted(rows.items(), key=lambda pair: pair[0].order())
                if row.base or row.account or row.transaction)
            if combined: result.append(SettlementPart(kind, combined))
        return tuple(result)


def _funded(parts, *, direction, currencies):
    indexed = _settlement_parts(parts)
    rows = tuple(row for kind in SETTLEMENT_KINDS for row in remaining_settlement_vectors(
        indexed.get(kind, ()), (), direction=direction, **currencies))
    return sum((-direction*row.transaction for row in rows), ZERO)


def validate_funding_history(resources, history, *, company_currency, transaction_currency):
    """Prove historical pairs fit original resources and their fiscal references.

    Legacy fiscal-only allocations alongside collected-on-original resources need
    explicit reconciliation; silently assigning their missing transfer to a later
    final would leave the original balance wrong. Recorded valid pair shares are
    retained, not regenerated using a new rounding or exchange-rate policy.
    """
    with localcontext() as context:
        context.prec = 160
        currencies = dict(company_currency=company_currency, transaction_currency=transaction_currency)
        funded = _funded(resources, direction=1, currencies=currencies)
        if type(history) is not tuple or any(type(row) is not AllocationSettlement for row in history):
            raise AdvanceLedgerBudgetError('advance_settlement_history_identity')
        by_voucher, details = {}, set()
        for row in history:
            if (type(row.detail_name) is not str or not row.detail_name
                    or type(row.voucher_name) is not str or not row.voucher_name
                    or row.voucher_name in by_voucher or row.detail_name in details
                    or type(row.is_return) is not bool or type(row.attributed) is not bool):
                raise AdvanceLedgerBudgetError('advance_settlement_history_identity')
            if _gross(row.gross) <= 0:
                raise AdvanceLedgerBudgetError('advance_settlement_fiscal_amount')
            amount = _funded(row.parts, direction=-1 if row.is_return else 1, currencies=currencies)
            if amount > row.gross:
                raise AdvanceLedgerBudgetError('advance_settlement_fiscal_overdrawn')
            if funded and not row.is_return and not amount and not row.attributed:
                raise AdvanceLedgerBudgetError('advance_settlement_unattributed_history')
            by_voucher[row.voucher_name] = row
            details.add(row.detail_name)
        for row in history:
            if not row.is_return: continue
            original = by_voucher.get(row.return_against)
            if original is None or original.is_return:
                raise AdvanceLedgerBudgetError('advance_settlement_return_original')
        for original in history:
            if original.is_return: continue
            returns = tuple(row for row in history if row.is_return and row.return_against == original.voucher_name)
            reversed_parts = join_settlement_parts(*(row.parts for row in returns))
            # A zero request still validates actual previous reversal vectors and
            # both prior/remaining fiscal bounds against this original allocation.
            plan_settlement_resources_reversal(original.parts, reversed_parts, gross=ZERO,
                original_fiscal_gross=original.gross,
                reversed_fiscal_gross=sum((row.gross for row in returns), ZERO), **currencies)
        used = join_settlement_parts(*(row.parts for row in history))
        plan_settlement_resources(resources, used, gross=ZERO, **currencies)
        return used


def plan_funded_settlement(resources, history, *, detail_name, voucher_name, gross,
                           is_return, return_against, company_currency, transaction_currency,
                           fiscal_capacity=None, fiscal_remaining=None):
    """Reuse a verified posted pair or plan the next funded fiscal share."""
    with localcontext() as context:
        context.prec = 160
        currencies = dict(company_currency=company_currency, transaction_currency=transaction_currency)
        _gross(gross)
        used = validate_funding_history(resources, history, **currencies)
        _require_remaining_funding(resources, used, fiscal_capacity, fiscal_remaining, currencies)
        current = next((row for row in history if row.voucher_name == voucher_name), None)
        if current is not None:
            if (current.detail_name, current.gross, current.is_return, current.return_against) != (
                    detail_name, gross, is_return, return_against):
                raise AdvanceLedgerBudgetError('advance_settlement_history_identity')
            return current.parts
        if is_return:
            original = next((row for row in history if row.voucher_name == return_against), None)
            if original is None or original.is_return:
                raise AdvanceLedgerBudgetError('advance_settlement_return_original')
            returns = tuple(row for row in history if row.is_return and row.return_against == return_against)
            parts = plan_settlement_resources_reversal(original.parts,
                join_settlement_parts(*(row.parts for row in returns)), gross=gross,
                original_fiscal_gross=original.gross,
                reversed_fiscal_gross=sum((row.gross for row in returns), ZERO), **currencies)
        else:
            parts = plan_settlement_resources(resources, used, gross=gross, **currencies)
        proposed = AllocationSettlement(detail_name, voucher_name, is_return, return_against, gross, parts, True)
        used = validate_funding_history(resources, (*history, proposed), **currencies)
        remaining = (None if fiscal_remaining is None else
            fiscal_remaining+gross if is_return else fiscal_remaining-gross)
        _require_remaining_funding(resources, used, fiscal_capacity, remaining, currencies)
        return parts


def _require_remaining_funding(resources, used, capacity, remaining, currencies):
    """Newly observed cash cannot silently fund already-used fiscal principal.

    Explicit original overpayment/credit excess stays a customer credit; it is
    never automatically written off or transferred beyond the fiscal request.
    An old allocation with no cash plus newly observed collection exceeding the
    remaining principal needs reconciliation instead of hiding money on closure.
    """
    if capacity is None and remaining is None:
        return  # Arithmetic-only callers have no independently read fiscal pool.
    if capacity is None or remaining is None or _gross(remaining) > _gross(capacity):
        raise AdvanceLedgerBudgetError('advance_settlement_fiscal_amount')
    funded = _funded(resources, direction=1, currencies=currencies)
    available = funded-_funded(used, direction=1, currencies=currencies)
    excess = max(funded-capacity, ZERO)
    if available > remaining+excess:
        raise AdvanceLedgerBudgetError('advance_settlement_unassigned_funding')
