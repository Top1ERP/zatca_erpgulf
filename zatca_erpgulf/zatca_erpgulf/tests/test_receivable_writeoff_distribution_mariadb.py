"""Native dimension metadata/offset/CC allocation on owned Unix SQL only."""

import ast
from copy import deepcopy
from decimal import Decimal as D
import hashlib
import json
from pathlib import Path
from collections import defaultdict, Counter

import pytest

from .test_receivable_repost_mariadb import (
    pytestmark, isolated_server, connections, ledger_connection, owned_report_dates,
    owned_snapshot_masters, owned_selector_headers, owned_history_columns,
    owned_repost_tables, upstream16, setup_history, setup_job, run, snapshot, source_vector, display_queries,
)
from .test_advance_financial_pipeline import ROOTS
from zatca_erpgulf.zatca_erpgulf import receivable_writeoff_history as history
from zatca_erpgulf.zatca_erpgulf.receivable_writeoff_posting import TAG
from zatca_erpgulf.zatca_erpgulf.template_vat_source import DeclaredVatError


@pytest.fixture(autouse=True)
def owned_distribution_tables(owned_repost_tables, ledger_connection):
    with ledger_connection.cursor() as cursor:
        for table in ('Accounting Dimension', 'Accounting Dimension Detail', 'Cost Center Allocation', 'Cost Center Allocation Percentage'):
            cursor.execute('DROP TABLE IF EXISTS `tab'+table+'`')
        cursor.execute('CREATE TABLE `tabAccounting Dimension` (name varchar(140),fieldname varchar(140),disabled int) ENGINE=InnoDB')
        cursor.execute('CREATE TABLE `tabAccounting Dimension Detail` (parent varchar(140),company varchar(140),offsetting_account varchar(140),automatically_post_balancing_accounting_entry int) ENGINE=InnoDB')
        cursor.execute('CREATE TABLE `tabCost Center Allocation` (name varchar(140),docstatus int,company varchar(140),valid_from date,main_cost_center varchar(140)) ENGINE=InnoDB')
        cursor.execute('CREATE TABLE `tabCost Center Allocation Percentage` (parent varchar(140),cost_center varchar(140),percentage decimal(21,9)) ENGINE=InnoDB')
        cursor.execute('ALTER TABLE `tabGL Entry` ADD COLUMN region2 varchar(140)')
    ledger_connection.commit()  # Fixture DDL precedes any financial operation.


def configure(c, journal, connection, major, *, precision=2, axes=0, allocate=True):
    runtime = c.history_runtime
    oracle = json.loads((Path(__file__).with_name('fixtures')/'receivable_writeoff_distribution_oracle.json').read_text())[str(major)]
    assert hashlib.sha256((ROOTS[major]/oracle['file']).read_bytes()).hexdigest() == oracle['sha256']
    scope = dict(c.methods, frappe=runtime, _=str)
    for name, record in oracle['excerpts'].items():
        assert hashlib.sha256(record['source'].encode()).hexdigest() == record['sha256']
        node = ast.parse(record['source']).body[0]
        exec(compile(ast.Module(body=[node], type_ignores=[]), 'pinned-distribution/'+name, 'exec'), scope)
    c.history_core['make_acc_dimensions_offsetting_entry'] = scope['make_acc_dimensions_offsetting_entry']
    c.methods['get_cost_center_allocation_data'] = scope['get_cost_center_allocation_data']
    c.methods['get_field_precision'] = lambda *args, **kw: precision
    c.methods['get_accounting_dimensions'] = lambda: [row[0] for row in runtime.db.sql(
        'SELECT fieldname FROM `tabAccounting Dimension` WHERE disabled=0 ORDER BY name', ())]
    with connection.cursor() as cursor:
        for axis in range(axes):
            field = 'region' if axis == 0 else 'region2'
            name, account = 'AXIS-'+str(axis), 'OFFSET-'+str(axis)
            cursor.execute('INSERT INTO `tabAccounting Dimension` VALUES (%s,%s,0)', [name, field])
            cursor.execute('INSERT INTO `tabAccounting Dimension Detail` VALUES (%s,%s,%s,1)', [name, journal.company, account])
            cursor.execute('INSERT INTO `tabAccount` (name,company,account_type,account_currency) VALUES (%s,%s,%s,%s)',
                [account, journal.company, 'Expense', 'SAR'])
            c.currencies[account] = 'SAR'
        if allocate:
            cursor.execute('INSERT INTO `tabCost Center Allocation` VALUES (%s,1,%s,%s,%s)',
                ['ALLOCATION', journal.company, '2020-01-01', 'COST'])
            cursor.executemany('INSERT INTO `tabCost Center Allocation Percentage` VALUES (%s,%s,%s)',
                [('ALLOCATION', 'CC-A', 40), ('ALLOCATION', 'CC-B', 60)])
    original_value, original_all = runtime.db.get_value, runtime.get_all
    def get_value(doctype, filters, field=None, **options):
        if doctype != 'Cost Center Allocation': return original_value(doctype, filters, field, **options)
        assert options['pluck'] in ('name', True) and options['order_by'] == 'valid_from desc'
        values = runtime.db.sql('SELECT name FROM `tabCost Center Allocation` WHERE docstatus=1 AND company=%s AND valid_from<=%s AND main_cost_center=%s ORDER BY valid_from DESC LIMIT 1',
            [filters['company'], filters['valid_from'][1], filters['main_cost_center']])
        return values[0][0] if values else None
    def get_all(doctype, filters=None, fields=None, **options):
        if doctype != 'Cost Center Allocation Percentage': return original_all(doctype, filters=filters, fields=fields, **options)
        assert fields == ['cost_center', 'percentage'] and options['as_list'] is True
        return [(name, float(value)) for name, value in runtime.db.sql(
            'SELECT cost_center,percentage FROM `tabCost Center Allocation Percentage` WHERE parent=%s ORDER BY cost_center', [filters['parent']])]
    runtime.db.get_value, runtime.get_all, runtime.db.get_all = get_value, get_all, get_all
    original_gl = journal.get_gl_dict
    def gl(values, item=None):
        result = original_gl(values, item)
        # Explicit ORM/common-metadata seam: native monetary builder and
        # allocation/offset helpers run unchanged, using these actual fields.
        for name in c.methods['get_accounting_dimensions'](): result[name] = item.get(name)
        return result
    journal.get_gl_dict = gl
    for row in journal.accounts:
        row.cost_center = 'COST'
        row.region = 'SOURCE' if row.reference_name else 'COUNTER'
        row.region2 = row.region
    return scope


def totals(c, rows):
    return history._groups(rows)


@pytest.mark.parametrize('major', [15, 16])
@pytest.mark.parametrize('currency,party', [('SAR', 'SAR'), ('USD', 'USD')])
@pytest.mark.parametrize('axes', [0, 1, 2])
@pytest.mark.parametrize('precision', [2, 3])
def test_fresh_native_cc_and_dimension_rows_keep_base_account_and_transaction_vectors(
        monkeypatch, upstream16, ledger_connection, major, currency, party, axes, precision):
    c, invoice, journal = setup_history(monkeypatch, upstream16, ledger_connection, major,
        currency=currency, party=party, collected=0)
    configure(c, journal, ledger_connection, major, axes=axes, precision=precision)
    originals = snapshot(c, 'GL Entry')
    with display_queries(c, monkeypatch): before = deepcopy(journal.build_gl_map())
    with display_queries(c, monkeypatch): journal.make_gl_entries()
    actual = history._stored(journal)
    assert totals(c, actual) == totals(c, before)
    assert {row.cost_center for row in actual} == {'CC-A', 'CC-B'}
    assert all(row.debit_in_transaction_currency == row.debit and row.credit_in_transaction_currency == row.credit for row in actual)
    assert not any(TAG in row for row in actual)
    assert source_vector(c) == (0, 0)
    assert [row for row in snapshot(c, 'GL Entry') if row.voucher_no != journal.name] == originals
    for axis in range(axes):
        offset = [row for row in actual if row.account == 'OFFSET-'+str(axis)]
        assert len(offset) == len(before)*2
        assert sum(row.debit-row.credit for row in offset) == 0
        assert sum(row.debit_in_transaction_currency-row.credit_in_transaction_currency for row in offset) == 0


@pytest.mark.parametrize('major', [15, 16])
@pytest.mark.parametrize('delete', [False, True])
@pytest.mark.parametrize('unit', ['SAR', 'USD', 'EUR'])
def test_repost_redistributes_current_cc_settings_but_preserves_recorded_units_and_money(
        monkeypatch, upstream16, ledger_connection, major, delete, unit):
    c, invoice, journal = setup_history(monkeypatch, upstream16, ledger_connection, major,
        currency='USD', party='USD', collected=0)
    configure(c, journal, ledger_connection, major, axes=1)
    with display_queries(c, monkeypatch): journal.make_gl_entries()
    journal.docstatus = 1
    if unit != 'SAR':
        # An authorized historical-unit fixture, not a reconstruction from a
        # current market rate. Both signs and offset/source budgets are saved.
        rows = history._stored(journal)
        by_center = defaultdict(D)
        for row in rows:
            if row.party_type == 'Customer':
                by_center[row.cost_center] += row.credit_in_account_currency-row.debit_in_account_currency
        with ledger_connection.cursor() as cursor:
            for row in rows:
                if unit == 'USD':
                    peers = [item for item in rows if item.party_type == 'Customer' and
                        item.cost_center == row.cost_center and item.credit == row.debit]
                    debit = (row.debit_in_account_currency if row.party_type == 'Customer' else
                        peers[0].credit_in_account_currency if row.account.startswith('OFFSET-') and len(peers) == 1 else
                        by_center[row.cost_center] if row.debit else D(0))
                    credit = (row.credit_in_account_currency if row.party_type == 'Customer'
                        else by_center[row.cost_center] if row.credit else D(0))
                    rate = D('3.123391304')
                else:
                    amount = (row.debit-row.credit).quantize(D('.01'))/4
                    amount = amount.quantize(D('.01'))
                    debit, credit = max(amount, 0), max(-amount, 0)
                    rate = D(4)
                cursor.execute('UPDATE `tabGL Entry` SET transaction_currency=%s,transaction_exchange_rate=%s,debit_in_transaction_currency=%s,credit_in_transaction_currency=%s WHERE name=%s',
                    [unit, rate, debit, credit, row.name])
    expected = totals(c, history._stored(journal))
    originals = [row for row in snapshot(c, 'GL Entry') if row.voucher_no != journal.name]
    with ledger_connection.cursor() as cursor:
        cursor.execute("UPDATE `tabCost Center Allocation Percentage` SET cost_center=CASE WHEN cost_center='CC-A' THEN 'CC-C' ELSE 'CC-D' END")
    setup_job(monkeypatch, c, ledger_connection, major, journal, delete=delete)
    with display_queries(c, monkeypatch): run(c, major)
    assert totals(c, history._stored(journal)) == expected
    actual = history._stored(journal)
    assert {row.cost_center for row in actual} == {'CC-C', 'CC-D'}
    assert all(row.transaction_currency == unit for row in actual)
    assert [row for row in snapshot(c, 'GL Entry') if row.voucher_no != journal.name] == originals
    assert source_vector(c) == (0, 0) and not history._frames()


@pytest.mark.parametrize('major', [15, 16])
@pytest.mark.parametrize('delete', [False, True])
@pytest.mark.parametrize('fault', ['disabled', 'deleted', 'cache'])
def test_changed_dimension_custody_is_reviewed_and_all_ledger_changes_roll_back(
        monkeypatch, upstream16, ledger_connection, major, delete, fault):
    c, invoice, journal = setup_history(monkeypatch, upstream16, ledger_connection, major,
        currency='USD', party='USD', collected=0)
    configure(c, journal, ledger_connection, major, axes=1)
    with display_queries(c, monkeypatch): journal.make_gl_entries()
    journal.docstatus = 1
    before = [snapshot(c, table) for table in ('GL Entry', 'Payment Ledger Entry', 'Sales Invoice')]
    with ledger_connection.cursor() as cursor:
        if fault == 'disabled': cursor.execute('UPDATE `tabAccounting Dimension` SET disabled=1')
        elif fault == 'deleted': cursor.execute('DELETE FROM `tabAccounting Dimension`')
    if fault == 'cache': c.methods['get_accounting_dimensions'] = lambda: []
    setup_job(monkeypatch, c, ledger_connection, major, journal, delete=delete)
    if major == 15:
        with ledger_connection.cursor() as cursor: cursor.execute('SAVEPOINT dimension_review')
        with display_queries(c, monkeypatch), pytest.raises(DeclaredVatError) as caught: run(c, major)
        assert 'distribution_' in caught.value.canonical
        with ledger_connection.cursor() as cursor: cursor.execute('ROLLBACK TO SAVEPOINT dimension_review')
    else:
        with display_queries(c, monkeypatch): run(c, major)
        assert c.repost_item.status == 'Failed'
    assert [snapshot(c, table) for table in ('GL Entry', 'Payment Ledger Entry', 'Sales Invoice')] == before
    assert not history._frames()


@pytest.mark.parametrize('major', [15, 16])
@pytest.mark.parametrize('precision', [0, 1, 3, 4])
def test_precision_change_preserves_recorded_totals_or_requires_review_without_repricing(
        monkeypatch, upstream16, ledger_connection, major, precision):
    c, invoice, journal = setup_history(monkeypatch, upstream16, ledger_connection, major,
        currency='USD', party='USD', collected=0)
    configure(c, journal, ledger_connection, major, axes=1)
    with display_queries(c, monkeypatch): journal.make_gl_entries()
    journal.docstatus = 1
    expected = history._groups(history._stored(journal))
    before = [snapshot(c, table) for table in ('GL Entry', 'Payment Ledger Entry', 'Sales Invoice')]
    c.methods['get_field_precision'] = lambda *args, **kw: precision
    setup_job(monkeypatch, c, ledger_connection, major, journal)
    if precision < 2 and major == 15:
        with ledger_connection.cursor() as cursor: cursor.execute('SAVEPOINT precision_review')
        with display_queries(c, monkeypatch), pytest.raises(DeclaredVatError): run(c, major)
        with ledger_connection.cursor() as cursor: cursor.execute('ROLLBACK TO SAVEPOINT precision_review')
    else:
        with display_queries(c, monkeypatch): run(c, major)
    if precision < 2:
        assert [snapshot(c, table) for table in ('GL Entry', 'Payment Ledger Entry', 'Sales Invoice')] == before
        if major == 16: assert c.repost_item.status == 'Failed'
    else:
        actual = history._stored(journal)
        assert history._groups(actual) == expected and source_vector(c) == (0, 0)
        source = [row for row in actual if row.against_voucher == 'ADVANCE']
        assert {row.cost_center: row.credit for row in source} == {'CC-A': D('143.676'), 'CC-B': D('215.514')}
    assert not history._frames()


@pytest.mark.parametrize('major', [15, 16])
@pytest.mark.parametrize('axes', [0, 1])
@pytest.mark.parametrize('merge', [False, True])
def test_native_before_after_control_keeps_all_four_monetary_fields_and_exposes_transaction_fix(
        monkeypatch, upstream16, ledger_connection, major, axes, merge):
    c, invoice, journal = setup_history(monkeypatch, upstream16, ledger_connection, major,
        currency='USD', party='USD', collected=0)
    configure(c, journal, ledger_connection, major, axes=axes)
    c.history_runtime.db.get_single_value = c.history_runtime.get_single_value = (
        lambda dt, field: merge if field == 'merge_similar_account_heads' else False)
    with display_queries(c, monkeypatch): inputs = deepcopy(journal.build_gl_map())
    previous_headers = {name: doc.outstanding_amount for name, doc in c.documents.items()}
    with ledger_connection.cursor() as cursor: cursor.execute('SAVEPOINT original_native')
    with display_queries(c, monkeypatch): c.history_core['make_gl_entries'](deepcopy(inputs), merge_entries=merge)
    previous = history._stored(journal)
    with ledger_connection.cursor() as cursor: cursor.execute('ROLLBACK TO SAVEPOINT original_native')
    for name, value in previous_headers.items(): c.documents[name].outstanding_amount = value
    with display_queries(c, monkeypatch): journal.make_gl_entries()
    actual = history._stored(journal)
    fields = (*history.KEY, 'cost_center', 'region', 'region2', 'debit', 'credit',
        'debit_in_account_currency', 'credit_in_account_currency')
    assert Counter(tuple(row.get(field) for field in fields) for row in previous) == Counter(
        tuple(row.get(field) for field in fields) for row in actual)
    old_source = sum(row.credit_in_transaction_currency-row.debit_in_transaction_currency
        for row in previous if row.against_voucher == 'ADVANCE')
    new_source = sum(row.credit_in_transaction_currency-row.debit_in_transaction_currency
        for row in actual if row.against_voucher == 'ADVANCE')
    assert old_source == D('718.38') and new_source == D('359.19')
    assert all(row.debit_in_transaction_currency == row.debit and row.credit_in_transaction_currency == row.credit for row in actual)


@pytest.mark.parametrize('major', [15, 16])
@pytest.mark.parametrize('axes', [1, 2])
@pytest.mark.parametrize('percentages', [(50, 50), (25, 75)])
@pytest.mark.parametrize('rounding', ['Commercial Rounding', "Banker's Rounding"])
def test_native_cc_fractional_residue_preserves_every_original_budget_without_rounding_legs(
        monkeypatch, upstream16, ledger_connection, major, axes, percentages, rounding):
    c, invoice, journal = setup_history(monkeypatch, upstream16, ledger_connection, major,
        currency='USD', party='USD', collected=0)
    scope = configure(c, journal, ledger_connection, major, axes=axes)
    native_flt = c.flt
    def selected_flt(value, precision=None, **options):
        return native_flt(value, precision, rounding_method=rounding)
    c.methods['flt'] = c.history_core['flt'] = scope['flt'] = selected_flt
    with ledger_connection.cursor() as cursor:
        cursor.execute('UPDATE `tabCost Center Allocation Percentage` SET percentage=CASE WHEN cost_center=%s THEN %s ELSE %s END',
            ['CC-A', *percentages])
    originals = snapshot(c, 'GL Entry')
    with display_queries(c, monkeypatch): before = deepcopy(journal.build_gl_map())
    with display_queries(c, monkeypatch): journal.make_gl_entries()
    rows = history._stored(journal)
    assert history._groups(rows) == history._groups(before)
    assert all(row.account != 'ROUND' for row in rows)
    assert all(row.debit == row.debit_in_transaction_currency and row.credit == row.credit_in_transaction_currency for row in rows)
    assert source_vector(c) == (0, 0)
    assert [row for row in snapshot(c, 'GL Entry') if row.voucher_no != journal.name] == originals
    if percentages == (50, 50) and rounding == 'Commercial Rounding':
        assert {row.cost_center: row.credit for row in rows if row.against_voucher == 'ADVANCE'} == {
            'CC-A': D('179.60'), 'CC-B': D('179.59')}


@pytest.mark.parametrize('major', [15, 16])
@pytest.mark.parametrize('delete', [False, True])
def test_recorded_multiple_counterlegs_repost_through_fractional_axes_without_current_debt(
        monkeypatch, upstream16, ledger_connection, major, delete):
    c, invoice, journal = setup_history(monkeypatch, upstream16, ledger_connection, major,
        currency='USD', party='USD', collected=0)
    configure(c, journal, ledger_connection, major, axes=0, allocate=False)
    counter = journal.accounts[-1]
    second = deepcopy(counter)
    total_counter = D(str(counter.debit))
    counter.debit = counter.debit_in_account_currency = 300
    second.name, second.account = 'COUNTER-2', 'SECOND-EXPENSE'
    second.debit = second.debit_in_account_currency = float(total_counter-D(300))
    journal.accounts.append(second)
    c.currencies[second.account] = 'SAR'
    with ledger_connection.cursor() as cursor:
        cursor.execute('INSERT INTO `tabAccount` (name,company,account_type,account_currency) VALUES (%s,%s,%s,%s)',
            [second.account, journal.company, 'Expense', 'SAR'])
    # Historical multi-counter data is posted by the pinned original native
    # builder/core, not by weakening the current single-counter draft action.
    parent = journal.__class__.__mro__[1]
    with display_queries(c, monkeypatch):
        original_map = parent.build_gl_map(journal)
        c.history_core['make_gl_entries'](original_map, merge_entries=False)
    journal.docstatus = 1
    expected = history._groups(history._stored(journal))
    assert source_vector(c) == (0, 0)
    configure(c, journal, ledger_connection, major, axes=2)
    setup_job(monkeypatch, c, ledger_connection, major, journal, delete=delete)
    with display_queries(c, monkeypatch): run(c, major)
    assert history._groups(history._stored(journal)) == expected
    assert source_vector(c) == (0, 0) and not history._frames()
    if major == 16: assert c.repost_item.status == 'Reposted'


@pytest.mark.parametrize('major', [15, 16])
@pytest.mark.parametrize('merge', [False, True])
def test_one_cent_offset_keeps_zero_axes_out_of_native_gl_and_ple(monkeypatch, upstream16, ledger_connection, major, merge):
    c, invoice, journal = setup_history(monkeypatch, upstream16, ledger_connection, major,
        currency='SAR', party='SAR', collected=0)
    source = next(row for row in journal.accounts if row.reference_name == 'ADVANCE')
    journal.accounts = [source, journal.accounts[-1]]
    source.credit_in_account_currency = .01
    with display_queries(c, monkeypatch):
        journal.get_balance()
        journal.set_exchange_rate(); journal.set_amounts_in_company_currency(); journal.set_total_debit_credit()
    configure(c, journal, ledger_connection, major, axes=2)
    c.history_runtime.db.get_single_value = c.history_runtime.get_single_value = (
        lambda dt, field: merge if field == 'merge_similar_account_heads' else False)
    debt = source_vector(c)
    with display_queries(c, monkeypatch): journal.make_gl_entries()
    rows = history._stored(journal)
    assert all(any(row.get(field) for pair in history.PAIRS for field in pair) for row in rows)
    assert not any(row.account == 'OFFSET-1' for row in rows)
    assert sum(row.debit-row.credit for row in rows if row.account == 'OFFSET-0') == 0
    assert source_vector(c) == (debt[0]-D('.01'), debt[1]-D('.01'))
