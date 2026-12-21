"""Recorded receipt plus system FX journal over NEW owned Unix SQL only.

Native receipt/journal creator, monetary/metadata/GL, PLE and final posting bodies
execute. Source/master/ORM/insertion/status remain explicit seams. No installed
lifecycle, live site, authority API or external connection is used.
"""

from decimal import Decimal as D

import frappe
import pytest

from zatca_erpgulf.zatca_erpgulf import advance_deduction as advances, advance_ledger_release as release
from zatca_erpgulf.zatca_erpgulf.template_vat_source import DeclaredVatError
from .test_advance_ledger_release_mariadb import (
    pytestmark, isolated_server, connections, ledger_connection, setup_case, store_doc, store_gl, new_final,
)
from .test_advance_external_receipt_mariadb import owned_receipt_tables, save_receipt, bind_receipt_reads, original_cash
from .test_advance_separate_receipt_mariadb import owned_separate_dates
from .test_advance_financial_pipeline import allocate
from .test_advance_ledger_posting_mariadb import posting_doc
from .test_advance_outstanding_refresh_mariadb import stored, native_expected, final_pos
from .test_advance_account_bridge_mariadb import destination, ordinary_return
from .test_calculation_precision import upstream16
from .payment_entry_native_fixture import native_payment, qualified_payment, native_payment_rows
from .journal_exchange_native_fixture import create_native_exchange
from zatca_erpgulf.ksa_compliance.advance_ledger_budget import AdvanceLedgerBudgetError
from zatca_erpgulf.zatca_erpgulf import historical_financial_xml
from .test_financial_xml_validation import validate


JOURNAL_HEADER = ('name', 'docstatus', 'company', 'voucher_type', 'multi_currency', 'is_system_generated', 'posting_date', 'finance_book')
JOURNAL_ROW = ('name', 'parent', 'idx', 'account', 'account_currency', 'party_type', 'party',
    'cost_center', 'project', 'reference_type', 'reference_name', 'reference_detail_no', 'exchange_rate',
    'debit', 'credit', 'debit_in_account_currency', 'credit_in_account_currency')


@pytest.fixture(autouse=True)
def owned_exchange_tables(owned_separate_dates, ledger_connection):
    with ledger_connection.cursor() as cursor:
        cursor.execute('ALTER TABLE `tabGL Entry` ADD COLUMN transaction_exchange_rate decimal(21,9)')
        for table in ('Journal Entry Account', 'Journal Entry'):
            cursor.execute('DROP TABLE IF EXISTS `tab'+table+'`')
        cursor.execute('CREATE TABLE `tabJournal Entry` ('+','.join('`'+name+'` int' if name in (
            'docstatus', 'multi_currency', 'is_system_generated') else '`'+name+'` varchar(140)' for name in JOURNAL_HEADER)+',PRIMARY KEY(name)) ENGINE=InnoDB')
        money = ('exchange_rate', 'debit', 'credit', 'debit_in_account_currency', 'credit_in_account_currency')
        cursor.execute('CREATE TABLE `tabJournal Entry Account` ('+','.join('`'+name+'` decimal(21,9)' if name in money else
            '`'+name+'` int' if name == 'idx' else '`'+name+'` varchar(140)' for name in JOURNAL_ROW)+
            ',PRIMARY KEY(name),INDEX(parent)) ENGINE=InnoDB')
    ledger_connection.commit()


def save_journal(connection, journal):
    with connection.cursor() as cursor:
        cursor.execute('REPLACE INTO `tabJournal Entry` ('+','.join('`'+name+'`' for name in JOURNAL_HEADER)+
            ') VALUES ('+','.join(['%s']*len(JOURNAL_HEADER))+')', [journal.get(name) for name in JOURNAL_HEADER])
        cursor.execute('DELETE FROM `tabJournal Entry Account` WHERE parent=%s', (journal.name,))
        for row in journal.accounts:
            row.parent = journal.name
            cursor.execute('INSERT INTO `tabJournal Entry Account` ('+','.join('`'+name+'`' for name in JOURNAL_ROW)+
                ') VALUES ('+','.join(['%s']*len(JOURNAL_ROW))+')', [row.get(name) for name in JOURNAL_ROW])


def persist_native_gl(connection, doc, rows):
    doc.currency = rows[0].get('transaction_currency')
    store_gl(connection, doc, rows)
    with connection.cursor() as cursor:
        for index, row in enumerate(rows):
            cursor.execute('UPDATE `tabGL Entry` SET transaction_currency=%s,transaction_exchange_rate=%s,posting_date=%s WHERE name=%s',
                (row.get('transaction_currency'), row.get('transaction_exchange_rate'), row.get('posting_date'), doc.name+'-GL-'+str(index)))


def fx_receipt(c, connection, major, *, rate, allocated=115, separate=False, name='RECEIPT', journal_name='FX-JOURNAL'):
    payment = native_payment(c, allocated, amount=allocated, separate=separate)
    payment.name = name
    payment.source_exchange_rate = rate
    payment.base_paid_amount = payment.base_received_amount = c.flt(allocated*rate, 2)
    payment.received_amount = payment.base_received_amount
    payment.base_total_allocated_amount = payment.base_paid_amount
    for index, reference in enumerate(payment.references, start=1):
        reference.idx, reference.name = index, name+'-REFERENCE-'+str(index)
    c.account_types = {'BANK': 'Bank', 'FX': 'Expense', **({'ADVANCE-ACCOUNT': 'Payable'} if separate else {})}
    payment = qualified_payment(c, payment)
    rows = native_payment_rows(c, payment)
    save_receipt(connection, payment); bind_receipt_reads(c); persist_native_gl(connection, payment, rows)
    journal, journal_rows = create_native_exchange(c, major, payment.references[0].exchange_gain_loss,
        qualified=True, payment=payment, reference=payment.references[0], name=journal_name)
    save_journal(connection, journal); persist_native_gl(connection, journal, journal_rows)
    original = c.runtime.get_doc
    # Read a NativeRecord, not the override's posting class (no constructor/site).
    from .test_native_financial_calculation import NativeRecord
    def saved_document(dt, name=None, **options):
        if dt != 'Journal Entry': return original(dt, name, **options)
        assert options == {'for_update': True}
        headers = c.runtime.db.sql('SELECT * FROM `tabJournal Entry` WHERE name=%s FOR UPDATE', (name,), as_dict=True)
        if not headers: raise frappe.DoesNotExistError('Owned fixture journal missing')
        details = c.runtime.db.sql('SELECT * FROM `tabJournal Entry Account` WHERE parent=%s ORDER BY idx FOR UPDATE', (name,), as_dict=True)
        return NativeRecord(doctype='Journal Entry', accounts=[frappe._dict(row) for row in details], **headers[0])
    c.runtime.get_doc = saved_document
    return payment, journal


@pytest.mark.parametrize('major', [15, 16])
@pytest.mark.parametrize('rate', [2.5, 4.0])
@pytest.mark.parametrize('allocated', [115, 230])
@pytest.mark.parametrize('separate', [False, True])
@pytest.mark.parametrize('target_local', [False, True])
def test_native_realized_fx_corrects_funding_base_once_without_changing_foreign_quantity(
        monkeypatch, upstream16, ledger_connection, major, rate, allocated, separate, target_local):
    c = setup_case(monkeypatch, upstream16, ledger_connection, major)
    payment, journal = fx_receipt(c, ledger_connection, major, rate=rate, allocated=allocated, separate=separate)
    if target_local: destination(c, 'SAR')
    allocate(c, 115); store_doc(ledger_connection, c.doc)
    doc, _, _ = posting_doc(c, ledger_connection, monkeypatch); doc.make_gl_entries()
    plan = doc.flags.zatca_advance_ledger_plan[0]
    assert original_cash(plan) == D(allocated)
    assert -sum(row.transaction for part in plan.settlements for row in part.movements) == D(115)
    assert -sum(row.base for part in plan.settlements for row in part.movements) == D('359.20')
    assert stored(ledger_connection, 'ADVANCE') == native_expected(c, 'ADVANCE') == D(230-allocated)
    assert stored(ledger_connection, 'FINAL') == native_expected(c, 'FINAL', account='AR2' if target_local else 'AR') == (
        D('359.19') if target_local else D(115))
    advances.append_advance_deduction_gl_entries(doc, [])
    assert doc.flags.zatca_advance_ledger_plan[0] == plan
    release.finalize_posted_releases(c.runtime, doc)


FAULTS = ['journal-status', 'journal-type', 'journal-system', 'journal-invoice', 'journal-payment',
    'journal-index', 'journal-foreign-quantity', 'journal-local-quantity', 'reference-difference',
    'reference-index', 'missing-journal', 'missing-counterleg', 'journal-base', 'journal-currency',
    'journal-transaction', 'journal-dimension', 'journal-date', 'journal-party', 'missing-ple',
    'ple-base', 'ple-reference', 'ple-date', 'ple-party', 'ple-company', 'legacy-units', 'journal-rate',
    'different-dimension']


@pytest.mark.parametrize('fault', FAULTS)
def test_inconsistent_fx_provenance_never_extends_the_custom_map(monkeypatch, upstream16, ledger_connection, fault):
    c = setup_case(monkeypatch, upstream16, ledger_connection, 16)
    payment, journal = fx_receipt(c, ledger_connection, 16, rate=4.0)
    allocate(c, 115); store_doc(ledger_connection, c.doc)
    doc, core, _ = posting_doc(c, ledger_connection, monkeypatch)
    if fault == 'journal-status': journal.docstatus = 2
    elif fault == 'journal-type': journal.voucher_type = 'Journal Entry'
    elif fault == 'journal-system': journal.is_system_generated = 0
    elif fault == 'journal-invoice': journal.accounts[0].reference_name = 'FINAL'
    elif fault == 'journal-payment': journal.accounts[1].reference_name = 'OTHER'
    elif fault == 'journal-index': journal.accounts[0].reference_detail_no = '2'
    elif fault == 'journal-foreign-quantity': journal.accounts[0].debit_in_account_currency = 1
    elif fault == 'journal-local-quantity': journal.accounts[1].credit_in_account_currency = 1
    elif fault == 'reference-difference': payment.references[0].exchange_gain_loss = 100.79
    elif fault == 'reference-index': payment.references[0].idx = 2
    else:
        with ledger_connection.cursor() as cursor:
            if fault == 'missing-journal': cursor.execute("DELETE FROM `tabGL Entry` WHERE voucher_no='FX-JOURNAL'")
            elif fault == 'missing-counterleg': cursor.execute("DELETE FROM `tabGL Entry` WHERE voucher_no='FX-JOURNAL' AND account='FX'")
            elif fault == 'journal-base': cursor.execute("UPDATE `tabGL Entry` SET debit=debit+1 WHERE voucher_no='FX-JOURNAL' AND account='AR'")
            elif fault == 'journal-currency': cursor.execute("UPDATE `tabGL Entry` SET transaction_currency='USD' WHERE voucher_no='FX-JOURNAL'")
            elif fault == 'journal-rate': cursor.execute("UPDATE `tabGL Entry` SET transaction_exchange_rate=2 WHERE voucher_no='FX-JOURNAL'")
            elif fault == 'journal-transaction': cursor.execute("UPDATE `tabGL Entry` SET debit_in_transaction_currency=0 WHERE voucher_no='FX-JOURNAL' AND account='AR'")
            elif fault == 'journal-dimension': cursor.execute("UPDATE `tabGL Entry` SET cost_center='OTHER' WHERE voucher_no='FX-JOURNAL' AND account='AR'")
            elif fault == 'journal-date': cursor.execute("UPDATE `tabGL Entry` SET posting_date='2026-10-03' WHERE voucher_no='FX-JOURNAL' AND account='AR'")
            elif fault == 'journal-party': cursor.execute("UPDATE `tabGL Entry` SET party='OTHER' WHERE voucher_no='FX-JOURNAL' AND account='AR'")
            elif fault == 'missing-ple': cursor.execute("DELETE FROM `tabPayment Ledger Entry` WHERE voucher_no='FX-JOURNAL'")
            elif fault == 'ple-base': cursor.execute("UPDATE `tabPayment Ledger Entry` SET amount=amount+1 WHERE voucher_no='FX-JOURNAL'")
            elif fault == 'ple-reference': cursor.execute("UPDATE `tabPayment Ledger Entry` SET against_voucher_no='FINAL' WHERE voucher_no='FX-JOURNAL'")
            elif fault == 'ple-date': cursor.execute("UPDATE `tabPayment Ledger Entry` SET posting_date='2026-10-03' WHERE voucher_no='FX-JOURNAL'")
            elif fault == 'ple-party': cursor.execute("UPDATE `tabPayment Ledger Entry` SET party='OTHER' WHERE voucher_no='FX-JOURNAL'")
            elif fault == 'ple-company': cursor.execute("UPDATE `tabPayment Ledger Entry` SET company='OTHER' WHERE voucher_no='FX-JOURNAL'")
            elif fault == 'legacy-units':
                cursor.execute("UPDATE `tabGL Entry` SET transaction_currency='USD',debit_in_transaction_currency=0,credit_in_transaction_currency=0 WHERE voucher_no='FX-JOURNAL'")
            else:
                journal.accounts[0].cost_center = 'OTHER'
                cursor.execute("UPDATE `tabGL Entry` SET cost_center='OTHER' WHERE voucher_no='FX-JOURNAL' AND account='AR'")
                cursor.execute("UPDATE `tabPayment Ledger Entry` SET cost_center='OTHER' WHERE voucher_no='FX-JOURNAL'")
    save_receipt(ledger_connection, payment); save_journal(ledger_connection, journal)
    if fault == 'reference-index':
        with ledger_connection.cursor() as cursor:
            cursor.execute("UPDATE `tabPayment Entry Reference` SET idx=2 WHERE parent='RECEIPT'")
    untouched = [frappe._dict(account='EXISTING')]
    with pytest.raises(DeclaredVatError): advances.append_advance_deduction_gl_entries(doc, untouched)
    assert untouched == [frappe._dict(account='EXISTING')] and core == []


@pytest.mark.parametrize('major', [15, 16])
@pytest.mark.parametrize('separate', [False, True])
def test_two_receipts_with_opposite_realized_fx_preserve_each_recorded_journal(monkeypatch, upstream16, ledger_connection, major, separate):
    c = setup_case(monkeypatch, upstream16, ledger_connection, major)
    fx_receipt(c, ledger_connection, major, rate=4.0, separate=separate)
    fx_receipt(c, ledger_connection, major, rate=2.5, separate=separate, name='RECEIPT-2', journal_name='FX-JOURNAL-2')
    allocate(c, 115); store_doc(ledger_connection, c.doc)
    doc, _, _ = posting_doc(c, ledger_connection, monkeypatch); doc.make_gl_entries()
    plan = doc.flags.zatca_advance_ledger_plan[0]
    assert original_cash(plan) == D(230)
    assert -sum(row.base for part in plan.settlements for row in part.movements) == D('359.20')
    assert stored(ledger_connection, 'ADVANCE') == D(0) and stored(ledger_connection, 'FINAL') == D(115)


@pytest.mark.parametrize('major', [15, 16])
@pytest.mark.parametrize('self_outstanding', [False, True])
def test_return_reverses_the_funded_invoice_basis_without_reversing_realized_fx(monkeypatch, upstream16, ledger_connection, major, self_outstanding):
    c = setup_case(monkeypatch, upstream16, ledger_connection, major)
    fx_receipt(c, ledger_connection, major, rate=4.0, allocated=230)
    allocate(c, 115); final_pos(c, 115); store_doc(ledger_connection, c.doc)
    doc, _, _ = posting_doc(c, ledger_connection, monkeypatch); doc.make_gl_entries()
    c.doc = ordinary_return(c, major, self_outstanding=self_outstanding)
    final_pos(c, -57.5)
    advances.validate_sales_invoice_advance_deductions_on_submit(c.doc)
    ret, _, _ = posting_doc(c, ledger_connection, monkeypatch, install_ledger=False)
    store_doc(ledger_connection, ret); ret.make_gl_entries()
    assert sum(row.base for part in ret.flags.zatca_advance_ledger_plan[0].settlements for row in part.movements) == D('179.60')
    assert stored(ledger_connection, 'ADVANCE') == D(0)
    assert stored(ledger_connection, 'RETURN' if self_outstanding else 'FINAL') == D(0)
    with ledger_connection.cursor() as cursor:
        cursor.execute("SELECT sum(debit-credit) FROM `tabGL Entry` WHERE voucher_no='FX-JOURNAL' AND account='AR'")
        assert cursor.fetchone()[0] == D('201.61')


@pytest.mark.parametrize('major', [15, 16])
def test_fx_funding_keeps_the_current_financial_xml_byte_identical(monkeypatch, upstream16, ledger_connection, major):
    c = setup_case(monkeypatch, upstream16, ledger_connection, major)
    allocate(c, 115)
    before = historical_financial_xml.render_current_financial_xml(c.doc, runtime=c.runtime)
    fx_receipt(c, ledger_connection, major, rate=4.0)
    store_doc(ledger_connection, c.doc)
    doc, _, _ = posting_doc(c, ledger_connection, monkeypatch); doc.make_gl_entries()
    after = historical_financial_xml.render_current_financial_xml(doc, runtime=c.runtime)
    validate(after, doc, c.records)
    assert before == after


def remove_receipt_ledger(connection):
    with connection.cursor() as cursor:
        cursor.execute("DELETE FROM `tabGL Entry` WHERE voucher_no IN ('RECEIPT','FX-JOURNAL')")
        cursor.execute("DELETE FROM `tabPayment Ledger Entry` WHERE voucher_no IN ('RECEIPT','FX-JOURNAL')")


@pytest.mark.parametrize('major', [15, 16])
@pytest.mark.parametrize('isolation', ['REPEATABLE READ', 'READ COMMITTED'])
def test_current_fx_evidence_survives_an_older_source_snapshot_without_ending_it(
        monkeypatch, upstream16, ledger_connection, connections, major, isolation):
    c = setup_case(monkeypatch, upstream16, ledger_connection, major)
    first, second = ledger_connection, connections(isolation)
    active = [first]
    def sql(statement, values, *, as_dict=False):
        with active[0].cursor() as cursor:
            cursor.execute(statement, values)
            rows = cursor.fetchall()
            return [frappe._dict(zip([field[0] for field in cursor.description], row)) for row in rows] if as_dict else rows
    c.runtime.db.sql = sql
    fx_receipt(c, first, major, rate=4.0)
    allocate(c, 230)
    posting_doc(c, first, monkeypatch, connection_provider=lambda: active[0])
    first.commit()
    with second.cursor() as cursor:
        cursor.execute("SELECT debit FROM `tabJournal Entry Account` WHERE parent='FX-JOURNAL' AND account='AR'")
        assert cursor.fetchone()[0] == D('100.80')
    remove_receipt_ledger(first)
    fx_receipt(c, first, major, rate=2.5)
    c.ple_create(c.runtime.db.sql("SELECT * FROM `tabGL Entry` WHERE voucher_no IN ('RECEIPT','FX-JOURNAL')", (), as_dict=True), update_outstanding='No')
    first.commit()
    active[0] = second
    store_doc(second, c.doc)
    doc, _, _ = posting_doc(c, second, monkeypatch, install_ledger=False); doc.make_gl_entries()
    observed = next(item for item in doc.flags.zatca_advance_ledger_plan[0].collections if item.source_identity[0] == 'Payment Entry')
    assert observed.declaration[2][1][0].correction.base == D('-71.70')
    assert stored(second, 'ADVANCE') == D(0) and stored(second, 'FINAL') == D(115)
    with second.cursor() as cursor:
        cursor.execute("SELECT debit FROM `tabJournal Entry Account` WHERE parent='FX-JOURNAL' AND account='AR'")
        assert cursor.fetchone()[0] == (D('100.80') if isolation == 'REPEATABLE READ' else D(0))
    second.rollback()


@pytest.mark.parametrize('major', [15, 16])
def test_consistent_changed_receipt_and_fx_still_fail_the_posted_observation_guard(
        monkeypatch, upstream16, ledger_connection, major):
    c = setup_case(monkeypatch, upstream16, ledger_connection, major)
    fx_receipt(c, ledger_connection, major, rate=4.0)
    allocate(c, 115); store_doc(ledger_connection, c.doc)
    doc, _, _ = posting_doc(c, ledger_connection, monkeypatch); doc.make_gl_entries()
    before = doc.flags.zatca_advance_ledger_plan[0]
    remove_receipt_ledger(ledger_connection)
    fx_receipt(c, ledger_connection, major, rate=2.5)
    c.ple_create(c.runtime.db.sql("SELECT * FROM `tabGL Entry` WHERE voucher_no IN ('RECEIPT','FX-JOURNAL')", (), as_dict=True), update_outstanding='No')
    assert -sum(row.base for part in before.settlements for row in part.movements) == D('359.20')
    with pytest.raises(AdvanceLedgerBudgetError, match='advance_recorded_collection_changed'):
        release.verify_posted_releases(c.runtime, doc)
