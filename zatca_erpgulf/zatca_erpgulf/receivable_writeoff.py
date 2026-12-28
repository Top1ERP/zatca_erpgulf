"""Read-only write-off selection from recorded invoice/reference balances.

An advance marker is not a reason to hide an actual receivable. Selection does
not post a Journal Entry or repair a cached invoice balance. The qualified draft
uses recorded carrying vectors; native field conversion, reference validation
and GL projection remain native before an independently checked currency handoff.
"""

import frappe
import erpnext
from frappe import _
from frappe.utils import flt
from frappe.query_builder import Criterion
from frappe.query_builder.functions import Sum
from erpnext.accounts.utils import build_qb_match_conditions

from zatca_erpgulf.ksa_compliance.advance_ledger_budget import AdvanceLedgerBudgetError
from .advance_payment_collection import _amount
from .receivable_report import REVIEW
from .receivable_selector import read_invoice_reference_vectors
from .receivable_writeoff_currency import plan
from .template_vat_source import fail_declared_vat
from .zatca_runtime import supports_advance_deduction_schema


BALANCE_REVIEW = 'Review the write-off counter-account and use Make Difference Entry to refresh the draft amounts before saving.'


def _review(error):
    message = BALANCE_REVIEW if error.code.startswith('receivable_writeoff_counterleg') else REVIEW
    fail_declared_vat(frappe, _, 'receivable_writeoff', message, error.code)


def set_onload(document):
    # Transport-only capability, not a stored field or permission grant.
    document.set_onload('zatca_writeoff_supported', supports_advance_deduction_schema())


@frappe.whitelist()
def get_support():
    """Metadata-only capability for an unsaved form without server onload data."""
    frappe.has_permission('Journal Entry', 'read', throw=True)
    return bool(supports_advance_deduction_schema())


def _candidates(company, maximum, names=None):
    """Include current debt even when its saved header is incorrectly zero.

    Header visibility selects invoices; current balances include all their
    active receipts, irrespective of payment dimensions or posting dates.
    """
    invoice = frappe.qb.DocType('Sales Invoice')
    account = frappe.qb.DocType('Account')
    owner = frappe.qb.DocType('Company')
    ple = frappe.qb.DocType('Payment Ledger Entry')
    quantity = Sum(ple.amount_in_account_currency)
    balances = (frappe.qb.from_(ple).select(ple.company, ple.account, ple.party,
        ple.against_voucher_no, ple.account_currency, quantity.as_('outstanding'),
        Sum(ple.amount).as_('base_outstanding'))
        .where((ple.company == company) & (ple.party_type == 'Customer') &
            (ple.account_type == 'Receivable') & (ple.delinked == 0) &
            (ple.against_voucher_type == 'Sales Invoice'))
        .groupby(ple.company, ple.account, ple.party, ple.against_voucher_no, ple.account_currency)
        .having(quantity > 0).as_('writeoff_balances'))
    saved = invoice.outstanding_amount > 0
    current = balances.outstanding > 0
    if maximum is not None:
        # Native metadata labels write_off_amount in Company currency. A
        # foreign account quantity is not comparable to that ceiling. Saved
        # company-unit eligibility still detects stale headers; foreign units
        # use current base or require review when their balance is missing.
        saved &= (((account.account_currency == owner.default_currency) &
            (invoice.outstanding_amount <= maximum)) |
            ((account.account_currency != owner.default_currency) &
                ((balances.base_outstanding <= maximum) | balances.against_voucher_no.isnull())) |
            account.account_currency.isnull() | owner.default_currency.isnull())
        current &= balances.base_outstanding <= maximum
    query = (frappe.qb.from_(invoice).left_join(account).on(account.name == invoice.debit_to)
        .left_join(owner).on(owner.name == invoice.company)
        .left_join(balances).on((invoice.name == balances.against_voucher_no) &
            (invoice.company == balances.company) & (invoice.debit_to == balances.account) &
            (invoice.customer == balances.party) & (account.account_currency == balances.account_currency))
        .select(invoice.name, invoice.debit_to.as_('account'), invoice.customer.as_('party'),
            invoice.outstanding_amount, account.company.as_('account_company'), account.account_type,
            account.account_currency, owner.default_currency.as_('company_currency'))
        .where((invoice.company == company) & (invoice.docstatus == 1) & (saved | current))
        .where(Criterion.all(build_qb_match_conditions('Sales Invoice'))))
    if names is not None:
        query = query.where(invoice.name.isin(sorted(names)))
    return query.orderby(invoice.name).run(as_dict=True)


def _recorded_debts(document, names=None):
    frappe.has_permission('Sales Invoice', 'read', throw=True)
    declared = document.get('write_off_amount')
    maximum = _amount(0 if declared is None else declared)
    maximum = maximum if maximum > 0 else None
    headers = _candidates(document.company, maximum, names)
    if names is not None and {row.name for row in headers} != set(names):
        raise AdvanceLedgerBudgetError('receivable_writeoff_invoice_scope')
    if not headers:
        return []
    for party in sorted({row.party for row in headers}):
        frappe.has_permission('Customer', 'read', party, throw=True)
    actual = read_invoice_reference_vectors([row.name for row in headers], company=document.company)
    result = []
    for row in headers:
        key = (row.account, row.name, row.party, row.account_currency)
        vector = actual.get(key)
        base, due = vector if vector is not None else (None, None)
        if (row.account_company != document.company or row.account_type != 'Receivable'
                or due is None or _amount(due) != _amount(row.outstanding_amount) or _amount(due) <= 0):
            raise AdvanceLedgerBudgetError('receivable_writeoff_balance')
        if not row.company_currency or not row.account_currency:
            raise AdvanceLedgerBudgetError('receivable_writeoff_currency')
        if maximum is not None and _amount(base) > maximum:
            raise AdvanceLedgerBudgetError('receivable_writeoff_limit')
        result.append(dict(name=row.name, account=row.account, party=row.party,
            account_currency=row.account_currency, company_currency=row.company_currency,
            base=base, quantity=due))
    return result


def _recorded_values(document):
    return [frappe._dict(name=row['name'], account=row['account'], party=row['party'],
        outstanding_amount=row['quantity']) for row in _recorded_debts(document)]


def _enabled(document):
    return (document.get('write_off_based_on') == 'Accounts Receivable' and
        document.get('voucher_type') == 'Write Off Entry' and supports_advance_deduction_schema())


def _plan(document, debts, quantities=None):
    def rounded(field):
        precision = document.precision(field, 'accounts')
        if type(precision) is not int or not 0 <= precision <= 15:
            raise AdvanceLedgerBudgetError('receivable_writeoff_field_precision')
        return lambda value: flt(value, precision)
    return plan(debts, round_rate=rounded('exchange_rate'),
        round_quantity=rounded('credit_in_account_currency'), round_base=rounded('credit'), quantities=quantities)


def _document_plan(document, *, rebalance=False):
    """Bind requested quantities to current debt before rates or GL can use it."""
    entries, counters = [], []
    for row in document.get('accounts') or ():
        if row.get('reference_type') == 'Sales Invoice' and row.get('party_type') == 'Customer':
            entries.append(row)
        else:
            counters.append(row)
    names = [row.get('reference_name') for row in entries]
    if (not entries or len(counters) > 1 or (not rebalance and not counters) or
            any(type(name) is not str or not name for name in names)
            or len(set(names)) != len(names)):
        raise AdvanceLedgerBudgetError('receivable_writeoff_document_shape')
    planned = _plan(document, _recorded_debts(document, names),
        quantities={row.reference_name: row.get('credit_in_account_currency') for row in entries})
    by_name = {row['reference_name']: row for row in planned[:-1]}
    ordered = []
    for row in entries:
        expected = by_name[row.reference_name]
        if (row.account != expected['account'] or row.party != expected['party'] or
                row.account_currency != expected['account_currency'] or _amount(row.get('debit_in_account_currency')) != 0 or
                _amount(row.get('credit_in_account_currency')) != _amount(expected['credit_in_account_currency'])):
            raise AdvanceLedgerBudgetError('receivable_writeoff_document_amount')
        ordered.append((row, expected))
    counter, expected = (counters[0] if counters else None), planned[-1]
    if counter is not None:
        allowed_currency = (None, '', expected['account_currency']) if rebalance else (expected['account_currency'],)
        if (counter.get('party') or counter.get('party_type') or counter.get('reference_type') or counter.get('reference_name') or
                counter.get('account_currency') not in allowed_currency or _amount(counter.get('debit_in_account_currency')) < 0 or
                (not rebalance and _amount(counter.get('debit_in_account_currency')) != _amount(expected['debit_in_account_currency'])) or
                _amount(counter.get('credit_in_account_currency')) != 0):
            raise AdvanceLedgerBudgetError('receivable_writeoff_counterleg')
    ordered.append((counter, expected))
    return ordered


def balance_accounts(document, native, difference_account=None):
    """Refresh only the in-memory draft after the explicit native balance action."""
    if not _enabled(document):
        return native(difference_account=difference_account)
    try:
        if document.get('docstatus') != 0:
            raise AdvanceLedgerBudgetError('receivable_writeoff_document_state')
        ordered = _document_plan(document, rebalance=True)
        counter, expected = ordered[-1]
        account_name = (counter.get('account') if counter is not None else None) or difference_account
        if account_name:
            if type(account_name) is not str:
                raise AdvanceLedgerBudgetError('receivable_writeoff_counterleg_account')
            frappe.has_permission('Account', 'read', account_name, throw=True)
            account = frappe.qb.DocType('Account')
            owners = (frappe.qb.from_(account).select(account.company, account.account_currency)
                .where(account.name == account_name).run(as_dict=True))
            if (len(owners) != 1 or owners[0].company != document.company or
                    owners[0].account_currency != expected['account_currency']):
                raise AdvanceLedgerBudgetError('receivable_writeoff_counterleg_account')
        # No identity or money is changed until every source and account check
        # has succeeded. Preserve the user's selected counter-account.
        if counter is None:
            # Keep the native new-counter metadata; existing dimensions belong
            # to the user and must not be overwritten when rebalancing.
            cost_center = erpnext.get_default_cost_center(document.company)
            counter = document.append('accounts', dict(account=account_name, cost_center=cost_center))
            ordered[-1] = (counter, expected)
        elif not counter.get('account') and account_name:
            counter.account = account_name
        fields = ('account_currency', 'exchange_rate', 'debit', 'credit',
            'debit_in_account_currency', 'credit_in_account_currency')
        for row, values in ordered:
            row.update({field: values[field] for field in fields})
        if any(values['account_currency'] != expected['account_currency'] for row, values in ordered):
            document.multi_currency = 1
        document.set_total_debit_credit()
        document.validate_total_debit_and_credit()
        set_onload(document)
    except AdvanceLedgerBudgetError as error:
        _review(error)


def populate_accounts(document, native):
    if not _enabled(document):
        return native()
    try:
        rows = _plan(document, _recorded_debts(document))
        document.set('accounts', [])
        for values in rows or [dict(debit_in_account_currency=0)]:
            document.append('accounts', values)
        if rows and any(row.get('account_currency') != rows[-1]['account_currency'] for row in rows):
            document.multi_currency = 1
        document.set_total_debit_credit()
        document.validate_total_debit_and_credit()
        set_onload(document)
    except AdvanceLedgerBudgetError as error:
        _review(error)


def bind_exchange_rates(document):
    if not _enabled(document):
        return
    try:
        ordered = _document_plan(document)
        for row, expected in ordered:
            row.exchange_rate = expected['exchange_rate']
    except AdvanceLedgerBudgetError as error:
        _review(error)


def bind_gl(document, rows):
    if not _enabled(document):
        return rows
    try:
        ordered = _document_plan(document)
        expected = {(row.account, row.get('party_type'), row.get('party'), row.get('reference_type'),
            row.get('reference_name')): values for row, values in ordered}
        if len(expected) != len(rows):
            raise AdvanceLedgerBudgetError('receivable_writeoff_gl_shape')
        seen = set()
        for row in rows:
            key = (row.account, row.get('party_type'), row.get('party'), row.get('against_voucher_type'), row.get('against_voucher'))
            values = expected.get(key)
            if values is None or key in seen or row.account_currency != values['account_currency'] or any(
                    _amount(row.get(field)) != _amount(values[field]) for field in
                    ('debit', 'credit', 'debit_in_account_currency', 'credit_in_account_currency')):
                raise AdvanceLedgerBudgetError('receivable_writeoff_gl_amount')
            seen.add(key)
        currency = ordered[-1][1]['account_currency']
        for row in rows:
            row.update(transaction_currency=currency, transaction_exchange_rate=1,
                debit_in_transaction_currency=row.debit, credit_in_transaction_currency=row.credit)
        document.transaction_currency, document.transaction_exchange_rate = currency, 1
        return rows
    except AdvanceLedgerBudgetError as error:
        _review(error)


def get_values(document, native):
    """Keep the native payable/old-schema call; qualify Customer candidates."""
    if not _enabled(document):
        return native()
    try:
        return _recorded_values(document)
    except AdvanceLedgerBudgetError as error:
        _review(error)
