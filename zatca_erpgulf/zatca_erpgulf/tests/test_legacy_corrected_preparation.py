"""Distinct origin command/cipher contract and one translated RPC response."""

import csv
import inspect
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock
from uuid import uuid4

import pytest

from zatca_erpgulf.zatca_erpgulf import legacy_corrected_preparation as command, submission_intent as intent
from zatca_erpgulf.zatca_erpgulf.dispatch_record_codec import DispatchRecordCipher, DispatchRecordError
from zatca_erpgulf.zatca_erpgulf.tests.test_collection_intent import collection_header


def header():
    value = collection_header()
    value.update(request_kind=command.KIND, intent='correction', expected_issuance_id=None,
        legacy_delivery_review_id=str(uuid4()), rejected_attempt_id=str(uuid4()), rejected_fence_token=str(uuid4()))
    value['active_key'] = intent.collection_active_key(value)
    return value


def test_legacy_origin_command_does_not_impersonate_a_native_rejected_issuance():
    h = header(); raw = intent.validate_header(h)
    cipher = DispatchRecordCipher(b'T'*32, site='fictional.invalid', storage_namespace=str(uuid4()))
    sealed = cipher.seal(h['record_id'], intent.envelope_kind(h), raw, intent.envelope_body(h))
    assert cipher.open(h['record_id'], 'legacy-correction-intent', raw, sealed) == intent.LEGACY_CORRECTION_BODY
    with pytest.raises(DispatchRecordError):
        cipher.open(h['record_id'], 'correction-intent', raw, sealed)


@pytest.mark.parametrize('field,value', [('expected_issuance_id', str(uuid4())), ('legacy_delivery_review_id', None),
    ('rejected_attempt_id', 'INVALID'), ('rejected_fence_token', None), ('intent', 'manual'),
    ('request_kind', 'correction-v1'), ('approval', True)])
def test_no_native_alias_or_caller_approval_can_relabel_this_command(field, value):
    h = header(); h[field] = value
    with pytest.raises((intent.SubmissionIntentError, DispatchRecordError)):
        intent.validate_header(h)


@pytest.mark.parametrize('field', ['legacy_delivery_review_id', 'rejected_attempt_id', 'rejected_fence_token'])
def test_exact_original_and_rejection_are_part_of_the_active_command_slot(field):
    h = header(); before = h['active_key']; h[field] = str(uuid4())
    assert intent.collection_active_key(h) != before


@pytest.mark.parametrize('failure', [False, True])
def test_rpc_returns_one_arabic_display_and_static_english_diagnostics(monkeypatch, failure):
    runtime = SimpleNamespace(flags={}, log_error=Mock(), msgprint=Mock())
    monkeypatch.setattr(command, 'frappe', runtime); monkeypatch.setattr(command, '_', lambda text:'AR:'+text)
    def run(*args, **kwargs):
        assert runtime.flags['mute_messages'] is True
        if failure: raise RuntimeError('PRIVATE LEGACY XML')
        return dict(record_id='RECORD', status='DEFERRED', accepted=False)
    monkeypatch.setattr(command, 'register_legacy_corrected_preparation', run)
    if failure:
        with pytest.raises(command.LegacyCorrectedPreparationError) as caught:
            inspect.unwrap(command.queue_legacy_corrected_preparation)('RECORD', 'ATTEMPT', 'FENCE')
        assert caught.value.__context__ is None and str(caught.value) == 'AR:'+command.REVIEW
        assert 'PRIVATE' not in repr(runtime.log_error.call_args)
    else:
        result = inspect.unwrap(command.queue_legacy_corrected_preparation)('RECORD', 'ATTEMPT', 'FENCE')
        assert result['message'] == 'AR:'+command.REGISTERED and not result['accepted']
    assert not runtime.flags
    runtime.msgprint.assert_not_called()


def test_new_action_and_display_messages_have_arabic_translations():
    with (Path(__file__).resolve().parents[2]/'translations'/'ar.csv').open() as stream:
        catalog = {row[0]:row[1] for row in csv.reader(stream) if len(row) >= 2}
    for key in (command.REVIEW, command.REGISTERED, 'Prepare Legacy Correction Locally', 'Legacy Corrected XML Preparation'):
        assert key in catalog and catalog[key] != key
