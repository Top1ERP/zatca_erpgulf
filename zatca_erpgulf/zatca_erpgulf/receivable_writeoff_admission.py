"""Read-only saved-map admission and uncached Account/Company custody checks."""

from frappe.query_builder.terms import NamedParameterWrapper

from zatca_erpgulf.ksa_compliance.advance_ledger_budget import AdvanceLedgerBudgetError
from .receivable_writeoff_identity import admit


def projected(document, runtime):
    """Use the original builder; restore its transient header/party flags."""
    function = getattr(document, '_native_gl_map', None)
    if not callable(function):
        raise AdvanceLedgerBudgetError('receivable_writeoff_repost_native_builder')
    missing = object()
    values = {name: document.get(name, missing) for name in ('transaction_currency', 'transaction_exchange_rate')}
    flags = runtime.flags
    party = flags.get('party_not_required', missing)
    try:
        return function()
    finally:
        for name, value in values.items():
            if value is missing:
                (document if isinstance(document, dict) else document.__dict__).pop(name, None)
            else:
                setattr(document, name, value)
        if party is missing: flags.pop('party_not_required', None)
        else: flags.party_not_required = party


def accounts(document, rows, runtime, *, lock=False):
    """One parameterized current read; shared locks permit concurrent readers.

    Native posting owns the transaction. Locks only protect the selected masters
    against edits until that transaction ends, and never commit or roll back.
    Preview uses the same check without locks. Cached Account values cannot
    authorize a different Company or currency after a master edit.
    """
    names = sorted({row.get('account') for row in rows if row.get('account')})
    if not names:
        raise AdvanceLedgerBudgetError('receivable_writeoff_repost_accounts')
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
            raise AdvanceLedgerBudgetError('receivable_writeoff_repost_backend')
        statement += suffix
    records = runtime.db.sql(statement, parameters, as_dict=True)
    master = {row.name: row for row in records}
    if len(records) != len(names) or set(master) != set(names):
        raise AdvanceLedgerBudgetError('receivable_writeoff_repost_accounts')
    for row in rows:
        actual = master[row.get('account')]
        if (row.get('company') != document.company or actual.company != document.company or
                actual.default_currency != document.company_currency or
                (actual.account_currency or actual.default_currency) != row.get('account_currency')):
            raise AdvanceLedgerBudgetError('receivable_writeoff_repost_account_master')


def before_reversal(document, recorded, runtime):
    current = projected(document, runtime)
    admit(recorded, current)
    accounts(document, recorded, runtime, lock=True)
