"""Actual release SQL and pinned native GL on NEW private MariaDB only.

Source ORM/documents and metadata are explicit fixture boundaries. Native monetary
calculation/defaults/currency/merge bodies execute; a fixture inserts their maps
into private DECIMAL(21,9) tables. This is not installed ERP posting acceptance.
"""

import copy
import hashlib
from decimal import Decimal as D
import os
from pathlib import Path
import threading
import time

import frappe
import pytest

from zatca_erpgulf.zatca_erpgulf import advance_deduction as advances
from zatca_erpgulf.zatca_erpgulf import advance_ledger_release as release
from zatca_erpgulf.zatca_erpgulf.template_vat_source import DeclaredVatError
from zatca_erpgulf.zatca_erpgulf.tests.test_advance_financial_pipeline import (
    environment, allocate, bind_gl,
)
from zatca_erpgulf.zatca_erpgulf.tests.test_advance_reversal_budget import return_document
from zatca_erpgulf.zatca_erpgulf.tests.test_calculation_precision import upstream16
from zatca_erpgulf.zatca_erpgulf.tests.test_field_rounding import framework
from zatca_erpgulf.zatca_erpgulf.tests.test_journal_repository_mariadb import isolated_server, connections
from zatca_erpgulf.zatca_erpgulf.tests.test_native_financial_calculation import NativeRecord

pytestmark = pytest.mark.skipif(os.environ.get('ZATCA_RUN_ISOLATED_MARIADB') != '1',
    reason='NEW owned TCP-disabled SQL fixture only')

MONEY = ('debit', 'credit', 'debit_in_account_currency', 'credit_in_account_currency',
    'debit_in_transaction_currency', 'credit_in_transaction_currency')
HEADER = ('name', 'docstatus', 'is_return', 'return_against', 'company', 'customer', 'currency',
    'net_total', 'total_taxes_and_charges', 'grand_total', 'rounded_total', 'disable_rounded_total',
    'update_outstanding_for_self', 'debit_to')
DETAIL = ('name', 'parent', 'parenttype', 'parentfield', 'idx', 'advance_invoice',
    'allocated_total_amount', 'allocated_taxable_amount', 'allocated_tax_amount')
GL = ('name', 'company', 'voucher_type', 'voucher_no', 'account', 'account_currency',
    'transaction_currency', 'party', 'party_type', 'against_voucher', 'against_voucher_type',
    'voucher_detail_no', 'cost_center', 'project', 'finance_book', 'region', 'is_cancelled', *MONEY)


@pytest.fixture
def ledger_connection(connections):
    connection = connections()
    with connection.cursor() as cursor:
        for table in ('Payment Ledger Entry', 'Account', 'GL Entry', advances.DETAIL_DOCTYPE, 'Sales Invoice'):
            cursor.execute('DROP TABLE IF EXISTS `tab'+table+'`')
        cursor.execute('''CREATE TABLE `tabSales Invoice` (
            name varchar(140) primary key, docstatus int, is_return int, return_against varchar(140),
            company varchar(140), customer varchar(140), currency varchar(10), debit_to varchar(140),
            net_total decimal(21,9), total_taxes_and_charges decimal(21,9), grand_total decimal(21,9),
            rounded_total decimal(21,9), disable_rounded_total int, update_outstanding_for_self int,
            outstanding_amount decimal(21,9) DEFAULT 0,
            posting_date date, posting_time time, modified datetime) ENGINE=InnoDB''')
        cursor.execute('''CREATE TABLE `tabZATCA Sales Invoice Advance Deduction` (
            name varchar(140) primary key, parent varchar(140), parenttype varchar(140), parentfield varchar(140),
            idx int, advance_invoice varchar(140), allocated_total_amount decimal(21,9),
            allocated_taxable_amount decimal(21,9), allocated_tax_amount decimal(21,9),
            INDEX(parent), INDEX(advance_invoice)) ENGINE=InnoDB''')
        columns = ','.join('`'+name+'` decimal(21,9) DEFAULT 0' if name in MONEY else
            '`'+name+'` int DEFAULT 0' if name == 'is_cancelled' else '`'+name+'` varchar(140)'
            for name in GL)
        cursor.execute('CREATE TABLE `tabGL Entry` ('+columns+', PRIMARY KEY(name), INDEX(voucher_no)) ENGINE=InnoDB')
        from .advance_payment_ledger_fixture import create_payment_ledger_schema
        create_payment_ledger_schema(cursor)
    connection.commit()
    return connection


def store_doc(connection, doc):
    with connection.cursor() as cursor:
        cursor.execute('INSERT INTO `tabSales Invoice` ('+','.join('`'+field+'`' for field in HEADER)+') VALUES ('+
            ','.join(['%s']*len(HEADER))+') ON DUPLICATE KEY UPDATE '+
            ','.join('`'+field+'`=VALUES(`'+field+'`)' for field in HEADER[1:]), [doc.get(field) for field in HEADER])
        cursor.execute('DELETE FROM `tabZATCA Sales Invoice Advance Deduction` WHERE parent=%s', [doc.name])
        for row in doc.get(advances.DETAIL_FIELD, []):
            values = dict(vars(row), parent=doc.name, parenttype='Sales Invoice', parentfield=advances.DETAIL_FIELD)
            cursor.execute('INSERT INTO `tabZATCA Sales Invoice Advance Deduction` ('+','.join(DETAIL)+') VALUES ('+
                ','.join(['%s']*len(DETAIL))+')', [values.get(field) for field in DETAIL])


def store_gl(connection, doc, rows, *, name_prefix=None):
    for index, row in enumerate(rows):
        values = dict(row, name=(name_prefix or doc.name)+'-GL-'+str(index), voucher_no=doc.name,
            is_cancelled=0, transaction_currency=doc.currency)
        with connection.cursor() as cursor:
            cursor.execute('INSERT INTO `tabGL Entry` ('+','.join('`'+name+'`' for name in GL)+') VALUES ('+
                ','.join(['%s']*len(GL))+')', [values.get(field, 0 if field in MONEY else None) for field in GL])


def setup_case(monkeypatch, upstream16, connection, major, *, currency='USD', party='USD', split=False):
    flt = framework(major, upstream16, monkeypatch, 'Commercial Rounding').flt
    c = environment(monkeypatch, major, flt, currency=currency, party_currency=party,
        rate='1' if currency == 'SAR' else '3.123456')
    if split:
        c.advance.items[0].cost_center, c.advance.items[1].cost_center = 'C1', 'C2'
    c.record_original()
    store_doc(connection, c.advance)
    store_gl(connection, c.advance, c.posted)
    trace = []
    def sql(statement, values, *, as_dict=False):
        trace.append((statement, values))
        with connection.cursor() as cursor:
            cursor.execute(statement, values)
            rows = cursor.fetchall()
            if as_dict:
                fields = [column[0] for column in cursor.description]
                return [frappe._dict(zip(fields, row)) for row in rows]
            return rows
    c.runtime.db.sql = sql
    c.sql_trace, c.flt = trace, flt
    return c


def new_final(c, name):
    doc = copy.copy(c.doc); doc.name, doc.flags = name, frappe._dict()
    doc.custom_zatca_advance_deduction_details = []
    bind_gl(doc, c.methods)
    c.documents[name] = doc; c.doc = doc


def post_allocation(c, connection, amount):
    allocate(c, amount)
    advances.validate_sales_invoice_advance_deductions_on_submit(c.doc)
    store_doc(connection, c.doc)
    rows = advances.append_advance_deduction_gl_entries(c.doc, [])
    # Actual native merger must not destroy recorded (including disabled) keys.
    rows = c.methods['merge_similar_entries'](rows, precision=2)
    store_gl(connection, c.doc, rows)
    release.verify_posted_releases(c.runtime, c.doc)
    return rows


def balances(connection):
    with connection.cursor() as cursor:
        cursor.execute('''SELECT account,cost_center,project,finance_book,region,
            sum(debit-credit),sum(debit_in_account_currency-credit_in_account_currency),
            sum(debit_in_transaction_currency-credit_in_transaction_currency)
            FROM `tabGL Entry` WHERE is_cancelled=0 GROUP BY account,cost_center,project,finance_book,region''')
        return cursor.fetchall()


def fiscal_rows(rows):
    """Keep the old fiscal-component assertions separate from paired transfers."""
    return [row for row in rows if not str(row.get('voucher_detail_no') or '').startswith('zatca:settlement:')]


@pytest.mark.parametrize('major', [15, 16])
@pytest.mark.parametrize('currency,party', [('SAR', 'SAR'), ('USD', 'USD'), ('USD', 'SAR')])
@pytest.mark.parametrize('split', [False, True])
def test_two_posted_partials_close_every_recorded_currency_and_dimension(
        monkeypatch, upstream16, ledger_connection, major, currency, party, split):
    c = setup_case(monkeypatch, upstream16, ledger_connection, major, currency=currency, party=party, split=split)
    first = post_allocation(c, ledger_connection, 115)
    # Rechecking an already posted final returns the exact recorded components.
    replay = advances.append_advance_deduction_gl_entries(c.doc, [])
    def shape(rows): return sorted((row.account, row.cost_center or '', *[D(str(row.get(field) or 0)) for field in MONEY]) for row in rows)
    assert shape(replay) == shape(first)
    new_final(c, 'SECOND')
    second = post_allocation(c, ledger_connection, 115)
    assert all(all(amount == 0 for amount in row[-3:]) for row in balances(ledger_connection))
    if currency == 'USD':
        assert next(row for row in first if row.account == 'AR').credit == 359.20
        assert next(row for row in second if row.account == 'AR').credit == 359.19
    assert sum('select entry.*' in sql for sql, _ in c.sql_trace) == 5


@pytest.mark.parametrize('major', [15, 16])
@pytest.mark.parametrize('party', ['SAR', 'USD'])
def test_two_partial_returns_restore_the_original_posted_pool(monkeypatch, upstream16, ledger_connection, major, party):
    c = setup_case(monkeypatch, upstream16, ledger_connection, major, party=party, split=True)
    issued = post_allocation(c, ledger_connection, 115)
    for name in ('RETURN1', 'RETURN2'):
        doc = return_document(c, major, c.flt, name=name, total=-57.5, fraction=.5)
        advances.validate_sales_invoice_advance_deductions_on_submit(doc)
        store_doc(ledger_connection, doc)
        rows = advances.append_advance_deduction_gl_entries(doc, [])
        store_gl(ledger_connection, doc, rows)
    with ledger_connection.cursor() as cursor:
        cursor.execute('''SELECT account,cost_center,sum(debit-credit),
            sum(debit_in_account_currency-credit_in_account_currency),
            sum(debit_in_transaction_currency-credit_in_transaction_currency)
            FROM `tabGL Entry` WHERE voucher_no<>'ADVANCE' GROUP BY account,cost_center''')
        assert all(all(amount == 0 for amount in row[-3:]) for row in cursor.fetchall())
    new_final(c, 'REUSE')
    post_allocation(c, ledger_connection, 230)
    assert all(all(amount == 0 for amount in row[-3:]) for row in balances(ledger_connection))


@pytest.mark.parametrize('major', [15, 16])
def test_disabled_dimension_values_are_retained_through_native_merge(monkeypatch, upstream16, ledger_connection, major):
    c = setup_case(monkeypatch, upstream16, ledger_connection, major, split=False)
    # Explicit historical dimension metadata seam, including a disabled field.
    c.runtime.get_all = lambda dt, **kw: [frappe._dict(fieldname='region')] if dt == 'Accounting Dimension' else []
    with ledger_connection.cursor() as cursor:
        cursor.execute("UPDATE `tabGL Entry` SET region=IF(name LIKE '%%-GL-2','NORTH','SOUTH') WHERE account='DEFERRED'")
    c.doc.region = 'TODAY'
    rows = post_allocation(c, ledger_connection, 230)
    income = [row for row in rows if row.account == 'DEFERRED']
    assert {row.region for row in income} == {'NORTH', 'SOUTH'}
    assert len(income) == 2 and all(row._skip_merge for row in income)
    assert all(all(amount == 0 for amount in row[-3:]) for row in balances(ledger_connection))


@pytest.mark.parametrize('fault', ['missing-original', 'untagged', 'wrong-dimension', 'overdrawn', 'missing-history',
    'account-currency', 'transaction-currency', 'subcent', 'cancelled-source', 'principal-reference',
    'cancelled-history-active-gl', 'draft-history-active-gl', 'deleted-child-active-gl'])
def test_incomplete_or_conflicting_recorded_history_holds_before_extending_map(
        monkeypatch, upstream16, ledger_connection, fault):
    c = setup_case(monkeypatch, upstream16, ledger_connection, 16)
    post_allocation(c, ledger_connection, 115)
    new_final(c, 'SECOND'); allocate(c, 115); store_doc(ledger_connection, c.doc)
    with ledger_connection.cursor() as cursor:
        if fault == 'missing-original': cursor.execute("DELETE FROM `tabGL Entry` WHERE voucher_no='ADVANCE'")
        elif fault == 'untagged': cursor.execute("UPDATE `tabGL Entry` SET voucher_detail_no=NULL WHERE voucher_no='FINAL' AND account='DEFERRED'")
        elif fault == 'wrong-dimension': cursor.execute("UPDATE `tabGL Entry` SET project='UNRELATED' WHERE voucher_no='FINAL' AND account='DEFERRED'")
        elif fault == 'overdrawn':
            cursor.execute("UPDATE `tabGL Entry` SET credit=800,credit_in_account_currency=250,credit_in_transaction_currency=250 WHERE voucher_no='FINAL' AND account='AR'")
        elif fault == 'missing-history': cursor.execute("DELETE FROM `tabGL Entry` WHERE voucher_no='FINAL'")
        elif fault == 'account-currency': c.currencies['DEFERRED'] = 'USD'
        elif fault == 'transaction-currency': cursor.execute("UPDATE `tabGL Entry` SET transaction_currency='EUR' WHERE voucher_no='ADVANCE'")
        elif fault == 'subcent': cursor.execute("UPDATE `tabGL Entry` SET credit=credit+0.001 WHERE voucher_no='ADVANCE' AND account='DEFERRED' LIMIT 1")
        elif fault == 'cancelled-source': cursor.execute("UPDATE `tabSales Invoice` SET docstatus=2 WHERE name='ADVANCE'")
        elif fault == 'principal-reference': cursor.execute("UPDATE `tabGL Entry` SET against_voucher='OTHER' WHERE voucher_no='ADVANCE' AND account='AR'")
        elif fault == 'cancelled-history-active-gl': cursor.execute("UPDATE `tabSales Invoice` SET docstatus=2 WHERE name='FINAL'")
        elif fault == 'draft-history-active-gl': cursor.execute("UPDATE `tabSales Invoice` SET docstatus=0 WHERE name='FINAL'")
        elif fault == 'deleted-child-active-gl': cursor.execute("DELETE FROM `tabZATCA Sales Invoice Advance Deduction` WHERE parent='FINAL'")
    before = [frappe._dict(account='EXISTING', debit=1, credit=1)]
    with pytest.raises(DeclaredVatError, match='recorded ledger'):
        advances.append_advance_deduction_gl_entries(c.doc, before)
    assert len(before) == 1 and before[0].account == 'EXISTING'
    assert c.runtime.log_error.call_count == 1
    assert release.REVIEW in c.runtime.log_error.call_args.kwargs['message']


@pytest.mark.parametrize('major', [15, 16])
@pytest.mark.parametrize('party', ['SAR', 'USD'])
@pytest.mark.parametrize('cash_refund,funded_original', [(False, False), (True, True), (True, False)])
def test_original_advance_credit_note_uses_its_recorded_native_components(
        monkeypatch, upstream16, ledger_connection, major, party, cash_refund, funded_original):
    c = setup_case(monkeypatch, upstream16, ledger_connection, major, party=party)
    if funded_original:
        # A refund's own GL does not prove that the original received cash.
        # Qualify the complete recorded source/refund pool, not an unfunded
        # synthetic refund (that now has a separate negative qualification).
        merged_pos_original(c, ledger_connection)
    credit = return_document(c, major, c.flt, name='ADVANCE-CREDIT', total=-115, fraction=.5)
    credit.return_against = 'ADVANCE'
    credit.custom_zatca_advance_deduction_details = []
    credit.is_internal_transfer = lambda: False
    credit.update_outstanding_for_self = 0
    credit.against_income_account = 'DEFERRED'
    credit.use_company_roundoff_cost_center = 0
    for item in credit.items:
        item.income_account, item.cost_center, item.project = 'DEFERRED', 'COST', None
        item.is_fixed_asset, item.enable_deferred_revenue = False, False
    for tax in credit.taxes: tax.cost_center = 'COST'
    ordinary = []
    for name in ('make_customer_gl_entry', 'make_tax_gl_entries', 'make_item_gl_entries', 'make_precision_loss_gl_entry'):
        c.methods[name](credit, ordinary)
    if cash_refund:
        c.currencies['BANK'] = 'SAR'
        credit.is_pos, credit.account_for_change_amount, credit.change_amount = 1, None, 0
        credit.payments = [NativeRecord(account='BANK', amount=-115, base_amount=-359.20)]
        c.methods['make_pos_gl_entries'](credit, ordinary)
        ordinary = c.methods['merge_similar_entries'](ordinary, precision=2)
    c.methods['toggle_debit_credit_if_negative'](ordinary)
    c.methods['process_debit_credit_difference'](ordinary)
    credit.set_transaction_currency_and_rate_in_gl_map(ordinary)
    c.record_posted(credit, ordinary)
    stored = [row for row in c.posted if row.voucher_no == credit.name]
    store_doc(ledger_connection, credit); store_gl(ledger_connection, credit, stored)
    if cash_refund and not funded_original:
        with pytest.raises(DeclaredVatError, match='advance_cash_overdrawn'):
            post_allocation(c, ledger_connection, 115)
        assert c.runtime.log_error.call_count == 1
        return
    final = post_allocation(c, ledger_connection, 115)
    assert next(row for row in final if row.account == 'AR').credit == 359.19
    current = balances(ledger_connection)
    assert all(all(amount == 0 for amount in row[-3:]) for row in current
        if not cash_refund or row[0] in ('DEFERRED', 'TAX-ACCOUNT-0', 'ROUND'))
    if cash_refund:
        assert sum(row[-3] for row in current) == 0
        assert sum(row[-1] for row in current) == 0


@pytest.mark.parametrize('major', [15, 16])
@pytest.mark.parametrize('party', ['SAR', 'USD'])
@pytest.mark.parametrize('write_off', [False, True])
def test_native_pos_cash_is_not_mistaken_for_the_issuance_principal(
        monkeypatch, upstream16, ledger_connection, major, party, write_off):
    c = setup_case(monkeypatch, upstream16, ledger_connection, major, party=party)
    c.currencies.update(BANK='SAR', WRITE='SAR')
    source = c.advance
    source.is_pos, source.account_for_change_amount, source.change_amount = 1, None, 0
    source.write_off_account, source.write_off_cost_center = 'WRITE', 'COST'
    source.write_off_amount = 5 if write_off else 0
    source.base_write_off_amount = D('15.62') if write_off else 0
    # Saved payment fields are explicit fixture inputs. The pinned native cash
    # and write-off GL methods execute; native payment calculation is not claimed.
    source.payments = [NativeRecord(account='BANK', amount=225 if write_off else 230,
        base_amount=D('702.78') if write_off else D('718.39'))]
    cash = []
    c.methods['make_pos_gl_entries'](source, cash)
    cached = c.runtime.get_cached_value
    c.runtime.get_cached_value = lambda dt, name, field: 'COST' if field == 'cost_center' else cached(dt, name, field)
    c.methods['make_write_off_gl_entry'](source, cash)
    source.set_transaction_currency_and_rate_in_gl_map(cash)
    # Preserve the already stored principal; insert only these additional cash
    # legs, with distinct synthetic names as a fixture posting boundary.
    for index, row in enumerate(cash):
        values = dict(row, name='CASH-'+str(index), voucher_no=source.name,
            is_cancelled=0, transaction_currency=source.currency)
        with ledger_connection.cursor() as cursor:
            cursor.execute('INSERT INTO `tabGL Entry` ('+','.join('`'+name+'`' for name in GL)+') VALUES ('+
                ','.join(['%s']*len(GL))+')', [values.get(field, 0 if field in MONEY else None) for field in GL])
    first = post_allocation(c, ledger_connection, 115)
    new_final(c, 'SECOND'); second = post_allocation(c, ledger_connection, 115)
    assert sum(D(str(row.credit)) for row in fiscal_rows(first+second) if row.account == 'AR') == D('718.39')
    assert not any(row.account in ('BANK', 'WRITE') for row in first+second)
    assert all(row[-3:] == (D(0), D(0), D(0)) for row in balances(ledger_connection)
        if row[0] in ('DEFERRED', 'TAX-ACCOUNT-0', 'ROUND'))
    # Fiscal principal is unchanged. The separate paired settlement transfers
    # the cash and write-off without changing bank/expense/VAT/income accounts.


def merged_pos_original(c, ledger_connection, *, write_off=False, collected=None):
    """Execute ordinary/cash/write-off native GL followed by actual merging."""
    c.currencies.update(BANK='SAR', BANK2='SAR', WRITE='SAR')
    source = c.advance
    source.is_pos, source.account_for_change_amount, source.change_amount = 1, None, 0
    source.write_off_account, source.write_off_cost_center = 'WRITE', 'COST'
    source.write_off_amount = 5 if write_off else 0
    source.base_write_off_amount = c.flt(source.write_off_amount*source.conversion_rate, 2)
    gross = D(str(source.grand_total))
    cash = gross-D(str(source.write_off_amount)) if collected is None else D(str(collected))
    assert 0 <= cash <= gross-D(str(source.write_off_amount)) and cash == cash.quantize(D('.01'))
    # Saved raw collection inputs precede unchanged native cash/write-off GL.
    # Keep the existing100/130 or100/125 split for the ordinary230 fixture.
    first = min(D(100), cash)
    payments = [('BANK', first), ('BANK2', cash-first)]
    source.payments = [NativeRecord(account=account, amount=float(value),
        base_amount=c.flt(float(value)*source.conversion_rate, 2))
        for account, value in payments if value]
    cached = c.runtime.get_cached_value
    c.runtime.get_cached_value = lambda dt, name, field: 'COST' if field == 'cost_center' else cached(dt, name, field)
    whole = []
    for method in ('make_customer_gl_entry', 'make_tax_gl_entries', 'make_item_gl_entries',
                   'make_precision_loss_gl_entry', 'make_pos_gl_entries', 'make_write_off_gl_entry'):
        c.methods[method](source, whole)
    c.methods['process_debit_credit_difference'](whole)
    source.set_transaction_currency_and_rate_in_gl_map(whole)
    whole = c.methods['merge_similar_entries'](whole, precision=2)
    whole = c.methods['toggle_debit_credit_if_negative'](whole)
    party_rows = [row for row in whole if row.account == 'AR']
    assert len(party_rows) == 1
    assert party_rows[0].debit_in_transaction_currency == gross
    assert party_rows[0].credit_in_transaction_currency == cash+D(str(source.write_off_amount))
    assert party_rows[0].against == 'DEFERRED'  # Display text survives the first merged row, not cash attribution.
    with ledger_connection.cursor() as cursor:
        cursor.execute('DELETE FROM `tabGL Entry` WHERE voucher_no=%s', (source.name,))
    store_gl(ledger_connection, source, whole)
    return whole


@pytest.mark.parametrize('major', [15, 16])
@pytest.mark.parametrize('currency,party', [('SAR', 'SAR'), ('USD', 'USD'), ('USD', 'SAR')])
@pytest.mark.parametrize('write_off', [False, True])
def test_native_merged_paid_original_keeps_recorded_principal_debit_separate_from_settlement_credit(
        monkeypatch, upstream16, ledger_connection, major, currency, party, write_off):
    c = setup_case(monkeypatch, upstream16, ledger_connection, major, currency=currency, party=party)
    whole = merged_pos_original(c, ledger_connection, write_off=write_off)
    old = Path(__file__).with_name('fixtures')/'advance_principal_f89da88.py'
    content = old.read_bytes()
    assert hashlib.sha256(content).hexdigest() == '4584f9e6467147021fa9ab45bbf7cdeb98f05d83ff68a4696f6004821239c4c2'
    namespace = dict(vars(release))
    exec(compile(content, 'frozen-principal/f89da88', 'exec'), namespace)
    # Exact previous function closure, not an approximation or an approved
    # financial oracle. Both native whole maps reproduce its false hold.
    with pytest.raises(release.AdvanceLedgerBudgetError, match='advance_recorded_principal_ambiguous'):
        stored = c.runtime.db.sql('SELECT * FROM `tabGL Entry` WHERE voucher_no=%s',
            (c.advance.name,), as_dict=True)
        namespace['_principal'](stored, c.advance, {'DEFERRED'}, {'TAX-ACCOUNT-0'}, {'ROUND'},
            ('cost_center', 'project', 'finance_book'))
    first = post_allocation(c, ledger_connection, 115)
    new_final(c, 'SECOND')
    second = post_allocation(c, ledger_connection, 115)
    expected_base = D('718.39') if currency == 'USD' else D(230)
    assert sum(D(str(row.credit)) for row in fiscal_rows(first+second) if row.account == 'AR') == expected_base
    assert sum(D(str(row.credit_in_transaction_currency)) for row in fiscal_rows(first+second) if row.account == 'AR') == D(230)
    assert not any(row.account in ('BANK', 'BANK2', 'WRITE') for row in first+second)
    assert all(row[-3:] == (D(0), D(0), D(0)) for row in balances(ledger_connection)
        if row[0] in ('DEFERRED', 'TAX-ACCOUNT-0', 'ROUND'))
    # The original principal proof is retained independently of the new paired
    # resource transfer. Whole outstanding/report lifecycles are separate tests.


@pytest.mark.parametrize('major', [15, 16])
@pytest.mark.parametrize('fault', ['missing-principal', 'wrong-transaction', 'negative-side', 'unpaired-cash'])
def test_merged_principal_still_requires_exact_saved_sides_and_balanced_settlement(
        monkeypatch, upstream16, ledger_connection, major, fault):
    c = setup_case(monkeypatch, upstream16, ledger_connection, major)
    merged_pos_original(c, ledger_connection)
    with ledger_connection.cursor() as cursor:
        if fault == 'missing-principal':
            cursor.execute("UPDATE `tabGL Entry` SET debit=0,debit_in_account_currency=0,debit_in_transaction_currency=0 WHERE voucher_no='ADVANCE' AND account='AR'")
        elif fault == 'wrong-transaction':
            cursor.execute("UPDATE `tabGL Entry` SET debit_in_transaction_currency=229 WHERE voucher_no='ADVANCE' AND account='AR'")
        elif fault == 'negative-side':
            cursor.execute("UPDATE `tabGL Entry` SET debit_in_account_currency=-230 WHERE voucher_no='ADVANCE' AND account='AR'")
        else:
            cursor.execute("UPDATE `tabGL Entry` SET credit=credit+1,credit_in_transaction_currency=credit_in_transaction_currency+1 WHERE voucher_no='ADVANCE' AND account='AR'")
    allocate(c, 115)
    before = [frappe._dict(account='EXISTING', debit=1, credit=1)]
    with pytest.raises(DeclaredVatError, match='recorded ledger'):
        advances.append_advance_deduction_gl_entries(c.doc, before)
    assert len(before) == 1 and before[0].account == 'EXISTING'
    assert c.runtime.log_error.call_count == 1


@pytest.mark.parametrize('change', ['missing-gl', 'amount', 'dimension', 'plan'])
def test_posted_check_rejects_native_drift_or_missing_plan_without_committing(
        monkeypatch, upstream16, ledger_connection, change):
    c = setup_case(monkeypatch, upstream16, ledger_connection, 16)
    allocate(c, 115); store_doc(ledger_connection, c.doc)
    rows = advances.append_advance_deduction_gl_entries(c.doc, [])
    if change != 'missing-gl': store_gl(ledger_connection, c.doc, rows)
    with ledger_connection.cursor() as cursor:
        if change == 'amount': cursor.execute("UPDATE `tabGL Entry` SET debit=debit+0.01,debit_in_account_currency=debit_in_account_currency+0.01 WHERE voucher_no='FINAL' AND account='DEFERRED'")
        elif change == 'dimension': cursor.execute("UPDATE `tabGL Entry` SET cost_center='REDISTRIBUTED' WHERE voucher_no='FINAL' AND account='DEFERRED'")
        elif change == 'plan': c.doc.flags.zatca_advance_ledger_plan = None
    from zatca_erpgulf.ksa_compliance.advance_ledger_budget import AdvanceLedgerBudgetError
    with pytest.raises(AdvanceLedgerBudgetError): release.verify_posted_releases(c.runtime, c.doc)


@pytest.mark.parametrize('isolation', ['REPEATABLE READ', 'READ COMMITTED'])
@pytest.mark.parametrize('funded', [False, True])
def test_second_component_reader_uses_committed_posting_after_an_old_snapshot(
        monkeypatch, upstream16, ledger_connection, connections, isolation, funded):
    c = setup_case(monkeypatch, upstream16, ledger_connection, 16)
    if funded: merged_pos_original(c, ledger_connection, write_off=True)
    ledger_connection.commit()  # Prior fixture-owned original, never a site.
    first, second = ledger_connection, connections(isolation)
    observer = connections(autocommit=True)
    with second.cursor() as cursor:
        # Give the engine-wait observation a wider fixture-only window under
        # concurrent qualification load. This is not a product retry delay.
        cursor.execute('SET SESSION innodb_lock_wait_timeout=10')
    local = threading.local(); local.connection = first
    lock_requested = threading.Event()
    def sql(statement, values, *, as_dict=False):
        with local.connection.cursor() as cursor:
            if (local.connection is second and statement ==
                    'select name from `tabSales Invoice` where name = %s for update'):
                lock_requested.set()
            cursor.execute(statement, values)
            rows = cursor.fetchall()
            if as_dict:
                fields = [column[0] for column in cursor.description]
                return [frappe._dict(zip(fields, row)) for row in rows]
            return rows
    c.runtime.db.sql = sql
    first_rows = post_allocation(c, first, 115)
    new_final(c, 'NEXT'); allocate(c, 115)
    ready, done = threading.Event(), threading.Event()
    results, errors = [], []
    def submit():
        local.connection = second
        try:
            assert sql("SELECT count(*) FROM `tabGL Entry` WHERE voucher_no='FINAL'", [])[0][0] == 0
            ready.set()
            advances.validate_sales_invoice_advance_deductions_on_submit(c.doc)
            store_doc(second, c.doc)
            rows = advances.append_advance_deduction_gl_entries(c.doc, [])
            store_gl(second, c.doc, rows)
            release.verify_posted_releases(c.runtime, c.doc)
            results.append(next(row.credit for row in rows if row.account == 'AR'))
            # Current component reads did not discard the caller's old snapshot.
            observed = sql("SELECT count(*) FROM `tabGL Entry` WHERE voucher_no='FINAL'", [])[0][0]
            assert observed == (0 if isolation == 'REPEATABLE READ' else len(first_rows))
            second.commit()
        except BaseException as error:
            errors.append(error); second.rollback()
        finally: done.set()
    worker = threading.Thread(target=submit); worker.start()
    try:
        assert ready.wait(5)
        # Starting a worker is not evidence that it has reached the lock. Native
        # validation/reference preparation can still run before that request.
        assert lock_requested.wait(5), repr(errors)
        deadline, observed = time.monotonic()+4, False
        while time.monotonic() < deadline:
            with observer.cursor() as cursor:
                cursor.execute('''SELECT count(*) FROM information_schema.INNODB_LOCK_WAITS waits
                    JOIN information_schema.INNODB_TRX requester ON requester.trx_id=waits.requesting_trx_id
                    JOIN information_schema.INNODB_TRX blocker ON blocker.trx_id=waits.blocking_trx_id
                    WHERE requester.trx_mysql_thread_id=%s AND blocker.trx_mysql_thread_id=%s''',
                    (second.thread_id(), first.thread_id()))
                observed = bool(cursor.fetchone()[0])
            if observed: break
            done.wait(.01)
        assert observed and not done.is_set(), repr(errors)
        first.commit()
        assert done.wait(5)
        assert not errors and results == [359.19]
        assert all(all(amount == 0 for amount in row[-3:]) for row in balances(first)
            if not funded or row[0] in ('DEFERRED', 'TAX-ACCOUNT-0', 'ROUND'))
        if funded:
            with first.cursor() as cursor:
                cursor.execute("SELECT sum(debit-credit),sum(debit_in_account_currency-credit_in_account_currency),sum(debit_in_transaction_currency-credit_in_transaction_currency) FROM `tabGL Entry` WHERE account='AR' AND against_voucher='ADVANCE'")
                assert cursor.fetchone() == (D(0), D(0), D(0))
    finally:
        first.rollback(); worker.join(timeout=5)
        assert not worker.is_alive()


@pytest.mark.parametrize('major', [15, 16])
def test_three_releases_preserve_document_vat_and_conserve_recorded_sar_vat(
        monkeypatch, upstream16, ledger_connection, major):
    from zatca_erpgulf.zatca_erpgulf import historical_financial_xml
    from zatca_erpgulf.zatca_erpgulf.tests.test_financial_xml_validation import validate
    c = setup_case(monkeypatch, upstream16, ledger_connection, major)
    base_vat, source_vat = [], []
    for index, gross in enumerate(('76.67', '76.67', '76.66')):
        if index: new_final(c, 'NEXT'+str(index))
        rows = post_allocation(c, ledger_connection, D(gross))
        content = historical_financial_xml.render_current_financial_xml(c.doc, runtime=c.runtime)
        validate(content, c.doc, c.records)
        base_vat.append(sum(D(str(row.debit)) for row in rows if row.account == 'TAX-ACCOUNT-0'))
        source_vat.append(D(str(c.doc.custom_zatca_advance_deduction_details[0].allocated_tax_amount)))
    assert source_vat == [D('10'), D('10'), D('10')]
    assert base_vat == [D('31.23'), D('31.24'), D('31.23')]
    assert all(all(amount == 0 for amount in row[-3:]) for row in balances(ledger_connection))
