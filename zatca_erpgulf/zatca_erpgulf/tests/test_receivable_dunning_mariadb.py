"""Actual debt and saved schedule checks before pinned native Dunning math.

The mapper is an explicit ORM service seam executing native table conditions and
postprocess, not an installed Frappe mapping acceptance test. Native money/date
validation bodies and the application guard execute on owned private SQL.
"""

import ast
from decimal import Decimal as D
import hashlib
import json
from pathlib import Path
import sys
from types import SimpleNamespace
from unittest.mock import Mock

import frappe
import pytest
from frappe.utils import getdate

from .test_receivable_selector_mariadb import (
    pytestmark, isolated_server, connections, ledger_connection, owned_report_dates,
    owned_snapshot_masters, owned_selector_headers, prepared, Reconciliation,
)
from .test_calculation_precision import upstream16
from .advance_receivable_native_fixture import display_queries
from zatca_erpgulf.zatca_erpgulf import receivable_dunning as service
from zatca_erpgulf.zatca_erpgulf.template_vat_source import DeclaredVatError


@pytest.fixture(autouse=True)
def owned_schedules(ledger_connection):
    with ledger_connection.cursor() as cursor:
        cursor.execute('DROP TABLE IF EXISTS `tabPayment Schedule`')
        cursor.execute('CREATE TABLE `tabPayment Schedule` (name varchar(140) primary key,parent varchar(140),parenttype varchar(140),parentfield varchar(140),due_date date,outstanding decimal(21,9)) ENGINE=InnoDB')
    ledger_connection.commit()  # All fixture DDL precedes any posted voucher.


def context(monkeypatch, upstream16, connection, major, *, term_count=1, **options):
    c, doc, namespace, native = prepared(monkeypatch, upstream16, connection, major, **options)
    runtime = namespace['frappe']
    monkeypatch.setattr(service, 'frappe', runtime)
    monkeypatch.setattr(service, '_', str)
    monkeypatch.setattr(service, 'supports_advance_deduction_schema', lambda: True)
    monkeypatch.setattr(service, 'build_qb_match_conditions', lambda dt: [])
    record = json.loads((Path(__file__).with_name('fixtures')/'receivable_dunning_native_oracle.json').read_text())[str(major)]
    from .test_advance_financial_pipeline import ROOTS
    methods = {}
    # Native16's mapping predicate asks for today's date. Clock/time-zone
    # settings are an explicit fixed service, never installed System Settings.
    scope = dict(frappe=runtime, _=str, getdate=lambda value=None: getdate('2026-10-10' if value is None else value))
    for relative, item in record['files'].items():
        assert hashlib.sha256((ROOTS[major]/relative).read_bytes()).hexdigest() == item['sha256']
        for name, source in item['excerpts'].items():
            assert hashlib.sha256(source.encode()).hexdigest() == item['excerpt_sha256'][name]
            node = ast.parse(source).body[0]; node.decorator_list = []
            exec(compile(ast.fix_missing_locations(ast.Module(body=[node], type_ignores=[])), 'pinned-dunning/'+name, 'exec'), scope)
            if name != 'create_dunning': methods[name] = scope[name]
    metadata = []
    methods.update(set_party_details=lambda self: metadata.append('contacts'),
        set_dunning_level=lambda self: metadata.append('levels'))
    parent = type('NativeDunning', (Reconciliation,), methods)
    path = Path(__file__).resolve().parents[2]/'overrides/advance_receivables.py'
    node = next(node for node in ast.parse(path.read_bytes()).body if isinstance(node, ast.ClassDef) and node.name == 'ZatcaDunning')
    child_scope = dict(Dunning=parent, receivable_dunning=service)
    exec(compile(ast.fix_missing_locations(ast.Module(body=[node], type_ignores=[])), str(path), 'exec'), child_scope)
    target = child_scope['ZatcaDunning'](company=doc.company, customer=doc.customer, currency=doc.currency,
        posting_date='2026-10-10', overdue_payments=[], rate_of_interest=5, dunning_fee=10,
        conversion_rate=doc.conversion_rate)
    headers = c.runtime.db.sql('SELECT name,outstanding_amount,due_date,currency FROM `tabSales Invoice` ORDER BY name', (), as_dict=True)
    with connection.cursor() as cursor:
        for header in headers:
            if header.outstanding_amount <= 0: continue
            portion = (header.outstanding_amount/D(term_count)).quantize(D('.01'))
            for index in range(term_count):
                value = portion if index+1 < term_count else header.outstanding_amount-portion*(term_count-1)
                name = header.name+'-TERM-'+str(index)
                cursor.execute('INSERT INTO `tabPayment Schedule` VALUES (%s,%s,%s,%s,%s,%s)',
                    [name, header.name, 'Sales Invoice', 'payment_schedule', header.due_date, value])
                target.overdue_payments.append(frappe._dict(sales_invoice=header.name, payment_schedule=name,
                    due_date=header.due_date, outstanding=float(value)))
    runtime.get_value = lambda dt, name, field: next(row.currency for row in headers if row.name == name)
    return c, doc, runtime, parent, target, metadata, scope


@pytest.mark.parametrize('major', [15, 16])
@pytest.mark.parametrize('collected', [0, 50, 115, 230])
@pytest.mark.parametrize('currency,party', [('SAR', 'SAR'), ('USD', 'USD')])
@pytest.mark.parametrize('term_count', [1, 2])
def test_advance_debt_and_native_interest_remain_available_without_ledger_mutation(
        monkeypatch, upstream16, ledger_connection, major, collected, currency, party, term_count):
    c, doc, runtime, parent, target, metadata, scope = context(monkeypatch, upstream16, ledger_connection, major,
        collected=collected, currency=currency, party=party, term_count=term_count)
    before = c.runtime.db.sql('SELECT * FROM `tabPayment Ledger Entry` ORDER BY name', (), as_dict=True)
    with display_queries(c, monkeypatch): target.validate()
    assert any(row.sales_invoice == 'ADVANCE' for row in target.overdue_payments) == (collected < 230)
    expected = sum(row.outstanding for row in target.overdue_payments)
    assert target.total_outstanding == expected and target.grand_total == expected+target.dunning_amount
    assert metadata == ['contacts', 'levels']
    # Repeat only native calculation on a separate in-memory target as a
    # control. This is not a second acquisition or stored-document update.
    control = parent(dict(target, overdue_payments=[frappe._dict(row) for row in target.overdue_payments]))
    control.validate()
    assert target.total_interest == control.total_interest and target.base_dunning_amount == control.base_dunning_amount
    assert c.runtime.db.sql('SELECT * FROM `tabPayment Ledger Entry` ORDER BY name', (), as_dict=True) == before


@pytest.mark.parametrize('major', [15, 16])
@pytest.mark.parametrize('fault,code', [('duplicate','schedule_identity'), ('amount','schedule_amount'),
    ('wrong-term','schedule_identity'), ('due-date','due_date'), ('future-date','due_date'),
    ('stale-header','balance'), ('company','invoice_scope'), ('customer','invoice_scope'),
    ('schedule-total','schedule_balance')])
def test_invalid_or_stale_claim_is_reviewed_once_before_native_interest(
        monkeypatch, upstream16, ledger_connection, major, fault, code):
    c, doc, runtime, parent, target, metadata, scope = context(monkeypatch, upstream16, ledger_connection, major, term_count=2)
    row = target.overdue_payments[0]
    if fault == 'duplicate': target.overdue_payments.append(frappe._dict(row))
    elif fault == 'amount': row.outstanding += 1
    elif fault == 'wrong-term': row.payment_schedule = 'OTHER-TERM'
    elif fault == 'due-date': row.due_date = '2026-01-01'
    elif fault == 'future-date': target.posting_date = '2026-01-01'
    elif fault == 'company': target.company = 'OTHER'
    elif fault == 'customer': target.customer = 'OTHER'
    else:
        with ledger_connection.cursor() as cursor:
            if fault == 'stale-header': cursor.execute("UPDATE `tabSales Invoice` SET outstanding_amount=1 WHERE name=%s", [row.sales_invoice])
            else: cursor.execute('UPDATE `tabPayment Schedule` SET outstanding=outstanding+1 WHERE name=%s', [row.payment_schedule])
    before = c.runtime.db.sql('SELECT * FROM `tabPayment Schedule` ORDER BY name', (), as_dict=True)
    with display_queries(c, monkeypatch), pytest.raises(DeclaredVatError) as caught: target.validate()
    assert caught.value.canonical.endswith('receivable_dunning_'+code)
    assert metadata == [] and 'total_interest' not in target
    runtime.log_error.assert_called_once()
    assert c.runtime.db.sql('SELECT * FROM `tabPayment Schedule` ORDER BY name', (), as_dict=True) == before


@pytest.mark.parametrize('major', [15, 16])
def test_account_and_invoice_units_cannot_be_silently_interchanged(monkeypatch, upstream16, ledger_connection, major):
    c, doc, runtime, parent, target, metadata, scope = context(monkeypatch, upstream16, ledger_connection, major,
        currency='USD', party='SAR')
    with display_queries(c, monkeypatch), pytest.raises(DeclaredVatError) as caught: target.validate()
    assert caught.value.canonical.endswith('receivable_dunning_currency') and metadata == []


@pytest.mark.parametrize('major', [15, 16])
def test_native_mapper_single_term_override_uses_actual_saved_invoice_debt(monkeypatch, upstream16, ledger_connection, major):
    c, doc, runtime, parent, target, metadata, scope = context(monkeypatch, upstream16, ledger_connection, major)
    target.overdue_payments = []
    source = c.advance
    source.outstanding_amount = 115
    source.payment_schedule = [frappe._dict(name='ADVANCE-TERM-0', parent='ADVANCE', due_date=source.due_date, outstanding=230)]
    with ledger_connection.cursor() as cursor:
        cursor.execute("UPDATE `tabPayment Schedule` SET outstanding=230 WHERE parent='ADVANCE'")
    runtime.db.exists = Mock(return_value=None)
    def mapper(**options):
        assert options['from_doctype'] == 'Sales Invoice' and options['from_docname'] == source.name
        mapping = options['table_maps']['Payment Schedule']
        for term in source.payment_schedule:
            if mapping['condition'](term):
                row = frappe._dict(outstanding=term.outstanding, due_date=term.due_date)
                for left, right in mapping['field_map'].items(): row[right] = term[left]
                target.overdue_payments.append(row)
        options['postprocess'](source, target)
        return target
    monkeypatch.setitem(sys.modules, 'frappe.model.mapper', SimpleNamespace(get_mapped_doc=mapper))
    monkeypatch.setitem(sys.modules, 'erpnext.accounts.doctype.dunning.dunning', SimpleNamespace(get_dunning_letter_text=Mock()))
    with display_queries(c, monkeypatch): result = scope['create_dunning']('ADVANCE', target, False)
    assert result is target and target.total_outstanding == 115
    assert target.overdue_payments[0].outstanding == 115 and metadata == ['contacts', 'levels']


@pytest.mark.parametrize('major', [15, 16])
@pytest.mark.parametrize('denial', ['invoice', 'customer'])
def test_dunning_read_denial_precedes_financial_acquisition(monkeypatch, upstream16, ledger_connection, major, denial):
    c, doc, runtime, parent, target, metadata, scope = context(monkeypatch, upstream16, ledger_connection, major)
    def permission(dt, *args, **kw):
        if dt == ('Sales Invoice' if denial == 'invoice' else 'Customer'):
            raise PermissionError('OWNED READ DENIAL')
        return True
    runtime.has_permission = permission
    count = len(c.sql_trace)
    with display_queries(c, monkeypatch), pytest.raises(PermissionError): target.validate()
    assert len(c.sql_trace) == count and metadata == []
