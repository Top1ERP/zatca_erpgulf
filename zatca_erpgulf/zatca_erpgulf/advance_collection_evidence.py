"""Observe recorded own-voucher settlement without inferring cash from AR net.

The caller supplies current locked documents/GL and owns access/transactions.
These observations authenticate no arbitrary input and authorize no posting.
Declared POS payment roles select recorded counterlegs; write-off stays separate.
Unknown settlement is retained explicitly instead of being called cash.
"""

from collections import defaultdict
from dataclasses import dataclass
from decimal import DecimalException, localcontext
import hashlib

from zatca_erpgulf.ksa_compliance.advance_ledger_budget import (
    AdvanceLedgerBudgetError, LedgerMovement, SettlementPart, SETTLEMENT_KINDS,
    ZERO, require_same_recorded_release, bridge_receivable,
)


KINDS = SETTLEMENT_KINDS


@dataclass(frozen=True, repr=False)
class CollectionObservation:
    source_identity: tuple
    pos: bool
    declaration: tuple
    parts: tuple[SettlementPart, ...]
    unattributed: tuple[LedgerMovement, ...]


def _allocation_digest(row_name):
    if (type(row_name) is not str or not 0 < len(row_name) <= 140
            or row_name != row_name.strip()):
        raise AdvanceLedgerBudgetError('advance_settlement_identity')
    return hashlib.sha256(row_name.encode()).hexdigest()


def settlement_marker(row_name, kind):
    """Bounded deterministic Data attribution, not an authorization token."""
    if kind not in KINDS:
        raise AdvanceLedgerBudgetError('advance_settlement_identity')
    return 'zatca:settlement:'+kind+':'+_allocation_digest(row_name)


def fiscal_release_marker(row_name):
    """Distinguish the new checked writer even when no resources are available."""
    return 'zatca:release:v2:'+_allocation_digest(row_name)


def _money(value):
    from .advance_ledger_release import _money as recorded_money
    try:
        if type(value) is bool:
            raise ValueError()
        return recorded_money(value)
    except (DecimalException, TypeError, ValueError):
        raise AdvanceLedgerBudgetError('advance_settlement_money') from None


def _combine(rows):
    combined = {}
    for row in rows:
        old = combined.get(row.key, (ZERO, ZERO, ZERO))
        combined[row.key] = tuple(a+b for a, b in zip(old, (row.base, row.account, row.transaction)))
    return tuple(LedgerMovement(key, *combined[key]) for key in sorted(combined, key=lambda value: value.order())
        if any(combined[key]))


def _origin(row, source):
    if (row.get('company'), row.get('voucher_type'), row.get('voucher_no'), row.get('transaction_currency'),
            row.get('is_cancelled')) != (source.company, 'Sales Invoice', source.name, source.currency, 0):
        raise AdvanceLedgerBudgetError('advance_settlement_origin')


def native_return_target(source):
    if source.get('is_return') in (1, True) and source.get('return_against') and source.get('update_outstanding_for_self') not in (1, True):
        return source.return_against
    return source.name


def observe_own_voucher_collection(source, rows, *, company_currency, dimensions,
                                    account_currency, forbidden_accounts=()):
    """Keep exact cash/write-off counterlegs and the remaining unclassified AR.

    No borrowing from source grand total or today's exchange rate. A merged AR
    credit may include write-off; its display against text is never consulted.
    The non-POS result makes no claim that external receipts do not exist.
    """
    from .advance_ledger_release import _movement, _receivable_side
    with localcontext() as context:
        context.prec = 160
        if source.get('doctype') != 'Sales Invoice' or source.get('docstatus') != 1:
            raise AdvanceLedgerBudgetError('advance_settlement_source')
        rows = tuple(rows)
        for row in rows: _origin(row, source)
        ar_currency = account_currency(source.debit_to)
        if ar_currency not in (company_currency, source.currency):
            raise AdvanceLedgerBudgetError('advance_settlement_currency')
        pos, returned = source.get('is_pos') in (1, True), source.get('is_return') in (1, True)
        target = native_return_target(source)
        contra = []
        for row in rows:
            if (row.get('account'), row.get('party_type'), row.get('party')) != (source.debit_to, 'Customer', source.customer):
                continue
            if row.get('account_currency') != ar_currency:
                raise AdvanceLedgerBudgetError('advance_settlement_currency')
            key = _movement(row, 'receivable', dimensions).key
            movement = _receivable_side(row, key, credit=not returned)
            if movement.base or movement.account or movement.transaction:
                if (row.get('against_voucher_type'), row.get('against_voucher')) != ('Sales Invoice', target):
                    raise AdvanceLedgerBudgetError('advance_settlement_reference')
                contra.append(movement)
        contra = _combine(contra)
        identity = (source.doctype, source.name, source.company, source.customer, source.currency)
        if not pos:
            return CollectionObservation(identity, False, (), (), contra)
        # Native change handling can change both principal and payment sides.
        # Preserve its unknown status until its own counterleg contract is joined.
        if _money(source.get('change_amount')):
            return CollectionObservation(identity, True, ('native_change',), (), contra)
        declared = defaultdict(lambda: (ZERO, ZERO))
        sign = -1 if returned else 1
        forbidden = set(forbidden_accounts) | {source.debit_to}
        for payment in source.get('payments') or ():
            amount, base = _money(payment.get('amount')), _money(payment.get('base_amount'))
            if not amount and not base: continue
            account = payment.get('account')
            if (type(account) is not str or not account or account in forbidden
                    or amount*sign < 0 or base*sign < 0):
                raise AdvanceLedgerBudgetError('advance_settlement_payment_role')
            old_base, old_amount = declared[account]
            declared[account] = old_base+base, old_amount+amount
        write_amount, write_base = _money(source.get('write_off_amount')), _money(source.get('base_write_off_amount'))
        write_account = source.get('write_off_account')
        if (write_amount or write_base) and (not write_account or write_account in forbidden
                or write_account in declared or write_amount*sign < 0 or write_base*sign < 0):
            raise AdvanceLedgerBudgetError('advance_settlement_write_off_role')
        totals = defaultdict(lambda: (ZERO, ZERO))
        projected = {kind: [] for kind in KINDS}
        for row in rows:
            account = row.get('account')
            if account not in declared and not ((write_amount or write_base) and account == write_account):
                continue
            if row.get('party') or row.get('party_type'):
                raise AdvanceLedgerBudgetError('advance_settlement_counterparty')
            movement = _movement(row, 'receivable', dimensions)
            if (account_currency(account) != movement.key.currency
                    or movement.key.currency not in (company_currency, source.currency)
                    or movement.account != (movement.base if movement.key.currency == company_currency else movement.transaction)
                    or movement.base*sign < 0 or movement.transaction*sign < 0):
                raise AdvanceLedgerBudgetError('advance_settlement_currency')
            kind = 'cash' if account in declared else 'write_off'
            if kind == 'cash':
                projected[kind].append(bridge_receivable(movement.negate(), account=source.debit_to,
                    currency=ar_currency, company_currency=company_currency, transaction_currency=source.currency))
            old_base, old_amount = totals[account]
            totals[account] = old_base+movement.base, old_amount+movement.transaction
        for account, amounts in declared.items():
            if totals[account] != amounts:
                raise AdvanceLedgerBudgetError('advance_settlement_cash_counterleg')
        if (write_amount or write_base) and totals[write_account] != (write_base, write_amount):
            raise AdvanceLedgerBudgetError('advance_settlement_write_off_counterleg')
        parts = tuple(SettlementPart(kind, _combine(projected[kind])) for kind in KINDS if projected[kind])
        remaining = _combine((*contra, *(row.negate() for part in parts for row in part.movements)))
        if any(value*sign > 0 for row in remaining for value in (row.base, row.account, row.transaction)):
            raise AdvanceLedgerBudgetError('advance_settlement_counterleg_overdrawn')
        if write_amount or write_base:
            expected = (-write_base, -write_base if ar_currency == company_currency else -write_amount, -write_amount)
            observed = tuple(sum((getattr(row, field) for row in remaining), ZERO)
                for field in ('base', 'account', 'transaction'))
            if any((value-required)*sign > 0 for value, required in zip(observed, expected)):
                raise AdvanceLedgerBudgetError('advance_settlement_write_off_counterleg')
            if observed == expected:
                # The expense may use a fallback cost center different from AR.
                # Retain exact residual AR dimensions, not the expense's keys.
                parts += (SettlementPart('write_off', remaining),)
                remaining = ()
        declaration = (tuple((account, *declared[account]) for account in sorted(declared)),
            (write_account, write_amount, write_base))
        return CollectionObservation(identity, True, declaration, parts, remaining)


def observe_settlement_pair(rows, *, detail_name, voucher_name, source, target_name,
                            dimensions, account_currency, target_account=None, company_currency=None):
    """Verify both real accounts, then normalize to the source funding vectors.

    Account amounts in different currencies are never compared as one unit. The
    two real legs share exact base/transaction vectors. Funding remains a separate
    proof. Optional defaults retain the same-account internal compatibility API.
    """
    from .advance_ledger_release import _movement
    if target_name == source.name:
        raise AdvanceLedgerBudgetError('advance_settlement_reference')
    target_account = target_account or source.debit_to
    markers = {settlement_marker(detail_name, kind): kind for kind in KINDS}
    sides = {kind: ([], []) for kind in KINDS}
    for row in rows:
        kind = markers.get(row.get('voucher_detail_no'))
        if kind is None: continue
        if ((row.get('company'), row.get('voucher_type'), row.get('voucher_no'), row.get('transaction_currency'),
                row.get('is_cancelled')) != (source.company, 'Sales Invoice', voucher_name, source.currency, 0)
                or (row.get('party_type'), row.get('party')) != ('Customer', source.customer)
                or row.get('against_voucher_type') != 'Sales Invoice'):
            raise AdvanceLedgerBudgetError('advance_settlement_pair_identity')
        reference = row.get('against_voucher')
        if reference not in (source.name, target_name):
            raise AdvanceLedgerBudgetError('advance_settlement_pair_reference')
        account = source.debit_to if reference == source.name else target_account
        if (row.get('account'), row.get('account_currency')) != (account, account_currency(account)):
            raise AdvanceLedgerBudgetError('advance_settlement_pair_identity')
        movement = _movement(row, 'receivable', dimensions)
        if company_currency is not None:
            movement = bridge_receivable(movement, account=source.debit_to,
                currency=account_currency(source.debit_to), company_currency=company_currency,
                transaction_currency=source.currency)
        elif target_account != source.debit_to:
            raise AdvanceLedgerBudgetError('advance_settlement_account_bridge')
        sides[kind][0 if reference == source.name else 1].append(movement)
    result = []
    for kind in KINDS:
        original, final = sides[kind]
        require_same_recorded_release(tuple(row.negate() for row in original), final)
        if final: result.append(SettlementPart(kind, _combine(final)))
    return tuple(result)
