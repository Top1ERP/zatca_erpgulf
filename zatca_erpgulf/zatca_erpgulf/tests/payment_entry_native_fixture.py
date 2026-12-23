"""Pinned native PaymentEntry GL metadata and monetary builders, with no site.

Fiscal-year/region/app-field/master metadata remain explicit seams. The real
AccountsController.get_gl_dict and PaymentEntry advance builder run unchanged;
this boundary must not supply a missing transaction header or clear stale money.
"""

from contextlib import nullcontext
import ast
from pathlib import Path
from types import MethodType
from unittest.mock import Mock

import frappe

from .test_advance_payment_collection_mariadb import native_receipt


METHODS = ('get_gl_dict', 'get_voucher_subtype', 'get_dr_and_account_for_advances',
    'add_advance_gl_for_reference', 'get_exchange_rate', 'calculate_base_allocated_amount_for_reference',
    'setup_party_account_field', 'set_transaction_currency_and_rate', 'add_party_gl_entries',
    'add_bank_gl_entries', 'add_deductions_gl_entries', 'add_tax_gl_entries', 'build_gl_map')


def native_methods(c):
    methods = {name: c.methods[name] for name in METHODS}
    if 'payment_set_transaction_currency_and_rate_in_gl_map' in c.methods:
        methods['set_transaction_currency_and_rate_in_gl_map'] = c.methods['payment_set_transaction_currency_and_rate_in_gl_map']
    return methods


def native_payment(c, allocated=115, *, amount=230, separate=False, extra_references=(), refund=False):
    payment, _ = native_receipt(c, allocated, amount=amount, reference_name=c.advance.name,
        extra_references=extra_references, refund=refund, signed_refund=refund)
    payment.project = None  # Native16's journal caller passes this saved metadata.
    c.currencies['BANK'] = 'SAR'
    c.runtime._dict, c.runtime.get_hooks = frappe._dict, lambda key: []
    c.methods.update(get_fiscal_years=lambda date, **kw: [('2026',)],
        temporary_flag=lambda *args: nullcontext(),
        update_gl_dict_with_regional_fields=Mock(), update_gl_dict_with_app_based_fields=Mock(),
        add_regional_gl_entries=Mock())
    for name, method in native_methods(c).items():
        setattr(payment, name, MethodType(method, payment))
    if separate:
        payment.book_advance_payments_in_separate_party_account = 1
        payment.party_account = 'ADVANCE-ACCOUNT'
        setattr(payment, 'paid_to' if refund else 'paid_from', payment.party_account)
        c.currencies['ADVANCE-ACCOUNT'] = payment.party_account_currency
        for reference in payment.references:
            reference.account, reference.reconcile_effect_on = 'AR', '2026-10-02'
    return payment


def native_payment_rows(c, payment):
    rows = payment.build_gl_map()
    rows = c.methods['toggle_debit_credit_if_negative'](rows)
    c.methods['process_debit_credit_difference'](rows)
    if payment.book_advance_payments_in_separate_party_account:
        # Native PaymentEntry posts the own receipt and the later reference
        # clearing in separate GL batches. Combining before balancing would
        # incorrectly feed the clearing's stale transaction field to Round Off.
        clearing = []
        c.methods['add_advance_gl_entries'](payment, clearing, None)
        clearing = c.methods['toggle_debit_credit_if_negative'](clearing)
        if clearing:  # Native make_gl_entries also skips an empty GL batch.
            c.methods['process_debit_credit_difference'](clearing)
        rows += clearing
    for row in rows:
        c.methods['validate_currency'](row)
    return rows


def qualified_payment(c, payment):
    """Actual DEV override class over pinned native metadata/advance methods."""
    from zatca_erpgulf.ksa_compliance.advance_ledger_budget import AdvanceLedgerBudgetError
    from zatca_erpgulf.zatca_erpgulf.advance_ledger_release import REVIEW
    from zatca_erpgulf.zatca_erpgulf.payment_ledger_currency import (
        bind_native_payment_currency, clear_copied_advance_transaction_side,
    )
    from zatca_erpgulf.zatca_erpgulf.template_vat_source import fail_declared_vat
    from .test_native_financial_calculation import NativeRecord
    methods = native_methods(c)
    parent = type('PinnedPaymentEntry', (NativeRecord,), methods)
    path = Path(__file__).resolve().parents[2] / 'overrides/payment_entry.py'
    cls = next(node for node in ast.parse(path.read_bytes()).body if isinstance(node, ast.ClassDef))
    namespace = dict(PaymentEntry=parent, frappe=c.runtime, _=str, REVIEW=REVIEW,
        AdvanceLedgerBudgetError=AdvanceLedgerBudgetError, fail_declared_vat=fail_declared_vat,
        bind_native_payment_currency=bind_native_payment_currency,
        clear_copied_advance_transaction_side=clear_copied_advance_transaction_side)
    exec(compile(ast.fix_missing_locations(ast.Module(body=[cls], type_ignores=[])), str(path), 'exec'), namespace)
    doc = namespace[cls.name].__new__(namespace[cls.name])
    doc.__dict__.update({name: value for name, value in vars(payment).items() if name not in methods})
    return doc
