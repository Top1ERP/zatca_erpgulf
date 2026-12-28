"""Installed-only native mapping/cancellation smoke tests.

Obsolete blanket receivable-exclusion assertions moved to qualified offline
selector/report/write-off/Dunning suites; legacy filter exports have their own
site-free contracts in test_receivable_selector.py. This file is not selected
by the offline rehearsal manifest and does not prove installed acceptance.
"""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import patch

import frappe
from frappe.tests.utils import FrappeTestCase

from erpnext.accounts.utils import get_payment_ledger_entries

from zatca_erpgulf.zatca_erpgulf.advance_deduction import (
    validate_advance_payment_invoice_cancellation,
)


class _Query:
    def select(self, *args):
        return self

    def where(self, *args):
        return self

    def run(self, **kwargs):
        return [frappe._dict(name="Debtors - TC", account_type="Receivable")]


def _gl(**values):
    defaults = {
        "posting_date": "2026-08-10",
        "company": "Test Company",
        "account": "Debtors - TC",
        "party_type": "Customer",
        "party": "Test Customer",
        "project": None,
        "cost_center": "Main - TC",
        "finance_book": None,
        "due_date": "2026-08-10",
        "voucher_detail_no": None,
        "account_currency": "SAR",
        "debit": 0,
        "credit": 0,
        "debit_in_account_currency": 0,
        "credit_in_account_currency": 0,
        "against_voucher_type": None,
        "against_voucher": None,
        "advance_voucher_no": None,
        "remarks": None,
    }
    defaults.update(values)
    return frappe._dict(defaults)


class TestAdvancePaymentLedgerMapping(FrappeTestCase):
    def _payment_ledger(self, entries, cancel=0):
        with patch("erpnext.accounts.utils.qb.from_", return_value=_Query()), patch(
            "erpnext.accounts.utils.get_dimensions", return_value=[]
        ):
            return get_payment_ledger_entries(entries, cancel=cancel)

    def test_real_v15_mapping_closes_advance_not_final_invoice(self):
        advance_debit = _gl(
            voucher_type="Sales Invoice",
            voucher_no="SINV-ADV",
            debit=150,
            debit_in_account_currency=150,
        )
        final_debit = _gl(
            voucher_type="Sales Invoice",
            voucher_no="SINV-FINAL",
            debit=1150,
            debit_in_account_currency=1150,
        )
        deduction_credit = _gl(
            voucher_type="Sales Invoice",
            voucher_no="SINV-FINAL",
            against_voucher_type="Sales Invoice",
            against_voucher="SINV-ADV",
            credit=150,
            credit_in_account_currency=150,
        )
        payment_credit = _gl(
            voucher_type="Payment Entry",
            voucher_no="ACC-PAY",
            against_voucher_type="Sales Invoice",
            against_voucher="SINV-FINAL",
            credit=150,
            credit_in_account_currency=150,
        )

        before_payment = self._payment_ledger(
            [advance_debit, final_debit, deduction_credit]
        )
        self.assertEqual(self._payment_ledger([advance_debit])[0].amount, 150)
        balances = {}
        for row in before_payment:
            balances[row.against_voucher_no] = balances.get(row.against_voucher_no, 0) + row.amount

        self.assertEqual(balances["SINV-ADV"], 0)
        self.assertEqual(balances["SINV-FINAL"], 1150)

        after_payment = self._payment_ledger([payment_credit])
        balances["SINV-FINAL"] += after_payment[0].amount
        self.assertEqual(balances["SINV-FINAL"], 1000)

    def test_partial_release_and_cancellation_reverse_the_same_advance(self):
        release = _gl(
            voucher_type="Sales Invoice",
            voucher_no="SINV-FINAL",
            against_voucher_type="Sales Invoice",
            against_voucher="SINV-ADV",
            credit=40,
            credit_in_account_currency=40,
        )
        submitted = self._payment_ledger([release])[0]
        cancelled = self._payment_ledger([release], cancel=1)[0]

        self.assertEqual(submitted.against_voucher_no, "SINV-ADV")
        self.assertEqual(submitted.amount, -40)
        self.assertEqual(cancelled.against_voucher_no, "SINV-ADV")
        self.assertEqual(cancelled.amount, 40)
        self.assertEqual(submitted.amount + cancelled.amount, 0)




class TestAdvanceCancellationGuard(FrappeTestCase):
    def test_consumed_advance_cannot_be_cancelled(self):
        doc = SimpleNamespace(name="SINV-ADV")
        with patch(
            "zatca_erpgulf.zatca_erpgulf.advance_deduction.supports_advance_deduction_schema",
            return_value=True,
        ), patch(
            "zatca_erpgulf.zatca_erpgulf.advance_deduction.is_advance_payment_invoice",
            return_value=True,
        ), patch(
            "zatca_erpgulf.zatca_erpgulf.advance_deduction._submitted_final_allocation_total",
            return_value=40,
        ):
            with self.assertRaisesRegex(frappe.ValidationError, "Cancel those final invoices first"):
                validate_advance_payment_invoice_cancellation(doc)

    def test_old_schema_cancellation_guard_is_noop_without_queries(self):
        with patch(
            "zatca_erpgulf.zatca_erpgulf.advance_deduction.supports_advance_deduction_schema",
            return_value=False,
        ), patch(
            "zatca_erpgulf.zatca_erpgulf.advance_deduction._submitted_final_allocation_total"
        ) as total:
            validate_advance_payment_invoice_cancellation(SimpleNamespace(name="SINV-ADV"))
        total.assert_not_called()
