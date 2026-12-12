"""Committed legacy commands and actual worker; all transport is intercepted."""

from datetime import datetime, timedelta
import json
import inspect as python_inspect
import os
from unittest.mock import Mock

import pytest

from zatca_erpgulf.zatca_erpgulf import legacy_recovery_command as command, submission_intent_worker as worker, legacy_recovery
from zatca_erpgulf.zatca_erpgulf.tests.test_legacy_publication_mariadb import (
    replay, printable, boundary, materials, connections, isolated_server, tables, clearance, IDENTITY,
)
from zatca_erpgulf.zatca_erpgulf.tests.test_submission_intent_mariadb import Callbacks
from zatca_erpgulf.zatca_erpgulf.worker_transaction import CALLBACKS, WorkerTransaction
from zatca_erpgulf.zatca_erpgulf.native_transport import NativeResponse
from zatca_erpgulf.zatca_erpgulf.submission_intent_reconciliation import reconcile_saved_result
from zatca_erpgulf.zatca_erpgulf.submission_intent_retirement import retire_unissued_intent
from zatca_erpgulf.zatca_erpgulf.tests.test_legacy_archive_mariadb import snapshot


pytestmark=pytest.mark.skipif(os.environ.get('ZATCA_RUN_ISOLATED_MARIADB')!='1',reason='Owned Unix SQL only')


@pytest.fixture
def queued(printable,monkeypatch):
    t=printable;t.now=datetime(2026,12,5,13,14,15);t.runtime.enqueue=Mock()
    # Fault injection must reach the production coordinator's exception handler;
    # the print fixture's pytest-only diagnostics intentionally raise BaseException.
    for phase in ('_prepare','_preflight','invoke_recovery','_retain'):
        monkeypatch.setattr(legacy_recovery,phase,python_inspect.unwrap(getattr(legacy_recovery,phase)))
    monkeypatch.setattr(WorkerTransaction,'utc_now',lambda owner:(owner.require_owner() or t.now))
    monkeypatch.setattr(command.LegacyRecoveryIntent,'utc_now',lambda parent:t.now)
    for event in CALLBACKS:setattr(t.database,event,Callbacks())
    commit,rollback=t.database.commit,t.database.rollback
    def parent_commit():
        t.database.before_rollback.reset();t.database.after_rollback.reset()
        t.database.before_commit.run();commit();t.database.after_commit.run()
    def parent_rollback():
        t.database.before_rollback.run();rollback();t.database.after_rollback.run()
        t.database.before_commit.reset();t.database.after_commit.reset()
    monkeypatch.setattr(t.database,'commit',parent_commit);monkeypatch.setattr(t.database,'rollback',parent_rollback)
    with t.connection.cursor() as cursor:
        for table in ('ZATCA Issuance','ZATCA Submission Intent'):
            cursor.execute('CREATE INDEX IF NOT EXISTS source_history ON `tab'+table+'` (source_name)')
        cursor.execute('CREATE TABLE IF NOT EXISTS `tabUser` (name VARCHAR(140) PRIMARY KEY,enabled INT) ENGINE=InnoDB')
        cursor.execute('INSERT INTO `tabUser` VALUES (%s,1) ON DUPLICATE KEY UPDATE enabled=1',(t.runtime.session.user,))
    commit()
    t.register=lambda kind='legacy-recovery-v1',prior=None,fence=None:command.register_legacy_recovery(
        t.delivery_id,kind,prior,fence,runtime=t.runtime,translate=str)
    t.build=Mock(side_effect=AssertionError('Never generate or sign'))
    t.execute=lambda identifier:worker.run_submission_intent(identifier,runtime=t.runtime,translate=str,build=t.build)
    yield t
    rollback()
    for event in CALLBACKS:getattr(t.database,event).reset()


def row(t,identifier):
    return t.database.sql('SELECT * FROM `tabZATCA Submission Intent` WHERE name=%s',(identifier,),as_dict=True)[0]


def inspect(t):return legacy_recovery.inspect_recovery_review(t.delivery_id,runtime=t.runtime)


@pytest.mark.parametrize('replay',[(kind,index,source,'item-template-mixed-rates','USD',False,IDENTITY)
    for kind,index in [('company',0),('device',2),('linked',1)] for source in ('sales','pos')],indirect=True)
def test_parent_commit_then_fixed_worker_sends_exactly_one_retained_original(queued):
    t=queued;before=snapshot(t);commits=t.database.commits
    request=t.register();saved=row(t,request['request_id']);header=json.loads(saved['intent_header'])
    assert saved['state']=='STAGED' and header['request_kind']=='legacy-recovery-v1'
    assert header['expected_issuance_id'] is None and not t.exchanges and t.database.commits==commits
    assert t.register()['request_id']==request['request_id']
    t.database.commit();assert row(t,request['request_id'])['state']=='READY'
    assert t.runtime.enqueue.call_count==1 and set(t.runtime.enqueue.call_args.kwargs)-{
        'queue','timeout','is_async','now','enqueue_after_commit','job_id','deduplicate'}=={'record_id'}
    result=t.execute(request['request_id'])
    assert result['status']=='COMPLETE' and result['operation_status']=='SUCCESS' and len(t.exchanges)==1
    assert snapshot(t)==before and row(t,request['request_id'])['active_key'] is None
    assert t.execute(request['request_id'])['status']=='COMPLETE' and len(t.exchanges)==1
    t.build.assert_not_called();t.b.request.assert_not_called()


def test_parent_rollback_does_not_queue_or_reserve_and_ready_approval_coalesces(queued):
    t=queued;first=t.register();t.database.rollback()
    assert not t.database.sql('SELECT name FROM `tabZATCA Submission Intent` WHERE name=%s',(first['request_id'],),as_dict=True)
    t.runtime.enqueue.assert_not_called()
    second=t.register();t.database.commit();old=row(t,second['request_id'])
    again=t.register();assert again['reused'] and again['request_id']==second['request_id']
    t.database.commit();assert row(t,second['request_id'])==old and not t.exchanges


@pytest.mark.parametrize('fault',['fiscal','phase','manager','owner-write','source-write','disabled-actor'])
def test_current_worker_policy_and_saved_actor_are_required_before_transport(queued,fault):
    t=queued;request=t.register();t.database.commit()
    if fault=='fiscal':t.source.custom_private_print_note='Changed saved invoice'
    elif fault=='phase':t.change(t.b.company,'custom_phase_1_or_2','Phase-1')
    elif fault=='manager':t.runtime.get_roles=lambda actor:[]
    elif fault=='disabled-actor':
        with t.connection.cursor() as cursor:cursor.execute('UPDATE `tabUser` SET enabled=0 WHERE name=%s',(t.runtime.session.user,))
        t.connection.commit()
    else:
        denied=t.source if fault=='source-write' else t.selected
        t.runtime.has_permission=lambda dt,operation,*,doc,user,raise_exception=True:not (
            operation=='write' and (dt,doc.name)==(denied.doctype,denied.name))
    assert t.execute(request['request_id'])['status']=='REVIEW' and not t.exchanges


def test_stopped_worker_completes_from_its_own_saved_response_without_resend(queued,monkeypatch):
    t=queued;request=t.register();t.database.commit()
    with monkeypatch.context() as patch:
        patch.setattr(worker,'_finish',Mock(side_effect=RuntimeError('PRIVATE FINISH')))
        with pytest.raises(RuntimeError):t.execute(request['request_id'])
    saved=row(t,request['request_id']);assert saved['state']=='RUNNING' and len(t.exchanges)==1
    assert t.execute(request['request_id'])['status']=='RUNNING'
    result=reconcile_saved_result(request['request_id'],'RUNNING',saved['fence_token'],runtime=t.runtime)
    assert result['accepted'] and result['status']=='COMPLETE' and result['delivery_review']==t.delivery_id
    assert row(t,request['request_id'])['active_key'] is None and len(t.exchanges)==1


def test_retirement_revokes_unstarted_work_but_cannot_retire_a_reserved_call(queued,monkeypatch):
    t=queued;request=t.register();t.database.commit()
    retire_unissued_intent(request['request_id'],'READY',None,runtime=t.runtime)
    assert t.execute(request['request_id'])['status']=='RETIRED' and not t.exchanges
    newer=t.register();t.database.commit()
    with monkeypatch.context() as patch:
        patch.setattr(worker,'_finish',Mock(side_effect=RuntimeError('PRIVATE FINISH')))
        with pytest.raises(RuntimeError):t.execute(newer['request_id'])
    saved=row(t,newer['request_id'])
    with pytest.raises(Exception):retire_unissued_intent(newer['request_id'],'RUNNING',saved['fence_token'],runtime=t.runtime)
    assert row(t,newer['request_id'])['state']=='RUNNING'


def test_recorded_technical_response_completes_operation_but_requires_explicit_child_retry(queued):
    t=queued;t.reply=NativeResponse(503,'SYNTHETIC',b'{}')
    request=t.register();t.database.commit()
    result=t.execute(request['request_id']);assert result['status']=='COMPLETE' and result['operation_status']=='RECORDED'
    previous=inspect(t)
    t.reply=NativeResponse(200,'SYNTHETIC',b'{"reportingStatus":"REPORTED","validationResults":{"status":"PASS","errorMessages":[],"warningMessages":[],"infoMessages":[]}}')
    retry=t.register('legacy-retry-v1',previous['attempt_id'],previous['fence_token']);t.database.commit()
    assert t.execute(retry['request_id'])['operation_status']=='SUCCESS'
    assert len(t.exchanges)==2 and t.exchanges[0][1]==t.exchanges[1][1]


@pytest.mark.parametrize('fault',['fiscal','phase','manager'])
def test_parent_before_commit_revalidates_approval_without_any_transport(queued,fault):
    t=queued;request=t.register();commits=t.database.commits
    if fault=='fiscal':t.source.custom_private_print_note='Changed before commit'
    elif fault=='phase':t.change(t.b.company,'custom_phase_1_or_2','Phase-1')
    else:t.runtime.get_roles=lambda actor:[]
    with pytest.raises(Exception):t.database.commit()
    assert row(t,request['request_id'])['state']=='STAGED' and t.database.commits==commits and not t.exchanges
    t.database.rollback()


def test_financially_changed_original_cannot_be_approved_as_an_exact_recovery(queued):
    t=queued;t.source.items[0].description='Different current financial line'
    with pytest.raises(Exception,match='legacy_command_financial_difference'):t.register()
    assert not t.database.sql('SELECT name FROM `tabZATCA Submission Intent` WHERE source_name=%s',(t.source.name,),as_dict=True)
    assert not t.exchanges


@pytest.mark.parametrize('replay',[(kind,index,source,'invoice-template-15','SAR',True,IDENTITY)
    for kind,index in [('company',0),('device',2),('linked',1)] for source in ('sales','pos')],indirect=True)
def test_standard303_requires_a_second_explicit_bound_background_command(queued):
    t=queued;reporting=t.reply;t.reply=NativeResponse(303,'SYNTHETIC',b'{}')
    first=t.register();t.database.commit();result=t.execute(first['request_id'])
    assert result['status']=='COMPLETE' and result['operation_status']=='RECORDED' and len(t.exchanges)==1
    previous=inspect(t)
    with pytest.raises(Exception):t.register('legacy-retry-v1',previous['attempt_id'],previous['fence_token'])
    t.reply=reporting
    follow=t.register('legacy-fallback-v1',previous['attempt_id'],previous['fence_token']);t.database.commit()
    assert t.execute(follow['request_id'])['operation_status']=='SUCCESS' and len(t.exchanges)==2
    assert t.exchanges[0][1]==t.exchanges[1][1]


def test_unknown_call_needs_expired_explicit_retry_and_late_receipt_never_erases_child(queued,monkeypatch):
    t=queued;first=t.register();t.database.commit()
    lost=Mock(side_effect=RuntimeError('PRIVATE NETWORK'))
    with monkeypatch.context() as patch:
        patch.setattr(legacy_recovery,'invoke_recovery',lost)
        assert t.execute(first['request_id'])['status']=='REVIEW'
    invocation=lost.call_args.args[0];previous=inspect(t)
    with pytest.raises(Exception):t.register('legacy-retry-v1',previous['attempt_id'],previous['fence_token'])
    t.now+=timedelta(minutes=3)
    child=t.register('legacy-retry-v1',previous['attempt_id'],previous['fence_token']);t.database.commit()
    assert t.execute(child['request_id'])['operation_status']=='RECORDED'
    assert inspect(t)['unknown_attempts']==1 and not inspect(t)['recorded_delivery_closed']
    assert row(t,first['request_id'])['state']=='REVIEW'
    legacy_recovery._retain(invocation,t.reply,runtime=t.runtime)
    assert inspect(t)['unknown_attempts']==0 and inspect(t)['recorded_delivery_closed']
    assert row(t,child['request_id'])['state']=='COMPLETE' and len(t.exchanges)==1


@pytest.mark.parametrize('response',[200,503])
def test_raw_receipt_can_be_settled_and_completed_locally_after_settlement_failure(queued,monkeypatch,response):
    from zatca_erpgulf.zatca_erpgulf.legacy_recovery_store import LegacyRecoveryStore
    t=queued
    if response==503:t.reply=NativeResponse(503,'SYNTHETIC',b'{}')
    request=t.register();t.database.commit()
    with monkeypatch.context() as patch:
        patch.setattr(LegacyRecoveryStore,'settle',Mock(side_effect=RuntimeError('PRIVATE SETTLE')))
        assert t.execute(request['request_id'])['status']=='REVIEW'
    saved=row(t,request['request_id']);t.runtime.conf['zatca_native_dispatch']=0
    t.change(t.b.company,'custom_phase_1_or_2','Phase-1')
    result=reconcile_saved_result(request['request_id'],'REVIEW',saved['fence_token'],runtime=t.runtime)
    assert result['accepted']==(response==200) and len(t.exchanges)==1
    assert reconcile_saved_result(request['request_id'],'REVIEW',saved['fence_token'],runtime=t.runtime)['reused']


def test_another_successful_call_cannot_complete_this_commands_missing_attempt(queued):
    t=queued;request=t.register();t.database.commit();t.recover()
    assert t.execute(request['request_id'])['status']=='REVIEW' and len(t.exchanges)==1
    saved=row(t,request['request_id'])
    with pytest.raises(Exception):reconcile_saved_result(request['request_id'],'REVIEW',saved['fence_token'],runtime=t.runtime)
    assert row(t,request['request_id'])['state']=='REVIEW'


def test_unstarted_failed_approval_can_be_revoked_after_fiscal_changes_and_reapproved(queued):
    t=queued;request=t.register();t.database.commit()
    t.source.custom_private_print_note='Changed saved data'
    assert t.execute(request['request_id'])['status']=='REVIEW'
    saved=row(t,request['request_id'])
    retire_unissued_intent(request['request_id'],'REVIEW',saved['fence_token'],runtime=t.runtime)
    fresh=t.register();t.database.commit()
    assert t.execute(fresh['request_id'])['operation_status']=='SUCCESS' and len(t.exchanges)==1


def test_a_revoked_running_claim_cannot_resume_and_reserve_an_attempt(queued):
    from zatca_erpgulf.zatca_erpgulf.submission_intent import execution_context
    t=queued;request=t.register();t.database.commit()
    header,fence,state=worker._claim(t.runtime,request['request_id']);assert state=='RUNNING'
    retire_unissued_intent(request['request_id'],'RUNNING',fence,runtime=t.runtime)
    with execution_context(t.runtime,header,fence):
        with pytest.raises(Exception):command.run_legacy_recovery_command(header,runtime=t.runtime)
    assert not t.exchanges and inspect(t)['attempt_count']==0


def test_multiple_explicit_unknown_children_preserve_every_unresolved_ancestor(queued,monkeypatch):
    t=queued;older=[]
    for position in range(2):
        prior=inspect(t)
        request=t.register() if position==0 else t.register('legacy-retry-v1',prior['attempt_id'],prior['fence_token'])
        t.database.commit();older.append(request['request_id'])
        with monkeypatch.context() as patch:
            patch.setattr(legacy_recovery,'invoke_recovery',Mock(side_effect=RuntimeError('PRIVATE NETWORK')))
            assert t.execute(request['request_id'])['status']=='REVIEW'
        t.now+=timedelta(minutes=3)
    prior=inspect(t);last=t.register('legacy-retry-v1',prior['attempt_id'],prior['fence_token']);t.database.commit()
    assert t.execute(last['request_id'])['operation_status']=='RECORDED'
    observed=inspect(t)
    assert observed['attempt_count']==3 and observed['unknown_attempts']==2 and not observed['recorded_delivery_closed']
    assert all(row(t,identifier)['state']=='REVIEW' for identifier in older) and len(t.exchanges)==1
