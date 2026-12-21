"""Keep native PaymentEntry money while retaining its transaction-currency proof."""

import frappe
from frappe import _
from erpnext.accounts.doctype.payment_entry.payment_entry import PaymentEntry

from zatca_erpgulf.ksa_compliance.advance_ledger_budget import AdvanceLedgerBudgetError
from zatca_erpgulf.zatca_erpgulf.advance_ledger_release import REVIEW
from zatca_erpgulf.zatca_erpgulf.payment_ledger_currency import (
    bind_native_payment_currency, clear_copied_advance_transaction_side,
)
from zatca_erpgulf.zatca_erpgulf.template_vat_source import fail_declared_vat


class ZatcaPaymentEntry(PaymentEntry):
    def get_gl_dict(self, args, account_currency=None, item=None):
        entry = super().get_gl_dict(args, account_currency=account_currency, item=item)
        try:
            return bind_native_payment_currency(self, entry)
        except AdvanceLedgerBudgetError as error:
            fail_declared_vat(frappe, _, 'payment_ledger_currency', REVIEW, error.code)

    def add_advance_gl_for_reference(self, gl_entries, invoice):
        start = len(gl_entries)
        try:
            result = super().add_advance_gl_for_reference(gl_entries, invoice)
            if (self.get('book_advance_payments_in_separate_party_account') in (1, True)
                    and self.get('party_type') == 'Customer' and invoice.get('reference_doctype') == 'Sales Invoice'):
                clear_copied_advance_transaction_side(self, invoice, gl_entries[start:])
        except AdvanceLedgerBudgetError as error:
            del gl_entries[start:]
            fail_declared_vat(frappe, _, 'payment_ledger_currency', REVIEW, error.code)
        except Exception:
            del gl_entries[start:]  # Preserve earlier complete rows on native errors too.
            raise
        return result
