"""Local pause presentation and non-authorizing metadata census contracts."""

import csv
import inspect
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from zatca_erpgulf.zatca_erpgulf import renewal_pause as pause, native_provider
from zatca_erpgulf.zatca_erpgulf.dispatch_store import DispatchStoreError
from zatca_erpgulf.zatca_erpgulf.native_renewal import NativeRenewalError


@pytest.mark.parametrize('operation', [None, True, 'send', 'approve', []])
def test_unknown_operation_cannot_enter_storage_or_grant_drain_authority(monkeypatch, operation):
    opened = Mock(side_effect=AssertionError('No DB scope'))
    monkeypatch.setattr(pause, 'owned_worker_transaction', opened)
    with pytest.raises(NativeRenewalError):
        pause.transition_local_pause('10000000-0000-4000-8000-000000000001', operation, runtime=object(), translate=str)
    opened.assert_not_called()


def test_zero_metadata_counts_never_become_a_drained_or_accepted_decision():
    store = SimpleNamespace(_sql=Mock(return_value=[{'total': 0}]))
    result = pause._result('RENEWAL', 'CHAIN', 'PAUSED_LOCAL', False, store=store, translate=lambda text:'AR:'+text)
    assert result['drain_verified'] is False and result['attempts_without_response'] == '0'
    assert 'accepted' not in result and 'AR:' in result['message']


@pytest.mark.parametrize('logging_fails', [False, True])
def test_one_translated_failure_retains_uncertain_commit_and_static_english_log(monkeypatch, logging_fails):
    runtime = SimpleNamespace(flags={'parent': True}, log_error=Mock(side_effect=RuntimeError('PRIVATE LOG') if logging_fails else None))
    monkeypatch.setattr(pause, 'frappe', runtime); monkeypatch.setattr(pause, '_', lambda text:'AR:'+text)
    def failed(*args, **kwargs):
        assert runtime.flags['mute_messages'] is True
        raise NativeRenewalError('renewal_pause_commit_unknown', commit_uncertain=True)
    monkeypatch.setattr(pause, 'transition_local_pause', failed)
    with pytest.raises(NativeRenewalError) as caught: inspect.unwrap(pause.review_renewal_pause)('ID','pause')
    assert str(caught.value) == 'AR:'+pause.REVIEW and caught.value.commit_uncertain
    assert caught.value.__context__ is None and runtime.flags == {'parent': True}
    assert runtime.log_error.call_args.kwargs['message'] == 'renewal_pause_commit_unknown'


def test_normal_invoice_facade_names_the_renewal_hold_without_extra_popups(monkeypatch):
    class Displayed(Exception): pass
    def show(message, **kwargs): raise Displayed(message)
    runtime = SimpleNamespace(log_error=Mock(), throw=show)
    def failed(): raise DispatchStoreError('dispatch_chain_renewal_hold')
    with pytest.raises(Displayed) as caught:
        native_provider.reviewed_native_operation(failed, runtime=runtime, translate=lambda text:'AR:'+text)
    assert str(caught.value) == 'AR:'+native_provider.RENEWAL_HOLD
    assert runtime.log_error.call_args.kwargs['message'] == 'dispatch_chain_renewal_hold: '+native_provider.RENEWAL_HOLD


def test_all_local_pause_display_templates_have_arabic_entries():
    root = Path(__file__).resolve().parents[2]
    with (root/'translations/ar.csv').open(newline='', encoding='utf-8') as file:
        catalog = {row[0]:row[1] for row in csv.reader(file) if len(row)>1}
    for text in (pause.REVIEW, pause.PAUSED, pause.CANCELLED, pause.COUNTS, native_provider.RENEWAL_HOLD,
        'Pause Issuer for Renewal', 'Review Local Issuer Pause', 'Resume Issuer and Cancel Preparation', 'Local Renewal Pause',
        'Pause new invoice generation and dispatch reservations for this issuer? Previously reserved calls still require review. No renewal request will be sent.',
        'Resume this issuer and cancel the local renewal preparation? The server will first check that no renewal request was recorded. Saved history will remain retained.'):
        assert text in catalog and any('\u0600'<=letter<='\u06ff' for letter in catalog[text])
