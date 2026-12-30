"""Native foreign reconciliation must preserve recorded carrying/quantity roles."""

from decimal import Decimal as D
import pytest

from .test_advance_reconciled_receipt_mariadb import (
    pytestmark, isolated_server, connections, ledger_connection, owned_report_dates,
    owned_snapshot_masters, owned_selector_headers, owned_schedules, owned_status_tables,
    owned_fee_sources, owned_full_receipts, owned_advance_payment_ledger, upstream16,
    receipt_case, observations,
)
from .test_advance_dunning_collection_mariadb import (
    new_final, allocate, store_doc, posting_doc, stored, native_expected, original_cash,
)
from .advance_receivable_native_fixture import display_queries
from .payment_reconciliation_native_fixture import reconcile
from zatca_erpgulf.zatca_erpgulf import historical_financial_xml
from zatca_erpgulf.ksa_compliance.advance_ledger_budget import AdvanceLedgerBudgetError


@pytest.mark.parametrize('major', [15, 16])
@pytest.mark.parametrize('initial', [0, 10])
@pytest.mark.parametrize('with_fee', [False, True])
@pytest.mark.parametrize('received', [None, 100, 150])
def test_native_foreign_reconciliation_retains_old_gl_and_current_original_allocation(
        monkeypatch, upstream16, ledger_connection, major, initial, with_fee, received):
    c, target, payment, rows = receipt_case(monkeypatch, upstream16, ledger_connection,
        major, 'USD', amount=initial, with_fee=with_fee, gross=40, merge_native=True, bank_received=received)
    original = c.runtime.db.sql('SELECT * FROM `tabGL Entry` WHERE voucher_no=%s ORDER BY name', [payment.name], as_dict=True)
    with display_queries(c, monkeypatch): reconcile(c, ledger_connection, payment, major, amount=5)
    assert c.runtime.db.sql('SELECT * FROM `tabGL Entry` WHERE voucher_no=%s ORDER BY name', [payment.name], as_dict=True) == original

    before_quantity = sum(D(str(row.get('credit_in_account_currency') or 0))-
        D(str(row.get('debit_in_account_currency') or 0)) for row in original if row.account == 'AR')
    quantity, = c.runtime.db.sql('SELECT -SUM(amount_in_account_currency) FROM `tabPayment Ledger Entry` WHERE voucher_no=%s', [payment.name])
    # Native recalculation preserves base cash but derives a new scale9 own
    # credit from current rounded allocation base. Whole-party Q need not equal
    # old GL Q. This is evidence, not a permission to alter either ledger.
    assert before_quantity != quantity[0]
    with display_queries(c, monkeypatch): result = observations(c)
    assert len(result) == 1
    assert -sum(row.transaction for item in result for part in item.parts for row in part.movements) == initial+5
    new_final(c, 'FOREIGN-RECONCILED')
    allocate(c, 115)
    store_doc(ledger_connection, c.doc)
    before_xml = historical_financial_xml.render_current_financial_xml(c.doc, runtime=c.runtime)
    doc, core, unused = posting_doc(c, ledger_connection, monkeypatch, install_ledger=False)
    with display_queries(c, monkeypatch): doc.make_gl_entries()
    assert original_cash(doc.flags.zatca_advance_ledger_plan[0]) == initial+5
    assert stored(ledger_connection, 'ADVANCE') == native_expected(c, 'ADVANCE') == 0
    assert stored(ledger_connection, doc.name) == native_expected(c, doc.name) == 230-initial-5
    assert historical_financial_xml.render_current_financial_xml(doc, runtime=c.runtime) == before_xml
    assert c.runtime.db.sql('SELECT * FROM `tabGL Entry` WHERE voucher_no=%s ORDER BY name', [payment.name], as_dict=True) == original


FAULTS = ('old-own-quantity', 'current-own-quantity', 'current-header-quantity',
    'old-compensated-base', 'current-compensated-base', 'old-invoice-transaction',
    'missing-transaction-currency', 'old-rate', 'reference-order', 'bank-transaction',
    'fee-transaction', 'current-date')


@pytest.mark.parametrize('major', [15, 16])
@pytest.mark.parametrize('fault', FAULTS)
def test_foreign_reconciliation_never_normalizes_an_unproved_ledger_or_quantity_change(
        monkeypatch, upstream16, ledger_connection, major, fault):
    c, target, payment, rows = receipt_case(monkeypatch, upstream16, ledger_connection,
        major, 'USD', amount=10, with_fee=True, gross=40, merge_native=True)
    with display_queries(c, monkeypatch): reconcile(c, ledger_connection, payment, major, amount=5)
    with ledger_connection.cursor() as cursor:
        if fault == 'old-own-quantity':
            cursor.execute("UPDATE `tabGL Entry` SET credit_in_account_currency=credit_in_account_currency+.000000001 WHERE voucher_no=%s AND account='AR' AND against_voucher_type IS NULL", [payment.name])
            assert cursor.rowcount == 1
        elif fault in ('current-own-quantity', 'current-header-quantity'):
            cursor.execute("UPDATE `tabPayment Ledger Entry` SET amount_in_account_currency=amount_in_account_currency-.000000001 WHERE voucher_no=%s AND against_voucher_type='Payment Entry'", [payment.name])
            if fault == 'current-header-quantity': cursor.execute('UPDATE `tabPayment Entry` SET unallocated_amount=unallocated_amount+.000000001 WHERE name=%s', [payment.name])
        elif fault == 'old-compensated-base':
            cursor.execute("UPDATE `tabGL Entry` SET credit=credit-.01 WHERE voucher_no=%s AND against_voucher_type='Sales Invoice'", [payment.name])
            cursor.execute("UPDATE `tabGL Entry` SET credit=credit+.01 WHERE voucher_no=%s AND account='AR' AND against_voucher_type IS NULL", [payment.name])
        elif fault == 'current-compensated-base':
            cursor.execute("UPDATE `tabPayment Ledger Entry` SET amount=amount+.01 WHERE voucher_no=%s AND against_voucher_type='Sales Invoice' AND amount_in_account_currency=-5", [payment.name])
            cursor.execute("UPDATE `tabPayment Ledger Entry` SET amount=amount-.01 WHERE voucher_no=%s AND against_voucher_type='Payment Entry'", [payment.name])
        elif fault == 'old-invoice-transaction':
            cursor.execute("UPDATE `tabGL Entry` SET credit_in_transaction_currency=credit_in_transaction_currency-.01 WHERE voucher_no=%s AND against_voucher_type='Sales Invoice'", [payment.name])
            cursor.execute("UPDATE `tabGL Entry` SET credit_in_transaction_currency=credit_in_transaction_currency+.01 WHERE voucher_no=%s AND account='AR' AND against_voucher_type IS NULL", [payment.name])
        elif fault == 'missing-transaction-currency': cursor.execute("UPDATE `tabGL Entry` SET transaction_currency=NULL WHERE voucher_no=%s AND account='AR'", [payment.name])
        elif fault == 'old-rate': cursor.execute('UPDATE `tabPayment Entry` SET source_exchange_rate=4 WHERE name=%s', [payment.name])
        elif fault == 'reference-order': cursor.execute('UPDATE `tabPayment Entry Reference` SET idx=3-idx WHERE parent=%s', [payment.name])
        elif fault == 'bank-transaction': cursor.execute("UPDATE `tabGL Entry` SET debit_in_transaction_currency=debit_in_transaction_currency+.01 WHERE voucher_no=%s AND account='BANK'", [payment.name])
        elif fault == 'fee-transaction': cursor.execute("UPDATE `tabGL Entry` SET credit_in_transaction_currency=credit_in_transaction_currency+.01 WHERE voucher_no=%s AND account='DUNNING-INCOME'", [payment.name])
        elif fault == 'current-date': cursor.execute("UPDATE `tabPayment Ledger Entry` SET posting_date='2026-10-11' WHERE voucher_no=%s", [payment.name])
    def snapshot():
        return [c.runtime.db.sql('SELECT * FROM `tab'+table+'` ORDER BY name', (), as_dict=True) for table in
            ('Payment Entry', 'Payment Entry Reference', 'GL Entry', 'Payment Ledger Entry', 'Sales Invoice')]
    before = snapshot()
    with display_queries(c, monkeypatch), pytest.raises(AdvanceLedgerBudgetError): observations(c)
    assert snapshot() == before


@pytest.mark.parametrize('major', [15, 16])
@pytest.mark.parametrize('with_fee', [False, True])
def test_foreign_reconciliation_after_partial_finals_preserves_both_native_carrying_tails(
        monkeypatch, upstream16, ledger_connection, major, with_fee):
    c, target, payment, rows = receipt_case(monkeypatch, upstream16, ledger_connection,
        major, 'USD', amount=0, with_fee=with_fee, gross=40, merge_native=True)
    before = c.runtime.db.sql('SELECT * FROM `tabGL Entry` WHERE voucher_no=%s ORDER BY name', [payment.name], as_dict=True)
    with display_queries(c, monkeypatch): reconcile(c, ledger_connection, payment, major, amount=5)
    new_final(c, 'FOREIGN-PARTIAL')
    allocate(c, D('57.50'))
    store_doc(ledger_connection, c.doc)
    first, core, unused = posting_doc(c, ledger_connection, monkeypatch, install_ledger=False)
    with display_queries(c, monkeypatch): first.make_gl_entries()
    assert -sum(row.transaction for part in first.flags.zatca_advance_ledger_plan[0].settlements for row in part.movements) == 5
    with display_queries(c, monkeypatch): reconcile(c, ledger_connection, payment, major, amount=3)
    new_final(c, 'FOREIGN-LAST')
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
