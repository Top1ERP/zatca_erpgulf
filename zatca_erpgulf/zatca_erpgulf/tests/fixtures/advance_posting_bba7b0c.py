def make_gl_entries(self, gl_entries=None, from_repost=False):
        """Keep the native posting workflow; verify recorded releases before commit."""
        active = cint(self.docstatus) == 1 and any(
            advance_deduction.q2(row.get("allocated_total_amount"))
            for row in (self.get("custom_zatca_advance_deduction_details") or [])
        ) and advance_deduction.supports_advance_deduction_schema(self)
        if active and getattr(frappe.db, "auto_commit_on_many_writes", False):
            from zatca_erpgulf.zatca_erpgulf.advance_ledger_release import REVIEW
            from zatca_erpgulf.zatca_erpgulf.template_vat_source import fail_declared_vat
            fail_declared_vat(frappe, _, "advance_ledger_transaction", REVIEW)
        result = super().make_gl_entries(gl_entries=gl_entries, from_repost=from_repost)
        if active:
            from zatca_erpgulf.ksa_compliance.advance_ledger_budget import AdvanceLedgerBudgetError
            from zatca_erpgulf.zatca_erpgulf.advance_ledger_release import REVIEW, verify_posted_releases
            from zatca_erpgulf.zatca_erpgulf.template_vat_source import fail_declared_vat
            try:
                verify_posted_releases(frappe, self)
            except AdvanceLedgerBudgetError as error:
                fail_declared_vat(frappe, _, "advance_ledger_posting", REVIEW, error.code)
        return result
