"""Uncached shared Account/Company identity custody under caller transactions."""

from frappe.query_builder.terms import NamedParameterWrapper

from zatca_erpgulf.ksa_compliance.advance_ledger_budget import AdvanceLedgerBudgetError


def require_accounts(document, rows, runtime, *, lock=False, code_prefix="receivable_writeoff_repost"):
    """One parameterized current read; shared locks permit concurrent readers.

    Native posting owns the transaction. Locks only protect the selected masters
    against edits until that transaction ends, and never commit or roll back.
    Preview uses the same check without locks. Cached Account values cannot
    authorize a different Company or currency after a master edit.
    """
    names = sorted({row.get('account') for row in rows if row.get('account')})
    if not names:
        raise AdvanceLedgerBudgetError(code_prefix+'_accounts')
    account, company = runtime.qb.DocType('Account'), runtime.qb.DocType('Company')
    query = (runtime.qb.from_(account).join(company).on(account.company == company.name)
        .select(account.name, account.company, account.account_currency, company.default_currency)
        .where(account.name.isin(names)).orderby(account.name))
    collector = NamedParameterWrapper()
    statement = query.get_sql(param_wrapper=collector)
    parameters = collector.get_parameters()
    if lock:
        backend = getattr(runtime.db, 'db_type', None)
        suffix = {'mariadb': ' LOCK IN SHARE MODE', 'postgres': ' FOR SHARE'}.get(backend)
        if suffix is None:
            raise AdvanceLedgerBudgetError(code_prefix+'_backend')
        statement += suffix
    records = runtime.db.sql(statement, parameters, as_dict=True)
    master = {row.name: row for row in records}
    if len(records) != len(names) or set(master) != set(names):
        raise AdvanceLedgerBudgetError(code_prefix+'_accounts')
    for row in rows:
        actual = master[row.get('account')]
        if (row.get('company') != document.company or actual.company != document.company or
                actual.default_currency != document.company_currency or
                (actual.account_currency or actual.default_currency) != row.get('account_currency')):
            raise AdvanceLedgerBudgetError(code_prefix+'_account_master')
