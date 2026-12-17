"""Submit balance checks on NEW private SQL; no tenant or authority connection.

The saved invoice/account documents and schema capability are explicit synthetic
boundaries. Actual application validators, locks and balance SQL execute using
two physical connections. These tests are not installed ERP posting acceptance.
"""

from decimal import Decimal
import os
from types import SimpleNamespace
import threading
import time

import frappe
import pytest

from zatca_erpgulf.zatca_erpgulf import advance_deduction as advances
from zatca_erpgulf.zatca_erpgulf import advance_credit_note as credits
from zatca_erpgulf.zatca_erpgulf.tests.test_advance_deduction_return_validation import (
    _advance_invoice, _Invoice, _allocation_row,
)
from zatca_erpgulf.zatca_erpgulf.tests.test_advance_reversal_budget_mariadb import (
    isolated_server, connections, prepared,
)

pytestmark = pytest.mark.skipif(os.environ.get('ZATCA_RUN_ISOLATED_MARIADB') != '1',
    reason='NEW owned TCP-disabled SQL fixture only')


@pytest.fixture
def balance_prepared(prepared):
    with prepared.cursor() as cursor:
        cursor.execute('''ALTER TABLE `tabSales Invoice`
            ADD COLUMN grand_total decimal(21,9) DEFAULT 0,
            ADD COLUMN rounded_total decimal(21,9) DEFAULT 0,
            ADD COLUMN posting_date date,
            ADD COLUMN posting_time time,
            ADD COLUMN modified datetime''')
    prepared.commit()
    return prepared


def add_allocation(connection, name='FIRST', **options):
    # Original fixture inserts all columns positionally; specify its original
    # columns here after extending this NEW table for credit-note current reads.
    values = dict(amount='115', advance='ADVANCE', reference=None, state=1,
        is_return=0, parentfield=advances.DETAIL_FIELD, parenttype='Sales Invoice') | options
    with connection.cursor() as cursor:
        cursor.execute('''INSERT INTO `tabSales Invoice`
            (name,docstatus,is_return,return_against) VALUES (%s,%s,%s,%s)''',
            (name, values['state'], values['is_return'], values['reference']))
        cursor.execute('INSERT INTO `tabZATCA Sales Invoice Advance Deduction` VALUES (%s,%s,%s,%s,1,%s,%s)',
            (name+'-ROW', name, values['parenttype'], values['parentfield'],
                values['advance'], Decimal(values['amount'])))


def add_credit(connection, name='FIRST', *, amount='-115', reference='ADVANCE', state=1, is_return=1):
    with connection.cursor() as cursor:
        cursor.execute('''INSERT INTO `tabSales Invoice`
            (name,docstatus,is_return,return_against,grand_total) VALUES (%s,%s,%s,%s,%s)''',
            (name, state, is_return, reference, Decimal(amount)))


def bind(monkeypatch, connection_provider):
    """Explicit source-document seam; all balance reads are real SQL."""
    source = _advance_invoice(name='ADVANCE', total=230)
    statements = []
    def sql(statement, values, *, as_dict=False):
        statements.append((statement, values))
        with connection_provider().cursor() as cursor:
            cursor.execute(statement, values)
            rows = cursor.fetchall()
            if as_dict:
                fields = [column[0] for column in cursor.description]
                return [frappe._dict(zip(fields, row)) for row in rows]
            return rows
    def get_all(doctype, **options):
        assert doctype == 'Sales Invoice'
        filters = options['filters']
        rows = sql('''SELECT name, grand_total, rounded_total FROM `tabSales Invoice`
            WHERE docstatus=1 AND is_return=1 AND return_against=%s''',
            [filters['return_against']], as_dict=True)
        return rows
    def reject(message, **options): raise ValueError(message)
    runtime = SimpleNamespace(db=SimpleNamespace(sql=sql, exists=lambda *args: True),
        get_doc=lambda doctype, name: source, get_all=get_all, throw=reject,
        format_value=lambda value, *args: str(value))
    monkeypatch.setattr(advances, 'frappe', runtime)
    monkeypatch.setattr(credits, 'frappe', runtime)
    monkeypatch.setattr(credits, 'get_advance_sales_invoice_from_return', lambda *args, **kw: source)
    for module in (advances, credits):
        monkeypatch.setattr(module, '_', str)
        monkeypatch.setattr(module, 'supports_advance_deduction_schema', lambda doc=None: True)
    return source, statements


def final(amount='115', name='CURRENT'):
    return _Invoice(name=name, docstatus=1, grand_total=230,
        rows=[_allocation_row(Decimal(amount), advance_invoice='ADVANCE')])


def credit(amount='115', name='CURRENT'):
    doc = _Invoice(name=name, docstatus=1, is_return=1, grand_total=-Decimal(amount))
    doc.return_against = 'ADVANCE'
    return doc


def validate(kind, amount='115', name='CURRENT'):
    if kind == 'allocation':
        doc = final(amount, name)
        advances.validate_sales_invoice_advance_deductions_on_submit(doc)
        assert Decimal(str(doc.custom_zatca_prepaid_amount)) == Decimal(amount)
    else:
        credits.validate_advance_credit_note_against_original(credit(amount, name), 'before_submit')


@pytest.mark.parametrize('isolation', ['REPEATABLE READ', 'READ COMMITTED'])
@pytest.mark.parametrize('committed_kind', ['allocation', 'credit'])
@pytest.mark.parametrize('next_kind', ['allocation', 'credit'])
def test_actual_submit_uses_committed_balance_despite_older_snapshot(
        monkeypatch, connections, balance_prepared, isolation, committed_kind, next_kind):
    reader, writer = connections(isolation), connections()
    source, statements = bind(monkeypatch, lambda: reader)
    assert advances.get_advance_available_amount(source) == 230
    (add_allocation if committed_kind == 'allocation' else add_credit)(writer)
    writer.commit()
    assert advances.get_advance_available_amount(source) == (230 if isolation == 'REPEATABLE READ' else 115)
    statements.clear()
    validate(next_kind)
    assert statements[0][0].startswith('select name from `tabSales Invoice`')
    # One cent above the real remaining balance must not be a tolerance escape.
    with pytest.raises(ValueError, match='exceeds the available balance|balance after submitted'):
        validate(next_kind, '115.01')
    assert advances.get_advance_available_amount(source) == (230 if isolation == 'REPEATABLE READ' else 115)
    # No helper ended or refreshed the caller's old snapshot.
    reader.rollback()
    assert advances.get_advance_available_amount(source) == 115


@pytest.mark.parametrize('isolation', ['REPEATABLE READ', 'READ COMMITTED'])
@pytest.mark.parametrize('first_kind', ['allocation', 'credit'])
@pytest.mark.parametrize('next_kind', ['allocation', 'credit'])
def test_same_original_serializes_allocations_and_credit_notes(
        monkeypatch, connections, balance_prepared, isolation, first_kind, next_kind):
    first, second = connections(isolation), connections(isolation)
    local = threading.local()
    local.connection = first
    source, _ = bind(monkeypatch, lambda: local.connection)
    validate(first_kind)
    (add_allocation if first_kind == 'allocation' else add_credit)(first)
    ready, done = threading.Event(), threading.Event()
    outcome, errors = [], []
    def submit():
        local.connection = second
        try:
            assert advances.get_advance_available_amount(source) == 230
            ready.set()
            with pytest.raises(ValueError, match='exceeds the available balance|balance after submitted'):
                validate(next_kind, '115.01', 'SECOND')
            validate(next_kind, '115', 'SECOND')
            outcome.append('only115-remains')
        except BaseException as error: errors.append(error)
        finally:
            second.rollback(); done.set()
    worker = threading.Thread(target=submit); worker.start()
    try:
        assert ready.wait(2)
        deadline, observed = time.monotonic() + 2, False
        while time.monotonic() < deadline:
            with balance_prepared.cursor() as cursor:
                cursor.execute('SELECT COUNT(*) FROM information_schema.INNODB_LOCK_WAITS')
                observed = bool(cursor.fetchone()[0])
            if observed: break
            done.wait(.01)
        assert observed and not done.is_set()
        first.commit()
        assert done.wait(2)
        assert not errors and outcome == ['only115-remains']
    finally:
        first.rollback(); worker.join(timeout=3)
        assert not worker.is_alive()


@pytest.mark.parametrize('change', [dict(state=0), dict(state=2), dict(advance='ANOTHER'),
    dict(parentfield='another_table'), dict(parenttype='Another DocType'), dict(name='CURRENT')])
def test_current_allocation_read_filters_scope_and_self(monkeypatch, connections, balance_prepared, change):
    add_allocation(balance_prepared, **change); balance_prepared.commit()
    reader = connections(); bind(monkeypatch, lambda: reader)
    advances._lock_advance_invoice('ADVANCE')
    assert advances._submitted_final_allocation_total('ADVANCE', exclude_sales_invoice='CURRENT', current=True) == 0


@pytest.mark.parametrize('change', [dict(state=0), dict(state=2), dict(reference='ANOTHER'),
    dict(is_return=0), dict(name='CURRENT')])
def test_current_credit_read_filters_scope_and_self(monkeypatch, connections, balance_prepared, change):
    add_credit(balance_prepared, **change); balance_prepared.commit()
    reader = connections(); bind(monkeypatch, lambda: reader)
    advances._lock_advance_invoice('ADVANCE')
    assert credits._get_submitted_credit_notes('ADVANCE', exclude_name='CURRENT', current=True) == []


@pytest.mark.parametrize('amount', ['-57.50', '57.50'])
def test_current_net_allocation_retains_legacy_return_direction(monkeypatch, connections, balance_prepared, amount):
    add_allocation(balance_prepared, amount='115')
    add_allocation(balance_prepared, name='RETURN', amount=amount, is_return=1, reference='FIRST')
    balance_prepared.commit()
    reader = connections(); bind(monkeypatch, lambda: reader)
    advances._lock_advance_invoice('ADVANCE')
    assert advances._submitted_final_allocation_total('ADVANCE', current=True) == Decimal('57.50')
    assert advances._submitted_final_allocation_total('ADVANCE') == Decimal('57.50')
