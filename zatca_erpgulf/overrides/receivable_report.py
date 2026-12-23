"""Standard AR report using recorded roles inside the native report pipeline."""

from erpnext.accounts.report.accounts_receivable.accounts_receivable import ReceivablePayableReport

from zatca_erpgulf.zatca_erpgulf.receivable_report import RecordedReceivableReportMixin


class ZatcaReceivablePayableReport(RecordedReceivableReportMixin, ReceivablePayableReport):
    """Keep the installed ERPNext monetary/layout and permission-filter methods."""


def execute(filters=None):
    return ZatcaReceivablePayableReport(filters).run({
        'account_type': 'Receivable', 'naming_by': ['Selling Settings', 'cust_master_name'],
    })
