"""Actual owned legacy activation on private SQL; no fleet/delivery assertion."""

import os
import json
from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4

import pytest

from zatca_erpgulf.zatca_erpgulf.tests.test_legacy_epoch_proof_mariadb import (
    continuity, boundary, materials, connections, isolated_server, tables, open_proof,
)
from zatca_erpgulf.zatca_erpgulf.native_dispatch import read_retained_invoice
from zatca_erpgulf.zatca_erpgulf.chain_registration import ChainRegistrationError
from zatca_erpgulf.zatca_erpgulf.dispatch_store import DispatchStore
from zatca_erpgulf.zatca_erpgulf import legacy_history_audit
from zatca_erpgulf.zatca_erpgulf.worker_transaction import owned_worker_transaction
from zatca_erpgulf.zatca_erpgulf.submission_intent import source_key,validate_header,BODY as INTENT_BODY


pytestmark=pytest.mark.skipif(os.environ.get('ZATCA_RUN_ISOLATED_MARIADB')!='1',reason='Owned Unix SQL only')


@pytest.mark.parametrize('continuity',[(kind,index,count,source,'owned')
    for kind,index in [('company',0),('device',2),('linked',1)] for count in (1,27) for source in ('sales','pos')],indirect=True)
def test_actual_owned_switch_replays_and_continues_the_same_certificate_without_reset(continuity):
    t=continuity;assert open_proof(t)['seed_icv']==str(t.seed)
    before=t.database.sql('SELECT * FROM `tabZATCA ICV Counter` WHERE name=%s',(t.counter.name,),as_dict=True)
    commits=t.database.commits
    recovered=t.activate()
    assert recovered.active and recovered.activation.reused and recovered.last_icv==str(t.seed)
    assert t.database.commits==commits
    reviewed=json.loads(snapshot(t)[0]['registration_header'])
    with pytest.raises(ChainRegistrationError):
        t.review(expected_xml_sha256=reviewed['xml_sha256'],history_review_id=t.review_id,
            history_page_after='0',legacy_allocation_operation='resume')
    assert t.database.commits==commits
    source=t.fresh();t.prepare(source)
    assert read_retained_invoice(source.doctype,source.name,runtime=t.runtime).icv==str(t.seed+1)
    commits=t.database.commits
    assert t.activate().last_icv==str(t.seed+1) and t.database.commits==commits
    assert t.database.sql('SELECT * FROM `tabZATCA ICV Counter` WHERE name=%s',(t.counter.name,),as_dict=True)==before
    t.b.request.assert_not_called()


@pytest.mark.parametrize('continuity',[('company',0,1,'sales','paused')],indirect=True)
def test_superseding_review_activates_the_original_observed_unit_without_faking_genesis(continuity):
    t=continuity;root_id=t.review_id;root=json.loads(snapshot(t)[0]['registration_header'])
    t.review(expected_xml_sha256=root['xml_sha256'],history_review_id=root_id,
        history_page_after='0',legacy_allocation_operation='resume')
    reason='A fresh same-head review retaining the original observed logical unit.'
    newer=t.review(expected_xml_sha256=root['xml_sha256'],reason=reason,supersedes_review_id=root_id)
    assert newer.record_id!=root_id
    def operation(**options):
        return t.review(expected_xml_sha256=root['xml_sha256'],reason=reason,history_review_id=newer.record_id,
            history_page_after='0',**options)
    assert operation(legacy_unit_mapping=True).unit_mapping.unit_id==root_id
    operation(history_capture=True);operation(history_audit=True)
    held=operation(legacy_allocation_operation='pause').allocation_hold
    activated=operation(legacy_epoch_activation=True)
    assert activated.activation.unit_id==root_id and activated.activation.chain_id==newer.record_id
    t.review_id=newer.record_id;t.hold_id=held.hold_id
    row=t.database.sql('SELECT activation_header FROM `tabZATCA Issuing Chain` WHERE name=%s',
        (newer.record_id,),as_dict=True)[0]
    t.root_proof=json.loads(row['activation_header'])
    assert open_proof(t)['seed_icv']=='1' and t.root_proof['record_id']!=t.root_proof['unit_id']
    source=t.fresh();t.prepare(source)
    assert read_retained_invoice(source.doctype,source.name,runtime=t.runtime).icv=='2'
    assert t.database.sql('SELECT state_version,active FROM `tabZATCA Issuing Chain` WHERE name=%s',
        (root_id,),as_dict=True)==[dict(state_version=1,active=0)]
    t.b.request.assert_not_called()


def snapshot(t):
    chain=t.database.sql('SELECT * FROM `tabZATCA Issuing Chain` WHERE name=%s',(t.review_id,),as_dict=True)[0]
    unit=t.database.sql('SELECT * FROM `tabZATCA EGS Unit` WHERE name=%s',(t.review_id,),as_dict=True)[0]
    target=t.database.sql('SELECT custom_zatca_native_chain FROM `tab'+t.selected.doctype+'` WHERE name=%s',
        (t.selected.name,),as_dict=True)[0]
    return chain,unit,target


@pytest.mark.parametrize('continuity',[('company',0,27,'sales','paused')],indirect=True)
@pytest.mark.parametrize('fault',['manager','owner-read','owner-write','counter-write','chain-read','unit-read',
    'hold-read','file-read','older-source-read','older-file-read','policy-off','rollout-off','counter-active',
    'counter-position','owner-marker','owner-pih','capture-header','audit-cipher','page-cipher','current-count',
    'older-source-slot','pending-native','existing-native'])
def test_missing_or_changed_current_evidence_never_creates_partial_native_ownership(continuity,fault,request):
    t=continuity
    if fault=='manager':t.runtime.get_roles=lambda actor:[]
    elif fault.endswith('-read') or fault.endswith('-write'):
        def permitted(dt,op,*,doc,user,raise_exception=True):
            denied={'owner-read':dt==t.selected.doctype and doc.name==t.selected.name and op=='read',
                'owner-write':dt==t.selected.doctype and doc.name==t.selected.name and op=='write',
                'counter-write':dt=='ZATCA ICV Counter' and op=='write',
                'chain-read':dt=='ZATCA Issuing Chain' and op=='read',
                'unit-read':dt=='ZATCA EGS Unit' and op=='read',
                'hold-read':dt=='ZATCA Legacy Allocation Hold' and op=='read',
                'file-read':dt=='File' and op=='read',
                'older-source-read':dt==t.source.doctype and doc.name!=t.source.name and op=='read',
                'older-file-read':dt=='File' and doc.get('attached_to_name')!=t.source.name and op=='read'}
            return not denied.get(fault,False)
        t.runtime.has_permission=permitted
    elif fault in ('policy-off','rollout-off'):
        t.runtime.conf['zatca_native_only' if fault=='policy-off' else 'zatca_native_dispatch']=0
    elif fault=='pending-native':
        identifier=str(uuid4())
        def cleanup():
            with t.connection.cursor() as cursor:
                cursor.execute('DELETE FROM `tabZATCA Submission Intent` WHERE name=%s',(identifier,))
            t.connection.commit()
        request.addfinalizer(cleanup)
        with owned_worker_transaction(t.runtime) as owner:
            header=dict(record_id=identifier,source_key=source_key(t.source.doctype,t.source.name),
                source_doctype=t.source.doctype,source_name=t.source.name,company=t.source.company,actor=owner.actor,
                chain=t.review_id,intent='submit',source_sha256='a'*64,
                created_at_utc=owner.utc_now().strftime('%Y-%m-%dT%H:%M:%S.%f'))
            encoded=validate_header(header)
            owner.database.sql('INSERT INTO `tabZATCA Submission Intent` '
                '(name,record_id,source_key,source_doctype,source_name,actor,state,intent_header,intent_ciphertext) '
                'VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)',(identifier,identifier,header['source_key'],t.source.doctype,
                    t.source.name,owner.actor,'READY',encoded.decode(),
                    owner.cipher.seal(identifier,'submission-intent',encoded,INTENT_BODY)))
            owner.commit()
    else:
        with t.connection.cursor() as cursor:
            if fault.startswith('counter-'):
                key,value=('active',1) if fault=='counter-active' else ('last_issued_icv','0')
                cursor.execute('UPDATE `tabZATCA ICV Counter` SET `'+key+'`=%s WHERE name=%s',(value,t.counter.name))
            elif fault.startswith('owner-'):
                key='custom_zatca_native_chain' if fault=='owner-marker' else 'custom_pih'
                cursor.execute('UPDATE `tab'+t.selected.doctype+'` SET `'+key+'`=%s WHERE name=%s',('INVALID',t.selected.name))
            elif fault in ('capture-header','audit-cipher'):
                key='legacy_history_header' if fault=='capture-header' else 'legacy_audit_ciphertext'
                cursor.execute('UPDATE `tabZATCA Issuing Chain` SET `'+key+'`=%s WHERE name=%s',('PRIVATE',t.review_id))
            elif fault=='page-cipher':
                cursor.execute('UPDATE `tabZATCA Legacy History Page` SET page_ciphertext=%s WHERE review_id=%s',('PRIVATE',t.review_id))
            elif fault=='current-count':
                cursor.execute('DELETE FROM `tab'+t.source.doctype+'` WHERE name=%s',(t.original_names[0],))
            elif fault=='older-source-slot':
                cursor.execute('UPDATE `tab'+t.source.doctype+'` SET custom_uuid=%s WHERE name=%s',(str(uuid4()),t.original_names[0]))
            elif fault=='existing-native':
                identifier=str(uuid4())
                cursor.execute('INSERT INTO `tabZATCA Issuance` (name,record_id,chain,state) VALUES (%s,%s,%s,%s)',
                    (identifier,identifier,t.review_id,'PREPARED'))
        t.connection.commit()
    before=snapshot(t);commits=t.database.commits
    with pytest.raises(ChainRegistrationError) as caught:t.activate()
    assert not caught.value.commit_uncertain and caught.value.__context__ is None and 'PRIVATE' not in str(caught.value)
    assert caught.value.code!='registration_review_failed'
    assert snapshot(t)==before and t.database.commits==commits
    t.b.request.assert_not_called()


@pytest.mark.parametrize('continuity',[('company',0,65,'sales','paused')],indirect=True)
def test_activation_rechecks_all_pages_even_when_the_saved_audit_was_complete(continuity,monkeypatch):
    t=continuity;before=snapshot(t)[0]
    monkeypatch.setattr(legacy_history_audit,'MAX_AUDIT_PAGES',1)
    activated=t.activate();after=snapshot(t)[0]
    audit=json.loads(after['legacy_audit_header'])
    assert activated.active and audit['traversal_complete'] and audit['revision']==2 and audit['checked_sources']=='65'
    assert audit['audit_id']!=json.loads(before['legacy_audit_header'])['audit_id']
    assert after['last_icv']=='65' and after['previous_hash']==before['previous_hash']


@pytest.mark.parametrize('continuity',[('company',0,1,'sales','paused')],indirect=True)
@pytest.mark.parametrize('write',[1,2,3])
def test_failed_selector_chain_or_marker_write_rolls_back_the_refreshed_audit_too(continuity,monkeypatch,write):
    t=continuity;before=snapshot(t);commits=t.database.commits;changed=DispatchStore._changed_once;calls=[]
    def fail(store):
        changed(store);calls.append(1)
        if len(calls)==write:raise RuntimeError('PRIVATE CAS')
    with monkeypatch.context() as patch:
        patch.setattr(DispatchStore,'_changed_once',fail)
        with pytest.raises(ChainRegistrationError):t.activate()
    assert snapshot(t)==before and t.database.commits==commits
    assert t.activate().active


@pytest.mark.parametrize('continuity',[('company',0,1,'sales','paused')],indirect=True)
def test_lost_commit_ack_recovers_the_exact_activation_without_a_second_switch(continuity,monkeypatch):
    t=continuity;commit=t.database.commit
    def lost():commit();raise RuntimeError('PRIVATE ACK')
    with monkeypatch.context() as patch:
        patch.setattr(t.database,'commit',lost)
        with pytest.raises(ChainRegistrationError) as caught:t.activate()
    assert caught.value.commit_uncertain and caught.value.__context__ is None
    before=snapshot(t);commits=t.database.commits
    result=t.activate()
    assert result.active and result.activation.reused and snapshot(t)==before and t.database.commits==commits


@pytest.mark.parametrize('continuity',[(kind,index,1,'sales','paused')
    for kind,index in [('company',0),('device',2),('linked',1)]],indirect=True)
def test_competing_physical_connection_cannot_activate_behind_the_current_owner_lock(continuity,monkeypatch):
    from zatca_erpgulf.zatca_erpgulf import legacy_activation,native_registration
    from zatca_erpgulf.zatca_erpgulf.tests.test_native_owned_pipeline_mariadb import OwnedDatabase,Runtime
    from zatca_erpgulf.zatca_erpgulf.tests.test_credential_selection import Document
    from zatca_erpgulf.zatca_erpgulf.tests.test_native_registration_mariadb import REASON
    t=continuity;activate=legacy_activation.activate_reviewed_epoch;seen=[]
    reviewed=json.loads(snapshot(t)[0]['registration_header'])
    def competing():
        connection=t.connections()
        try:
            runtime=Runtime(t.runtime.original,OwnedDatabase(connection));runtime.conf.update(t.runtime.conf)
            runtime.get_roles=t.runtime.get_roles;runtime.has_permission=t.runtime.has_permission
            runtime.get_meta=t.runtime.get_meta;runtime.get_site_path=t.runtime.get_site_path
            def saved(dt,name,**kwargs):
                if dt=='Company' and type(name) is dict:name=t.b.company.name
                suffix=' FOR UPDATE NOWAIT' if kwargs.get('for_update') else ''
                row=runtime.db.sql('SELECT * FROM `tab'+dt+'` WHERE name=%s'+suffix,(name,),as_dict=True)[0]
                prototype=t.prototypes.get((dt,name))
                return Document(**((vars(prototype) if prototype else {'doctype':dt})|dict(row)))
            runtime.get_doc=saved
            with pytest.raises(ChainRegistrationError):
                native_registration.review_legacy_registration(t.source.doctype,t.source.name,t.counter.name,
                    reviewed['file_id'],runtime=runtime,translate=str,reason=REASON,
                    expected_xml_sha256=reviewed['xml_sha256'],history_review_id=t.review_id,
                    history_page_after='0',legacy_epoch_activation=True)
            return True
        finally:connection.close()
    def interleaved(*args,**kwargs):
        if not seen:
            seen.append(False)
            with ThreadPoolExecutor(max_workers=1) as pool:seen[0]=pool.submit(competing).result(timeout=10)
        return activate(*args,**kwargs)
    monkeypatch.setattr(legacy_activation,'activate_reviewed_epoch',interleaved)
    assert t.activate().active and seen==[True]
    assert t.activate().activation.reused and snapshot(t)[0]['last_icv']=='1'
    t.b.request.assert_not_called()
