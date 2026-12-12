"""Ordinary generator, attached XML and worker consumers of real private custody."""

import inspect
import os
from contextlib import contextmanager
from unittest.mock import Mock
from uuid import uuid4

import pytest

from zatca_erpgulf.zatca_erpgulf import native_provider, native_existing_xml, legacy_projection
from zatca_erpgulf.zatca_erpgulf import sign_invoice, pos_sign, submission_intent_worker as worker
from zatca_erpgulf.zatca_erpgulf.tests.test_legacy_projection_mariadb import (
    ready, printable, replay, boundary, materials, connections, isolated_server, tables, IDENTITY, snapshot,
)
from zatca_erpgulf.zatca_erpgulf.tests.test_legacy_submission_context import ADAPTERS
from zatca_erpgulf.zatca_erpgulf.legacy_delivery_review import read_delivery_review
from zatca_erpgulf.zatca_erpgulf.native_transport import NativeResponse
from zatca_erpgulf.zatca_erpgulf.collection_intent import register_native_collection
from zatca_erpgulf.zatca_erpgulf.tests.test_submission_intent_mariadb import Callbacks
from zatca_erpgulf.zatca_erpgulf.worker_transaction import CALLBACKS


pytestmark=pytest.mark.skipif(os.environ.get('ZATCA_RUN_ISOLATED_MARIADB')!='1',reason='Owned Unix SQL only')


@pytest.fixture
def cached(ready,monkeypatch):
    t=ready;t.no_build=Mock(side_effect=AssertionError('No regeneration'))
    t.original_header=dict(read_delivery_review(t.delivery_id,runtime=t.runtime).header)
    t.normal=lambda intent='entry':native_provider._run(t.source.doctype,t.source.name,runtime=t.runtime,
        translate=str,build=t.no_build,intent=intent,source=None)
    def files(dt,*,filters,fields,order_by,limit_page_length):
        assert dt=='File' and fields==['name'] and order_by=='name asc' and limit_page_length==2
        urls=filters['file_url'][1]
        return t.database.sql('SELECT name FROM `tabFile` WHERE attached_to_doctype=%s AND attached_to_name=%s '
            'AND file_url IN ('+','.join('%s' for _ in urls)+') ORDER BY name LIMIT 2',
            (filters['attached_to_doctype'],filters['attached_to_name'],*urls),as_dict=True)
    monkeypatch.setattr(t.runtime,'get_all',files,raising=False)
    t.existing=lambda **options:native_existing_xml.maybe_process_native_existing_xml(t.source.doctype,t.source.name,
        options.pop('path',t.file_doc.file_url),runtime=t.runtime,translate=str,**options)
    t.runtime.get_roles=lambda actor:['Accounts User']
    t.runtime.has_permission=lambda dt,operation,*,doc,user,raise_exception=True:(
        dt in ('Sales Invoice','POS Invoice') and operation in ('read','write') or dt in ('Company','File') and operation=='read')
    return t


@pytest.mark.parametrize('replay',[(kind,index,source,'item-template-mixed-rates','USD',standard,IDENTITY)
    for kind,index in [('company',0),('device',2),('linked',1)] for source in ('sales','pos') for standard in (False,True)],indirect=True)
def test_normal_source_writer_reuses_acceptance_without_operator_record_access_or_new_native_identity(cached):
    t=cached;before=snapshot(t);calls=len(t.exchanges)
    result=t.normal()
    assert result['status']=='SUCCESS' and result['accepted'] and result['origin']=='RECONCILED_LEGACY'
    assert 'issuance_id' not in result and result['legacy_delivery_review_id']==t.delivery_id
    assert t.runtime.get_doc(t.source.doctype,t.source.name).custom_zatca_full_response==t.reply.body.decode()
    after=snapshot(t)
    for row in after[t.source.doctype]:
        row['custom_zatca_status']=before[t.source.doctype][0]['custom_zatca_status']
        row['custom_zatca_full_response']=before[t.source.doctype][0]['custom_zatca_full_response']
    assert after==before and len(t.exchanges)==calls and t.normal()['accepted']
    t.no_build.assert_not_called();t.b.request.assert_not_called()


@pytest.mark.parametrize('replay',[(kind,index,source,'invoice-template-15','SAR',False,IDENTITY)
    for kind,index in [('company',0),('device',2),('linked',1)] for source in ('sales','pos')],indirect=True)
def test_actual_sales_and_pos_generated_api_returns_the_saved_result(cached,monkeypatch):
    t=cached;module=sign_invoice if t.source.doctype=='Sales Invoice' else pos_sign
    monkeypatch.setattr(module,'frappe',t.runtime);monkeypatch.setattr(module,'_',str);calls=len(t.exchanges)
    result=inspect.unwrap(module.zatca_call)(t.source.name,company_abbr='IGNORED',source_doc={'name':'UNTRUSTED'})
    assert result['accepted'] and result['origin']=='RECONCILED_LEGACY' and len(t.exchanges)==calls


@pytest.mark.parametrize('change',['key','rollout','owner-marker','old-file'])
def test_ordinary_accepted_reuse_does_not_depend_on_current_signing_or_legacy_routing_settings(cached,change):
    t=cached;calls=len(t.exchanges)
    if change=='key':t.change(t.selected,'custom_private_key','INVALID CURRENT KEY')
    elif change=='rollout':t.runtime.conf.update(zatca_native_dispatch=0,zatca_native_only=0)
    elif change=='owner-marker':t.change(t.selected,'custom_zatca_native_chain',None)
    else:t.path.unlink()
    assert t.normal()['accepted'] and len(t.exchanges)==calls


def test_phase_one_policy_skips_cached_submission_without_phase_two_validation(cached):
    t=cached;t.change(t.b.company,'custom_phase_1_or_2','Phase-1');commits=t.database.commits
    assert t.normal()==dict(status='SKIPPED',accepted=False,reason='company_policy_changed')
    assert t.database.commits==commits


@pytest.mark.parametrize('fault',['source-write','company-read','fiscal','identity','receipt','publication'])
def test_corrupt_or_denied_cached_evidence_never_falls_through_to_generation(cached,fault):
    t=cached
    if fault in ('source-write','company-read'):
        denied=(t.source.doctype,'write') if fault=='source-write' else ('Company','read')
        t.runtime.has_permission=lambda dt,operation,*,doc,user,raise_exception=True:(dt,operation)!=denied
    elif fault=='fiscal':t.source.custom_private_print_note='CHANGED SOURCE'
    elif fault=='identity':t.change(t.source,'custom_uuid',str(uuid4()))
    elif fault=='receipt':
        t.database.sql('UPDATE `tabZATCA Legacy Delivery Attempt` SET receipt_ciphertext=%s WHERE name=%s',('v1.INVALID',t.attempt_id));t.database.commit()
    else:
        t.database.sql('UPDATE `tabZATCA Legacy Publication` SET xml_ciphertext=%s',('v1.INVALID',));t.database.commit()
    commits=t.database.commits
    if fault=='identity':
        result=t.normal();assert result['status']=='REVIEW' and not result['accepted']
    else:
        with pytest.raises(Exception):t.normal()
    assert t.database.commits==commits;t.no_build.assert_not_called()


@pytest.mark.parametrize('outcome',['no-publication','generated','rejected','unknown'])
def test_known_historical_holds_return_review_instead_of_an_ordinary_resend(printable,outcome):
    t=printable
    if outcome!='no-publication':t.publish()
    if outcome in ('rejected','unknown'):
        t.reply=NativeResponse(400 if outcome=='rejected' else 503,'SYNTHETIC',b'{}');t.recover()
    never=Mock(side_effect=AssertionError('Never regenerate'));calls=len(t.exchanges);commits=t.database.commits
    result=native_provider._run(t.source.doctype,t.source.name,runtime=t.runtime,translate=lambda text:'AR:'+text,
        build=never,intent='entry',source=None)
    assert result['status']=='REVIEW' and not result['accepted'] and result['message']=='AR:'+legacy_projection.CACHED_REVIEW
    assert t.database.commits==commits and len(t.exchanges)==calls;never.assert_not_called()


def test_attached_xml_matches_the_source_authorized_original_before_cached_projection(cached):
    t=cached;calls=len(t.exchanges)
    assert t.existing()['accepted'] and len(t.exchanges)==calls


@pytest.mark.parametrize(('replay','adapter_index','wrapper'),[
    ((kind,index,source,'invoice-template-15','SAR',False,IDENTITY),n,wrapper)
    for n,(_module,_api,_wrapper,source,requires,_timeout) in enumerate(ADAPTERS)
    for kind,index in [('company',0),('device',2),('linked',1)] if not (requires and kind=='company')
    for wrapper in (False,True)],indirect=['replay'])
def test_all_eight_attached_xml_api_entries_return_the_bound_historical_result(cached,monkeypatch,adapter_index,wrapper):
    t=cached;module,api,wrapper_name,*_rest=ADAPTERS[adapter_index]
    monkeypatch.setattr(module,'frappe',t.runtime);monkeypatch.setattr(module,'_',str)
    current=t.runtime.get_doc(t.source.doctype,t.source.name);calls=len(t.exchanges)
    if wrapper:result=getattr(module,wrapper_name)(current,t.file_doc.file_url,t.source.name)
    else:result=getattr(module,api)(t.original_header['invoice_uuid'],t.original_header['invoice_hash'],str(t.path),t.source.name,current)
    assert result['status']=='SUCCESS' and result['accepted'] and result['origin']=='RECONCILED_LEGACY'
    assert 'issuance_id' not in result and len(t.exchanges)==calls


@pytest.mark.parametrize('fault',['identity','bytes','path','file-read'])
def test_attached_xml_mismatch_cannot_borrow_a_cached_acceptance(cached,fault):
    t=cached;options={}
    if fault=='identity':options['supplied_identity']=(str(uuid4()),'INVALID')
    elif fault=='bytes':t.path.write_bytes(t.xml+b' ')
    elif fault=='path':options['path']='https://outside.invalid/invoice.xml'
    else:t.runtime.has_permission=lambda dt,operation,*,doc,user,raise_exception=True:dt!='File'
    commits=t.database.commits
    with pytest.raises(Exception):t.existing(**options)
    assert t.database.commits==commits


@contextmanager
def collection_parent(t,monkeypatch):
    """One borrowed callback harness for accepted and held historical cases."""
    t.runtime.enqueue=Mock()
    for event in CALLBACKS:setattr(t.database,event,Callbacks())
    commit,rollback=t.database.commit,t.database.rollback
    def parent_commit():
        t.database.before_rollback.reset();t.database.after_rollback.reset()
        t.database.before_commit.run();commit();t.database.after_commit.run()
    def parent_rollback():
        t.database.before_rollback.run();rollback();t.database.after_rollback.run()
        t.database.before_commit.reset();t.database.after_commit.reset()
    monkeypatch.setattr(t.database,'commit',parent_commit);monkeypatch.setattr(t.database,'rollback',parent_rollback)
    t.runtime.has_permission=lambda dt,operation,*,doc,user,raise_exception=True:(
        dt in ('Sales Invoice','POS Invoice') and operation in ('read','write')
        or dt in ('Company','ZATCA Multiple Setting','File') and operation=='read')
    with t.connection.cursor() as cursor:
        for table in ('ZATCA Issuance','ZATCA Submission Intent'):
            cursor.execute('CREATE INDEX IF NOT EXISTS source_history ON `tab'+table+'` (source_name)')
        cursor.execute('CREATE TABLE IF NOT EXISTS `tabUser` (name VARCHAR(140) PRIMARY KEY,enabled INT) ENGINE=InnoDB')
        cursor.execute('INSERT INTO `tabUser` VALUES (%s,1) ON DUPLICATE KEY UPDATE enabled=1',(t.runtime.session.user,))
    commit()
    t.collect=lambda:register_native_collection(t.runtime.get_doc(t.source.doctype,t.source.name),
        runtime=t.runtime,translate=str,intent='manual')
    t.execute=lambda identifier:worker.run_submission_intent(identifier,runtime=t.runtime,translate=str,build=t.no_build)
    yield t
    rollback()
    for event in CALLBACKS:getattr(t.database,event).reset()


@pytest.fixture
def collected(cached,monkeypatch):
    with collection_parent(cached,monkeypatch) as t:
        yield t


@pytest.mark.parametrize('replay',[(kind,index,source,'invoice-template-15','SAR',False,IDENTITY)
    for kind,index in [('company',0),('device',2),('linked',1)] for source in ('sales','pos')],indirect=True)
def test_ordinary_registered_collection_worker_reuses_reviewed_acceptance_with_its_current_claim(collected):
    t=collected;calls=len(t.exchanges);request=t.collect()
    assert request['status']=='DEFERRED' and not request['accepted']
    t.database.commit();result=t.execute(request['request_id'])
    assert result['status']=='COMPLETE' and result['operation_status']=='SUCCESS' and len(t.exchanges)==calls
    t.no_build.assert_not_called()


def test_revoked_collection_claim_cannot_project_a_cached_result(collected):
    from zatca_erpgulf.zatca_erpgulf.submission_intent_retirement import retire_unissued_intent
    from zatca_erpgulf.zatca_erpgulf.submission_intent import execution_context
    t=collected;request=t.collect();t.database.commit()
    header,fence,state=worker._claim(t.runtime,request['request_id']);assert state=='RUNNING'
    t.runtime.get_roles=lambda actor:['System Manager']
    retire_unissued_intent(request['request_id'],'RUNNING',fence,runtime=t.runtime)
    commits=t.database.commits
    with execution_context(t.runtime,header,fence):
        with pytest.raises(Exception):t.normal('manual')
    assert t.database.commits==commits;t.no_build.assert_not_called()
