"""Actual saved-acceptance reconciliation over fixture-owned SQL/custody only."""

import json
import os
from uuid import uuid4

import pytest

from zatca_erpgulf.zatca_erpgulf import legacy_projection as projection
from zatca_erpgulf.zatca_erpgulf import native_publication
from zatca_erpgulf.zatca_erpgulf.issuance_candidate import _invoice_classification
from zatca_erpgulf.zatca_erpgulf.legacy_publication import _source_sha
from zatca_erpgulf.zatca_erpgulf.native_transport import NativeResponse
from zatca_erpgulf.zatca_erpgulf.tests.test_legacy_publication_mariadb import (
    replay, printable, boundary, materials, connections, isolated_server, tables, clearance, IDENTITY,
)
from zatca_erpgulf.zatca_erpgulf.tests.test_legacy_archive_mariadb import snapshot


pytestmark=pytest.mark.skipif(os.environ.get('ZATCA_RUN_ISOLATED_MARIADB')!='1',reason='Owned Unix SQL only')


@pytest.fixture
def ready(printable):
    t=printable
    status_storage(t)
    standard=_invoice_classification(t.xml)[1].startswith('01')
    if standard:t.reply=clearance(t)
    # Keep wire whitespace intact: bookkeeping must not reserialize the JSON.
    t.reply=NativeResponse(t.reply.http_status,t.reply.request_id,
        json.dumps(json.loads(t.reply.body),indent=3,ensure_ascii=False).encode())
    result=t.recover();t.publish()
    t.attempt_id=result['attempt_id'];t.fence=result['fence_token']
    t.project=lambda **options:projection.reconcile_legacy_acceptance(t.delivery_id,
        options.get('attempt_id',t.attempt_id),options.get('fence_token',t.fence),runtime=t.runtime)
    return t


def status_storage(t):
    """Complete only the fixture's synthetic Source schema, never an app schema."""
    with t.connection.cursor() as cursor:
        cursor.execute('ALTER TABLE `tab'+t.source.doctype+'` ADD COLUMN IF NOT EXISTS custom_zatca_status VARCHAR(140), '
            'ADD COLUMN IF NOT EXISTS custom_zatca_full_response LONGTEXT')
    t.connection.commit()


@pytest.mark.parametrize('replay',[(kind,index,source,'item-template-mixed-rates','USD',standard,IDENTITY)
    for kind,index in [('company',0),('device',2),('linked',1)] for source in ('sales','pos')
    for standard in (False,True)],indirect=True)
def test_real_local_reconciliation_updates_only_two_fields_and_preserves_receipt_and_finances(ready):
    t=ready;before=snapshot(t);commits=t.database.commits;calls=len(t.exchanges)
    digest=_source_sha(t.runtime.get_doc(t.source.doctype,t.source.name))
    result=t.project();assert result['accepted'] and result['updated']
    source=t.runtime.get_doc(t.source.doctype,t.source.name)
    assert source.custom_zatca_status==result['status'] and source.custom_zatca_full_response==t.reply.body.decode()
    after=snapshot(t)
    for row in after[t.source.doctype]:
        row['custom_zatca_status']=before[t.source.doctype][0]['custom_zatca_status']
        row['custom_zatca_full_response']=before[t.source.doctype][0]['custom_zatca_full_response']
    assert after==before and _source_sha(source)==digest
    assert t.database.commits==commits+1 and len(t.exchanges)==calls
    assert t.artifact().accepted and t.artifact().xml_bytes==t.xml
    assert not t.project()['updated'] and t.database.commits==commits+1
    t.b.request.assert_not_called();t.source.save.assert_not_called();t.source.db_set.assert_not_called()


def test_reconciliation_uses_retained_copy_after_file_key_phase_and_rollout_changes(ready):
    t=ready;t.path.unlink();t.change(t.selected,'custom_private_key','INVALID CURRENT KEY')
    t.change(t.b.company,'custom_phase_1_or_2','Phase-1');t.runtime.conf.update(zatca_native_dispatch=0,zatca_native_only=0)
    calls=len(t.exchanges)
    assert t.project()['status']=='REPORTED' and len(t.exchanges)==calls


@pytest.mark.parametrize(('replay','variant'),[((kind,index,source,'invoice-template-15','SAR',variant in (208,303),IDENTITY),variant)
    for kind,index in [('company',0),('device',2),('linked',1)] for source in ('sales','pos')
    for variant in (202,208,303,409)],indirect=['replay'])
def test_actual_reporting_duplicates_clearance_duplicates_and303_use_the_exact_final_receipt(printable,variant):
    t=printable;status_storage(t)
    if variant==208:t.reply=clearance(t,208)
    elif variant==303:
        reporting=t.reply;t.reply=NativeResponse(303,'SYNTHETIC',b'{}')
        first=t.recover();t.reply=reporting
    elif variant==409:
        t.reply=NativeResponse(409,'SYNTHETIC',json.dumps(dict(reportingStatus='NOT_REPORTED',validationResults=dict(status='ERROR',
            infoMessages=[],warningMessages=[],errorMessages=[dict(type='ERROR',status='ERROR',
                message='Invoice was already reported successfully earlier.')]))).encode())
    else:t.reply=NativeResponse(202,t.reply.request_id,t.reply.body)
    result=t.recover(**(dict(mode='fallback',previous_attempt=first['attempt_id'],previous_fence=first['fence_token'])
        if variant==303 else {}));t.publish();calls=len(t.exchanges)
    projected=projection.reconcile_legacy_acceptance(t.delivery_id,result['attempt_id'],result['fence_token'],runtime=t.runtime)
    source=t.runtime.get_doc(t.source.doctype,t.source.name)
    assert projected['status']==('CLEARED' if variant==208 else 'REPORTED')
    assert source.custom_zatca_full_response==t.reply.body.decode() and len(t.exchanges)==calls
    assert t.artifact().accepted


def test_source_and_review_locks_remain_held_until_the_atomic_bookkeeping_write(ready,monkeypatch):
    import pymysql
    t=ready;sql=t.database.sql;checked=[]
    def competing(statement,values=(),**options):
        if statement.startswith('UPDATE `tab'+t.source.doctype+'` SET custom_zatca_status='):
            other=t.connections()
            try:
                with other.cursor() as cursor:
                    for table,name in ((t.source.doctype,t.source.name),('ZATCA Legacy Delivery Review',t.delivery_id)):
                        with pytest.raises(pymysql.err.OperationalError):
                            cursor.execute('SELECT name FROM `tab'+table+'` WHERE name=%s FOR UPDATE NOWAIT',(name,))
                        checked.append(table)
            finally:other.rollback();other.close()
        return sql(statement,values,**options)
    monkeypatch.setattr(t.database,'sql',competing)
    assert t.project()['updated'] and checked==[t.source.doctype,'ZATCA Legacy Delivery Review']


@pytest.mark.parametrize('fault',['manager','source-read','source-write','company-read','review-read',
    'fiscal-drift','identity','attempt','fence','conflicting-status','missing-publication','receipt-cipher'])
def test_denied_or_changed_current_evidence_never_writes_a_status(ready,fault):
    t=ready;options={}
    if fault=='manager':t.runtime.get_roles=lambda actor:['Accounts User']
    elif fault.endswith('-read') or fault=='source-write':
        dt,op={'source-read':(t.source.doctype,'read'),'source-write':(t.source.doctype,'write'),
            'company-read':('Company','read'),'review-read':('ZATCA Legacy Delivery Review','read')}[fault]
        t.runtime.has_permission=lambda actual,operation,*,doc,user,raise_exception=True:(actual,operation)!=(dt,op)
    elif fault=='fiscal-drift':t.source.custom_private_print_note='Changed current saved field'
    elif fault=='identity':t.change(t.source,'custom_uuid',str(uuid4()))
    elif fault in ('attempt','fence'):options[{'attempt':'attempt_id','fence':'fence_token'}[fault]]=str(uuid4())
    elif fault=='conflicting-status':
        t.database.sql('UPDATE `tab'+t.source.doctype+'` SET custom_zatca_status=%s WHERE name=%s',('CLEARED',t.source.name))
        t.database.commit()
    elif fault=='missing-publication':
        t.database.sql('UPDATE `tabZATCA Legacy Delivery Review` SET publication=NULL,publication_version=NULL WHERE name=%s',(t.delivery_id,))
        t.database.commit()
    else:
        t.database.sql('UPDATE `tabZATCA Legacy Delivery Attempt` SET receipt_ciphertext=%s WHERE name=%s',('v1.INVALID',t.attempt_id))
        t.database.commit()
    before=snapshot(t);commits=t.database.commits
    with pytest.raises(Exception):t.project(**options)
    assert snapshot(t)==before and t.database.commits==commits


@pytest.mark.parametrize('status',[200,400,401,503])
def test_mutable_accepted_labels_and_invalid_or_failed_responses_cannot_be_reconciled(printable,status):
    t=printable
    status_storage(t)
    with t.connection.cursor() as cursor:
        cursor.execute('UPDATE `tab'+t.source.doctype+'` SET custom_zatca_status=%s,custom_zatca_full_response=%s WHERE name=%s',
            ('REPORTED','MUTABLE SUCCESS LOG',t.source.name))
    t.connection.commit();t.publish()
    t.reply=NativeResponse(status,'SYNTHETIC',b'{}');result=t.recover();commits=t.database.commits
    with pytest.raises(Exception):projection.reconcile_legacy_acceptance(t.delivery_id,result['attempt_id'],result['fence_token'],runtime=t.runtime)
    source=t.runtime.get_doc(t.source.doctype,t.source.name)
    assert source.custom_zatca_full_response=='MUTABLE SUCCESS LOG' and t.database.commits==commits


def test_lost_commit_ack_is_confirmed_by_exact_local_replay_without_transport(ready,monkeypatch):
    t=ready;commit=t.database.commit;calls=len(t.exchanges)
    def lost():commit();raise RuntimeError('PRIVATE ACK')
    monkeypatch.setattr(t.database,'commit',lost)
    with pytest.raises(Exception):t.project()
    monkeypatch.setattr(t.database,'commit',commit)
    assert not t.project()['updated'] and len(t.exchanges)==calls and t.artifact().accepted


@pytest.mark.parametrize('fault',['capacity','compare','readback','pending-work'])
def test_failed_storage_or_existing_transaction_cannot_acknowledge_projection(ready,monkeypatch,fault):
    t=ready;commits=t.database.commits;original_bodies=None
    if fault=='capacity':
        with t.connection.cursor() as cursor:
            cursor.execute('SELECT name,custom_zatca_full_response FROM `tab'+t.source.doctype+'`')
            original_bodies=cursor.fetchall()
            cursor.execute('UPDATE `tab'+t.source.doctype+'` SET custom_zatca_full_response=NULL')
            cursor.execute('ALTER TABLE `tab'+t.source.doctype+'` MODIFY custom_zatca_full_response VARCHAR(5)')
        t.connection.commit()
    elif fault in ('compare','readback'):
        sql=t.database.sql
        def guarded(statement,values=(),**options):
            if fault=='readback' and statement.startswith('UPDATE `tab'+t.source.doctype+'` SET custom_zatca_status='):
                values=(values[0],'WRONG READBACK',*values[2:])
            result=sql(statement,values,**options)
            return [{'changed':0}] if fault=='compare' and statement=='SELECT ROW_COUNT() AS changed' else result
        monkeypatch.setattr(t.database,'sql',guarded)
    else:t.database.sql('UPDATE `tab'+t.source.doctype+'` SET docstatus=2 WHERE name=%s',(t.source.name,))
    try:
        with pytest.raises(Exception) as caught:t.project()
        if fault=='capacity':assert caught.value.code=='native_projection_capacity'
    finally:
        if original_bodies is not None:
            with t.connection.cursor() as cursor:
                cursor.execute('ALTER TABLE `tab'+t.source.doctype+'` MODIFY custom_zatca_full_response LONGTEXT')
                cursor.executemany('UPDATE `tab'+t.source.doctype+'` SET custom_zatca_full_response=%s WHERE name=%s',
                    [(body,name) for name,body in original_bodies])
            t.connection.commit()
    assert t.database.commits==commits
    if fault=='pending-work':
        assert t.database.transaction_writes==1
        t.database.rollback()
    source=t.runtime.get_doc(t.source.doctype,t.source.name)
    assert source.get('custom_zatca_full_response') is None
