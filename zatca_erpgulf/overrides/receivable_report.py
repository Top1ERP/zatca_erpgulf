"""Standard AR report using recorded roles inside the native report pipeline."""

from erpnext.accounts.report.accounts_receivable.accounts_receivable import ReceivablePayableReport
from erpnext.accounts.report.accounts_receivable_summary.accounts_receivable_summary import AccountsReceivableSummary

from zatca_erpgulf.zatca_erpgulf.receivable_report import RecordedReceivableReportMixin
from zatca_erpgulf.zatca_erpgulf.receivable_summary import RecordedReceivableSummaryMixin, RecordedSummaryDetailMixin


class ZatcaReceivablePayableReport(RecordedReceivableReportMixin, ReceivablePayableReport):
    """Keep the installed ERPNext monetary/layout and permission-filter methods."""


class ZatcaSummaryDetail(RecordedSummaryDetailMixin, ZatcaReceivablePayableReport):
    """The summary adds recorded comparison metrics to the same detail read."""


class ZatcaAccountsReceivableSummary(RecordedReceivableSummaryMixin, AccountsReceivableSummary):
    detail_report_class = ZatcaSummaryDetail


def execute(filters=None):
    return ZatcaReceivablePayableReport(filters).run({
        'account_type': 'Receivable', 'naming_by': ['Selling Settings', 'cust_master_name'],
    })


def execute_summary(filters=None):
    result = ZatcaAccountsReceivableSummary(filters).run({
        'account_type': 'Receivable', 'naming_by': ['Selling Settings', 'cust_master_name'],
    })
    # Frappe's one total row cannot add USD and SAR. Only the script executor
    # adds its native skip flag; direct Summary.run callers retain two results.
    if len({row.get('currency') for row in result[1]}) > 1:
        return (*result, None, None, None, 1)
    return result
