"""Real current reads/serialization on NEW guard-owned SQL, no tenant data."""

from decimal import Decimal
import os
from types import SimpleNamespace
import threading
import time

import pytest

from zatca_erpgulf.zatca_erpgulf import advance_deduction as advances
from zatca_erpgulf.zatca_erpgulf.tests.test_journal_repository_mariadb import isolated_server, connections

pytestmark = pytest.mark.skipif(os.environ.get('ZATCA_RUN_ISOLATED_MARIADB') != '1',
    reason='NEW owned TCP-disabled SQL fixture only')


def adapter(connection):
    def sql(statement, values):
        with connection.cursor() as cursor:
            cursor.execute(statement, values)
            return cursor.fetchall()
    return SimpleNamespace(db=SimpleNamespace(sql=sql))


@pytest.fixture
def prepared(connections):
    connection = connections()
    with connection.cursor() as cursor:
        cursor.execute('DROP TABLE IF EXISTS `tabZATCA Sales Invoice Advance Deduction`')
        cursor.execute('DROP TABLE IF EXISTS `tabSales Invoice`')
        cursor.execute('''CREATE TABLE `tabSales Invoice` (name varchar(100) primary key,
            docstatus int, is_return int, return_against varchar(100)) ENGINE=InnoDB''')
        cursor.execute('''CREATE TABLE `tabZATCA Sales Invoice Advance Deduction` (
            name varchar(100) primary key, parent varchar(100), parenttype varchar(100),
            parentfield varchar(100), idx int, advance_invoice varchar(100),
            allocated_total_amount decimal(21,9), INDEX(parent), INDEX(advance_invoice)) ENGINE=InnoDB''')
        cursor.execute("INSERT INTO `tabSales Invoice` VALUES ('ADVANCE',1,0,NULL)")
    connection.commit()
    return connection


def insert(connection, name='FIRST', *, amount='-115', advance='ADVANCE', reference='FINAL', state=1,
        is_return=1, parentfield=advances.DETAIL_FIELD, parenttype='Sales Invoice'):
    with connection.cursor() as cursor:
        cursor.execute('INSERT INTO `tabSales Invoice` VALUES (%s,%s,%s,%s)',
            (name, state, is_return, reference))
        cursor.execute('INSERT INTO `tabZATCA Sales Invoice Advance Deduction` VALUES (%s,%s,%s,%s,1,%s,%s)',
            (name+'-ROW', name, parenttype, parentfield, advance, Decimal(amount)))


def total(*, current=False, exclude='CURRENT'):
    return advances._submitted_return_allocation_total('FINAL', 'ADVANCE',
        exclude_sales_invoice=exclude, current=current)


@pytest.mark.parametrize('isolation', ['REPEATABLE READ', 'READ COMMITTED'])
@pytest.mark.parametrize('legacy_positive', [False, True])
def test_current_read_observes_committed_return_after_an_earlier_snapshot(
        monkeypatch, connections, prepared, isolation, legacy_positive):
    reader = connections(isolation); writer = connections()
    monkeypatch.setattr(advances, 'frappe', adapter(reader))
    assert total() == 0  # Establish the old snapshot before the writer commits.
    insert(writer, amount='115' if legacy_positive else '-115'); writer.commit()
    assert total() == (0 if isolation == 'REPEATABLE READ' else 115)
    advances._lock_advance_invoice('ADVANCE')
    assert total(current=True) == 115
    assert total() == (0 if isolation == 'REPEATABLE READ' else 115)
    reader.rollback()
    assert total() == 115


@pytest.mark.parametrize('change', [dict(state=0), dict(state=2), dict(is_return=0),
    dict(advance='ANOTHER'), dict(reference='ANOTHER'), dict(parentfield='another_table'),
    dict(parenttype='Another DocType'), dict(name='CURRENT')])
def test_other_rows_cannot_spend_this_pair_budget(monkeypatch, connections, prepared, change):
    insert(prepared, **change); prepared.commit()
    reader = connections(); monkeypatch.setattr(advances, 'frappe', adapter(reader))
    advances._lock_advance_invoice('ADVANCE')
    assert total(current=True) == 0


@pytest.mark.parametrize('isolation', ['REPEATABLE READ', 'READ COMMITTED'])
def test_second_submit_waits_for_the_same_advance_and_reads_the_committed_budget(
        monkeypatch, connections, prepared, isolation):
    first, second = connections(isolation), connections(isolation)
    # Bind the actual module's database boundary per thread, never Frappe/site.
    local = threading.local()
    def sql(statement, values): return adapter(local.connection).db.sql(statement, values)
    monkeypatch.setattr(advances, 'frappe', SimpleNamespace(db=SimpleNamespace(sql=sql)))
    local.connection = first
    advances._lock_advance_invoice('ADVANCE')
    assert total(current=True) == 0
    insert(first)
    ready, done = threading.Event(), threading.Event()
    result, errors = [], []
    def submit():
        local.connection = second
        try:
            ready.set()
            advances._lock_advance_invoice('ADVANCE')
            result.append(total(current=True))
        except BaseException as error: errors.append(error)
        finally:
            second.rollback(); done.set()
    worker = threading.Thread(target=submit); worker.start()
    try:
        assert ready.wait(1)
        # Observe a real engine wait on this private server, not a guessed sleep.
        deadline, observed = time.monotonic() + .75, False
        while time.monotonic() < deadline:
            with prepared.cursor() as cursor:
                cursor.execute('SELECT COUNT(*) FROM information_schema.INNODB_LOCK_WAITS')
                observed = bool(cursor.fetchone()[0])
            if observed: break
            done.wait(.01)
        assert observed and not done.is_set()
        first.commit()
        assert done.wait(1)
        assert not errors and result == [Decimal('115.00')]
    finally:
        first.rollback(); worker.join(timeout=3)
        assert not worker.is_alive()
