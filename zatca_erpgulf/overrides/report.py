"""Keep report permissions/prepared/custom processing in Frappe's framework."""

from frappe.core.doctype.report.report import Report


class ZatcaReport(Report):
    def execute_module(self, filters):
        # Native execute_script_report and the request/prepared-report framework
        # already own roles, user context, filters, columns and result storage.
        # Replace only this standard module executor; never run it a second time
        # after a request has already returned a native/prepared result.
        if self.name == 'Accounts Receivable' and self.module == 'Accounts':
            from zatca_erpgulf.overrides.receivable_report import execute
            return execute(filters)
        if self.name == 'Accounts Receivable Summary' and self.module == 'Accounts':
            from zatca_erpgulf.overrides.receivable_report import execute_summary
            return execute_summary(filters)
        return super().execute_module(filters)
