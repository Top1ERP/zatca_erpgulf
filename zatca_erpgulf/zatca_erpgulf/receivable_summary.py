"""One qualified detail read and native summary aggregation per recorded unit.

No native module globals are patched or rebound. Native summary column, party
metadata and aggregation methods remain inherited. This module owns only the
detail provider, unit boundary and advance/GL comparison presentation.
"""

from collections import defaultdict
from decimal import Decimal, localcontext

import frappe
from frappe import _
from frappe.query_builder import Criterion
from frappe.utils import flt
from erpnext.accounts.utils import build_qb_match_conditions

from zatca_erpgulf.ksa_compliance.advance_ledger_budget import AdvanceLedgerBudgetError
from .advance_payment_collection import _amount
from .receivable_report import REVIEW
from .receivable_snapshot import read_receivable_summary_snapshot
from .template_vat_source import fail_declared_vat
from .zatca_runtime import supports_advance_deduction_schema


def _name(value):
    if type(value) is not str or not value or value != value.strip():
        raise AdvanceLedgerBudgetError('receivable_summary_identity')
    return value


def metric_totals(metrics, *, company, company_currency, in_party_currency):
    """Group already recorded signed units without FX, abs-debt or tolerances."""
    totals = defaultdict(dict)
    with localcontext() as context:
        context.prec = 160
        for metric in metrics:
            if metric.get('company') != company or metric.get('kind') not in ('advance', 'gl'):
                raise AdvanceLedgerBudgetError('receivable_summary_identity')
            party, currency = _name(metric.get('party')), _name(metric.get('currency'))
            if metric.get('base') is None or metric.get('quantity') is None:
                raise AdvanceLedgerBudgetError('receivable_summary_amount')
            base, quantity = _amount(metric.get('base')), _amount(metric.get('quantity'))
            if currency == company_currency and base != quantity:
                raise AdvanceLedgerBudgetError('receivable_summary_currency')
            if metric['kind'] == 'advance' and (metric.get('account_valid') != 1 or
                    metric.get('root_type') not in ('Asset', 'Liability')):
                raise AdvanceLedgerBudgetError('receivable_summary_account')
            amount = quantity if in_party_currency else base
            key = (party, currency if in_party_currency else company_currency)
            kind = metric['kind']
            value = max(-amount, Decimal(0)) if kind == 'advance' else amount
            totals[key][kind] = totals[key].get(kind, Decimal(0)) + value
    return dict(totals)


def _report_context(report):
    return (report.filters.company, report.company_currency, report.filters.report_date,
        bool(report.filters.get('in_party_currency') or report.filters.get('party_account')),
        report.filters.get('party_account'))


class RecordedSummaryDetailMixin:
    """Acquire detail and optional summary comparisons in the same statement."""

    def _read_receivable_snapshot(self):
        self.zatca_summary_context = _report_context(self)
        gl_query = None
        if self.filters.get('show_gl_balance'):
            gl = frappe.qb.DocType('GL Entry')
            gl_query = (frappe.qb.from_(gl).select(gl.star)
                .where((gl.is_cancelled == 0) & (gl.party_type == 'Customer') &
                    (gl.company == self.filters.company) & (gl.posting_date <= self.filters.report_date))
                .where(Criterion.all(build_qb_match_conditions('GL Entry'))))
        entries, roles, metrics = read_receivable_summary_snapshot(frappe, self.ple_query, ple=self.ple,
            company_currency=self.company_currency, filters=self.filters,
            invoice_doctypes=frappe.get_hooks('invoice_doctypes') or (), gl_query=gl_query,
            group_by_party=False, show_remarks=bool(self.filters.get('show_remarks')))
        self.zatca_summary_metrics = metric_totals(metrics, company=self.filters.company,
            company_currency=self.company_currency, in_party_currency=bool(
                self.filters.get('in_party_currency') or self.filters.get('party_account')))
        return entries, roles


class RecordedReceivableSummaryMixin:
    """Aggregate the qualified native rows once per unit, without another query."""

    def get_data(self, args):
        if not supports_advance_deduction_schema():
            return super().get_data(args)
        # Summary groups genuine rows itself. Native detail subtotal rows would
        # otherwise count the same invoice twice or merge different currencies.
        detail_filters = dict(self.filters, group_by_party=0)
        detail = self.detail_report_class(detail_filters)
        rows = detail.run(args)[1]
        self.filters.company = detail.filters.company
        self.currency_precision = detail.currency_precision
        self.data = []
        grouped = defaultdict(list)
        try:
            if detail.zatca_summary_context != _report_context(detail):
                raise AdvanceLedgerBudgetError('receivable_summary_context')
            for row in rows:
                grouped[_name(row.get('currency'))].append(row)
            for currency, receivables in grouped.items():
                self.receivables = receivables
                # Installed native code still owns float aggregation, ageing
                # fields, sales-person/group metadata and naming conventions.
                self.get_party_total(args)
                for party, values in self.party_total.items():
                    if flt(values.outstanding, self.currency_precision) == 0:
                        continue
                    if values.currency != currency:
                        raise AdvanceLedgerBudgetError('receivable_summary_currency')
                    metric = detail.zatca_summary_metrics.get((party, currency))
                    if metric is None:
                        raise AdvanceLedgerBudgetError('receivable_summary_unit')
                    row = frappe._dict(party=party)
                    row.update(values)
                    if self.party_naming_by == 'Naming Series':
                        row.party_name = frappe.get_cached_value('Customer', party, 'customer_name')
                    row.advance = float(metric.get('advance', 0))
                    row.paid -= row.advance
                    if self.filters.get('show_gl_balance'):
                        gl_amount = metric.get('gl')
                        row.gl_balance = None if gl_amount is None else float(gl_amount)
                        row.diff = flt(row.outstanding) - flt(row.gl_balance)
                    if self.filters.get('show_future_payments'):
                        row.remaining_balance = flt(row.outstanding) - flt(row.future_amount)
                    self.data.append(row)
            self.receivables = rows
        except AdvanceLedgerBudgetError as error:
            fail_declared_vat(frappe, _, 'receivable_summary', REVIEW, error.code)
