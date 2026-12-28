"""Read-only write-off selection from recorded invoice/reference balances.

An advance marker is not a reason to hide an actual receivable. Selection does
not post a Journal Entry or repair a cached invoice balance. The native journal
builder still owns draft rows and validation; its foreign-unit balancing needs
separate qualification before those rows can enter that builder.
"""

import frappe
from frappe import _
from frappe.query_builder import Criterion
from frappe.query_builder.functions import Sum
from erpnext.accounts.utils import build_qb_match_conditions

from zatca_erpgulf.ksa_compliance.advance_ledger_budget import AdvanceLedgerBudgetError
from .advance_payment_collection import _amount
from .receivable_report import REVIEW
from .receivable_selector import read_invoice_reference_balances
from .template_vat_source import fail_declared_vat
from .zatca_runtime import supports_advance_deduction_schema


def _candidates(company, maximum):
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
        ple.against_voucher_no, ple.account_currency, quantity.as_('outstanding'))
        .where((ple.company == company) & (ple.party_type == 'Customer') &
            (ple.account_type == 'Receivable') & (ple.delinked == 0) &
            (ple.against_voucher_type == 'Sales Invoice'))
        .groupby(ple.company, ple.account, ple.party, ple.against_voucher_no, ple.account_currency)
        .having(quantity > 0).as_('writeoff_balances'))
    saved = invoice.outstanding_amount > 0
    current = balances.outstanding > 0
    if maximum is not None:
        saved &= invoice.outstanding_amount <= maximum
        current &= balances.outstanding <= maximum
    return (frappe.qb.from_(invoice).left_join(account).on(account.name == invoice.debit_to)
        .left_join(owner).on(owner.name == invoice.company)
        .left_join(balances).on((invoice.name == balances.against_voucher_no) &
            (invoice.company == balances.company) & (invoice.debit_to == balances.account) &
            (invoice.customer == balances.party) & (account.account_currency == balances.account_currency))
        .select(invoice.name, invoice.debit_to.as_('account'), invoice.customer.as_('party'),
            invoice.outstanding_amount, account.company.as_('account_company'), account.account_type,
            account.account_currency, owner.default_currency.as_('company_currency'))
        .where((invoice.company == company) & (invoice.docstatus == 1) & (saved | current))
        .where(Criterion.all(build_qb_match_conditions('Sales Invoice')))
        .orderby(invoice.name).run(as_dict=True))


def _recorded_values(document):
    frappe.has_permission('Sales Invoice', 'read', throw=True)
    declared = document.get('write_off_amount')
    maximum = _amount(0 if declared is None else declared)
    maximum = maximum if maximum > 0 else None
    headers = _candidates(document.company, maximum)
    if not headers:
        return []
    for party in sorted({row.party for row in headers}):
        frappe.has_permission('Customer', 'read', party, throw=True)
    actual = read_invoice_reference_balances([row.name for row in headers], company=document.company)
    result = []
    for row in headers:
        key = (row.account, row.name, row.party, row.account_currency)
        due = actual.get(key)
        if (row.account_company != document.company or row.account_type != 'Receivable'
                or due is None or _amount(due) != _amount(row.outstanding_amount) or _amount(due) <= 0):
            raise AdvanceLedgerBudgetError('receivable_writeoff_balance')
        if not row.company_currency or row.account_currency != row.company_currency:
            # The installed bulk builder adds account quantities to one blank
            # counterleg. Do not silently add USD to SAR or treat USD as SAR.
            raise AdvanceLedgerBudgetError('receivable_writeoff_currency')
        if maximum is not None and _amount(due) > maximum:
            raise AdvanceLedgerBudgetError('receivable_writeoff_limit')
        result.append(frappe._dict(name=row.name, account=row.account, party=row.party,
            outstanding_amount=row.outstanding_amount))
    return result


def get_values(document, native):
    """Keep the native payable/old-schema call; qualify Customer candidates."""
    if document.write_off_based_on != 'Accounts Receivable' or not supports_advance_deduction_schema():
        return native()
    try:
        return _recorded_values(document)
    except AdvanceLedgerBudgetError as error:
        fail_declared_vat(frappe, _, 'receivable_writeoff', REVIEW, error.code)
