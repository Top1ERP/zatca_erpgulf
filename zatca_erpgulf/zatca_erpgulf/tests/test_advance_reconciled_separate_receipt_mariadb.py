"""Native later reconciliation against a separately booked Customer advance."""

from decimal import Decimal as D

import pytest
import frappe

from .test_advance_reconciled_receipt_mariadb import (
    pytestmark, isolated_server, connections, ledger_connection, owned_report_dates,
    owned_snapshot_masters, owned_selector_headers, owned_schedules, owned_status_tables,
    owned_fee_sources, owned_full_receipts, owned_advance_payment_ledger, upstream16,
    receipt_case, observations, new_final, allocate, store_doc, posting_doc, stored,
    native_expected, original_cash, historical_financial_xml,
)
from .advance_receivable_native_fixture import display_queries
from .payment_reconciliation_native_fixture import reconcile
from .test_advance_exchange_receipt_mariadb import create_exchange_schema, bind_journal_reads
from zatca_erpgulf.zatca_erpgulf import advance_ledger_release as release
from zatca_erpgulf.ksa_compliance.advance_ledger_budget import AdvanceLedgerBudgetError


@pytest.fixture(autouse=True)
def owned_reference_exchange(owned_advance_payment_ledger, ledger_connection):
    with ledger_connection.cursor() as cursor:
        create_exchange_schema(cursor)
        cursor.execute('ALTER TABLE `tabPayment Entry` ADD COLUMN region varchar(140)')
        cursor.execute('ALTER TABLE `tabPayment Ledger Entry` ADD COLUMN IF NOT EXISTS region varchar(140)')
    ledger_connection.commit()  # Owned DDL precedes source vouchers.


@pytest.mark.parametrize('major', [15, 16])
@pytest.mark.parametrize('currency,received', [('SAR', None), ('USD', None), ('USD', 100), ('USD', 150)])
@pytest.mark.parametrize('initial', [0, 10])
@pytest.mark.parametrize('with_fee', [False, True])
def test_native_separate_reconciliation_appends_only_new_pairs_and_funds_current_original(
        monkeypatch, upstream16, ledger_connection, major, currency, received, initial, with_fee):
    c, target, payment, rows = receipt_case(monkeypatch, upstream16, ledger_connection,
        major, currency, amount=initial, with_fee=with_fee, gross=40, merge_native=True, separate=True, bank_received=received)
    before = c.runtime.db.sql('SELECT * FROM `tabGL Entry` WHERE voucher_no=%s ORDER BY name', [payment.name], as_dict=True)
    with display_queries(c, monkeypatch):
        reconcile(c, ledger_connection, payment, major, amount=5)
        result = observations(c)
    after = c.runtime.db.sql('SELECT * FROM `tabGL Entry` WHERE voucher_no=%s ORDER BY name', [payment.name], as_dict=True)
    names = {row.name for row in before}
    assert [row for row in after if row.name in names] == before
    assert len(after) == len(before)+2
    assert len(result) == 1 and result[0].declaration[0] == 'separate'
    assert -sum(row.transaction for part in result[0].parts for row in part.movements) == initial+5
    new_final(c, 'AFTER-SEPARATE-RECONCILIATION')
    allocate(c, 115)
    store_doc(ledger_connection, c.doc)
    xml = historical_financial_xml.render_current_financial_xml(c.doc, runtime=c.runtime)
    doc, core, unused = posting_doc(c, ledger_connection, monkeypatch, install_ledger=False)
    with display_queries(c, monkeypatch): doc.make_gl_entries()
    assert original_cash(doc.flags.zatca_advance_ledger_plan[0]) == initial+5
    assert stored(ledger_connection, 'ADVANCE') == native_expected(c, 'ADVANCE') == 0
    assert stored(ledger_connection, doc.name) == native_expected(c, doc.name) == 225-initial
    assert historical_financial_xml.render_current_financial_xml(doc, runtime=c.runtime) == xml
    assert c.runtime.db.sql('SELECT * FROM `tabGL Entry` WHERE voucher_no=%s ORDER BY name', [payment.name], as_dict=True) == after


@pytest.mark.parametrize('major', [15, 16])
@pytest.mark.parametrize('with_fee', [False, True])
@pytest.mark.parametrize('rate', [2.5, 4.0, 2.765432, 4.123456])
def test_separate_native_reference_fx_and_retained_credit_fund_the_original_once(
        monkeypatch, upstream16, ledger_connection, major, with_fee, rate):
    c, target, payment, rows = receipt_case(monkeypatch, upstream16, ledger_connection,
        major, 'USD', amount=0, with_fee=with_fee, gross=40, merge_native=True,
        separate=True, bank_received=60, party_rate=rate)
    before = c.runtime.db.sql('SELECT * FROM `tabGL Entry` WHERE voucher_no=%s ORDER BY name', [payment.name], as_dict=True)
    with display_queries(c, monkeypatch):
        reconcile(c, ledger_connection, payment, major, amount=5, exchange_journal_name='SEPARATE-NATIVE-FX')
        bind_journal_reads(c)
        result = observations(c)
    assert len(result) == 1
    if rate in (2.765432, 4.123456):
        assert 'separate_retained_units' in {row[0] for row in result[0].declaration[3:]}
    assert -sum(row.transaction for part in result[0].parts for row in part.movements) == 5
    assert -sum(row.base for part in result[0].parts for row in part.movements) == D('15.62')
    new_final(c, 'AFTER-SEPARATE-RECONCILED-FX')
    allocate(c, 115)
    store_doc(ledger_connection, c.doc)
    xml = historical_financial_xml.render_current_financial_xml(c.doc, runtime=c.runtime)
    doc, core, unused = posting_doc(c, ledger_connection, monkeypatch, install_ledger=False)
    with display_queries(c, monkeypatch): doc.make_gl_entries()
    assert original_cash(doc.flags.zatca_advance_ledger_plan[0]) == 5
    assert stored(ledger_connection, 'ADVANCE') == native_expected(c, 'ADVANCE') == 0
    assert stored(ledger_connection, doc.name) == native_expected(c, doc.name) == 225
    assert historical_financial_xml.render_current_financial_xml(doc, runtime=c.runtime) == xml
    old_names = {row.name for row in before}
    after = c.runtime.db.sql('SELECT * FROM `tabGL Entry` WHERE voucher_no=%s ORDER BY name', [payment.name], as_dict=True)
    assert [row for row in after if row.name in old_names] == before


@pytest.mark.parametrize('major', [15, 16])
@pytest.mark.parametrize('currency', ['SAR', 'USD'])
@pytest.mark.parametrize('with_fee', [False, True])
def test_separate_native_reconciliation_after_a_partial_final_moves_only_new_cash(
        monkeypatch, upstream16, ledger_connection, major, currency, with_fee):
    c, target, payment, rows = receipt_case(monkeypatch, upstream16, ledger_connection,
        major, currency, amount=0, with_fee=with_fee, gross=40, merge_native=True, separate=True)
    with display_queries(c, monkeypatch): reconcile(c, ledger_connection, payment, major, amount=5)
    new_final(c, 'FIRST-SEPARATE-RECONCILED')
    allocate(c, D('57.50'))
    store_doc(ledger_connection, c.doc)
    first, core, unused = posting_doc(c, ledger_connection, monkeypatch, install_ledger=False)
    with display_queries(c, monkeypatch): first.make_gl_entries()
    before = c.runtime.db.sql('SELECT * FROM `tabGL Entry` WHERE voucher_no=%s ORDER BY name', [payment.name], as_dict=True)
    with display_queries(c, monkeypatch): reconcile(c, ledger_connection, payment, major, amount=3)
    new_final(c, 'SECOND-SEPARATE-RECONCILED')
    allocate(c, D('57.50'))
    store_doc(ledger_connection, c.doc)
    second, core, unused = posting_doc(c, ledger_connection, monkeypatch, install_ledger=False)
    xml = historical_financial_xml.render_current_financial_xml(second, runtime=c.runtime)
    with display_queries(c, monkeypatch): second.make_gl_entries()
    plan = second.flags.zatca_advance_ledger_plan[0]
    assert original_cash(plan) == 8
    assert -sum(row.transaction for part in plan.settlements for row in part.movements) == 3
    assert -sum(row.base for part in plan.settlements for row in part.movements) == (3 if currency == 'SAR' else D('9.37'))
    assert stored(ledger_connection, 'ADVANCE') == native_expected(c, 'ADVANCE') == 0
    assert stored(ledger_connection, first.name) == native_expected(c, first.name) == 225
    assert stored(ledger_connection, second.name) == native_expected(c, second.name) == 227
    assert historical_financial_xml.render_current_financial_xml(second, runtime=c.runtime) == xml
    old_names = {row.name for row in before}
    after = c.runtime.db.sql('SELECT * FROM `tabGL Entry` WHERE voucher_no=%s ORDER BY name', [payment.name], as_dict=True)
    assert [row for row in after if row.name in old_names] == before


FAULTS = ('old-own-quantity', 'old-own-and-ple-quantity', 'header-quantity', 'all-quantities',
    'compensated-pair-base', 'reference-order', 'reference-date', 'header-rate',
    'bank-transaction', 'parent-dimension', 'old-date', 'current-ple-state')


@pytest.mark.parametrize('major', [15, 16])
@pytest.mark.parametrize('fault', FAULTS)
def test_separate_retained_credit_is_not_a_current_header_or_ledger_mismatch_bypass(
        monkeypatch, upstream16, ledger_connection, major, fault):
    c, target, payment, rows = receipt_case(monkeypatch, upstream16, ledger_connection,
        major, 'USD', amount=10, with_fee=True, gross=40, merge_native=True, separate=True)
    with display_queries(c, monkeypatch):
        reconcile(c, ledger_connection, payment, major, amount=5)
        assert len(observations(c)) == 1
    with ledger_connection.cursor() as cursor:
        if fault in ('old-own-quantity', 'old-own-and-ple-quantity', 'all-quantities'):
            cursor.execute("SELECT name FROM `tabGL Entry` WHERE voucher_no=%s AND account='ADVANCE-ACCOUNT' AND voucher_detail_no IS NULL ORDER BY name LIMIT 1", [payment.name])
            name, = cursor.fetchone()
            cursor.execute('UPDATE `tabGL Entry` SET credit_in_account_currency=credit_in_account_currency+.000000001 WHERE name=%s', [name])
            assert cursor.rowcount == 1
        if fault in ('old-own-and-ple-quantity', 'all-quantities'):
            cursor.execute("SELECT name FROM `tabPayment Ledger Entry` WHERE voucher_no=%s AND account='ADVANCE-ACCOUNT' AND voucher_detail_no IS NULL ORDER BY name LIMIT 1", [payment.name])
            name, = cursor.fetchone()
            cursor.execute('UPDATE `tabPayment Ledger Entry` SET amount_in_account_currency=amount_in_account_currency+.000000001 WHERE name=%s', [name])
            assert cursor.rowcount == 1
        if fault in ('header-quantity', 'all-quantities'):
            cursor.execute('UPDATE `tabPayment Entry` SET unallocated_amount=unallocated_amount+.000000001 WHERE name=%s', [payment.name])
        elif fault == 'compensated-pair-base':
            for reference, delta in zip(payment.references, (D('.01'), -D('.01'))):
                cursor.execute("UPDATE `tabGL Entry` SET credit=credit+%s WHERE voucher_no=%s AND account='AR' AND voucher_detail_no=%s", [delta, payment.name, reference.name])
                assert cursor.rowcount == 1
                cursor.execute("UPDATE `tabGL Entry` SET debit=debit+%s WHERE voucher_no=%s AND account='ADVANCE-ACCOUNT' AND voucher_detail_no=%s", [delta, payment.name, reference.name])
                assert cursor.rowcount == 1
                cursor.execute('UPDATE `tabPayment Ledger Entry` SET amount=amount-%s WHERE voucher_no=%s AND voucher_detail_no=%s', [delta, payment.name, reference.name])
                assert cursor.rowcount == 2
        elif fault == 'reference-order': cursor.execute('UPDATE `tabPayment Entry Reference` SET idx=3-idx WHERE parent=%s', [payment.name])
        elif fault == 'reference-date': cursor.execute("UPDATE `tabPayment Entry Reference` SET reconcile_effect_on='2026-10-11' WHERE parent=%s", [payment.name])
        elif fault == 'header-rate': cursor.execute('UPDATE `tabPayment Entry` SET source_exchange_rate=4 WHERE name=%s', [payment.name])
        elif fault == 'bank-transaction': cursor.execute("UPDATE `tabGL Entry` SET debit_in_transaction_currency=debit_in_transaction_currency+.01 WHERE voucher_no=%s AND account='BANK'", [payment.name])
        elif fault == 'parent-dimension': cursor.execute("UPDATE `tabPayment Entry` SET cost_center='OTHER' WHERE name=%s", [payment.name])
        elif fault == 'old-date': cursor.execute("UPDATE `tabGL Entry` SET posting_date='2026-10-11' WHERE voucher_no=%s AND account='ADVANCE-ACCOUNT' AND voucher_detail_no IS NULL", [payment.name])
        elif fault == 'current-ple-state': cursor.execute('UPDATE `tabPayment Ledger Entry` SET docstatus=0 WHERE voucher_no=%s', [payment.name])
    def snapshot():
        return [c.runtime.db.sql('SELECT * FROM `tab'+table+'` ORDER BY name', (), as_dict=True) for table in
            ('Payment Entry', 'Payment Entry Reference', 'GL Entry', 'Payment Ledger Entry', 'Sales Invoice')]
    before = snapshot()
    with display_queries(c, monkeypatch), pytest.raises(AdvanceLedgerBudgetError): observations(c)
    assert snapshot() == before


@pytest.mark.parametrize('major', [15, 16])
def test_posted_separate_reconciliation_rechecks_the_current_native_header(monkeypatch, upstream16, ledger_connection, major):
    c, target, payment, rows = receipt_case(monkeypatch, upstream16, ledger_connection,
        major, 'USD', amount=0, with_fee=True, gross=40, merge_native=True, separate=True)
    with display_queries(c, monkeypatch): reconcile(c, ledger_connection, payment, major, amount=5)
    new_final(c, 'POSTED-SEPARATE-RECONCILED')
    allocate(c, 115)
    store_doc(ledger_connection, c.doc)
    doc, core, unused = posting_doc(c, ledger_connection, monkeypatch, install_ledger=False)
    with display_queries(c, monkeypatch): doc.make_gl_entries()
    with ledger_connection.cursor() as cursor:
        cursor.execute('UPDATE `tabPayment Entry` SET unallocated_amount=unallocated_amount+.000000001 WHERE name=%s', [payment.name])
        assert cursor.rowcount == 1
    with display_queries(c, monkeypatch), pytest.raises(AdvanceLedgerBudgetError):
        release.verify_posted_releases(c.runtime, doc)


@pytest.mark.parametrize('major', [15, 16])
@pytest.mark.parametrize('corrupt', [False, True])
def test_native_separate_reconciliation_retains_declared_custom_dimensions_through_final_posting(
        monkeypatch, upstream16, ledger_connection, major, corrupt):
    c, target, payment, rows = receipt_case(monkeypatch, upstream16, ledger_connection,
        major, 'USD', amount=0, with_fee=True, gross=40, merge_native=True, separate=True)
    # Historical regional source rows are a declared owned-SQL setup seam.
    # Subsequent clearing/PLE/final rows execute the actual native dimension
    # builders and the explicit current metadata/ORM field services below.
    from .advance_payment_ledger_fixture import PLE_FIELDS
    c.payment_ledger_fields = (*PLE_FIELDS, 'region')
    c.receipt_extra_fields = ('region',)
    original_all = c.runtime.get_all
    c.runtime.get_all = lambda dt, **options: ([frappe._dict(fieldname='region')]
        if dt == 'Accounting Dimension' else original_all(dt, **options))
    c.methods['get_dimensions'] = lambda: ([frappe._dict(fieldname='region')], [])
    c.methods['get_accounting_dimensions'] = lambda **options: ['region']
    for doc in (c.advance, c.doc, payment):
        doc.region = 'NORTH'
        for item in doc.get('items') or (): item.region = 'NORTH'
    with ledger_connection.cursor() as cursor:
        cursor.execute("UPDATE `tabGL Entry` SET region='NORTH'")
        cursor.execute("UPDATE `tabPayment Ledger Entry` SET region='NORTH'")
        cursor.execute("UPDATE `tabPayment Entry` SET region='NORTH' WHERE name=%s", [payment.name])
    with display_queries(c, monkeypatch):
        reconcile(c, ledger_connection, payment, major, amount=5)
        observed = observations(c)
    assert all(dict(row.key.dimensions)['region'] == 'NORTH'
        for item in observed for part in item.parts for row in part.movements)
    if corrupt:
        with ledger_connection.cursor() as cursor:
            cursor.execute("UPDATE `tabPayment Ledger Entry` SET region='SOUTH' WHERE voucher_no=%s AND voucher_detail_no=%s",
                [payment.name, payment.references[-1].name])
            assert cursor.rowcount == 2
        with display_queries(c, monkeypatch), pytest.raises(AdvanceLedgerBudgetError): observations(c)
        return
    new_final(c, 'REGIONAL-SEPARATE-RECONCILIATION')
    allocate(c, 115)
    store_doc(ledger_connection, c.doc)
    doc, core, unused = posting_doc(c, ledger_connection, monkeypatch, install_ledger=False)
    xml = historical_financial_xml.render_current_financial_xml(doc, runtime=c.runtime)
    with display_queries(c, monkeypatch): doc.make_gl_entries()
    assert original_cash(doc.flags.zatca_advance_ledger_plan[0]) == 5
    assert stored(ledger_connection, 'ADVANCE') == native_expected(c, 'ADVANCE') == 0
    assert stored(ledger_connection, doc.name) == native_expected(c, doc.name) == 225
    assert historical_financial_xml.render_current_financial_xml(doc, runtime=c.runtime) == xml
