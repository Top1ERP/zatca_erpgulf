"""Pinned native cancellation/repost monetary bodies on owned Unix SQL only.

ORM insertion, master policy and UI job scheduling are declared seams. Native
GL processing, six-amount reversal, PLE cancellation/outstanding update and
preview/voucher replay bodies are unmodified. ERP16 is source-only evidence.
"""

import ast
import copy
from decimal import Decimal
import hashlib
import json
from pathlib import Path
from types import MethodType
from unittest.mock import Mock

import frappe
import pytest

from .test_receivable_writeoff_mariadb import (
    pytestmark, isolated_server, connections, ledger_connection, owned_report_dates,
    owned_snapshot_masters, owned_selector_headers, upstream16, context,
    owned_counter_account, source_vector,
)
from .test_advance_financial_pipeline import ROOTS
from .test_advance_ledger_release_mariadb import GL
from .advance_receivable_native_fixture import display_queries
from zatca_erpgulf.zatca_erpgulf import receivable_writeoff as writeoff
from zatca_erpgulf.zatca_erpgulf import receivable_writeoff_history as history
from zatca_erpgulf.zatca_erpgulf.template_vat_source import DeclaredVatError


@pytest.fixture(autouse=True)
def owned_history_columns(owned_selector_headers, ledger_connection):
    with ledger_connection.cursor() as cursor:
        cursor.execute('ALTER TABLE `tabGL Entry` ADD COLUMN transaction_exchange_rate decimal(21,9), ADD COLUMN modified datetime, ADD COLUMN modified_by varchar(140), ADD COLUMN remarks text')
        cursor.execute('ALTER TABLE `tabPayment Ledger Entry` ADD COLUMN modified datetime, ADD COLUMN modified_by varchar(140)')
        cursor.execute('DROP TABLE IF EXISTS `tabAccounting Dimension`')
        cursor.execute('CREATE TABLE `tabAccounting Dimension` (name varchar(140),fieldname varchar(140),disabled int) ENGINE=InnoDB')
    ledger_connection.commit()  # DDL precedes all fixture vouchers.


def load_native(major, runtime, c):
    record = json.loads((Path(__file__).with_name('fixtures')/'receivable_writeoff_history_native_oracle.json').read_text())[str(major)]
    functions, scopes = {}, {}
    for relative, item in record['files'].items():
        assert hashlib.sha256((ROOTS[major]/relative).read_bytes()).hexdigest() == item['sha256']
        scope = c.methods if relative == 'accounts/utils.py' else dict(c.methods)
        scope.update(frappe=runtime, qb=runtime.qb, copy=copy, _=str)
        scopes[relative] = scope
        for qualified, excerpt in item['excerpts'].items():
            source = excerpt['source']
            assert hashlib.sha256(source.encode()).hexdigest() == excerpt['sha256']
            node = ast.parse(source).body[0]; node.decorator_list = []
            exec(compile(ast.fix_missing_locations(ast.Module(body=[node], type_ignores=[])),
                'pinned-history/'+relative+'/'+qualified, 'exec'), scope)
            functions[qualified] = scope[node.name]
    return functions, scopes


def setup_history(monkeypatch, upstream16, connection, major, *, immutable=False, **options):
    c, invoice, namespace, parent, journal = context(monkeypatch, upstream16, connection, major, **options)
    runtime = namespace['frappe']
    runtime.flags = c.runtime.flags = frappe._dict()
    runtime.form_dict = c.runtime.form_dict = frappe._dict()
    runtime.session = c.runtime.session = frappe._dict(user='OWNED-TEST')
    runtime._dict = frappe._dict
    runtime.db.db_type = 'mariadb'
    original_meta = runtime.get_meta
    def get_meta(doctype):
        metadata = original_meta(doctype)
        if doctype == 'GL Entry':
            def valid_columns():
                custom = runtime.db.sql('SELECT fieldname FROM `tabAccounting Dimension`', ())
                return [*(field for field in GL if field != 'region'), 'posting_date', 'due_date',
                    'transaction_exchange_rate', 'modified', 'modified_by', 'remarks', *(row[0] for row in custom)]
            metadata.get_valid_columns = valid_columns
        return metadata
    runtime.get_meta = get_meta
    runtime.db.get_single_value = runtime.get_single_value = lambda *args: False
    for module in (history,):
        monkeypatch.setattr(module, 'frappe', runtime)
        monkeypatch.setattr(module, '_', str)
    functions, scopes = load_native(major, runtime, c)
    core = scopes['accounts/general_ledger.py']
    # Native monetary processing comes from the already pinned shared GL
    # closure. These explicit settings mean no dimensions/allocations, not a
    # replacement amount implementation.
    core.update(is_immutable_ledger_enabled=lambda: immutable,
        make_acc_dimensions_offsetting_entry=Mock(), validate_disabled_accounts=Mock(),
        validate_accounting_period=Mock(), check_freezing_date=Mock(), validate_against_pcv=Mock(),
        validate_cwip_accounts=Mock(), get_dimension_filter_map=lambda: {},
        validate_allowed_dimensions=Mock(), validate_expense_against_budget=Mock(),
        BudgetValidation=Mock(),
        now=lambda: '2026-12-29 12:00:00', getdate=lambda: '2026-12-29',
        create_payment_ledger_entry=c.ple_create)
    c.methods.update(get_cost_center_allocation_data=lambda *args: [],
        is_immutable_ledger_enabled=lambda: immutable, now=lambda: '2026-12-29 12:00:00',
        getdate=lambda: '2026-12-29')
    cached = runtime.get_cached_value
    runtime.get_cached_value = c.runtime.get_cached_value = lambda dt, name, fields, **kw: (
        ['ROUND', 'SAR'] if dt == 'Company' and fields == ['round_off_account', 'default_currency'] else
        'SAR' if dt == 'Company' and fields == 'default_currency' else
        cached(dt, name, fields, **kw))
    count = [0]
    def new_doc(doctype):
        assert doctype == 'GL Entry'
        row = frappe._dict(is_cancelled=0, flags=frappe._dict())
        def submit():
            count[0] += 1
            row.name = 'HISTORY-GL-'+str(count[0])
            c.methods['validate_currency'](row)
            with connection.cursor() as cursor:
                cursor.execute('SHOW COLUMNS FROM `tabGL Entry`')
                fields = [item[0] for item in cursor.fetchall()]
                cursor.execute('INSERT INTO `tabGL Entry` ('+','.join('`'+field+'`' for field in fields)+') VALUES ('+
                    ','.join(['%s']*len(fields))+')', [row.get(field) for field in fields])
        row.submit = submit
        return row
    runtime.new_doc = new_doc
    monkeypatch.setattr(history.ledger, 'make_gl_entries', core['make_gl_entries'])
    monkeypatch.setattr(history.ledger, 'make_reverse_gl_entries', core['make_reverse_gl_entries'])
    monkeypatch.setattr(history, 'cancel_exchange_gain_loss_journal', Mock())
    parent.make_gl_entries = functions['JournalEntry.make_gl_entries']
    owned_counter_account(c, connection)
    c.history_functions, c.history_core, c.history_runtime = functions, core, runtime
    with display_queries(c, monkeypatch):
        journal.get_outstanding_invoices()
        journal.accounts[-1].account = 'WRITEOFF-EXPENSE'
        journal.set_exchange_rate()
        journal.set_amounts_in_company_currency()
        journal.set_total_debit_credit()
    return c, invoice, journal


def snapshot(c, table):
    return c.runtime.db.sql('SELECT * FROM `tab'+table+'` ORDER BY name', (), as_dict=True)


def repost(c, journal, major):
    runtime, functions = c.history_runtime, c.history_functions
    runtime.flags.through_repost_accounting_ledger = True
    if major == 16:
        return functions['_repost_vouchers'](journal, False)
    repost_doc = frappe._dict(docstatus=1, vouchers=[frappe._dict(voucher_type='Journal Entry', voucher_no=journal.name)],
        delete_cancelled_entries=False, validate_for_deferred_accounting=Mock())
    original = runtime.get_doc
    def get_doc(dt, name=None, **kw):
        if dt == 'Repost Accounting Ledger': return repost_doc
        if dt == journal.doctype and name == journal.name: return journal
        return original(dt, name, **kw)
    runtime.get_doc = get_doc
    try: return functions['start_repost']('OWNED-REPOST')
    finally: runtime.get_doc = original


@pytest.mark.parametrize('major', [15, 16])
@pytest.mark.parametrize('immutable', [False, True])
@pytest.mark.parametrize('currency,party,bridge', [('SAR', 'SAR', False), ('USD', 'USD', False), ('USD', 'USD', True)])
def test_cancel_reverses_saved_six_amounts_and_reopens_actual_debt(
        monkeypatch, upstream16, ledger_connection, major, immutable, currency, party, bridge):
    c, invoice, journal = setup_history(monkeypatch, upstream16, ledger_connection, major,
        immutable=immutable, currency=currency, party=party, bridge=bridge, collected=50)
    original_gl = snapshot(c, 'GL Entry')
    before = source_vector(c)
    with display_queries(c, monkeypatch): journal.make_gl_entries()
    journal.docstatus = 1
    saved = history._stored(journal)
    assert saved and source_vector(c) == (0, 0)
    # Current debt is now zero. Neither rate lookup nor live debt projection
    # may be used for cancellation of the already recorded write-off.
    monkeypatch.setattr(writeoff, '_recorded_debts', Mock(side_effect=AssertionError('current debt used for cancellation')))
    journal.accounts[0].exchange_rate = 9  # Stored GL remains the authority.
    journal.docstatus = 2
    journal.make_gl_entries(cancel=1)
    assert source_vector(c) == before
    all_gl = snapshot(c, 'GL Entry')
    assert [row for row in all_gl if row.voucher_no != journal.name] == original_gl
    actual = [row for row in all_gl if row.voucher_no == journal.name]
    reverse = [row for row in actual if row.name not in {old.name for old in saved}]
    assert len(reverse) == len(saved)
    for old, new in zip(sorted(saved, key=lambda x:x.name), sorted(reverse, key=lambda x:x.name)):
        for debit, credit in history.PAIRS:
            assert new[debit] == old[credit] and new[credit] == old[debit]
        assert new.transaction_currency == old.transaction_currency
        assert new.transaction_exchange_rate == old.transaction_exchange_rate
        assert new.is_cancelled == (0 if immutable else 1)
    if immutable:
        assert all(row.posting_date.isoformat() == '2026-12-29' for row in reverse)
    assert not history._groups(history._stored(journal))
    assert not history._frames()


@pytest.mark.parametrize('major', [15, 16])
@pytest.mark.parametrize('immutable', [False, True])
@pytest.mark.parametrize('currency,party', [('SAR', 'SAR'), ('USD', 'USD'), ('USD', 'SAR')])
def test_native_nondeleting_repost_preserves_stored_vectors_and_ple_without_current_debt(
        monkeypatch, upstream16, ledger_connection, major, immutable, currency, party):
    c, invoice, journal = setup_history(monkeypatch, upstream16, ledger_connection, major,
        immutable=immutable, currency=currency, party=party, collected=50)
    with display_queries(c, monkeypatch): journal.make_gl_entries()
    journal.docstatus = 1
    expected = history._groups(history._stored(journal))
    original_gl = [row for row in snapshot(c, 'GL Entry') if row.voucher_no != journal.name]
    monkeypatch.setattr(writeoff, '_recorded_debts', Mock(side_effect=AssertionError('current debt used for repost')))
    for _ in range(2):
        with display_queries(c, monkeypatch): repost(c, journal, major)
        assert history._groups(history._stored(journal)) == expected
    assert source_vector(c) == (0, 0)
    assert not history._frames()
    assert [row for row in snapshot(c, 'GL Entry') if row.voucher_no != journal.name] == original_gl
    assert all(row.outstanding_amount == 0 for row in snapshot(c, 'Sales Invoice'))


@pytest.mark.parametrize('major', [15, 16])
def test_native_preview_reads_history_without_locks_or_writes(monkeypatch, upstream16, ledger_connection, major):
    c, invoice, journal = setup_history(monkeypatch, upstream16, ledger_connection, major, currency='USD', party='USD')
    with display_queries(c, monkeypatch): journal.make_gl_entries()
    journal.docstatus = 1
    before = [snapshot(c, table) for table in ('GL Entry', 'Payment Ledger Entry', 'Sales Invoice')]
    old_getter = c.history_runtime.get_doc
    c.history_runtime.get_doc = lambda *args: journal
    preview = RepostPreview(vouchers=[frappe._dict(voucher_type=journal.doctype, voucher_no=journal.name)])
    preview.get_existing_ledger_entries = MethodType(c.history_functions['RepostAccountingLedger.get_existing_ledger_entries'], preview)
    start = len(c.sql_trace)
    try:
        with display_queries(c, monkeypatch): c.history_functions['RepostAccountingLedger.generate_preview_data'](preview)
    finally: c.history_runtime.get_doc = old_getter
    assert len(preview.gl_entries) >= 4
    assert not any('for update' in sql.lower() for sql, *rest in c.sql_trace[start:])
    assert [snapshot(c, table) for table in ('GL Entry', 'Payment Ledger Entry', 'Sales Invoice')] == before
    assert not history._frames()


class RepostPreview(frappe._dict):
    pass


@pytest.mark.parametrize('major', [15, 16])
@pytest.mark.parametrize('immutable', [False, True])
@pytest.mark.parametrize('operation', ['cancel', 'repost'])
def test_earlier_partial_keeps_its_own_cent_after_the_tail_closes_current_debt(
        monkeypatch, upstream16, ledger_connection, major, immutable, operation):
    c, invoice, journal = setup_history(monkeypatch, upstream16, ledger_connection, major,
        immutable=immutable, currency='USD', party='USD', collected=0)
    original_gl = snapshot(c, 'GL Entry')
    def select_source(quantity=None):
        with display_queries(c, monkeypatch):
            journal.get_outstanding_invoices()
            entry = next(row for row in journal.accounts if row.reference_name == 'ADVANCE')
            counter = journal.accounts[-1]
            counter.account = 'WRITEOFF-EXPENSE'
            journal.accounts = [entry, counter]
            if quantity is not None: entry.credit_in_account_currency = quantity
            journal.get_balance()
            journal.set_exchange_rate()
            journal.set_amounts_in_company_currency()
            journal.set_total_debit_credit()
            journal.make_gl_entries()
        journal.docstatus = 1
        return Decimal(str(entry.credit))
    assert select_source(57.5) == Decimal('179.59')
    saved = copy.deepcopy(dict(journal))
    expected = history._groups(history._stored(journal))
    journal.docstatus, journal.name = 0, 'TAIL-WRITEOFF'
    assert select_source() == Decimal('179.60')
    assert source_vector(c) == (0, 0)
    journal.clear(); journal.update(saved)
    monkeypatch.setattr(writeoff, '_recorded_debts', Mock(side_effect=AssertionError('current debt used for history')))
    if operation == 'cancel':
        journal.docstatus = 2
        journal.make_gl_entries(cancel=1)
        assert source_vector(c) == (Decimal('179.59'), Decimal('57.5'))
    else:
        with display_queries(c, monkeypatch): repost(c, journal, major)
        assert history._groups(history._stored(journal)) == expected
        assert source_vector(c) == (0, 0)
    assert [row for row in snapshot(c, 'GL Entry') if row.voucher_type != 'Journal Entry'] == original_gl


@pytest.mark.parametrize('major', [15, 16])
@pytest.mark.parametrize('immutable', [False, True])
def test_native_policy_failure_is_rolled_back_by_the_caller_after_ple_cancellation(
        monkeypatch, upstream16, ledger_connection, major, immutable):
    c, invoice, journal = setup_history(monkeypatch, upstream16, ledger_connection, major,
        immutable=immutable, currency='USD', party='USD')
    with display_queries(c, monkeypatch): journal.make_gl_entries()
    journal.docstatus = 2
    stored_date = history._stored(journal)[0].posting_date
    before = [snapshot(c, table) for table in ('GL Entry', 'Payment Ledger Entry', 'Sales Invoice')]
    c.history_core['check_freezing_date'] = Mock(side_effect=PermissionError('OWNED FROZEN PERIOD'))
    with ledger_connection.cursor() as cursor: cursor.execute('SAVEPOINT history_cancel')
    with pytest.raises(PermissionError, match='OWNED FROZEN PERIOD'): journal.make_gl_entries(cancel=1)
    expected_date = '2026-12-29' if major == 16 and immutable else stored_date
    expected_args = (expected_date, journal.company, 0) if major == 16 else (expected_date, 0)
    c.history_core['check_freezing_date'].assert_called_once_with(*expected_args)
    # Native PLE reversal precedes the freeze check. The wrapper must leave
    # transaction ownership to the normal request/job, including rollback.
    assert snapshot(c, 'Payment Ledger Entry') != before[1]
    with ledger_connection.cursor() as cursor: cursor.execute('ROLLBACK TO SAVEPOINT history_cancel')
    assert [snapshot(c, table) for table in ('GL Entry', 'Payment Ledger Entry', 'Sales Invoice')] == before


@pytest.mark.parametrize('major', [15, 16])
def test_company_mismatch_is_rejected_before_native_reversal(monkeypatch, upstream16, ledger_connection, major):
    c, invoice, journal = setup_history(monkeypatch, upstream16, ledger_connection, major)
    with display_queries(c, monkeypatch): journal.make_gl_entries()
    journal.docstatus, journal.company = 2, 'OTHER-COMPANY'
    before = [snapshot(c, table) for table in ('GL Entry', 'Payment Ledger Entry', 'Sales Invoice')]
    with pytest.raises(DeclaredVatError) as caught: journal.make_gl_entries(cancel=1)
    assert caught.value.canonical.endswith('receivable_writeoff_history_company')
    assert [snapshot(c, table) for table in ('GL Entry', 'Payment Ledger Entry', 'Sales Invoice')] == before
    history.cancel_exchange_gain_loss_journal.assert_not_called()


@pytest.mark.parametrize('major', [15, 16])
def test_altered_native_materialization_is_rejected_and_caller_can_restore_every_ledger(
        monkeypatch, upstream16, ledger_connection, major):
    c, invoice, journal = setup_history(monkeypatch, upstream16, ledger_connection, major,
        currency='USD', party='USD')
    with display_queries(c, monkeypatch): journal.make_gl_entries()
    journal.docstatus = 1
    before = [snapshot(c, table) for table in ('GL Entry', 'Payment Ledger Entry', 'Sales Invoice')]
    native_new_doc = c.history_runtime.new_doc
    def altered_new_doc(doctype):
        row = native_new_doc(doctype)
        submit = row.submit
        def altered_submit():
            if not row.get('remarks') and row.get('credit'):
                row.credit_in_transaction_currency += .01
            submit()
        row.submit = altered_submit
        return row
    c.history_runtime.new_doc = altered_new_doc
    with ledger_connection.cursor() as cursor: cursor.execute('SAVEPOINT history_materialization')
    with display_queries(c, monkeypatch), pytest.raises(DeclaredVatError) as caught: repost(c, journal, major)
    assert caught.value.canonical.endswith('receivable_writeoff_repost_materialization')
    assert history._frames()  # A failed replay is never marked consumed.
    assert snapshot(c, 'GL Entry') != before[0]
    with ledger_connection.cursor() as cursor: cursor.execute('ROLLBACK TO SAVEPOINT history_materialization')
    assert [snapshot(c, table) for table in ('GL Entry', 'Payment Ledger Entry', 'Sales Invoice')] == before


@pytest.mark.parametrize('major', [15, 16])
def test_missing_deleted_history_cannot_be_rebuilt_from_zero_current_debt(
        monkeypatch, upstream16, ledger_connection, major):
    c, invoice, journal = setup_history(monkeypatch, upstream16, ledger_connection, major,
        currency='USD', party='USD')
    with display_queries(c, monkeypatch): journal.make_gl_entries()
    journal.docstatus = 1
    before = [snapshot(c, table) for table in ('GL Entry', 'Payment Ledger Entry', 'Sales Invoice')]
    with ledger_connection.cursor() as cursor:
        cursor.execute('SAVEPOINT history_delete')
        cursor.execute('DELETE FROM `tabGL Entry` WHERE voucher_no=%s', [journal.name])
        cursor.execute('DELETE FROM `tabPayment Ledger Entry` WHERE voucher_no=%s', [journal.name])
    c.history_runtime.flags.through_repost_accounting_ledger = True
    with pytest.raises(DeclaredVatError) as caught: journal.make_gl_entries()
    assert caught.value.canonical.endswith('receivable_writeoff_repost_missing_history')
    with ledger_connection.cursor() as cursor: cursor.execute('ROLLBACK TO SAVEPOINT history_delete')
    assert [snapshot(c, table) for table in ('GL Entry', 'Payment Ledger Entry', 'Sales Invoice')] == before
