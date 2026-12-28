"""Write-off native fallback and aggregate translated review without a site."""

from unittest.mock import Mock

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
    reader.assert_not_called()
