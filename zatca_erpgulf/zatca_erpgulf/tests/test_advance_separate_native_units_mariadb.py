"""Actual separate-account native amounts, fee roles and nonfunding precision."""

from decimal import Decimal as D
import pytest

from .test_advance_dunning_collection_mariadb import (
    pytestmark, isolated_server, connections, ledger_connection, owned_report_dates,
    owned_snapshot_masters, owned_selector_headers, owned_schedules, owned_status_tables,
    owned_fee_sources, owned_full_receipts, upstream16, receipt_case, observations,
    new_final, allocate, store_doc, posting_doc, stored, native_expected, original_cash, refund_receipt,
)
from .advance_receivable_native_fixture import display_queries
from .test_advance_payment_exchange_mariadb import (
    change_deductions, owned_reference_exchange, reference_exchange, bind_journal_reads,
)
from zatca_erpgulf.zatca_erpgulf import historical_financial_xml, advance_ledger_release as release
from zatca_erpgulf.ksa_compliance.advance_ledger_budget import AdvanceLedgerBudgetError


@pytest.mark.parametrize('major', [15, 16])
@pytest.mark.parametrize('currency', ['SAR', 'USD'])
@pytest.mark.parametrize('with_fee', [False, True])
@pytest.mark.parametrize('refund', [False, True])
def test_native_separate_own_credit_and_fees_never_expand_original_funding(
        monkeypatch, upstream16, ledger_connection, major, currency, with_fee, refund):
    c, target, payment, rows = receipt_case(monkeypatch, upstream16, ledger_connection,
        major, currency, with_fee=with_fee, gross=20, separate=True)
    with display_queries(c, monkeypatch):
        if refund: refund_receipt(c, ledger_connection, target, payment, major)
        result = observations(c)
    assert len(result) == (2 if refund else 1)
    movements = [row for item in result for part in item.parts for row in part.movements]
    assert -sum(row.transaction for row in movements) == (0 if refund else 10)
    assert -sum(row.base for row in movements) == (0 if refund else 10 if currency == 'SAR' else D('31.23'))
    assert_joined_final(c, ledger_connection, monkeypatch, refunded=refund)


def assert_joined_final(c, connection, monkeypatch, *, refunded=False):
    before_gl = c.runtime.db.sql('SELECT * FROM `tabGL Entry` ORDER BY name', (), as_dict=True)
    new_final(c, 'SEPARATE-NATIVE')
    allocate(c, 115)
    store_doc(connection, c.doc)
    before_xml = historical_financial_xml.render_current_financial_xml(c.doc, runtime=c.runtime)
    doc, core, unused = posting_doc(c, connection, monkeypatch, install_ledger=False)
    with display_queries(c, monkeypatch): doc.make_gl_entries()
    assert original_cash(doc.flags.zatca_advance_ledger_plan[0]) == (0 if refunded else 10)
    assert stored(connection, 'ADVANCE') == native_expected(c, 'ADVANCE') == 0
    assert stored(connection, doc.name) == native_expected(c, doc.name) == (230 if refunded else 220)
    assert historical_financial_xml.render_current_financial_xml(doc, runtime=c.runtime) == before_xml
    assert c.runtime.db.sql('SELECT * FROM `tabGL Entry` WHERE voucher_no!=%s ORDER BY name', [doc.name], as_dict=True) == before_gl
    return doc


@pytest.mark.parametrize('major', [15, 16])
@pytest.mark.parametrize('with_fee', [False, True])
@pytest.mark.parametrize('received', [50, 80])
@pytest.mark.parametrize('refund', [False, True])
def test_native_separate_fx_and_fee_counterlegs_stay_outside_original_cash(
        monkeypatch, upstream16, ledger_connection, major, with_fee, received, refund):
    c, target, payment, rows = receipt_case(monkeypatch, upstream16, ledger_connection,
        major, 'USD', with_fee=with_fee, gross=20, bank_received=received, separate=True)
    with display_queries(c, monkeypatch):
        if refund: refund_receipt(c, ledger_connection, target, payment, major)
        result = observations(c)
    assert all(item.declaration[0] == 'separate' and item.declaration[-1][0] == 'payment_exchange' for item in result)
    assert all(('dunning_fees' in {row[0] for row in item.declaration[3:]}) == with_fee for item in result)
    assert_joined_final(c, ledger_connection, monkeypatch, refunded=refund)


FAULTS = ('own-gl-quantity', 'own-ple-quantity', 'compensated-own-quantity', 'header-unallocated',
    'header-quote', 'bank-quantity', 'clearing-date', 'clearing-reference-account', 'clearing-pair',
    'clearing-ple-account', 'fee-owner', 'fee-unknown', 'fx-amount', 'fx-transaction', 'fx-role')


@pytest.mark.parametrize('major', [15, 16])
@pytest.mark.parametrize('fault', FAULTS)
def test_separate_native_evidence_conflicts_hold_before_any_funding_write(
        monkeypatch, upstream16, ledger_connection, major, fault):
    c, target, payment, rows = receipt_case(monkeypatch, upstream16, ledger_connection,
        major, 'USD', with_fee=True, gross=20, bank_received=50, separate=True)
    with ledger_connection.cursor() as cursor:
        if fault in ('own-gl-quantity', 'compensated-own-quantity'):
            cursor.execute("UPDATE `tabGL Entry` SET credit_in_account_currency=credit_in_account_currency+.000000001 WHERE voucher_no=%s AND account='ADVANCE-ACCOUNT' AND voucher_detail_no IS NULL AND credit>0", [payment.name])
        if fault in ('own-ple-quantity', 'compensated-own-quantity'):
            cursor.execute("UPDATE `tabPayment Ledger Entry` SET amount_in_account_currency=amount_in_account_currency+.000000001 WHERE voucher_no=%s AND account='ADVANCE-ACCOUNT' AND voucher_detail_no IS NULL AND amount>0", [payment.name])
        elif fault == 'header-unallocated': cursor.execute('UPDATE `tabPayment Entry` SET unallocated_amount=unallocated_amount+.000000001 WHERE name=%s', [payment.name])
        elif fault == 'header-quote': cursor.execute('UPDATE `tabPayment Entry` SET paid_amount=21 WHERE name=%s', [payment.name])
        elif fault == 'bank-quantity': cursor.execute("UPDATE `tabGL Entry` SET debit_in_account_currency=debit_in_account_currency+.000000001 WHERE voucher_no=%s AND account='BANK'", [payment.name])
        elif fault == 'clearing-date': cursor.execute("UPDATE `tabGL Entry` SET posting_date='2026-10-11' WHERE voucher_no=%s AND account='AR'", [payment.name])
        elif fault == 'clearing-reference-account': cursor.execute("UPDATE `tabPayment Entry Reference` SET account='BANK' WHERE parent=%s", [payment.name])
        elif fault == 'clearing-pair': cursor.execute("UPDATE `tabGL Entry` SET debit=debit+.01,debit_in_account_currency=debit_in_account_currency+.01,debit_in_transaction_currency=debit_in_transaction_currency+.01 WHERE voucher_no=%s AND account='ADVANCE-ACCOUNT' AND voucher_detail_no IS NOT NULL", [payment.name])
        elif fault == 'clearing-ple-account': cursor.execute("UPDATE `tabPayment Ledger Entry` SET account='BANK' WHERE voucher_no=%s AND account='AR'", [payment.name])
        elif fault == 'fx-transaction': cursor.execute("UPDATE `tabGL Entry` SET debit_in_transaction_currency=debit_in_transaction_currency+.01 WHERE voucher_no=%s AND account='FX'", [payment.name])
    if fault in ('fee-owner', 'fee-unknown', 'fx-amount', 'fx-role'):
        def change(deductions):
            fee, fx = deductions
            if fault == 'fee-owner': fee['dunning' if major == 16 else 'custom_zatca_dunning'] = 'OTHER'
            elif fault == 'fee-unknown': deductions.append(dict(fx, name='UNKNOWN', is_exchange_gain_loss=0, amount=1))
            elif fault == 'fx-amount': fx['amount'] += 1
            elif fault == 'fx-role': fx['account'] = 'BANK'
        change_deductions(ledger_connection, payment, change)
    def snapshot():
        return [c.runtime.db.sql('SELECT * FROM `tab'+table+'` ORDER BY name', (), as_dict=True) for table in
            ('Payment Entry', 'Payment Entry Reference', 'Payment Entry Deduction', 'GL Entry', 'Payment Ledger Entry', 'Dunning')]
    before = snapshot()
    with display_queries(c, monkeypatch), pytest.raises(AdvanceLedgerBudgetError): observations(c)
    assert snapshot() == before


@pytest.mark.parametrize('major', [15, 16])
@pytest.mark.parametrize('with_fee', [False, True])
@pytest.mark.parametrize('rate', [2.5, 4.0])
@pytest.mark.parametrize('refund', [False, True])
def test_separate_native_fee_receipt_fx_and_reference_journals_keep_one_original_budget(
        monkeypatch, upstream16, ledger_connection, major, with_fee, rate, refund):
    c, target, payment, rows = receipt_case(monkeypatch, upstream16, ledger_connection,
        major, 'USD', with_fee=with_fee, gross=40, bank_received=60, party_rate=rate, separate=True)
    with display_queries(c, monkeypatch):
        reference_exchange(c, ledger_connection, major, payment, 'SEPARATE-REFERENCE-FX')
        bind_journal_reads(c)
        if refund:
            returned = refund_receipt(c, ledger_connection, target, payment, major)
            reference_exchange(c, ledger_connection, major, returned, 'SEPARATE-REFUND-FX')
        result = observations(c)
    assert all({'exchange', 'payment_exchange'} <= {part[0] for part in item.declaration[3:]} for item in result)
    assert -sum(row.base for item in result for part in item.parts for row in part.movements) == (0 if refund else D('31.23'))
    assert_joined_final(c, ledger_connection, monkeypatch, refunded=refund)


@pytest.mark.parametrize('major', [15, 16])
@pytest.mark.parametrize('changed', ['fee-child', 'fx-child', 'fee-source'])
def test_separate_observation_keeps_its_fee_and_fx_declarations_after_posting(
        monkeypatch, upstream16, ledger_connection, major, changed):
    c, target, payment, rows = receipt_case(monkeypatch, upstream16, ledger_connection,
        major, 'USD', with_fee=True, gross=20, bank_received=50, separate=True)
    doc = assert_joined_final(c, ledger_connection, monkeypatch)
    before = c.runtime.db.sql('SELECT * FROM `tabGL Entry` ORDER BY name', (), as_dict=True)
    if changed == 'fee-source':
        with ledger_connection.cursor() as cursor:
            cursor.execute("UPDATE `tabDunning` SET posting_date='2026-10-11' WHERE name=%s", [target.name])
    else:
        def change(deductions):
            deductions[0 if changed == 'fee-child' else 1]['name'] = 'CHANGED'
        change_deductions(ledger_connection, payment, change)
    with display_queries(c, monkeypatch), pytest.raises(AdvanceLedgerBudgetError) as caught:
        release.verify_posted_releases(c.runtime, doc)
    assert caught.value.code == 'advance_recorded_collection_changed'
    assert c.runtime.db.sql('SELECT * FROM `tabGL Entry` ORDER BY name', (), as_dict=True) == before
