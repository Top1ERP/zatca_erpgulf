"""Native payment/reconciliation callers with an explicit recorded query provider.

Each private callable retains its installed code and all other native services.
Only its declared dependency changes; no module globals are patched for a user
request. Payment terms, orders, rates and native validation stay on the installed
caller. Customer negative header fields use bound predicates and a current
ledger consistency check; they remain distinct from bank-cash authorization.
"""

import json
import re

import frappe
import erpnext
from frappe import _
from frappe.query_builder import Case, Criterion
from frappe.query_builder.terms import ParameterizedValueWrapper as ValueWrapper
from frappe.query_builder.functions import Sum
from erpnext.accounts.utils import get_outstanding_invoices as _native_invoices
from erpnext.accounts.doctype.payment_entry import payment_entry as _native_references
from erpnext.accounts.doctype.payment_reconciliation.payment_reconciliation import PaymentReconciliation
from erpnext.accounts.doctype.accounting_dimension.accounting_dimension import get_dimensions
from erpnext.accounts.utils import build_qb_match_conditions

from zatca_erpgulf.ksa_compliance.advance_ledger_budget import AdvanceLedgerBudgetError
from .native_callables import bind_native_callable
from .advance_payment_collection import _amount
from .receivable_report import REVIEW
from .receivable_selector import RecordedQueryPaymentLedger
from .template_vat_source import fail_declared_vat
from .zatca_runtime import supports_advance_deduction_schema


_native_invoice_entries = PaymentReconciliation.get_invoice_entries


def _erp_major():
    value = str(getattr(erpnext, '__version__', '')).split('.')[0]
    if value not in ('15', '16'):
        raise AdvanceLedgerBudgetError('receivable_selector_erp_version')
    return int(value)


def _negative_customer_references(values, party_type, party, account, account_currency, company_currency,
        cost_center=None, condition=None):
    """Keep native negative header fields; never execute its formatted SQL text.

    Discover both saved negative headers and current negative references. A
    stale nonnegative header must not silently hide ledger credit. The later
    proved balance check rejects inconsistencies without repairing stored money.
    """
    if party_type != 'Customer': return []
    if values.get('voucher_type') and values.get('voucher_no') and values['voucher_type'] != 'Sales Invoice':
        return []
    invoice = frappe.qb.DocType('Sales Invoice')
    ple = frappe.qb.DocType('Payment Ledger Entry')
    negative_scope = ((ple.delinked == 0) & (ple.party_type == 'Customer') &
        (ple.party == party) & (ple.account == account) & (ple.account_type == 'Receivable') &
        (ple.account_currency == account_currency) & (ple.against_voucher_type == 'Sales Invoice'))
    if values.get('company'):
        negative_scope &= ple.company == values['company']
    # Candidate eligibility follows invoice header filters below; current debt
    # includes every active payment in the operational account/party scope.
    # Group by company/account as well as reference identity so another unit or
    # company cannot supply a negative candidate for this invoice header.
    negatives = (frappe.qb.from_(ple).select(ple.company, ple.account, ple.against_voucher_no)
        .where(negative_scope).groupby(ple.company, ple.account, ple.against_voucher_no)
        .having(Sum(ple.amount_in_account_currency) < 0).as_('negative_references'))
    base = account_currency == company_currency
    total, rounded = ('base_grand_total', 'base_rounded_total') if base else ('grand_total', 'rounded_total')
    query = (frappe.qb.from_(invoice).left_join(negatives).on(
        (invoice.name == negatives.against_voucher_no) & (invoice.company == negatives.company) &
        (invoice.debit_to == negatives.account))
        .select(ValueWrapper('Sales Invoice').as_('voucher_type'),
        invoice.name.as_('voucher_no'), invoice.debit_to.as_('account'),
        Case().when(invoice[rounded] != 0, invoice[rounded]).else_(invoice[total]).as_('invoice_amount'),
        invoice.outstanding_amount, invoice.posting_date, invoice.due_date,
        invoice.conversion_rate.as_('exchange_rate'))
        .where((invoice.customer == party) & (invoice.debit_to == account) &
            (invoice.docstatus == 1) &
            ((invoice.outstanding_amount < 0) | negatives.against_voucher_no.isnotnull()))
        .where(Criterion.all(build_qb_match_conditions('Sales Invoice'))))
    # Native16 added this column to the negative response;15 callers retain
    # their original shape. The installed version is code metadata, not a site
    # setting or a user-supplied response-shape flag.
    if _erp_major() == 16:
        query = query.select(ValueWrapper(account_currency).as_('currency'))
    for field in ('company', 'cost_center'):
        if values.get(field): query = query.where(invoice[field] == values[field])
    if values.get('voucher_type') and values.get('voucher_no'):
        query = query.where(invoice.name == values['voucher_no'])
    for dimension in get_dimensions()[0]:
        name = dimension.fieldname
        if type(name) is not str or re.fullmatch('[a-z][a-z0-9_]*', name) is None:
            raise AdvanceLedgerBudgetError('receivable_selector_dimension')
        if values.get(name): query = query.where(invoice[name] == values[name])
    for field in ('posting_date', 'due_date'):
        if values.get('from_'+field): query = query.where(invoice[field] >= values['from_'+field])
        if values.get('to_'+field): query = query.where(invoice[field] <= values['to_'+field])
    rows = query.orderby(invoice.posting_date, invoice.name).run(as_dict=True)
    if rows:
        ple = frappe.qb.DocType('Payment Ledger Entry')
        common = [ple.party_type == 'Customer', ple.party == party, ple.account == account,
            ple.account_type == 'Receivable']
        if values.get('company'): common.append(ple.company == values['company'])
        current = RecordedQueryPaymentLedger().get_voucher_outstandings(
            vouchers=[frappe._dict(voucher_type='Sales Invoice', voucher_no=row.voucher_no) for row in rows],
            common_filter=common, get_payments=True)
        actual = {(row.account, row.voucher_no): _amount(row.outstanding_in_account_currency) for row in current}
        if any(actual.get((row.account, row.voucher_no)) != _amount(row.outstanding_amount) for row in rows):
            raise AdvanceLedgerBudgetError('receivable_selector_negative_balance')
    return rows


def get_outstanding_invoices(party_type, *args, **options):
    if party_type != 'Customer' or not supports_advance_deduction_schema():
        return _native_invoices(party_type, *args, **options)
    try:
        function = bind_native_callable(_native_invoices, QueryPaymentLedger=RecordedQueryPaymentLedger)
        return function(party_type, *args, **options)
    except AdvanceLedgerBudgetError as error:
        fail_declared_vat(frappe, _, 'receivable_selector', REVIEW, error.code)


def _selected_invoice(values, party_type, *args, **options):
    """Move native voucher identity predicates to the candidate/reference seam.

    Keeping them in common_filter would also discard receipts whose own voucher
    name differs from the requested invoice. Only the two exact native equality
    predicates are moved; company/party/permission and all unknown filters stay.
    """
    wanted = {'voucher_type': values.get('voucher_type'), 'voucher_no': values.get('voucher_no')}
    if not all(wanted.values()): return get_outstanding_invoices(party_type, *args, **options)
    common, moved = [], set()
    for term in options.get('common_filter') or ():
        fields = tuple(term.fields_())
        name = fields[0].name if len(fields) == 1 else None
        if (name in wanted and fields[0].table.get_table_name() == 'tabPayment Ledger Entry'
                and getattr(getattr(term, 'comparator', None), 'value', None) == '='
                and getattr(getattr(term, 'right', None), 'value', None) == wanted[name]):
            moved.add(name)
        else: common.append(term)
    if moved != set(wanted):
        raise AdvanceLedgerBudgetError('receivable_selector_voucher_contract')
    def factory():
        query = RecordedQueryPaymentLedger()
        query.selector_exact_voucher = (wanted['voucher_type'], wanted['voucher_no'])
        return query
    options['common_filter'] = common
    function = bind_native_callable(_native_invoices, QueryPaymentLedger=factory)
    return function(party_type, *args, **options)


def get_reference_documents(args, validate=False):
    values = json.loads(args) if isinstance(args, str) else args
    if values.get('party_type') != 'Customer' or not supports_advance_deduction_schema():
        return _native_references.get_outstanding_reference_documents(args, validate=validate)
    # Native16 also checks this. Keep an explicit boundary for15 and internal
    # callers; selecting references is a read, not invoice-write authorization.
    frappe.has_permission('Customer', 'read', values.get('party'), throw=True)
    try:
        def negative(*args, **options):
            return _negative_customer_references(values, *args, **options)
        def positive(*args, **options):
            return _selected_invoice(values, *args, **options)
        function = bind_native_callable(_native_references.get_outstanding_reference_documents, get_outstanding_invoices=positive,
            get_negative_outstanding_invoices=negative)
        return function(args, validate=validate)
    except AdvanceLedgerBudgetError as error:
        fail_declared_vat(frappe, _, 'receivable_selector', REVIEW, error.code)


def get_invoice_entries(document):
    if document.party_type != 'Customer' or not supports_advance_deduction_schema():
        return _native_invoice_entries(document)
    frappe.has_permission('Customer', 'read', document.party, throw=True)
    try:
        function = bind_native_callable(_native_invoice_entries, get_outstanding_invoices=get_outstanding_invoices)
        return function(document)
    except AdvanceLedgerBudgetError as error:
        fail_declared_vat(frappe, _, 'receivable_selector', REVIEW, error.code)
