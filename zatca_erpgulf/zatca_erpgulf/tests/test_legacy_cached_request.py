"""Historical cache commands cannot alias a signer, recovery or native original."""

from uuid import uuid4
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from zatca_erpgulf.zatca_erpgulf import submission_intent as intent
from zatca_erpgulf.zatca_erpgulf.dispatch_record_codec import DispatchRecordCipher, DispatchRecordError
from zatca_erpgulf.zatca_erpgulf.dispatch_record_codec import encode_record_header
from zatca_erpgulf.zatca_erpgulf.legacy_delivery_codec import sha
from zatca_erpgulf.zatca_erpgulf import legacy_recovery_command as command
from zatca_erpgulf.zatca_erpgulf import submission_intent_worker as worker, legacy_projection
from zatca_erpgulf.zatca_erpgulf.tests.test_collection_intent import collection_header


def header(kind='legacy-cache-manual-v1'):
    h=collection_header()
    h.update(request_kind=kind, intent=intent.LEGACY_CACHE_KINDS[kind], expected_issuance_id=None,
        legacy_delivery_review_id=str(uuid4()), legacy_publication_id=str(uuid4()))
    h['active_key']=intent.collection_active_key(h)
    return h


@pytest.mark.parametrize('kind',intent.LEGACY_CACHE_KINDS)
@pytest.mark.parametrize('other',['collection-intent','legacy-recovery-intent','legacy-correction-intent','submission-intent'])
def test_cache_command_has_distinct_authenticated_origin(kind,other):
    h=header(kind);raw=intent.validate_header(h)
    cipher=DispatchRecordCipher(b'T'*32,site='fictional.invalid',storage_namespace=str(uuid4()))
    sealed=cipher.seal(h['record_id'],intent.envelope_kind(h),raw,intent.envelope_body(h))
    assert cipher.open(h['record_id'],'legacy-cache-intent',raw,sealed)==intent.LEGACY_CACHE_BODY
    with pytest.raises(DispatchRecordError):cipher.open(h['record_id'],other,raw,sealed)


@pytest.mark.parametrize('kind',intent.LEGACY_CACHE_KINDS)
@pytest.mark.parametrize('field,value',[
    ('expected_issuance_id',str(uuid4())),('legacy_delivery_review_id',None),
    ('legacy_publication_id',None),('intent','recovery'),('request_kind','collection-v1'),
    ('approved',True),('retry_attempt_id',str(uuid4())),
])
def test_native_alias_missing_review_wrong_operation_and_approval_flags_are_rejected(kind,field,value):
    h=header(kind);h[field]=value
    with pytest.raises(Exception):intent.validate_header(h)


@pytest.mark.parametrize('field',['legacy_delivery_review_id','legacy_publication_id','chain','source_sha256'])
def test_reviewed_publication_and_source_profile_are_immutable_slot_authority(field):
    h=header();intent.validate_header(h)
    h[field]='f'*64 if field=='source_sha256' else str(uuid4())
    with pytest.raises(intent.SubmissionIntentError):intent.validate_header(h)


def test_manual_and_scheduled_approvals_use_distinct_slots_but_same_retained_original():
    a=header();b=dict(a,request_kind='legacy-cache-scheduled-v1',intent='scheduled')
    b['active_key']=intent.collection_active_key(b)
    intent.validate_header(a);intent.validate_header(b)
    assert a['active_key']!=b['active_key'] and a['chain']==b['chain']


def resolution(h,**changes):
    proof=dict(record_id=h['record_id'],intent_sha256=sha(intent.validate_header(h)),resolved_by=h['actor'],
        resolved_at_utc='2026-12-12T10:00:00.000000',prior_state='RUNNING',prior_fence=str(uuid4()),
        reason='legacy_cached_acceptance_reconciled',delivery_review=h['legacy_delivery_review_id'],
        attempt_id=str(uuid4()),outcome='REPORTING_MATCHED',original_xml_sha256='5'*64,accepted=True)
    proof.update(changes)
    return proof


@pytest.mark.parametrize('fault',[None,'accepted','outcome','prior_state','delivery_review','intent_sha256','domain','publication'])
def test_local_completion_proof_is_accepted_only_for_the_exact_cache_command_and_domain(fault):
    h=header();proof=resolution(h)
    if fault=='accepted':proof['accepted']=False
    elif fault=='outcome':proof['outcome']='VALIDATION_REJECTED'
    elif fault=='prior_state':proof['prior_state']='READY'
    elif fault=='delivery_review':proof['delivery_review']=str(uuid4())
    elif fault=='intent_sha256':proof['intent_sha256']='a'*64
    cipher=DispatchRecordCipher(b'T'*32,site='fictional.invalid',storage_namespace=str(uuid4()))
    encoded=encode_record_header(proof)
    domain='legacy-command-resolution' if fault=='domain' else 'legacy-cache-resolution'
    body=command.RESOLUTION_BODY if fault=='domain' else command.CACHE_RESOLUTION_BODY
    row=dict(fence_token=proof['prior_fence'],active_key=None,resolution_header=encoded.decode(),
        resolution_ciphertext=cipher.seal(h['record_id'],domain,encoded,body))
    if fault=='publication':
        h['legacy_publication_id']=str(uuid4());h['active_key']=intent.collection_active_key(h)
    if fault is None:
        assert command.open_command_resolution(SimpleNamespace(cipher=cipher),row,h)['accepted']
    else:
        with pytest.raises(Exception):command.open_command_resolution(SimpleNamespace(cipher=cipher),row,h)


def test_rollout_off_with_empty_cached_queue_requires_no_native_namespace_or_owned_transaction(monkeypatch):
    database=SimpleNamespace(sql=Mock(return_value=[]))
    runtime=SimpleNamespace(db=database,local=SimpleNamespace(db=database),conf={'zatca_native_dispatch':0})
    monkeypatch.setattr(legacy_projection,'available',lambda runtime:True)
    owned=Mock(side_effect=AssertionError('No native storage initialization on Phase1'))
    monkeypatch.setattr(worker,'owned_worker_transaction',owned)
    assert worker.rediscover_ready_intents(runtime=runtime)==0
    database.sql.assert_called_once();owned.assert_not_called()
