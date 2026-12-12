"""Distinct immutable recovery origins and safe public registration boundary."""

import inspect
from types import SimpleNamespace
from unittest.mock import Mock
from uuid import uuid4

import pytest

from zatca_erpgulf.zatca_erpgulf import legacy_recovery_command as command, submission_intent as intent
from zatca_erpgulf.zatca_erpgulf.tests.test_collection_intent import collection_header
from zatca_erpgulf.zatca_erpgulf.dispatch_record_codec import DispatchRecordCipher, DispatchRecordError


def header(kind='legacy-recovery-v1'):
    h=collection_header();h.update(request_kind=kind,intent='recovery',expected_issuance_id=None,legacy_delivery_review_id=str(uuid4()))
    if kind!='legacy-recovery-v1':h.update(retry_attempt_id=str(uuid4()),retry_fence_token=str(uuid4()))
    h['active_key']=intent.collection_active_key(h)
    return h


@pytest.mark.parametrize('kind',intent.LEGACY_RECOVERY_KINDS)
def test_exact_mode_original_and_fence_have_distinct_custody_and_reason(kind):
    h=header(kind);raw=intent.validate_header(h)
    cipher=DispatchRecordCipher(b'T'*32,site='fictional.invalid',storage_namespace=str(uuid4()))
    sealed=cipher.seal(h['record_id'],intent.envelope_kind(h),raw,intent.envelope_body(h))
    assert cipher.open(h['record_id'],'legacy-recovery-intent',raw,sealed)==intent.LEGACY_RECOVERY_BODY
    with pytest.raises(DispatchRecordError):cipher.open(h['record_id'],'collection-intent',raw,sealed)
    assert h['record_id'] in command.command_reason(h)
    old=command.command_reason(h);h['source_sha256']='5'*64;h['active_key']=intent.collection_active_key(h)
    assert command.command_reason(h)!=old


@pytest.mark.parametrize('kind',intent.LEGACY_RECOVERY_KINDS)
@pytest.mark.parametrize('field,value',[('expected_issuance_id',str(uuid4())),('legacy_delivery_review_id',None),
    ('intent','manual'),('request_kind','collection-v1'),('accepted',True)])
def test_native_alias_missing_original_and_approved_flags_are_not_recovery(kind,field,value):
    h=header(kind);h[field]=value
    with pytest.raises(Exception):intent.validate_header(h)


@pytest.mark.parametrize('log_fails',[False,True])
def test_rpc_has_one_translated_result_and_static_english_diagnostic(monkeypatch,log_fails):
    runtime=SimpleNamespace(flags={},log_error=Mock(side_effect=RuntimeError('PRIVATE LOG') if log_fails else None))
    monkeypatch.setattr(command,'frappe',runtime);monkeypatch.setattr(command,'_',lambda value:'AR:'+value)
    def failed(*args,**options):
        assert runtime.flags['mute_messages'] is True
        raise RuntimeError('PRIVATE REQUEST AUTH XML')
    monkeypatch.setattr(command,'register_legacy_recovery',failed)
    with pytest.raises(command.LegacyRecoveryCommandError) as caught:
        inspect.unwrap(command.queue_legacy_recovery)('ID','legacy-recovery-v1')
    assert str(caught.value)=='AR:'+command.REVIEW and caught.value.__context__ is None
    assert runtime.flags=={} and 'PRIVATE' not in repr(runtime.log_error.call_args)
