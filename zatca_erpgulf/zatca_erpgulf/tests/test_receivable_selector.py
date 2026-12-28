"""Native dependency isolation and recorded selector unit contracts."""

from datetime import date
import ast
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import frappe
import pytest

from zatca_erpgulf.ksa_compliance.advance_ledger_budget import AdvanceLedgerBudgetError
from zatca_erpgulf.zatca_erpgulf.native_callables import bind_native_callable
from zatca_erpgulf.zatca_erpgulf.receivable_selector import project_voucher_outstandings
from zatca_erpgulf.zatca_erpgulf import receivable_selection_api as api


def test_private_dependency_bindings_keep_native_code_and_do_not_mutate_either_scope():
    namespace = {'helper': lambda value: value+1}
    exec('def caller(value=3, *, extra=2):\n    return helper(value)+extra', namespace)
    native = namespace['caller']
    first = bind_native_callable(native, helper=lambda value: value*10)
    second = bind_native_callable(native, helper=lambda value: value*100)
    assert first.__code__ is native.__code__ and second.__code__ is native.__code__
    assert (native(), first(), second(), native()) == (6, 32, 302, 6)
    assert native.__globals__ is namespace and first.__globals__ is not namespace
    assert first.__kwdefaults__ == native.__kwdefaults__ and first.__kwdefaults__ is not native.__kwdefaults__


def test_unsupported_native_dependency_contract_is_never_silently_ignored():
    with pytest.raises(AdvanceLedgerBudgetError): bind_native_callable(lambda: None, missing=Mock())


def test_native_reference_module_is_not_an_alternate_whitelisted_callable():
    assert not callable(api._native_references)


def test_bound_callable_does_not_inherit_the_native_whitelist_registration(monkeypatch):
    namespace = {'helper': lambda: 1}
    exec('def caller():\n    return helper()', namespace)
    native = namespace['caller']
    monkeypatch.setattr(frappe, 'whitelisted', {native})
    bound = bind_native_callable(native, helper=lambda: 2)
    assert native in frappe.whitelisted and bound not in frappe.whitelisted


@pytest.mark.parametrize('party_type,schema', [('Member', True), ('Supplier', True), ('Customer', False)])
def test_native_reference_fallback_keeps_arguments_and_result_identity(monkeypatch, party_type, schema):
    native = Mock(return_value=object())
    monkeypatch.setattr(api, '_native_references', SimpleNamespace(get_outstanding_reference_documents=native))
    monkeypatch.setattr(api, 'supports_advance_deduction_schema', lambda: schema)
    args = {'party_type': party_type, 'party': 'SYNTHETIC'}
    assert api.get_reference_documents(args, validate=True) is native.return_value
    native.assert_called_once_with(args, validate=True)


def entry(name, own, reference, amount, *, account='AR', currency='SAR', company='SYNTHETIC', selected=1):
    return frappe._dict(name=name, company=company, account=account, account_currency=currency,
        voucher_type='Sales Invoice', voucher_no=own, against_voucher_type='Sales Invoice', against_voucher_no=reference,
        party_type='Customer', party='CUSTOMER', posting_date=date(2026, 10, 1), due_date=date(2026, 10, 1),
        cost_center='COST', remarks='KEPT', amount=amount, amount_in_account_currency=amount,
        selector_voucher=selected, selector_reference=1, selector_limit=selected)


def test_proved_other_original_metadata_leaves_all_reference_debt_intact():
    rows = [entry('ORIGINAL', 'ADVANCE', 'ADVANCE', 230), entry('FINAL', 'FINAL', 'FINAL', 230),
        entry('FISCAL', 'FINAL', 'ADVANCE', -115), entry('SOURCE-TRANSFER', 'FINAL', 'ADVANCE', 50),
        entry('TARGET-TRANSFER', 'FINAL', 'FINAL', -50)]
    result = project_voucher_outstandings(rows, {'FISCAL': 'fiscal', 'SOURCE-TRANSFER': 'settlement',
        'TARGET-TRANSFER': 'settlement'}, get_invoices=True)
    amounts = {row.voucher_no: (row.invoice_amount_in_account_currency, row.outstanding_in_account_currency) for row in result}
    assert amounts == {'ADVANCE': (230, 165), 'FINAL': (180, 180)}
    assert all(row.remarks == 'KEPT' for row in result)


def test_account_currency_and_company_quantities_never_share_an_aggregate():
    rows = [entry('USD', 'FINAL', 'FINAL', 115, currency='USD'),
        entry('SAR', 'FINAL', 'FINAL', 359.19, account='AR2'),
        entry('OTHER', 'FINAL', 'FINAL', 25, company='OTHER')]
    result = project_voucher_outstandings(rows, {}, get_invoices=True)
    assert {(row.account, row.currency, row.outstanding_in_account_currency) for row in result} == {
        ('AR', 'USD', 115), ('AR2', 'SAR', 359.19), ('AR', 'SAR', 25)}


@pytest.mark.parametrize('options', [dict(min_outstanding=True), dict(max_outstanding='NaN'), dict(limit=-1), dict(limit=True)])
def test_malformed_selector_bounds_are_not_coerced_to_another_filter(options):
    with pytest.raises(AdvanceLedgerBudgetError): project_voucher_outstandings([], {}, **options)


@pytest.mark.parametrize('schema', [False, True])
def test_legacy_filter_export_keeps_its_contract_without_becoming_a_current_selector(schema):
    path = Path(__file__).resolve().parents[2]/'overrides/advance_receivables.py'
    names = ('_row_value', '_marker_field', 'get_advance_invoice_names', 'filter_advance_invoice_rows')
    nodes = [node for node in ast.parse(path.read_bytes()).body if isinstance(node, ast.FunctionDef) and node.name in names]
    lookup = Mock(return_value=['ADVANCE'])
    runtime = SimpleNamespace(get_all=lookup, get_meta=lambda dt: SimpleNamespace(has_field=lambda field: field == 'is_advance_payment'))
    scope = dict(frappe=runtime, supports_advance_payment_marker=lambda: schema)
    exec(compile(ast.fix_missing_locations(ast.Module(body=nodes, type_ignores=[])), str(path), 'exec'), scope)
    rows = [frappe._dict(voucher_type='Sales Invoice', voucher_no='ADVANCE'),
        frappe._dict(voucher_type='Sales Invoice', voucher_no='NORMAL'),
        frappe._dict(voucher_type='Journal Entry', voucher_no='ADVANCE')]
    result = scope['filter_advance_invoice_rows'](rows, voucher_type_field='voucher_type', voucher_no_field='voucher_no')
    assert result == (rows[1:] if schema else rows)
    if schema:
        lookup.assert_called_once_with('Sales Invoice', filters={'name': ['in', ['ADVANCE', 'NORMAL']], 'is_advance_payment': 1}, pluck='name')
    else:
        lookup.assert_not_called()
