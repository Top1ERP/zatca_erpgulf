"""Join recorded advance roles before native report ageing/term allocation.

Native query filters, CRM metadata, payment-term allocation, currency selection,
rounding and report layout remain on the parent. Only proved fiscal/settlement
classification changes. There is no payment writer or per-request global patch.
"""

import frappe
from frappe import _

from zatca_erpgulf.ksa_compliance.advance_ledger_budget import AdvanceLedgerBudgetError
from .advance_payment_collection import _amount, recorded_posting_date
from .receivable_snapshot import read_receivable_snapshot
from .template_vat_source import fail_declared_vat
from .zatca_runtime import supports_advance_deduction_schema


REVIEW = ('Advance receivable amounts could not be reconciled with the recorded ledger. '
    'Review the source invoices and allocations before running this report.')
def _binding(row):
    return (tuple(sorted(row.items())), recorded_posting_date(row.get('posting_date')),
        type(row.get('amount')), _amount(row.get('amount')),
        type(row.get('amount_in_account_currency')), _amount(row.get('amount_in_account_currency')))


class RecordedReceivableReportMixin:
    """Shared ERPNext15/16 report seam; no native monetary body is copied."""

    def get_data(self):
        original = self.ple_fetch_method
        # Native16 removed the procedure branch. A migrated15 setting must not
        # produce an empty report; the qualified snapshot replaces procedures
        # for this feature without changing the saved Accounts Settings value.
        if original == 'Raw SQL' and supports_advance_deduction_schema():
            self.ple_fetch_method = 'Buffered Cursor'
        try:
            return super().get_data()
        finally:
            self.ple_fetch_method = original

    def _read_receivable_snapshot(self):
        return read_receivable_snapshot(frappe, self.ple_query, ple=self.ple,
            company_currency=self.company_currency, group_by_party=bool(self.filters.get('group_by_party')),
            show_remarks=bool(self.filters.get('show_remarks')))

    def _recorded_receivable_entries(self):
        self._zatca_roles, self._zatca_role_bindings = {}, {}
        if not supports_advance_deduction_schema():
            return False
        try:
            entries, roles = self._read_receivable_snapshot()
            bindings = {id(row): _binding(row) for row in entries if row.name in roles}
        except AdvanceLedgerBudgetError as error:
            fail_declared_vat(frappe, _, 'receivable_report', REVIEW, error.code)
        self._zatca_roles, self._zatca_role_bindings = roles, bindings
        self.ple_entries = entries
        try:
            for entry in entries: self.init_voucher_balance(entry)
            for entry in entries: self.update_voucher_balance(entry)
        finally:
            del self.ple_entries
        return True

    def fetch_ple_in_buffered_cursor(self):
        if not self._recorded_receivable_entries():
            return super().fetch_ple_in_buffered_cursor()

    def fetch_ple_in_unbuffered_cursor(self):
        if not self._recorded_receivable_entries():
            return super().fetch_ple_in_unbuffered_cursor()

    def fetch_ple_in_sql_procedures(self):
        if not self._recorded_receivable_entries():
            return super().fetch_ple_in_sql_procedures()

    def update_voucher_balance(self, entry):
        roles = getattr(self, '_zatca_roles', {})
        binding = getattr(self, '_zatca_role_bindings', {}).get(id(entry))
        try:
            if binding is not None and binding != _binding(entry):
                raise AdvanceLedgerBudgetError('receivable_roles_visible_changed')
            role = roles.get(entry.name)
            if role is not None and binding is None:
                raise AdvanceLedgerBudgetError('receivable_roles_visible_changed')
        except AdvanceLedgerBudgetError as error:
            fail_declared_vat(frappe, _, 'receivable_report', REVIEW, error.code)
        if role is None:
            return super().update_voucher_balance(entry)
        row = self.get_voucher_balance(entry)
        if row is None:
            return
        field = 'credit_note' if role == 'fiscal' else 'paid'
        amount = entry.amount_in_account_currency if self.filters.get('in_party_currency') or self.filters.get('party_account') else entry.amount
        row[field] -= amount
        row[field+'_in_account_currency'] -= entry.amount_in_account_currency
