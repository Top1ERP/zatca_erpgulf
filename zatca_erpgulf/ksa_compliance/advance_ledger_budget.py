"""Conserve recorded advance GL components; no ERP reads or currency conversion.

Amounts are signed ledger movements (debit positive), in base, account and
transaction currencies. A release pool is the negation of the recorded original
principal. Prior allocations, original credit notes and allocation returns are
already signed recorded movements. Never regenerate them using today's rate.
"""

from dataclasses import dataclass
from decimal import Decimal, ROUND_HALF_UP, localcontext
from fractions import Fraction

from .money_apportionment import apportion_money, apportion_signed_money, round_cent_shares


CENT = Decimal('0.01')
ZERO = Decimal('0.00')
ROLES = ('income', 'vat', 'receivable', 'rounding')
SETTLEMENT_KINDS = ('cash', 'write_off')


class AdvanceLedgerBudgetError(ValueError):
    """Static technical code; no ledger, identity or amounts in the exception."""

    def __init__(self, code):
        self.code = code
        super().__init__(code)


@dataclass(frozen=True)
class ComponentKey:
    role: str
    account: str
    currency: str
    dimensions: tuple[tuple[str, str | None], ...] = ()

    def __post_init__(self):
        if (self.role not in ROLES or not self.account or not self.currency
                or type(self.dimensions) is not tuple
                or any(type(pair) is not tuple or len(pair) != 2 or not pair[0]
                       or (pair[1] is not None and type(pair[1]) is not str)
                       for pair in self.dimensions)
                or len({name for name, _ in self.dimensions}) != len(self.dimensions)):
            raise AdvanceLedgerBudgetError('advance_component_key')

    def order(self):
        return (ROLES.index(self.role), self.account, self.currency,
                tuple((name, value or '') for name, value in self.dimensions))


@dataclass(frozen=True)
class LedgerMovement:
    key: ComponentKey
    base: Decimal
    account: Decimal
    transaction: Decimal

    def __post_init__(self):
        if type(self.key) is not ComponentKey:
            raise AdvanceLedgerBudgetError('advance_component_key')
        for value in (self.base, self.account, self.transaction):
            if (type(value) is not Decimal or not value.is_finite()
                    or len(value.as_tuple().digits) > 64
                    or abs(value.as_tuple().exponent) > 64
                    or value != value.quantize(CENT, rounding=ROUND_HALF_UP)):
                raise AdvanceLedgerBudgetError('advance_component_money')

    def negate(self):
        return LedgerMovement(self.key, -self.base, -self.account, -self.transaction)


@dataclass(frozen=True, repr=False)
class SettlementPart:
    """An attributed resource's vectors, not a proof of collection or access."""
    kind: str
    movements: tuple[LedgerMovement, ...]

    def __post_init__(self):
        if self.kind not in SETTLEMENT_KINDS or type(self.movements) is not tuple:
            raise AdvanceLedgerBudgetError('advance_settlement_kind')
        if any(type(row) is not LedgerMovement for row in self.movements):
            raise AdvanceLedgerBudgetError('advance_component_money')


@dataclass(frozen=True, repr=False)
class SettlementTarget:
    """Observed target identity; no document access or posting authority."""
    name: str
    account: str
    currency: str

    def __post_init__(self):
        if any(type(value) is not str or not 0 < len(value) <= 140 or value != value.strip()
                for value in (self.name, self.account, self.currency)):
            raise AdvanceLedgerBudgetError('advance_settlement_target')


def bridge_receivable(movement, *, account, currency, company_currency, transaction_currency):
    """Change the receivable account using recorded base/transaction identities.

    No rate is read or recomputed. Source and destination account currencies must
    be company or invoice currency. Preserve both recorded monetary vectors and
    all dimension keys; select only the destination's account-currency vector.
    """
    with localcontext() as context:
        context.prec = 160
        if (type(movement) is not LedgerMovement or movement.key.role != 'receivable'
                or movement.key.currency not in (company_currency, transaction_currency)
                or currency not in (company_currency, transaction_currency)
                or type(account) is not str or not account):
            raise AdvanceLedgerBudgetError('advance_settlement_account_bridge')
        expected = movement.base if movement.key.currency == company_currency else movement.transaction
        if movement.account != expected:
            raise AdvanceLedgerBudgetError('advance_settlement_account_bridge')
        key = ComponentKey('receivable', account, currency, movement.key.dimensions)
        return LedgerMovement(key, movement.base,
            movement.base if currency == company_currency else movement.transaction, movement.transaction)


def _combine(movements):
    combined = {}
    for row in movements:
        if type(row) is not LedgerMovement:
            raise AdvanceLedgerBudgetError('advance_component_money')
        previous = combined.get(row.key, (ZERO, ZERO, ZERO))
        combined[row.key] = tuple(a + b for a, b in zip(previous, (row.base, row.account, row.transaction)))
    return {key: LedgerMovement(key, *values) for key, values in combined.items()}


def _balanced(rows):
    if any(sum((getattr(row, field) for row in rows), ZERO) != 0
           for field in ('base', 'transaction')):
        raise AdvanceLedgerBudgetError('advance_component_unbalanced')


def require_same_recorded_release(expected, actual):
    """Check native posting retained every planned vector and dimension key."""
    with localcontext() as context:
        context.prec = 160
        def nonzero(rows):
            return {key: row for key, row in _combine(rows).items()
                    if row.base or row.account or row.transaction}
        if nonzero(expected) != nonzero(actual):
            raise AdvanceLedgerBudgetError('advance_recorded_posting_changed')


def remaining_components(pool, consumed, *, company_currency, transaction_currency, direction=1,
        principal_offsets=frozenset()):
    """Pool and consumption must already be attributed by the saved GL reader.

    Positive releases use direction1; reversing an original allocation uses-1.
    Unknown/overdrawn components require review. Rounding base residuals can have
    either sign during partial use, but transaction principal cannot be invented.
    This function establishes arithmetic consistency, not storage authenticity.
    """
    with localcontext() as context:
        context.prec = 160
        if type(direction) is not int or direction not in (-1, 1):
            raise AdvanceLedgerBudgetError('advance_component_direction')
        if (type(principal_offsets) not in (set, frozenset) or any(
                type(key) is not ComponentKey or key.role != 'income' for key in principal_offsets)):
            raise AdvanceLedgerBudgetError('advance_component_offsets')
        original, used = _combine(pool), _combine(consumed)
        if not original:
            raise AdvanceLedgerBudgetError('advance_component_original_missing')
        _balanced(original.values()); _balanced(used.values())
        # A previous base-only rounding row may introduce its own recorded key.
        # The reader must independently establish that account's rounding role.
        if any(key not in original and (key.role != 'rounding' or row.transaction != 0)
               for key, row in used.items()):
            raise AdvanceLedgerBudgetError('advance_component_unknown')
        result = []
        for key in sorted(original.keys() | used.keys(), key=lambda key: key.order()):
            initial = original.get(key, LedgerMovement(key, ZERO, ZERO, ZERO))
            prior = used.get(key, LedgerMovement(key, ZERO, ZERO, ZERO))
            row = LedgerMovement(key, initial.base-prior.base, initial.account-prior.account,
                initial.transaction-prior.transaction)
            if key.currency == company_currency:
                if initial.account != initial.base or prior.account != prior.base:
                    raise AdvanceLedgerBudgetError('advance_component_account_currency')
            elif key.currency == transaction_currency:
                if initial.account != initial.transaction or prior.account != prior.transaction:
                    raise AdvanceLedgerBudgetError('advance_component_account_currency')
            else:
                raise AdvanceLedgerBudgetError('advance_component_account_currency')
            if key.role != 'rounding':
                sign = -direction if key.role == 'receivable' or key in principal_offsets else direction
                if any(value * sign < 0 for value in
                       (initial.base, initial.account, initial.transaction,
                        prior.base, prior.account, prior.transaction, row.base, row.account, row.transaction)):
                    raise AdvanceLedgerBudgetError('advance_component_overdrawn')
            elif (initial.transaction == 0 and prior.transaction != 0
                    or initial.transaction and (row.transaction * initial.transaction < 0
                        or prior.transaction * initial.transaction < 0)):
                raise AdvanceLedgerBudgetError('advance_component_overdrawn')
            result.append(row)
        if principal_offsets and any(sum((row.transaction*direction for row in rows
                if row.key.role == 'income'), ZERO) < 0 for rows in (original.values(), used.values(), result)):
            # Individual signed keys can remain within capacity while their
            # combined net principal is overdrawn. VAT cannot fund that deficit.
            raise AdvanceLedgerBudgetError('advance_component_overdrawn')
        return tuple(result)


def plan_component_release(pool, consumed, *, net, vat, gross, company_currency,
                           transaction_currency, rounding_key=None, direction=1, principal_offsets=frozenset()):
    """Allocate saved transaction targets over remaining recorded components.

    Each base share uses that component's *remaining* base/transaction amounts.
    Its last transaction share takes the exact remaining base. Largest remainders
    distribute transaction cents over remaining component weights, never a delta
    between separately apportioned cumulative totals. A complete release closes
    every recorded component, including earlier rounding-only keys.
    """
    with localcontext() as context:
        context.prec = 160
        pool, consumed = tuple(pool), tuple(consumed)
        remaining = remaining_components(pool, consumed, company_currency=company_currency,
            transaction_currency=transaction_currency, direction=direction, principal_offsets=principal_offsets)
        for value in (net, vat, gross):
            if type(value) is not Decimal or not value.is_finite() or value < 0 or value != value.quantize(CENT):
                raise AdvanceLedgerBudgetError('advance_component_target')
        targets = dict(income=net, vat=vat, receivable=gross)
        output, complete = [], True
        for role, target in targets.items():
            rows = [row for row in remaining if row.key.role == role]
            sign = -direction if role == 'receivable' else direction
            weights = [row.transaction * sign for row in rows]
            available = sum(weights, ZERO)
            if target > available:
                raise AdvanceLedgerBudgetError('advance_component_overdrawn')
            complete = complete and target == available
            if role == 'income' and any(row.key in principal_offsets for row in rows):
                try:
                    shares = apportion_signed_money(target, weights)
                except ValueError:
                    raise AdvanceLedgerBudgetError('advance_component_signed_budget') from None
                for row, share in zip(rows, shares):
                    row_sign = -direction if row.key in principal_offsets else direction
                    amount = share*(-1 if row.key in principal_offsets else 1)
                    movement = _recorded_row_share(row, amount, row_sign, company_currency,
                        take_zero_tail=target == available)
                    if movement is not None: output.append(movement)
            else:
                output.extend(_apportion_recorded_rows(rows, target, sign, company_currency))
        base_residual = -sum((row.base for row in output), ZERO)
        transaction_residual = -sum((row.transaction for row in output), ZERO)
        rounding = [row for row in remaining if row.key.role == 'rounding']
        if complete:
            if (sum((row.base for row in rounding), ZERO) != base_residual
                    or sum((row.transaction for row in rounding), ZERO) != transaction_residual):
                raise AdvanceLedgerBudgetError('advance_component_rounding')
            output.extend(row for row in rounding if row.base or row.account or row.transaction)
        elif transaction_residual:
            # Existing document-rounding money needs its own recorded pool;
            # a base balancing cent cannot supply a missing transaction amount.
            candidates = [row for row in rounding if row.transaction * transaction_residual > 0]
            if len(candidates) != 1 or abs(transaction_residual) > abs(candidates[0].transaction):
                raise AdvanceLedgerBudgetError('advance_component_rounding')
            row = candidates[0]
            if row.key.currency != company_currency:
                raise AdvanceLedgerBudgetError('advance_component_rounding')
            output.append(LedgerMovement(row.key, base_residual, base_residual, transaction_residual))
        elif base_residual:
            if rounding_key is None:
                rounding_key = rounding[0].key if len(rounding) == 1 else None
            if (type(rounding_key) is not ComponentKey or rounding_key.role != 'rounding'
                    or rounding_key.currency != company_currency):
                raise AdvanceLedgerBudgetError('advance_component_rounding')
            output.append(LedgerMovement(rounding_key, base_residual, base_residual, ZERO))
        _balanced(output)
        # Check actual proposed consumption as well as the pre-request balance.
        remaining_components(pool, (*consumed, *output), company_currency=company_currency,
            transaction_currency=transaction_currency, direction=direction, principal_offsets=principal_offsets)
        return tuple(output)


def _apportion_recorded_rows(rows, target, sign, company_currency):
    """Share actual remaining vectors; take their exact last base/account cents."""
    weights = [row.transaction * sign for row in rows]
    available = sum(weights, ZERO)
    shares = apportion_money(target, weights) if target else [ZERO] * len(rows)
    result = []
    for row, amount in zip(rows, shares):
        movement = _recorded_row_share(row, amount, sign, company_currency, take_zero_tail=target == available)
        if movement is not None: result.append(movement)
    return tuple(result)


def _recorded_row_share(row, amount, sign, company_currency, *, take_zero_tail):
    """Convert one owned share, with whole-role context for zero-DOC tails."""
    if amount == row.transaction*sign and (amount or take_zero_tail):
        base = row.base
    elif not amount:
        base = ZERO
    else:
        base = (row.base*amount/(row.transaction*sign)).quantize(CENT, rounding=ROUND_HALF_UP)
    transaction = amount*sign
    account = base if row.key.currency == company_currency else transaction
    return LedgerMovement(row.key, base, account, transaction) if base or account or transaction else None


def principal_offset_keys(pool, declared_accounts):
    """Observe net negative principal keys on explicitly declared allowances.

    Native merging can combine goods and an allowance on one account/dimension
    key. Combine recorded vectors first; a still-positive merged key is normal
    principal. Callers must establish declaration/source/ledger authenticity.
    """
    with localcontext() as context:
        context.prec = 160
        if (type(declared_accounts) not in (set, frozenset) or any(
                type(account) is not str or not account for account in declared_accounts)):
            raise AdvanceLedgerBudgetError('advance_component_offsets')
        return frozenset(key for key, row in _combine(pool).items()
            if key.role == 'income' and key.account in declared_accounts
            and any(value < 0 for value in (row.base, row.account, row.transaction)))


def remaining_settlement_vectors(pool, consumed, *, company_currency, transaction_currency, direction=1):
    """Receivable-only resources are distinct from the balanced fiscal pool.

    Retain the existing cash-planner technical codes for compatibility; resource
    classification and identity must be established separately by the reader.
    """
    if type(direction) is not int or direction not in (-1, 1):
        raise AdvanceLedgerBudgetError('advance_cash_target')
    original, used = _combine(pool), _combine(consumed)
    if used.keys() - original.keys():
        raise AdvanceLedgerBudgetError('advance_cash_unknown_component')
    result, sign = [], -direction
    for key in sorted(original, key=lambda value: value.order()):
        first = original[key]
        prior = used.get(key, LedgerMovement(key, ZERO, ZERO, ZERO))
        remaining = LedgerMovement(key, first.base-prior.base, first.account-prior.account,
            first.transaction-prior.transaction)
        if key.role != 'receivable' or key.currency not in (company_currency, transaction_currency):
            raise AdvanceLedgerBudgetError('advance_cash_component_role')
        for row in (first, prior, remaining):
            if any(value * sign < 0 for value in (row.base, row.account, row.transaction)):
                raise AdvanceLedgerBudgetError('advance_cash_overdrawn')
            expected = row.base if key.currency == company_currency else row.transaction
            if row.account != expected:
                raise AdvanceLedgerBudgetError('advance_cash_account_currency')
            if not row.transaction and (row.base or row.account):
                raise AdvanceLedgerBudgetError('advance_cash_unattributed_rounding')
        result.append(remaining)
    return tuple(result)


def plan_recorded_receivable_transfer(pool, consumed, *, gross, company_currency,
                                      transaction_currency, direction=1):
    """Apportion one attributed resource; establish neither funding nor pairing."""
    with localcontext() as context:
        context.prec = 160
        if (type(direction) is not int or direction not in (-1, 1)
                or type(gross) is not Decimal or not gross.is_finite() or gross < 0
                or len(gross.as_tuple().digits) > 64 or abs(gross.as_tuple().exponent) > 64
                or gross != gross.quantize(CENT)):
            raise AdvanceLedgerBudgetError('advance_cash_target')
        pool, consumed = tuple(pool), tuple(consumed)
        remaining = remaining_settlement_vectors(pool, consumed, company_currency=company_currency,
            transaction_currency=transaction_currency, direction=direction)
        sign = -direction
        target = min(gross, sum((row.transaction * sign for row in remaining), ZERO))
        output = _apportion_recorded_rows(remaining, target, sign, company_currency)
        available = {row.key: row for row in remaining}
        output = _couple_recorded_bases(tuple((row, available[row.key]) for row in output),
            company_currency=company_currency, direction=direction)
        remaining_settlement_vectors(pool, (*consumed, *output), company_currency=company_currency,
            transaction_currency=transaction_currency, direction=direction)
        return output


def plan_collected_cash_transfer(pool, consumed, *, gross, company_currency,
                                 transaction_currency, direction=1):
    """Cash-only compatibility API; caller must prove this pool is actual cash.

    An unallocated linked receipt is not a collected-on-original pool. For
    direction-1, gross is a cash target, not a partially funded fiscal amount.
    Partial fiscal returns use the proportional reversal helper instead.
    """
    return plan_recorded_receivable_transfer(pool, consumed, gross=gross,
        company_currency=company_currency, transaction_currency=transaction_currency, direction=direction)


def plan_collected_cash_reversal(original_transfer, reversed_cash, *, gross,
                                 original_fiscal_gross, reversed_fiscal_gross,
                                 company_currency, transaction_currency):
    """Reverse the funded portion proportionally to remaining fiscal allocation.

    A50 cash-funded portion of a115 fiscal allocation reverses25 for a57.50
    fiscal return, not all50. Use actual recorded original/prior cash vectors,
    and take the exact last remaining cash/base cents at fiscal closure.
    """
    parts = plan_settlement_resources_reversal(
        (SettlementPart('cash', tuple(original_transfer)),),
        (SettlementPart('cash', tuple(reversed_cash)),), gross=gross,
        original_fiscal_gross=original_fiscal_gross, reversed_fiscal_gross=reversed_fiscal_gross,
        company_currency=company_currency, transaction_currency=transaction_currency)
    return tuple(row for part in parts for row in part.movements)


def _settlement_parts(parts):
    if type(parts) is not tuple or any(type(part) is not SettlementPart for part in parts):
        raise AdvanceLedgerBudgetError('advance_settlement_kind')
    if len({part.kind for part in parts}) != len(parts):
        raise AdvanceLedgerBudgetError('advance_settlement_kind')
    return {part.kind: part.movements for part in parts}


def plan_settlement_resources(pools, consumed, *, gross, company_currency,
                               transaction_currency, direction=1):
    """Share one settlement target across cash and non-cash resources first.

    A fiscal amount is not proof of cash. Known write-off can settle receivables
    but must never become refundable cash. Largest remainders preserve the total
    target across kinds; each kind then retains its own recorded currency/dimension
    vectors. The caller must independently prove all resources and prior pairs.
    """
    with localcontext() as context:
        context.prec = 160
        if (type(direction) is not int or direction not in (-1, 1)
                or type(gross) is not Decimal or not gross.is_finite() or gross < 0
                or len(gross.as_tuple().digits) > 64 or abs(gross.as_tuple().exponent) > 64
                or gross != gross.quantize(CENT)):
            raise AdvanceLedgerBudgetError('advance_cash_target')
        original, used = _settlement_parts(pools), _settlement_parts(consumed)
        remaining = {kind: remaining_settlement_vectors(original.get(kind, ()), used.get(kind, ()),
            company_currency=company_currency, transaction_currency=transaction_currency, direction=direction)
            for kind in SETTLEMENT_KINDS}
        weights = [sum((-direction*row.transaction for row in remaining[kind]), ZERO)
            for kind in SETTLEMENT_KINDS]
        target = min(gross, sum(weights, ZERO))
        shares = apportion_money(target, weights) if target else [ZERO]*len(weights)
        result = []
        for kind, share in zip(SETTLEMENT_KINDS, shares):
            rows = plan_recorded_receivable_transfer(original.get(kind, ()), used.get(kind, ()),
                gross=share, company_currency=company_currency, transaction_currency=transaction_currency,
                direction=direction)
            if rows: result.append(SettlementPart(kind, rows))
        # Transaction cents select the funded shares first. Round their exact
        # recorded base fractions TOGETHER; rounding each cash/write-off or
        # dimension share independently can reverse two cents for one cent.
        output = _couple_settlement_base(tuple(result), remaining, company_currency=company_currency,
            direction=direction)
        indexed = _settlement_parts(output)
        for kind in SETTLEMENT_KINDS:
            remaining_settlement_vectors(original.get(kind, ()), (*used.get(kind, ()), *indexed.get(kind, ())),
                company_currency=company_currency, transaction_currency=transaction_currency, direction=direction)
        return output


def _couple_settlement_base(parts, remaining, *, company_currency, direction):
    entries, pairs = [], []
    for part in parts:
        available = {row.key: row for row in remaining[part.kind]}
        for row in part.movements:
            pairs.append((row, available[row.key]))
            entries.append(part.kind)
    output = {kind: [] for kind in SETTLEMENT_KINDS}
    for kind, row in zip(entries, _couple_recorded_bases(tuple(pairs),
            company_currency=company_currency, direction=direction)):
        output[kind].append(row)
    return tuple(SettlementPart(kind, tuple(output[kind])) for kind in SETTLEMENT_KINDS if output[kind])


def _couple_recorded_bases(pairs, *, company_currency, direction):
    sign = -direction
    fractions = [Fraction(int(initial.base*sign*100)*int(row.transaction*sign*100),
        int(initial.transaction*sign*100)) for row, initial in pairs]
    output = []
    for (row, _), cents in zip(pairs, round_cent_shares(fractions)):
        base = Decimal(cents)*CENT*sign
        output.append(LedgerMovement(row.key, base,
            base if row.key.currency == company_currency else row.transaction, row.transaction))
    return tuple(output)


def plan_settlement_resources_reversal(original_transfer, reversed_parts, *, gross,
                                       original_fiscal_gross, reversed_fiscal_gross,
                                       company_currency, transaction_currency):
    """Reverse the total funded share once, then apportion among resource kinds.

    Rounding each resource's proportional fiscal return independently can refund
    two cents for a one-cent return. Total-first apportionment prevents that and
    takes each kind's exact last recorded vectors at final fiscal closure.
    """
    with localcontext() as context:
        context.prec = 160
        for value in (gross, original_fiscal_gross, reversed_fiscal_gross):
            if (type(value) is not Decimal or not value.is_finite() or value < 0
                    or len(value.as_tuple().digits) > 64 or abs(value.as_tuple().exponent) > 64
                    or value != value.quantize(CENT)):
                raise AdvanceLedgerBudgetError('advance_cash_reversal_target')
        remaining_fiscal = original_fiscal_gross-reversed_fiscal_gross
        if original_fiscal_gross <= 0 or remaining_fiscal < 0 or gross > remaining_fiscal:
            raise AdvanceLedgerBudgetError('advance_cash_reversal_overdrawn')
        original, used = _settlement_parts(original_transfer), _settlement_parts(reversed_parts)
        pool = tuple(SettlementPart(kind, tuple(row.negate() for row in original[kind]))
            for kind in SETTLEMENT_KINDS if kind in original)
        indexed_pool = _settlement_parts(pool)
        remaining = tuple(row for kind in SETTLEMENT_KINDS for row in remaining_settlement_vectors(
            indexed_pool.get(kind, ()), used.get(kind, ()), company_currency=company_currency,
            transaction_currency=transaction_currency, direction=-1))
        original_funded = sum((row.transaction for part in pool for row in part.movements), ZERO)
        funded_left = sum((row.transaction for row in remaining), ZERO)
        if (original_funded > original_fiscal_gross
                or original_funded-funded_left > reversed_fiscal_gross
                or funded_left > remaining_fiscal):
            raise AdvanceLedgerBudgetError('advance_cash_reversal_overdrawn')
        target = (funded_left if gross == remaining_fiscal else
            (funded_left*gross/remaining_fiscal).quantize(CENT, rounding=ROUND_HALF_UP))
        return plan_settlement_resources(pool, reversed_parts, gross=target,
            company_currency=company_currency, transaction_currency=transaction_currency, direction=-1)
