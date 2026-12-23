"""Pinned native receivable consumers over the owned payment ledger.

No installed lifecycle, tenant discovery or authority use. Monetary query,
classification, ageing and summary bodies execute unchanged. CRM/master/default
metadata and empty payment-term/future/revaluation services are explicit seams.
The SQL display codec follows Frappe's NEWDECIMAL=float mapping; stored Decimal
rows remain available to independent ledger assertions on the same connection.
"""

import __future__
import ast
import copy
from collections import OrderedDict
from contextlib import contextmanager
from decimal import Decimal
import hashlib
import json
from pathlib import Path
import textwrap
from types import FunctionType, MethodType, SimpleNamespace
from unittest.mock import Mock

import frappe
from frappe.query_builder import AliasedQuery, Criterion
from frappe.query_builder.builder import MariaDB
from frappe.query_builder.functions import Date, Substring, Sum
from frappe.query_builder.terms import NamedParameterWrapper
from frappe.utils import cint, cstr, getdate

from .test_advance_financial_pipeline import ROOTS


FIXTURES = Path(__file__).with_name('fixtures')


def native_consumers(c, major):
    namespace = dict(c.methods)
    namespace.update(OrderedDict=OrderedDict, Criterion=Criterion, Date=Date, Substring=Substring, Sum=Sum,
        json=json, get_dimensions=lambda: ([], []),
        split_invoices_based_on_payment_terms=lambda rows, company: rows,
        split_refdocs_based_on_payment_terms=lambda rows, company: rows,
        get_negative_outstanding_invoices=lambda *args, **options: [],
        scrub=frappe.scrub, cint=cint, cstr=cstr, getdate=getdate, nowdate=lambda: '2026-10-10',
        get_currency_precision=lambda: 2, get_party_types_from_account_type=lambda kind: ['Customer'],
        get_accounting_dimensions=lambda **options: [], build_qb_match_conditions=lambda dt: [],
        get_cost_centers_with_children=lambda name: [name], get_held_invoices=lambda *args: [],
        get_partywise_advanced_payment_amount=lambda *args, **options: {})
    records = json.loads((FIXTURES/'advance_native_receivable_sources.json').read_text())[str(major)]
    for relative, record in records['files'].items():
        content = (ROOTS[major]/relative).read_bytes()
        assert hashlib.sha256(content).hexdigest() == record['sha256']
        for node in ast.parse(content).body:
            if isinstance(node, (ast.ClassDef, ast.FunctionDef)) and node.name in record['closures']:
                source = textwrap.dedent(ast.get_source_segment(content.decode(), node))
                assert hashlib.sha256(source.encode()).hexdigest() == record['closures'][node.name]
                node.decorator_list = []
                module = ast.fix_missing_locations(ast.Module(body=[node], type_ignores=[]))
                exec(compile(module, relative, 'exec', flags=__future__.annotations.compiler_flag), namespace)
    return namespace


@contextmanager
def display_queries(c, monkeypatch, *, permissions=None, voucher_amount_exclusions=()):
    """Use actual owned SQL and the native Frappe decimal display codec only."""
    def run(query, **options):
        if voucher_amount_exclusions and [item.name for item in query._with] == ['vouchers', 'outstanding']:
            # Explicit TEST-LOCAL candidate policy: only the voucher-amount CTE
            # changes. The outstanding CTE retains every real reference/amount.
            # Do not mutate the original native query or call this an oracle.
            query = copy.copy(query)
            ple = MariaDB.DocType('Payment Ledger Entry')
            query._with = [AliasedQuery(item.name, item.query.where(ple.name.notin(voucher_amount_exclusions)))
                if item.name == 'vouchers' else item for item in query._with]
        collector = NamedParameterWrapper()
        result = c.runtime.db.sql(query.get_sql(param_wrapper=collector), collector.get_parameters(), **options)
        return [frappe._dict({key: float(value) if isinstance(value, Decimal) else value for key, value in row.items()})
            if isinstance(row, dict) else tuple(float(value) if isinstance(value, Decimal) else value for value in row)
            for row in result]
    with monkeypatch.context() as scoped:
        scoped.setattr(MariaDB._BuilderClasss, 'run', run)
        # Native16 imports these permission services inside its SQL filter
        # method. Supply their declared results without a user/site lookup;
        # the report's actual predicate construction still executes unchanged.
        from frappe.core.doctype.user_permission import user_permission
        import frappe.permissions
        from frappe.utils import data
        scoped.setattr(data.frappe, 'as_unicode', frappe.as_unicode, raising=False)
        scoped.setattr(user_permission, 'get_user_permissions', lambda: permissions or {})
        scoped.setattr(frappe.permissions, 'get_allowed_docs_for_doctype',
            lambda records, dt: [row['doc'] for row in records])
        yield


def report_runtime(c):
    runtime = SimpleNamespace(**vars(c.runtime))
    runtime.db = SimpleNamespace(**vars(c.runtime.db))
    runtime._dict = frappe._dict
    runtime.db.get_single_value = lambda dt, field: 'Buffered Cursor' if field == 'receivable_payable_fetch_method' else None
    runtime.get_single_value = runtime.db.get_single_value
    runtime.get_hooks = lambda name: {'advance_payment_receivable_doctypes': ['Sales Order'],
        'advance_payment_payable_doctypes': ['Purchase Order'],
        'invoice_doctypes': ['Sales Invoice', 'Purchase Invoice']}.get(name, [])
    runtime.session = SimpleNamespace(user='SYNTHETIC-REPORT-USER')
    runtime.permissions = SimpleNamespace(get_user_permissions=lambda user: {})
    runtime.has_permission = Mock(return_value=True)
    runtime.db.get_default = lambda field: '2'
    runtime.get_precision = lambda dt, field: 2
    cached = c.runtime.get_cached_value
    def cached_value(dt, name, field, **options):
        if dt == 'Account' and field == ['root_type', 'account_type']: return ['Asset', 'Receivable']
        return cached(dt, name, field)
    runtime.get_cached_value = cached_value
    runtime.db.get_value = lambda dt, name, field, **options: (
        'Customer Name' if dt == 'Selling Settings' else frappe._dict(customer_name=name))
    def get_all(dt, **options):
        assert dt == 'Account'
        return c.runtime.db.sql('SELECT name FROM `tabAccount` WHERE company=%s AND account_type=%s',
            [options['filters']['company'], options['filters']['account_type']], as_dict=True)
    runtime.get_all = get_all
    return runtime


def metadata_only(report, c):
    """Saved invoice/CRM metadata; native money, ageing and query stay intact."""
    def invoice_details(self):
        self.invoice_details = {name: frappe._dict(due_date=doc.due_date) for name, doc in c.documents.items()}
    def returns(self):
        self.return_entries = {name: doc.return_against for name, doc in c.documents.items()
            if doc.get('is_return') and not doc.get('update_outstanding_for_self')}
    report.get_invoice_details = MethodType(invoice_details, report)
    report.get_return_entries = MethodType(returns, report)
    report.get_exchange_rate_revaluations = lambda: setattr(report, 'err_journals', [])
    report.build_delivery_note_map = lambda: None


def detailed_report(c, namespace, *, filters=None):
    options = dict(company=c.doc.company, party=[c.doc.customer], party_type='Customer', report_date='2026-10-10',
        ageing_based_on='Due Date', calculate_ageing_with='Report Date') | (filters or {})
    report = namespace['ReceivablePayableReport'](options)
    metadata_only(report, c)
    return report.run(dict(account_type='Receivable', naming_by=['Selling Settings', 'cust_master_name']))


def summary_report(c, namespace, *, previous=False, filters=None):
    options = dict(company=c.doc.company, party=[c.doc.customer], party_type='Customer', report_date='2026-10-10',
        ageing_based_on='Due Date', calculate_ageing_with='Report Date') | (filters or {})
    original = namespace['ReceivablePayableReport']
    def report_with_metadata(filters):
        report = original(filters)
        metadata_only(report, c)
        return report
    # The original Summary's get_data constructs the original Detail class by
    # its global name. Only invoice/CRM metadata services change here; its
    # complete detail query/classification and summary monetary bodies execute.
    namespace['ReceivablePayableReport'] = report_with_metadata
    try:
        report = namespace['ZatcaAccountsReceivableSummary' if previous else 'AccountsReceivableSummary'](options)
        return report.run(dict(account_type='Receivable', naming_by=['Selling Settings', 'cust_master_name']))
    finally:
        namespace['ReceivablePayableReport'] = original


def previous_namespace(namespace):
    content = (FIXTURES/'advance_receivables_789e350.py').read_bytes()
    records = json.loads((FIXTURES/'advance_native_receivable_sources.json').read_text())
    assert hashlib.sha256(content).hexdigest() == records['previous_app_sha256']
    names = ('filter_advance_invoice_rows', '_row_value', '_without_total_row', '_replace_report_rows',
        'ZatcaAccountsReceivableSummary')
    selected = [node for node in ast.parse(content).body if isinstance(node, (ast.FunctionDef, ast.ClassDef)) and node.name in names]
    result = dict(namespace)
    for node in selected: node.decorator_list = []
    exec(compile(ast.fix_missing_locations(ast.Module(body=selected, type_ignores=[])), 'advance_receivables_789e350.py', 'exec'), result)
    return result


def checked_test_roles(c, doc):
    """Current locked TEST proof; not the future read-only report acquisition.

    Reuse the complete independent posted funding/fiscal guard, then bind actual
    native PLE to all actual AR GL before using an attribution marker. This
    acquires locks and uses a posting frame: public reports must not adopt this
    test acquisition as their production reader or authorization mechanism.
    """
    from zatca_erpgulf.zatca_erpgulf import advance_ledger_release as release
    from zatca_erpgulf.zatca_erpgulf.advance_collection_evidence import fiscal_release_marker, settlement_marker
    from zatca_erpgulf.zatca_erpgulf.advance_payment_collection import _verify_payment_ledger, PLE_DIMENSIONS
    release.verify_posted_releases(c.runtime, doc)
    gl = c.runtime.db.sql("SELECT * FROM `tabGL Entry` WHERE voucher_type='Sales Invoice' AND voucher_no=%s AND is_cancelled=0", [doc.name], as_dict=True)
    rows = c.runtime.db.sql("SELECT * FROM `tabPayment Ledger Entry` WHERE voucher_type='Sales Invoice' AND voucher_no=%s AND delinked=0", [doc.name], as_dict=True)
    party_gl = [row for row in gl if row.party_type == 'Customer']
    accounts = {row.account: (c.currencies[row.account], 'Receivable') for row in party_gl}
    _verify_payment_ledger(frappe._dict(doctype='Sales Invoice', name=doc.name, company=doc.company, party=doc.customer),
        party_gl, rows, accounts=accounts, dimensions=PLE_DIMENSIONS, include_posting_date=True)
    markers = {}
    for plan in doc.flags.zatca_advance_ledger_plan:
        markers[fiscal_release_marker(plan.row_name)] = 'fiscal'
        for part in plan.settlements: markers[settlement_marker(plan.row_name, part.kind)] = 'settlement'
    roles = {row.name: markers[row.voucher_detail_no] for row in rows if row.voucher_detail_no in markers}
    exclusions = tuple(row.name for row in rows if row.name in roles and row.voucher_no != row.against_voucher_no)
    return roles, exclusions


def staged_classification_namespace(namespace, roles):
    """TEST-LOCAL candidate: keep native query/units/ageing/terms/summary intact."""
    original = namespace['ReceivablePayableReport']
    def update(self, ple):
        role = roles.get(ple.name)
        if role is None: return original.update_voucher_balance(self, ple)
        row = self.get_voucher_balance(ple)
        if row is None: return
        field = 'credit_note' if role == 'fiscal' else 'paid'
        amount = ple.amount_in_account_currency if self.filters.get('in_party_currency') or self.filters.get('party_account') else ple.amount
        row[field] -= amount
        row[field+'_in_account_currency'] -= ple.amount_in_account_currency
    candidate = type('StagedReceivableClassification', (original,), {'update_voucher_balance': update})
    result = dict(namespace)
    result['ReceivablePayableReport'] = candidate
    native_summary = namespace['AccountsReceivableSummary']
    method = native_summary.get_data
    bound = FunctionType(method.__code__, result, method.__name__, method.__defaults__, method.__closure__)
    assert bound.__code__ is method.__code__  # No copied/replaced native money body.
    result['AccountsReceivableSummary'] = type('StagedReceivableSummary', (native_summary,), {'get_data': bound})
    return result


def staged_currency_summary(c, namespace):
    """TEST-LOCAL grouping proposal, not a production acquisition/cost claim.

    Execute the original summary monetary body once per unit. The future public
    implementation must reuse one verified report snapshot rather than rerun
    live detail queries or aggregate incomparable account currencies.
    """
    base = namespace['ReceivablePayableReport']
    output = []
    for currency in ('SAR', 'USD'):
        def run(self, args, *, unit=currency):
            data = base.run(self, args)
            return (data[0], [row for row in data[1] if row.currency == unit], *data[2:])
        result = dict(namespace)
        result['ReceivablePayableReport'] = type('StagedCurrencyDetail', (base,), {'run': run})
        summary = namespace['AccountsReceivableSummary']
        method = summary.get_data
        bound = FunctionType(method.__code__, result, method.__name__, method.__defaults__, method.__closure__)
        result['AccountsReceivableSummary'] = type('StagedCurrencySummary', (summary,), {'get_data': bound})
        output.extend(summary_report(c, result, filters={'in_party_currency': 1})[1])
    return output
