"""Keep base-only system exchange journals coherent in their currency units.

Foreign account quantities remain zero. A company-currency account amount is
its already recorded base amount; no FX lookup, division or tax calculation is
performed. Only newly built journal/GL data is prepared here. Readers never call
these helpers to repair history or authorize a posting/repost.
"""

from decimal import localcontext

from zatca_erpgulf.ksa_compliance.advance_ledger_budget import AdvanceLedgerBudgetError, ZERO


REVIEW = 'The exchange gain/loss journal currency amounts could not be reconciled. Review the journal before posting.'


def _scope(journal):
    return (journal.get('voucher_type') == 'Exchange Gain Or Loss'
        and journal.get('multi_currency') in (1, True) and journal.get('is_system_generated') in (1, True))


def _money(value):
    from .advance_ledger_release import _money as recorded_money
    if type(value) is bool:
        raise AdvanceLedgerBudgetError('exchange_journal_money')
    return recorded_money(value)


def _checked_rows(rows, company_currency, *, fields, round_field=None):
    if type(company_currency) is not str or not company_currency or len(company_currency) > 140:
        raise AdvanceLedgerBudgetError('exchange_journal_company_currency')
    updates, total = [], ZERO
    for row in rows:
        currency = row.get('account_currency')
        debit, credit, account_debit, account_credit = (_money(
            round_field(row, field) if round_field is not None else row.get(field)) for field in fields)
        if not currency or debit < 0 or credit < 0 or debit and credit:
            raise AdvanceLedgerBudgetError('exchange_journal_shape')
        if currency == company_currency:
            if account_debit not in (ZERO, debit) or account_credit not in (ZERO, credit):
                raise AdvanceLedgerBudgetError('exchange_journal_account_amount')
            updates.append((row, debit, credit))
        elif account_debit or account_credit:
            raise AdvanceLedgerBudgetError('exchange_journal_foreign_quantity')
        total += debit-credit
    if not rows or total:
        raise AdvanceLedgerBudgetError('exchange_journal_base_balance')
    return updates


def prepare_exchange_accounts(journal, company_currency, *, round_field=None):
    """Complete only local account identities after native amount validation."""
    if not _scope(journal):
        return
    with localcontext() as context:
        context.prec = 160
        updates = _checked_rows(journal.get('accounts') or (), company_currency,
            fields=('debit', 'credit', 'debit_in_account_currency', 'credit_in_account_currency'), round_field=round_field)
        for row, debit, credit in updates:
            # Keep native Currency values at the Document boundary. The checks
            # above use Decimal; no float conversion/rate is introduced.
            row.debit_in_account_currency = round_field(row, 'debit') if round_field else row.get('debit') or 0
            row.credit_in_account_currency = round_field(row, 'credit') if round_field else row.get('credit') or 0


def bind_exchange_gl(journal, rows, company_currency):
    """Express a base-only journal's balanced transaction vector in base units."""
    if not _scope(journal):
        return rows
    with localcontext() as context:
        context.prec = 160
        _checked_rows(rows, company_currency,
            fields=('debit', 'credit', 'debit_in_account_currency', 'credit_in_account_currency'))
        # A writer must run native validation/our account identity preparation
        # before this handoff. Do not silently diverge GL from its saved rows.
        for row in rows:
            if row.get('account_currency') == company_currency and (
                    _money(row.get('debit_in_account_currency')) != _money(row.get('debit'))
                    or _money(row.get('credit_in_account_currency')) != _money(row.get('credit'))):
                raise AdvanceLedgerBudgetError('exchange_journal_unprepared_account')
        for row in rows:
            row.update(transaction_currency=company_currency, transaction_exchange_rate=1,
                debit_in_transaction_currency=row.get('debit') or 0,
                credit_in_transaction_currency=row.get('credit') or 0)
        journal.transaction_currency, journal.transaction_exchange_rate = company_currency, 1
    return rows
