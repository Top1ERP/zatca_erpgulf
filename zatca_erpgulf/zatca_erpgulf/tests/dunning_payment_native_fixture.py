"""Pinned full native constructor and monetary/reference helpers.

New-document metadata/contact/bank services and unsaved ORM assignments are
explicit seams. Native payment/FX/allocation/difference arithmetic and Payment
Request SQL/splitting are retained. Reference-child copying is a declared ORM
seam; no installed Document or Payment Request lifecycle is qualified here.
"""

import __future__
import ast
from copy import deepcopy
from datetime import date
import hashlib
import json
from pathlib import Path
from types import MethodType, SimpleNamespace
from unittest.mock import Mock

import frappe
from frappe.query_builder import Tuple
from frappe.utils import getdate
from pypika.functions import Coalesce

from .test_advance_financial_pipeline import ROOTS
from .test_receivable_selector_mariadb import Reconciliation
from zatca_erpgulf.zatca_erpgulf import receivable_dunning_payment as service


class Row(frappe._dict):
    def db_set(self, field, value): self[field] = value  # Unsaved child only.
    def set(self, field, value): self[field] = value


class Draft(Reconciliation):
    def precision(self, field, *args): return 9 if field.endswith('exchange_rate') else 2
    def append(self, field, values):
        row = Row(values)
        self[field].append(row)
        return row
    def remove(self, row):
        for field in ('references', 'deductions', 'taxes'):
            if row in self[field]: self[field].remove(row); return


def constructor(monkeypatch, c, target, runtime, major):
    record = json.loads((Path(__file__).with_name('fixtures')/'dunning_payment_native_oracle.json').read_text())[str(major)]
    raw = (ROOTS[major]/'accounts/doctype/payment_entry/payment_entry.py').read_bytes()
    assert hashlib.sha256(raw).hexdigest() == record['file_sha256']
    c.currencies['BANK'], c.currencies[target.income_account] = 'SAR', 'SAR'
    with c.connection.cursor() as cursor:
        cursor.execute('INSERT INTO `tabAccount` (name,company,account_type,account_currency) VALUES (%s,%s,%s,%s)',
            ['BANK', target.company, 'Bank', 'SAR'])
    original_value = runtime.db.get_value
    def value(dt, name, field, **options):
        if dt == 'Account' and field == 'account_type':
            return c.runtime.db.sql('SELECT account_type FROM `tabAccount` WHERE name=%s', [name])[0][0]
        if dt == 'Bank Account': return None
        return original_value(dt, name, field, **options)
    runtime.db.get_value = value
    runtime.get_lazy_doc = runtime.get_doc
    # Unsaved reference-child copy is an explicit ORM seam. Dunning references
    # here have no stored identity; native allocator owns every new amount,
    # idx and Payment Request assignment after this private copy.
    runtime.copy_doc = lambda row: Row(deepcopy(row))
    target.check_permission = Mock(return_value=True)
    bank = frappe._dict(account='BANK', account_currency='SAR')
    scope = dict(__name__='pinned_dunning_payment', frappe=runtime, _=str, date=date, flt=c.flt, Tuple=Tuple, Coalesce=Coalesce,
        erpnext=SimpleNamespace(get_company_currency=lambda company: 'SAR'),
        getdate=lambda value=None: getdate('2026-10-10' if value is None else value), nowdate=lambda: '2026-10-10',
        scrub=frappe.scrub, get_party_account=lambda *args: 'AR', get_bank_cash_account=lambda *args: bank,
        get_party_bank_account=lambda *args: None, complete_contact_details=Mock(),
        update_accounting_dimensions=Mock(),
        get_account_currency=lambda account: c.currencies[account],
        get_advance_payment_doctypes=lambda: ['Sales Order', 'Purchase Order'],
        get_exchange_rate=lambda source, dest, *args: 1 if source == dest else target.conversion_rate)
    for name, source in record['sources'].items():
        assert hashlib.sha256(source.encode()).hexdigest() == record['source_sha256'][name]
        node = ast.parse(source).body[0]
        node.decorator_list = []
        exec(compile(ast.fix_missing_locations(ast.Module(body=[node], type_ignores=[])),
            'pinned-dunning-payment/'+name, 'exec', flags=__future__.annotations.compiler_flag), scope)
    # Keep the actual available Frappe15 argument-validation wrapper on the v16
    # typed body too. Installed Frappe16 remains its separate acceptance gate.
    scope['get_reference_details'] = frappe.whitelist()(scope['get_reference_details'])
    wrapped = frappe.whitelist()(scope['get_payment_entry'])
    created = []
    def new_doc(dt):
        assert dt == 'Payment Entry'
        result = Draft(doctype=dt, name='UNSAVED-PAYMENT', docstatus=0, flags=frappe._dict(),
            references=[], deductions=[], taxes=[], company_currency='SAR', base_paid_amount=0,
            base_received_amount=0, unallocated_amount=0, source_exchange_rate=0, target_exchange_rate=0,
            book_advance_payments_in_separate_party_account=0,
            ensure_supplier_is_not_blocked=Mock(), set_bank_account_data=Mock(),
            set_missing_values=Mock(), project=None)
        for name in record['methods']: result[name] = MethodType(scope[name], result)
        created.append(result)
        return result
    runtime.new_doc = new_doc
    monkeypatch.setattr(service, 'native', SimpleNamespace(get_payment_entry=wrapped))
    return wrapped, created, scope
