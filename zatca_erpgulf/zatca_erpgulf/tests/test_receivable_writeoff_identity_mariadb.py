"""Pre-destructive identity/uncached-master admission on owned Unix SQL only."""

from copy import deepcopy
from decimal import Decimal as D
from types import SimpleNamespace

import frappe
import pymysql
import pytest

from .test_receivable_repost_mariadb import (
    pytestmark, isolated_server, connections, ledger_connection, owned_report_dates,
    owned_snapshot_masters, owned_selector_headers, owned_history_columns,
    owned_repost_tables, upstream16, setup_history, setup_job, run, snapshot, source_vector, display_queries,
)
from zatca_erpgulf.zatca_erpgulf import receivable_writeoff_history as history
from zatca_erpgulf.zatca_erpgulf import receivable_writeoff_admission as admission
from zatca_erpgulf.zatca_erpgulf.template_vat_source import DeclaredVatError
from zatca_erpgulf.ksa_compliance.advance_ledger_budget import AdvanceLedgerBudgetError


@pytest.mark.parametrize('major', [15, 16])
@pytest.mark.parametrize('delete', [False, True])
@pytest.mark.parametrize('field,value', [('account', 'OTHER'), ('reference_name', 'OTHER'),
    ('party', 'OTHER'), ('account_currency', 'EUR'), ('finance_book', 'OTHER'), ('credit', 1)])
def test_protected_identity_or_amount_change_is_rejected_before_gl_ple_reversal_or_deletion(
        monkeypatch, upstream16, ledger_connection, major, delete, field, value):
    c, invoice, journal = setup_history(monkeypatch, upstream16, ledger_connection, major,
        currency='USD', party='USD')
    with display_queries(c, monkeypatch): journal.make_gl_entries()
    journal.docstatus = 1
    if field == 'finance_book': journal.finance_book = value
    else: journal.accounts[0][field] = value
    header = journal.transaction_currency, journal.transaction_exchange_rate
    before = [snapshot(c, table) for table in ('GL Entry', 'Payment Ledger Entry', 'Sales Invoice')]
    setup_job(monkeypatch, c, ledger_connection, major, journal, delete=delete)
    start = len(c.sql_trace)
    if major == 15:
        with display_queries(c, monkeypatch), pytest.raises(DeclaredVatError): run(c, major)
    else:
        with display_queries(c, monkeypatch): run(c, major)
        assert c.repost_item.status == 'Failed'
    assert [snapshot(c, table) for table in ('GL Entry', 'Payment Ledger Entry', 'Sales Invoice')] == before
    statements = [sql.lower().lstrip() for sql, *rest in c.sql_trace[start:]]
    assert not any(sql.startswith(('insert', 'update', 'delete')) and
        any(table in sql for table in ('tabgl entry', 'tabpayment ledger entry', 'tabsales invoice')) for sql in statements)
    assert not any(event[0] == 'delete' for event in c.job_trace)
    assert (journal.transaction_currency, journal.transaction_exchange_rate) == header
    assert not history._frames()


@pytest.mark.parametrize('major', [15, 16])
@pytest.mark.parametrize('fault', ['currency', 'company', 'company-currency', 'missing'])
def test_uncached_master_change_cannot_be_authorized_by_old_native_cached_values(
        monkeypatch, upstream16, ledger_connection, major, fault):
    c, invoice, journal = setup_history(monkeypatch, upstream16, ledger_connection, major,
        currency='USD', party='USD')
    with display_queries(c, monkeypatch): journal.make_gl_entries()
    journal.docstatus = 1
    account = journal.accounts[0].account
    with ledger_connection.cursor() as cursor:
        if fault == 'currency': cursor.execute('UPDATE `tabAccount` SET account_currency=%s WHERE name=%s', ['EUR', account])
        elif fault == 'company':
            cursor.execute('INSERT INTO `tabCompany` VALUES (%s,%s)', ['OTHER', 'SAR'])
            cursor.execute('UPDATE `tabAccount` SET company=%s WHERE name=%s', ['OTHER', account])
        elif fault == 'company-currency': cursor.execute('UPDATE `tabCompany` SET default_currency=%s WHERE name=%s', ['EUR', journal.company])
        else: cursor.execute('DELETE FROM `tabAccount` WHERE name=%s', [account])
    before = [snapshot(c, table) for table in ('GL Entry', 'Payment Ledger Entry', 'Sales Invoice')]
    setup_job(monkeypatch, c, ledger_connection, major, journal)
    if major == 15:
        with display_queries(c, monkeypatch), pytest.raises(DeclaredVatError): run(c, major)
    else:
        with display_queries(c, monkeypatch): run(c, major)
        assert c.repost_item.status == 'Failed'
    assert [snapshot(c, table) for table in ('GL Entry', 'Payment Ledger Entry', 'Sales Invoice')] == before
    assert not any(event[0] == 'delete' for event in c.job_trace)


def other_runtime(c, connection):
    def sql(statement, parameters, *, as_dict=False):
        with connection.cursor() as cursor:
            cursor.execute(statement, parameters)
            values = cursor.fetchall()
            if not as_dict: return values
            names = [item[0] for item in cursor.description]
            return [frappe._dict(zip(names, row)) for row in values]
    return SimpleNamespace(qb=c.history_runtime.qb, db=SimpleNamespace(sql=sql, db_type='mariadb'))


@pytest.mark.parametrize('isolation', ['REPEATABLE READ', 'READ COMMITTED'])
def test_shared_master_locks_allow_readers_block_edits_and_reject_a_later_commit(
        monkeypatch, upstream16, ledger_connection, connections, isolation):
    c, invoice, journal = setup_history(monkeypatch, upstream16, ledger_connection, 15,
        currency='USD', party='USD')
    rows = admission.projected(journal, c.history_runtime)
    ledger_connection.commit()  # Fixture setup only, before lock assertions.
    other = connections(isolation)
    reader = other_runtime(c, other)
    account = journal.accounts[0].account
    admission.accounts(journal, rows, c.history_runtime, lock=True)
    admission.accounts(journal, rows, reader, lock=True)  # Compatible shared reads.
    with pytest.raises(pymysql.OperationalError) as caught:
        with other.cursor() as cursor:
            cursor.execute('UPDATE `tabAccount` SET account_currency=%s WHERE name=%s', ['EUR', account])
    assert caught.value.args[0] == 1205
    other.rollback(); ledger_connection.rollback()
    # Establish an old snapshot, then commit a metadata edit elsewhere. A
    # locking read must see the new committed currency under either isolation.
    with ledger_connection.cursor() as cursor:
        cursor.execute('SELECT account_currency FROM `tabAccount` WHERE name=%s', [account])
        assert cursor.fetchone() == ('USD',)
    with other.cursor() as cursor:
        cursor.execute('UPDATE `tabAccount` SET account_currency=%s WHERE name=%s', ['EUR', account])
    other.commit()
    with pytest.raises(AdvanceLedgerBudgetError): admission.accounts(journal, rows, c.history_runtime, lock=True)


@pytest.mark.parametrize('major', [15, 16])
@pytest.mark.parametrize('delete', [False, True])
def test_same_reference_multiple_saved_rows_can_repost_without_collapsing_native_amounts(
        monkeypatch, upstream16, ledger_connection, major, delete):
    c, invoice, journal = setup_history(monkeypatch, upstream16, ledger_connection, major,
        currency='USD', party='USD', collected=0)
    first = journal.accounts[0]
    second = deepcopy(first)
    original_base, original_quantity = D(str(first.credit)), D(str(first.credit_in_account_currency))
    first.credit, first.credit_in_account_currency, first.cost_center = 100, 32, 'SAVED-A'
    second.name, second.cost_center = 'SAVED-SECOND', 'SAVED-B'
    second.credit, second.credit_in_account_currency = float(original_base-D(100)), float(original_quantity-D(32))
    journal.accounts.insert(1, second)
    # Record the saved split using original native builder/core. This does not
    # relax the current one-row-per-reference draft planner.
    parent = journal.__class__.__mro__[1]
    with display_queries(c, monkeypatch):
        original = parent.build_gl_map(journal)
        c.history_core['make_gl_entries'](original, merge_entries=False)
    journal.docstatus = 1
    expected = history._groups(history._stored(journal))
    before = source_vector(c)
    setup_job(monkeypatch, c, ledger_connection, major, journal, delete=delete)
    with display_queries(c, monkeypatch): run(c, major)
    assert history._groups(history._stored(journal)) == expected
    assert source_vector(c) == before
    assert not history._frames()
    if major == 16: assert c.repost_item.status == 'Reposted'
