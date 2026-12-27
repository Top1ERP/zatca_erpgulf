"""Public summary provider and native aggregation on owned SQL only."""

import ast
import __future__
from collections import defaultdict
from decimal import Decimal as D
import hashlib
import json
from pathlib import Path

import frappe
from frappe.query_builder.functions import Abs, Sum
import pytest

from .test_receivable_snapshot_mariadb import (
    pytestmark, isolated_server, connections, ledger_connection, owned_report_dates,
    owned_snapshot_masters, snapshot_case,
)
from .test_calculation_precision import upstream16
from .advance_receivable_native_fixture import metadata_only, detailed_report, display_queries, summary_report
from zatca_erpgulf.zatca_erpgulf.template_vat_source import DeclaredVatError
from .test_advance_payment_collection_mariadb import native_receipt, receipt_rows
from .test_advance_ledger_release_mariadb import store_gl
from zatca_erpgulf.zatca_erpgulf import receivable_report as detail_service, receivable_summary as service


@pytest.fixture(autouse=True)
def owned_summary_columns(owned_snapshot_masters, ledger_connection):
    with ledger_connection.cursor() as cursor:
        cursor.execute("ALTER TABLE `tabAccount` ADD COLUMN root_type varchar(30) DEFAULT 'Asset'")
        for table in ('Payment Entry Reference', 'Payment Entry', 'Journal Entry Account', 'Journal Entry'):
            cursor.execute('DROP TABLE IF EXISTS `tab'+table+'`')
        cursor.execute("ALTER TABLE `tabPayment Ledger Entry` ADD COLUMN creation datetime DEFAULT '2026-10-01 10:00:00'")
        cursor.execute('CREATE TABLE `tabPayment Entry` (name varchar(140),party varchar(140),party_type varchar(30),posting_date date,docstatus int,payment_type varchar(30),reference_no varchar(140),source_exchange_rate decimal(21,9),target_exchange_rate decimal(21,9)) ENGINE=InnoDB')
        cursor.execute('CREATE TABLE `tabPayment Entry Reference` (parent varchar(140),reference_name varchar(140),allocated_amount decimal(21,9)) ENGINE=InnoDB')
        cursor.execute('CREATE TABLE `tabJournal Entry` (name varchar(140),posting_date date,docstatus int,cheque_no varchar(140)) ENGINE=InnoDB')
        cursor.execute('CREATE TABLE `tabJournal Entry Account` (parent varchar(140),reference_name varchar(140),party varchar(140),party_type varchar(30),debit decimal(21,9),credit decimal(21,9),debit_in_account_currency decimal(21,9),credit_in_account_currency decimal(21,9)) ENGINE=InnoDB')
    ledger_connection.commit()  # Fixture metadata precedes all posting transactions.


def public_summary(c, namespace, monkeypatch, *, schema=True):
    """Use the real public classes/execute bodies with pinned native parents."""
    runtime = namespace['frappe']
    for module in (service, detail_service):
        monkeypatch.setattr(module, 'frappe', runtime)
        monkeypatch.setattr(module, '_', str)
        monkeypatch.setattr(module, 'supports_advance_deduction_schema', lambda: schema)
    # Use the same pinned version's complete numeric helper as the native
    # report. The host15 flt must not resolve an installed setting for a16 probe.
    monkeypatch.setattr(service, 'flt', c.flt)
    monkeypatch.setattr(service, 'build_qb_match_conditions', lambda dt: [])
    raw_metrics = []
    original_metrics = service.metric_totals
    def collect(metrics, **kw):
        raw_metrics.append(metrics)
        return original_metrics(metrics, **kw)
    monkeypatch.setattr(service, 'metric_totals', collect)
    namespace = dict(namespace)
    namespace['raw_metrics'] = raw_metrics
    namespace.update(RecordedReceivableReportMixin=detail_service.RecordedReceivableReportMixin,
        RecordedReceivableSummaryMixin=service.RecordedReceivableSummaryMixin,
        RecordedSummaryDetailMixin=service.RecordedSummaryDetailMixin)
    path = Path(__file__).resolve().parents[2]/'overrides/receivable_report.py'
    nodes = [node for node in ast.parse(path.read_bytes()).body if isinstance(node, (ast.ClassDef, ast.FunctionDef))]
    exec(compile(ast.fix_missing_locations(ast.Module(body=nodes, type_ignores=[])), str(path), 'exec'), namespace)
    cls = namespace['ZatcaSummaryDetail']
    original = cls.__init__
    namespace['created_details'] = []
    def initialize(self, filters):
        original(self, filters)
        metadata_only(self, c)
        namespace['created_details'].append(self)
    monkeypatch.setattr(cls, '__init__', initialize)
    return namespace


def options(c, **changes):
    return dict(company=c.doc.company, party=[c.doc.customer], party_type='Customer', report_date='2026-10-10',
        ageing_based_on='Due Date', calculate_ageing_with='Report Date') | changes


def native_advance_helper(c, namespace, major):
    oracle = json.loads((Path(__file__).with_name('fixtures')/'receivable_summary_native_oracle.json').read_text())
    record = oracle[str(major)]['files']['accounts/party.py']
    source = record['excerpts']['get_partywise_advanced_payment_amount']
    assert hashlib.sha256(source.encode()).hexdigest() == record['excerpt_sha256']['get_partywise_advanced_payment_amount']
    scope = dict(namespace, Abs=Abs)
    runtime = scope['frappe']
    cached = runtime.get_cached_value
    runtime.get_cached_value = lambda dt, name, field, **kw: (
        'Receivable' if dt == 'Party Type' and name == ['Customer'] and field == 'account_type'
        else cached(dt, name, field, **kw))
    exec(compile(source, 'pinned-erp'+str(major)+'/get_partywise_advanced_payment_amount', 'exec',
        flags=__future__.annotations.compiler_flag), scope)
    return scope['get_partywise_advanced_payment_amount']


def post_unallocated(c, connection, amount, *, separate=False, refund=False, name='UNALLOCATED', cost_center='COST'):
    payment, rows = native_receipt(c, 0, amount=amount, name=name, refund=refund)
    if separate:
        account = 'CUSTOMER-ADVANCE'
        c.currencies[account] = c.doc.party_account_currency
        c.receivable_accounts.add(account)
        payment.party_account = account
        payment.book_advance_payments_in_separate_party_account = 1
        if refund: payment.paid_to = account
        else: payment.paid_from = account
        with connection.cursor() as cursor:
            cursor.execute('INSERT IGNORE INTO `tabAccount` (name,company,account_type,account_currency,root_type) VALUES (%s,%s,%s,%s,%s)',
                [account, c.doc.company, 'Receivable', c.doc.party_account_currency, 'Liability'])
    payment.cost_center = cost_center
    if separate or cost_center != 'COST': rows = receipt_rows(c, payment)
    store_gl(connection, payment, rows)
    with connection.cursor() as cursor:
        cursor.execute('UPDATE `tabGL Entry` SET posting_date=%s WHERE voucher_no=%s', [payment.posting_date, payment.name])
    c.ple_create(rows, update_outstanding='No')
    return payment


@pytest.mark.parametrize('major', [15, 16])
@pytest.mark.parametrize('currency,party', [('SAR', 'SAR'), ('USD', 'USD'), ('USD', 'SAR')])
@pytest.mark.parametrize('collected', [0, 50, 230])
@pytest.mark.parametrize('bridge', [False, True])
@pytest.mark.parametrize('in_party_currency', [False, True])
@pytest.mark.parametrize('show_gl_balance', [False, True])
def test_public_summary_uses_one_read_and_matches_qualified_native_rows_in_each_unit(
        monkeypatch, upstream16, ledger_connection, major, currency, party, collected, bridge,
        in_party_currency, show_gl_balance):
    c, doc, namespace = snapshot_case(monkeypatch, upstream16, ledger_connection, major,
        currency=currency, party=party, collected=collected, bridge=bridge)
    public = public_summary(c, namespace, monkeypatch)
    filters = options(c, in_party_currency=int(in_party_currency), show_gl_balance=int(show_gl_balance))
    before_gl = c.runtime.db.sql('SELECT * FROM `tabGL Entry` ORDER BY name', (), as_dict=True)
    before_ple = c.runtime.db.sql('SELECT * FROM `tabPayment Ledger Entry` ORDER BY name', (), as_dict=True)
    start = len(c.sql_trace)
    with display_queries(c, monkeypatch):
        result = public['execute_summary'](filters)
    statements = c.sql_trace[start:]
    assert len([item for item in statements if 'WITH visible_entries AS' in item[0]]) == 1
    assert all('for update' not in item[0].lower() for item in statements)
    control = dict(public, ReceivablePayableReport=public['ZatcaReceivablePayableReport'])
    with display_queries(c, monkeypatch): detail = detailed_report(c, control, filters=filters)[1]
    totals = defaultdict(lambda: defaultdict(D))
    fields = ('invoiced', 'paid', 'credit_note', 'outstanding', 'total_due')
    for row in detail:
        for field in fields: totals[(row.party, row.currency)][field] += D(str(row.get(field) or 0))
    rows = result[1]
    assert len(public['created_details']) == 1
    assert {(row.party, row.currency) for row in rows} == set(totals)
    for row in rows:
        for field in fields:
            assert D(str(row[field])).quantize(D('.01')) == totals[(row.party, row.currency)][field].quantize(D('.01'))
        assert row.advance == 0
        if show_gl_balance:
            assert D(str(row.gl_balance)).quantize(D('.01')) == D(str(row.outstanding)).quantize(D('.01'))
            assert abs(row.diff) < .0000001
    assert (len(result) == 6 and result[5] == 1) if len({row.currency for row in rows}) > 1 else len(result) == 2
    assert c.runtime.db.sql('SELECT * FROM `tabGL Entry` ORDER BY name', (), as_dict=True) == before_gl
    assert c.runtime.db.sql('SELECT * FROM `tabPayment Ledger Entry` ORDER BY name', (), as_dict=True) == before_ple


@pytest.mark.parametrize('major', [15, 16])
def test_public_summary_keeps_original_debt_and_corrects_classified_columns(monkeypatch, upstream16, ledger_connection, major):
    c, doc, namespace = snapshot_case(monkeypatch, upstream16, ledger_connection, major)
    public = public_summary(c, namespace, monkeypatch)
    with display_queries(c, monkeypatch): result = public['execute_summary'](options(c, show_gl_balance=1, group_by_party=1))
    assert len(result[1]) == 1
    row = result[1][0]
    assert (row.invoiced, row.paid, row.credit_note, row.outstanding, row.gl_balance) == (460, 50, 115, 295, 295)


@pytest.mark.parametrize('major', [15, 16])
@pytest.mark.parametrize('field,value', [('party', ['DENIED']), ('company', 'OTHER'), ('cost_center', 'OTHER')])
def test_summary_comparisons_cannot_reintroduce_a_party_outside_native_scope(
        monkeypatch, upstream16, ledger_connection, major, field, value):
    c, doc, namespace = snapshot_case(monkeypatch, upstream16, ledger_connection, major)
    public = public_summary(c, namespace, monkeypatch)
    with display_queries(c, monkeypatch):
        assert public['execute_summary'](options(c, show_gl_balance=1, **{field: value}))[1] == []


@pytest.mark.parametrize('major', [15, 16])
def test_summary_gl_match_predicate_is_independent_of_visible_ple_permissions(monkeypatch, upstream16, ledger_connection, major):
    c, doc, namespace = snapshot_case(monkeypatch, upstream16, ledger_connection, major)
    public = public_summary(c, namespace, monkeypatch)
    gl = c.runtime.qb.DocType('GL Entry')
    monkeypatch.setattr(service, 'build_qb_match_conditions', lambda dt: [gl.party == 'NOT-PERMITTED'])
    with display_queries(c, monkeypatch): rows = public['execute_summary'](options(c, show_gl_balance=1))[1]
    assert [(row.outstanding, row.gl_balance, row.diff) for row in rows] == [(295, None, 295)]


@pytest.mark.parametrize('major', [15, 16])
@pytest.mark.parametrize('currency', ['SAR', 'USD'])
@pytest.mark.parametrize('separate', [False, True])
@pytest.mark.parametrize('in_party_currency', [False, True])
def test_recorded_unallocated_credit_keeps_native_company_amount_and_actual_party_quantity(
        monkeypatch, upstream16, ledger_connection, major, currency, separate, in_party_currency):
    c, doc, namespace = snapshot_case(monkeypatch, upstream16, ledger_connection, major,
        currency=currency, party=currency)
    public = public_summary(c, namespace, monkeypatch)
    post_unallocated(c, ledger_connection, 50, separate=separate)
    original = native_advance_helper(c, namespace, major)
    with display_queries(c, monkeypatch):
        base_advance = original(['Customer'], posting_date='2026-10-10', company=c.doc.company)[c.doc.customer]
        result = public['execute_summary'](options(c, in_party_currency=int(in_party_currency), show_gl_balance=1))
    assert len(result[1]) == 1
    row = result[1][0]
    assert D(str(row.advance)).quantize(D('.01')) == (D(50) if in_party_currency else D(str(base_advance)))
    if not in_party_currency: assert row.advance == base_advance
    assert abs(row.gl_balance-row.outstanding) < .000001


@pytest.mark.parametrize('major', [15, 16])
def test_separate_advance_credit_is_net_of_its_recorded_outgoing_payment(monkeypatch, upstream16, ledger_connection, major):
    c, doc, namespace = snapshot_case(monkeypatch, upstream16, ledger_connection, major,
        currency='USD', party='USD')
    public = public_summary(c, namespace, monkeypatch)
    post_unallocated(c, ledger_connection, 50, separate=True)
    post_unallocated(c, ledger_connection, 20, separate=True, refund=True, name='ADVANCE-PAY')
    original = native_advance_helper(c, namespace, major)
    with display_queries(c, monkeypatch):
        base = original(['Customer'], posting_date='2026-10-10', company=c.doc.company)[c.doc.customer]
        company = public['execute_summary'](options(c))[1][0]
        party = public['execute_summary'](options(c, in_party_currency=1))[1][0]
    assert company.advance == base and party.advance == 30


@pytest.mark.parametrize('major', [15, 16])
def test_ordinary_summary_preserves_the_complete_native_columns_and_rows(monkeypatch, upstream16, ledger_connection, major):
    c, doc, namespace = snapshot_case(monkeypatch, upstream16, ledger_connection, major)
    with ledger_connection.cursor() as cursor:
        cursor.execute("DELETE FROM `tabGL Entry` WHERE voucher_no='FINAL'")
        cursor.execute("DELETE FROM `tabPayment Ledger Entry` WHERE voucher_no='FINAL'")
        cursor.execute("DELETE FROM `tabZATCA Sales Invoice Advance Deduction` WHERE parent='FINAL'")
    public = public_summary(c, namespace, monkeypatch)
    with display_queries(c, monkeypatch):
        expected = summary_report(c, namespace)
        actual = public['execute_summary'](options(c))
    assert actual == expected


@pytest.mark.parametrize('major', [15, 16])
def test_optional_schema_absence_preserves_the_complete_native_summary(monkeypatch, upstream16, ledger_connection, major):
    c, doc, namespace = snapshot_case(monkeypatch, upstream16, ledger_connection, major)
    public = public_summary(c, namespace, monkeypatch, schema=False)
    base = namespace['ReceivablePayableReport']
    original = base.__init__
    def initialize(self, filters):
        original(self, filters)
        metadata_only(self, c)
    monkeypatch.setattr(base, '__init__', initialize)
    with display_queries(c, monkeypatch):
        expected = namespace['AccountsReceivableSummary'](options(c)).run(
            dict(account_type='Receivable', naming_by=['Selling Settings', 'cust_master_name']))
        actual = public['execute_summary'](options(c))
    assert actual == expected


@pytest.mark.parametrize('major', [15, 16])
def test_native_callbacks_cannot_switch_the_acquired_summary_reporting_unit(monkeypatch, upstream16, ledger_connection, major):
    c, doc, namespace = snapshot_case(monkeypatch, upstream16, ledger_connection, major,
        currency='USD', party='USD')
    public = public_summary(c, namespace, monkeypatch)
    cls = public['ZatcaSummaryDetail']
    original = cls.get_chart_data
    def changed(self):
        original(self)
        self.filters.in_party_currency = 1
    monkeypatch.setattr(cls, 'get_chart_data', changed)
    with display_queries(c, monkeypatch), pytest.raises(DeclaredVatError) as caught:
        public['execute_summary'](options(c))
    assert caught.value.canonical.endswith('receivable_summary_context')
    namespace['frappe'].log_error.assert_called_once()


@pytest.mark.parametrize('major', [15, 16])
@pytest.mark.parametrize('party_units', [False, True])
def test_nonempty_native_future_queries_and_allocation_keep_the_same_summary_unit(
        monkeypatch, upstream16, ledger_connection, major, party_units):
    c, doc, namespace = snapshot_case(monkeypatch, upstream16, ledger_connection, major,
        currency='USD', party='USD')
    # This fixture supplies saved native future declarations, not current cash
    # or funding. Whole pinned native future query/allocation bodies execute.
    with ledger_connection.cursor() as cursor:
        cursor.execute("INSERT INTO `tabPayment Entry` VALUES ('FUTURE-PE',%s,'Customer','2026-10-20',1,'Receive','FUTURE-CHECK',3.123456,1)", [doc.customer])
        cursor.execute("INSERT INTO `tabPayment Entry Reference` VALUES ('FUTURE-PE','FINAL',10)")
        cursor.execute("INSERT INTO `tabJournal Entry` VALUES ('FUTURE-JE','2026-10-20',1,'FUTURE-JOURNAL')")
        cursor.execute("INSERT INTO `tabJournal Entry Account` VALUES ('FUTURE-JE','FINAL',%s,'Customer',0,62.47,0,20)", [doc.customer])
    namespace['query_builder'] = frappe.query_builder
    public = public_summary(c, namespace, monkeypatch)
    filters = options(c, show_future_payments=1, in_party_currency=int(party_units), show_gl_balance=1)
    with display_queries(c, monkeypatch): result = public['execute_summary'](filters)
    row = result[1][0]
    expected = D(30) if party_units else D('93.70456')
    assert D(str(row.future_amount)) == expected
    assert D(str(row.remaining_balance)).quantize(D('.01')) == (D(str(row.outstanding))-expected).quantize(D('.01'))


@pytest.mark.parametrize('major', [15, 16])
def test_native_company_gl_helper_and_summary_read_the_same_physical_customer_balance(
        monkeypatch, upstream16, ledger_connection, major):
    c, doc, namespace = snapshot_case(monkeypatch, upstream16, ledger_connection, major,
        currency='USD', party='USD')
    public = public_summary(c, namespace, monkeypatch)
    post_unallocated(c, ledger_connection, 50)
    oracle = json.loads((Path(__file__).with_name('fixtures')/'receivable_summary_native_oracle.json').read_text())
    record = oracle[str(major)]['files']['accounts/report/accounts_receivable_summary/accounts_receivable_summary.py']
    source = record['excerpts']['get_gl_balance']
    assert hashlib.sha256(source.encode()).hexdigest() == record['excerpt_sha256']['get_gl_balance']
    scope = dict(namespace)
    exec(compile(source, 'pinned-erp'+str(major)+'/get_gl_balance', 'exec',
        flags=__future__.annotations.compiler_flag), scope)
    def get_all(dt, **kw):
        # Explicit native ORM aggregation seam. Its version-specific field
        # expression is checked, then independent physical SQL executes.
        assert dt == 'GL Entry' and kw['group_by'] == 'party' and kw['as_list'] == 1
        expected = ['party', 'SUM(debit - credit) AS balance'] if major == 15 else [
            'party', {'SUM': [{'SUB': ['debit', 'credit']}], 'as': 'balance'}]
        assert kw['fields'] == expected
        filters = kw['filters']
        assert filters == {'posting_date': ('<=', '2026-10-10'), 'is_cancelled': 0, 'company': doc.company}
        gl = c.runtime.qb.DocType('GL Entry')
        return (c.runtime.qb.from_(gl).select(gl.party, Sum(gl.debit-gl.credit))
            .where((gl.posting_date <= '2026-10-10') & (gl.is_cancelled == 0) & (gl.company == doc.company))
            .groupby(gl.party)).run()
    namespace['frappe'].db.get_all = get_all
    with display_queries(c, monkeypatch):
        original = scope['get_gl_balance']('2026-10-10', doc.company, 'Receivable')[doc.customer]
        current = public['execute_summary'](options(c, show_gl_balance=1))[1][0]
    assert current.gl_balance == original


@pytest.mark.parametrize('major', [15, 16])
def test_selected_cost_scope_applies_to_advance_and_gl_comparisons_as_well_as_detail(
        monkeypatch, upstream16, ledger_connection, major):
    c, doc, namespace = snapshot_case(monkeypatch, upstream16, ledger_connection, major)
    public = public_summary(c, namespace, monkeypatch)
    post_unallocated(c, ledger_connection, 50, cost_center='OTHER')
    with display_queries(c, monkeypatch):
        all_rows = public['execute_summary'](options(c, show_gl_balance=1))[1]
        selected = public['execute_summary'](options(c, show_gl_balance=1, cost_center='COST'))[1]
    assert [(row.advance, row.outstanding, row.gl_balance) for row in all_rows] == [(50, 245, 245)]
    assert [(row.advance, row.outstanding, row.gl_balance) for row in selected] == [(0, 295, 295)]


@pytest.mark.parametrize('major', [15, 16])
def test_direct_summary_class_retains_its_two_part_contract_with_separate_units(monkeypatch, upstream16, ledger_connection, major):
    c, doc, namespace = snapshot_case(monkeypatch, upstream16, ledger_connection, major,
        currency='USD', party='USD', bridge=True, collected=115)
    public = public_summary(c, namespace, monkeypatch)
    with display_queries(c, monkeypatch):
        result = public['ZatcaAccountsReceivableSummary'](options(c, in_party_currency=1)).run(
            dict(account_type='Receivable', naming_by=['Selling Settings', 'cust_master_name']))
    assert len(result) == 2 and {row.currency for row in result[1]} == {'SAR', 'USD'}


@pytest.mark.parametrize('major', [15, 16])
@pytest.mark.parametrize('self_outstanding', [False, True])
@pytest.mark.parametrize('party_units', [False, True])
def test_summary_retains_the_recorded_native_return_units_and_targets(
        monkeypatch, upstream16, ledger_connection, major, self_outstanding, party_units):
    from .test_advance_account_bridge_mariadb import ordinary_return
    from .test_advance_ledger_posting_mariadb import posting_doc
    from .test_advance_ledger_release_mariadb import store_doc
    from zatca_erpgulf.zatca_erpgulf import advance_deduction as advances
    c, doc, namespace = snapshot_case(monkeypatch, upstream16, ledger_connection, major,
        currency='USD', party='USD', collected=230)
    c.doc = ordinary_return(c, major, self_outstanding=self_outstanding)
    c.doc.outstanding_amount = c.doc.grand_total
    advances.validate_sales_invoice_advance_deductions_on_submit(c.doc)
    ret, _, _ = posting_doc(c, ledger_connection, monkeypatch, install_ledger=False)
    store_doc(ledger_connection, ret)
    ret.make_gl_entries()
    with ledger_connection.cursor() as cursor:
        cursor.execute('UPDATE `tabSales Invoice` SET posting_date=%s WHERE name=%s', [ret.posting_date, ret.name])
        cursor.execute('UPDATE `tabGL Entry` SET posting_date=%s,due_date=%s WHERE voucher_no=%s',
            [ret.posting_date, ret.due_date, ret.name])
    public = public_summary(c, namespace, monkeypatch)
    with display_queries(c, monkeypatch):
        rows = public['execute_summary'](options(c, in_party_currency=int(party_units), show_gl_balance=1))[1]
    assert len(rows) == 1
    row = rows[0]
    assert D(str(row.outstanding)) == (D('57.50') if party_units else D('179.59'))
    assert row.gl_balance == row.outstanding
