"""Write-off native fallback and aggregate translated review without a site."""

from unittest.mock import Mock
import ast
import csv
from pathlib import Path
from types import SimpleNamespace

import frappe
import pytest

from zatca_erpgulf.ksa_compliance.advance_ledger_budget import AdvanceLedgerBudgetError
from zatca_erpgulf.zatca_erpgulf import receivable_writeoff as service
from zatca_erpgulf.zatca_erpgulf.template_vat_source import DeclaredVatError


@pytest.mark.parametrize('kind,schema', [('Accounts Payable', True), ('Other', True), ('Accounts Receivable', False)])
def test_native_fallback_retains_result_identity_without_ledger_reads(monkeypatch, kind, schema):
    monkeypatch.setattr(service, 'supports_advance_deduction_schema', lambda: schema)
    reader = Mock(side_effect=AssertionError('unexpected ledger read'))
    monkeypatch.setattr(service, '_recorded_values', reader)
    native = Mock(return_value=object())
    assert service.get_values(frappe._dict(write_off_based_on=kind, voucher_type='Write Off Entry'), native) is native.return_value
    native.assert_called_once_with()
    reader.assert_not_called()


@pytest.mark.parametrize('arabic', [False, True])
def test_one_translated_review_and_english_diagnostic(monkeypatch, arabic):
    monkeypatch.setattr(service, 'supports_advance_deduction_schema', lambda: True)
    monkeypatch.setattr(service, '_recorded_values', Mock(side_effect=AdvanceLedgerBudgetError('receivable_writeoff_balance')))
    message = 'تحتاج أرصدة الدفعات المقدمة إلى مراجعة.' if arabic else service.REVIEW
    monkeypatch.setattr(service, '_', lambda value: message)
    shown, logged = [], []
    def throw(value, exc):
        shown.append(value)
        raise exc
    monkeypatch.setattr(service, 'frappe', frappe._dict(throw=throw, log_error=lambda **kw: logged.append(kw)))
    native = Mock()
    with pytest.raises(DeclaredVatError) as caught:
        service.get_values(frappe._dict(write_off_based_on='Accounts Receivable', voucher_type='Write Off Entry'), native)
    assert shown == [message] and len(logged) == 1
    assert caught.value.canonical == service.REVIEW+' receivable_writeoff_balance'
    assert 'receivable_writeoff_balance' in logged[0]['message']
    if arabic:
        assert message not in logged[0]['message']
    native.assert_not_called()


@pytest.mark.parametrize('kind,voucher,schema', [('Accounts Payable', 'Journal Entry', True),
    ('Accounts Receivable', 'Exchange Gain Or Loss', True), ('Accounts Receivable', 'Journal Entry', True),
    ('Accounts Receivable', 'Write Off Entry', False)])
def test_nonbulk_or_old_schema_draft_rate_and_gl_routes_remain_native(monkeypatch, kind, voucher, schema):
    monkeypatch.setattr(service, 'supports_advance_deduction_schema', lambda: schema)
    reader = Mock(side_effect=AssertionError('unexpected financial read'))
    monkeypatch.setattr(service, '_recorded_debts', reader)
    document = frappe._dict(write_off_based_on=kind, voucher_type=voucher)
    rows = [frappe._dict(transaction_currency='USD', credit_in_transaction_currency=100)]
    native = Mock(return_value=object())
    assert service.populate_accounts(document, native) is native.return_value
    native.assert_called_once_with()
    assert service.bind_exchange_rates(document) is None
    assert service.bind_gl(document, rows) is rows
    native_values = Mock(return_value=object())
    assert service.get_values(document, native_values) is native_values.return_value
    native_values.assert_called_once_with()
    native_balance = Mock(return_value=object())
    assert service.balance_accounts(document, native_balance, 'PRESERVED-ACCOUNT') is native_balance.return_value
    native_balance.assert_called_once_with(difference_account='PRESERVED-ACCOUNT')
    reader.assert_not_called()


@pytest.mark.parametrize('schema', [False, True])
def test_onload_preserves_native_result_and_adds_only_a_transport_capability(monkeypatch, schema):
    monkeypatch.setattr(frappe.local, 'flags', frappe._dict(in_test=True), raising=False)
    monkeypatch.setattr(service, 'supports_advance_deduction_schema', lambda: schema)
    permission = Mock(return_value=True)
    monkeypatch.setattr(service.frappe, 'has_permission', permission)
    trace = []
    expected = object()
    native = Mock(side_effect=lambda self: trace.append('native') or expected)
    class Parent:
        def onload(self): return native(self)
        def set_onload(self, field, value): trace.append((field, value))
    path = Path(__file__).resolve().parents[2]/'overrides/advance_receivables.py'
    node = next(node for node in ast.parse(path.read_bytes()).body if isinstance(node, ast.ClassDef) and node.name == 'ZatcaJournalEntry')
    for method in node.body:
        if isinstance(method, ast.FunctionDef): method.decorator_list = []
    scope = dict(JournalEntry=Parent, receivable_writeoff=service)
    exec(compile(ast.fix_missing_locations(ast.Module(body=[node], type_ignores=[])), str(path), 'exec'), scope)
    document = scope[node.name]()
    assert document.onload() is expected
    native.assert_called_once_with(document)
    assert trace == ['native', ('zatca_writeoff_supported', schema)]
    assert service.get_support() is schema
    permission.assert_called_once_with('Journal Entry', 'read', throw=True)


def test_capability_read_denial_precedes_any_schema_service(monkeypatch):
    monkeypatch.setattr(frappe.local, 'flags', frappe._dict(in_test=True), raising=False)
    monkeypatch.setattr(service.frappe, 'has_permission', Mock(side_effect=PermissionError('OWNED READ DENIAL')))
    schema = Mock(side_effect=AssertionError('unexpected schema lookup'))
    monkeypatch.setattr(service, 'supports_advance_deduction_schema', schema)
    with pytest.raises(PermissionError): service.get_support()
    schema.assert_not_called()


@pytest.mark.parametrize('arabic', [False, True])
def test_counterleg_review_has_one_real_catalog_translation_and_an_english_log(monkeypatch, arabic):
    root = Path(__file__).resolve().parents[2]
    with (root/'translations/ar.csv').open(newline='') as stream:
        catalog = list(csv.reader(stream))
        entries = [row for row in catalog if row and row[0] == service.BALANCE_REVIEW]
    assert len(entries) == 1 and len(entries[0]) == 2
    labels = [row for row in catalog if row and row[0] == 'Make Difference Entry']
    assert labels == [['Make Difference Entry', 'إنشاء قيد الفرق']]
    assert labels[0][1] in entries[0][1]
    message = entries[0][1] if arabic else service.BALANCE_REVIEW
    monkeypatch.setattr(service, '_', lambda value: message)
    logged, shown = [], []
    def throw(value, exc): shown.append(value); raise exc
    monkeypatch.setattr(service, 'frappe', SimpleNamespace(throw=throw, log_error=lambda **kw: logged.append(kw)))
    with pytest.raises(DeclaredVatError) as caught: service._review(AdvanceLedgerBudgetError('receivable_writeoff_counterleg'))
    assert shown == [message] and len(logged) == 1
    assert caught.value.canonical == service.BALANCE_REVIEW+' receivable_writeoff_counterleg'
    assert service.BALANCE_REVIEW in logged[0]['message']


def test_writeoff_visibility_is_registered_only_on_journal_entry():
    root = Path(__file__).resolve().parents[2]
    tree = ast.parse((root/'hooks.py').read_bytes())
    binding = next(ast.literal_eval(node.value) for node in tree.body if isinstance(node, ast.Assign)
        and any(isinstance(target, ast.Name) and target.id == 'doctype_js' for target in node.targets))
    assert binding['Journal Entry'] == 'public/js/zatca_writeoff_balance.js'
    assert (root/binding['Journal Entry']).is_file()
