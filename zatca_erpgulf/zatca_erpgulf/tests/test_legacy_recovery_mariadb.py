"""Actual internal recovery coordination on fixture Unix SQL and intercepted HTTP.

Synthetic CA/framework/metadata/amount inputs only; no installed Company, SDK,
authority acceptance, fleet attestation or source/credential projection claim.
"""

import base64
from datetime import timedelta
import json
import os
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from zatca_erpgulf.zatca_erpgulf import legacy_recovery as recovery, native_transport
from zatca_erpgulf.zatca_erpgulf.legacy_recovery_store import LegacyRecoveryStore
from zatca_erpgulf.zatca_erpgulf.legacy_recovery_codec import TABLE
from zatca_erpgulf.zatca_erpgulf.legacy_delivery_review import prepare_delivery_review
from zatca_erpgulf.zatca_erpgulf.native_transport import NativeResponse,NativeTransportError
from zatca_erpgulf.zatca_erpgulf.worker_transaction import owned_worker_transaction,WorkerTransaction,OWNED_WORKER
from zatca_erpgulf.zatca_erpgulf.tests.test_legacy_epoch_proof_mariadb import continuity as prefix_fixture
from zatca_erpgulf.zatca_erpgulf.tests.test_native_registration_mariadb import boundary,materials,connections,isolated_server,tables
from zatca_erpgulf.zatca_erpgulf.tests import test_native_registration_mariadb as registration_fixture
from zatca_erpgulf.zatca_erpgulf.tests.test_legacy_archive_mariadb import target,snapshot


pytestmark=pytest.mark.skipif(os.environ.get('ZATCA_RUN_ISOLATED_MARIADB')!='1',reason='Owned Unix SQL and intercepted HTTP only')
REASON='Explicit synthetic recovery; previous receipt was not retained.'


@pytest.fixture
def ready(boundary,materials,monkeypatch,connections,tables,tmp_path,request):
    options=getattr(request,'param',('company',0,'sales',False))
    kind,index,source,standard=options[:4]
    count=options[4] if len(options)>4 else 3
    activation_mode=options[5] if len(options)>5 else 'owned'
    setup=registration_fixture.setup
    def configured(*args,**kwargs):
        selected=setup(*args,**kwargs)
        args[0].company.custom_production_url='https://gw-fatoora.zatca.gov.sa/e-invoicing/core'
        return selected
    monkeypatch.setattr(registration_fixture,'setup',configured)
    if standard:
        from zatca_erpgulf.zatca_erpgulf import sign_invoice
        builder=sign_invoice._build_onboarding_invoice_xml
        validation_type=standard if type(standard) is str else 'Standard Invoice'
        monkeypatch.setattr(sign_invoice,'_build_onboarding_invoice_xml',
            lambda company,_kind,**kwargs:builder(company,validation_type,**kwargs))
    t=prefix_fixture.__wrapped__(boundary,materials,monkeypatch,connections,tables,tmp_path,
        SimpleNamespace(param=(kind,index,count,source,activation_mode)))
    from zatca_erpgulf.ksa_compliance import field_compat
    monkeypatch.setattr(field_compat,'frappe',t.runtime)  # Explicit synthetic metadata; never initialize a site.
    t.change(t.b.company,'custom_phase_1_or_2','Phase-2');t.change(t.b.company,'custom_zatca_invoice_enabled',1)
    selected=target(t);t.original_xml=selected[2].read_bytes()
    record=prepare_delivery_review(t.review_id,t.source.doctype,selected[0],selected[1],REASON,runtime=t.runtime)
    t.delivery_id=record['record_id'];t.exchanges=[];t.reply=NativeResponse(200,'SYNTHETIC',reported())
    def exchange(url,body,headers,**kwargs):
        assert OWNED_WORKER.get() is None and t.database.transaction_writes==0
        assert base64.b64decode(json.loads(body)['invoice'])==t.original_xml
        t.exchanges.append((url,body,dict(headers)))
        if callable(t.reply):return t.reply()
        return t.reply
    monkeypatch.setattr(native_transport,'_exchange',exchange)
    t.recover=lambda **kwargs:recovery.recover_legacy_delivery_review(t.delivery_id,REASON,runtime=t.runtime,**kwargs)
    t.inspect=lambda:recovery.inspect_recovery_review(t.delivery_id,runtime=t.runtime)
    return t


def reported():
    return json.dumps(dict(reportingStatus='REPORTED',validationResults=dict(status='PASS',infoMessages=[],warningMessages=[],errorMessages=[]))).encode()


def attempts(t):
    return t.database.sql('SELECT * FROM '+TABLE+' WHERE delivery_review=%s ORDER BY attempt_number',(t.delivery_id,),as_dict=True)


@pytest.mark.parametrize('ready',[(kind,index,source,False) for kind,index in [('company',0),('device',2),('linked',1)]
    for source in ('sales','pos')],indirect=True)
def test_exact_recovery_retains_then_matches_without_changing_the_original_or_ledger(ready):
    t=ready;before=snapshot(t)
    invocation=recovery._prepare(t.delivery_id,REASON,runtime=t.runtime)
    recovery._preflight(invocation,runtime=t.runtime)
    response=recovery.invoke_recovery(invocation,runtime=t.runtime)
    recovery._retain(invocation,response,runtime=t.runtime)
    result=t.inspect()
    assert result['recorded_delivery_closed'] and result['outcome']=='REPORTING_MATCHED'
    assert result['matching_responses']==1 and result['unknown_attempts']==0
    rows=attempts(t);assert len(rows)==1 and rows[0]['receipt_ciphertext'] and rows[0]['active_owner_key'] is None
    assert snapshot(t)==before and len(t.exchanges)==1
    assert t.recover()['attempt_id']==result['attempt_id'] and len(t.exchanges)==1 and attempts(t)==rows
    t.b.request.assert_not_called();t.source.save.assert_not_called();t.source.db_set.assert_not_called()


def test_accepted_reporting_duplicate_requires_the_bound_official_route_and_exact_body(ready):
    t=ready
    t.reply=NativeResponse(409,'SYNTHETIC',json.dumps(dict(reportingStatus='NOT_REPORTED',validationResults=dict(status='ERROR',
        infoMessages=[],warningMessages=[],errorMessages=[dict(type='ERROR',status='ERROR',message='Invoice was already reported successfully earlier.')]))).encode())
    result=t.recover()
    assert result['outcome']=='REPORTING_DUPLICATE_MATCHED' and result['recorded_delivery_closed']


@pytest.mark.parametrize('ready',[('company',0,'sales',True)],indirect=True)
def test_empty_clearance303_requires_explicit_same_body_reporting_fallback(ready):
    t=ready;t.reply=NativeResponse(303,'SYNTHETIC',b'')
    first=t.recover();assert first['outcome']=='CLEARANCE_DISABLED' and not first['recorded_delivery_closed']
    assert len(t.exchanges)==1 and t.exchanges[0][0].endswith('/invoices/clearance/single')
    t.reply=NativeResponse(200,'SYNTHETIC',reported())
    result=t.recover(mode='fallback',previous_attempt=first['attempt_id'],previous_fence=first['fence_token'])
    assert result['outcome']=='REPORTING_MATCHED' and result['recorded_delivery_closed']
    assert len(t.exchanges)==2 and t.exchanges[1][0].endswith('/invoices/reporting/single')
    assert t.exchanges[0][1]==t.exchanges[1][1]


@pytest.mark.parametrize('status',[401,503])
def test_known_technical_response_allows_explicit_retry_without_rebuilding_the_body(ready,status):
    t=ready;t.reply=NativeResponse(status,'SYNTHETIC',b'{}')
    first=t.recover();assert not first['recorded_delivery_closed'] and first['unknown_attempts']==0
    t.reply=NativeResponse(200,'SYNTHETIC',reported())
    second=t.recover(mode='retry',previous_attempt=first['attempt_id'],previous_fence=first['fence_token'])
    assert second['recorded_delivery_closed'] and len(attempts(t))==2
    assert t.exchanges[0][1]==t.exchanges[1][1]


def test_unknown_call_never_retries_automatically_and_old_unknown_survives_a_later_match(ready,monkeypatch):
    t=ready;clock=[t.database.sql('SELECT UTC_TIMESTAMP(6) AS now',as_dict=True)[0]['now']]
    monkeypatch.setattr(WorkerTransaction,'utc_now',lambda owner:(owner.require_owner() or clock[0]))
    t.reply=lambda:(_ for _ in ()).throw(NativeTransportError('synthetic_timeout',invoked=True))
    with pytest.raises(recovery.LegacyRecoveryError):t.recover()
    first=t.inspect();assert first['unknown_attempts']==1 and not first['recorded_delivery_closed']
    for kwargs in ({},{'mode':'retry','previous_attempt':first['attempt_id'],'previous_fence':first['fence_token']}):
        with pytest.raises(recovery.LegacyRecoveryError):t.recover(**kwargs)
    assert len(t.exchanges)==1
    clock[0]+=timedelta(seconds=121);t.reply=NativeResponse(200,'SYNTHETIC',reported())
    second=t.recover(mode='retry',previous_attempt=first['attempt_id'],previous_fence=first['fence_token'])
    assert second['matching_responses']==1 and second['unknown_attempts']==1 and not second['recorded_delivery_closed']
    assert len(t.exchanges)==2 and t.exchanges[0][1]==t.exchanges[1][1]


def test_raw_receipt_survives_settlement_failure_and_replay_settles_without_another_send(ready,monkeypatch):
    t=ready
    with monkeypatch.context() as patch:
        patch.setattr(LegacyRecoveryStore,'settle',Mock(side_effect=RuntimeError('PRIVATE SETTLEMENT')))
        with pytest.raises(recovery.LegacyRecoveryError):t.recover()
    rows=attempts(t);assert rows[0]['receipt_ciphertext'] and rows[0]['active_owner_key']
    result=t.recover();assert result['recorded_delivery_closed'] and len(t.exchanges)==1


def test_response_custody_is_kept_after_source_permissions_are_revoked(ready):
    t=ready
    def revoke():
        t.runtime.has_permission=lambda dt,op,*,doc,user,raise_exception=True:False
        return NativeResponse(200,'SYNTHETIC',reported())
    t.reply=revoke
    with pytest.raises(recovery.LegacyRecoveryError):t.recover()
    assert attempts(t)[0]['receipt_ciphertext'] and attempts(t)[0]['active_owner_key'] is None
    assert len(t.exchanges)==1


def test_unknown_reservation_holds_native_generation_until_its_response_is_retained(ready):
    t=ready;invocation=recovery._prepare(t.delivery_id,REASON,runtime=t.runtime)
    source=t.fresh();before=snapshot(t)
    with pytest.raises(Exception) as caught:t.prepare(source)
    assert getattr(caught.value,'code',None)=='dispatch_chain_legacy_recovery_hold'
    assert snapshot(t)==before
    recovery._retain(invocation,NativeResponse(200,'SYNTHETIC',reported()),runtime=t.runtime)
    assert t.prepare(source).state=='PREPARED'
    assert recovery.inspect_recovery_review(t.delivery_id,runtime=t.runtime)['recorded_delivery_closed']


@pytest.mark.parametrize('fault',['phase','rollout','policy','source-cancelled','owner-write','authentication','route'])
def test_current_preparation_drift_stops_before_transport_and_preserves_every_original(ready,fault):
    t=ready
    if fault=='phase':t.change(t.b.company,'custom_phase_1_or_2','Phase-1')
    if fault=='rollout':t.runtime.conf['zatca_native_dispatch']=0
    if fault=='policy':t.runtime.conf['zatca_native_only']=0
    if fault=='source-cancelled':
        name,_file,_path=target(t)
        with t.connection.cursor() as cursor:cursor.execute('UPDATE `tab'+t.source.doctype+'` SET docstatus=2 WHERE name=%s',(name,))
        t.connection.commit()
    if fault=='owner-write':t.runtime.has_permission=lambda dt,op,*,doc,user,raise_exception=True:op!='write'
    if fault=='authentication':
        field='custom_basic_auth_from_production' if t.selected.doctype=='Company' else 'custom_final_auth_csid'
        t.change(t.selected,field,'INVALID')
    if fault=='route':t.b.company.custom_production_url='https://other.invalid/core'
    before=snapshot(t);commits=t.database.commits
    with pytest.raises(recovery.LegacyRecoveryError):t.recover()
    assert not attempts(t) and t.database.commits==commits and snapshot(t)==before and not t.exchanges


@pytest.mark.parametrize('ready',[('company',0,'sales',True)],indirect=True)
@pytest.mark.parametrize('mismatch',[False,True])
def test_clearance208_requires_matching_returned_xml_not_just_success_status(ready,mismatch):
    t=ready
    xml=t.original_xml
    if mismatch:
        from lxml import etree
        root=etree.fromstring(xml)
        root.find('{urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2}ID').text='OTHER-INVOICE'
        xml=etree.tostring(root)
        assert xml!=t.original_xml
    t.reply=NativeResponse(208,'SYNTHETIC',json.dumps(dict(clearanceStatus='CLEARED',clearedInvoice=base64.b64encode(xml).decode(),
        validationResults=dict(status='PASS',infoMessages=[],warningMessages=[],errorMessages=[]))).encode())
    result=t.recover()
    assert result['recorded_delivery_closed'] is (not mismatch)
    assert result['outcome']==('UNCONFIRMED' if mismatch else 'CLEARANCE_DUPLICATE_MATCHED')


def test_late_parent_response_cannot_release_an_unresolved_child_and_both_raw_receipts_survive(ready,monkeypatch):
    t=ready;clock=[t.database.sql('SELECT UTC_TIMESTAMP(6) AS now',as_dict=True)[0]['now']]
    monkeypatch.setattr(WorkerTransaction,'utc_now',lambda owner:(owner.require_owner() or clock[0]))
    first=recovery._prepare(t.delivery_id,REASON,runtime=t.runtime)
    recovery._preflight(first,runtime=t.runtime)
    t.reply=lambda:(_ for _ in ()).throw(NativeTransportError('synthetic_timeout',invoked=True))
    with pytest.raises(NativeTransportError):recovery.invoke_recovery(first,runtime=t.runtime)
    clock[0]+=timedelta(seconds=121)
    second=recovery._prepare(t.delivery_id,REASON,runtime=t.runtime,mode='retry',
        previous_attempt=first.reference.attempt_id,previous_fence=first.reference.fence_token)
    recovery._preflight(second,runtime=t.runtime)
    with pytest.raises(NativeTransportError):recovery.invoke_recovery(second,runtime=t.runtime)
    # A clock correction makes receipt time earlier than both reservations.
    # The child's authenticated missing-receipt snapshot, not wall-clock order,
    # must determine what was known when its retry was admitted.
    clock[0]-=timedelta(seconds=122)
    recovery._retain(first,NativeResponse(200,'LATE-PARENT',reported()),runtime=t.runtime)
    current=t.inspect();assert current['matching_responses']==1 and current['unknown_attempts']==1
    assert not current['recorded_delivery_closed']
    rows=attempts(t);assert rows[0]['receipt_ciphertext'] and rows[1]['receipt_ciphertext'] is None
    root=snapshot(t)['ZATCA Issuing Chain'][0]
    assert root['legacy_recovery_attempt']==second.reference.attempt_id
    recovery._retain(second,NativeResponse(200,'CHILD',reported()),runtime=t.runtime)
    assert t.inspect()['recorded_delivery_closed'] and all(row['receipt_ciphertext'] for row in attempts(t))


def test_unknown_commit_cannot_release_an_invocation_or_autosend_on_replay(ready,monkeypatch):
    t=ready;commit=t.database.commit
    def lost():commit();raise RuntimeError('PRIVATE ACK')
    monkeypatch.setattr(t.database,'commit',lost)
    with pytest.raises(recovery.LegacyRecoveryError) as caught:t.recover()
    assert caught.value.commit_uncertain and len(attempts(t))==1 and not t.exchanges
    monkeypatch.setattr(t.database,'commit',commit)
    with pytest.raises(recovery.LegacyRecoveryError):t.recover()
    assert len(attempts(t))==1 and not t.exchanges and t.inspect()['unknown_attempts']==1


def test_recorded_raw_response_is_not_lost_when_its_commit_ack_is_missing(ready,monkeypatch):
    t=ready;invocation=recovery._prepare(t.delivery_id,REASON,runtime=t.runtime)
    recovery._preflight(invocation,runtime=t.runtime);response=recovery.invoke_recovery(invocation,runtime=t.runtime)
    commit=t.database.commit
    def lost():commit();raise RuntimeError('PRIVATE RECEIPT ACK')
    monkeypatch.setattr(t.database,'commit',lost)
    with pytest.raises(Exception) as caught:recovery._retain(invocation,response,runtime=t.runtime)
    assert getattr(caught.value,'commit_uncertain',False) and attempts(t)[0]['receipt_ciphertext']
    monkeypatch.setattr(t.database,'commit',commit)
    assert t.recover()['recorded_delivery_closed'] and len(t.exchanges)==1


def test_preflight_observes_post_reservation_phase_change_before_any_transport(ready):
    t=ready;invocation=recovery._prepare(t.delivery_id,REASON,runtime=t.runtime)
    t.change(t.b.company,'custom_phase_1_or_2','Phase-1')
    with pytest.raises(Exception):recovery._preflight(invocation,runtime=t.runtime)
    assert len(attempts(t))==1 and not t.exchanges and t.inspect()['unknown_attempts']==1


def test_existing_signed_request_needs_matching_authentication_but_not_its_old_private_key(ready):
    t=ready;t.change(t.selected,'custom_private_key','INVALID CURRENT KEY')
    assert t.recover()['recorded_delivery_closed'] and len(t.exchanges)==1
    assert t.runtime.get_doc(t.selected.doctype,t.selected.name).custom_private_key=='INVALID CURRENT KEY'


def test_wrong_prior_fence_and_semantic_rejection_cannot_create_a_new_attempt(ready):
    t=ready;t.reply=NativeResponse(400,'SYNTHETIC',json.dumps(dict(reportingStatus='NOT_REPORTED',
        validationResults=dict(status='ERROR',infoMessages=[],warningMessages=[],errorMessages=[
            dict(type='ERROR',status='ERROR',message='Synthetic validation rejection')]))).encode())
    first=t.recover();assert first['outcome']=='VALIDATION_REJECTED'
    before=attempts(t)
    for fence in (first['fence_token'],'00000000-0000-4000-8000-000000000000'):
        with pytest.raises(recovery.LegacyRecoveryError):t.recover(mode='retry',previous_attempt=first['attempt_id'],previous_fence=fence)
    assert attempts(t)==before and len(t.exchanges)==1


def test_adapter_refuses_to_run_while_an_owned_database_scope_is_open(ready):
    t=ready;invocation=recovery._prepare(t.delivery_id,REASON,runtime=t.runtime)
    with owned_worker_transaction(t.runtime):
        with pytest.raises(Exception) as caught:recovery.invoke_recovery(invocation,runtime=t.runtime)
        assert getattr(caught.value,'code',None)=='legacy_recovery_transport_binding'
    assert not t.exchanges


@pytest.mark.parametrize('pending',['write','callback'])
def test_adapter_preserves_foreign_pending_state_without_transport_commit_or_rollback(ready,pending):
    t=ready;invocation=recovery._prepare(t.delivery_id,REASON,runtime=t.runtime);commits=t.database.commits
    if pending=='write':t.database.sql('UPDATE `tabZATCA ICV Counter` SET last_issued_icv=%s WHERE name=%s',('999',t.counter.name))
    else:t.database.before_commit._functions.append(lambda:None)
    with pytest.raises(Exception) as caught:recovery.invoke_recovery(invocation,runtime=t.runtime)
    assert getattr(caught.value,'code',None)=='legacy_recovery_transport_binding'
    assert not t.exchanges and t.database.commits==commits
    if pending=='write':assert t.database.transaction_writes==1
    else:assert len(t.database.before_commit._functions)==1


@pytest.mark.parametrize('fault',['reason','receipt','index','root-pointer','review-pointer'])
def test_tampered_custody_or_slot_projection_cannot_grant_a_retry_or_acceptance(ready,fault):
    t=ready;t.recover()
    with t.connection.cursor() as cursor:
        if fault in ('reason','receipt','index'):
            field,value={'reason':('reason_ciphertext','v1.PRIVATE'),'receipt':('receipt_ciphertext','v1.PRIVATE'),
                'index':('attempt_number',99)}[fault]
            cursor.execute('UPDATE '+TABLE+' SET `'+field+'`=%s WHERE delivery_review=%s',(value,t.delivery_id))
        elif fault=='root-pointer':
            cursor.execute('UPDATE `tabZATCA Issuing Chain` SET legacy_recovery_attempt=%s WHERE name=%s',
                (attempts(t)[0]['name'],t.review_id))
        else:
            cursor.execute('UPDATE `tabZATCA Legacy Delivery Review` SET active_attempt=last_attempt WHERE name=%s',(t.delivery_id,))
    t.connection.commit();commits=t.database.commits;rows=attempts(t)
    if fault=='root-pointer':
        source=t.fresh();commits=t.database.commits
        with pytest.raises(Exception) as caught:t.prepare(source)
        assert getattr(caught.value,'code',None)=='dispatch_chain_legacy_recovery_hold'
    else:
        with pytest.raises(Exception):t.inspect()
    assert attempts(t)==rows and t.database.commits==commits and len(t.exchanges)==1


def test_missing_chain_pointer_cannot_hide_a_reserved_owner_or_start_another_original(ready):
    t=ready;first=recovery._prepare(t.delivery_id,REASON,runtime=t.runtime)
    second=target(t,1)
    record=prepare_delivery_review(t.review_id,t.source.doctype,second[0],second[1],REASON,runtime=t.runtime)
    with t.connection.cursor() as cursor:
        cursor.execute('UPDATE `tabZATCA Issuing Chain` SET legacy_recovery_attempt=NULL WHERE name=%s',(t.review_id,))
    t.connection.commit();commits=t.database.commits
    with pytest.raises(recovery.LegacyRecoveryError) as caught:
        recovery.recover_legacy_delivery_review(record['record_id'],REASON,runtime=t.runtime)
    assert caught.value.code=='legacy_recovery_owner_hold' and t.database.commits==commits and not t.exchanges
    fresh=t.fresh()
    with pytest.raises(Exception) as caught:t.prepare(fresh)
    assert getattr(caught.value,'code',None)=='dispatch_chain_legacy_recovery_hold'
    assert len(attempts(t))==1 and attempts(t)[0]['record_id']==first.reference.attempt_id


def test_conflicting_second_response_cannot_overwrite_the_first_raw_observation(ready):
    t=ready;invocation=recovery._prepare(t.delivery_id,REASON,runtime=t.runtime)
    recovery._preflight(invocation,runtime=t.runtime);response=recovery.invoke_recovery(invocation,runtime=t.runtime)
    recovery._retain(invocation,response,runtime=t.runtime)
    before=attempts(t);commits=t.database.commits
    with pytest.raises(Exception) as caught:
        recovery._retain(invocation,NativeResponse(503,'DIFFERENT',b'OTHER'),runtime=t.runtime)
    assert getattr(caught.value,'code',None)=='legacy_recovery_response_conflict'
    assert attempts(t)==before and t.database.commits==commits and len(t.exchanges)==1
