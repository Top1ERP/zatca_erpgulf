"""Native later reconciliation must be visible as original-advance funding."""

from decimal import Decimal as D
import pytest

from .test_advance_dunning_collection_mariadb import (
    pytestmark, isolated_server, connections, ledger_connection, owned_report_dates,
    owned_snapshot_masters, owned_selector_headers, owned_schedules, owned_status_tables,
    owned_fee_sources, owned_full_receipts, upstream16, receipt_case, observations,
    new_final, allocate, store_doc, posting_doc, stored, native_expected, original_cash,
)
from .advance_receivable_native_fixture import display_queries
from .advance_receivable_native_fixture import native_consumers as native_reports, report_runtime, detailed_report
from .test_receivable_snapshot_mariadb import qualified_namespace
from .payment_reconciliation_native_fixture import reconcile
from zatca_erpgulf.zatca_erpgulf import historical_financial_xml
from zatca_erpgulf.ksa_compliance.advance_ledger_budget import AdvanceLedgerBudgetError


@pytest.fixture(autouse=True)
def owned_advance_payment_ledger(owned_full_receipts, ledger_connection):
    with ledger_connection.cursor() as cursor:
        cursor.execute('DROP TABLE IF EXISTS `tabAdvance Payment Ledger Entry`')
        cursor.execute('CREATE TABLE `tabAdvance Payment Ledger Entry` (name varchar(140) primary key,'
            'voucher_type varchar(140),voucher_no varchar(140)) ENGINE=InnoDB')
    ledger_connection.commit()  # All owned DDL precedes source vouchers.


@pytest.mark.parametrize('major', [15, 16])
@pytest.mark.parametrize('initial', [0, 10])
@pytest.mark.parametrize('with_fee', [False, True])
@pytest.mark.parametrize('merge', [False, True])
def test_native_later_reconciliation_funds_its_new_original_reference_without_rewriting_gl(
        monkeypatch, upstream16, ledger_connection, major, initial, with_fee, merge):
    c, target, payment, rows = receipt_case(monkeypatch, upstream16, ledger_connection,
        major, 'SAR', amount=initial, with_fee=with_fee, gross=30 if with_fee else 20, merge_native=merge)
    before_gl = c.runtime.db.sql('SELECT * FROM `tabGL Entry` WHERE voucher_no=%s ORDER BY name', [payment.name], as_dict=True)
    with display_queries(c, monkeypatch):
        reconcile(c, ledger_connection, payment, major, amount=5)
    assert c.runtime.db.sql('SELECT * FROM `tabGL Entry` WHERE voucher_no=%s ORDER BY name', [payment.name], as_dict=True) == before_gl
    assert payment.unallocated_amount == 15-initial
    paid, = c.runtime.db.sql("SELECT SUM(amount_in_account_currency) FROM `tabPayment Ledger Entry` WHERE voucher_no=%s AND against_voucher_type='Sales Invoice' AND against_voucher_no=%s AND delinked=0", [payment.name, c.advance.name])
    assert paid[0] == -D(initial+5)
    with display_queries(c, monkeypatch): result = observations(c)
    assert len(result) == 1
    assert -sum(row.transaction for item in result for part in item.parts for row in part.movements) == initial+5
    new_final(c, 'AFTER-RECONCILIATION')
    allocate(c, 115)
    store_doc(ledger_connection, c.doc)
    before_xml = historical_financial_xml.render_current_financial_xml(c.doc, runtime=c.runtime)
    doc, core, unused = posting_doc(c, ledger_connection, monkeypatch, install_ledger=False)
    with display_queries(c, monkeypatch): doc.make_gl_entries()
    assert original_cash(doc.flags.zatca_advance_ledger_plan[0]) == initial+5
    assert stored(ledger_connection, 'ADVANCE') == native_expected(c, 'ADVANCE') == 0
    assert stored(ledger_connection, doc.name) == native_expected(c, doc.name) == 230-initial-5
    assert historical_financial_xml.render_current_financial_xml(doc, runtime=c.runtime) == before_xml
    assert c.runtime.db.sql('SELECT * FROM `tabGL Entry` WHERE voucher_no=%s ORDER BY name', [payment.name], as_dict=True) == before_gl


FAULTS = ('compensated-gl', 'ple-reference', 'compensated-ple', 'ple-total', 'ref-index',
    'ref-reordered', 'missing-ref', 'bank-money', 'current-dimension', 'old-date',
    'current-date', 'unknown-role', 'ple-state', 'missing-transaction-unit')


@pytest.mark.parametrize('major', [15, 16])
@pytest.mark.parametrize('fault', FAULTS)
def test_native_reconciliation_is_not_a_blanket_gl_ple_mismatch_bypass(
        monkeypatch, upstream16, ledger_connection, major, fault):
    c, target, payment, rows = receipt_case(monkeypatch, upstream16, ledger_connection,
        major, 'SAR', amount=10, with_fee=False, gross=20, merge_native=True)
    with display_queries(c, monkeypatch): reconcile(c, ledger_connection, payment, major, amount=5)
    with ledger_connection.cursor() as cursor:
        if fault == 'compensated-gl':
            for field in ('credit', 'credit_in_account_currency', 'credit_in_transaction_currency'):
                cursor.execute('UPDATE `tabGL Entry` SET `'+field+'`=`'+field+'`-1 WHERE voucher_no=%s AND account=%s AND against_voucher_type=%s', [payment.name, 'AR', 'Sales Invoice'])
                cursor.execute('UPDATE `tabGL Entry` SET `'+field+'`=`'+field+'`+1 WHERE voucher_no=%s AND account=%s AND against_voucher_type=%s', [payment.name, 'AR', 'Payment Entry'])
        elif fault == 'ple-reference': cursor.execute("UPDATE `tabPayment Ledger Entry` SET against_voucher_no='OTHER' WHERE voucher_no=%s AND against_voucher_type='Sales Invoice'", [payment.name])
        elif fault in ('compensated-ple', 'ple-total'):
            cursor.execute("UPDATE `tabPayment Ledger Entry` SET amount=amount-1,amount_in_account_currency=amount_in_account_currency-1 WHERE voucher_no=%s AND against_voucher_type='Sales Invoice' AND amount=-5", [payment.name])
            if fault == 'compensated-ple': cursor.execute("UPDATE `tabPayment Ledger Entry` SET amount=amount+1,amount_in_account_currency=amount_in_account_currency+1 WHERE voucher_no=%s AND against_voucher_type='Payment Entry'", [payment.name])
        elif fault == 'ref-index': cursor.execute('UPDATE `tabPayment Entry Reference` SET idx=1 WHERE parent=%s', [payment.name])
        elif fault == 'ref-reordered': cursor.execute('UPDATE `tabPayment Entry Reference` SET idx=3-idx WHERE parent=%s', [payment.name])
        elif fault == 'missing-ref': cursor.execute('DELETE FROM `tabPayment Entry Reference` WHERE parent=%s AND allocated_amount=5', [payment.name])
        elif fault == 'bank-money': cursor.execute("UPDATE `tabGL Entry` SET debit=debit-1,debit_in_account_currency=debit_in_account_currency-1,debit_in_transaction_currency=debit_in_transaction_currency-1 WHERE voucher_no=%s AND account='BANK'", [payment.name])
        elif fault == 'current-dimension': cursor.execute("UPDATE `tabPayment Ledger Entry` SET project='OTHER' WHERE voucher_no=%s", [payment.name])
        elif fault == 'old-date': cursor.execute("UPDATE `tabGL Entry` SET posting_date='2026-10-11' WHERE voucher_no=%s AND account='AR'", [payment.name])
        elif fault == 'current-date': cursor.execute("UPDATE `tabPayment Ledger Entry` SET posting_date='2026-10-11' WHERE voucher_no=%s", [payment.name])
        elif fault == 'unknown-role': cursor.execute('UPDATE `tabPayment Entry` SET fixture_deductions=%s WHERE name=%s', ['[{"account":"BANK","amount":1}]', payment.name])
        elif fault == 'ple-state': cursor.execute('UPDATE `tabPayment Ledger Entry` SET docstatus=0 WHERE voucher_no=%s', [payment.name])
        elif fault == 'missing-transaction-unit': cursor.execute("UPDATE `tabGL Entry` SET transaction_currency='USD' WHERE voucher_no=%s AND account='AR'", [payment.name])
    def snapshot():
        return [c.runtime.db.sql('SELECT * FROM `tab'+table+'` ORDER BY name', (), as_dict=True) for table in
            ('Payment Entry', 'Payment Entry Reference', 'GL Entry', 'Payment Ledger Entry', 'Sales Invoice')]
    before = snapshot()
    with display_queries(c, monkeypatch), pytest.raises(AdvanceLedgerBudgetError): observations(c)
    assert snapshot() == before


@pytest.mark.parametrize('major', [15, 16])
@pytest.mark.parametrize('initial', [0, 10])
def test_native_reconciliation_remains_visible_to_the_permission_scoped_receivable_report(
        monkeypatch, upstream16, ledger_connection, major, initial):
    c, target, payment, rows = receipt_case(monkeypatch, upstream16, ledger_connection,
        major, 'SAR', amount=initial, with_fee=False, gross=20, merge_native=True)
    with display_queries(c, monkeypatch): reconcile(c, ledger_connection, payment, major, amount=5)
    namespace = native_reports(c, major)
    namespace['frappe'] = report_runtime(c)
    original_all = namespace['frappe'].get_all
    namespace['frappe'].get_all = lambda dt, **options: c.runtime.get_all(dt, **options) if dt == 'Accounting Dimension' else original_all(dt, **options)
    qualified = qualified_namespace(c, namespace, monkeypatch)
    before_gl = c.runtime.db.sql('SELECT * FROM `tabGL Entry` ORDER BY name', (), as_dict=True)
    before_ple = c.runtime.db.sql('SELECT * FROM `tabPayment Ledger Entry` ORDER BY name', (), as_dict=True)
    with display_queries(c, monkeypatch): result = detailed_report(c, qualified)
    original, = [row for row in result[1] if row.voucher_no == 'ADVANCE']
    assert original.outstanding == 115-initial-5
    assert original.paid == initial+5
    assert c.runtime.db.sql('SELECT * FROM `tabGL Entry` ORDER BY name', (), as_dict=True) == before_gl
    assert c.runtime.db.sql('SELECT * FROM `tabPayment Ledger Entry` ORDER BY name', (), as_dict=True) == before_ple


@pytest.mark.parametrize('major', [15, 16])
@pytest.mark.parametrize('with_fee', [False, True])
def test_zero_original_reference_and_fee_only_counterlegs_are_not_discovered_as_cash(
        monkeypatch, upstream16, ledger_connection, major, with_fee):
    c, target, payment, rows = receipt_case(monkeypatch, upstream16, ledger_connection,
        major, 'SAR', amount=0, with_fee=with_fee, gross=10 if with_fee else 20, merge_native=False)
    assert any(row.get('against_voucher_type') == 'Sales Invoice' and not row.get('credit') for row in rows)
    with display_queries(c, monkeypatch): assert observations(c) == ()


@pytest.mark.parametrize('major', [15, 16])
def test_later_reconciliation_after_a_partial_final_releases_only_the_new_cash(
        monkeypatch, upstream16, ledger_connection, major):
    c, target, payment, rows = receipt_case(monkeypatch, upstream16, ledger_connection,
        major, 'SAR', amount=0, with_fee=False, gross=20, merge_native=True)
    original_gl = c.runtime.db.sql('SELECT * FROM `tabGL Entry` WHERE voucher_no=%s ORDER BY name', [payment.name], as_dict=True)
    with display_queries(c, monkeypatch): reconcile(c, ledger_connection, payment, major, amount=5)
    new_final(c, 'PARTIAL-RECONCILED')
    allocate(c, D('57.50'))
    store_doc(ledger_connection, c.doc)
    first, core, unused = posting_doc(c, ledger_connection, monkeypatch, install_ledger=False)
    with display_queries(c, monkeypatch): first.make_gl_entries()
    assert -sum(row.transaction for part in first.flags.zatca_advance_ledger_plan[0].settlements for row in part.movements) == 5
    with display_queries(c, monkeypatch): reconcile(c, ledger_connection, payment, major, amount=3)
    new_final(c, 'FINAL-RECONCILED')
    allocate(c, D('57.50'))
    store_doc(ledger_connection, c.doc)
    second, core, unused = posting_doc(c, ledger_connection, monkeypatch, install_ledger=False)
    before_xml = historical_financial_xml.render_current_financial_xml(second, runtime=c.runtime)
    with display_queries(c, monkeypatch): second.make_gl_entries()
    plan = second.flags.zatca_advance_ledger_plan[0]
    assert original_cash(plan) == 8
    assert -sum(row.transaction for part in plan.settlements for row in part.movements) == 3
    assert stored(ledger_connection, 'ADVANCE') == native_expected(c, 'ADVANCE') == 0
    assert stored(ledger_connection, second.name) == native_expected(c, second.name) == 227
    assert stored(ledger_connection, first.name) == native_expected(c, first.name) == 225
    assert historical_financial_xml.render_current_financial_xml(second, runtime=c.runtime) == before_xml
    assert c.runtime.db.sql('SELECT * FROM `tabGL Entry` WHERE voucher_no=%s ORDER BY name', [payment.name], as_dict=True) == original_gl
