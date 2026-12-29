"""Pure recorded identity admission and transaction rebinding for saved rows."""

from collections import defaultdict
from decimal import Decimal, localcontext

from zatca_erpgulf.ksa_compliance.advance_ledger_budget import AdvanceLedgerBudgetError
from zatca_erpgulf.ksa_compliance.money_apportionment import apportion_money
from .receivable_writeoff_vectors import KEY, PAIRS, groups, number
from .receivable_writeoff_distribution import quantum


def admit(recorded, projected):
    old, new = groups(recorded), groups(projected, projected=True)
    if not old or set(old) != set(new):
        raise AdvanceLedgerBudgetError('receivable_writeoff_repost_identity')
    if any(old[key][0][:2] != new[key][0][:2] for key in old):
        raise AdvanceLedgerBudgetError('receivable_writeoff_repost_amount')
    directions = defaultdict(set)
    for row in projected:
        base = number(row.get('debit'))-number(row.get('credit'))
        account = number(row.get('debit_in_account_currency'))-number(row.get('credit_in_account_currency'))
        if (not base or base*account < 0 or any(number(row.get(field)) < 0 for pair in PAIRS[:2] for field in pair) or
                any(number(row.get(debit)) and number(row.get(credit)) for debit, credit in PAIRS[:2])):
            raise AdvanceLedgerBudgetError('receivable_writeoff_repost_sides')
        directions[tuple(row.get(field) or None for field in KEY)].add(1 if base > 0 else -1)
    if any(len(values) != 1 for values in directions.values()):
        raise AdvanceLedgerBudgetError('receivable_writeoff_repost_distribution')
    return old


def bind(recorded, projected, *, company_currency, precision):
    """Stage all row shares before changing a native map; no current debt/rate."""
    with localcontext() as context:
        context.prec = 160
        old = admit(recorded, projected)
        units = {(currency, rate) for values, currency, rate in old.values()}
        if len(units) != 1:
            raise AdvanceLedgerBudgetError('receivable_writeoff_history_units')
        currency, rate = next(iter(units))
        by_key, changed = defaultdict(list), []
        for row in projected:
            by_key[tuple(row.get(field) or None for field in KEY)].append(row)
        for key, rows in by_key.items():
            (base, account, transaction), currency, rate = old[key]
            if currency == company_currency:
                if rate != 1 or transaction != base:
                    raise AdvanceLedgerBudgetError('receivable_writeoff_distribution_unit')
                shares = [number(row.get('debit'))-number(row.get('credit')) for row in rows]
            elif currency == key[2]:
                if transaction != account:
                    raise AdvanceLedgerBudgetError('receivable_writeoff_distribution_unit')
                shares = [number(row.get('debit_in_account_currency'))-number(row.get('credit_in_account_currency')) for row in rows]
            elif len(rows) == 1:
                shares = [transaction]
            else:
                sign = 1 if base > 0 else -1
                weights = [abs(number(row.get('debit'))-number(row.get('credit'))) for row in rows]
                try:
                    shares = [value*sign for value in apportion_money(abs(transaction), weights, quantum=quantum(precision))]
                except ValueError:
                    raise AdvanceLedgerBudgetError('receivable_writeoff_repost_distribution') from None
            changed.extend((row, value) for row, value in zip(rows, shares))
        for row, value in changed:
            row.update(transaction_currency=currency, transaction_exchange_rate=float(rate),
                debit_in_transaction_currency=float(max(value, 0)), credit_in_transaction_currency=float(max(-value, 0)))
        return currency, rate
