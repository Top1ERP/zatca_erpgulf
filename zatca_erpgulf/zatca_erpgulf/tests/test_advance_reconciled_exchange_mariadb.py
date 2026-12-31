"""Reference-FX creation inside the pinned native later-reconciliation caller."""

from decimal import Decimal as D

import pytest

from .test_advance_reconciled_foreign_receipt_mariadb import (
    pytestmark, isolated_server, connections, ledger_connection, owned_report_dates,
    owned_snapshot_masters, owned_selector_headers, owned_schedules, owned_status_tables,
    owned_fee_sources, owned_full_receipts, owned_advance_payment_ledger, upstream16,
    receipt_case, observations, new_final, allocate, store_doc, posting_doc, stored,
    native_expected, original_cash, historical_financial_xml,
)
from .test_advance_exchange_receipt_mariadb import create_exchange_schema, bind_journal_reads
from .advance_receivable_native_fixture import display_queries
from .payment_reconciliation_native_fixture import reconcile
from .test_advance_payment_exchange_mariadb import reference_exchange
from .test_advance_external_receipt_mariadb import save_receipt
from .test_native_financial_calculation import NativeRecord
from zatca_erpgulf.zatca_erpgulf.advance_payment_collection import REFERENCE_FIELDS
from zatca_erpgulf.ksa_compliance.advance_ledger_budget import AdvanceLedgerBudgetError
from zatca_erpgulf.zatca_erpgulf import advance_ledger_release as release


@pytest.fixture(autouse=True)
def owned_reference_exchange(owned_advance_payment_ledger, ledger_connection):
    with ledger_connection.cursor() as cursor:
        create_exchange_schema(cursor)
    ledger_connection.commit()  # Owned DDL precedes all source vouchers.


@pytest.mark.parametrize('major', [15, 16])
@pytest.mark.parametrize('with_fee', [False, True])
@pytest.mark.parametrize('rate', [2.5, 4.0])
@pytest.mark.parametrize('initial', [0, 10])
@pytest.mark.parametrize('zero_middle', [False, True])
def test_native_reconciliation_creates_and_funds_its_reference_fx_once(
        monkeypatch, upstream16, ledger_connection, major, with_fee, rate, initial, zero_middle):
    c, target, payment, rows = receipt_case(monkeypatch, upstream16, ledger_connection,
        major, 'USD', amount=initial, with_fee=with_fee, gross=40, merge_native=True,
        bank_received=60, party_rate=rate)
    with display_queries(c, monkeypatch):
        if initial: reference_exchange(c, ledger_connection, major, payment, 'PREVIOUS-REFERENCE-FX')
    if zero_middle:
        # A retained zero reference has no money/GL. Native cleanup removes it
        # after appending the new allocation and keeps the new row's actual idx.
        zero = NativeRecord(**({field: None for field in REFERENCE_FIELDS} | dict(
            name='RETAINED-ZERO', idx=len(payment.references)+1, reference_doctype='Sales Invoice',
            reference_name=c.advance.name, allocated_amount=0, exchange_gain_loss=0,
            exchange_rate=c.advance.conversion_rate)))
        payment.references.append(zero)
        save_receipt(ledger_connection, payment)
    before = c.runtime.db.sql('SELECT * FROM `tabGL Entry` WHERE voucher_no=%s ORDER BY name', [payment.name], as_dict=True)
    with display_queries(c, monkeypatch):
        reconcile(c, ledger_connection, payment, major, amount=5, exchange_journal_name='NATIVE-RECONCILE-FX')
        bind_journal_reads(c)
        result = observations(c)
    assert len(result) == 1
    declaration = {item[0] for item in result[0].declaration[2:]}
    assert declaration >= {'exchange', 'payment_exchange', 'native_reconciliation'}
    assert -sum(row.transaction for part in result[0].parts for row in part.movements) == initial+5
    assert -sum(row.base for part in result[0].parts for row in part.movements) == D('15.62')+(D('31.23') if initial else 0)
    assert [row.idx for row in payment.references] == ([1] if initial else [])+[initial//10+1+int(zero_middle)]
    journals, = c.runtime.db.sql('SELECT COUNT(*) FROM `tabJournal Entry`', ())
    assert journals[0] == 1+bool(initial)
    new_final(c, 'AFTER-RECONCILIATION-FX')
    allocate(c, 115)
    store_doc(ledger_connection, c.doc)
    xml = historical_financial_xml.render_current_financial_xml(c.doc, runtime=c.runtime)
    doc, core, unused = posting_doc(c, ledger_connection, monkeypatch, install_ledger=False)
    with display_queries(c, monkeypatch): doc.make_gl_entries()
    assert original_cash(doc.flags.zatca_advance_ledger_plan[0]) == initial+5
    assert stored(ledger_connection, 'ADVANCE') == native_expected(c, 'ADVANCE') == 0
    assert stored(ledger_connection, doc.name) == native_expected(c, doc.name) == 225-initial
    assert historical_financial_xml.render_current_financial_xml(doc, runtime=c.runtime) == xml
    assert c.runtime.db.sql('SELECT * FROM `tabGL Entry` WHERE voucher_no=%s ORDER BY name', [payment.name], as_dict=True) == before


@pytest.mark.parametrize('major', [15, 16])
@pytest.mark.parametrize('with_fee', [False, True])
@pytest.mark.parametrize('rate', [2.5, 4.0])
def test_native_repeated_reconciliation_deduplicates_old_journals_and_releases_only_new_cash(
        monkeypatch, upstream16, ledger_connection, major, with_fee, rate):
    c, target, payment, rows = receipt_case(monkeypatch, upstream16, ledger_connection,
        major, 'USD', amount=0, with_fee=with_fee, gross=40, merge_native=True,
        bank_received=60, party_rate=rate)
    before = c.runtime.db.sql('SELECT * FROM `tabGL Entry` WHERE voucher_no=%s ORDER BY name', [payment.name], as_dict=True)
    with display_queries(c, monkeypatch):
        reconcile(c, ledger_connection, payment, major, amount=5, exchange_journal_name='FIRST-NATIVE-FX')
        bind_journal_reads(c)
    new_final(c, 'FIRST-RECONCILED-FX-FINAL')
    allocate(c, D('57.50'))
    store_doc(ledger_connection, c.doc)
    first, core, unused = posting_doc(c, ledger_connection, monkeypatch, install_ledger=False)
    with display_queries(c, monkeypatch): first.make_gl_entries()
    first_journal = c.runtime.db.sql("SELECT * FROM `tabGL Entry` WHERE voucher_no='FIRST-NATIVE-FX' ORDER BY name", (), as_dict=True)
    with display_queries(c, monkeypatch):
        reconcile(c, ledger_connection, payment, major, amount=3, exchange_journal_name='SECOND-NATIVE-FX')
        result = observations(c)
    assert -sum(row.transaction for item in result for part in item.parts for row in part.movements) == 8
    assert -sum(row.base for item in result for part in item.parts for row in part.movements) == D('24.99')
    journals, = c.runtime.db.sql('SELECT COUNT(*) FROM `tabJournal Entry`', ())
    assert journals[0] == 2
    assert c.runtime.db.sql("SELECT * FROM `tabGL Entry` WHERE voucher_no='FIRST-NATIVE-FX' ORDER BY name", (), as_dict=True) == first_journal
    new_final(c, 'SECOND-RECONCILED-FX-FINAL')
    allocate(c, D('57.50'))
    store_doc(ledger_connection, c.doc)
    second, core, unused = posting_doc(c, ledger_connection, monkeypatch, install_ledger=False)
    xml = historical_financial_xml.render_current_financial_xml(second, runtime=c.runtime)
    with display_queries(c, monkeypatch): second.make_gl_entries()
    plan = second.flags.zatca_advance_ledger_plan[0]
    assert original_cash(plan) == 8
    assert -sum(row.transaction for part in plan.settlements for row in part.movements) == 3
    assert -sum(row.base for part in plan.settlements for row in part.movements) == D('9.37')
    assert stored(ledger_connection, 'ADVANCE') == native_expected(c, 'ADVANCE') == 0
    assert stored(ledger_connection, first.name) == native_expected(c, first.name) == 225
    assert stored(ledger_connection, second.name) == native_expected(c, second.name) == 227
    assert historical_financial_xml.render_current_financial_xml(second, runtime=c.runtime) == xml
    assert c.runtime.db.sql('SELECT * FROM `tabGL Entry` WHERE voucher_no=%s ORDER BY name', [payment.name], as_dict=True) == before


FAULTS = ('reference-difference', 'journal-invoice', 'journal-payment', 'journal-index',
    'missing-journal-ple', 'journal-base', 'saved-reference-index', 'payment-ple-base')


@pytest.mark.parametrize('major', [15, 16])
@pytest.mark.parametrize('fault', FAULTS)
def test_native_reconciled_fx_cannot_hide_a_changed_reference_or_ledger(
        monkeypatch, upstream16, ledger_connection, major, fault):
    c, target, payment, rows = receipt_case(monkeypatch, upstream16, ledger_connection,
        major, 'USD', amount=0, with_fee=True, gross=40, merge_native=True,
        bank_received=60, party_rate=4)
    with display_queries(c, monkeypatch):
        reconcile(c, ledger_connection, payment, major, amount=5, exchange_journal_name='CHECKED-NATIVE-FX')
        bind_journal_reads(c)
        assert len(observations(c)) == 1
    with ledger_connection.cursor() as cursor:
        if fault == 'reference-difference': cursor.execute('UPDATE `tabPayment Entry Reference` SET exchange_gain_loss=exchange_gain_loss+.01 WHERE parent=%s', [payment.name])
        elif fault == 'journal-invoice': cursor.execute("UPDATE `tabJournal Entry Account` SET reference_name='OTHER' WHERE reference_type='Sales Invoice'")
        elif fault == 'journal-payment': cursor.execute("UPDATE `tabJournal Entry Account` SET reference_name='OTHER' WHERE reference_type='Payment Entry'")
        elif fault == 'journal-index': cursor.execute("UPDATE `tabJournal Entry Account` SET reference_detail_no='2'")
        elif fault == 'missing-journal-ple': cursor.execute("DELETE FROM `tabPayment Ledger Entry` WHERE voucher_type='Journal Entry'")
        elif fault == 'journal-base': cursor.execute("UPDATE `tabGL Entry` SET debit=debit+.01 WHERE voucher_type='Journal Entry' AND account='AR'")
        elif fault == 'saved-reference-index': cursor.execute('UPDATE `tabPayment Entry Reference` SET idx=2 WHERE parent=%s', [payment.name])
        elif fault == 'payment-ple-base': cursor.execute("UPDATE `tabPayment Ledger Entry` SET amount=amount-.01 WHERE voucher_no=%s AND against_voucher_type='Sales Invoice'", [payment.name])
        assert cursor.rowcount > 0
    def snapshot():
        return [c.runtime.db.sql('SELECT * FROM `tab'+table+'` ORDER BY name', (), as_dict=True) for table in
            ('Payment Entry', 'Payment Entry Reference', 'Journal Entry', 'Journal Entry Account',
                'GL Entry', 'Payment Ledger Entry', 'Sales Invoice')]
    before = snapshot()
    with display_queries(c, monkeypatch), pytest.raises(AdvanceLedgerBudgetError): observations(c)
    assert snapshot() == before


@pytest.mark.parametrize('major', [15, 16])
def test_posted_native_reconciliation_still_rechecks_its_linked_journal(
        monkeypatch, upstream16, ledger_connection, major):
    c, target, payment, rows = receipt_case(monkeypatch, upstream16, ledger_connection,
        major, 'USD', amount=0, with_fee=True, gross=40, merge_native=True,
        bank_received=60, party_rate=4)
    with display_queries(c, monkeypatch):
        reconcile(c, ledger_connection, payment, major, amount=5, exchange_journal_name='POSTED-NATIVE-FX')
        bind_journal_reads(c)
    new_final(c, 'POSTED-RECONCILED-FX-FINAL')
    allocate(c, 115)
    store_doc(ledger_connection, c.doc)
    doc, core, unused = posting_doc(c, ledger_connection, monkeypatch, install_ledger=False)
    with display_queries(c, monkeypatch): doc.make_gl_entries()
    with ledger_connection.cursor() as cursor:
        cursor.execute("UPDATE `tabJournal Entry` SET docstatus=2 WHERE name='POSTED-NATIVE-FX'")
        assert cursor.rowcount == 1
    with display_queries(c, monkeypatch), pytest.raises(AdvanceLedgerBudgetError):
        release.verify_posted_releases(c.runtime, doc)
