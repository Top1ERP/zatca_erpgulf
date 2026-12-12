"""Actual parent/worker/local reconciliation; owned Unix SQL and no HTTP."""

import os
from unittest.mock import Mock
from uuid import uuid4

import pytest

from zatca_erpgulf.zatca_erpgulf import submission_intent_worker as worker
from zatca_erpgulf.zatca_erpgulf import legacy_cached_request as cached_request
from zatca_erpgulf.zatca_erpgulf.collection_intent import register_native_collection, CollectionSubmissionError
from zatca_erpgulf.zatca_erpgulf.legacy_projection import CACHED_REVIEW
from zatca_erpgulf.zatca_erpgulf.submission_intent import open_intent, execution_context
from zatca_erpgulf.zatca_erpgulf.submission_intent_reconciliation import reconcile_saved_result
from zatca_erpgulf.zatca_erpgulf.submission_intent_retirement import retire_unissued_intent
from zatca_erpgulf.zatca_erpgulf.worker_transaction import owned_worker_transaction
from zatca_erpgulf.zatca_erpgulf.native_transport import NativeResponse
from zatca_erpgulf.zatca_erpgulf.tests.test_legacy_projection_mariadb import status_storage
from zatca_erpgulf.zatca_erpgulf.tests.test_legacy_runtime_reuse_mariadb import (
    collected, cached, ready, printable, replay, boundary, materials, connections, isolated_server, tables, IDENTITY, collection_parent,
)


pytestmark=pytest.mark.skipif(os.environ.get('ZATCA_RUN_ISOLATED_MARIADB')!='1',reason='Owned Unix SQL only')


@pytest.fixture
def cache_queue(collected):
    t=collected
    # Ordinary actors have no issuer, private review or operator access.
    t.runtime.has_permission=lambda dt,operation,*,doc,user,raise_exception=True:(
        dt in ('Sales Invoice','POS Invoice') and operation in ('read','write') or dt=='Company' and operation=='read')
    t.register=lambda operation='manual':register_native_collection(t.runtime.get_doc(t.source.doctype,t.source.name),
        runtime=t.runtime,translate=lambda text:'AR:'+text,intent=operation)
    return t


def row(t,identifier):
    rows=t.database.sql('SELECT * FROM `tabZATCA Submission Intent` WHERE name=%s',(identifier,),as_dict=True)
    assert len(rows)==1
    return rows[0]


def source(t):return t.runtime.get_doc(t.source.doctype,t.source.name)


def requests(t):
    return t.database.sql('SELECT name FROM `tabZATCA Submission Intent` WHERE source_name=%s AND source_doctype=%s',
        (t.source.name,t.source.doctype),as_dict=True)


def rereview(t,monkeypatch):
    with monkeypatch.context() as patch:
        patch.setattr(t.runtime,'get_roles',lambda actor:['System Manager'])
        patch.setattr(t.runtime,'has_permission',lambda dt,operation,*,doc,user,raise_exception=True:True)
        return t.publish('Independent newer publication review after checking the unchanged financial XML.')


@pytest.mark.parametrize('replay',[(kind,index,dt,'item-template-mixed-rates','USD',standard,IDENTITY)
    for kind,index in [('company',0),('device',2),('linked',1)] for dt in ('sales','pos')
    for standard in (False,True)],indirect=True)
@pytest.mark.parametrize('operation',['manual','scheduled'])
def test_actual_durable_cache_path_is_independent_of_current_issuer_and_keeps_native_ledger_empty(cache_queue,operation):
    t=cache_queue;calls=len(t.exchanges)
    t.change(t.selected,'custom_zatca_native_chain',None)
    t.change(t.selected,'custom_private_key','INVALID CURRENT KEY')
    t.runtime.conf.update(zatca_native_dispatch=0,zatca_native_only=0);t.path.unlink()
    commits=t.database.commits;request=t.register(operation)
    assert request['status']=='DEFERRED' and not request['accepted']
    assert row(t,request['request_id'])['state']=='STAGED' and t.database.commits==commits
    assert source(t).custom_zatca_status is None
    t.database.commit()
    with owned_worker_transaction(t.runtime) as owner:
        _row,h=open_intent(owner,request['request_id'])
        assert h['request_kind']=='legacy-cache-'+operation+'-v1' and h['expected_issuance_id'] is None
        assert h['chain']==t.original_header['review_id'] and h['legacy_delivery_review_id']==t.delivery_id
    result=t.execute(request['request_id'])
    assert result['status']=='COMPLETE' and result['operation_status']=='SUCCESS'
    assert source(t).custom_zatca_full_response==t.reply.body.decode()
    assert not t.database.sql('SELECT name FROM `tabZATCA Issuance` WHERE source_name=%s AND source_doctype=%s',
        (t.source.name,t.source.doctype),as_dict=True)
    assert len(t.exchanges)==calls and t.runtime.enqueue.call_count==1
    t.no_build.assert_not_called();t.b.request.assert_not_called()


def test_parent_rollback_then_exact_approval_coalesces_without_projecting(cache_queue):
    t=cache_queue;calls=len(t.exchanges);first=t.register();t.database.rollback()
    assert not t.runtime.enqueue.called and not requests(t)
    second=t.register();assert second['request_id']!=first['request_id'];t.database.commit()
    third=t.register();assert third['request_id']==second['request_id'] and third['reused'];t.database.commit()
    assert len(requests(t))==1
    assert source(t).custom_zatca_status is None and len(t.exchanges)==calls


@pytest.mark.parametrize('fault',['fiscal','phase','write','publication'])
def test_before_commit_revalidates_current_source_policy_permission_and_exact_publication(cache_queue,monkeypatch,fault):
    t=cache_queue;request=t.register();calls=len(t.exchanges);commits=t.database.commits
    if fault=='fiscal':t.source.custom_private_print_note='Changed approved Source'
    elif fault=='phase':t.change(t.b.company,'custom_phase_1_or_2','Phase-1')
    elif fault=='write':t.runtime.has_permission=lambda dt,operation,*,doc,user,raise_exception=True:operation!='write'
    else:
        # A concurrent publication writer is prevented by parent-held locks;
        # the same parent must still detect its own explicit reviewed change.
        with monkeypatch.context() as patch:
            patch.setattr(cached_request,'_load',lambda *args,**kwargs:None)
            with pytest.raises(CollectionSubmissionError):t.database.commit()
        assert row(t,request['request_id'])['state']=='STAGED';t.database.rollback();return
    with pytest.raises(CollectionSubmissionError):t.database.commit()
    assert row(t,request['request_id'])['state']=='STAGED' and t.database.commits==commits
    assert source(t).custom_zatca_status is None and len(t.exchanges)==calls
    t.database.rollback()


@pytest.mark.parametrize('fault',['disabled','write','phase','fiscal','publication'])
def test_worker_holds_changed_approval_without_builder_or_transport(cache_queue,monkeypatch,fault):
    t=cache_queue;request=t.register();t.database.commit();calls=len(t.exchanges)
    if fault=='disabled':
        t.database.sql('UPDATE `tabUser` SET enabled=0');t.database.commit()
    elif fault=='write':t.runtime.has_permission=lambda dt,operation,*,doc,user,raise_exception=True:operation!='write'
    elif fault=='phase':t.change(t.b.company,'custom_phase_1_or_2','Phase-1')
    elif fault=='fiscal':t.source.custom_private_print_note='Changed after commit'
    else:rereview(t,monkeypatch)
    assert t.execute(request['request_id'])['status']=='REVIEW'
    assert source(t).custom_zatca_status is None and len(t.exchanges)==calls
    t.no_build.assert_not_called()


@pytest.mark.parametrize('stopped_after_projection',[False,True])
def test_stopped_request_completes_locally_with_exact_capsule_despite_current_policy_and_key_changes(cache_queue,monkeypatch,stopped_after_projection):
    t=cache_queue;request=t.register();t.database.commit();calls=len(t.exchanges)
    if stopped_after_projection:
        with monkeypatch.context() as patch:
            patch.setattr(worker,'_finish',Mock(side_effect=RuntimeError('PRIVATE STOP')))
            with pytest.raises(RuntimeError):t.execute(request['request_id'])
    else:worker._claim(t.runtime,request['request_id'])
    saved=row(t,request['request_id']);assert saved['state']=='RUNNING'
    t.change(t.b.company,'custom_phase_1_or_2','Phase-1')
    t.change(t.selected,'custom_zatca_native_chain',None);t.change(t.selected,'custom_private_key','INVALID')
    t.runtime.conf.update(zatca_native_dispatch=0,zatca_native_only=0);t.path.unlink()
    t.runtime.get_roles=lambda actor:['System Manager'];commits=t.database.commits
    result=reconcile_saved_result(request['request_id'],'RUNNING',saved['fence_token'],runtime=t.runtime)
    assert result['accepted'] and result['operation_status']=='SUCCESS' and not result['reused']
    assert source(t).custom_zatca_full_response==t.reply.body.decode() and t.database.commits==commits+1
    repeated=reconcile_saved_result(request['request_id'],'RUNNING',saved['fence_token'],runtime=t.runtime)
    assert repeated['reused'] and t.database.commits==commits+1 and len(t.exchanges)==calls
    assert row(t,request['request_id'])['active_key'] is None
    assert result['publication_id'] and 'issuance_id' not in result
    t.no_build.assert_not_called()


@pytest.mark.parametrize('fault',['capsule','readback'])
def test_local_completion_failure_rolls_back_both_source_outputs_and_resolution(cache_queue,monkeypatch,fault):
    t=cache_queue;request=t.register();t.database.commit();worker._claim(t.runtime,request['request_id'])
    saved=row(t,request['request_id']);t.runtime.get_roles=lambda actor:['System Manager'];calls=len(t.exchanges)
    original=t.database.sql;commits=t.database.commits;updates=[]
    def failed(statement,*args,**kwargs):
        if statement.startswith('UPDATE `tab'+t.source.doctype+'` SET custom_zatca_status='):updates.append('source')
        if fault=='capsule' and statement.startswith('UPDATE `tabZATCA Submission Intent` SET state='):
            raise RuntimeError('PRIVATE CAPSULE FAILURE')
        if fault=='readback' and statement.startswith('SELECT record_id,source_key') and updates:
            raise RuntimeError('PRIVATE READBACK FAILURE')
        return original(statement,*args,**kwargs)
    with monkeypatch.context() as patch:
        patch.setattr(t.database,'sql',failed)
        with pytest.raises(Exception):reconcile_saved_result(request['request_id'],'RUNNING',saved['fence_token'],runtime=t.runtime)
    assert updates and source(t).custom_zatca_status is None and source(t).custom_zatca_full_response is None
    assert row(t,request['request_id'])['state']=='RUNNING' and row(t,request['request_id'])['resolution_header'] is None
    assert t.database.commits==commits and len(t.exchanges)==calls
    assert reconcile_saved_result(request['request_id'],'RUNNING',saved['fence_token'],runtime=t.runtime)['accepted']


def test_unknown_commit_is_not_rolled_back_or_retried_automatically(cache_queue,monkeypatch):
    from zatca_erpgulf.zatca_erpgulf.worker_transaction import WorkerTransactionError
    t=cache_queue;request=t.register();t.database.commit();worker._claim(t.runtime,request['request_id'])
    saved=row(t,request['request_id']);t.runtime.get_roles=lambda actor:['System Manager'];calls=len(t.exchanges)
    with monkeypatch.context() as patch:
        patch.setattr(t.database,'commit',Mock(side_effect=RuntimeError('PRIVATE UNKNOWN COMMIT')))
        with pytest.raises(WorkerTransactionError) as caught:
            reconcile_saved_result(request['request_id'],'RUNNING',saved['fence_token'],runtime=t.runtime)
    assert caught.value.commit_uncertain and t.database.transaction_writes>0
    with pytest.raises(WorkerTransactionError,match='worker_transaction_parent_state'):
        reconcile_saved_result(request['request_id'],'RUNNING',saved['fence_token'],runtime=t.runtime)
    # This fixture models the server-side rollback outcome of the unknown
    # commit explicitly. Production code must not guess it from an exception.
    t.database.rollback()
    assert source(t).custom_zatca_status is None and row(t,request['request_id'])['state']=='RUNNING'
    assert reconcile_saved_result(request['request_id'],'RUNNING',saved['fence_token'],runtime=t.runtime)['accepted']
    assert len(t.exchanges)==calls


def test_lost_commit_ack_is_confirmed_by_exact_resolution_without_another_projection_or_http(cache_queue,monkeypatch):
    t=cache_queue;request=t.register();t.database.commit();worker._claim(t.runtime,request['request_id'])
    saved=row(t,request['request_id']);t.runtime.get_roles=lambda actor:['System Manager'];calls=len(t.exchanges)
    commit=t.database.commit
    def lost():commit();raise RuntimeError('PRIVATE LOST ACK')
    with monkeypatch.context() as patch:
        patch.setattr(t.database,'commit',lost)
        with pytest.raises(Exception):reconcile_saved_result(request['request_id'],'RUNNING',saved['fence_token'],runtime=t.runtime)
    commits=t.database.commits
    assert reconcile_saved_result(request['request_id'],'RUNNING',saved['fence_token'],runtime=t.runtime)['reused']
    assert t.database.commits==commits and len(t.exchanges)==calls


@pytest.mark.parametrize('fault',['fiscal','publication','receipt','permission','fence'])
def test_stopped_reconciliation_does_not_accept_changed_evidence(cache_queue,monkeypatch,fault):
    t=cache_queue;request=t.register();t.database.commit();worker._claim(t.runtime,request['request_id'])
    saved=row(t,request['request_id']);t.runtime.get_roles=lambda actor:['System Manager'];fence=saved['fence_token']
    if fault=='fiscal':t.source.custom_private_print_note='CHANGED PROFILE'
    elif fault=='publication':rereview(t,monkeypatch)
    elif fault=='receipt':
        t.database.sql('UPDATE `tabZATCA Legacy Delivery Attempt` SET receipt_ciphertext=%s WHERE name=%s',('v1.INVALID',t.attempt_id));t.database.commit()
    elif fault=='permission':t.runtime.has_permission=lambda dt,operation,*,doc,user,raise_exception=True:operation!='write'
    else:fence=str(uuid4())
    commits=t.database.commits;calls=len(t.exchanges)
    with pytest.raises(Exception):reconcile_saved_result(request['request_id'],'RUNNING',fence,runtime=t.runtime)
    assert source(t).custom_zatca_status is None and t.database.commits==commits and len(t.exchanges)==calls


def test_stale_review_requires_explicit_retirement_before_new_approval_and_revokes_old_worker(cache_queue,monkeypatch):
    t=cache_queue;first=t.register();t.database.commit();header,fence,state=worker._claim(t.runtime,first['request_id'])
    t.source.custom_private_print_note='NEW REVIEWED PROFILE';rereview(t,monkeypatch)
    with pytest.raises(CollectionSubmissionError):t.register()
    t.database.rollback();t.runtime.get_roles=lambda actor:['System Manager']
    assert retire_unissued_intent(first['request_id'],'RUNNING',fence,runtime=t.runtime)['status']=='RETIRED'
    commits=t.database.commits
    with execution_context(t.runtime,header,fence):
        with pytest.raises(Exception):cached_request.run_cached_command(header,runtime=t.runtime,translate=str)
    assert t.database.commits==commits and source(t).custom_zatca_status is None
    second=t.register();t.database.commit();assert second['request_id']!=first['request_id']
    assert t.execute(second['request_id'])['status']=='COMPLETE'


@pytest.mark.parametrize('phase',['Phase-1','disabled'])
def test_current_company_policy_skips_registration_without_request_or_projection(cache_queue,monkeypatch,phase):
    t=cache_queue
    if phase=='Phase-1':t.change(t.b.company,'custom_phase_1_or_2','Phase-1')
    else:t.change(t.b.company,'custom_zatca_invoice_enabled',0)
    freeze=Mock(side_effect=AssertionError('Phase1 does not require a Phase2 fiscal profile'))
    monkeypatch.setattr(cached_request,'fiscal_sha',freeze)
    commits=t.database.commits;calls=len(t.exchanges)
    assert t.register()==dict(status='SKIPPED',accepted=False,reason='company_policy_changed')
    assert not requests(t)
    assert t.database.commits==commits and len(t.exchanges)==calls and source(t).custom_zatca_status is None
    freeze.assert_not_called()


@pytest.mark.parametrize('outcome',['no-publication','generated','rejected','unknown'])
def test_unaccepted_historical_custody_is_a_translated_hold_without_an_executable_request(printable,monkeypatch,outcome):
    t=printable;status_storage(t);t.no_build=Mock(side_effect=AssertionError('Never generate'))
    if outcome!='no-publication':t.publish()
    if outcome in ('rejected','unknown'):
        t.reply=NativeResponse(400 if outcome=='rejected' else 503,'SYNTHETIC',b'{}');t.recover()
    with collection_parent(t,monkeypatch):
        calls=len(t.exchanges);commits=t.database.commits
        result=register_native_collection(source(t),runtime=t.runtime,translate=lambda text:'AR:'+text,intent='manual')
        assert result['status']=='REVIEW' and not result['accepted'] and result['request_id'] is None
        assert result['message']=='AR:'+CACHED_REVIEW and not requests(t)
        assert t.database.commits==commits and len(t.exchanges)==calls and source(t).custom_zatca_status is None
        t.no_build.assert_not_called();t.runtime.enqueue.assert_not_called()


def test_current_running_cache_request_is_not_silently_replaced_by_another_approval(cache_queue):
    t=cache_queue;request=t.register();t.database.commit();worker._claim(t.runtime,request['request_id'])
    with pytest.raises(CollectionSubmissionError):t.register()
    t.database.rollback()
    assert row(t,request['request_id'])['state']=='RUNNING' and len(requests(t))==1


def test_missing_source_index_refuses_registration_before_scanning_or_staging(cache_queue):
    t=cache_queue
    with t.connection.cursor() as cursor:
        cursor.execute('DROP INDEX source_history ON `tabZATCA Submission Intent`')
    t.connection.commit();commits=t.database.commits
    try:
        with pytest.raises(CollectionSubmissionError,match='could not be queued'):t.register()
        assert not requests(t) and t.database.commits==commits
    finally:
        t.database.rollback()
        with t.connection.cursor() as cursor:
            cursor.execute('CREATE INDEX source_history ON `tabZATCA Submission Intent` (source_name)')
        t.connection.commit()


def test_saved_cache_queue_failure_is_rediscovered_after_rollout_switch_off_without_queueing_native_work(cache_queue):
    from zatca_erpgulf.zatca_erpgulf.tests.test_collection_intent import collection_header
    from zatca_erpgulf.zatca_erpgulf import submission_intent as intent
    t=cache_queue;request=t.register();t.runtime.enqueue.side_effect=RuntimeError('PRIVATE QUEUE ACK')
    with pytest.raises(CollectionSubmissionError):t.database.commit()
    assert row(t,request['request_id'])['state']=='READY'
    t.runtime.enqueue.reset_mock(side_effect=True)
    actor=t.runtime.session.user
    def set_user(user):t.runtime.session.user=user
    t.runtime.set_user=set_user;t.runtime.get_roles=lambda user:['System Manager']
    # A separately retained native collection must remain excluded while
    # rollout is off, even though its queue state is also READY.
    native=collection_header();encoded=intent.validate_header(native)
    with owned_worker_transaction(t.runtime) as owner:
        ciphertext=owner.cipher.seal(native['record_id'],intent.envelope_kind(native),encoded,intent.envelope_body(native))
        owner.database.sql('INSERT INTO `tabZATCA Submission Intent` (name,record_id,source_key,source_doctype,source_name,actor,'
            'active_key,expected_issuance_id,operation,state,intent_header,intent_ciphertext) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)',
            (native['record_id'],native['record_id'],native['source_key'],native['source_doctype'],native['source_name'],native['actor'],
             native['active_key'],native['expected_issuance_id'],native['intent'],'READY',encoded.decode(),ciphertext))
        owner.commit()
    calls=len(t.exchanges);t.runtime.conf.update(zatca_native_dispatch=0,zatca_native_only=0)
    assert worker.rediscover_ready_intents(runtime=t.runtime)>=1
    queued=[entry.kwargs['record_id'] for entry in t.runtime.enqueue.call_args_list]
    assert request['request_id'] in queued and native['record_id'] not in queued
    assert t.runtime.session.user==actor and len(t.exchanges)==calls
    assert t.execute(request['request_id'])['status']=='COMPLETE'
