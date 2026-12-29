"""Recorded selectors through pinned native payment/reconciliation callers."""

import ast
import __future__
from decimal import Decimal as D
import hashlib
import json
from pathlib import Path
from types import MethodType, SimpleNamespace

import frappe
import pytest

from .test_receivable_snapshot_mariadb import (
    pytestmark, isolated_server, connections, ledger_connection, owned_report_dates,
    owned_snapshot_masters, snapshot_case,
)
from .test_calculation_precision import upstream16
from .advance_receivable_native_fixture import display_queries
from zatca_erpgulf.zatca_erpgulf import receivable_selector as selector, receivable_selection_api as api
from zatca_erpgulf.zatca_erpgulf.template_vat_source import DeclaredVatError


@pytest.fixture(autouse=True)
def owned_selector_headers(owned_snapshot_masters, ledger_connection):
    with ledger_connection.cursor() as cursor:
        cursor.execute('ALTER TABLE `tabSales Invoice` ADD COLUMN due_date date, ADD COLUMN base_grand_total decimal(21,9), ADD COLUMN base_rounded_total decimal(21,9), ADD COLUMN conversion_rate decimal(21,9), ADD COLUMN cost_center varchar(140)')
    ledger_connection.commit()  # All fixture DDL precedes voucher transactions.


def provider(c, namespace, monkeypatch, major, *, schema=True):
    monkeypatch.setattr(frappe.local, 'flags', frappe._dict(in_test=True), raising=False)
    runtime = namespace['frappe']
    for module in (selector, api): monkeypatch.setattr(module, 'frappe', runtime)
    monkeypatch.setattr(api, '_', str)
    monkeypatch.setattr(api, 'supports_advance_deduction_schema', lambda: schema)
    monkeypatch.setattr(api, '_erp_major', lambda: major)
    monkeypatch.setattr(api, 'build_qb_match_conditions', lambda dt: [])
    monkeypatch.setattr(api, 'get_dimensions', namespace['get_dimensions'])
    scope = dict(vars(selector), frappe=runtime, QueryPaymentLedger=namespace['QueryPaymentLedger'])
    c.selector_reads = []
    original_snapshot = selector.read_receivable_selector_snapshot
    def snapshot(*args, **kw):
        result = original_snapshot(*args, **kw)
        c.selector_reads.append(len(result[0]))
        return result
    scope['read_receivable_selector_snapshot'] = snapshot
    path = Path(selector.__file__)
    node = next(node for node in ast.parse(path.read_bytes()).body if isinstance(node, ast.ClassDef))
    exec(compile(ast.fix_missing_locations(ast.Module(body=[node], type_ignores=[])), str(path), 'exec'), scope)
    monkeypatch.setattr(api, 'RecordedQueryPaymentLedger', scope['RecordedQueryPaymentLedger'])
    monkeypatch.setattr(selector, 'RecordedQueryPaymentLedger', scope['RecordedQueryPaymentLedger'])
    monkeypatch.setattr(api, '_native_invoices', namespace['get_outstanding_invoices'])
    monkeypatch.setattr(api, '_native_references', SimpleNamespace(
        # Production PE entry points carry Frappe's validation closure. Keep
        # that real wrapper in the source-oracle fixture as well as its body.
        get_outstanding_reference_documents=frappe.whitelist()(namespace['get_outstanding_reference_documents'])))
    with c.connection.cursor() as cursor:
        for doc in c.documents.values():
            cursor.execute('UPDATE `tabSales Invoice` SET posting_date=%s,due_date=%s,base_grand_total=%s,base_rounded_total=%s,conversion_rate=%s,cost_center=%s WHERE name=%s',
                [doc.posting_date, doc.due_date, doc.base_grand_total, doc.base_rounded_total or 0, doc.conversion_rate, doc.cost_center, doc.name])
    original = runtime.db.get_value
    def value(dt, name, field, **kw):
        if dt == 'Sales Invoice' and field == 'conversion_rate':
            return c.runtime.db.sql('SELECT conversion_rate FROM `tabSales Invoice` WHERE name=%s', [name])[0][0]
        return original(dt, name, field, **kw)
    runtime.db.get_value = value
    oracle = json.loads((Path(__file__).with_name('fixtures')/'receivable_selector_native_oracle.json').read_text())[str(major)]
    native = dict(namespace)
    for record in oracle['files'].values():
        for name, source in record['excerpts'].items():
            assert hashlib.sha256(source.encode()).hexdigest() == record['excerpt_sha256'][name]
            node = ast.parse(source).body[0]; node.decorator_list = []
            exec(compile(ast.fix_missing_locations(ast.Module(body=[node], type_ignores=[])), 'pinned-selector/'+name,
                'exec', flags=__future__.annotations.compiler_flag), native)
    monkeypatch.setattr(api, '_native_invoice_entries', native['get_invoice_entries'])
    return native


def prepared(monkeypatch, upstream16, connection, major, **options):
    c, doc, namespace = snapshot_case(monkeypatch, upstream16, connection, major, **options)
    c.connection = connection
    native = provider(c, namespace, monkeypatch, major)
    return c, doc, namespace, native


@pytest.mark.parametrize('major', [15, 16])
@pytest.mark.parametrize('collected', [0, 50, 115, 230])
@pytest.mark.parametrize('currency,party', [('SAR', 'SAR'), ('USD', 'USD'), ('USD', 'SAR')])
@pytest.mark.parametrize('bridge', [False, True])
def test_positive_query_keeps_complete_reference_balances_and_actual_own_voucher_units(
        monkeypatch, upstream16, ledger_connection, major, collected, currency, party, bridge):
    c, doc, namespace, native = prepared(monkeypatch, upstream16, ledger_connection, major,
        collected=collected, currency=currency, party=party, bridge=bridge)
    ple = c.runtime.qb.DocType('Payment Ledger Entry')
    before_gl = c.runtime.db.sql('SELECT * FROM `tabGL Entry` ORDER BY name', (), as_dict=True)
    before_ple = c.runtime.db.sql('SELECT * FROM `tabPayment Ledger Entry` ORDER BY name', (), as_dict=True)
    start = len(c.sql_trace)
    with display_queries(c, monkeypatch):
        rows = api.get_outstanding_invoices('Customer', doc.customer, list(c.receivable_accounts),
            common_filter=[ple.company == doc.company])
    assert len(c.sql_trace[start:]) == 1 and 'for update' not in c.sql_trace[-1][0].lower()
    with ledger_connection.cursor() as cursor:
        cursor.execute("SELECT account,against_voucher_no,SUM(amount_in_account_currency) FROM `tabPayment Ledger Entry` WHERE delinked=0 GROUP BY account,against_voucher_no HAVING SUM(amount_in_account_currency)>0")
        expected = {(account, name): value.quantize(D('.01')) for account, name, value in cursor.fetchall()}
        cursor.execute("SELECT account,SUM(amount_in_account_currency) FROM `tabPayment Ledger Entry` WHERE voucher_type='Sales Invoice' AND voucher_no='FINAL' AND against_voucher_type='Sales Invoice' AND against_voucher_no='FINAL' GROUP BY account")
        own = dict(cursor.fetchall())
    assert {(row.account, row.voucher_no): D(str(row.outstanding_amount)).quantize(D('.01')) for row in rows} == expected
    final = next(row for row in rows if row.voucher_no == 'FINAL')
    assert D(str(final.invoice_amount)) == own[doc.debit_to]
    assert final.payment_amount == 0 and final.currency == c.currencies[doc.debit_to]
    assert c.runtime.db.sql('SELECT * FROM `tabGL Entry` ORDER BY name', (), as_dict=True) == before_gl
    assert c.runtime.db.sql('SELECT * FROM `tabPayment Ledger Entry` ORDER BY name', (), as_dict=True) == before_ple


@pytest.mark.parametrize('major', [15, 16])
@pytest.mark.parametrize('currency,party', [('SAR', 'SAR'), ('USD', 'USD'), ('USD', 'SAR')])
@pytest.mark.parametrize('collected', [0, 50, 230])
def test_native_payment_caller_uses_recorded_positive_provider_and_keeps_rate_metadata(
        monkeypatch, upstream16, ledger_connection, major, currency, party, collected):
    c, doc, namespace, native = prepared(monkeypatch, upstream16, ledger_connection, major,
        collected=collected, currency=currency, party=party)
    args = dict(company=doc.company, party_type='Customer', party=doc.customer,
        party_account=doc.debit_to, get_outstanding_invoices=True)
    with display_queries(c, monkeypatch): rows = api.get_reference_documents(args, validate=True)
    final = next(row for row in rows if row.voucher_no == 'FINAL')
    assert final.payment_amount == 0 and final.invoice_amount == final.outstanding_amount
    assert final.exchange_rate == (1 if party == 'SAR' else D('3.123456'))
    assert namespace['frappe'].has_permission.call_count >= 1


class Reconciliation(frappe._dict):
    def set(self, field, value): self[field] = value
    def append(self, field, values):
        row = frappe._dict(values); self[field].append(row); return row
    def build_dimensions_filter_conditions(self): pass  # Empty configured dimension service.


@pytest.mark.parametrize('major', [15, 16])
@pytest.mark.parametrize('collected', [0, 50, 115, 230])
@pytest.mark.parametrize('bridge', [False, True])
def test_native_reconciliation_caller_populates_invoice_rows_without_blanket_advance_exclusion(
        monkeypatch, upstream16, ledger_connection, major, collected, bridge):
    c, doc, namespace, native = prepared(monkeypatch, upstream16, ledger_connection, major,
        collected=collected, bridge=bridge)
    context = Reconciliation(company=doc.company, party_type='Customer', party=doc.customer,
        receivable_payable_account='AR', default_advance_account='AR2' if bridge else None,
        common_filter_conditions=[], accounting_dimension_filter_conditions=[], ple_posting_date_filter=[],
        return_invoices=[], invoices=[])
    for name in ('build_qb_filter_conditions', 'add_invoice_entries'):
        setattr(context, name, MethodType(native[name], context))
    with display_queries(c, monkeypatch): api.get_invoice_entries(context)
    names = {row.invoice_number for row in context.invoices}
    assert 'FINAL' in names and ('ADVANCE' in names) == (collected < 230)
    assert all(row.outstanding_amount > 0 for row in context.invoices)


@pytest.mark.parametrize('major', [15, 16])
def test_customer_denial_precedes_any_selector_query(monkeypatch, upstream16, ledger_connection, major):
    c, doc, namespace, native = prepared(monkeypatch, upstream16, ledger_connection, major)
    def denied(*args, **kw): raise PermissionError('OWNED CUSTOMER DENIAL')
    namespace['frappe'].has_permission = denied
    before = len(c.sql_trace)
    with pytest.raises(PermissionError):
        api.get_reference_documents(dict(company=doc.company, party_type='Customer', party=doc.customer,
            party_account='AR', get_outstanding_invoices=True), validate=True)
    assert len(c.sql_trace) == before


@pytest.mark.parametrize('major', [15, 16])
@pytest.mark.parametrize('options', [dict(min_outstanding=150), dict(max_outstanding=150), dict(limit=1),
    dict(limit=2), dict(voucher_no='FINAL'), dict(voucher_no='NOT-FOUND')])
def test_native_filter_and_limit_contracts_keep_current_balances(monkeypatch, upstream16, ledger_connection, major, options):
    c, doc, namespace, native = prepared(monkeypatch, upstream16, ledger_connection, major)
    ple = c.runtime.qb.DocType('Payment Ledger Entry')
    with display_queries(c, monkeypatch):
        actual = api.get_outstanding_invoices('Customer', doc.customer, ['AR'], common_filter=[ple.company == doc.company], **options)
        expected = namespace['get_outstanding_invoices']('Customer', doc.customer, ['AR'], common_filter=[ple.company == doc.company], **options)
    assert {(row.account, row.voucher_no): row.outstanding_amount for row in actual} == {
        (row.account, row.voucher_no): row.outstanding_amount for row in expected}
    assert all(row.payment_amount >= 0 for row in actual)


@pytest.mark.parametrize('major', [15, 16])
@pytest.mark.parametrize('party_units', [False, True])
@pytest.mark.parametrize('saved_header', [None, 0, 50])
def test_actual_native_negative_header_fields_match_a_recorded_self_return(
        monkeypatch, upstream16, ledger_connection, major, party_units, saved_header):
    from .test_advance_account_bridge_mariadb import ordinary_return
    from .test_advance_ledger_posting_mariadb import posting_doc
    from .test_advance_ledger_release_mariadb import store_doc
    from zatca_erpgulf.zatca_erpgulf import advance_deduction as advances
    currency, party = ('USD', 'USD') if party_units else ('USD', 'SAR')
    c, doc, namespace, native = prepared(monkeypatch, upstream16, ledger_connection, major,
        currency=currency, party=party, collected=230)
    c.doc = ordinary_return(c, major, self_outstanding=True)
    c.doc.outstanding_amount = c.doc.grand_total
    advances.validate_sales_invoice_advance_deductions_on_submit(c.doc)
    ret, _, _ = posting_doc(c, ledger_connection, monkeypatch, install_ledger=False)
    store_doc(ledger_connection, ret); ret.make_gl_entries()
    with ledger_connection.cursor() as cursor:
        cursor.execute('UPDATE `tabGL Entry` SET posting_date=%s,due_date=%s WHERE voucher_no=%s',
            [ret.posting_date, ret.due_date, ret.name])
    native = provider(c, namespace, monkeypatch, major)
    if saved_header is not None:
        with ledger_connection.cursor() as cursor:
            cursor.execute("UPDATE `tabSales Invoice` SET outstanding_amount=%s WHERE name='RETURN'", [saved_header])
    values = dict(company=ret.company, party_type='Customer', party=ret.customer, party_account=ret.debit_to,
        get_outstanding_invoices=True)
    before_headers = c.runtime.db.sql('SELECT * FROM `tabSales Invoice` ORDER BY name', (), as_dict=True)
    before_ledger = c.runtime.db.sql('SELECT * FROM `tabPayment Ledger Entry` ORDER BY name', (), as_dict=True)
    if saved_header is not None:
        with display_queries(c, monkeypatch), pytest.raises(DeclaredVatError) as caught:
            api.get_reference_documents(values, validate=True)
        assert caught.value.canonical.endswith('receivable_selector_negative_balance')
        namespace['frappe'].log_error.assert_called_once()
        assert c.runtime.db.sql('SELECT * FROM `tabSales Invoice` ORDER BY name', (), as_dict=True) == before_headers
        assert c.runtime.db.sql('SELECT * FROM `tabPayment Ledger Entry` ORDER BY name', (), as_dict=True) == before_ledger
        return
    with display_queries(c, monkeypatch):
        current = api.get_reference_documents(values, validate=True)
        control = native['get_negative_outstanding_invoices']('Customer', ret.customer, ret.debit_to,
            party, 'SAR', condition='')
    # The owned raw SQL seam keeps Decimal for proof. Native Frappe's actual
    # NEWDECIMAL codec returns float for this API, as for the QB adapter above.
    control = [frappe._dict({key: float(value) if isinstance(value, D) else value for key, value in row.items()}) for row in control]
    actual = [row for row in current if row.outstanding_amount < 0]
    assert actual == control and [row.voucher_no for row in actual] == ['RETURN']


@pytest.mark.parametrize('major', [15, 16])
@pytest.mark.parametrize('scope', ['delinked', 'company', 'account', 'party', 'currency', 'reference-type'])
def test_negative_discovery_cannot_borrow_credit_from_another_ledger_scope(
        monkeypatch, upstream16, ledger_connection, major, scope):
    c, doc, namespace, native = prepared(monkeypatch, upstream16, ledger_connection, major)
    # A hostile ordinary-row discovery control: the only negative movement is
    # outside the requested scope. This is not a posted financial oracle; the
    # actual native return above supplies the positive discovery evidence.
    with ledger_connection.cursor() as cursor:
        cursor.execute("UPDATE `tabSales Invoice` SET outstanding_amount=0")
        cursor.execute("DELETE FROM `tabPayment Ledger Entry`")
    row = dict(name='OUTSIDE', company=doc.company, account='AR', account_type='Receivable',
        party_type='Customer', party=doc.customer, account_currency='SAR',
        voucher_type='Sales Invoice', voucher_no='ADVANCE',
        against_voucher_type='Sales Invoice', against_voucher_no='ADVANCE',
        amount=-50, amount_in_account_currency=-50, delinked=0)
    field, value = {'delinked': ('delinked', 1), 'company': ('company', 'OTHER'),
        'account': ('account', 'OTHER'), 'party': ('party', 'OTHER'),
        'currency': ('account_currency', 'USD'), 'reference-type': ('against_voucher_type', 'Journal Entry')}[scope]
    row[field] = value
    with ledger_connection.cursor() as cursor:
        cursor.execute('INSERT INTO `tabPayment Ledger Entry` ('+','.join('`'+field+'`' for field in row)+') VALUES ('+
            ','.join(['%s']*len(row))+')', list(row.values()))
    values = dict(company=doc.company)
    with display_queries(c, monkeypatch):
        result = api._negative_customer_references(values, 'Customer', doc.customer, 'AR', 'SAR', 'SAR')
    assert result == []


@pytest.mark.parametrize('major', [15, 16])
def test_stale_negative_header_cannot_authorize_a_refund_reference(monkeypatch, upstream16, ledger_connection, major):
    c, doc, namespace, native = prepared(monkeypatch, upstream16, ledger_connection, major)
    with ledger_connection.cursor() as cursor:
        cursor.execute("UPDATE `tabSales Invoice` SET outstanding_amount=-50 WHERE name='ADVANCE'")
    with display_queries(c, monkeypatch), pytest.raises(DeclaredVatError) as caught:
        api.get_reference_documents(dict(company=doc.company, party_type='Customer', party=doc.customer,
            party_account='AR', get_outstanding_invoices=True), validate=True)
    assert caught.value.canonical.endswith('receivable_selector_negative_balance')
    namespace['frappe'].log_error.assert_called_once()


@pytest.mark.parametrize('major', [15, 16])
def test_current_overpayment_is_discovered_even_with_a_positive_saved_header(
        monkeypatch, upstream16, ledger_connection, major):
    from .test_advance_payment_collection_mariadb import native_receipt, receipt_rows
    from .test_advance_ledger_release_mariadb import store_gl
    c, doc, namespace, native = prepared(monkeypatch, upstream16, ledger_connection, major)
    payment, gl = native_receipt(c, 200, amount=200, reference_name='ADVANCE', name='LATE-RECEIPT')
    payment.cost_center = 'OTHER'
    gl = receipt_rows(c, payment)
    store_gl(ledger_connection, payment, gl)
    with ledger_connection.cursor() as cursor:
        cursor.execute('UPDATE `tabGL Entry` SET posting_date=%s WHERE voucher_no=%s', [payment.posting_date, payment.name])
    c.ple_create(gl, update_outstanding='No')
    before = c.runtime.db.sql('SELECT * FROM `tabSales Invoice` ORDER BY name', (), as_dict=True)
    assert next(row.outstanding_amount for row in before if row.name == 'ADVANCE') > 0
    actual_due = c.runtime.db.sql("SELECT SUM(amount_in_account_currency) FROM `tabPayment Ledger Entry` WHERE delinked=0 AND against_voucher_type='Sales Invoice' AND against_voucher_no='ADVANCE'", ())[0][0]
    assert actual_due == D('-85')
    # COST applies to the invoice candidate. The OTHER receipt remains in its
    # operational balance, even for an explicitly requested invoice identity.
    with display_queries(c, monkeypatch), pytest.raises(DeclaredVatError) as caught:
        api.get_reference_documents(dict(company=doc.company, party_type='Customer', party=doc.customer,
            party_account='AR', cost_center='COST', voucher_type='Sales Invoice', voucher_no='ADVANCE',
            get_outstanding_invoices=True), validate=True)
    assert caught.value.canonical.endswith('receivable_selector_negative_balance')
    namespace['frappe'].log_error.assert_called_once()
    assert c.runtime.db.sql('SELECT * FROM `tabSales Invoice` ORDER BY name', (), as_dict=True) == before


@pytest.mark.parametrize('major', [15, 16])
def test_one_requested_invoice_keeps_payments_with_a_different_voucher_identity(monkeypatch, upstream16, ledger_connection, major):
    from .test_advance_payment_collection_mariadb import native_receipt, receipt_rows
    from .test_advance_ledger_release_mariadb import store_gl
    c, doc, namespace, native = prepared(monkeypatch, upstream16, ledger_connection, major)
    payment, gl = native_receipt(c, 30, amount=30, reference_name='FINAL', name='FINAL-RECEIPT')
    payment.cost_center = 'OTHER'
    gl = receipt_rows(c, payment)
    store_gl(ledger_connection, payment, gl)
    with ledger_connection.cursor() as cursor:
        cursor.execute('UPDATE `tabGL Entry` SET posting_date=%s WHERE voucher_no=%s', [payment.posting_date, payment.name])
    c.ple_create(gl, update_outstanding='No')
    args = dict(company=doc.company, party_type='Customer', party=doc.customer, party_account='AR',
        get_outstanding_invoices=True, voucher_type='Sales Invoice', voucher_no='FINAL', cost_center='COST')
    with display_queries(c, monkeypatch): rows = api.get_reference_documents(args, validate=True)
    assert len(rows) == 1
    assert (rows[0].voucher_no, rows[0].invoice_amount, rows[0].payment_amount, rows[0].outstanding_amount) == (
        'FINAL', 180, 30, 150)


@pytest.mark.parametrize('major', [15, 16])
def test_limit_bounds_the_actual_snapshot_without_losing_selected_reference_movements(monkeypatch, upstream16, ledger_connection, major):
    c, doc, namespace, native = prepared(monkeypatch, upstream16, ledger_connection, major)
    # Volume control consists of synthetic ordinary PLE, not installed or issued
    # invoices. Actual native/custom movements remain the independently posted
    # source/final fixture. No stale-ID or real-customer discovery is involved.
    row = c.runtime.db.sql("SELECT * FROM `tabPayment Ledger Entry` WHERE voucher_no='ADVANCE' AND amount>0 LIMIT 1", (), as_dict=True)[0]
    columns = tuple(row)
    values = []
    for index in range(300):
        own = dict(row, name='VOLUME-PLE-'+str(index), voucher_no='VOLUME-'+str(index).zfill(4),
            against_voucher_no='VOLUME-'+str(index).zfill(4), voucher_detail_no=None,
            posting_date='2026-10-02', due_date='2026-10-02', amount=1, amount_in_account_currency=1)
        values.append([own[field] for field in columns])
    with ledger_connection.cursor() as cursor:
        cursor.executemany('INSERT INTO `tabPayment Ledger Entry` ('+','.join('`'+name+'`' for name in columns)+') VALUES ('+
            ','.join(['%s']*len(columns))+')', values)
    ple = c.runtime.qb.DocType('Payment Ledger Entry')
    start = len(c.sql_trace)
    with display_queries(c, monkeypatch):
        rows = api.get_outstanding_invoices('Customer', doc.customer, ['AR'], common_filter=[ple.company == doc.company], limit=5)
    assert len(rows) == 5 and c.selector_reads[-1] < 20
    assert len(c.sql_trace[start:]) == 1
    assert {row.voucher_no for row in rows} == {'ADVANCE', 'FINAL', 'VOLUME-0000', 'VOLUME-0001', 'VOLUME-0002'}


@pytest.mark.parametrize('major', [15, 16])
def test_ordinary_selector_preserves_the_complete_native_response(monkeypatch, upstream16, ledger_connection, major):
    c, doc, namespace, native = prepared(monkeypatch, upstream16, ledger_connection, major)
    with ledger_connection.cursor() as cursor:
        cursor.execute("DELETE FROM `tabGL Entry` WHERE voucher_no='FINAL'")
        cursor.execute("DELETE FROM `tabPayment Ledger Entry` WHERE voucher_no='FINAL'")
        cursor.execute("DELETE FROM `tabZATCA Sales Invoice Advance Deduction` WHERE parent='FINAL'")
    ple = c.runtime.qb.DocType('Payment Ledger Entry')
    with display_queries(c, monkeypatch):
        actual = api.get_outstanding_invoices('Customer', doc.customer, ['AR'], common_filter=[ple.company == doc.company])
        expected = namespace['get_outstanding_invoices']('Customer', doc.customer, ['AR'], common_filter=[ple.company == doc.company])
    assert actual == expected


@pytest.mark.parametrize('fault', ['missing-child', 'gl-money', 'ple-money', 'company-currency'])
def test_incoherent_attribution_is_reviewed_once_without_repair(monkeypatch, upstream16, ledger_connection, fault):
    c, doc, namespace, native = prepared(monkeypatch, upstream16, ledger_connection, 16, currency='USD', party='SAR')
    with ledger_connection.cursor() as cursor:
        if fault == 'missing-child': cursor.execute("DELETE FROM `tabZATCA Sales Invoice Advance Deduction` WHERE parent='FINAL'")
        elif fault == 'gl-money': cursor.execute("UPDATE `tabGL Entry` SET credit=credit+1 WHERE voucher_no='FINAL' AND voucher_detail_no LIKE 'zatca:release:%%'")
        elif fault == 'ple-money': cursor.execute("UPDATE `tabPayment Ledger Entry` SET amount=amount+1 WHERE voucher_no='FINAL'")
        else: cursor.execute("UPDATE `tabCompany` SET default_currency='EUR'")
    before = c.runtime.db.sql('SELECT * FROM `tabGL Entry` ORDER BY name', (), as_dict=True)
    ple = c.runtime.qb.DocType('Payment Ledger Entry')
    with display_queries(c, monkeypatch), pytest.raises(DeclaredVatError):
        api.get_outstanding_invoices('Customer', doc.customer, ['AR'], common_filter=[ple.company == doc.company])
    namespace['frappe'].log_error.assert_called_once()
    assert c.runtime.db.sql('SELECT * FROM `tabGL Entry` ORDER BY name', (), as_dict=True) == before


@pytest.mark.parametrize('major', [15, 16])
def test_detail_currency_fence_cannot_be_disabled_by_an_absent_context_value(monkeypatch, upstream16, ledger_connection, major):
    from .test_receivable_snapshot_mariadb import report_query
    from zatca_erpgulf.zatca_erpgulf.receivable_snapshot import read_receivable_snapshot
    from zatca_erpgulf.ksa_compliance.advance_ledger_budget import AdvanceLedgerBudgetError
    c, doc, namespace, native = prepared(monkeypatch, upstream16, ledger_connection, major)
    report = report_query(c, namespace)
    with pytest.raises(AdvanceLedgerBudgetError):
        read_receivable_snapshot(namespace['frappe'], report.ple_query, ple=report.ple, company_currency=None)


@pytest.mark.parametrize('major', [15, 16])
def test_user_filter_text_is_bound_instead_of_executed_as_negative_sql(monkeypatch, upstream16, ledger_connection, major):
    c, doc, namespace, native = prepared(monkeypatch, upstream16, ledger_connection, major)
    payload = "COST' OR 1=1 --"
    start = len(c.sql_trace)
    with display_queries(c, monkeypatch):
        rows = api.get_reference_documents(dict(company=doc.company, party_type='Customer', party=doc.customer,
            party_account='AR', cost_center=payload, get_outstanding_invoices=True), validate=True)
    assert rows == [] and all(payload not in sql for sql, parameters in c.sql_trace[start:])
