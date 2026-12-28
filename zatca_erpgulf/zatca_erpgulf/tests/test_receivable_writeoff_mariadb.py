"""Recorded write-off selection and unchanged native draft builder on owned SQL."""

import ast
from decimal import Decimal
import hashlib
import json
from pathlib import Path

import frappe
import pytest

from .test_receivable_selector_mariadb import (
    pytestmark, isolated_server, connections, ledger_connection, owned_report_dates,
    owned_snapshot_masters, owned_selector_headers, prepared, Reconciliation,
)
from .test_calculation_precision import upstream16
from .advance_receivable_native_fixture import display_queries
from zatca_erpgulf.zatca_erpgulf import receivable_writeoff as service
from zatca_erpgulf.zatca_erpgulf.template_vat_source import DeclaredVatError


def context(monkeypatch, upstream16, connection, major, **options):
    c, doc, namespace, native = prepared(monkeypatch, upstream16, connection, major, **options)
    monkeypatch.setattr(service, 'frappe', namespace['frappe'])
    monkeypatch.setattr(service, '_', str)
    monkeypatch.setattr(service, 'supports_advance_deduction_schema', lambda: True)
    monkeypatch.setattr(service, 'build_qb_match_conditions', lambda dt: [])
    record = json.loads((Path(__file__).with_name('fixtures')/'receivable_writeoff_native_oracle.json').read_text())[str(major)]
    from .test_advance_financial_pipeline import ROOTS
    assert hashlib.sha256((ROOTS[major]/record['file']).read_bytes()).hexdigest() == record['sha256']
    scope = dict(namespace)
    methods = {}
    for name, source in record['excerpts'].items():
        assert hashlib.sha256(source.encode()).hexdigest() == record['excerpt_sha256'][name]
        node = ast.parse(source).body[0]; node.decorator_list = []
        exec(compile(ast.fix_missing_locations(ast.Module(body=[node], type_ignores=[])), 'pinned-writeoff/'+name, 'exec'), scope)
        methods[name] = scope[name]
    parent = type('NativeJournal', (Reconciliation,), methods)
    path = Path(__file__).resolve().parents[2]/'overrides/advance_receivables.py'
    node = next(node for node in ast.parse(path.read_bytes()).body if isinstance(node, ast.ClassDef) and node.name == 'ZatcaJournalEntry')
    child_scope = dict(JournalEntry=parent, receivable_writeoff=service)
    exec(compile(ast.fix_missing_locations(ast.Module(body=[node], type_ignores=[])), str(path), 'exec'), child_scope)
    journal = child_scope['ZatcaJournalEntry'](company=doc.company, write_off_based_on='Accounts Receivable',
        write_off_amount=0, accounts=[], voucher_type='Journal Entry', multi_currency=0, difference=0,
        precision=lambda *args: 2)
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
    assert journal.accounts[-1].debit_in_account_currency == sum(row.outstanding_amount for row in actual)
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
def test_foreign_account_quantity_cannot_be_added_to_a_company_counterleg(monkeypatch, upstream16, ledger_connection, major):
    c, doc, namespace, parent, journal = context(monkeypatch, upstream16, ledger_connection, major,
        currency='USD', party='USD')
    with display_queries(c, monkeypatch), pytest.raises(DeclaredVatError) as caught:
        journal.get_values()
    assert caught.value.canonical.endswith('receivable_writeoff_currency')
    assert journal.accounts == []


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
