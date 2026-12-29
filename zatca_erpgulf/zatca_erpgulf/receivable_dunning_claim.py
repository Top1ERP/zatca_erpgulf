"""Current principal slices of a saved Dunning; no historical amount changes."""

from collections import defaultdict
from dataclasses import dataclass
from decimal import Decimal, localcontext

from zatca_erpgulf.ksa_compliance.advance_ledger_budget import AdvanceLedgerBudgetError
from .advance_payment_collection import _amount, recorded_posting_date
from .receivable_dunning import current_source


@dataclass(frozen=True, repr=False)
class CurrentDunningClaim:
    account: str
    principal: Decimal
    rows: tuple


def principal(document):
    """Bound selected historical rows by current saved terms/reference balances.

    Native single-term override uses current invoice debt. Several terms need
    their own consistent saved balances; an aggregate invoice balance cannot
    invent which term was paid. Only still-unpaid selected terms enter the new
    payment. A native Payment Entry has one party account, never a merged unit.
    """
    headers, due, terms = current_source(document, allow_zero=True)
    if not headers:
        raise AdvanceLedgerBudgetError('receivable_dunning_payment_source')
    with localcontext() as context:
        context.prec = 160
        totals, seen, selected, accounts = defaultdict(Decimal), set(), [], set()
        for row in document.get('overdue_payments') or ():
            key = row.get('sales_invoice'), row.get('payment_schedule')
            term = terms[key[0]].get(key[1])
            if key in seen or term is None:
                raise AdvanceLedgerBudgetError('receivable_dunning_schedule_identity')
            seen.add(key)
            if recorded_posting_date(row.get('due_date')) != recorded_posting_date(term.due_date):
                raise AdvanceLedgerBudgetError('receivable_dunning_due_date')
            recorded = _amount(row.get('outstanding'))
            current = due[key[0]] if len(terms[key[0]]) == 1 else _amount(term.outstanding)
            if recorded <= 0 or current < 0:
                raise AdvanceLedgerBudgetError('receivable_dunning_schedule_amount')
            amount = min(recorded, current)
            totals[key[0]] += amount
            if amount:
                accounts.add(headers[key[0]].account)
                selected.append(dict(sales_invoice=key[0], payment_schedule=key[1],
                    payment_term=row.get('payment_term'), due_date=row.get('due_date'),
                    outstanding=amount))
        if any(amount > due[name] for name, amount in totals.items()):
            raise AdvanceLedgerBudgetError('receivable_dunning_schedule_balance')
        # A fee-only payment still needs an unambiguous original party account.
        if not accounts: accounts = {row.account for row in headers.values()}
        if len(accounts) != 1:
            raise AdvanceLedgerBudgetError('receivable_dunning_payment_account')
        return CurrentDunningClaim(next(iter(accounts)), sum(totals.values(), Decimal(0)), tuple(selected))
