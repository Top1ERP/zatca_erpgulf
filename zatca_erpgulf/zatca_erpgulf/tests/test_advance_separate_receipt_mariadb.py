"""Separate payable receipt/source-AR provenance in NEW owned Unix SQL only.

Native receipt build/metadata, separate reference clearing, toggle/rounding and
PLE/outer final/outstanding bodies execute. ORM/master/insertion/status services
remain explicit seams. No installed reconciliation or authority acceptance.
"""

from decimal import Decimal as D

import pytest

from zatca_erpgulf.zatca_erpgulf import advance_deduction as advances, advance_ledger_release as release
from .test_advance_ledger_release_mariadb import (
    pytestmark, isolated_server, connections, ledger_connection, setup_case, store_doc, store_gl, new_final,
)
from .test_advance_external_receipt_mariadb import owned_receipt_tables, save_receipt, bind_receipt_reads, original_cash
from .test_advance_financial_pipeline import allocate
from .test_advance_ledger_posting_mariadb import posting_doc
from .test_advance_outstanding_refresh_mariadb import stored, native_expected, final_pos
from .test_advance_account_bridge_mariadb import destination, ordinary_return
from .test_calculation_precision import upstream16
from .payment_entry_native_fixture import native_payment, native_payment_rows, qualified_payment
from zatca_erpgulf.zatca_erpgulf.template_vat_source import DeclaredVatError
from zatca_erpgulf.zatca_erpgulf import historical_financial_xml
from .test_financial_xml_validation import validate
import frappe


@pytest.fixture(autouse=True)
def owned_separate_dates(owned_receipt_tables, ledger_connection):
    with ledger_connection.cursor() as cursor:
        cursor.execute('ALTER TABLE `tabGL Entry` ADD COLUMN posting_date date')
    ledger_connection.commit()  # DDL precedes every fixture voucher.


def separate_receipt(c, connection, allocated=115, *, amount=230, other=0, local_party=False, separate=True,
        refund=False, name='RECEIPT'):
    payment = native_payment(c, allocated, amount=amount, separate=separate,
        extra_references=[(c.doc.name, other)] if other else [], refund=refund)
    payment.name = name
    for index, reference in enumerate(payment.references, start=1):
        reference.name = name+'-REFERENCE-'+str(index)
    if local_party:
        # Native references are in the party's SAR; a USD bank preserves an
        # actual USD transaction vector. Only the native builder does FX math.
        payment.source_exchange_rate, payment.target_exchange_rate = 1, c.doc.conversion_rate
        payment.paid_to_account_currency = 'USD'
        payment.paid_amount = c.flt(amount*c.doc.conversion_rate, 2)
        payment.received_amount = amount
        payment.total_allocated_amount = c.flt((allocated+other)*c.doc.conversion_rate, 2)
        payment.unallocated_amount = c.flt(payment.paid_amount-payment.total_allocated_amount, 2)
        for reference in payment.references:
            reference.allocated_amount = c.flt(reference.allocated_amount*c.doc.conversion_rate, 2)
            reference.exchange_rate = 1
        payment.base_total_allocated_amount = payment.total_allocated_amount
        c.currencies['BANK'] = 'USD'
    payment = qualified_payment(c, payment)
    rows = native_payment_rows(c, payment)
    assert sum(D(str(row.get('debit_in_transaction_currency') or 0))-
        D(str(row.get('credit_in_transaction_currency') or 0)) for row in rows) == 0
    c.account_types = {'BANK': 'Bank', 'ADVANCE-ACCOUNT': 'Payable'}
    save_receipt(connection, payment); bind_receipt_reads(c)
    store_gl(connection, payment, rows)
    with connection.cursor() as cursor:
        for index, row in enumerate(rows):
            # Preserve the actual native row's units/date, including SAR-only
            # Round Off on a USD receipt. No metadata or money is repaired here.
            cursor.execute('UPDATE `tabGL Entry` SET transaction_currency=%s,posting_date=%s WHERE name=%s',
                (row.get('transaction_currency'), row.get('posting_date'), payment.name+'-GL-'+str(index)))
    return payment


@pytest.mark.parametrize('major', [15, 16])
@pytest.mark.parametrize('currency', ['SAR', 'USD'])
@pytest.mark.parametrize('allocated,amount', [(50, 50), (115, 115), (230, 230), (50, 115)])
@pytest.mark.parametrize('different_account', [False, True])
def test_native_separate_pay_reduces_only_its_original_allocation_not_unallocated_bank_cash(
        monkeypatch, upstream16, ledger_connection, major, currency, allocated, amount, different_account):
    c = setup_case(monkeypatch, upstream16, ledger_connection, major, currency=currency, party=currency)
    separate_receipt(c, ledger_connection, 230)
    outgoing = separate_receipt(c, ledger_connection, allocated, amount=amount, refund=True, name='REFUND')
    assert outgoing.payment_type == 'Pay' and outgoing.references[0].allocated_amount == -allocated
    assert outgoing.unallocated_amount == amount-allocated
    if different_account: destination(c, 'SAR')
    allocate(c, 115); store_doc(ledger_connection, c.doc)
    doc, _, _ = posting_doc(c, ledger_connection, monkeypatch); doc.make_gl_entries()
    plan = doc.flags.zatca_advance_ledger_plan[0]
    assert original_cash(plan) == D(230-allocated)
    moved = min(D(115), D(230-allocated))
    assert -sum(row.transaction for part in plan.settlements for row in part.movements) == moved
    assert stored(ledger_connection, 'ADVANCE') == native_expected(c, 'ADVANCE') == D(115-230+allocated)+moved
    account = 'AR2' if different_account else 'AR'
    base = -sum(row.base for part in plan.settlements for row in part.movements)
    assert stored(ledger_connection, 'FINAL') == native_expected(c, 'FINAL', account=account) == (
        D('718.39')-base if currency == 'USD' and different_account else D(230)-moved)
    with ledger_connection.cursor() as cursor:
        cursor.execute("SELECT sum(amount_in_account_currency) FROM `tabPayment Ledger Entry` WHERE voucher_no='REFUND' AND account='ADVANCE-ACCOUNT'")
        assert cursor.fetchone()[0] == -D(amount-allocated)
    release.finalize_posted_releases(c.runtime, doc)


@pytest.mark.parametrize('refund', [False, True])
def test_separate_native_signed_money_cannot_hide_a_negative_physical_currency_field(
        monkeypatch, upstream16, ledger_connection, refund):
    c = setup_case(monkeypatch, upstream16, ledger_connection, 16)
    separate_receipt(c, ledger_connection, 230)
    if refund: separate_receipt(c, ledger_connection, 115, amount=115, refund=True, name='REFUND')
    name = 'REFUND' if refund else 'RECEIPT'
    allocate(c, 115); store_doc(ledger_connection, c.doc)
    doc, core, _ = posting_doc(c, ledger_connection, monkeypatch)
    # Keep the actual net GL and PLE unchanged. A signed-view-only reader would
    # miss the invalid physical fields if it only examined debit minus credit.
    with ledger_connection.cursor() as cursor:
        cursor.execute('UPDATE `tabGL Entry` SET debit=debit-1,credit=credit-1 WHERE voucher_no=%s AND account=%s AND voucher_detail_no IS NULL',
            (name, 'ADVANCE-ACCOUNT'))
    untouched = [frappe._dict(account='EXISTING')]
    with pytest.raises(DeclaredVatError): advances.append_advance_deduction_gl_entries(doc, untouched)
    assert untouched == [frappe._dict(account='EXISTING')] and core == []


@pytest.mark.parametrize('major', [15, 16])
@pytest.mark.parametrize('currency', ['SAR', 'USD'])
@pytest.mark.parametrize('allocated,amount', [(50, 50), (115, 115), (230, 230), (50, 230), (115, 230)])
@pytest.mark.parametrize('different_account', [False, True])
def test_actual_separate_payable_clearing_funds_only_its_original_reference(
        monkeypatch, upstream16, ledger_connection, major, currency, allocated, amount, different_account):
    c = setup_case(monkeypatch, upstream16, ledger_connection, major, currency=currency, party=currency)
    separate_receipt(c, ledger_connection, allocated, amount=amount)
    if different_account: destination(c, 'SAR')
    allocate(c, 115); store_doc(ledger_connection, c.doc)
    doc, _, _ = posting_doc(c, ledger_connection, monkeypatch); doc.make_gl_entries()
    plan = doc.flags.zatca_advance_ledger_plan[0]
    assert original_cash(plan) == D(allocated)
    moved = min(D(allocated), D(115))
    assert -sum(row.transaction for part in plan.settlements for row in part.movements) == moved
    assert stored(ledger_connection, 'ADVANCE') == native_expected(c, 'ADVANCE') == D(115)-D(allocated)+moved
    target_account = 'AR2' if different_account else 'AR'
    expected = (D('718.39')-sum(-row.base for part in plan.settlements for row in part.movements)
        if currency == 'USD' and different_account else D(230)-moved)
    assert stored(ledger_connection, 'FINAL') == native_expected(c, 'FINAL', account=target_account) == expected
    with ledger_connection.cursor() as cursor:
        cursor.execute("SELECT sum(amount_in_account_currency) FROM `tabPayment Ledger Entry` WHERE voucher_no='RECEIPT' AND account='ADVANCE-ACCOUNT' AND delinked=0")
        assert cursor.fetchone()[0] == D(amount-allocated)
    advances.append_advance_deduction_gl_entries(doc, [])
    assert doc.flags.zatca_advance_ledger_plan[0] == plan
    release.finalize_posted_releases(c.runtime, doc)


@pytest.mark.parametrize('major', [15, 16])
@pytest.mark.parametrize('currency', ['SAR', 'USD'])
def test_two_finals_preserve_the_receipts_last_recorded_base_cent(
        monkeypatch, upstream16, ledger_connection, major, currency):
    c = setup_case(monkeypatch, upstream16, ledger_connection, major, currency=currency, party=currency)
    separate_receipt(c, ledger_connection, 230)
    allocate(c, 115); store_doc(ledger_connection, c.doc)
    first, _, _ = posting_doc(c, ledger_connection, monkeypatch); first.make_gl_entries()
    first_base = sum(-row.base for part in first.flags.zatca_advance_ledger_plan[0].settlements for row in part.movements)
    new_final(c, 'SECOND'); allocate(c, 115); store_doc(ledger_connection, c.doc)
    second, _, _ = posting_doc(c, ledger_connection, monkeypatch, install_ledger=False); second.make_gl_entries()
    second_base = sum(-row.base for part in second.flags.zatca_advance_ledger_plan[0].settlements for row in part.movements)
    assert (first_base, second_base) == ((D('359.20'), D('359.19')) if currency == 'USD' else (D(115), D(115)))
    assert stored(ledger_connection, 'ADVANCE') == native_expected(c, 'ADVANCE') == D(0)


@pytest.mark.parametrize('major', [15, 16])
@pytest.mark.parametrize('currency', ['SAR', 'USD'])
def test_other_invoice_and_unallocated_liability_are_not_counted_as_original_cash(
        monkeypatch, upstream16, ledger_connection, major, currency):
    c = setup_case(monkeypatch, upstream16, ledger_connection, major, currency=currency, party=currency)
    separate_receipt(c, ledger_connection, 50, other=65)
    allocate(c, 115); store_doc(ledger_connection, c.doc)
    doc, _, _ = posting_doc(c, ledger_connection, monkeypatch); doc.make_gl_entries()
    assert original_cash(doc.flags.zatca_advance_ledger_plan[0]) == D(50)
    assert stored(ledger_connection, 'ADVANCE') == D(115)
    assert stored(ledger_connection, 'FINAL') == D(115)


@pytest.mark.parametrize('major', [15, 16])
@pytest.mark.parametrize('allocated', [50, 230])
@pytest.mark.parametrize('target_usd', [False, True])
def test_local_source_and_advance_accounts_use_the_real_foreign_bank_vector(
        monkeypatch, upstream16, ledger_connection, major, allocated, target_usd):
    c = setup_case(monkeypatch, upstream16, ledger_connection, major, party='SAR')
    separate_receipt(c, ledger_connection, allocated, amount=allocated, local_party=True)
    if target_usd: destination(c, 'USD')
    allocate(c, 115); store_doc(ledger_connection, c.doc)
    doc, _, _ = posting_doc(c, ledger_connection, monkeypatch); doc.make_gl_entries()
    plan = doc.flags.zatca_advance_ledger_plan[0]
    assert original_cash(plan) == D(allocated)
    transfer_base = sum(-row.base for part in plan.settlements for row in part.movements)
    paid_base = D(str(c.flt(allocated*doc.conversion_rate, 2)))
    assert stored(ledger_connection, 'ADVANCE') == D('718.39')-paid_base-D('359.20')+transfer_base
    assert stored(ledger_connection, 'FINAL') == (D(230)-min(D(allocated), D(115)) if target_usd else D('718.39')-transfer_base)


FAULTS = ['saved-flag', 'saved-account', 'saved-date', 'saved-clearing-date', 'missing-clearing-date',
    'clearing-account', 'missing-source', 'missing-clearing', 'copied-transaction-side', 'liability-type',
    'gl-party', 'gl-currency', 'gl-date', 'gl-clearing-amount', 'ple-sign', 'ple-type', 'ple-reference',
    'ple-account', 'ple-dimension', 'ple-date', 'ple-missing', 'missing-header']


@pytest.mark.parametrize('fault', FAULTS)
def test_conflicting_separate_receipt_or_clearing_stops_before_custom_gl(
        monkeypatch, upstream16, ledger_connection, fault):
    c = setup_case(monkeypatch, upstream16, ledger_connection, 16)
    payment = separate_receipt(c, ledger_connection)
    allocate(c, 115); store_doc(ledger_connection, c.doc)
    doc, core, _ = posting_doc(c, ledger_connection, monkeypatch)
    if fault == 'saved-flag': payment.book_advance_payments_in_separate_party_account = 0
    elif fault == 'saved-account': payment.references[0].account = 'SALES'
    elif fault == 'saved-date': payment.posting_date = '2026-10-03'
    elif fault == 'saved-clearing-date': payment.references[0].reconcile_effect_on = '2026-10-03'
    elif fault == 'missing-clearing-date': payment.references[0].reconcile_effect_on = None
    elif fault == 'liability-type': c.account_types['ADVANCE-ACCOUNT'] = 'Receivable'
    else:
        with ledger_connection.cursor() as cursor:
            if fault == 'clearing-account': cursor.execute("UPDATE `tabGL Entry` SET account='SALES' WHERE voucher_no='RECEIPT' AND account='ADVANCE-ACCOUNT' AND voucher_detail_no IS NOT NULL")
            elif fault == 'missing-source': cursor.execute("UPDATE `tabGL Entry` SET voucher_detail_no='OTHER' WHERE voucher_no='RECEIPT' AND account='AR'")
            elif fault == 'missing-clearing': cursor.execute("DELETE FROM `tabGL Entry` WHERE voucher_no='RECEIPT' AND account='ADVANCE-ACCOUNT' AND voucher_detail_no IS NOT NULL")
            elif fault == 'copied-transaction-side': cursor.execute("UPDATE `tabGL Entry` SET credit_in_transaction_currency=115 WHERE voucher_no='RECEIPT' AND account='ADVANCE-ACCOUNT' AND voucher_detail_no IS NOT NULL")
            elif fault == 'gl-party': cursor.execute("UPDATE `tabGL Entry` SET party='OTHER' WHERE voucher_no='RECEIPT' AND account='ADVANCE-ACCOUNT'")
            elif fault == 'gl-currency': cursor.execute("UPDATE `tabGL Entry` SET transaction_currency='SAR' WHERE voucher_no='RECEIPT' AND account='ADVANCE-ACCOUNT'")
            elif fault == 'gl-date': cursor.execute("UPDATE `tabGL Entry` SET posting_date='2026-10-03' WHERE voucher_no='RECEIPT' AND account='ADVANCE-ACCOUNT' AND voucher_detail_no IS NOT NULL")
            elif fault == 'gl-clearing-amount': cursor.execute("UPDATE `tabGL Entry` SET debit=debit+1 WHERE voucher_no='RECEIPT' AND account='ADVANCE-ACCOUNT' AND voucher_detail_no IS NOT NULL")
            elif fault == 'ple-sign': cursor.execute("UPDATE `tabPayment Ledger Entry` SET amount=-amount,amount_in_account_currency=-amount_in_account_currency WHERE voucher_no='RECEIPT' AND account='ADVANCE-ACCOUNT'")
            elif fault == 'ple-type': cursor.execute("UPDATE `tabPayment Ledger Entry` SET account_type='Receivable' WHERE voucher_no='RECEIPT' AND account='ADVANCE-ACCOUNT'")
            elif fault == 'ple-reference': cursor.execute("UPDATE `tabPayment Ledger Entry` SET against_voucher_no='OTHER' WHERE voucher_no='RECEIPT' AND account='ADVANCE-ACCOUNT'")
            elif fault == 'ple-account': cursor.execute("UPDATE `tabPayment Ledger Entry` SET account='AR' WHERE voucher_no='RECEIPT' AND account='ADVANCE-ACCOUNT'")
            elif fault == 'ple-dimension': cursor.execute("UPDATE `tabPayment Ledger Entry` SET project='OTHER' WHERE voucher_no='RECEIPT' AND account='ADVANCE-ACCOUNT'")
            elif fault == 'ple-date': cursor.execute("UPDATE `tabPayment Ledger Entry` SET posting_date='2026-10-03' WHERE voucher_no='RECEIPT' AND account='ADVANCE-ACCOUNT'")
            elif fault == 'ple-missing': cursor.execute("DELETE FROM `tabPayment Ledger Entry` WHERE voucher_no='RECEIPT' AND account='ADVANCE-ACCOUNT'")
            else: cursor.execute("UPDATE `tabGL Entry` SET transaction_currency=NULL WHERE voucher_no='RECEIPT'")
    save_receipt(ledger_connection, payment)
    with pytest.raises(DeclaredVatError): doc.make_gl_entries()
    assert core == []


@pytest.mark.parametrize('major', [15, 16])
@pytest.mark.parametrize('currency', ['SAR', 'USD'])
def test_fully_native_ordinary_receipt_and_base_only_unlabelled_round_are_supported(
        monkeypatch, upstream16, ledger_connection, major, currency):
    c = setup_case(monkeypatch, upstream16, ledger_connection, major, currency=currency, party=currency)
    separate_receipt(c, ledger_connection, separate=False)
    allocate(c, 115); store_doc(ledger_connection, c.doc)
    doc, _, _ = posting_doc(c, ledger_connection, monkeypatch); doc.make_gl_entries()
    assert original_cash(doc.flags.zatca_advance_ledger_plan[0]) == D(115)
    assert stored(ledger_connection, 'ADVANCE') == stored(ledger_connection, 'FINAL') == D(115)


@pytest.mark.parametrize('major', [15, 16])
@pytest.mark.parametrize('currency', ['SAR', 'USD'])
def test_unallocated_separate_receipt_is_not_original_funding_even_when_linked(
        monkeypatch, upstream16, ledger_connection, major, currency):
    c = setup_case(monkeypatch, upstream16, ledger_connection, major, currency=currency, party=currency)
    separate_receipt(c, ledger_connection, 0)
    c.advance.custom_zatca_payment_entry = 'RECEIPT'
    allocate(c, 115); store_doc(ledger_connection, c.doc)
    doc, _, _ = posting_doc(c, ledger_connection, monkeypatch); doc.make_gl_entries()
    plan = doc.flags.zatca_advance_ledger_plan[0]
    assert original_cash(plan) == D(0) and plan.settlements == ()
    assert stored(ledger_connection, 'ADVANCE') == D(115)
    assert stored(ledger_connection, 'FINAL') == D(230)


@pytest.mark.parametrize('major', [15, 16])
@pytest.mark.parametrize('funded', [50, 230])
@pytest.mark.parametrize('self_outstanding', [False, True])
def test_final_return_releases_only_the_originals_recorded_separate_funding(
        monkeypatch, upstream16, ledger_connection, major, funded, self_outstanding):
    c = setup_case(monkeypatch, upstream16, ledger_connection, major)
    separate_receipt(c, ledger_connection, funded, amount=funded)
    allocate(c, 115); final_pos(c, 180 if funded == 50 else 115); store_doc(ledger_connection, c.doc)
    doc, _, _ = posting_doc(c, ledger_connection, monkeypatch); doc.make_gl_entries()
    c.doc = ordinary_return(c, major, self_outstanding=self_outstanding)
    final_pos(c, -90 if funded == 50 else -57.5)
    advances.validate_sales_invoice_advance_deductions_on_submit(c.doc)
    ret, _, _ = posting_doc(c, ledger_connection, monkeypatch, install_ledger=False)
    store_doc(ledger_connection, ret); ret.make_gl_entries()
    assert sum(row.transaction for part in ret.flags.zatca_advance_ledger_plan[0].settlements for row in part.movements) == D(25 if funded == 50 else '57.50')
    assert stored(ledger_connection, 'ADVANCE') == D('147.50' if funded == 50 else 0)
    assert stored(ledger_connection, 'RETURN' if self_outstanding else 'FINAL') == D(0)


@pytest.mark.parametrize('major', [15, 16])
@pytest.mark.parametrize('isolation', ['REPEATABLE READ', 'READ COMMITTED'])
def test_saved_separate_reconciliation_uses_current_rows_after_an_old_snapshot(
        monkeypatch, upstream16, ledger_connection, connections, major, isolation):
    c = setup_case(monkeypatch, upstream16, ledger_connection, major, currency='SAR', party='SAR')
    first, second = ledger_connection, connections(isolation)
    active = [first]
    def sql(statement, values, *, as_dict=False):
        with active[0].cursor() as cursor:
            cursor.execute(statement, values)
            rows = cursor.fetchall()
            return [frappe._dict(zip([field[0] for field in cursor.description], row)) for row in rows] if as_dict else rows
    c.runtime.db.sql = sql
    separate_receipt(c, first, 50)
    allocate(c, 230)
    posting_doc(c, first, monkeypatch, connection_provider=lambda: active[0])
    first.commit()
    with second.cursor() as cursor:
        cursor.execute("SELECT allocated_amount FROM `tabPayment Entry Reference` WHERE parent='RECEIPT'")
        assert cursor.fetchone()[0] == D(50)
    with first.cursor() as cursor:
        cursor.execute("DELETE FROM `tabGL Entry` WHERE voucher_no='RECEIPT'")
        cursor.execute("DELETE FROM `tabPayment Ledger Entry` WHERE voucher_no='RECEIPT'")
    separate_receipt(c, first, 115)
    c.ple_create(c.runtime.db.sql("SELECT * FROM `tabGL Entry` WHERE voucher_no='RECEIPT'", (), as_dict=True), update_outstanding='No')
    first.commit()
    active[0] = second
    store_doc(second, c.doc)
    doc, _, _ = posting_doc(c, second, monkeypatch, install_ledger=False); doc.make_gl_entries()
    assert original_cash(doc.flags.zatca_advance_ledger_plan[0]) == D(115)
    assert stored(second, 'ADVANCE') == D(0) and stored(second, 'FINAL') == D(115)
    with second.cursor() as cursor:
        cursor.execute("SELECT allocated_amount FROM `tabPayment Entry Reference` WHERE parent='RECEIPT'")
        assert cursor.fetchone()[0] == D(50 if isolation == 'REPEATABLE READ' else 115)
    second.rollback()


@pytest.mark.parametrize('major', [15, 16])
def test_separate_cash_provenance_preserves_byte_identical_financial_xml(
        monkeypatch, upstream16, ledger_connection, major):
    c = setup_case(monkeypatch, upstream16, ledger_connection, major)
    allocate(c, 115)
    before = historical_financial_xml.render_current_financial_xml(c.doc, runtime=c.runtime)
    validate(before, c.doc, c.records)
    separate_receipt(c, ledger_connection, 50)
    store_doc(ledger_connection, c.doc)
    doc, _, _ = posting_doc(c, ledger_connection, monkeypatch); doc.make_gl_entries()
    after = historical_financial_xml.render_current_financial_xml(doc, runtime=c.runtime)
    validate(after, doc, c.records)
    assert before == after
