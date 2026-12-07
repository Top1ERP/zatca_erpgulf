"""Actual capture-to-review custody on private Unix SQL; no sender or receipt."""

import base64
import json
import os
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import Mock

import pytest

from zatca_erpgulf.zatca_erpgulf import legacy_delivery_review as service
from zatca_erpgulf.zatca_erpgulf.legacy_delivery_codec import DOCTYPE, TABLE
from zatca_erpgulf.zatca_erpgulf.dispatch_record_codec import DispatchRecordCipher, DispatchRecordError
from zatca_erpgulf.zatca_erpgulf.dispatch_store import DispatchStoreError
from zatca_erpgulf.zatca_erpgulf.chain_registration import ChainRegistrationError
from zatca_erpgulf.zatca_erpgulf.worker_transaction import WorkerTransactionError
from zatca_erpgulf.zatca_erpgulf.tests.test_legacy_epoch_proof_mariadb import (
    continuity, boundary, materials, connections, isolated_server, tables,
)
from zatca_erpgulf.zatca_erpgulf.tests.test_legacy_archive_mariadb import target, snapshot
from zatca_erpgulf.zatca_erpgulf.tests.test_credential_selection import Document


pytestmark = pytest.mark.skipif(os.environ.get('ZATCA_RUN_ISOLATED_MARIADB') != '1', reason='Owned Unix SQL only')
REASON = 'Local review only; the old transport outcome is unknown.'


def prepare(t, selection=None, reason=REASON):
    name, file_id, _path = selection or target(t)
    return service.prepare_delivery_review(t.review_id,t.source.doctype,name,file_id,reason,runtime=t.runtime)


def records(t):
    return t.database.sql('SELECT * FROM '+TABLE+' WHERE review_id=%s ORDER BY name',(t.review_id,),as_dict=True)


@pytest.mark.parametrize('continuity', [(kind,index,3,source,mode)
    for kind,index in [('company',0),('device',2),('linked',1)] for source in ('sales','pos')
    for mode in ('paused','owned')],indirect=True)
def test_atomic_review_replays_exact_request_without_key_file_or_fiscal_changes(continuity):
    t=continuity; selected=target(t); original=selected[2].read_bytes(); before=snapshot(t); commits=t.database.commits
    selected[2].unlink();t.path.unlink()
    t.change(t.selected,'custom_private_key','INVALID CURRENT KEY')
    t.runtime.conf.update(zatca_native_dispatch=0,zatca_native_only=0)
    from zatca_erpgulf.zatca_erpgulf.credential_material import NATIVE_CREDENTIAL_FIELDS
    keys=(*NATIVE_CREDENTIAL_FIELDS,'custom_pih','custom_zatca_icv_counter','custom_zatca_native_chain')
    owner_before={key:t.runtime.get_doc(t.selected.doctype,t.selected.name).get(key) for key in keys}
    first=prepare(t,selected)
    assert not first['reused'] and first['outcome']=='UNCONFIRMED' and t.database.commits==commits+1
    current=records(t); assert len(current)==1 and REASON not in current[0]['request_ciphertext']
    retained=service.read_delivery_review(first['record_id'],runtime=t.runtime)
    request=json.loads(retained.request_bytes)
    assert base64.b64decode(request['invoice'],validate=True)==original
    assert request['uuid']==retained.header['invoice_uuid'] and request['invoiceHash']==retained.header['invoice_hash']
    assert retained.header['initial_outcome']=='UNCONFIRMED' and retained.header['icv']=='1'
    assert retained.header['source_name']==selected[0] and not hasattr(retained,'accepted')
    assert 'PRIVATE' not in repr(retained)
    replay=prepare(t,selected)
    assert replay['reused'] and replay['record_id']==first['record_id'] and records(t)==current
    assert t.database.commits==commits+1 and snapshot(t)==before
    assert {key:t.runtime.get_doc(t.selected.doctype,t.selected.name).get(key) for key in keys}==owner_before
    t.source.save.assert_not_called();t.source.db_set.assert_not_called();t.b.request.assert_not_called()


@pytest.mark.parametrize('continuity',[('company',0,3,'sales','owned')],indirect=True)
@pytest.mark.parametrize('denial',['manager','source-write','unit','owner','root-file','sibling-source','sibling-file'])
def test_permissions_precede_request_custody_and_cannot_create_a_partial_record(continuity,monkeypatch,denial):
    t=continuity;selected=target(t);sibling=target(t,1)
    if denial=='manager':t.runtime.get_roles=lambda actor:[]
    def permission(dt,op,*,doc,user,raise_exception=True):
        return not (denial=='source-write' and op=='write' or denial=='unit' and dt=='ZATCA EGS Unit'
            or denial=='owner' and (dt,doc.name)==(t.selected.doctype,t.selected.name)
            or denial=='root-file' and dt=='File' and doc.name==t.file_doc.name
            or denial=='sibling-source' and (dt,doc.name)==(t.source.doctype,sibling[0])
            or denial=='sibling-file' and (dt,doc.name)==('File',sibling[1]))
    t.runtime.has_permission=permission
    opened=[];original=DispatchRecordCipher.open
    def opening(cipher,identifier,kind,header,body):
        opened.append(kind);return original(cipher,identifier,kind,header,body)
    monkeypatch.setattr(DispatchRecordCipher,'open',opening)
    commits=t.database.commits
    with pytest.raises((DispatchStoreError,ChainRegistrationError)):prepare(t,selected)
    assert not records(t) and t.database.commits==commits and 'legacy-delivery-review' not in opened
    if denial in ('manager','source-write','root-file'):assert 'chain-registration' not in opened


def test_lost_commit_ack_recovers_the_same_record_without_a_new_request(continuity,monkeypatch):
    t=continuity;commit=t.database.commit
    def lost():commit();raise RuntimeError('PRIVATE ACK')
    monkeypatch.setattr(t.database,'commit',lost)
    with pytest.raises(WorkerTransactionError) as caught:prepare(t)
    assert caught.value.commit_uncertain and len(records(t))==1
    existing=records(t)[0];monkeypatch.setattr(t.database,'commit',commit)
    commits=t.database.commits;result=prepare(t)
    assert result['reused'] and result['record_id']==existing['name']
    assert t.database.commits==commits and records(t)==[existing]


@pytest.mark.parametrize('fault',['cipher','header','index','outcome','unit-cipher','capture-cipher'])
def test_corrupt_custody_or_labels_hold_without_source_repair(continuity,fault):
    t=continuity;saved=prepare(t);before=snapshot(t)
    with t.connection.cursor() as cursor:
        if fault in ('cipher','header','index','outcome'):
            field,value={'cipher':('request_ciphertext','v1.PRIVATE'),'header':('header','{}'),
                'index':('icv','999'),'outcome':('initial_outcome','REPORTED')}[fault]
            cursor.execute('UPDATE '+TABLE+' SET `'+field+'`=%s WHERE name=%s',(value,saved['record_id']))
        elif fault=='unit-cipher':
            cursor.execute('UPDATE `tabZATCA EGS Unit` SET identity_ciphertext=%s WHERE owner_key=%s',
                ('v1.PRIVATE',before['ZATCA Issuing Chain'][0]['owner_key']))
        else:
            cursor.execute('UPDATE `tabZATCA Legacy History Page` SET page_ciphertext=%s WHERE review_id=%s',
                ('v1.PRIVATE',t.review_id))
    t.connection.commit();commits=t.database.commits;damaged=snapshot(t);rows=records(t)
    with pytest.raises((DispatchStoreError,DispatchRecordError,ChainRegistrationError)):
        service.read_delivery_review(saved['record_id'],runtime=t.runtime)
    assert t.database.commits==commits and snapshot(t)==damaged and records(t)==rows


@pytest.mark.parametrize('fault',['reason','route'])
def test_changed_preparation_never_overwrites_its_original_review(continuity,fault):
    t=continuity;prepare(t);before=records(t);commits=t.database.commits
    if fault=='route':t.b.company.custom_production_url='https://changed.invalid/core/'
    with pytest.raises(DispatchStoreError):prepare(t,reason='Other reason' if fault=='reason' else REASON)
    assert records(t)==before and t.database.commits==commits


def test_cancellation_and_mutable_success_fields_do_not_relabel_saved_review_as_accepted(continuity):
    t=continuity;saved=prepare(t);initial=service.read_delivery_review(saved['record_id'],runtime=t.runtime)
    t.change(t.source,'docstatus',2)
    with t.connection.cursor() as cursor:
        cursor.execute('UPDATE `tab'+t.source.doctype+'` SET custom_zatca_status=%s,custom_zatca_full_response=%s WHERE name=%s',
            ('REPORTED','{"reportingStatus":"REPORTED"}',t.source.name))
    t.connection.commit()
    read=service.read_delivery_review(saved['record_id'],runtime=t.runtime)
    assert read.request_bytes==initial.request_bytes and read.header['source_docstatus']==1
    assert read.header['initial_outcome']=='UNCONFIRMED' and len(records(t))==1


@pytest.mark.parametrize('parent',['write','callback'])
def test_foreign_pending_state_is_neither_committed_nor_rolled_back(continuity,parent):
    t=continuity;commits=t.database.commits
    if parent=='write':t.database.sql('UPDATE `tabZATCA ICV Counter` SET last_issued_icv=%s WHERE name=%s',('999',t.counter.name))
    else:t.database.before_commit._functions.append(lambda:None)
    with pytest.raises(WorkerTransactionError,match='parent_state'):prepare(t)
    assert not records(t) and t.database.commits==commits
    if parent=='write':assert t.database.transaction_writes==1
    else:assert len(t.database.before_commit._functions)==1


@pytest.mark.parametrize('denial',['record','source','unit','file'])
def test_current_read_denial_precedes_private_recovery_body_decryption(continuity,monkeypatch,denial):
    t=continuity;saved=prepare(t);opened=[];original=DispatchRecordCipher.open
    def permission(dt,op,*,doc,user,raise_exception=True):
        return op=='read' and not (denial=='record' and dt==DOCTYPE or denial=='source' and dt==t.source.doctype
            or denial=='unit' and dt=='ZATCA EGS Unit' or denial=='file' and dt=='File')
    t.runtime.has_permission=permission
    def opening(cipher,identifier,kind,header,body):
        opened.append(kind);return original(cipher,identifier,kind,header,body)
    monkeypatch.setattr(DispatchRecordCipher,'open',opening)
    commits=t.database.commits
    with pytest.raises((ChainRegistrationError,DispatchStoreError)):
        service.read_delivery_review(saved['record_id'],runtime=t.runtime)
    assert 'legacy-delivery-review' not in opened and t.database.commits==commits


@pytest.mark.parametrize('index',['delivery_key','invoice_key'])
def test_missing_identity_uniqueness_is_not_repaired_implicitly(continuity,index):
    t=continuity
    with t.connection.cursor() as cursor:cursor.execute('ALTER TABLE '+TABLE+' DROP INDEX `'+index+'`')
    try:
        commits=t.database.commits
        with pytest.raises(DispatchStoreError,match='legacy_delivery_storage_index'):prepare(t)
        assert not records(t) and t.database.commits==commits
    finally:
        with t.connection.cursor() as cursor:cursor.execute('ALTER TABLE '+TABLE+' ADD UNIQUE INDEX `'+index+'` (`'+index+'`)')


def test_failed_readback_rolls_back_the_review_and_preserves_every_fiscal_slot(continuity,monkeypatch):
    t=continuity;before=snapshot(t);commits=t.database.commits
    with monkeypatch.context() as patch:
        patch.setattr(service.LegacyDeliveryReviewStore,'open',Mock(side_effect=DispatchStoreError('synthetic_readback_failure')))
        with pytest.raises(DispatchStoreError,match='synthetic_readback_failure'):prepare(t)
    assert not records(t) and t.database.commits==commits and snapshot(t)==before
    assert not prepare(t)['reused'] and len(records(t))==1


def test_saved_review_and_mutable_reported_label_do_not_unlock_real_renewal(continuity,monkeypatch):
    from zatca_erpgulf.zatca_erpgulf import native_renewal,renewal_pause,renewal_request
    from zatca_erpgulf.zatca_erpgulf.tests.test_renewal_source_company_mariadb import configure
    t=continuity;prepare(t);configure(t)
    t.change(t.selected,'custom_otp','123456')
    with t.connection.cursor() as cursor:
        cursor.execute('UPDATE `tab'+t.source.doctype+'` SET custom_zatca_status=%s WHERE name=%s',('REPORTED',t.source.name))
    t.connection.commit()
    pending=native_renewal.prepare_renewal(t.review_id,REASON,runtime=t.runtime)
    renewal_pause.transition_local_pause(pending.record_id,'pause',runtime=t.runtime,translate=str)
    invoke=Mock(side_effect=AssertionError('No transport'))
    monkeypatch.setattr(renewal_request,'invoke_renewal_request',invoke)
    before=records(t);commits=t.database.commits
    with pytest.raises(native_renewal.NativeRenewalError) as caught:
        renewal_request.request_native_renewal(pending.record_id,runtime=t.runtime,translate=str)
    # The complete prefix census now gives the precise unresolved-delivery
    # refusal. A saved local review or mutable status is still no receipt.
    assert caught.value.code=='renewal_activation_legacy_delivery_open'
    assert records(t)==before and t.database.commits==commits
    invoke.assert_not_called();t.b.request.assert_not_called()


def test_competing_connection_cannot_create_another_review_and_later_reuses_it(continuity,monkeypatch):
    import pymysql
    from zatca_erpgulf.zatca_erpgulf.tests.test_native_owned_pipeline_mariadb import OwnedDatabase,Runtime
    t=continuity;insert=service.LegacyDeliveryReviewStore.insert;contended=[];selection=target(t)
    def contender():
        connection=t.connections()
        try:
            runtime=Runtime(t.runtime.original,OwnedDatabase(connection));runtime.conf.update(t.runtime.conf)
            runtime.get_roles=lambda actor:['System Manager']
            runtime.has_permission=lambda dt,op,*,doc,user,raise_exception=True:True
            def saved(dt,name,**kwargs):
                suffix=' FOR UPDATE NOWAIT' if kwargs.get('for_update') else ''
                row=runtime.db.sql('SELECT * FROM `tab'+dt+'` WHERE name=%s'+suffix,(name,),as_dict=True)[0]
                prototype=t.prototypes.get((dt,name))
                return Document(**((vars(prototype) if prototype is not None else {'doctype':dt})|dict(row)))
            runtime.get_doc=saved;name,file_id,_path=selection
            with pytest.raises((DispatchStoreError,pymysql.err.OperationalError)) as caught:
                service.prepare_delivery_review(t.review_id,t.source.doctype,name,file_id,REASON,runtime=runtime)
            assert getattr(caught.value,'code',None)=='dispatch_store_busy' or caught.value.args[0]==1205
            assert runtime.db.commits==0
            return True
        finally:connection.close()
    def competing(store,*args,**kwargs):
        insert(store,*args,**kwargs)
        if not contended:
            with ThreadPoolExecutor(max_workers=1) as pool:contended.append(pool.submit(contender).result(timeout=10))
    monkeypatch.setattr(service.LegacyDeliveryReviewStore,'insert',competing)
    first=prepare(t);assert contended==[True] and len(records(t))==1
    assert prepare(t)['record_id']==first['record_id'] and len(records(t))==1
