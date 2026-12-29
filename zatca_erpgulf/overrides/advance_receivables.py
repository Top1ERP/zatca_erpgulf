from __future__ import annotations

import frappe
from frappe import _
from frappe.utils import flt

from erpnext.accounts.doctype.dunning.dunning import Dunning
from erpnext.accounts.doctype.journal_entry.journal_entry import JournalEntry
from erpnext.accounts.doctype.payment_reconciliation.payment_reconciliation import (
    PaymentReconciliation,
)

from zatca_erpgulf.zatca_erpgulf.zatca_runtime import (
    supports_advance_payment_marker,
)
from zatca_erpgulf.ksa_compliance.advance_ledger_budget import AdvanceLedgerBudgetError
from zatca_erpgulf.zatca_erpgulf import journal_exchange_currency
from zatca_erpgulf.zatca_erpgulf import receivable_selection_api
from zatca_erpgulf.zatca_erpgulf import receivable_writeoff
from zatca_erpgulf.zatca_erpgulf import receivable_dunning
from zatca_erpgulf.zatca_erpgulf import receivable_writeoff_history
from zatca_erpgulf.zatca_erpgulf.template_vat_source import fail_declared_vat
# Preserve the earlier import path without another summary implementation.
from zatca_erpgulf.overrides.receivable_report import ZatcaAccountsReceivableSummary


def _row_value(row, fieldname, default=None):
    getter = getattr(row, "get", None)
    if callable(getter):
        return getter(fieldname, default)
    return getattr(row, fieldname, default)


def _marker_field() -> str:
    meta = frappe.get_meta("Sales Invoice")
    if meta.has_field("is_advance_payment"):
        return "is_advance_payment"
    if meta.has_field("custom_is_advance_payment"):
        return "custom_is_advance_payment"
    return ""


def get_advance_invoice_names(invoice_names) -> set[str]:
    """Resolve only supplied names, and never touch marker SQL on old Sites."""
    names = {str(name) for name in invoice_names if name}
    if not names or not supports_advance_payment_marker():
        return set()

    marker_field = _marker_field()
    if not marker_field:
        return set()

    return set(
        frappe.get_all(
            "Sales Invoice",
            filters={"name": ["in", sorted(names)], marker_field: 1},
            pluck="name",
        )
    )


def filter_advance_invoice_rows(
    rows,
    *,
    voucher_type_field: str,
    voucher_no_field: str,
) -> list:
    rows = list(rows or [])
    candidates = {
        _row_value(row, voucher_no_field)
        for row in rows
        if _row_value(row, voucher_type_field) == "Sales Invoice"
    }
    excluded = get_advance_invoice_names(candidates)
    if not excluded:
        return rows

    return [
        row
        for row in rows
        if not (
            _row_value(row, voucher_type_field) == "Sales Invoice"
            and _row_value(row, voucher_no_field) in excluded
        )
    ]


@frappe.whitelist()
def get_outstanding_reference_documents(args, validate=False):
    return receivable_selection_api.get_reference_documents(args, validate=validate)


class ZatcaPaymentReconciliation(PaymentReconciliation):
    def get_invoice_entries(self):
        return receivable_selection_api.get_invoice_entries(self)


class ZatcaJournalEntry(JournalEntry):
    def _native_gl_map(self):
        """Saved native amounts/identity, without current-debt or replay binding."""
        return super().build_gl_map()

    def make_gl_entries(self, cancel=0, adv_adj=0):
        return receivable_writeoff_history.make_gl_entries(self, super().make_gl_entries, cancel, adv_adj)

    def onload(self):
        result = super().onload()
        receivable_writeoff.set_onload(self)
        return result

    @frappe.whitelist()
    def get_balance(self, difference_account=None):
        return receivable_writeoff.balance_accounts(self, super().get_balance, difference_account)

    @frappe.whitelist()
    def get_outstanding_invoices(self):
        return receivable_writeoff.populate_accounts(self, super().get_outstanding_invoices)

    def set_exchange_rate(self):
        result = super().set_exchange_rate()
        receivable_writeoff.bind_exchange_rates(self)
        return result

    def set_amounts_in_company_currency(self):
        result = super().set_amounts_in_company_currency()
        try:
            journal_exchange_currency.prepare_exchange_accounts(self, self.company_currency,
                round_field=lambda row, name: flt(row.get(name), row.precision(name)))
        except AdvanceLedgerBudgetError as error:
            fail_declared_vat(frappe, _, 'exchange_journal_currency', journal_exchange_currency.REVIEW, error.code)
        return result

    def build_gl_map(self):
        rows = self._native_gl_map()
        try:
            rows = journal_exchange_currency.bind_exchange_gl(self, rows, self.company_currency)
            if receivable_writeoff_history.is_repost(self):
                return receivable_writeoff_history.bind_gl(self, rows)
            return receivable_writeoff.bind_gl(self, rows)
        except AdvanceLedgerBudgetError as error:
            fail_declared_vat(frappe, _, 'exchange_journal_currency', journal_exchange_currency.REVIEW, error.code)

    def get_values(self):
        return receivable_writeoff.get_values(self, super().get_values)


class ZatcaDunning(Dunning):
    def validate(self):
        receivable_dunning.validate(self)
        return super().validate()


@frappe.whitelist()
def create_dunning(source_name, target_doc=None, ignore_permissions=False):
    from erpnext.accounts.doctype.sales_invoice.sales_invoice import (
        create_dunning as standard_create_dunning,
    )

    return standard_create_dunning(source_name, target_doc, ignore_permissions)


@frappe.whitelist()
@frappe.read_only()
def run_query_report(
    report_name,
    filters=None,
    user=None,
    ignore_prepared_report=False,
    custom_columns=None,
    is_tree=False,
    parent_field=None,
    are_default_filters=True,
    js_filters=None,
):
    from frappe.desk.query_report import run as standard_run

    options = dict(
        filters=filters,
        user=user,
        ignore_prepared_report=ignore_prepared_report,
        custom_columns=custom_columns,
        is_tree=is_tree,
        parent_field=parent_field,
        are_default_filters=are_default_filters,
    )
    # Frappe16 supplies client filter definitions for permission validation.
    # Frappe15 has no such argument, so keep its ordinary call shape intact.
    if js_filters is not None:
        options['js_filters'] = js_filters
    result = standard_run(report_name, **options)
    # Standard detail/summary executors now run inside Frappe's permission,
    # custom/prepared-result and total-row pipeline. Never post-filter or rerun
    # the result after that framework has already applied the user's options.
    return result
