"""Native PE exchange deduction, original-only funding and refund on owned SQL."""

from decimal import Decimal as D
import json
from types import SimpleNamespace
import pytest

from .test_advance_dunning_collection_mariadb import (
    pytestmark, isolated_server, connections, ledger_connection, owned_report_dates,
    owned_snapshot_masters, owned_selector_headers, owned_schedules, owned_status_tables,
    owned_fee_sources, owned_full_receipts, upstream16, receipt_case, observations,
    new_final, allocate, store_doc, posting_doc, stored, native_expected, original_cash, refund_receipt,
)
from .advance_receivable_native_fixture import display_queries
from zatca_erpgulf.zatca_erpgulf import historical_financial_xml, advance_ledger_release as release
from zatca_erpgulf.ksa_compliance.advance_ledger_budget import AdvanceLedgerBudgetError
from .test_advance_exchange_receipt_mariadb import (
    create_exchange_schema, bind_journal_reads, save_journal, persist_native_gl,
)
from .journal_exchange_native_fixture import create_native_exchange


@pytest.fixture(autouse=True)
def owned_reference_exchange(owned_full_receipts, ledger_connection):
    with ledger_connection.cursor() as cursor:
        create_exchange_schema(cursor)
    ledger_connection.commit()  # Fixture DDL precedes all source vouchers.


@pytest.mark.parametrize('major', [15, 16])
@pytest.mark.parametrize('with_fee', [False, True])
@pytest.mark.parametrize('received', [50, 80])
def test_native_receipt_exchange_counterleg_does_not_inflate_original_funding(
        monkeypatch, upstream16, ledger_connection, major, with_fee, received):
    c, target, payment, rows = receipt_case(monkeypatch, upstream16, ledger_connection,
        major, 'USD', with_fee=with_fee, gross=20, bank_received=received)
    row, = [row for row in payment.deductions if row.get('is_exchange_gain_loss')]
    assert D(str(row.amount)) == D('62.47')-received
    with display_queries(c, monkeypatch): result = observations(c)
    assert len(result) == 1
    assert -sum(row.transaction for part in result[0].parts for row in part.movements) == 10
    assert -sum(row.base for part in result[0].parts for row in part.movements) == D('31.23')
    assert result[0].declaration[-1][0] == 'payment_exchange'
    new_final(c, 'FX-SECOND')
    allocate(c, 115)
    store_doc(ledger_connection, c.doc)
    before_xml = historical_financial_xml.render_current_financial_xml(c.doc, runtime=c.runtime)
    doc, core, unused = posting_doc(c, ledger_connection, monkeypatch, install_ledger=False)
    with display_queries(c, monkeypatch): doc.make_gl_entries()
    assert original_cash(doc.flags.zatca_advance_ledger_plan[0]) == 10
    assert stored(ledger_connection, 'ADVANCE') == native_expected(c, 'ADVANCE') == 0
    assert stored(ledger_connection, doc.name) == native_expected(c, doc.name) == 220
    assert historical_financial_xml.render_current_financial_xml(doc, runtime=c.runtime) == before_xml


@pytest.mark.parametrize('major', [15, 16])
@pytest.mark.parametrize('with_fee', [False, True])
@pytest.mark.parametrize('received', [50, 80])
def test_native_pay_refund_reverses_principal_without_reversing_receipt_fx_into_cash(
        monkeypatch, upstream16, ledger_connection, major, with_fee, received):
    c, target, payment, rows = receipt_case(monkeypatch, upstream16, ledger_connection,
        major, 'USD', with_fee=with_fee, gross=20, bank_received=received)
    with display_queries(c, monkeypatch):
        refund = refund_receipt(c, ledger_connection, target, payment, major)
        result = observations(c)
    row, = [row for row in refund.deductions if row.get('is_exchange_gain_loss')]
    assert D(str(row.amount)) == received-D('62.47')
    assert len(result) == 2
    assert sum(row.transaction for item in result for part in item.parts for row in part.movements) == 0
    new_final(c, 'AFTER-FX-REFUND')
    allocate(c, 115)
    store_doc(ledger_connection, c.doc)
    doc, core, unused = posting_doc(c, ledger_connection, monkeypatch, install_ledger=False)
    with display_queries(c, monkeypatch): doc.make_gl_entries()
    plan = doc.flags.zatca_advance_ledger_plan[0]
    assert original_cash(plan) == 0 and not plan.settlements
    assert stored(ledger_connection, 'ADVANCE') == native_expected(c, 'ADVANCE') == 0
    assert stored(ledger_connection, doc.name) == native_expected(c, doc.name) == 230


def change_deductions(connection, payment, change):
    """Edit only the explicit owned saved-document seam, never a native builder."""
    with connection.cursor() as cursor:
        cursor.execute('SELECT fixture_deductions FROM `tabPayment Entry` WHERE name=%s', [payment.name])
        deductions = json.loads(cursor.fetchone()[0])
        change(deductions)
        cursor.execute('UPDATE `tabPayment Entry` SET fixture_deductions=%s WHERE name=%s',
            [json.dumps(deductions), payment.name])


FAULTS = ('flag', 'no-flag', 'two-flags', 'amount', 'zero-amount', 'owner', 'generic-row',
    'account-role', 'account-company', 'account-currency', 'base-header', 'fx-base',
    'fx-transaction', 'fx-and-bank-transaction', 'own-ple', 'separate-mode')


@pytest.mark.parametrize('major', [15, 16])
@pytest.mark.parametrize('fault', FAULTS)
def test_conflicting_exchange_roles_headers_or_ledgers_hold_without_writes(
        monkeypatch, upstream16, ledger_connection, major, fault):
    c, target, payment, rows = receipt_case(monkeypatch, upstream16, ledger_connection,
        major, 'USD', with_fee=False, gross=20, bank_received=50)
    def deduction_fault(deductions):
        row, = deductions
        if fault == 'flag': row['is_exchange_gain_loss'] = '1'
        elif fault == 'no-flag': row['is_exchange_gain_loss'] = 0
        elif fault == 'two-flags': deductions.append(dict(row, name='SECOND-FX'))
        elif fault == 'amount': row['amount'] += 1
        elif fault == 'zero-amount': row['amount'] = 0
        elif fault == 'owner': row['dunning' if major == 16 else 'custom_zatca_dunning'] = target.name
        elif fault == 'generic-row': deductions.append(dict(row, name='BANK-CHARGE', amount=1, is_exchange_gain_loss=0))
        elif fault == 'account-role': row['account'] = 'BANK'
    if fault in ('flag', 'no-flag', 'two-flags', 'amount', 'zero-amount', 'owner', 'generic-row', 'account-role'):
        change_deductions(ledger_connection, payment, deduction_fault)
    else:
        with ledger_connection.cursor() as cursor:
            if fault == 'account-company': cursor.execute("UPDATE `tabAccount` SET company='OTHER' WHERE name='FX'")
            elif fault == 'account-currency': cursor.execute("UPDATE `tabAccount` SET account_currency='USD' WHERE name='FX'")
            elif fault == 'base-header': cursor.execute('UPDATE `tabPayment Entry` SET base_received_amount=51 WHERE name=%s', [payment.name])
            elif fault == 'fx-base': cursor.execute("UPDATE `tabGL Entry` SET debit=debit+.01,debit_in_account_currency=debit_in_account_currency+.01 WHERE voucher_no=%s AND account='FX'", [payment.name])
            elif fault in ('fx-transaction', 'fx-and-bank-transaction'):
                cursor.execute("UPDATE `tabGL Entry` SET debit_in_transaction_currency=debit_in_transaction_currency+.01 WHERE voucher_no=%s AND account='FX'", [payment.name])
                if fault == 'fx-and-bank-transaction':
                    # Preserve whole-voucher T balance. The individual native
                    # conversion proof must still detect this false attribution.
                    cursor.execute("UPDATE `tabGL Entry` SET debit_in_transaction_currency=debit_in_transaction_currency-.01 WHERE voucher_no=%s AND account='BANK'", [payment.name])
            elif fault == 'own-ple': cursor.execute("UPDATE `tabPayment Ledger Entry` SET amount_in_account_currency=amount_in_account_currency-.000000001 WHERE voucher_no=%s AND against_voucher_type='Payment Entry'", [payment.name])
            elif fault == 'separate-mode': cursor.execute('UPDATE `tabPayment Entry` SET book_advance_payments_in_separate_party_account=1 WHERE name=%s', [payment.name])
    def snapshot():
        return [c.runtime.db.sql('SELECT * FROM `tab'+table+'` ORDER BY name', (), as_dict=True)
            for table in ('Payment Entry', 'Payment Entry Deduction', 'GL Entry', 'Payment Ledger Entry', 'Account', 'Dunning')]
    before = snapshot()
    with display_queries(c, monkeypatch), pytest.raises(AdvanceLedgerBudgetError): observations(c)
    assert snapshot() == before


@pytest.mark.parametrize('major', [15, 16])
@pytest.mark.parametrize('changed', ['cost-center', 'row-identity'])
def test_posted_exchange_declaration_cannot_drift_while_its_amount_stays_constant(
        monkeypatch, upstream16, ledger_connection, major, changed):
    c, target, payment, rows = receipt_case(monkeypatch, upstream16, ledger_connection,
        major, 'USD', with_fee=False, gross=20, bank_received=50)
    new_final(c, 'POSTED-FX')
    allocate(c, 115)
    store_doc(ledger_connection, c.doc)
    doc, core, unused = posting_doc(c, ledger_connection, monkeypatch, install_ledger=False)
    with display_queries(c, monkeypatch): doc.make_gl_entries()
    before = c.runtime.db.sql('SELECT * FROM `tabGL Entry` WHERE voucher_no=%s ORDER BY name', [payment.name], as_dict=True)
    def change(deductions):
        deductions[0]['cost_center' if changed == 'cost-center' else 'name'] = 'CHANGED'
    change_deductions(ledger_connection, payment, change)
    with display_queries(c, monkeypatch), pytest.raises(AdvanceLedgerBudgetError) as caught:
        release.verify_posted_releases(c.runtime, doc)
    assert caught.value.code == 'advance_recorded_collection_changed'
    assert c.runtime.db.sql('SELECT * FROM `tabGL Entry` WHERE voucher_no=%s ORDER BY name', [payment.name], as_dict=True) == before


def reference_exchange(c, connection, major, payment, name):
    """Run the actual native reference-JE caller, independently of PE FX rows."""
    journal, rows = create_native_exchange(c, major, payment.references[0].exchange_gain_loss,
        qualified=True, payment=payment, reference=payment.references[0], name=name, via_payment=True)
    save_journal(connection, journal)
    persist_native_gl(connection, journal, rows)
    c.ple_create(rows)
    return journal


@pytest.mark.parametrize('major', [15, 16])
@pytest.mark.parametrize('with_fee', [False, True])
@pytest.mark.parametrize('rate', [2.5, 4.0])
@pytest.mark.parametrize('refund', [False, True])
def test_receipt_fx_and_invoice_reference_fx_have_distinct_funding_roles(
        monkeypatch, upstream16, ledger_connection, major, with_fee, rate, refund):
    c, target, payment, rows = receipt_case(monkeypatch, upstream16, ledger_connection,
        major, 'USD', with_fee=with_fee, gross=40, bank_received=60, party_rate=rate)
    with display_queries(c, monkeypatch):
        reference_exchange(c, ledger_connection, major, payment, 'RECEIPT-REFERENCE-FX')
        bind_journal_reads(c)
        if refund:
            returned = refund_receipt(c, ledger_connection, target, payment, major)
            reference_exchange(c, ledger_connection, major, returned, 'REFUND-REFERENCE-FX')
        result = observations(c)
    assert len(result) == (2 if refund else 1)
    assert all({item[0] for item in observation.declaration[2:]} >= {'exchange', 'payment_exchange'}
        for observation in result)
    assert -sum(row.transaction for item in result for part in item.parts for row in part.movements) == (0 if refund else 10)
    assert -sum(row.base for item in result for part in item.parts for row in part.movements) == (0 if refund else D('31.23'))
    new_final(c, 'COMBINED-FX')
    allocate(c, 115)
    store_doc(ledger_connection, c.doc)
    before_xml = historical_financial_xml.render_current_financial_xml(c.doc, runtime=c.runtime)
    doc, core, unused = posting_doc(c, ledger_connection, monkeypatch, install_ledger=False)
    with display_queries(c, monkeypatch): doc.make_gl_entries()
    assert original_cash(doc.flags.zatca_advance_ledger_plan[0]) == (0 if refund else 10)
    assert stored(ledger_connection, 'ADVANCE') == native_expected(c, 'ADVANCE') == 0
    assert stored(ledger_connection, doc.name) == native_expected(c, doc.name) == (230 if refund else 220)
    assert historical_financial_xml.render_current_financial_xml(doc, runtime=c.runtime) == before_xml


@pytest.mark.parametrize('major', [15, 16])
def test_zero_bank_amount_cannot_be_funded_entirely_by_a_native_fx_deduction(
        monkeypatch, upstream16, ledger_connection, major):
    c, target, payment, rows = receipt_case(monkeypatch, upstream16, ledger_connection,
        major, 'USD', with_fee=False, gross=20, bank_received=0)
    payment.meta = SimpleNamespace(get_label=str)
    def throwing(message, *args, **options):
        raise ValueError(message)
    monkeypatch.setattr(c.dunning_payment_scope['frappe'], 'throw', throwing)
    with pytest.raises(ValueError, match='received_amount is mandatory'):
        c.dunning_payment_scope['validate_mandatory'](payment)
    with display_queries(c, monkeypatch), pytest.raises(AdvanceLedgerBudgetError) as caught:
        observations(c)
    assert caught.value.code == 'advance_payment_exchange_cash_amount'
