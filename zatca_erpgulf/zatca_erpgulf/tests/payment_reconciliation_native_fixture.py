"""Pinned native reconciliation caller over explicit owned ORM/SQL services.

Native guards, reference updates, amount recomputation, PLE deletion/rebuild and
outstanding run unchanged. Saved-document get/filter/append/save and defaults
are declared ORM/metadata boundaries. No installed reconciliation is claimed.
"""

import __future__
import ast
import hashlib
import json
from pathlib import Path
import textwrap
from types import MethodType

import frappe
from frappe.query_builder.functions import Round

from .dunning_payment_native_fixture import Row, Draft
from .journal_exchange_native_fixture import journal_namespace
from .test_advance_financial_pipeline import ROOTS
from .test_advance_external_receipt_mariadb import PAYMENT_HEADER, PAYMENT_MONEY, save_receipt
from .test_nonproduction_isolation import fail
from zatca_erpgulf.zatca_erpgulf.advance_payment_collection import REFERENCE_FIELDS
from zatca_erpgulf.zatca_erpgulf.native_callables import NativeServices, bind_native_imports


def native_scope(c, major, runtime):
    record = json.loads((Path(__file__).with_name('fixtures')/'payment_reconciliation_native_oracle.json').read_text())[str(major)]
    scope = dict(__name__='pinned_payment_reconciliation', frappe=runtime, qb=c.runtime.qb, Round=Round,
        flt=c.flt, throw=fail, _=str, get_advance_payment_doctypes=lambda: ['Sales Order', 'Purchase Order'],
        create_payment_ledger_entry=c.ple_create, update_voucher_outstanding=c.ple_update)
    for relative, pinned in record['files'].items():
        raw = (ROOTS[major]/relative).read_bytes()
        assert hashlib.sha256(raw).hexdigest() == pinned['sha256']
        tree = ast.parse(raw)
        body = tree.body if pinned['class'] is None else next(node.body for node in tree.body
            if isinstance(node, ast.ClassDef) and node.name == pinned['class'])
        for node in body:
            if not isinstance(node, ast.FunctionDef) or node.name not in pinned['closures']: continue
            source = textwrap.dedent(ast.get_source_segment(raw.decode(), node))
            assert hashlib.sha256(source.encode()).hexdigest() == pinned['closures'][node.name]
            exec(compile(source, relative+'/'+node.name, 'exec', flags=__future__.annotations.compiler_flag), scope)
    scope['reconcile_against_document'] = bind_native_imports(scope['reconcile_against_document'],
        'erpnext.accounts.general_ledger', process_debit_credit_difference=c.methods['process_debit_credit_difference'])
    return scope


def reconcile(c, connection, payment, major, *, amount=5):
    """Use native unallocated-credit selection to link another original amount."""
    rows = c.runtime.db.sql('SELECT * FROM `tabPayment Entry` WHERE name=%s', [payment.name], as_dict=True)
    header, = rows
    for field in PAYMENT_HEADER:
        value = header.get(field)
        setattr(payment, field, float(value) if field in PAYMENT_MONEY and value is not None else value)
    payment.flags = frappe._dict()
    payment.precision = MethodType(Draft.precision, payment)
    def get(self, field, default=None):
        value = getattr(self, field, default)
        if isinstance(default, dict):
            assert field == 'references' and default == {'allocated_amount': ['not in', [0, None, '']]}
            return [row for row in value if row.get('allocated_amount') not in (0, None, '')]
        return value
    payment.get = MethodType(get, payment)
    def append(field, values=None):
        assert field == 'references'
        row = Row({key: None for key in REFERENCE_FIELDS})
        row.update(values or {})
        row.name, row.idx = payment.name+'-RECON-'+str(len(payment.references)+1), len(payment.references)+1
        payment.references.append(row)
        return row
    payment.append = append
    def save(**options):
        assert options == {'ignore_permissions': True}
        assert payment.flags.ignore_reposting_on_reconciliation and payment.flags.ignore_validate_update_after_submit
        save_receipt(connection, payment)
        return payment
    payment.save = save
    payment.set_missing_values = lambda: None  # Declared existing master/contact defaults.
    names = ('setup_party_account_field', 'set_amounts', 'set_received_amount', 'set_amounts_in_company_currency',
        'set_total_allocated_amount', 'set_unallocated_amount', 'set_exchange_gain_loss', 'set_difference_amount', 'get_included_taxes')
    for name in names: setattr(payment, name, MethodType(c.dunning_payment_scope[name], payment))
    original_doc = c.runtime.get_doc
    def precision(dt, field, *args):
        assert (dt, field) == ('Payment Entry', 'unallocated_amount')
        return 2  # Declared field metadata for this native constructor.
    runtime = NativeServices(c.runtime, flags=frappe._dict(), _dict=frappe._dict, get_precision=precision,
        get_doc=lambda dt, name: payment if (dt, name) == ('Payment Entry', payment.name) else original_doc(dt, name))
    scope = native_scope(c, major, runtime)
    payment.clear_unallocated_reference_document_rows = MethodType(scope['clear_unallocated_reference_document_rows'], payment)
    journals = journal_namespace(c, major)
    for name in ('make_exchange_gain_loss_journal', 'is_payable_account'):
        setattr(payment, name, MethodType(journals[name], payment))
    outstanding, = c.runtime.db.sql('SELECT outstanding_amount FROM `tabSales Invoice` WHERE name=%s', [c.advance.name])
    entry = frappe._dict(voucher_type='Payment Entry', voucher_no=payment.name, voucher_detail_no=None,
        party_type='Customer', party=payment.party, account=payment.party_account,
        against_voucher_type='Sales Invoice', against_voucher=c.advance.name,
        allocated_amount=amount, unadjusted_amount=payment.unallocated_amount, precision=2,
        grand_total=c.advance.grand_total, outstanding_amount=float(outstanding[0]), exchange_rate=payment.get_exchange_rate(),
        difference_amount=0, difference_posting_date=None, dimensions={})
    scope['reconcile_against_document']([entry], skip_ref_details_update_for_pe=True, active_dimensions=[])
    assert runtime.flags.ignore_party_validation is False
    return payment
