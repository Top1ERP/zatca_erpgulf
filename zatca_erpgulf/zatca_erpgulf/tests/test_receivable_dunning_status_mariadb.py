"""Pinned native linked-Dunning state/fee readers on fixture-owned SQL.

Balance transitions are declared saved-state observations, not a second payment
engine. ORM load/save/db_set and field rounding are explicit service seams.
Only v15's actual before-save dispatch is qualified; no installed lifecycle.
"""

from copy import deepcopy
from decimal import Decimal as D
import hashlib
import json
from pathlib import Path
from types import MethodType

import frappe
import pytest
from frappe.query_builder.functions import Sum

from .test_receivable_dunning_mariadb import (
    pytestmark, isolated_server, connections, ledger_connection, owned_report_dates,
    owned_snapshot_masters, owned_selector_headers, owned_schedules, upstream16, context,
)
from .advance_receivable_native_fixture import display_queries
from .test_advance_financial_pipeline import ROOTS


MONEY = ('total_outstanding', 'total_interest', 'dunning_amount', 'base_dunning_amount', 'grand_total')


@pytest.fixture(autouse=True)
def owned_status_tables(owned_schedules, ledger_connection):
    # All fixture DDL precedes the posted source/advance setup.
    with ledger_connection.cursor() as cursor:
        cursor.execute('DROP TABLE IF EXISTS `tabDunning`')
        cursor.execute('CREATE TABLE `tabDunning` (name varchar(140) primary key,docstatus int,status varchar(30),'
            'total_outstanding decimal(21,9),total_interest decimal(21,9),dunning_amount decimal(21,9),'
            'base_dunning_amount decimal(21,9),grand_total decimal(21,9)) ENGINE=InnoDB')
        cursor.execute('DROP TABLE IF EXISTS `tabOverdue Payment`')
        cursor.execute('CREATE TABLE `tabOverdue Payment` (name varchar(140) primary key,parent varchar(140),'
            'sales_invoice varchar(140),payment_schedule varchar(140),outstanding decimal(21,9)) ENGINE=InnoDB')
        cursor.execute('DROP TABLE IF EXISTS `tabPayment Entry Deduction`')
        cursor.execute('CREATE TABLE `tabPayment Entry Deduction` (parent varchar(140),dunning varchar(140),amount decimal(21,9)) ENGINE=InnoDB')
        cursor.execute('DROP TABLE IF EXISTS `tabPayment Entry`')
        cursor.execute('CREATE TABLE `tabPayment Entry` (name varchar(140) primary key,docstatus int) ENGINE=InnoDB')
    ledger_connection.commit()


def pinned(major, runtime, flt):
    records = json.loads((Path(__file__).with_name('fixtures')/'receivable_dunning_status_oracle.json').read_text())
    record = records[str(major)]
    raw = (ROOTS[major]/'accounts/doctype/dunning/dunning.py').read_bytes()
    assert hashlib.sha256(raw).hexdigest() == record['file_sha256']
    metadata = (ROOTS[major]/'accounts/doctype/dunning/dunning.json').read_bytes()
    assert hashlib.sha256(metadata).hexdigest() == record['metadata_sha256']
    assert next(row for row in json.loads(metadata)['fields'] if row['fieldname'] == 'status')['allow_on_submit'] == 1
    scope = dict(frappe=runtime, flt=flt, Sum=Sum)
    for name, source in record['sources'].items():
        assert hashlib.sha256(source.encode()).hexdigest() == record['source_sha256'][name]
        exec(compile(source, 'pinned-dunning-state/'+name, 'exec'), scope)
    raw = (ROOTS[major]/'accounts/doctype/payment_entry/payment_entry.py').read_bytes()
    assert hashlib.sha256(raw).hexdigest() == record['payment_file_sha256']
    source = record['payment_grand_source']
    assert hashlib.sha256(source.encode()).hexdigest() == record['payment_grand_sha256']
    exec(compile(source, 'pinned-payment-entry/dunning-grand', 'exec'), scope)
    native = records['frappe15']
    raw = Path('/home/top1erp/erpnext-v15/frappe-bench/apps/frappe/frappe/model/document.py').read_bytes()
    assert hashlib.sha256(raw).hexdigest() == native['file_sha256']
    assert hashlib.sha256(native['source'].encode()).hexdigest() == native['source_sha256']
    exec(compile(native['source'], 'pinned-frappe15/run_before_save_methods', 'exec'), scope)
    return scope, record['methods']


def status_context(monkeypatch, upstream16, connection, major, *, currency='SAR', terms=1, fees=False, interest=None):
    c, invoice, runtime, parent, target, metadata, unused = context(monkeypatch, upstream16, connection,
        major, currency=currency, party=currency, term_count=terms)
    target.overdue_payments = [row for row in target.overdue_payments if row.sales_invoice == 'ADVANCE']
    if not fees: target.rate_of_interest = target.dunning_fee = 0
    elif interest is not None: target.rate_of_interest = interest
    with display_queries(c, monkeypatch): target.validate()
    target.name, target.doctype, target.docstatus, target.status = 'OWNED-DUNNING', 'Dunning', 1, 'Unresolved'
    target.flags = frappe._dict()
    target.precision = lambda field: 2
    # Native Document field rounding is an explicit persistence seam.
    for field in MONEY: target[field] = c.flt(target[field], 2)
    target.base_dunning_amount = c.flt(target.dunning_amount*target.conversion_rate, 2)
    scope, methods = pinned(major, runtime, c.flt)
    for name in methods: target[name] = MethodType(scope[name], target)
    events = []
    original_get_all = runtime.get_all
    def get_all(doctype, **options):
        if doctype not in ('Sales Invoice', 'Payment Schedule'):
            return original_get_all(doctype, **options)
        filters, fields, as_list = (options[key] for key in ('filters', 'fields', 'as_list'))
        assert as_list and fields == ['name', 'outstanding_amount' if doctype == 'Sales Invoice' else 'outstanding']
        assert doctype in ('Sales Invoice', 'Payment Schedule')
        names = filters['name'][1]
        return c.runtime.db.sql('SELECT name,'+fields[1]+' FROM `tab'+doctype+'` WHERE name IN ('+
            ','.join(['%s']*len(names))+')', names)
    original_get_doc = runtime.get_doc
    runtime.get_doc = lambda dt, name: target if (dt, name) == ('Dunning', target.name) else original_get_doc(dt, name)
    runtime.get_all = get_all
    def get_value(dt, name, fields, **options):
        if dt == 'Sales Invoice':
            assert fields == ['outstanding_amount', 'currency', 'party_account_currency'] and options == {'as_dict': True}
            rows = c.runtime.db.sql('SELECT i.outstanding_amount,i.currency,a.account_currency AS party_account_currency '
                'FROM `tabSales Invoice` i JOIN `tabAccount` a ON a.name=i.debit_to WHERE i.name=%s', [name], as_dict=True)
            return rows[0]
        assert dt == 'Payment Schedule' and fields == 'outstanding' and not options
        return c.runtime.db.sql('SELECT outstanding FROM `tabPayment Schedule` WHERE name=%s', [name])[0][0]
    runtime.db.get_value = get_value
    def write_status(value):
        events.append(('status', value))
        with connection.cursor() as cursor:
            cursor.execute('UPDATE `tabDunning` SET status=%s WHERE name=%s', [value, target.name])
    def save():
        # v15's native status writer calls save(). Its real before-save dispatcher
        # takes update_after_submit, not the new-Dunning validate/current-debt path.
        target._action = 'update_after_submit'
        target.reset_seen = lambda: None
        target.set_title_field = lambda: None
        def run_method(name):
            events.append(('hook', name))
            if name == 'validate': target.validate()
        target.run_method = run_method
        scope['run_before_save_methods'](target)
        write_status(target.status)
    def db_set(field, value, *, notify):
        assert field == 'status' and notify is True
        target.status = value
        write_status(value)
    target.save, target.db_set = save, db_set
    with connection.cursor() as cursor:
        cursor.execute('INSERT INTO `tabDunning` (name,docstatus,status,'+','.join(MONEY)+') VALUES ('+','.join(['%s']*8)+')',
            [target.name, target.docstatus, target.status, *(target[field] for field in MONEY)])
        for index, row in enumerate(target.overdue_payments):
            cursor.execute('INSERT INTO `tabOverdue Payment` VALUES (%s,%s,%s,%s,%s)',
                ['OVERDUE-'+str(index), target.name, row.sales_invoice, row.payment_schedule, row.outstanding])
    return c, target, scope, events


def stored(c, table):
    assert table in ('Dunning', 'Overdue Payment', 'GL Entry', 'Payment Ledger Entry')
    return c.runtime.db.sql('SELECT * FROM `tab'+table+'` ORDER BY name', (), as_dict=True)


def set_saved_balance(c, scope, target, amount):
    """A declared later saved-state observation; this does not post a receipt."""
    previous = c.runtime.db.sql("SELECT outstanding_amount FROM `tabSales Invoice` WHERE name='ADVANCE'", ())[0][0]
    with c.connection.cursor() as cursor:
        cursor.execute("UPDATE `tabSales Invoice` SET outstanding_amount=%s WHERE name='ADVANCE'", [amount])
        cursor.execute("UPDATE `tabPayment Schedule` SET outstanding=%s WHERE parent='ADVANCE'", [amount/len(target.overdue_payments)])
    invoice = frappe._dict(doctype='Sales Invoice', name='ADVANCE', is_return=0, outstanding_amount=float(amount))
    scope['update_linked_dunnings'](invoice, float(previous))


@pytest.mark.parametrize('major', [15, 16])
@pytest.mark.parametrize('currency', ['SAR', 'USD'])
@pytest.mark.parametrize('terms', [1, 2])
def test_native_close_reopen_and_close_keep_recorded_dunning_money_and_accounting(
        monkeypatch, upstream16, ledger_connection, major, currency, terms):
    c, target, scope, events = status_context(monkeypatch, upstream16, ledger_connection, major, currency=currency, terms=terms)
    original = deepcopy([stored(c, table) for table in ('Dunning', 'Overdue Payment', 'GL Entry', 'Payment Ledger Entry')])
    money = tuple(target[field] for field in MONEY)
    with display_queries(c, monkeypatch):
        set_saved_balance(c, scope, target, D(0))
        assert target.status == 'Resolved'
        set_saved_balance(c, scope, target, D(10))
        assert target.status == 'Unresolved'
        set_saved_balance(c, scope, target, D(0))
        assert target.status == 'Resolved'
    after = [stored(c, table) for table in ('Dunning', 'Overdue Payment', 'GL Entry', 'Payment Ledger Entry')]
    original[0][0].status = 'Resolved'
    assert after == original and tuple(target[field] for field in MONEY) == money
    assert ('hook', 'validate') not in events
    if major == 15: assert events.count(('hook', 'before_update_after_submit')) == 3


@pytest.mark.parametrize('currency', ['SAR', 'USD'])
def test_v16_native_fee_deduction_payment_and_cancellation_control_resolution(
        monkeypatch, upstream16, ledger_connection, currency):
    c, target, scope, events = status_context(monkeypatch, upstream16, ledger_connection, 16, currency=currency, fees=True)
    original = deepcopy([stored(c, table) for table in ('Dunning', 'Overdue Payment', 'GL Entry', 'Payment Ledger Entry')])
    payment = frappe._dict(deductions=[frappe._dict(dunning=target.name)])
    with display_queries(c, monkeypatch):
        set_saved_balance(c, scope, target, D(0))
        assert target.status == 'Unresolved' and target.get_unpaid_dunning_amount() > 0
        with ledger_connection.cursor() as cursor:
            cursor.execute('INSERT INTO `tabPayment Entry` VALUES (%s,0)', ['FEE-PAYMENT'])
            cursor.execute('INSERT INTO `tabPayment Entry Deduction` VALUES (%s,%s,%s)',
                ['FEE-PAYMENT', target.name, -target.base_dunning_amount])
        scope['update_dunnings_linked_to_payment'](payment)
        assert target.status == 'Unresolved'  # Draft deductions cannot pay fees.
        with ledger_connection.cursor() as cursor:
            cursor.execute("UPDATE `tabPayment Entry` SET docstatus=1 WHERE name='FEE-PAYMENT'")
        scope['update_dunnings_linked_to_payment'](payment)
        assert target.status == 'Resolved' and target.get_unpaid_dunning_amount() == 0
        with ledger_connection.cursor() as cursor:
            cursor.execute("UPDATE `tabPayment Entry` SET docstatus=2 WHERE name='FEE-PAYMENT'")
        scope['update_dunnings_linked_to_payment'](payment)
        assert target.status == 'Unresolved' and target.get_unpaid_dunning_amount() > 0
    assert [stored(c, table) for table in ('Dunning', 'Overdue Payment', 'GL Entry', 'Payment Ledger Entry')] == original


@pytest.mark.parametrize('major', [15, 16])
def test_native_return_and_unchanged_balance_short_circuits_do_not_read_or_update_dunnings(
        monkeypatch, upstream16, ledger_connection, major):
    c, target, scope, events = status_context(monkeypatch, upstream16, ledger_connection, major)
    start = len(c.sql_trace)
    scope['update_linked_dunnings'](frappe._dict(doctype='Sales Invoice', is_return=1), 10)
    scope['update_linked_dunnings'](frappe._dict(doctype='Sales Invoice', is_return=0, outstanding_amount=10), 10)
    scope['update_linked_dunnings'](frappe._dict(doctype='Payment Entry'), 10)
    assert len(c.sql_trace) == start and events == []


@pytest.mark.parametrize('major', [15, 16])
def test_actual_native_receipt_ple_update_resolves_original_advance_dunning_without_revalidating_issued_money(
        monkeypatch, upstream16, ledger_connection, major):
    from erpnext.accounts.doctype.dunning import dunning
    from .test_advance_payment_collection_mariadb import native_receipt
    from .test_advance_ledger_release_mariadb import store_gl
    c, target, scope, events = status_context(monkeypatch, upstream16, ledger_connection, major)
    original_rows = stored(c, 'GL Entry')
    original_dunning = deepcopy(stored(c, 'Dunning'))
    original_children = stored(c, 'Overdue Payment')
    due = c.runtime.db.sql("SELECT outstanding_amount FROM `tabSales Invoice` WHERE name='ADVANCE'", ())[0][0]
    monkeypatch.setattr(dunning, 'update_linked_dunnings', scope['update_linked_dunnings'])
    with display_queries(c, monkeypatch):
        payment, rows = native_receipt(c, float(due), amount=float(due), reference_name='ADVANCE', name='DUNNING-CASH')
        store_gl(ledger_connection, payment, rows)
        c.ple_create(rows)  # Actual pinned mapping/on_update/outstanding callback.
    assert c.runtime.db.sql("SELECT outstanding_amount FROM `tabSales Invoice` WHERE name='ADVANCE'", ())[0][0] == 0
    assert target.status == 'Resolved' and ('hook', 'validate') not in events
    original_dunning[0].status = 'Resolved'
    assert stored(c, 'Dunning') == original_dunning
    assert stored(c, 'Overdue Payment') == original_children
    actual_rows = stored(c, 'GL Entry')
    assert [row for row in actual_rows if row.voucher_no != payment.name] == original_rows
    assert sum(row.debit-row.credit for row in actual_rows if row.voucher_no == payment.name) == 0


@pytest.mark.parametrize('major', [15, 16])
def test_cancelled_and_unrelated_dunnings_are_outside_the_native_link_query(
        monkeypatch, upstream16, ledger_connection, major):
    c, target, scope, events = status_context(monkeypatch, upstream16, ledger_connection, major)
    with ledger_connection.cursor() as cursor:
        cursor.execute('UPDATE `tabDunning` SET docstatus=2 WHERE name=%s', [target.name])
    with display_queries(c, monkeypatch):
        assert scope['get_linked_dunnings_as_per_state']('ADVANCE', 'Unresolved') == []
        assert scope['get_linked_dunnings_as_per_state']('UNRELATED', 'Unresolved') == []
    assert events == []


def test_v15_native_principal_resolution_does_not_inherit_v16_fee_payment_policy(
        monkeypatch, upstream16, ledger_connection):
    c, target, scope, events = status_context(monkeypatch, upstream16, ledger_connection, 15, fees=True)
    before = tuple(target[field] for field in MONEY)
    assert target.dunning_amount > 0
    with display_queries(c, monkeypatch): set_saved_balance(c, scope, target, D(0))
    assert target.status == 'Resolved' and tuple(target[field] for field in MONEY) == before


def test_v16_native_manual_resolution_is_kept_until_principal_is_owed_again(
        monkeypatch, upstream16, ledger_connection):
    c, target, scope, events = status_context(monkeypatch, upstream16, ledger_connection, 16, fees=True)
    target.db_set('status', 'Resolved', notify=True)
    start = len(events)
    with display_queries(c, monkeypatch):
        scope['set_dunning_status'](target, False, respect_manual_resolution=True)
        assert target.status == 'Resolved' and len(events) == start
        scope['set_dunning_status'](target, True, respect_manual_resolution=True)
        assert target.status == 'Unresolved'


@pytest.mark.parametrize('major', [15, 16])
def test_native_dunning_callback_failure_keeps_receipt_gl_ple_headers_and_status_under_caller_rollback(
        monkeypatch, upstream16, ledger_connection, major):
    from erpnext.accounts.doctype.dunning import dunning
    from .test_advance_payment_collection_mariadb import native_receipt
    from .test_advance_ledger_release_mariadb import store_gl
    c, target, scope, events = status_context(monkeypatch, upstream16, ledger_connection, major)
    tables = ('Dunning', 'Overdue Payment', 'GL Entry', 'Payment Ledger Entry')
    before = [stored(c, table) for table in tables]
    headers = c.runtime.db.sql('SELECT * FROM `tabSales Invoice` ORDER BY name', (), as_dict=True)
    due = c.runtime.db.sql("SELECT outstanding_amount FROM `tabSales Invoice` WHERE name='ADVANCE'", ())[0][0]
    monkeypatch.setattr(dunning, 'update_linked_dunnings', scope['update_linked_dunnings'])
    field = 'save' if major == 15 else 'db_set'
    original = target[field]
    def fail_after_write(*args, **options):
        original(*args, **options)
        raise RuntimeError('OWNED DUNNING NOTIFICATION FAILURE')
    target[field] = fail_after_write
    with ledger_connection.cursor() as cursor: cursor.execute('SAVEPOINT before_native_receipt')
    with display_queries(c, monkeypatch), pytest.raises(RuntimeError, match='OWNED DUNNING'):
        payment, rows = native_receipt(c, float(due), amount=float(due), reference_name='ADVANCE', name='FAILED-DUNNING-CASH')
        store_gl(ledger_connection, payment, rows)
        c.ple_create(rows)
    with ledger_connection.cursor() as cursor: cursor.execute('ROLLBACK TO SAVEPOINT before_native_receipt')
    assert [stored(c, table) for table in tables] == before
    assert c.runtime.db.sql('SELECT * FROM `tabSales Invoice` ORDER BY name', (), as_dict=True) == headers


@pytest.mark.parametrize('major', [15, 16])
@pytest.mark.parametrize('currency', ['SAR', 'USD'])
def test_native_dunning_payment_amount_helper_exposes_v15_historical_total_after_partial_collection(
        monkeypatch, upstream16, ledger_connection, major, currency):
    c, target, scope, events = status_context(monkeypatch, upstream16, ledger_connection, major, currency=currency)
    original = tuple(target[field] for field in MONEY)
    with display_queries(c, monkeypatch):
        set_saved_balance(c, scope, target, D(10))
        observed = scope['set_grand_total_and_outstanding_amount'](None, 'Dunning', currency, target)
    expected = target.grand_total if major == 15 else 10
    assert observed == (expected, expected)
    assert (expected > 10) is (major == 15)
    assert tuple(target[field] for field in MONEY) == original
    # This is an actual constructor-stage discrepancy, not proof that an
    # oversized Payment Entry would pass the later native submit validators.
