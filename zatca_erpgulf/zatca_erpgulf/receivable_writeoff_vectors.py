"""Pure recorded write-off vector proof, independent of sites and settings."""

from collections import defaultdict
from decimal import Decimal, InvalidOperation, localcontext

from zatca_erpgulf.ksa_compliance.advance_ledger_budget import AdvanceLedgerBudgetError


KEY = ('company', 'account', 'account_currency', 'party_type', 'party',
    'against_voucher_type', 'against_voucher', 'finance_book')


PAIRS = (('debit', 'credit'), ('debit_in_account_currency', 'credit_in_account_currency'),
    ('debit_in_transaction_currency', 'credit_in_transaction_currency'))


MAX_STORED = Decimal('999999999999.999999999')


def number(value):
    try:
        if type(value) is bool:
            raise ValueError
        result = Decimal(str(value or 0))
        if (not result.is_finite() or result.copy_abs() > MAX_STORED or
                result.as_tuple().exponent < -9):
            raise ValueError
        return result
    except (ValueError, InvalidOperation):
        raise AdvanceLedgerBudgetError('receivable_writeoff_history_money') from None


def groups(rows, *, projected=False, dimensions=()):
    """Preserve reference/unit vectors; dimensions remain native redistribution."""
    with localcontext() as context:
        context.prec = 160
        totals, units = defaultdict(lambda: [Decimal(0)] * 3), defaultdict(set)
        for row in rows:
            key = tuple(row.get(field) or None for field in (*KEY, *dimensions))
            if not all(type(value) is str and value for value in key[:3]):
                raise AdvanceLedgerBudgetError('receivable_writeoff_history_identity')
            # Native builders may calculate an unrounded transaction amount
            # using today's first-row currency. Only stored history owns that
            # unit; compare the native base/account map before restoring it.
            for index, (debit, credit) in enumerate(PAIRS[:2] if projected else PAIRS):
                totals[key][index] += number(row.get(debit)) - number(row.get(credit))
            if not projected:
                units[key].add((row.get('transaction_currency'), number(row.get('transaction_exchange_rate'))))
        result = {}
        for key, values in totals.items():
            if not any(values):
                continue
            if projected:
                result[key] = (tuple(values), None, None)
                continue
            if len(units[key]) != 1:
                raise AdvanceLedgerBudgetError('receivable_writeoff_history_units')
            currency, rate = next(iter(units[key]))
            if type(currency) is not str or not currency or rate <= 0:
                raise AdvanceLedgerBudgetError('receivable_writeoff_history_units')
            result[key] = (tuple(values), currency, rate)
        return result
