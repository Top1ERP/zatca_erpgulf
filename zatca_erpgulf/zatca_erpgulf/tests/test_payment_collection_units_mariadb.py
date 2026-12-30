"""Ordinary native bank/own-credit precision through current funding/posting."""

from decimal import Decimal as D

import pytest

from .test_advance_dunning_collection_mariadb import (
    pytestmark, isolated_server, connections, ledger_connection, owned_report_dates,
    owned_snapshot_masters, owned_selector_headers, owned_schedules, owned_status_tables,
    owned_fee_sources, owned_full_receipts, upstream16, receipt_case, observations,
    new_final, allocate, store_doc, posting_doc, stored, native_expected, original_cash, refund_receipt,
)
from .advance_receivable_native_fixture import display_queries
from zatca_erpgulf.zatca_erpgulf import historical_financial_xml
from .test_advance_dunning_collection_mariadb import store_native_receipt_gl
from .test_advance_external_receipt_mariadb import save_receipt
from .payment_entry_native_fixture import native_payment_rows


@pytest.mark.parametrize('major', [15, 16])
@pytest.mark.parametrize('currency', ['SAR', 'USD'])
@pytest.mark.parametrize('gross', [10, 20])
def test_native_ordinary_received_amount_and_own_credit_are_not_rounded_into_funding(
        monkeypatch, upstream16, ledger_connection, major, currency, gross):
    c, target, payment, rows = receipt_case(monkeypatch, upstream16, ledger_connection,
        major, currency, with_fee=False, gross=gross)
    with display_queries(c, monkeypatch): result = observations(c)
    assert len(result) == 1 and not payment.deductions
    movements = result[0].parts[0].movements
    assert -sum(row.transaction for row in movements) == 10
    assert -sum(row.account for row in movements) == 10
    assert -sum(row.base for row in movements) == (D('31.23') if currency == 'USD' else D(10))
    assert result[0].declaration[-1][0] != 'dunning_fees'
    if currency == 'USD':
        # Native float multiplication is retained until physical SQL scale9.
        assert payment.received_amount == gross*3.123456
        with ledger_connection.cursor() as cursor:
            cursor.execute('SELECT received_amount FROM `tabPayment Entry` WHERE name=%s', [payment.name])
            assert cursor.fetchone() == (D(str(gross))*D('3.123456'),)
        assert D(str(payment.received_amount)) != D(str(payment.base_received_amount))
        assert (payment.unallocated_amount > 10) == (gross == 20)


@pytest.mark.parametrize('major', [15, 16])
@pytest.mark.parametrize('currency', ['SAR', 'USD'])
def test_ordinary_native_unallocated_credit_stays_outside_second_final_settlement(
        monkeypatch, upstream16, ledger_connection, major, currency):
    c, target, payment, rows = receipt_case(monkeypatch, upstream16, ledger_connection,
        major, currency, with_fee=False, gross=20)
    new_final(c, 'ORDINARY-SECOND')
    allocate(c, 115)
    store_doc(ledger_connection, c.doc)
    before_xml = historical_financial_xml.render_current_financial_xml(c.doc, runtime=c.runtime)
    doc, core, unused = posting_doc(c, ledger_connection, monkeypatch, install_ledger=False)
    with display_queries(c, monkeypatch): doc.make_gl_entries()
    plan = doc.flags.zatca_advance_ledger_plan[0]
    assert original_cash(plan) == 10
    assert -sum(row.transaction for part in plan.settlements for row in part.movements) == 10
    assert stored(ledger_connection, 'ADVANCE') == native_expected(c, 'ADVANCE') == 0
    assert stored(ledger_connection, doc.name) == native_expected(c, doc.name) == 220
    assert historical_financial_xml.render_current_financial_xml(doc, runtime=c.runtime) == before_xml


@pytest.mark.parametrize('major', [15, 16])
@pytest.mark.parametrize('currency', ['SAR', 'USD'])
def test_ordinary_native_refund_preserves_raw_bank_and_own_credit_without_fee_evidence(
        monkeypatch, upstream16, ledger_connection, major, currency):
    c, target, payment, rows = receipt_case(monkeypatch, upstream16, ledger_connection,
        major, currency, with_fee=False, gross=20)
    with display_queries(c, monkeypatch):
        refund = refund_receipt(c, ledger_connection, target, payment, major)
        result = observations(c)
    assert len(result) == 2 and not refund.deductions
    assert sum(row.transaction for item in result for part in item.parts for row in part.movements) == 0
    assert sum(row.base for item in result for part in item.parts for row in part.movements) == 0
    assert all(item.declaration[-1][0] != 'dunning_fees' for item in result)


@pytest.mark.parametrize('major', [15, 16])
def test_coherent_recorded_company_currency_quantity_keeps_its_subcent_own_credit(
        monkeypatch, upstream16, ledger_connection, major):
    c, target, payment, rows = receipt_case(monkeypatch, upstream16, ledger_connection,
        major, 'SAR', with_fee=False, gross=20)
    # The previously supported saved legacy quantity equation is still valid.
    # Execute native GL builders and physical SQL storage for its raw credit;
    # do not change the base/transaction or original fiscal resource precision.
    payment.paid_amount, payment.unallocated_amount = 20.000000001, 10.000000001
    rows = native_payment_rows(c, payment)
    with ledger_connection.cursor() as cursor:
        for table in ('GL Entry', 'Payment Ledger Entry'):
            cursor.execute('DELETE FROM `tab'+table+'` WHERE voucher_no=%s', [payment.name])
    save_receipt(ledger_connection, payment)
    store_native_receipt_gl(ledger_connection, payment, rows)
    c.ple_create(rows)
    with display_queries(c, monkeypatch): result = observations(c)
    assert len(result) == 1
    assert -sum(row.transaction for part in result[0].parts for row in part.movements) == 10
    quantity, = c.runtime.db.sql("SELECT SUM(amount_in_account_currency) FROM `tabPayment Ledger Entry` WHERE voucher_no=%s AND against_voucher_type='Payment Entry'", [payment.name])
    assert quantity[0] == D('-10.000000001')
    assert all(part[0] != 'native_reconciliation' for part in result[0].declaration[2:])
