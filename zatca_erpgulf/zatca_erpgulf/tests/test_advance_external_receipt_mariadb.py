"""Original-allocated native receipts through current funding/posting/PLE.

Only fixture-owned TCP-disabled MariaDB is used. Pinned native receipt monetary
builders, GL processing, PLE mapping/creation and full outstanding CTE execute.
Payment/source ORM, insertion and native status services remain explicit seams;
this is not installed payment reconciliation or authority acceptance.
"""

from decimal import Decimal as D
import json

import frappe
import pytest

from zatca_erpgulf.ksa_compliance.advance_ledger_budget import AdvanceLedgerBudgetError
from zatca_erpgulf.zatca_erpgulf import advance_deduction as advances, advance_ledger_release as release
from zatca_erpgulf.zatca_erpgulf.advance_payment_collection import HEADER_FIELDS, REFERENCE_FIELDS
from zatca_erpgulf.zatca_erpgulf.tests.test_advance_ledger_release_mariadb import (
    pytestmark, isolated_server, connections, ledger_connection, setup_case, store_doc, store_gl, new_final,
)
from zatca_erpgulf.zatca_erpgulf.tests.test_advance_ledger_posting_mariadb import posting_doc
from zatca_erpgulf.zatca_erpgulf.tests.test_advance_financial_pipeline import allocate
from zatca_erpgulf.zatca_erpgulf.tests.test_advance_payment_collection_mariadb import native_receipt, receipt_rows
from zatca_erpgulf.zatca_erpgulf.tests.test_advance_outstanding_refresh_mariadb import stored, native_expected, final_pos
from zatca_erpgulf.zatca_erpgulf.tests.test_advance_account_bridge_mariadb import destination, ordinary_return
from zatca_erpgulf.zatca_erpgulf.tests.test_calculation_precision import upstream16
from zatca_erpgulf.zatca_erpgulf.tests.test_native_financial_calculation import NativeRecord
from zatca_erpgulf.zatca_erpgulf.tests.test_baseline_tax_compatibility import input_snapshot
from zatca_erpgulf.zatca_erpgulf.tests.test_advance_receivable_projection_mariadb import cash_rows, save_extra_cash
from zatca_erpgulf.zatca_erpgulf import historical_financial_xml
from zatca_erpgulf.zatca_erpgulf.tests.test_financial_xml_validation import validate
from zatca_erpgulf.zatca_erpgulf.template_vat_source import DeclaredVatError


PAYMENT_HEADER = ('name', 'docstatus', 'company', 'party_type', 'party',
    'book_advance_payments_in_separate_party_account', 'difference_amount', *HEADER_FIELDS)
PAYMENT_MONEY = frozenset(('paid_amount', 'received_amount', 'base_paid_amount', 'base_received_amount',
    'total_allocated_amount', 'base_total_allocated_amount', 'unallocated_amount', 'difference_amount',
    'source_exchange_rate', 'target_exchange_rate', 'allocated_amount', 'exchange_rate', 'exchange_gain_loss'))


@pytest.fixture(autouse=True)
def owned_receipt_tables(ledger_connection):
    """DDL precedes every voucher; only this module's private ORM seam uses it."""
    def columns(fields):
        return ','.join('`'+field+'` decimal(21,9)' if field in PAYMENT_MONEY else
            '`'+field+'` int' if field in ('docstatus', 'book_advance_payments_in_separate_party_account') else
            '`'+field+'` varchar(140)' for field in fields)
    with ledger_connection.cursor() as cursor:
        for table in ('Payment Entry Reference', 'Payment Entry'):
            cursor.execute('DROP TABLE IF EXISTS `tab'+table+'`')
        cursor.execute('CREATE TABLE `tabPayment Entry` ('+columns(PAYMENT_HEADER)+
            ',fixture_deductions text,fixture_taxes text,PRIMARY KEY(name)) ENGINE=InnoDB')
        cursor.execute('CREATE TABLE `tabPayment Entry Reference` ('+columns(('parent', *REFERENCE_FIELDS))+
            ',idx int,PRIMARY KEY(name),INDEX(parent)) ENGINE=InnoDB')
        cursor.execute('ALTER TABLE `tabPayment Ledger Entry` ADD COLUMN region varchar(140)')
    ledger_connection.commit()


def save_receipt(connection, payment, *, extra_fields=()):
    fields = (*PAYMENT_HEADER, *extra_fields)
    with connection.cursor() as cursor:
        cursor.execute('REPLACE INTO `tabPayment Entry` ('+','.join('`'+field+'`' for field in fields)+
            ',fixture_deductions,fixture_taxes) VALUES ('+','.join(['%s']*(len(fields)+2))+')',
            [payment.get(field) for field in fields]+[
                json.dumps([vars(row) for row in payment.get(field) or ()]) for field in ('deductions', 'taxes')])
        cursor.execute('DELETE FROM `tabPayment Entry Reference` WHERE parent=%s', (payment.name,))
        for idx, row in enumerate(payment.references, start=1):
            cursor.execute('INSERT INTO `tabPayment Entry Reference` ('+
                ','.join('`'+field+'`' for field in ('parent', *REFERENCE_FIELDS, 'idx'))+
                ') VALUES ('+','.join(['%s']*(len(REFERENCE_FIELDS)+2))+')',
                [payment.name, *(row.get(field) for field in REFERENCE_FIELDS),
                    idx if row.get('idx') is None else row.get('idx')])


def bind_receipt_reads(c):
    if getattr(c, 'receipt_reads_bound', False): return
    original = c.runtime.get_doc
    def document(dt, name, **options):
        if dt != 'Payment Entry': return original(dt, name, **options)
        assert options == {'for_update': True}
        rows = c.runtime.db.sql('SELECT * FROM `tabPayment Entry` WHERE name=%s FOR UPDATE', (name,), as_dict=True)
        if not rows: raise frappe.DoesNotExistError('Owned fixture receipt missing')
        values = dict(rows[0])
        for field in ('deductions', 'taxes'):
            values[field] = [NativeRecord(**row) for row in json.loads(values.pop('fixture_'+field))]
        values['references'] = [NativeRecord(**row) for row in c.runtime.db.sql(
            'SELECT * FROM `tabPayment Entry Reference` WHERE parent=%s ORDER BY idx FOR UPDATE', (name,), as_dict=True)]
        return NativeRecord(doctype='Payment Entry', **values)
    c.runtime.get_doc = document
    c.receipt_reads_bound = True


def receipt(c, connection, allocated, *, amount=230, name='RECEIPT', refund=False, extra_references=(),
            signed_refund=False):
    payment, rows = native_receipt(c, allocated, amount=amount, reference_name=c.advance.name,
        name=name, refund=refund, extra_references=extra_references, signed_refund=signed_refund)
    c.records['Payment Entry', name] = payment
    c.currencies['BANK'] = 'SAR'
    c.account_types = {'BANK': 'Bank'}
    save_receipt(connection, payment)
    bind_receipt_reads(c)
    store_gl(connection, payment, rows)
    return payment


def original_cash(plan):
    external = [item for item in plan.collections if item.source_identity[0] == 'Payment Entry']
    return -sum((row.transaction for item in external for part in item.parts for row in part.movements), D(0))


@pytest.mark.parametrize('major', [15, 16])
@pytest.mark.parametrize('currency', ['SAR', 'USD'])
@pytest.mark.parametrize('allocated,amount', [(50, 50), (115, 115), (230, 230), (50, 230)])
@pytest.mark.parametrize('different_account', [False, True])
def test_current_original_receipt_funds_only_its_saved_allocation_and_exact_recorded_vectors(
        monkeypatch, upstream16, ledger_connection, major, currency, allocated, amount, different_account):
    c = setup_case(monkeypatch, upstream16, ledger_connection, major, currency=currency, party=currency)
    payment = receipt(c, ledger_connection, allocated, amount=amount)
    original_before, payment_before = input_snapshot(c.advance), input_snapshot(payment)
    if different_account: destination(c, 'SAR')
    allocate(c, 115); store_doc(ledger_connection, c.doc)
    doc, _, _ = posting_doc(c, ledger_connection, monkeypatch)
    doc.make_gl_entries()
    plan = doc.flags.zatca_advance_ledger_plan[0]
    assert original_cash(plan) == D(allocated)
    moved = min(D(allocated), D(115))
    assert -sum(row.transaction for part in plan.settlements for row in part.movements) == moved
    assert stored(ledger_connection, 'ADVANCE') == native_expected(c, 'ADVANCE') == D(115)-D(allocated)+moved
    target_account = 'AR2' if different_account else 'AR'
    expected = (D('718.39')-sum(-row.base for part in plan.settlements for row in part.movements)
        if different_account and currency == 'USD' else D(230)-moved)
    assert stored(ledger_connection, 'FINAL') == native_expected(c, 'FINAL', account=target_account) == expected
    original_after = input_snapshot(c.advance)
    for field in ('outstanding_amount', 'set_status', 'notify_update'):
        original_after.pop(field, None)
        original_before.pop(field, None)
    assert original_after == original_before
    assert input_snapshot(payment) == payment_before
    replay = advances.append_advance_deduction_gl_entries(doc, [])
    assert doc.flags.zatca_advance_ledger_plan[0] == plan
    assert replay
    release.finalize_posted_releases(c.runtime, doc)
    assert all('for update' in statement.lower() for statement, _ in c.sql_trace
        if "where voucher_type='Payment Entry'" in statement)


@pytest.mark.parametrize('major', [15, 16])
@pytest.mark.parametrize('currency', ['SAR', 'USD'])
def test_other_invoice_allocation_and_unallocated_cash_are_not_transferred_twice(
        monkeypatch, upstream16, ledger_connection, major, currency):
    c = setup_case(monkeypatch, upstream16, ledger_connection, major, currency=currency, party=currency)
    receipt(c, ledger_connection, 50, extra_references=[(c.doc.name, 65)])
    allocate(c, 115); store_doc(ledger_connection, c.doc)
    doc, _, _ = posting_doc(c, ledger_connection, monkeypatch); doc.make_gl_entries()
    plan = doc.flags.zatca_advance_ledger_plan[0]
    assert original_cash(plan) == D(50)
    assert -sum(row.transaction for part in plan.settlements for row in part.movements) == D(50)
    assert stored(ledger_connection, 'ADVANCE') == native_expected(c, 'ADVANCE') == D(115)
    assert stored(ledger_connection, 'FINAL') == native_expected(c, 'FINAL') == D(115)
    assert stored(ledger_connection, 'FINAL') != D(0)  # Its unallocated115 is still the receipt's credit.


@pytest.mark.parametrize('major', [15, 16])
@pytest.mark.parametrize('currency', ['SAR', 'USD'])
@pytest.mark.parametrize('refunded', [0, 25, 115])
@pytest.mark.parametrize('signed_refund', [False, True])
def test_separate_native_refund_reduces_the_source_cash_pool_without_reversing_fiscal_vat(
        monkeypatch, upstream16, ledger_connection, major, currency, refunded, signed_refund):
    c = setup_case(monkeypatch, upstream16, ledger_connection, major, currency=currency, party=currency)
    receipt(c, ledger_connection, 115, amount=115)
    if refunded: receipt(c, ledger_connection, refunded, amount=refunded, name='REFUND', refund=True,
        signed_refund=signed_refund)
    allocate(c, 115); store_doc(ledger_connection, c.doc)
    doc, _, _ = posting_doc(c, ledger_connection, monkeypatch); doc.make_gl_entries()
    plan = doc.flags.zatca_advance_ledger_plan[0]
    assert original_cash(plan) == D(115-refunded)
    assert -sum((row.transaction for part in plan.settlements for row in part.movements), D(0)) == D(115-refunded)
    assert stored(ledger_connection, 'ADVANCE') == native_expected(c, 'ADVANCE') == D(115)
    assert stored(ledger_connection, 'FINAL') == native_expected(c, 'FINAL') == D(115+refunded)


@pytest.mark.parametrize('major', [15, 16])
@pytest.mark.parametrize('self_outstanding', [False, True])
def test_final_return_releases_the_exact_external_funding_back_to_the_original_pool(
        monkeypatch, upstream16, ledger_connection, major, self_outstanding):
    c = setup_case(monkeypatch, upstream16, ledger_connection, major)
    receipt(c, ledger_connection, 230)
    allocate(c, 115); final_pos(c, 115); store_doc(ledger_connection, c.doc)
    doc, _, _ = posting_doc(c, ledger_connection, monkeypatch); doc.make_gl_entries()
    returned = ordinary_return(c, major, self_outstanding=self_outstanding)
    c.doc = returned
    final_pos(c, -57.5)
    advances.validate_sales_invoice_advance_deductions_on_submit(returned)
    ret, _, _ = posting_doc(c, ledger_connection, monkeypatch, install_ledger=False)
    store_doc(ledger_connection, ret); ret.make_gl_entries()
    assert sum(row.transaction for part in ret.flags.zatca_advance_ledger_plan[0].settlements for row in part.movements) == D('57.50')
    assert stored(ledger_connection, 'ADVANCE') == D(0)
    assert stored(ledger_connection, 'RETURN' if self_outstanding else 'FINAL') == D(0)
    c.doc = doc
    new_final(c, 'SECOND'); c.doc.is_pos, c.doc.payments = 0, []
    allocate(c, 172.5); store_doc(ledger_connection, c.doc)
    second, _, _ = posting_doc(c, ledger_connection, monkeypatch, install_ledger=False); second.make_gl_entries()
    assert -sum(row.transaction for part in second.flags.zatca_advance_ledger_plan[0].settlements for row in part.movements) == D('172.50')
    assert stored(ledger_connection, 'ADVANCE') == D(0)


FAULTS = ['cancelled-document', 'party', 'company', 'reference', 'reference-amount', 'allocation-total',
    'bank-header', 'party-base-header', 'bank-type', 'separate-account', 'deduction', 'tax', 'exchange-journal',
    'ple-missing', 'ple-reference', 'ple-dimension', 'ple-amount', 'ple-company', 'ple-draft',
    'gl-bank', 'gl-party', 'gl-currency', 'gl-origin', 'unknown-voucher', 'mixed-offset']


@pytest.mark.parametrize('fault', FAULTS)
def test_inconsistent_receipt_evidence_holds_before_extending_the_custom_gl_map(
        monkeypatch, upstream16, ledger_connection, fault):
    c = setup_case(monkeypatch, upstream16, ledger_connection, 16, currency='SAR', party='SAR')
    payment = receipt(c, ledger_connection, 115, refund=fault == 'mixed-offset', signed_refund=fault == 'mixed-offset')
    allocate(c, 115); store_doc(ledger_connection, c.doc)
    doc, core, _ = posting_doc(c, ledger_connection, monkeypatch)
    if fault == 'cancelled-document': payment.docstatus = 2
    elif fault == 'party': payment.party = 'OTHER'
    elif fault == 'company': payment.company = 'OTHER'
    elif fault == 'reference': payment.references[0].reference_name = 'FINAL'
    elif fault == 'reference-amount': payment.references[0].allocated_amount = 114
    elif fault == 'allocation-total': payment.total_allocated_amount = 114
    elif fault == 'bank-header': payment.received_amount = 229
    elif fault == 'party-base-header': payment.base_paid_amount = 229
    elif fault == 'bank-type': c.account_types['BANK'] = 'Expense'
    elif fault == 'separate-account': payment.book_advance_payments_in_separate_party_account = 1
    elif fault == 'deduction': payment.deductions = [NativeRecord(account='WRITE', amount=1)]
    elif fault == 'tax': payment.taxes = [NativeRecord(account_head='TAX-ACCOUNT-0', tax_amount=1)]
    elif fault == 'exchange-journal': payment.references[0].exchange_gain_loss = 1
    elif fault == 'mixed-offset':
        payment.references.append(NativeRecord(name='OFFSET', reference_doctype='Sales Invoice',
            reference_name='FINAL', allocated_amount=1, exchange_rate=1, exchange_gain_loss=0))
    else:
        with ledger_connection.cursor() as cursor:
            if fault == 'ple-missing': cursor.execute("DELETE FROM `tabPayment Ledger Entry` WHERE voucher_no='RECEIPT'")
            elif fault == 'ple-reference': cursor.execute("UPDATE `tabPayment Ledger Entry` SET against_voucher_no='FINAL' WHERE voucher_no='RECEIPT' AND against_voucher_no='ADVANCE'")
            elif fault == 'ple-dimension': cursor.execute("UPDATE `tabPayment Ledger Entry` SET project='OTHER' WHERE voucher_no='RECEIPT'")
            elif fault == 'ple-amount': cursor.execute("UPDATE `tabPayment Ledger Entry` SET amount=amount+1 WHERE voucher_no='RECEIPT'")
            elif fault == 'ple-company': cursor.execute("UPDATE `tabPayment Ledger Entry` SET company='OTHER' WHERE voucher_no='RECEIPT'")
            elif fault == 'ple-draft': cursor.execute("UPDATE `tabPayment Ledger Entry` SET docstatus=0 WHERE voucher_no='RECEIPT'")
            elif fault == 'gl-bank': cursor.execute("UPDATE `tabGL Entry` SET debit=debit-1,debit_in_account_currency=debit_in_account_currency-1,debit_in_transaction_currency=debit_in_transaction_currency-1 WHERE voucher_no='RECEIPT' AND account='BANK'")
            elif fault == 'gl-party': cursor.execute("UPDATE `tabGL Entry` SET party='OTHER' WHERE voucher_no='RECEIPT' AND account='BANK'")
            elif fault == 'gl-currency': cursor.execute("UPDATE `tabGL Entry` SET transaction_currency='USD' WHERE voucher_no='RECEIPT'")
            elif fault == 'gl-origin': cursor.execute("UPDATE `tabGL Entry` SET company='OTHER' WHERE voucher_no='RECEIPT' AND account='BANK'")
            else: cursor.execute("UPDATE `tabGL Entry` SET voucher_type='Journal Entry' WHERE voucher_no='RECEIPT'")
    save_receipt(ledger_connection, payment)
    untouched = [frappe._dict(account='EXISTING')]
    with pytest.raises(DeclaredVatError): advances.append_advance_deduction_gl_entries(doc, untouched)
    assert untouched == [frappe._dict(account='EXISTING')]
    assert core == []


@pytest.mark.parametrize('major', [15, 16])
def test_posted_guard_rechecks_the_current_receipt_declaration_with_identical_fiscal_vectors(
        monkeypatch, upstream16, ledger_connection, major):
    c = setup_case(monkeypatch, upstream16, ledger_connection, major, currency='SAR', party='SAR')
    payment = receipt(c, ledger_connection, 230)
    allocate(c, 115); store_doc(ledger_connection, c.doc)
    doc, _, _ = posting_doc(c, ledger_connection, monkeypatch); doc.make_gl_entries()
    payment.references[0].name += '-CHANGED'
    save_receipt(ledger_connection, payment)
    with pytest.raises(AdvanceLedgerBudgetError, match='advance_recorded_collection_changed'):
        release.verify_posted_releases(c.runtime, doc)


@pytest.mark.parametrize('major', [15, 16])
@pytest.mark.parametrize('currency', ['SAR', 'USD'])
def test_two_finals_exhaust_only_the_receipts_recorded_original_vectors(
        monkeypatch, upstream16, ledger_connection, major, currency):
    c = setup_case(monkeypatch, upstream16, ledger_connection, major, currency=currency, party=currency)
    receipt(c, ledger_connection, 230)
    allocate(c, 115); store_doc(ledger_connection, c.doc)
    first, _, _ = posting_doc(c, ledger_connection, monkeypatch); first.make_gl_entries()
    first_plan = first.flags.zatca_advance_ledger_plan[0]
    new_final(c, 'SECOND'); allocate(c, 115); store_doc(ledger_connection, c.doc)
    second, _, _ = posting_doc(c, ledger_connection, monkeypatch, install_ledger=False); second.make_gl_entries()
    second_plan = second.flags.zatca_advance_ledger_plan[0]
    assert sum(-row.transaction for plan in (first_plan, second_plan) for part in plan.settlements for row in part.movements) == D(230)
    bases = [sum(-row.base for part in plan.settlements for row in part.movements) for plan in (first_plan, second_plan)]
    assert bases == ([D('359.20'), D('359.19')] if currency == 'USD' else [D(115), D(115)])
    assert stored(ledger_connection, 'ADVANCE') == native_expected(c, 'ADVANCE') == D(0)
    assert stored(ledger_connection, 'SECOND') == native_expected(c, 'SECOND') == D(115)


@pytest.mark.parametrize('major', [15, 16])
@pytest.mark.parametrize('currency', ['SAR', 'USD'])
def test_a_fully_cancelled_receipt_supplies_no_cash_and_leaves_the_fiscal_release_intact(
        monkeypatch, upstream16, ledger_connection, major, currency):
    c = setup_case(monkeypatch, upstream16, ledger_connection, major, currency=currency, party=currency)
    payment = receipt(c, ledger_connection, 230)
    payment.docstatus = 2
    save_receipt(ledger_connection, payment)
    with ledger_connection.cursor() as cursor:
        cursor.execute("UPDATE `tabGL Entry` SET is_cancelled=1 WHERE voucher_no='RECEIPT'")
    allocate(c, 115); store_doc(ledger_connection, c.doc)
    doc, _, _ = posting_doc(c, ledger_connection, monkeypatch); doc.make_gl_entries()
    plan = doc.flags.zatca_advance_ledger_plan[0]
    assert original_cash(plan) == D(0) and plan.settlements == ()
    assert stored(ledger_connection, 'ADVANCE') == D(115)
    assert stored(ledger_connection, 'FINAL') == D(230)


@pytest.mark.parametrize('major', [15, 16])
@pytest.mark.parametrize('isolation', ['REPEATABLE READ', 'READ COMMITTED'])
def test_receipt_and_reference_current_reads_ignore_an_older_transaction_snapshot(
        monkeypatch, upstream16, ledger_connection, connections, major, isolation):
    c = setup_case(monkeypatch, upstream16, ledger_connection, major, currency='SAR', party='SAR')
    first, second = ledger_connection, connections(isolation)
    active = [first]
    def sql(statement, values, *, as_dict=False):
        c.sql_trace.append((statement, values))
        with active[0].cursor() as cursor:
            cursor.execute(statement, values)
            rows = cursor.fetchall()
            return [frappe._dict(zip([field[0] for field in cursor.description], row)) for row in rows] if as_dict else rows
    c.runtime.db.sql = sql
    receipt(c, first, 230)
    allocate(c, 230)
    posting_doc(c, first, monkeypatch, connection_provider=lambda: active[0])
    first.commit()
    with second.cursor() as cursor:
        cursor.execute("SELECT allocated_amount FROM `tabPayment Entry Reference` WHERE parent='RECEIPT'")
        assert cursor.fetchone()[0] == D(230)
    # A committed, internally consistent native reallocation leaves115 on the
    # original and115 unallocated. The old ordinary reader remains old under RR.
    with first.cursor() as cursor:
        cursor.execute("DELETE FROM `tabGL Entry` WHERE voucher_no='RECEIPT'")
        cursor.execute("DELETE FROM `tabPayment Ledger Entry` WHERE voucher_no='RECEIPT'")
    receipt(c, first, 115)
    rows = c.runtime.db.sql("SELECT * FROM `tabGL Entry` WHERE voucher_no='RECEIPT'", (), as_dict=True)
    c.ple_create(rows, update_outstanding='No')
    first.commit()
    active[0] = second
    store_doc(second, c.doc)
    doc, _, _ = posting_doc(c, second, monkeypatch, install_ledger=False)
    doc.make_gl_entries()
    assert original_cash(doc.flags.zatca_advance_ledger_plan[0]) == D(115)
    assert stored(second, 'ADVANCE') == D(0)
    assert stored(second, 'FINAL') == D(115)
    with second.cursor() as cursor:
        cursor.execute("SELECT allocated_amount FROM `tabPayment Entry Reference` WHERE parent='RECEIPT'")
        assert cursor.fetchone()[0] == D(230 if isolation == 'REPEATABLE READ' else 115)
    second.rollback()
    with first.cursor() as cursor:
        cursor.execute("SELECT count(*) FROM `tabGL Entry` WHERE voucher_no='FINAL'")
        assert cursor.fetchone()[0] == 0


@pytest.mark.parametrize('major', [15, 16])
@pytest.mark.parametrize('allocated', [50, 230])
@pytest.mark.parametrize('different_account', [False, True])
def test_local_source_ar_can_use_foreign_bank_only_when_recorded_native_transaction_units_exist(
        monkeypatch, upstream16, ledger_connection, major, allocated, different_account):
    c = setup_case(monkeypatch, upstream16, ledger_connection, major, party='SAR')
    payment, base = local_party_receipt(c, ledger_connection, allocated, bank_currency='USD')
    assert payment.transaction_currency == c.advance.currency == 'USD'
    if different_account: destination(c, 'USD')
    allocate(c, 115); store_doc(ledger_connection, c.doc)
    doc, _, _ = posting_doc(c, ledger_connection, monkeypatch); doc.make_gl_entries()
    plan = doc.flags.zatca_advance_ledger_plan[0]
    assert original_cash(plan) == D(allocated)
    moved = min(D(allocated), D(115))
    transfer_base = sum(-row.base for part in plan.settlements for row in part.movements)
    assert stored(ledger_connection, 'ADVANCE') == native_expected(c, 'ADVANCE') == D('718.39')-D(str(base))-D('359.20')+transfer_base
    target_account = 'AR2' if different_account else 'AR'
    expected = D(230)-moved if different_account else D('718.39')-transfer_base
    assert stored(ledger_connection, 'FINAL') == native_expected(c, 'FINAL', account=target_account) == expected


def local_party_receipt(c, connection, allocated, *, bank_currency):
    """An actual local-AR reference is in SAR, irrespective of bank currency."""
    base = c.flt(allocated*c.doc.conversion_rate, 2)
    payment = NativeRecord(doctype='Payment Entry', name='RECEIPT', docstatus=1, company=c.doc.company,
        party_type='Customer', party=c.doc.customer, payment_type='Receive', cost_center='COST',
        currency='USD', posting_date=c.doc.posting_date, party_account='AR', party_account_currency='SAR',
        paid_from='AR', paid_from_account_currency='SAR', paid_to='BANK', paid_to_account_currency=bank_currency,
        paid_amount=base, base_paid_amount=base, received_amount=allocated if bank_currency == 'USD' else base,
        base_received_amount=base, source_exchange_rate=1,
        target_exchange_rate=c.doc.conversion_rate if bank_currency == 'USD' else 1,
        total_allocated_amount=base, base_total_allocated_amount=base, unallocated_amount=0,
        difference_amount=0, book_advance_payments_in_separate_party_account=0,
        deductions=[], taxes=[], references=[NativeRecord(name='RECEIPT-REFERENCE', reference_doctype='Sales Invoice',
            reference_name=c.advance.name, allocated_amount=base, exchange_rate=1,
            advance_voucher_type=None, advance_voucher_no=None)])
    payment.precision = lambda field: 2
    rows = receipt_rows(c, payment)
    payment.currency = payment.transaction_currency
    c.currencies['BANK'], c.account_types = bank_currency, {'BANK': 'Bank'}
    save_receipt(connection, payment); bind_receipt_reads(c); store_gl(connection, payment, rows)
    return payment, base


@pytest.mark.parametrize('major', [15, 16])
def test_local_only_receipt_has_no_foreign_invoice_vector_to_reconstruct(
        monkeypatch, upstream16, ledger_connection, major):
    c = setup_case(monkeypatch, upstream16, ledger_connection, major, party='SAR')
    # Native local/local PaymentEntry selects SAR. Its saved reference numbers
    # alone cannot authenticate a USD vector through a division by today's rate.
    payment, _ = local_party_receipt(c, ledger_connection, 115, bank_currency='SAR')
    assert payment.transaction_currency == 'SAR'
    allocate(c, 115); store_doc(ledger_connection, c.doc)
    doc, core, _ = posting_doc(c, ledger_connection, monkeypatch)
    with pytest.raises(DeclaredVatError, match='advance_payment_transaction_currency'):
        doc.make_gl_entries()
    assert core == []


@pytest.mark.parametrize('major', [15, 16])
@pytest.mark.parametrize('currency', ['SAR', 'USD'])
def test_own_pos_collection_and_original_receipt_join_without_counting_either_twice(
        monkeypatch, upstream16, ledger_connection, major, currency):
    c = setup_case(monkeypatch, upstream16, ledger_connection, major, currency=currency, party=currency)
    save_extra_cash(ledger_connection, c.advance, cash_rows(c, c.advance, 50))
    receipt(c, ledger_connection, 65, amount=65)
    allocate(c, 115); store_doc(ledger_connection, c.doc)
    doc, _, _ = posting_doc(c, ledger_connection, monkeypatch); doc.make_gl_entries()
    plan = doc.flags.zatca_advance_ledger_plan[0]
    assert original_cash(plan) == D(65)
    assert -sum(row.transaction for part in plan.settlements for row in part.movements) == D(115)
    assert stored(ledger_connection, 'ADVANCE') == native_expected(c, 'ADVANCE') == D(115)
    assert stored(ledger_connection, 'FINAL') == native_expected(c, 'FINAL') == D(115)


@pytest.mark.parametrize('major', [15, 16])
def test_new_receipt_refund_cannot_legitimize_an_already_overdrawn_funding_history(
        monkeypatch, upstream16, ledger_connection, major):
    c = setup_case(monkeypatch, upstream16, ledger_connection, major, currency='SAR', party='SAR')
    receipt(c, ledger_connection, 230)
    allocate(c, 115); store_doc(ledger_connection, c.doc)
    doc, _, _ = posting_doc(c, ledger_connection, monkeypatch); doc.make_gl_entries()
    payment = receipt(c, ledger_connection, 150, amount=150, name='REFUND', refund=True)
    rows = c.runtime.db.sql("SELECT * FROM `tabGL Entry` WHERE voucher_no=%s", (payment.name,), as_dict=True)
    c.ple_create(rows, update_outstanding='No')
    new_final(c, 'SECOND'); allocate(c, 115); store_doc(ledger_connection, c.doc)
    second, core, _ = posting_doc(c, ledger_connection, monkeypatch, install_ledger=False)
    with pytest.raises(DeclaredVatError): second.make_gl_entries()
    assert core == []
    with ledger_connection.cursor() as cursor:
        cursor.execute("SELECT count(*) FROM `tabGL Entry` WHERE voucher_no='SECOND'")
        assert cursor.fetchone()[0] == 0


@pytest.mark.parametrize('major', [15, 16])
def test_receipt_funding_changes_no_current_financial_xml_or_issued_original_reference(
        monkeypatch, upstream16, ledger_connection, major):
    c = setup_case(monkeypatch, upstream16, ledger_connection, major)
    c.doc.custom_zatca_prepaid_amount = 0
    allocate(c, 115)
    original_reference = c.advance.custom_uuid, c.advance.posting_date, c.advance.posting_time
    before = historical_financial_xml.render_current_financial_xml(c.doc, runtime=c.runtime)
    validate(before, c.doc, c.records)
    receipt(c, ledger_connection, 50, amount=230)
    store_doc(ledger_connection, c.doc)
    doc, _, _ = posting_doc(c, ledger_connection, monkeypatch); doc.make_gl_entries()
    after = historical_financial_xml.render_current_financial_xml(doc, runtime=c.runtime)
    validate(after, doc, c.records)
    assert after == before
    assert (c.advance.custom_uuid, c.advance.posting_date, c.advance.posting_time) == original_reference
    assert doc.custom_zatca_prepaid_amount == 115
    assert -sum(row.transaction for part in doc.flags.zatca_advance_ledger_plan[0].settlements for row in part.movements) == D(50)


@pytest.mark.parametrize('major', [15, 16])
@pytest.mark.parametrize('corrupt', [False, True])
def test_shared_custom_payment_dimension_is_preserved_and_matched_in_current_ple(
        monkeypatch, upstream16, ledger_connection, major, corrupt):
    c = setup_case(monkeypatch, upstream16, ledger_connection, major, currency='SAR', party='SAR')
    receipt(c, ledger_connection, 230)
    c.runtime.get_all = lambda dt, **kw: [frappe._dict(fieldname='region')] if dt == 'Accounting Dimension' else []
    c.methods['get_dimensions'] = lambda: ([frappe._dict(fieldname='region')], [])
    from .advance_payment_ledger_fixture import PLE_FIELDS
    c.payment_ledger_fields = (*PLE_FIELDS, 'region')
    with ledger_connection.cursor() as cursor:
        cursor.execute("UPDATE `tabGL Entry` SET region='NORTH' WHERE voucher_no='RECEIPT'")
    allocate(c, 115); store_doc(ledger_connection, c.doc)
    doc, core, _ = posting_doc(c, ledger_connection, monkeypatch)
    if corrupt:
        with ledger_connection.cursor() as cursor:
            cursor.execute("UPDATE `tabPayment Ledger Entry` SET region='SOUTH' WHERE voucher_no='RECEIPT'")
        with pytest.raises(DeclaredVatError, match='advance_payment_ledger_mismatch'): doc.make_gl_entries()
        assert core == []
    else:
        doc.make_gl_entries()
        plan = doc.flags.zatca_advance_ledger_plan[0]
        assert all(dict(row.key.dimensions)['region'] == 'NORTH' for part in plan.settlements for row in part.movements)
        assert stored(ledger_connection, 'ADVANCE') == D(0)
        assert stored(ledger_connection, 'FINAL') == D(115)
