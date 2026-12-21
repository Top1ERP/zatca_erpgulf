"""Preserve native receipt transaction units and repair one proven copied field.

No rate/amount is recalculated, no historical row is changed, and no document is
posted here. The native builder owns all six monetary fields. The only monetary
repair removes its copied, inactive opposite transaction side from a newly built
separate-advance clearing pair after verifying the exact native pair shape.
"""

from decimal import Decimal, DecimalException

from zatca_erpgulf.ksa_compliance.advance_ledger_budget import AdvanceLedgerBudgetError


def _number(value):
    try:
        if type(value) is bool:
            raise ValueError()
        result = Decimal(str(value or 0))
        if not result.is_finite():
            raise ValueError()
        return result
    except (DecimalException, TypeError, ValueError):
        raise AdvanceLedgerBudgetError('payment_ledger_currency_number') from None


def bind_native_payment_currency(payment, entry):
    """Retain the native runtime selector's units on a newly built GL row."""
    currency = payment.get('transaction_currency')
    if not currency:
        return entry  # Metadata construction outside the native build lifecycle.
    rate = payment.get('transaction_exchange_rate')
    if type(currency) is not str or len(currency) > 140 or _number(rate) <= 0:
        raise AdvanceLedgerBudgetError('payment_ledger_currency_header')
    if entry.get('transaction_currency') not in (None, '', currency):
        raise AdvanceLedgerBudgetError('payment_ledger_currency_conflict')
    existing_rate = entry.get('transaction_exchange_rate')
    if existing_rate is not None and _number(existing_rate) <= 0:
        raise AdvanceLedgerBudgetError('payment_ledger_currency_conflict')
    entry['transaction_currency'] = currency
    if existing_rate is None:
        entry['transaction_exchange_rate'] = rate
    # Native16 can explicitly set a party-row rate different from the runtime
    # selector. Preserve that recorded native field; it is not our FX policy.
    return entry


def clear_copied_advance_transaction_side(payment, reference, rows):
    """Remove only the proven inherited credit-transaction field, before toggle.

    Native15/16 reuses an args dictionary when reversing its credit into the
    separate advance-account debit. Base/account credit are cleared, but the
    credit transaction field survives. Correct upstream pairs are unchanged.
    Unknown/conflicting new pairs hold rather than receiving a guessed amount.
    """
    if len(rows) != 2:
        raise AdvanceLedgerBudgetError('payment_ledger_clearing_shape')
    original, advance = rows
    stale = _number(advance.get('credit_in_transaction_currency'))
    if not stale:
        return
    identity = (payment.get('company'), 'Payment Entry', payment.get('name'), 'Customer', payment.get('party'))
    def row_identity(row):
        return tuple(row.get(field) for field in ('company', 'voucher_type', 'voucher_no', 'party_type', 'party'))
    first = tuple(_number(original.get(field)) for field in (
        'credit', 'credit_in_account_currency', 'credit_in_transaction_currency'))
    second = tuple(_number(advance.get(field)) for field in (
        'debit', 'debit_in_account_currency', 'debit_in_transaction_currency'))
    if (row_identity(original) != identity or row_identity(advance) != identity
            or (original.get('account'), advance.get('account')) != (reference.get('account'), payment.get('party_account'))
            or original.get('account') == advance.get('account')
            or (original.get('against_voucher_type'), original.get('against_voucher')) != (
                'Sales Invoice', reference.get('reference_name'))
            or (advance.get('against_voucher_type'), advance.get('against_voucher')) != ('Payment Entry', payment.get('name'))
            or any(row.get('voucher_detail_no') != reference.get('name') for row in rows)
            or first != second or not all(first) or first[2] != stale
            or any(_number(original.get(field)) for field in ('debit', 'debit_in_account_currency', 'debit_in_transaction_currency'))
            or any(_number(advance.get(field)) for field in ('credit', 'credit_in_account_currency'))):
        raise AdvanceLedgerBudgetError('payment_ledger_clearing_shape')
    advance['credit_in_transaction_currency'] = 0
