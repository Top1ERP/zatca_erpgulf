"""Full pinned native repost jobs with owned SQL and declared ORM/lock seams.

No installed worker/site, Redis, authority transport or tenant connection. Native
job status, per-voucher savepoint/commit/retry, GL/PLE deletion and replay execute
unchanged. File locks, scheduler, permissions and document metadata are services.
"""

from copy import deepcopy
from decimal import Decimal
from types import MethodType
from unittest.mock import Mock

import frappe
import pytest

from .test_receivable_writeoff_history_mariadb import (
    pytestmark, isolated_server, connections, ledger_connection, owned_report_dates,
    owned_snapshot_masters, owned_selector_headers, owned_history_columns,
    upstream16, setup_history, snapshot, source_vector, display_queries,
)
from .repost_native_fixture import load
from zatca_erpgulf.zatca_erpgulf import receivable_repost as service
from zatca_erpgulf.zatca_erpgulf import receivable_writeoff_history as history
from zatca_erpgulf.zatca_erpgulf import receivable_writeoff as writeoff
from zatca_erpgulf.zatca_erpgulf.template_vat_source import DeclaredVatError


@pytest.fixture(autouse=True)
def owned_repost_tables(owned_history_columns, ledger_connection):
    with ledger_connection.cursor() as cursor:
        for table in ('Advance Payment Ledger Entry', 'Repost Accounting Ledger', 'Repost Accounting Ledger Items'):
            cursor.execute('DROP TABLE IF EXISTS `tab'+table+'`')
        cursor.execute('CREATE TABLE `tabAdvance Payment Ledger Entry` (name varchar(140),voucher_type varchar(140),voucher_no varchar(140)) ENGINE=InnoDB')
        cursor.execute('CREATE TABLE `tabRepost Accounting Ledger` (name varchar(140) primary key,status varchar(30),error_log text) ENGINE=InnoDB')
        cursor.execute('CREATE TABLE `tabRepost Accounting Ledger Items` (name varchar(140) primary key,parent varchar(140),status varchar(30),traceback text) ENGINE=InnoDB')
    ledger_connection.commit()  # All fixture DDL precedes any voucher.


class RepostRecord(frappe._dict):
    pass


def setup_job(monkeypatch, c, connection, major, journal, *, delete=True):
    monkeypatch.setattr(frappe.local, 'flags', frappe._dict(in_test=True), raising=False)
    runtime = c.history_runtime
    native, scopes = load(major, runtime)
    monkeypatch.setattr(service, 'frappe', runtime)
    monkeypatch.setattr(service, '_major', lambda: major)
    monkeypatch.setattr(service, 'native', native)
    monkeypatch.setattr(service, '_', str)
    if major == 16:
        utils = scopes['accounts/utils.py']
        monkeypatch.setattr(service, 'native_utils', type('NativeUtils', (),
            {name: staticmethod(utils[name]) for name in ('_delete_accounting_ledger_entries', '_delete_adv_pl_entries')})())
    c.job_trace, c.job_documents = [], {(journal.doctype, journal.name): journal}
    journal.lock, journal.unlock = Mock(), Mock()
    item = RepostRecord(name='OWNED-REPOST-ROW', voucher_type=journal.doctype, voucher_no=journal.name,
        status='', traceback='')
    document = RepostRecord(name='OWNED-REPOST', doctype='Repost Accounting Ledger', docstatus=1,
        delete_cancelled_entries=delete, vouchers=[item], status='', error_log='',
        validate_for_closed_fiscal_year=Mock(), validate_for_deferred_accounting=Mock())
    if major == 16:
        document.validate_repost_preconditions = MethodType(getattr(native, 'RepostAccountingLedger.validate_repost_preconditions'), document)
    def update(table, name, values):
        assert set(values) <= {'status', 'traceback', 'error_log'}
        with connection.cursor() as cursor:
            cursor.execute('UPDATE `tab'+table+'` SET '+','.join('`'+field+'`=%s' for field in values)+' WHERE name=%s',
                [*values.values(), name])
    def commit():
        c.job_trace.append(('commit',))
        connection.commit()
    def rollback(save_point=None):
        c.job_trace.append(('rollback', save_point))
        if save_point is None: return connection.rollback()
        assert save_point == 'reposting'
        with connection.cursor() as cursor: cursor.execute('ROLLBACK TO SAVEPOINT reposting')
    def savepoint(save_point):
        assert save_point == 'reposting'
        c.job_trace.append(('savepoint', save_point))
        with connection.cursor() as cursor: cursor.execute('SAVEPOINT reposting')
    runtime.db.commit, runtime.db.rollback, runtime.db.savepoint = commit, rollback, savepoint
    def db_set_record(self, field, value=None, **options):
        values = field if isinstance(field, dict) else {field: value}
        self.update(values)
        table = 'Repost Accounting Ledger' if self is document else 'Repost Accounting Ledger Items'
        update(table, self.name, values)
        c.job_trace.append(('status', self.name, dict(values)))
        if options.get('commit'):
            commit()
            if values == {'status': 'In Progress'} and hasattr(c, 'after_status_commit'):
                c.after_status_commit()
    RepostRecord.db_set = db_set_record
    original_set = runtime.db.set_value
    def set_value(doctype, name, field, value=None):
        if doctype == 'Repost Accounting Ledger':
            values = field if isinstance(field, dict) else {field: value}
            return update(doctype, name, values)
        return original_set(doctype, name, field, value)
    runtime.db.set_value = set_value
    def delete_entries(doctype, filters=None, **options):
        assert doctype in ('GL Entry', 'Payment Ledger Entry', 'Advance Payment Ledger Entry')
        assert set(filters) == {'voucher_type', 'voucher_no'}
        c.job_trace.append(('delete', doctype))
        with connection.cursor() as cursor:
            cursor.execute('DELETE FROM `tab'+doctype+'` WHERE voucher_type=%s AND voucher_no=%s',
                [filters['voucher_type'], filters['voucher_no']])
    runtime.db.delete = delete_entries
    original_get = runtime.get_doc
    def get_doc(doctype, name=None, **options):
        if doctype == 'Repost Accounting Ledger': return document
        if isinstance(doctype, str) and (doctype, name) in c.job_documents:
            return c.job_documents[(doctype, name)]
        return original_get(doctype, name, **options)
    runtime.get_doc = get_doc
    runtime.publish_progress = Mock()
    runtime.get_traceback = Mock(return_value='OWNED ENGLISH TRACEBACK')
    with connection.cursor() as cursor:
        cursor.execute('INSERT INTO `tabRepost Accounting Ledger` VALUES (%s,%s,%s)', [document.name, '', ''])
        cursor.execute('INSERT INTO `tabRepost Accounting Ledger Items` VALUES (%s,%s,%s,%s)', [item.name, document.name, '', ''])
    c.repost, c.repost_item, c.repost_native = document, item, native
    return document


def run(c, major, *, commit=False):
    if major == 15: return service.run_v15(c.repost.name)
    return service.run_v16(c.repost.name, commit=commit)


def post_source(c, journal, monkeypatch, quantity=None):
    with display_queries(c, monkeypatch):
        journal.get_outstanding_invoices()
        entry = next(row for row in journal.accounts if row.reference_name == 'ADVANCE')
        counter = journal.accounts[-1]
        counter.account = 'WRITEOFF-EXPENSE'
        journal.accounts = [entry, counter]
        if quantity is not None: entry.credit_in_account_currency = quantity
        journal.get_balance()
        journal.set_exchange_rate(); journal.set_amounts_in_company_currency(); journal.set_total_debit_credit()
        journal.make_gl_entries()
    journal.docstatus = 1
    return Decimal(str(entry.credit))


@pytest.mark.parametrize('major', [15, 16])
@pytest.mark.parametrize('delete', [False, True])
@pytest.mark.parametrize('immutable', [False, True])
@pytest.mark.parametrize('currency,party,bridge', [('SAR', 'SAR', False), ('USD', 'USD', False), ('USD', 'USD', True)])
def test_full_native_job_preserves_saved_money_and_native_transaction_ownership(
        monkeypatch, upstream16, ledger_connection, major, delete, immutable, currency, party, bridge):
    c, invoice, journal = setup_history(monkeypatch, upstream16, ledger_connection, major,
        immutable=immutable, currency=currency, party=party, bridge=bridge, collected=50)
    with display_queries(c, monkeypatch): journal.make_gl_entries()
    journal.docstatus = 1
    expected = history._groups(history._stored(journal))
    originals = [row for row in snapshot(c, 'GL Entry') if row.voucher_no != journal.name]
    original_ple = [row for row in snapshot(c, 'Payment Ledger Entry') if row.voucher_no != journal.name]
    document = setup_job(monkeypatch, c, ledger_connection, major, journal, delete=delete)
    monkeypatch.setattr(writeoff, '_recorded_debts', Mock(side_effect=AssertionError('current debt used during history job')))
    before = len(c.sql_trace)
    with display_queries(c, monkeypatch): run(c, major)
    assert history._groups(history._stored(journal)) == expected
    assert source_vector(c) == (0, 0)
    assert not history._frames()
    assert [row for row in snapshot(c, 'GL Entry') if row.voucher_no != journal.name] == originals
    assert [row for row in snapshot(c, 'Payment Ledger Entry') if row.voucher_no != journal.name] == original_ple
    assert not any(event[0] == 'commit' for event in c.job_trace)
    if delete:
        assert any('for update' in sql.lower() for sql, *rest in c.sql_trace[before:])
    if major == 16:
        assert document.status == 'Completed' and c.repost_item.status == 'Reposted'
        journal.lock.assert_called_once(); journal.unlock.assert_called_once()
        document.validate_for_closed_fiscal_year.assert_called_once()
        document.validate_for_deferred_accounting.assert_called_once()
        assert ('savepoint', 'reposting') in c.job_trace


@pytest.mark.parametrize('immutable', [False, True])
def test_native16_failed_post_rolls_back_deleted_gl_ple_then_retry_reposts_and_skips_success(
        monkeypatch, upstream16, ledger_connection, immutable):
    c, invoice, journal = setup_history(monkeypatch, upstream16, ledger_connection, 16,
        immutable=immutable, currency='USD', party='USD')
    with display_queries(c, monkeypatch): journal.make_gl_entries()
    journal.docstatus = 1
    expected = history._groups(history._stored(journal))
    before = [snapshot(c, table) for table in ('GL Entry', 'Payment Ledger Entry', 'Sales Invoice')]
    setup_job(monkeypatch, c, ledger_connection, 16, journal)
    original_policy = c.history_core['check_freezing_date']
    c.history_core['check_freezing_date'] = Mock(side_effect=PermissionError('OWNED POSTING DENIAL'))
    with display_queries(c, monkeypatch): run(c, 16)
    assert c.repost.status == c.repost_item.status == 'Failed'
    assert c.repost_item.traceback == 'OWNED ENGLISH TRACEBACK'
    assert ('rollback', 'reposting') in c.job_trace
    assert [snapshot(c, table) for table in ('GL Entry', 'Payment Ledger Entry', 'Sales Invoice')] == before
    assert not history._frames()
    c.history_core['check_freezing_date'] = original_policy
    with display_queries(c, monkeypatch): run(c, 16)
    assert c.repost.status == 'Completed' and c.repost_item.status == 'Reposted'
    assert history._groups(history._stored(journal)) == expected
    count = len(c.sql_trace)
    with display_queries(c, monkeypatch): run(c, 16)
    assert not any('tabGL Entry' in sql for sql, *rest in c.sql_trace[count:])
    assert journal.lock.call_count == journal.unlock.call_count == 2


@pytest.mark.parametrize('major', [15, 16])
def test_missing_history_fails_before_deletion_and_cannot_mark_the_voucher_reposted(
        monkeypatch, upstream16, ledger_connection, major):
    c, invoice, journal = setup_history(monkeypatch, upstream16, ledger_connection, major)
    journal.docstatus = 1  # No posted write-off GL exists.
    setup_job(monkeypatch, c, ledger_connection, major, journal)
    before = [snapshot(c, table) for table in ('GL Entry', 'Payment Ledger Entry', 'Sales Invoice')]
    if major == 15:
        with pytest.raises(DeclaredVatError): run(c, major)
    else:
        with display_queries(c, monkeypatch): run(c, major)
        assert c.repost_item.status == 'Failed'
    assert [snapshot(c, table) for table in ('GL Entry', 'Payment Ledger Entry', 'Sales Invoice')] == before
    assert not history._frames()


@pytest.mark.parametrize('isolation', ['REPEATABLE READ', 'READ COMMITTED'])
def test_native16_captures_after_status_commit_from_actual_current_gl_before_deleting(
        monkeypatch, upstream16, ledger_connection, connections, isolation):
    c, invoice, journal = setup_history(monkeypatch, upstream16, ledger_connection, 16,
        currency='USD', party='USD', collected=0)
    assert post_source(c, journal, monkeypatch) == Decimal('359.19')
    setup_job(monkeypatch, c, ledger_connection, 16, journal)
    other = connections(isolation, autocommit=False)
    with ledger_connection.cursor() as cursor:
        cursor.execute('SET SESSION TRANSACTION ISOLATION LEVEL '+isolation)
    changed = []
    def after_status_commit():
        # A committed historical transaction-unit migration between the native
        # document-lock stage and deletion. The Company/account/PLE amounts are
        # unchanged;115 USD and359.19 SAR still describe the same saved money.
        with other.cursor() as cursor:
            cursor.execute('UPDATE `tabGL Entry` SET transaction_currency=%s,transaction_exchange_rate=%s,debit_in_transaction_currency=CASE WHEN debit>0 THEN 115 ELSE 0 END,credit_in_transaction_currency=CASE WHEN credit>0 THEN 115 ELSE 0 END WHERE voucher_type=%s AND voucher_no=%s',
                ['USD', Decimal('3.123391304'), journal.doctype, journal.name])
        other.commit()
        changed.append(True)
    c.after_status_commit = after_status_commit
    with display_queries(c, monkeypatch): run(c, 16, commit=True)
    assert changed == [True] and c.repost_item.status == 'Reposted'
    actual = history._groups(history._stored(journal))
    assert all(currency == 'USD' and rate == Decimal('3.123391304') for values, currency, rate in actual.values())
    assert sum(abs(values[2]) for values, currency, rate in actual.values()) == 230
    assert source_vector(c) == (0, 0) and not history._frames()


@pytest.mark.parametrize('major', [15, 16])
@pytest.mark.parametrize('immutable', [False, True])
def test_delete_repost_of_an_earlier_partial_keeps_its_cent_after_the_tail(
        monkeypatch, upstream16, ledger_connection, major, immutable):
    c, invoice, journal = setup_history(monkeypatch, upstream16, ledger_connection, major,
        immutable=immutable, currency='USD', party='USD', collected=0)
    assert post_source(c, journal, monkeypatch, 57.5) == Decimal('179.59')
    state = deepcopy(dict(journal))
    expected = history._groups(history._stored(journal))
    journal.docstatus, journal.name = 0, 'TAIL-WRITEOFF'
    assert post_source(c, journal, monkeypatch) == Decimal('179.60')
    journal.clear(); journal.update(state)
    setup_job(monkeypatch, c, ledger_connection, major, journal)
    monkeypatch.setattr(writeoff, '_recorded_debts', Mock(side_effect=AssertionError('current debt used during historical partial')))
    with display_queries(c, monkeypatch): run(c, major)
    assert history._groups(history._stored(journal)) == expected
    assert source_vector(c) == (0, 0)
    assert not history._frames()


@pytest.mark.parametrize('immutable', [False, True])
def test_native15_deletion_failure_keeps_caller_rollback_and_clears_its_frame(
        monkeypatch, upstream16, ledger_connection, immutable):
    c, invoice, journal = setup_history(monkeypatch, upstream16, ledger_connection, 15,
        immutable=immutable, currency='USD', party='USD')
    with display_queries(c, monkeypatch): journal.make_gl_entries()
    journal.docstatus = 1
    setup_job(monkeypatch, c, ledger_connection, 15, journal)
    before = [snapshot(c, table) for table in ('GL Entry', 'Payment Ledger Entry', 'Sales Invoice')]
    c.history_core['check_freezing_date'] = Mock(side_effect=PermissionError('OWNED POSTING DENIAL'))
    with ledger_connection.cursor() as cursor: cursor.execute('SAVEPOINT caller_repost')
    with display_queries(c, monkeypatch), pytest.raises(PermissionError): run(c, 15)
    assert snapshot(c, 'GL Entry') != before[0] and not history._frames()
    assert not any(event[0] in ('commit', 'rollback') for event in c.job_trace)
    with ledger_connection.cursor() as cursor: cursor.execute('ROLLBACK TO SAVEPOINT caller_repost')
    assert [snapshot(c, table) for table in ('GL Entry', 'Payment Ledger Entry', 'Sales Invoice')] == before


def test_native16_partial_job_commits_success_rolls_back_failure_and_retries_only_the_failure(
        monkeypatch, upstream16, ledger_connection, connections):
    c, invoice, first = setup_history(monkeypatch, upstream16, ledger_connection, 16,
        currency='USD', party='USD', collected=0)
    assert post_source(c, first, monkeypatch, 57.5) == Decimal('179.59')
    first_state = deepcopy(dict(first))
    first.docstatus, first.name = 0, 'TAIL-WRITEOFF'
    assert post_source(c, first, monkeypatch) == Decimal('179.60')
    second = type(first)(deepcopy(dict(first)))
    second.get_gl_dict = lambda values, item=None: frappe._dict(company=second.company,
        voucher_type=second.doctype, voucher_no=second.name, posting_date=second.posting_date, **values)
    first.clear(); first.update(first_state)
    setup_job(monkeypatch, c, ledger_connection, 16, first)
    second.lock, second.unlock = Mock(), Mock()
    c.job_documents[(second.doctype, second.name)] = second
    item = RepostRecord(name='OWNED-REPOST-ROW-2', voucher_type=second.doctype, voucher_no=second.name,
        status='', traceback='')
    c.repost.vouchers.append(item)
    with ledger_connection.cursor() as cursor:
        cursor.execute('INSERT INTO `tabRepost Accounting Ledger Items` VALUES (%s,%s,%s,%s)',
            [item.name, c.repost.name, '', ''])
    second_before = history._stored(second)
    native_entry = c.history_core['make_entry']
    def selected_denial(row, *args, **kw):
        if row.voucher_no == second.name: raise PermissionError('OWNED SECOND VOUCHER DENIAL')
        return native_entry(row, *args, **kw)
    c.history_core['make_entry'] = selected_denial
    with display_queries(c, monkeypatch): run(c, 16, commit=True)
    assert c.repost.status == 'Partially Reposted'
    assert c.repost_item.status == 'Reposted' and item.status == 'Failed'
    assert history._stored(second) == second_before
    assert not history._frames() and source_vector(c) == (0, 0)
    other = connections(autocommit=True)
    with other.cursor() as cursor:
        cursor.execute('SELECT status FROM `tabRepost Accounting Ledger` WHERE name=%s', [c.repost.name])
        assert cursor.fetchone() == ('Partially Reposted',)
    first_after = history._stored(first)
    c.history_core['make_entry'] = native_entry
    with display_queries(c, monkeypatch): run(c, 16, commit=True)
    assert c.repost.status == 'Completed' and item.status == 'Reposted'
    assert history._stored(first) == first_after
    assert first.lock.call_count == first.unlock.call_count == 1
    assert second.lock.call_count == second.unlock.call_count == 2
    assert source_vector(c) == (0, 0) and not history._frames()
