"""Actual Dunning receipt, fee evidence and original-only funding on owned SQL."""

from decimal import Decimal as D
from copy import deepcopy
import json
from types import MethodType
import frappe
import pytest

from .test_receivable_dunning_payment_mariadb import (
    pytestmark, isolated_server, connections, ledger_connection, owned_report_dates,
    owned_snapshot_masters, owned_selector_headers, owned_schedules, owned_status_tables,
    owned_fee_sources, upstream16, fee_context,
)
from .dunning_payment_native_fixture import Draft, constructor
from .payment_entry_native_fixture import native_payment, qualified_payment, native_payment_rows
from .advance_receivable_native_fixture import display_queries
from .test_advance_ledger_release_mariadb import store_gl
from .test_native_financial_calculation import NativeRecord
from .test_advance_ledger_release_mariadb import new_final, store_doc
from .test_advance_financial_pipeline import allocate
from .test_advance_ledger_posting_mariadb import posting_doc
from .test_advance_outstanding_refresh_mariadb import stored, native_expected
from .test_advance_external_receipt_mariadb import (
    PAYMENT_HEADER, PAYMENT_MONEY, save_receipt, bind_receipt_reads, original_cash,
)
from zatca_erpgulf.zatca_erpgulf import receivable_dunning_payment as service
from zatca_erpgulf.zatca_erpgulf.advance_payment_collection import REFERENCE_FIELDS, read_external_collections
from zatca_erpgulf.ksa_compliance.advance_ledger_budget import AdvanceLedgerBudgetError
from zatca_erpgulf.zatca_erpgulf import historical_financial_xml, advance_ledger_release as release


@pytest.fixture(autouse=True)
def owned_full_receipts(owned_fee_sources, ledger_connection):
    present = {'name', 'docstatus', 'company', 'party_type', 'party', 'payment_type', 'posting_date'}
    with ledger_connection.cursor() as cursor:
        for field in PAYMENT_HEADER:
            if field in present: continue
            kind = 'decimal(21,9)' if field in PAYMENT_MONEY else 'int' if field == 'book_advance_payments_in_separate_party_account' else 'varchar(140)'
            cursor.execute('ALTER TABLE `tabPayment Entry` ADD COLUMN `'+field+'` '+kind)
            present.add(field)
        cursor.execute('ALTER TABLE `tabPayment Entry` ADD COLUMN fixture_deductions longtext, ADD COLUMN fixture_taxes longtext')
        cursor.execute('ALTER TABLE `tabPayment Entry Deduction` ADD COLUMN is_exchange_gain_loss int DEFAULT 0')
        for field in (*REFERENCE_FIELDS, 'idx'):
            if field in ('reference_doctype', 'reference_name'): continue
            kind = 'decimal(21,9)' if field in PAYMENT_MONEY else 'int' if field == 'idx' else 'varchar(140)'
            cursor.execute('ALTER TABLE `tabPayment Entry Reference` ADD COLUMN `'+field+'` '+kind)
        for field in ('company', 'customer', 'currency', 'income_account', 'conversion_rate', 'posting_date'):
            kind = 'decimal(21,9)' if field == 'conversion_rate' else 'date' if field == 'posting_date' else 'varchar(140)'
            cursor.execute('ALTER TABLE `tabDunning` ADD COLUMN `'+field+'` '+kind)
    ledger_connection.commit()  # All owned fixture DDL precedes source vouchers.


def receipt_case(monkeypatch, upstream16, connection, major, currency, *, amount=10, with_fee=True,
        gross=None, bank_received=None, party_rate=None, separate=False, merge_native=False):
    c, target, runtime = fee_context(monkeypatch, upstream16, connection, major, currency=currency, has_fee=with_fee)
    with connection.cursor() as cursor:
        fields = ('company', 'customer', 'currency', 'income_account', 'conversion_rate', 'posting_date')
        cursor.execute('UPDATE `tabDunning` SET '+','.join('`'+field+'`=%s' for field in fields)+' WHERE name=%s',
            [*(target.get(field) for field in fields), target.name])
    with display_queries(c, monkeypatch):
        if bank_received is not None:
            c.currencies['FX'] = 'SAR'
            with connection.cursor() as cursor:
                cursor.execute('INSERT INTO `tabAccount` (name,company,account_type,account_currency) VALUES (%s,%s,%s,%s)',
                    ['FX', target.company, 'Expense', 'SAR'])
            cached = runtime.get_cached_value
            def cache_value(dt, name, fields, **options):
                if dt == 'Company' and fields == ('exchange_gain_loss_account', 'cost_center'):
                    assert options == {'as_dict': True}
                    return frappe._dict(exchange_gain_loss_account='FX', cost_center='COST')
                return cached(dt, name, fields, **options)
            runtime.get_cached_value = cache_value
        native, created, scope = constructor(monkeypatch, c, target, runtime, major)
        c.dunning_payment_scope = scope
        draft = service.get_payment_entry('Dunning', target.name, reference_date='2026-10-10')
        draft.references[0].allocated_amount = amount
        draft.paid_amount, draft.received_amount = scope['set_paid_amount_and_received_amount'](
            'Dunning', currency, frappe._dict(account='BANK', account_currency='SAR'),
            amount+(10 if with_fee else 0) if gross is None else gross,
            'Receive', None, target)
        if bank_received is not None: draft.received_amount = bank_received
        if party_rate is not None: draft.source_exchange_rate = party_rate
        if separate:
            c.currencies['ADVANCE-ACCOUNT'] = currency
            with connection.cursor() as cursor:
                cursor.execute('INSERT INTO `tabAccount` (name,company,account_type,account_currency) VALUES (%s,%s,%s,%s)',
                    ['ADVANCE-ACCOUNT', target.company, 'Payable', currency])
            draft.book_advance_payments_in_separate_party_account = 1
            draft.party_account = draft.paid_from = 'ADVANCE-ACCOUNT'
            for row in draft.references:
                row.account, row.reconcile_effect_on = 'AR', draft.posting_date
        draft.set_amounts()
        service.validate_fees(draft, lock=True)
        payment = native_payment(c, allocated=0, amount=0)
        for key, value in draft.items():
            if not callable(value): setattr(payment, key, value)
        payment.name, payment.docstatus = 'DUNNING-CASH', 1
        # Native child metadata initializes omitted stored Link fields to NULL.
        payment.references = [NativeRecord(**({field: None for field in REFERENCE_FIELDS} | dict(row))) for row in draft.references]
        payment.deductions = [NativeRecord(**({'is_exchange_gain_loss': 0} | dict(row))) for row in draft.deductions]
        for index, row in enumerate(payment.references, 1): row.name, row.idx = payment.name+'-REF-'+str(index), index
        for index, row in enumerate(payment.deductions, 1):
            row.name, row.idx = ('PAYMENT-FX' if row.get('is_exchange_gain_loss') else 'CASH-FEE'), index
        payment = qualified_payment(c, payment)
        if merge_native:
            from .payment_reconciliation_native_fixture import clear_native_zero_references
            clear_native_zero_references(c, payment, major)
        rows = native_payment_rows(c, payment)
        if merge_native: rows = c.methods['merge_similar_entries'](rows, precision=2)
        save_receipt(connection, payment)
        alias = 'dunning' if major == 16 else 'custom_zatca_dunning'
        if payment.deductions:
            with connection.cursor() as cursor:
                for row in payment.deductions:
                    cursor.execute('INSERT INTO `tabPayment Entry Deduction` (name,parent,account,amount,'+alias+',is_exchange_gain_loss) VALUES (%s,%s,%s,%s,%s,%s)',
                        [row.name, payment.name, row.account, row.amount, row.get(alias), row.get('is_exchange_gain_loss') or 0])
        store_native_receipt_gl(connection, payment, rows)
        c.ple_create(rows)
    owned_documents = c.runtime.get_doc
    bind_receipt_reads(c)
    native_doc, native_meta = c.runtime.get_doc, c.runtime.get_meta
    def get_doc(dt, name=None, **options):
        if isinstance(dt, dict): return owned_documents(dt, **options)
        if dt != 'Dunning': return native_doc(dt, name, **options)
        assert options == {'for_update': True}
        headers = c.runtime.db.sql('SELECT * FROM `tabDunning` WHERE name=%s FOR UPDATE', [name], as_dict=True)
        if not headers: raise frappe.DoesNotExistError('Owned Dunning source missing')
        header, = headers
        details = c.runtime.db.sql('SELECT * FROM `tabOverdue Payment` WHERE parent=%s', [name], as_dict=True)
        return NativeRecord(doctype='Dunning', overdue_payments=details, **header)
    c.runtime.get_doc = get_doc
    c.runtime.get_lazy_doc = get_doc
    c.runtime.db.db_type = 'mariadb'
    c.runtime.get_meta = lambda dt: runtime.get_meta(dt) if dt == 'Payment Entry Deduction' else native_meta(dt)
    c.account_types = dict(getattr(c, 'account_types', {}), BANK='Bank')
    if separate: c.account_types['ADVANCE-ACCOUNT'] = 'Payable'
    # Native account-type caching consults this map through the existing
    # fixture's declared master service; no source bank is inferred from name.
    original_cache = c.runtime.get_cached_value
    c.runtime.get_cached_value = lambda dt, name, field: c.account_types[name] if (
        dt == 'Account' and field == 'account_type' and name in c.account_types) else original_cache(dt, name, field)
    return c, target, payment, rows


def store_native_receipt_gl(connection, payment, rows, *, name_prefix=None):
    """Retain each native row's actual date/currency at the owned insert seam."""
    store_gl(connection, payment, rows, name_prefix=name_prefix)
    with connection.cursor() as cursor:
        for index, row in enumerate(rows):
            cursor.execute('UPDATE `tabGL Entry` SET posting_date=%s,transaction_currency=%s WHERE name=%s',
                [row.get('posting_date'), row.get('transaction_currency'), (name_prefix or payment.name)+'-GL-'+str(index)])


def observations(c):
    return read_external_collections(c.runtime, c.advance, company_currency='SAR',
        dimensions=('cost_center', 'project', 'finance_book', 'region'),
        account_currency=lambda name: c.currencies[name], round_account='ROUND')


@pytest.mark.parametrize('major', [15, 16])
@pytest.mark.parametrize('currency', ['SAR', 'USD'])
def test_native_receipt_funds_only_its_original_principal_not_fee_or_own_credit(
        monkeypatch, upstream16, ledger_connection, major, currency):
    c, target, payment, rows = receipt_case(monkeypatch, upstream16, ledger_connection, major, currency)
    with display_queries(c, monkeypatch): result = observations(c)
    assert len(result) == 1
    cash, = result[0].parts
    assert cash.kind == 'cash'
    assert -sum(row.transaction for row in cash.movements) == 10
    assert -sum(row.account for row in cash.movements) == 10
    assert -sum(row.base for row in cash.movements) == (D('31.23') if currency == 'USD' else D(10))
    assert payment.paid_amount == 20 and payment.deductions[0].amount == (-31.23 if currency == 'USD' else -10)
    assert result[0].declaration[-1][0] == 'dunning_fees'


@pytest.mark.parametrize('major', [15, 16])
@pytest.mark.parametrize('currency', ['SAR', 'USD'])
def test_native_second_final_moves_only_collected_principal_with_exact_original_fiscal_rows(
        monkeypatch, upstream16, ledger_connection, major, currency):
    c, target, payment, rows = receipt_case(monkeypatch, upstream16, ledger_connection, major, currency)
    original = c.runtime.db.sql("SELECT * FROM `tabGL Entry` WHERE voucher_no IN ('ADVANCE','FINAL','DUNNING-CASH') ORDER BY name", (), as_dict=True)
    new_final(c, 'SECOND')
    allocate(c, 115)
    store_doc(ledger_connection, c.doc)
    before_xml = historical_financial_xml.render_current_financial_xml(c.doc, runtime=c.runtime)
    doc, core, unused = posting_doc(c, ledger_connection, monkeypatch, install_ledger=False)
    with display_queries(c, monkeypatch): doc.make_gl_entries()
    plan = doc.flags.zatca_advance_ledger_plan[0]
    assert original_cash(plan) == 10
    assert -sum(row.transaction for part in plan.settlements for row in part.movements) == 10
    assert stored(ledger_connection, 'ADVANCE') == native_expected(c, 'ADVANCE') == 0
    assert stored(ledger_connection, 'SECOND') == native_expected(c, 'SECOND') == 220
    assert historical_financial_xml.render_current_financial_xml(doc, runtime=c.runtime) == before_xml
    assert c.runtime.db.sql("SELECT * FROM `tabGL Entry` WHERE voucher_no IN ('ADVANCE','FINAL','DUNNING-CASH') ORDER BY name", (), as_dict=True) == original


@pytest.mark.parametrize('major', [15, 16])
@pytest.mark.parametrize('fault', ['header-quote', 'bank-quantity', 'own-ple-quantity',
    'fee-owner', 'fee-account', 'fee-capacity', 'fee-transaction', 'bank-and-own-transaction',
    'source-company', 'source-customer', 'source-state', 'source-rate', 'unlinked', 'alias-conflict'])
def test_conflicting_fee_header_gl_ple_or_source_cannot_supply_original_cash(
        monkeypatch, upstream16, ledger_connection, major, fault):
    c, target, payment, rows = receipt_case(monkeypatch, upstream16, ledger_connection, major, 'USD')
    with ledger_connection.cursor() as cursor:
        if fault == 'header-quote': cursor.execute('UPDATE `tabPayment Entry` SET paid_amount=21 WHERE name=%s', [payment.name])
        elif fault == 'bank-quantity': cursor.execute("UPDATE `tabGL Entry` SET debit_in_account_currency=debit_in_account_currency+.01 WHERE voucher_no=%s AND account='BANK'", [payment.name])
        elif fault == 'own-ple-quantity': cursor.execute("UPDATE `tabPayment Ledger Entry` SET amount_in_account_currency=amount_in_account_currency-.000000001 WHERE voucher_no=%s AND against_voucher_type='Payment Entry'", [payment.name])
        elif fault == 'fee-transaction': cursor.execute('UPDATE `tabGL Entry` SET credit_in_transaction_currency=credit_in_transaction_currency+.01 WHERE voucher_no=%s AND account=%s', [payment.name, target.income_account])
        elif fault == 'bank-and-own-transaction':
            cursor.execute("UPDATE `tabGL Entry` SET credit_in_transaction_currency=credit_in_transaction_currency+1 WHERE voucher_no=%s AND account='AR' AND against_voucher IS NULL", [payment.name])
            cursor.execute("UPDATE `tabGL Entry` SET debit_in_transaction_currency=debit_in_transaction_currency+1 WHERE voucher_no=%s AND account='BANK'", [payment.name])
        elif fault.startswith('source-'):
            field, value = {'source-company': ('company', 'OTHER'), 'source-customer': ('customer', 'OTHER'),
                'source-state': ('docstatus', 2), 'source-rate': ('conversion_rate', 4)}[fault]
            cursor.execute('UPDATE `tabDunning` SET `'+field+'`=%s WHERE name=%s', [value, target.name])
        else:
            cursor.execute('SELECT fixture_deductions FROM `tabPayment Entry` WHERE name=%s', [payment.name])
            deductions = json.loads(cursor.fetchone()[0])
            row = deductions[0]
            alias = 'dunning' if major == 16 else 'custom_zatca_dunning'
            if fault == 'fee-owner': row[alias] = 'OTHER'
            elif fault == 'fee-account': row['account'] = 'BANK'
            elif fault == 'fee-capacity':
                row['amount'] = -32.23
                cursor.execute('UPDATE `tabPayment Entry Deduction` SET amount=-32.23 WHERE parent=%s', [payment.name])
            elif fault == 'unlinked':
                row[alias] = None
                cursor.execute('UPDATE `tabPayment Entry Deduction` SET `'+alias+'`=NULL WHERE parent=%s', [payment.name])
            elif fault == 'alias-conflict': row['custom_zatca_dunning' if major == 16 else 'dunning'] = 'OTHER'
            cursor.execute('UPDATE `tabPayment Entry` SET fixture_deductions=%s WHERE name=%s', [json.dumps(deductions), payment.name])
    def snapshot():
        return [c.runtime.db.sql('SELECT * FROM `tab'+table+'` ORDER BY name', (), as_dict=True) for table in
            ('Payment Entry', 'Payment Entry Deduction', 'GL Entry', 'Payment Ledger Entry', 'Dunning')]
    before = snapshot()
    with display_queries(c, monkeypatch), pytest.raises(AdvanceLedgerBudgetError): observations(c)
    assert snapshot() == before


def refund_receipt(c, connection, target, payment, major):
    refund = native_payment(c, allocated=0, amount=0)
    for key, value in vars(payment).items():
        if not callable(value): setattr(refund, key, deepcopy(value))
    refund.name, refund.payment_type = 'DUNNING-REFUND', 'Pay'
    refund.precision = MethodType(Draft.precision, refund)
    for first, second in (('paid_from', 'paid_to'), ('paid_from_account_currency', 'paid_to_account_currency'),
            ('paid_amount', 'received_amount'), ('base_paid_amount', 'base_received_amount'),
            ('source_exchange_rate', 'target_exchange_rate')):
        left, right = refund.get(first), refund.get(second)
        setattr(refund, first, right)
        setattr(refund, second, left)
    for index, row in enumerate(refund.references, 1):
        row.name, row.idx, row.allocated_amount = refund.name+'-REF-'+str(index), index, -row.allocated_amount
    for row in refund.deductions:
        row.name, row.amount = ('REFUND-FX' if row.get('is_exchange_gain_loss') else 'REFUND-FEE'), -row.amount
    for name in ('setup_party_account_field', 'set_amounts', 'set_received_amount', 'set_amounts_in_company_currency',
            'set_total_allocated_amount', 'set_unallocated_amount', 'set_exchange_gain_loss', 'set_difference_amount', 'get_included_taxes'):
        setattr(refund, name, MethodType(c.dunning_payment_scope[name], refund))
    refund.setup_party_account_field()
    refund.set_amounts()
    service.validate_fees(refund, lock=True)
    refund = qualified_payment(c, refund)
    rows = native_payment_rows(c, refund)
    save_receipt(connection, refund)
    alias = 'dunning' if major == 16 else 'custom_zatca_dunning'
    if refund.deductions:
        with connection.cursor() as cursor:
            for row in refund.deductions:
                cursor.execute('INSERT INTO `tabPayment Entry Deduction` (name,parent,account,amount,'+alias+',is_exchange_gain_loss) VALUES (%s,%s,%s,%s,%s,%s)',
                    [row.name, refund.name, row.account, row.amount, row.get(alias), row.get('is_exchange_gain_loss') or 0])
    store_native_receipt_gl(connection, refund, rows)
    c.ple_create(rows)
    return refund


@pytest.mark.parametrize('major', [15, 16])
@pytest.mark.parametrize('currency', ['SAR', 'USD'])
def test_native_refund_reverses_only_original_collection_before_the_next_final(
        monkeypatch, upstream16, ledger_connection, major, currency):
    c, target, payment, rows = receipt_case(monkeypatch, upstream16, ledger_connection, major, currency)
    with display_queries(c, monkeypatch):
        refund = refund_receipt(c, ledger_connection, target, payment, major)
        result = observations(c)
    assert len(result) == 2
    assert sum(row.transaction for item in result for part in item.parts for row in part.movements) == 0
    assert refund.received_amount == 20 and refund.deductions[0].amount == (31.23 if currency == 'USD' else 10)
    new_final(c, 'AFTER-REFUND')
    allocate(c, 115)
    store_doc(ledger_connection, c.doc)
    doc, core, unused = posting_doc(c, ledger_connection, monkeypatch, install_ledger=False)
    with display_queries(c, monkeypatch): doc.make_gl_entries()
    plan = doc.flags.zatca_advance_ledger_plan[0]
    assert original_cash(plan) == 0 and not plan.settlements
    assert stored(ledger_connection, 'ADVANCE') == native_expected(c, 'ADVANCE') == 0
    assert stored(ledger_connection, 'AFTER-REFUND') == native_expected(c, 'AFTER-REFUND') == 230


@pytest.mark.parametrize('major', [15, 16])
@pytest.mark.parametrize('changed', ['valuation', 'date', 'references'])
def test_posted_verification_rejects_changed_fee_source_without_rewriting_receipt(
        monkeypatch, upstream16, ledger_connection, major, changed):
    c, target, payment, rows = receipt_case(monkeypatch, upstream16, ledger_connection, major, 'SAR')
    new_final(c, 'SECOND')
    allocate(c, 115)
    store_doc(ledger_connection, c.doc)
    doc, core, unused = posting_doc(c, ledger_connection, monkeypatch, install_ledger=False)
    with display_queries(c, monkeypatch): doc.make_gl_entries()
    before = c.runtime.db.sql("SELECT * FROM `tabGL Entry` WHERE voucher_no='DUNNING-CASH' ORDER BY name", (), as_dict=True)
    with ledger_connection.cursor() as cursor:
        if changed == 'valuation': cursor.execute('UPDATE `tabDunning` SET dunning_amount=12,base_dunning_amount=12 WHERE name=%s', [target.name])
        elif changed == 'date': cursor.execute("UPDATE `tabDunning` SET posting_date='2026-10-11' WHERE name=%s", [target.name])
        else: cursor.execute("UPDATE `tabOverdue Payment` SET sales_invoice='UNRELATED' WHERE parent=%s", [target.name])
    with display_queries(c, monkeypatch), pytest.raises(AdvanceLedgerBudgetError) as caught:
        release.verify_posted_releases(c.runtime, doc)
    assert caught.value.code == 'advance_recorded_collection_changed'
    assert c.runtime.db.sql("SELECT * FROM `tabGL Entry` WHERE voucher_no='DUNNING-CASH' ORDER BY name", (), as_dict=True) == before
