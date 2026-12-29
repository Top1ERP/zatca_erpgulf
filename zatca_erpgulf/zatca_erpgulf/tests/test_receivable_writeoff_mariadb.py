"""Recorded carrying drafts and pinned native monetary/GL bodies on owned SQL."""

import ast
import copy
from decimal import Decimal
import hashlib
import json
from pathlib import Path
from types import SimpleNamespace

import frappe
import pytest

from .test_receivable_selector_mariadb import (
    pytestmark, isolated_server, connections, ledger_connection, owned_report_dates,
    owned_snapshot_masters, owned_selector_headers, prepared, Reconciliation,
)
from .test_calculation_precision import upstream16
from .advance_receivable_native_fixture import display_queries
from zatca_erpgulf.zatca_erpgulf import receivable_writeoff as service
from zatca_erpgulf.zatca_erpgulf import receivable_writeoff_history
from zatca_erpgulf.zatca_erpgulf.template_vat_source import DeclaredVatError
from zatca_erpgulf.zatca_erpgulf import journal_exchange_currency
from zatca_erpgulf.zatca_erpgulf.template_vat_source import fail_declared_vat
from zatca_erpgulf.ksa_compliance.advance_ledger_budget import AdvanceLedgerBudgetError
from .journal_exchange_native_fixture import journal_namespace


def context(monkeypatch, upstream16, connection, major, **options):
    c, doc, namespace, native = prepared(monkeypatch, upstream16, connection, major, **options)
    monkeypatch.setattr(service, 'frappe', namespace['frappe'])
    monkeypatch.setattr(service, '_', str)
    monkeypatch.setattr(service, 'supports_advance_deduction_schema', lambda: True)
    monkeypatch.setattr(service, 'build_qb_match_conditions', lambda dt: [])
    monkeypatch.setattr(service, 'flt', c.flt)
    monkeypatch.setattr(service, 'erpnext', SimpleNamespace(get_default_cost_center=lambda company: doc.cost_center))
    record = json.loads((Path(__file__).with_name('fixtures')/'receivable_writeoff_native_oracle.json').read_text())[str(major)]
    from .test_advance_financial_pipeline import ROOTS
    assert hashlib.sha256((ROOTS[major]/record['file']).read_bytes()).hexdigest() == record['sha256']
    metadata = record['account_metadata']
    assert hashlib.sha256((ROOTS[major]/metadata['file']).read_bytes()).hexdigest() == metadata['sha256']
    settings = record['journal_metadata']
    assert hashlib.sha256((ROOTS[major]/settings['file']).read_bytes()).hexdigest() == settings['sha256']
    assert settings['fields']['write_off_based_on']['default'] == 'Accounts Receivable'
    assert settings['fields']['write_off_based_on']['depends_on'] == "eval:doc.voucher_type == 'Write Off Entry'"
    assert settings['fields']['write_off_amount']['options'] == 'Company:company:default_currency'
    scope = dict(namespace)
    methods = {}
    for name, source in record['excerpts'].items():
        assert hashlib.sha256(source.encode()).hexdigest() == record['excerpt_sha256'][name]
        node = ast.parse(source).body[0]; node.decorator_list = []
        exec(compile(ast.fix_missing_locations(ast.Module(body=[node], type_ignores=[])), 'pinned-writeoff/'+name, 'exec'), scope)
        methods[name] = scope[name]
    # Actual native rate/conversion/GL bodies. Master lookups and common GL
    # metadata below are explicit services, never another monetary projection.
    journal_scope = journal_namespace(c, major)
    for name in ('set_exchange_rate', 'set_amounts_in_company_currency', 'set_total_debit_credit', 'build_gl_map'):
        methods[name] = journal_scope[name]
    def cached(dt, name, fields, **kw):
        assert dt == 'Account'
        values = dict(company=doc.company, account_currency=c.currencies.get(name, 'SAR'),
            account_type='Receivable' if name in c.receivable_accounts else 'Expense', root_type='Asset')
        return frappe._dict({field: values[field] for field in fields}) if isinstance(fields, list) else values[fields]
    journal_scope['frappe'] = namespace['frappe']
    namespace['frappe'].get_cached_value = cached
    journal_scope['erpnext'] = SimpleNamespace(get_company_currency=lambda company: 'SAR')
    journal_scope['get_advance_payment_doctypes'] = lambda: ['Sales Order', 'Purchase Order']
    parent = type('NativeJournal', (Reconciliation,), methods)
    parent.set_onload = lambda self, key, value: self.setdefault('__onload', frappe._dict()).update({key: value})
    path = Path(__file__).resolve().parents[2]/'overrides/advance_receivables.py'
    node = next(node for node in ast.parse(path.read_bytes()).body if isinstance(node, ast.ClassDef) and node.name == 'ZatcaJournalEntry')
    for method in node.body:
        if isinstance(method, ast.FunctionDef): method.decorator_list = []
    child_scope = dict(JournalEntry=parent, receivable_writeoff=service,
        receivable_writeoff_history=receivable_writeoff_history, flt=c.flt, frappe=namespace['frappe'], _=str,
        AdvanceLedgerBudgetError=AdvanceLedgerBudgetError, journal_exchange_currency=journal_exchange_currency,
        fail_declared_vat=fail_declared_vat)
    exec(compile(ast.fix_missing_locations(ast.Module(body=[node], type_ignores=[])), str(path), 'exec'), child_scope)
    journal = child_scope['ZatcaJournalEntry'](company=doc.company, write_off_based_on='Accounts Receivable',
        write_off_amount=0, accounts=[], voucher_type='Write Off Entry', multi_currency=0, difference=0,
        # Explicit child precision comes from native metadata; the default
        # Currency precision2 is a declared settings service, not a site read.
        precision=lambda field, *args: int(metadata['fields'].get(field, {}).get('precision') or 2),
        company_currency='SAR', posting_date=doc.posting_date, flags=frappe._dict(),
        doctype='Journal Entry', name='WRITEOFF', docstatus=0, due_date=doc.due_date, finance_book=None)
    def append(self, field, values):
        row = frappe._dict(debit=0, credit=0, debit_in_account_currency=0, credit_in_account_currency=0,
            idx=len(self[field])+1, name='WRITE-ROW-'+str(len(self[field])+1),
            precision=lambda *args: 2, **{key: value for key, value in values.items() if key not in
                ('debit', 'credit', 'debit_in_account_currency', 'credit_in_account_currency')})
        row.update(values); self[field].append(row); return row
    parent.append = append
    def gl(values, item=None):
        return frappe._dict(company=doc.company, voucher_type='Journal Entry', voucher_no=journal.name,
            posting_date=doc.posting_date, **values)
    journal.get_gl_dict = gl
    return c, doc, namespace, parent, journal


def rows_by_name(rows):
    # Owned raw SQL keeps Decimal for accounting proof; installed Frappe's
    # NEWDECIMAL decoder supplies float to both native SQL and QB API callers.
    return {row.name: {key: float(value) if isinstance(value, Decimal) else value for key, value in row.items()} for row in rows}


@pytest.mark.parametrize('major', [15, 16])
@pytest.mark.parametrize('collected', [0, 50, 115, 230])
@pytest.mark.parametrize('currency,party', [('SAR', 'SAR'), ('USD', 'SAR')])
def test_native_builder_can_select_real_advance_debt_without_posting_or_hiding_it(
        monkeypatch, upstream16, ledger_connection, major, collected, currency, party):
    c, doc, namespace, parent, journal = context(monkeypatch, upstream16, ledger_connection, major,
        collected=collected, currency=currency, party=party)
    before = c.runtime.db.sql('SELECT * FROM `tabGL Entry` ORDER BY name', (), as_dict=True)
    before_ple = c.runtime.db.sql('SELECT * FROM `tabPayment Ledger Entry` ORDER BY name', (), as_dict=True)
    with display_queries(c, monkeypatch):
        actual = journal.get_values()
        expected = parent.get_values(journal)
        journal.get_outstanding_invoices()
    assert rows_by_name(actual) == rows_by_name(expected)
    assert ('ADVANCE' in rows_by_name(actual)) == (collected < 230)
    assert {row.reference_name for row in journal.accounts[:-1]} == set(rows_by_name(actual))
    assert Decimal(str(journal.accounts[-1].debit_in_account_currency)) == sum(
        (Decimal(str(row.outstanding_amount)) for row in actual), Decimal(0))
    assert c.runtime.db.sql('SELECT * FROM `tabGL Entry` ORDER BY name', (), as_dict=True) == before
    assert c.runtime.db.sql('SELECT * FROM `tabPayment Ledger Entry` ORDER BY name', (), as_dict=True) == before_ple


@pytest.mark.parametrize('major', [15, 16])
@pytest.mark.parametrize('maximum', [0, 100, 115, 150, 230])
def test_native_limit_is_preserved_in_the_account_unit(monkeypatch, upstream16, ledger_connection, major, maximum):
    c, doc, namespace, parent, journal = context(monkeypatch, upstream16, ledger_connection, major)
    journal.write_off_amount = maximum
    with display_queries(c, monkeypatch):
        assert rows_by_name(journal.get_values()) == rows_by_name(parent.get_values(journal))


@pytest.mark.parametrize('major', [15, 16])
@pytest.mark.parametrize('maximum,expected', [(0, {'ADVANCE', 'FINAL'}), (100, set()), (150, set()),
    ('359.19', {'ADVANCE'}), (400, {'ADVANCE'}), ('562.22', {'ADVANCE', 'FINAL'}), (921, {'ADVANCE', 'FINAL'})])
def test_native_company_currency_ceiling_is_not_compared_with_foreign_quantity(
        monkeypatch, upstream16, ledger_connection, major, maximum, expected):
    c, doc, namespace, parent, journal = context(monkeypatch, upstream16, ledger_connection, major,
        currency='USD', party='USD')
    journal.write_off_amount = maximum
    with display_queries(c, monkeypatch):
        actual = journal.get_values()
        journal.get_outstanding_invoices()
    assert {row.name for row in actual} == expected
    if expected:
        selected_base = sum(Decimal(str(row.credit)) for row in journal.accounts[:-1])
        if maximum:
            assert all(Decimal(str(row.credit)) <= Decimal(str(maximum)) for row in journal.accounts[:-1])
        assert Decimal(str(journal.accounts[-1].debit)) == selected_base


@pytest.mark.parametrize('major', [15, 16])
@pytest.mark.parametrize('saved', [0, 1, 999])
@pytest.mark.parametrize('maximum', [0, 150])
def test_stale_saved_amount_cannot_hide_or_authorize_writeoff(monkeypatch, upstream16, ledger_connection, major, saved, maximum):
    c, doc, namespace, parent, journal = context(monkeypatch, upstream16, ledger_connection, major)
    journal.write_off_amount = maximum
    with ledger_connection.cursor() as cursor:
        cursor.execute("UPDATE `tabSales Invoice` SET outstanding_amount=%s WHERE name='ADVANCE'", [saved])
    before = c.runtime.db.sql('SELECT * FROM `tabSales Invoice` ORDER BY name', (), as_dict=True)
    with display_queries(c, monkeypatch), pytest.raises(DeclaredVatError) as caught:
        journal.get_values()
    assert caught.value.canonical.endswith('receivable_writeoff_balance')
    namespace['frappe'].log_error.assert_called_once()
    assert c.runtime.db.sql('SELECT * FROM `tabSales Invoice` ORDER BY name', (), as_dict=True) == before


@pytest.mark.parametrize('major', [15, 16])
@pytest.mark.parametrize('collected', [0, 50, 115, 230])
@pytest.mark.parametrize('bridge', [False, True])
def test_foreign_account_debt_keeps_recorded_base_instead_of_a_quantity_counterleg(
        monkeypatch, upstream16, ledger_connection, major, collected, bridge):
    from .test_advance_ledger_release_mariadb import store_gl
    from zatca_erpgulf.zatca_erpgulf.receivable_selector import read_invoice_reference_vectors
    c, doc, namespace, parent, journal = context(monkeypatch, upstream16, ledger_connection, major,
        currency='USD', party='USD', collected=collected, bridge=bridge)
    before_tax = c.runtime.db.sql("SELECT name,debit,credit FROM `tabGL Entry` WHERE account NOT IN ('AR','AR2') ORDER BY name", (), as_dict=True)
    expected_base = c.runtime.db.sql("SELECT SUM(amount) FROM `tabPayment Ledger Entry` WHERE delinked=0 AND account_type='Receivable'", ())[0][0]
    with display_queries(c, monkeypatch):
        journal.get_outstanding_invoices()
        assert bool(journal.multi_currency) == any(row.account_currency != 'SAR' for row in journal.accounts)
        journal.accounts[-1].account = 'WRITEOFF-EXPENSE'
        journal.set_exchange_rate()
        journal.set_amounts_in_company_currency()
        journal.set_total_debit_credit()
        journal.validate_total_debit_and_credit()
        rows = journal.build_gl_map()
    assert journal.difference == 0
    assert all(row.transaction_currency == 'SAR' and row.transaction_exchange_rate == 1 for row in rows)
    assert Decimal(str(journal.accounts[-1].debit)) == expected_base
    assert sum(Decimal(str(row.debit_in_transaction_currency))-Decimal(str(row.credit_in_transaction_currency)) for row in rows) == 0
    # Actual native GL/currency and PLE creation/update bodies now close the
    # owned debt. Only ORM insertion/status are services, not another solver.
    c.currencies['WRITEOFF-EXPENSE'] = 'SAR'
    with ledger_connection.cursor() as cursor:
        cursor.execute('INSERT INTO `tabAccount` (name,company,account_type,account_currency) VALUES (%s,%s,%s,%s)',
            ['WRITEOFF-EXPENSE', doc.company, 'Expense', 'SAR'])
    for row in rows: c.methods['validate_currency'](row)
    journal.currency = 'SAR'  # Existing owned GL-insert seam's metadata slot.
    store_gl(ledger_connection, journal, rows)
    c.ple_create(rows, update_outstanding='Yes')
    with ledger_connection.cursor() as cursor:
        cursor.execute("SELECT account,SUM(debit-credit),SUM(debit_in_account_currency-credit_in_account_currency) FROM `tabGL Entry` WHERE is_cancelled=0 AND party_type='Customer' GROUP BY account")
        assert all(base == quantity == 0 for account, base, quantity in cursor.fetchall())
        cursor.execute("SELECT account,SUM(amount),SUM(amount_in_account_currency) FROM `tabPayment Ledger Entry` WHERE delinked=0 GROUP BY account")
        assert all(base == quantity == 0 for account, base, quantity in cursor.fetchall())
        cursor.execute('SELECT outstanding_amount FROM `tabSales Invoice`')
        assert all(value == 0 for value, in cursor.fetchall())
    with display_queries(c, monkeypatch):
        current = read_invoice_reference_vectors(['ADVANCE', 'FINAL'], company=doc.company)
    assert all(value == (0, 0) for value in current.values())
    assert c.runtime.db.sql("SELECT name,debit,credit FROM `tabGL Entry` WHERE account NOT IN ('AR','AR2') AND voucher_no!='WRITEOFF' ORDER BY name", (), as_dict=True) == before_tax


@pytest.mark.parametrize('major', [15, 16])
@pytest.mark.parametrize('denial', ['invoice', 'customer'])
def test_read_denial_precedes_ledger_snapshot(monkeypatch, upstream16, ledger_connection, major, denial):
    c, doc, namespace, parent, journal = context(monkeypatch, upstream16, ledger_connection, major)
    def permission(dt, *args, **kw):
        if dt == ('Sales Invoice' if denial == 'invoice' else 'Customer'):
            raise PermissionError('OWNED READ DENIAL')
        return True
    namespace['frappe'].has_permission = permission
    count = len(c.selector_reads)
    with display_queries(c, monkeypatch), pytest.raises(PermissionError): journal.get_values()
    assert len(c.selector_reads) == count


@pytest.mark.parametrize('major', [15, 16])
def test_frozen_previous_exclusion_hid_an_actual_unpaid_original(monkeypatch, upstream16, ledger_connection, major):
    c, doc, namespace, parent, journal = context(monkeypatch, upstream16, ledger_connection, major)
    fixture = Path(__file__).with_name('fixtures')/'advance_receivables_789e350.py'
    assert hashlib.sha256(fixture.read_bytes()).hexdigest() == 'c7a57266ecdad0895694c19992f8bf2cebd4580bb782467baa1d9690848e281e'
    selected = [node for node in ast.parse(fixture.read_bytes()).body
        if isinstance(node, (ast.ClassDef, ast.FunctionDef)) and node.name in ('ZatcaJournalEntry', '_row_value')]
    previous_scope = dict(JournalEntry=parent, get_advance_invoice_names=lambda names: {'ADVANCE'} & set(names))
    exec(compile(ast.fix_missing_locations(ast.Module(body=selected, type_ignores=[])), str(fixture), 'exec'), previous_scope)
    old = previous_scope['ZatcaJournalEntry'](dict(journal))
    with display_queries(c, monkeypatch):
        current = rows_by_name(journal.get_values())
        previous = rows_by_name(old.get_values())
    assert set(previous) == {'FINAL'} and set(current) == {'ADVANCE', 'FINAL'}
    assert current['ADVANCE']['outstanding_amount'] == 115


@pytest.mark.parametrize('major', [15, 16])
@pytest.mark.parametrize('fault,code', [('quantity','document_amount'), ('party','document_amount'),
    ('counterleg','counterleg'), ('stale-header','balance')])
def test_changed_draft_cannot_reuse_a_carried_rate_after_debt_or_identity_changes(
        monkeypatch, upstream16, ledger_connection, major, fault, code):
    c, doc, namespace, parent, journal = context(monkeypatch, upstream16, ledger_connection, major,
        currency='USD', party='USD')
    with display_queries(c, monkeypatch): journal.get_outstanding_invoices()
    journal.accounts[-1].account = 'WRITEOFF-EXPENSE'
    if fault == 'quantity': journal.accounts[0].credit_in_account_currency += 1
    elif fault == 'party': journal.accounts[0].party = 'OTHER'
    elif fault == 'counterleg': journal.accounts[-1].debit_in_account_currency += 1
    else:
        with ledger_connection.cursor() as cursor:
            cursor.execute("UPDATE `tabSales Invoice` SET outstanding_amount=1 WHERE name=%s", [journal.accounts[0].reference_name])
    before = c.runtime.db.sql('SELECT * FROM `tabGL Entry` ORDER BY name', (), as_dict=True)
    with display_queries(c, monkeypatch), pytest.raises(DeclaredVatError) as caught: journal.set_exchange_rate()
    assert caught.value.canonical.endswith('receivable_writeoff_'+code)
    namespace['frappe'].log_error.assert_called_once()
    assert c.runtime.db.sql('SELECT * FROM `tabGL Entry` ORDER BY name', (), as_dict=True) == before


@pytest.mark.parametrize('major', [15, 16])
def test_late_actual_receipt_invalidates_a_previously_generated_full_writeoff(monkeypatch, upstream16, ledger_connection, major):
    from .test_advance_payment_collection_mariadb import native_receipt
    from .test_advance_ledger_release_mariadb import store_gl
    c, doc, namespace, parent, journal = context(monkeypatch, upstream16, ledger_connection, major,
        currency='USD', party='USD')
    with display_queries(c, monkeypatch): journal.get_outstanding_invoices()
    journal.accounts[-1].account = 'WRITEOFF-EXPENSE'
    payment, gl = native_receipt(c, 30, amount=30, reference_name='ADVANCE', name='LATE-RECEIPT')
    store_gl(ledger_connection, payment, gl)
    c.ple_create(gl, update_outstanding='Yes')
    # Native receipt construction owns some db metadata services. Restore the
    # declared query/rate services without rebuilding the generated draft.
    from .test_receivable_selector_mariadb import provider
    provider(c, namespace, monkeypatch, major)
    before = c.runtime.db.sql('SELECT * FROM `tabGL Entry` ORDER BY name', (), as_dict=True)
    with display_queries(c, monkeypatch), pytest.raises(DeclaredVatError) as caught: journal.set_exchange_rate()
    assert caught.value.canonical.endswith('receivable_writeoff_document_amount')
    assert c.runtime.db.sql('SELECT * FROM `tabGL Entry` ORDER BY name', (), as_dict=True) == before


@pytest.mark.parametrize('major', [15, 16])
@pytest.mark.parametrize('fault', ['base', 'account', 'quantity'])
def test_unknown_native_gl_is_not_partially_relabelled_as_a_company_vector(
        monkeypatch, upstream16, ledger_connection, major, fault):
    c, doc, namespace, parent, journal = context(monkeypatch, upstream16, ledger_connection, major,
        currency='USD', party='USD')
    with display_queries(c, monkeypatch):
        journal.get_outstanding_invoices()
        journal.accounts[-1].account = 'WRITEOFF-EXPENSE'
        journal.set_exchange_rate(); journal.set_amounts_in_company_currency()
        rows = parent.build_gl_map(journal)
    if fault == 'base': rows[-1].debit += 1
    elif fault == 'account': rows[-1].account = 'OTHER'
    else: rows[0].credit_in_account_currency += 1
    before = copy.deepcopy(rows)
    with display_queries(c, monkeypatch), pytest.raises(DeclaredVatError) as caught: service.bind_gl(journal, rows)
    assert caught.value.canonical.endswith('receivable_writeoff_gl_amount')
    assert rows == before


def owned_counter_account(c, connection, *, name='WRITEOFF-EXPENSE', company=None, currency='SAR'):
    with connection.cursor() as cursor:
        cursor.execute('INSERT INTO `tabAccount` (name,company,account_type,account_currency) VALUES (%s,%s,%s,%s)',
            [name, company or c.doc.company, 'Expense', currency])
    c.currencies[name] = currency


def source_vector(c, reference='ADVANCE'):
    return c.runtime.db.sql("SELECT SUM(amount),SUM(amount_in_account_currency) FROM `tabPayment Ledger Entry` WHERE delinked=0 AND against_voucher_type='Sales Invoice' AND against_voucher_no=%s", [reference])[0]


@pytest.mark.parametrize('major', [15, 16])
@pytest.mark.parametrize('currency,party', [('SAR', 'SAR'), ('USD', 'USD'), ('USD', 'SAR')])
@pytest.mark.parametrize('bridge', [False, True])
@pytest.mark.parametrize('parts', [2, 3])
def test_native_partial_writeoffs_and_final_tail_close_actual_base_and_quantity(
        monkeypatch, upstream16, ledger_connection, major, currency, party, bridge, parts):
    from .test_advance_ledger_release_mariadb import store_gl
    c, doc, namespace, parent, journal = context(monkeypatch, upstream16, ledger_connection, major,
        currency=currency, party=party, bridge=bridge)
    owned_counter_account(c, ledger_connection)
    original_base, original_quantity = source_vector(c)
    final_before = source_vector(c, 'FINAL')
    original_gl = c.runtime.db.sql('SELECT * FROM `tabGL Entry` ORDER BY name', (), as_dict=True)
    step_quantity = Decimal(str(c.flt(original_quantity/parts, 2)))
    observed_base, observed_quantity = [], []
    for index in range(parts):
        current_base, current_quantity = source_vector(c)
        requested = current_quantity if index+1 == parts else step_quantity
        journal.name = 'PARTIAL-WRITEOFF-'+str(index)
        with display_queries(c, monkeypatch):
            journal.get_outstanding_invoices()
            entry = next(row for row in journal.accounts if row.reference_name == 'ADVANCE')
            counter = journal.accounts[-1]
            counter.account = 'WRITEOFF-EXPENSE'
            journal.accounts = [entry, counter]
            entry.credit_in_account_currency = float(requested)
            entry.credit = c.flt(float(requested)*float(entry.exchange_rate), 2)
            before_balance = c.runtime.db.sql('SELECT * FROM `tabGL Entry` ORDER BY name', (), as_dict=True)
            assert journal.get_balance() is None
            assert c.runtime.db.sql('SELECT * FROM `tabGL Entry` ORDER BY name', (), as_dict=True) == before_balance
            assert counter.account == 'WRITEOFF-EXPENSE' and len(journal.accounts) == 2
            assert journal.difference == 0
            # Native validation recalculates through the bound partial rate;
            # repeated validation does not allocate or round another share.
            journal.set_exchange_rate(); journal.set_amounts_in_company_currency()
            journal.set_total_debit_credit(); journal.validate_total_debit_and_credit()
            rows = journal.build_gl_map()
        share_base = Decimal(str(entry.credit)); share_quantity = Decimal(str(entry.credit_in_account_currency))
        assert 0 < share_base <= current_base and share_quantity == requested
        assert all(row.transaction_currency == 'SAR' for row in rows)
        assert counter.debit == entry.credit and counter.debit_in_account_currency == entry.credit
        for row in rows: c.methods['validate_currency'](row)
        journal.currency = 'SAR'  # Existing owned GL-insert seam only.
        store_gl(ledger_connection, journal, rows)
        c.ple_create(rows, update_outstanding='Yes')
        assert source_vector(c) == (current_base-share_base, current_quantity-requested)
        observed_base.append(share_base); observed_quantity.append(share_quantity)
    assert sum(observed_base) == original_base and sum(observed_quantity) == original_quantity
    assert source_vector(c) == (0, 0) and source_vector(c, 'FINAL') == final_before
    with ledger_connection.cursor() as cursor:
        cursor.execute("SELECT SUM(debit-credit),SUM(debit_in_account_currency-credit_in_account_currency) FROM `tabGL Entry` WHERE is_cancelled=0 AND party_type='Customer' AND COALESCE(NULLIF(against_voucher_type,''),voucher_type)='Sales Invoice' AND COALESCE(NULLIF(against_voucher,''),voucher_no)='ADVANCE'")
        assert cursor.fetchone() == (0, 0)
        cursor.execute("SELECT outstanding_amount FROM `tabSales Invoice` WHERE name='ADVANCE'")
        assert cursor.fetchone() == (0,)
    assert c.runtime.db.sql("SELECT * FROM `tabGL Entry` WHERE voucher_no NOT LIKE 'PARTIAL-WRITEOFF-%%' ORDER BY name", (), as_dict=True) == original_gl
    if currency == party == 'USD' and parts == 2:
        assert observed_base == [Decimal('179.59'), Decimal('179.60')]


@pytest.mark.parametrize('major', [15, 16])
@pytest.mark.parametrize('counter_mode', ['present', 'missing', 'blank-account'])
def test_explicit_balance_reuses_or_creates_only_one_company_counterleg(
        monkeypatch, upstream16, ledger_connection, major, counter_mode):
    c, doc, namespace, parent, journal = context(monkeypatch, upstream16, ledger_connection, major,
        currency='USD', party='USD')
    owned_counter_account(c, ledger_connection)
    with display_queries(c, monkeypatch): journal.get_outstanding_invoices()
    assert journal.get('__onload').zatca_writeoff_supported is True
    entry, counter = journal.accounts[0], journal.accounts[-1]
    entry.credit_in_account_currency = 57.5
    counter.account = 'WRITEOFF-EXPENSE' if counter_mode == 'present' else None
    counter.cost_center = 'USER-COST'
    journal.accounts = [entry] if counter_mode == 'missing' else [entry, counter]
    with display_queries(c, monkeypatch): journal.get_balance(difference_account='WRITEOFF-EXPENSE')
    assert journal.get('__onload').zatca_writeoff_supported is True
    assert len(journal.accounts) == 2 and journal.accounts[-1].account == 'WRITEOFF-EXPENSE'
    assert journal.accounts[-1].debit == entry.credit == 179.59 and journal.difference == 0
    assert journal.accounts[-1].cost_center == ('COST' if counter_mode == 'missing' else 'USER-COST')


@pytest.mark.parametrize('major', [15, 16])
@pytest.mark.parametrize('fault', ['company', 'currency', 'permission', 'submitted'])
def test_invalid_counter_or_state_cannot_mutate_the_partial_draft(
        monkeypatch, upstream16, ledger_connection, major, fault):
    c, doc, namespace, parent, journal = context(monkeypatch, upstream16, ledger_connection, major,
        currency='USD', party='USD')
    owned_counter_account(c, ledger_connection, company='OTHER' if fault == 'company' else None,
        currency='USD' if fault == 'currency' else 'SAR')
    with display_queries(c, monkeypatch): journal.get_outstanding_invoices()
    entry, counter = journal.accounts[0], journal.accounts[-1]
    entry.credit_in_account_currency = 57.5; counter.account = 'WRITEOFF-EXPENSE'
    journal.accounts = [entry, counter]
    if fault == 'submitted': journal.docstatus = 1
    if fault == 'permission':
        previous = namespace['frappe'].has_permission
        def permission(dt, *args, **kw):
            if dt == 'Account': raise PermissionError('OWNED COUNTER READ DENIAL')
            return previous(dt, *args, **kw)
        namespace['frappe'].has_permission = permission
    before = copy.deepcopy(journal.accounts)
    with display_queries(c, monkeypatch), pytest.raises(PermissionError if fault == 'permission' else DeclaredVatError):
        journal.get_balance()
    assert journal.accounts == before


@pytest.mark.parametrize('major', [15, 16])
def test_native_ordinary_balance_with_default_ar_does_not_enter_the_recorded_route(monkeypatch, upstream16, ledger_connection, major):
    c, doc, namespace, parent, journal = context(monkeypatch, upstream16, ledger_connection, major)
    with display_queries(c, monkeypatch): journal.get_outstanding_invoices()
    journal.voucher_type = 'Journal Entry'  # Native AR default remains set.
    counter = journal.accounts[-1]
    counter.debit = counter.debit_in_account_currency = 0
    journal.set_total_debit_credit()
    before = len(c.sql_trace)
    with display_queries(c, monkeypatch): journal.get_balance()
    assert counter.debit == counter.debit_in_account_currency == 295 and journal.difference == 0
    assert len(c.sql_trace) == before
