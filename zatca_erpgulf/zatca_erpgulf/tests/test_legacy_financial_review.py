"""One localized comparison result, never a print or acceptance capability."""

import inspect
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from zatca_erpgulf.zatca_erpgulf import legacy_financial_review as service
from zatca_erpgulf.zatca_erpgulf.native_invoice_lifecycle import NativeInvoiceLifecycleError


@pytest.mark.parametrize('status', service.MESSAGES)
def test_result_is_localized_and_retains_explicit_nonpublication_scope(monkeypatch, status):
    runtime = SimpleNamespace(flags={'parent': True}, log_error=Mock())
    monkeypatch.setattr(service, 'frappe', runtime); monkeypatch.setattr(service, '_', lambda text: 'AR:' + text)
    result = dict(status=status, changed_sections=('TaxTotal', 'InvoiceLine') if status == 'DIFFERENT' else (),
        accepted=False, print_ready=False)
    operation = Mock(return_value=result)
    monkeypatch.setattr(service, 'inspect_captured_financials', operation)
    reply = inspect.unwrap(service.compare_saved_financial_xml)('REVIEW', 'Sales Invoice', 'SOURCE', 'FILE')
    assert reply['message'].startswith('AR:' + service.MESSAGES[status])
    assert reply['accepted'] is False and reply['print_ready'] is False
    if status == 'DIFFERENT': assert 'AR:Tax Totals' in reply['message']
    operation.assert_called_once_with('REVIEW', 'Sales Invoice', 'SOURCE', 'FILE', runtime=runtime)
    assert runtime.flags == {'parent': True}; runtime.log_error.assert_not_called()


@pytest.mark.parametrize('log_fails', [False, True])
def test_private_comparison_failure_does_not_escape_as_many_raw_messages(monkeypatch, log_fails):
    runtime = SimpleNamespace(flags={}, log_error=Mock(side_effect=RuntimeError('PRIVATE LOG') if log_fails else None))
    monkeypatch.setattr(service, 'frappe', runtime); monkeypatch.setattr(service, '_', lambda text: 'AR:' + text)
    def failed(*args, **kwargs):
        assert runtime.flags['mute_messages'] is True
        raise RuntimeError('PRIVATE SQL XML PASSWORD')
    monkeypatch.setattr(service, 'inspect_captured_financials', failed)
    with pytest.raises(NativeInvoiceLifecycleError) as caught:
        inspect.unwrap(service.compare_saved_financial_xml)('REVIEW', 'Sales Invoice', 'SOURCE', 'FILE')
    assert str(caught.value) == 'AR:' + service.REVIEW and caught.value.__context__ is None
    assert runtime.flags == {} and 'PRIVATE' not in repr(runtime.log_error.call_args)
