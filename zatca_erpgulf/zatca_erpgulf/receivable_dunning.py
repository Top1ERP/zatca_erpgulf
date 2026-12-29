"""Validate requested overdue debt without excluding advance invoices.

Native mapping, interest, fees, contacts and dunning levels remain native. This
read-only guard binds requested rows to their saved invoice/payment schedule and
current reference balance. It never allocates receipts or repairs historical
payment terms. Bank payment authorization remains a separate native operation.
"""

from collections import defaultdict
from decimal import Decimal, localcontext

import frappe
from frappe import _
from frappe.query_builder import Criterion
from erpnext.accounts.utils import build_qb_match_conditions

from zatca_erpgulf.ksa_compliance.advance_ledger_budget import AdvanceLedgerBudgetError
from .advance_payment_collection import _amount, recorded_posting_date
from .receivable_report import REVIEW
from .receivable_selector import read_invoice_reference_balances
from .template_vat_source import fail_declared_vat
from .zatca_runtime import supports_advance_deduction_schema


def current_source(document, *, allow_zero=False):
    """Share access/header/ledger/schedule custody for new and existing claims.

    The historical-payment caller may observe zero current debt. Creation still
    requires a positive current claim and exact saved requested amounts below.
    Neither route rewrites the saved schedule or the original Dunning.
    """
    requested = document.get('overdue_payments') or []
    if not requested:
        return {}, {}, {}
    names = {row.get('sales_invoice') for row in requested}
    if any(type(name) is not str or not name for name in names):
        raise AdvanceLedgerBudgetError('receivable_dunning_identity')
    frappe.has_permission('Sales Invoice', 'read', throw=True)
    frappe.has_permission('Customer', 'read', document.customer, throw=True)
    invoice = frappe.qb.DocType('Sales Invoice')
    account = frappe.qb.DocType('Account')
    headers = (frappe.qb.from_(invoice).left_join(account).on(account.name == invoice.debit_to)
        .select(invoice.name, invoice.debit_to.as_('account'), invoice.customer.as_('party'),
            invoice.currency, invoice.outstanding_amount, account.account_currency,
            account.company.as_('account_company'), account.account_type)
        .where((invoice.name.isin(sorted(names))) & (invoice.company == document.company) &
            (invoice.customer == document.customer) & (invoice.docstatus == 1) & (invoice.is_return == 0))
        .where(Criterion.all(build_qb_match_conditions('Sales Invoice'))).run(as_dict=True))
    if {row.name for row in headers} != names:
        raise AdvanceLedgerBudgetError('receivable_dunning_invoice_scope')
    actual = read_invoice_reference_balances(names, company=document.company)
    due = {}
    for row in headers:
        value = actual.get((row.account, row.name, row.party, row.account_currency))
        if (row.account_company != document.company or row.account_type != 'Receivable' or value is None
                or _amount(value) != _amount(row.outstanding_amount) or _amount(value) < 0
                or not allow_zero and _amount(value) == 0):
            raise AdvanceLedgerBudgetError('receivable_dunning_balance')
        if row.account_currency != row.currency or row.currency != document.currency:
            # Native overdue rows carry invoice-currency labels but use saved
            # account outstanding. No current/guessed FX can reconcile these.
            raise AdvanceLedgerBudgetError('receivable_dunning_currency')
        due[row.name] = _amount(value)
    schedule = frappe.qb.DocType('Payment Schedule')
    terms = (frappe.qb.from_(schedule).select(schedule.name, schedule.parent, schedule.due_date,
        schedule.outstanding).where((schedule.parent.isin(sorted(names))) &
            (schedule.parenttype == 'Sales Invoice') & (schedule.parentfield == 'payment_schedule'))
        .run(as_dict=True))
    by_invoice = defaultdict(dict)
    for row in terms:
        if row.name in by_invoice[row.parent]:
            raise AdvanceLedgerBudgetError('receivable_dunning_schedule_identity')
        by_invoice[row.parent][row.name] = row
    with localcontext() as context:
        context.prec = 160
        for name, saved in by_invoice.items():
            if len(saved) > 1 and sum((_amount(item.outstanding) for item in saved.values()), Decimal(0)) != due[name]:
                raise AdvanceLedgerBudgetError('receivable_dunning_schedule_balance')
    return {row.name: row for row in headers}, due, by_invoice


def _validate(document):
    headers, due, by_invoice = current_source(document)
    with localcontext() as context:
        context.prec = 160
        totals, seen = defaultdict(Decimal), set()
        requested = document.get('overdue_payments') or []
        for row in requested:
            key = (row.sales_invoice, row.get('payment_schedule'))
            term = by_invoice[row.sales_invoice].get(key[1])
            if key in seen or term is None:
                raise AdvanceLedgerBudgetError('receivable_dunning_schedule_identity')
            seen.add(key)
            date = recorded_posting_date(term.due_date)
            if (recorded_posting_date(row.get('due_date')) != date or
                    date >= recorded_posting_date(document.posting_date)):
                raise AdvanceLedgerBudgetError('receivable_dunning_due_date')
            amount = _amount(row.get('outstanding'))
            if len(by_invoice[row.sales_invoice]) == 1:
                # The native mapper explicitly replaces a single term's saved
                # amount with invoice outstanding. Preserve that convention.
                expected = due[row.sales_invoice]
            else:
                expected = _amount(term.outstanding)
            if amount <= 0 or amount != expected:
                raise AdvanceLedgerBudgetError('receivable_dunning_schedule_amount')
            totals[row.sales_invoice] += amount
        if any(amount > due[name] for name, amount in totals.items()):
            raise AdvanceLedgerBudgetError('receivable_dunning_schedule_balance')


def validate(document):
    if not supports_advance_deduction_schema():
        return
    try:
        _validate(document)
    except AdvanceLedgerBudgetError as error:
        fail_declared_vat(frappe, _, 'receivable_dunning', REVIEW, error.code)
