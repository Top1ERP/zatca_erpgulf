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
    assert service.get_values(frappe._dict(write_off_based_on=kind), native) is native.return_value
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
        service.get_values(frappe._dict(write_off_based_on='Accounts Receivable'), native)
    assert shown == [message] and len(logged) == 1
    assert caught.value.canonical == service.REVIEW+' receivable_writeoff_balance'
    assert 'receivable_writeoff_balance' in logged[0]['message']
    if arabic:
        assert message not in logged[0]['message']
    native.assert_not_called()
