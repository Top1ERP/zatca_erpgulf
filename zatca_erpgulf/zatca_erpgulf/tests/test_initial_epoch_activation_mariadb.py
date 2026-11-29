"""Actual owned first activation on private SQL with synthetic enrollment only.

No installed EGS, ERP Company, authority endpoint or fleet/CA trust is exercised.
"""

import os
from uuid import uuid4

import pytest

from zatca_erpgulf.zatca_erpgulf import initial_epoch_activation as activation
from zatca_erpgulf.zatca_erpgulf.dispatch_store import DispatchStore, DispatchStoreError
from zatca_erpgulf.zatca_erpgulf.dispatch_record_codec import DispatchRecordError
from zatca_erpgulf.zatca_erpgulf.native_identity_inventory import _legacy_unit
from zatca_erpgulf.zatca_erpgulf.worker_transaction import owned_worker_transaction
from zatca_erpgulf.zatca_erpgulf.tests.test_native_enrollment_mariadb import flow
from zatca_erpgulf.zatca_erpgulf.tests.test_native_onboarding_mariadb import target, boundary, materials, connections, isolated_server, tables, initial_activation_tables
from zatca_erpgulf.zatca_erpgulf.tests.test_native_dispatch_store_mariadb import header, BODY
from zatca_erpgulf.zatca_erpgulf.submission_intent import source_key, validate_header, BODY as INTENT_BODY


pytestmark = pytest.mark.skipif(os.environ.get('ZATCA_RUN_ISOLATED_MARIADB') != '1', reason='Fixture-owned private SQL only')
REASON = 'Synthetic first-epoch operator review.'


@pytest.fixture
def ready(flow):
    f=flow; f.request(); f.request('production/csids'); t=f.t
    initial_activation_tables(t)
    t.chain_id=f.prepared.record_id; t.flow=f
    t.activate=lambda: activation.activate_initial_epoch(t.chain_id,REASON,runtime=t.runtime,translate=lambda text:'AR:'+text)
    t.ledger=lambda: t.database.sql('SELECT * FROM `tabZATCA Issuing Chain` WHERE name=%s',(t.chain_id,),as_dict=True)[0]
    t.unit=lambda: t.database.sql('SELECT * FROM `tabZATCA EGS Unit` WHERE record_id=%s',(t.chain_id,),as_dict=True)[0]
    return t


def repository(owner):
    return DispatchStore(owner.database,storage_namespace=owner.storage_namespace,cipher=owner.cipher,owner_check=owner.owner_current)


@pytest.mark.parametrize('target',['company','device'],indirect=True)
def test_reviewed_activation_selects_one_epoch_without_generating_or_sending_an_invoice(ready):
    t=ready; before=t.ledger(); commits=t.database.commits
    result=t.activate(); current=t.ledger()
    assert result['active'] and not result['reused'] and result['last_icv']=='0' and 'AR:' in result['message']
    assert current['active_owner_key']==current['owner_key'] and t.unit()['active_epoch_id']==t.chain_id
    assert current['last_icv']=='0' and current['previous_hash']==before['previous_hash'] and current['tail_issuance'] is None
    assert current['activation_ciphertext'] and 'Synthetic' not in current['activation_ciphertext']
    assert t.database.commits==commits+1 and len(t.flow.calls)==2
    assert t.activate()['reused'] and t.database.commits==commits+1
    t.b.request.assert_not_called(); t.selected.save.assert_not_called()


def test_first_store_generation_uses_icv1_and_replay_preserves_the_current_generated_head(ready):
    t=ready; t.activate()
    with owned_worker_transaction(t.runtime) as owner:
        repo=repository(owner); chain=repo.lock_active_chain(t.ledger()['owner_key']); values=header(chain)
        values.update(company=t.b.company.name,certificate_sha256=chain['certificate_sha256'],public_key_sha256=chain['public_key_sha256'])
        repo.stage_issuance(chain,values,BODY,actor=owner.actor,occurred_at=owner.utc_now()); owner.commit()
    before=t.ledger(); result=t.activate()
    assert before['last_icv']=='1' and result['last_icv']=='1' and result['reused']
    assert t.ledger()==before and t.unit()['state_version']==1 and len(t.flow.calls)==2


def test_lost_commit_ack_recovers_the_same_activation_without_rewinding_or_replacing_it(ready,monkeypatch):
    t=ready; commit=t.database.commit
    def lost(): commit(); raise RuntimeError('PRIVATE LOST ACK')
    monkeypatch.setattr(t.database,'commit',lost)
    with pytest.raises(activation.InitialActivationError) as caught: t.activate()
    assert caught.value.commit_uncertain and caught.value.__context__ is None
    before=t.ledger(); unit=t.unit(); commits=t.database.commits
    monkeypatch.setattr(t.database,'commit',commit)
    assert t.activate()['reused'] and t.database.commits==commits and t.ledger()==before and t.unit()==unit


@pytest.mark.parametrize('fault',['legacy-counter','head','source','other-chain','manager','unit-read','owner-write','rollout'])
def test_legacy_history_or_current_permission_contradictions_prevent_first_activation(ready,fault):
    t=ready; commits=t.database.commits
    if fault=='manager': t.runtime.get_roles=lambda actor:[]
    elif fault=='rollout': t.runtime.conf['zatca_native_dispatch']=0
    elif fault in ('unit-read','owner-write'):
        t.runtime.has_permission=lambda dt,op,*,doc,user,raise_exception=True:not (fault=='unit-read' and dt=='ZATCA EGS Unit' or fault=='owner-write' and op=='write')
    else:
        with t.connection.cursor() as cursor:
            if fault=='legacy-counter': cursor.execute('INSERT INTO `tabZATCA ICV Counter` (name,issuing_unit) VALUES (%s,%s)',(str(uuid4()),_legacy_unit(t.runtime.get_doc(t.selected.doctype,t.selected.name))))
            elif fault=='head': cursor.execute('UPDATE `tabZATCA Issuing Chain` SET last_icv=%s WHERE name=%s',('1',t.chain_id))
            elif fault=='source': cursor.execute('INSERT INTO `tabSales Invoice` (name,company,custom_zatca_issuing_unit,custom_uuid) VALUES (%s,%s,%s,%s)',(str(uuid4()),t.b.company.name,'egs:'+t.chain_id,str(uuid4())))
            else: cursor.execute('INSERT INTO `tabZATCA Issuing Chain` (name,record_id,owner_key) VALUES (%s,%s,%s)',(str(uuid4()),str(uuid4()),t.ledger()['owner_key']))
        t.connection.commit()
    with pytest.raises(activation.InitialActivationError): t.activate()
    assert t.database.commits==commits and t.ledger()['active']==0 and t.unit()['active_epoch_id'] is None


def test_second_compare_failure_rolls_back_both_the_unit_selector_and_chain_activation(ready,monkeypatch):
    t=ready; changed=activation.EGSUnitStore._changed_once; calls=[]
    def fail(store):
        calls.append(1); changed(store)
        if len(calls)==2: raise RuntimeError('PRIVATE CAS')
    monkeypatch.setattr(activation.EGSUnitStore,'_changed_once',fail)
    with pytest.raises(activation.InitialActivationError): t.activate()
    assert t.ledger()['active']==0 and t.unit()['active_epoch_id'] is None and t.ledger()['activation_ciphertext'] is None


@pytest.mark.parametrize('fault',['proof','unit-pointer','chain-pointer','bare-active'])
def test_native_admission_requires_the_saved_activation_and_both_current_pointers(ready,fault):
    t=ready
    if fault!='bare-active': t.activate()
    with t.connection.cursor() as cursor:
        if fault=='proof': cursor.execute('UPDATE `tabZATCA Issuing Chain` SET activation_ciphertext=%s WHERE name=%s',('INVALID',t.chain_id))
        elif fault=='unit-pointer': cursor.execute('UPDATE `tabZATCA EGS Unit` SET active_epoch_id=NULL WHERE record_id=%s',(t.chain_id,))
        elif fault=='chain-pointer': cursor.execute('UPDATE `tabZATCA Issuing Chain` SET native_unit_id=NULL WHERE name=%s',(t.chain_id,))
        else: cursor.execute('UPDATE `tabZATCA Issuing Chain` SET active=1,active_owner_key=owner_key WHERE name=%s',(t.chain_id,))
    t.connection.commit()
    with pytest.raises((DispatchStoreError,DispatchRecordError)):
        with owned_worker_transaction(t.runtime) as owner: repository(owner).lock_active_chain(t.ledger()['owner_key'])
    with pytest.raises(activation.InitialActivationError): t.activate()


@pytest.mark.parametrize('parent',['write','callback'])
def test_activation_preserves_foreign_parent_work(ready,parent):
    t=ready; commits=t.database.commits
    if parent=='write': t.database.sql('UPDATE `tabZATCA Issuing Chain` SET state_version=state_version+1 WHERE name=%s',(t.chain_id,))
    else: t.database.before_commit._functions.append(lambda:None)
    with pytest.raises(activation.InitialActivationError) as caught: t.activate()
    assert caught.value.code=='worker_transaction_parent_state' and t.database.commits==commits
    if parent=='write': assert t.database.transaction_writes==1
    else: assert len(t.database.before_commit._functions)==1


def test_pending_authenticated_native_request_requires_review_before_first_activation(ready):
    t=ready; identity=str(uuid4()); source_name='SYNTHETIC-'+identity
    with owned_worker_transaction(t.runtime) as owner:
        h=dict(record_id=identity,source_key=source_key('Sales Invoice',source_name),source_doctype='Sales Invoice',
            source_name=source_name,company=t.b.company.name,actor=owner.actor,chain=t.chain_id,intent='submit',
            source_sha256='a'*64,created_at_utc=owner.utc_now().strftime('%Y-%m-%dT%H:%M:%S.%f'))
        encoded=validate_header(h); encrypted=owner.cipher.seal(identity,'submission-intent',encoded,INTENT_BODY)
        owner.database.sql('INSERT INTO `tabSales Invoice` (name,company) VALUES (%s,%s)',(source_name,t.b.company.name))
        owner.database.sql('INSERT INTO `tabZATCA Submission Intent` '
            '(name,record_id,source_key,source_doctype,source_name,actor,state,intent_header,intent_ciphertext) '
            'VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)',(identity,identity,h['source_key'],'Sales Invoice',source_name,owner.actor,'READY',encoded.decode(),encrypted))
        owner.commit()
    commits=t.database.commits
    with pytest.raises(activation.InitialActivationError) as caught: t.activate()
    assert caught.value.code=='initial_activation_pending_request'
    assert t.ledger()['active']==0 and t.unit()['active_epoch_id'] is None and t.database.commits==commits


def test_expired_final_certificate_cannot_be_activated_as_a_new_current_issuer(ready,monkeypatch):
    from datetime import datetime
    t=ready; sql=t.database.sql
    def clock(statement,values=(),**kwargs):
        return [{'utc_now':datetime(2036,1,1)}] if statement=='SELECT UTC_TIMESTAMP(6) AS utc_now' else sql(statement,values,**kwargs)
    monkeypatch.setattr(t.database,'sql',clock);commits=t.database.commits
    with pytest.raises(activation.InitialActivationError): t.activate()
    assert t.database.commits==commits and t.ledger()['active']==0


def test_an_interleaved_second_activation_recovers_one_committed_decision(ready,monkeypatch):
    from concurrent.futures import ThreadPoolExecutor
    from zatca_erpgulf.zatca_erpgulf.tests.test_native_owned_pipeline_mariadb import OwnedDatabase, Runtime
    from zatca_erpgulf.zatca_erpgulf.tests.test_credential_selection import Document
    t=ready; empty=activation._empty_first_epoch; seen=[]; commits=t.database.commits
    def other_connection():
        connection=t.connections()
        try:
            runtime=Runtime(t.runtime.original,OwnedDatabase(connection));runtime.conf.update(t.runtime.conf)
            runtime.get_roles=t.runtime.get_roles;runtime.has_permission=t.runtime.has_permission
            prototypes={(doc.doctype,doc.name):doc for doc in (t.b.company,t.b.device)}
            def get_doc(dt,name,**kwargs):
                suffix=' FOR UPDATE NOWAIT' if kwargs.get('for_update') else ''
                row=runtime.db.sql('SELECT * FROM `tab'+dt+'` WHERE name=%s'+suffix,(name,),as_dict=True)[0]
                doc=prototypes.get((dt,name))
                return Document(**((vars(doc) if doc else {'doctype':dt})|dict(row)))
            runtime.get_doc=get_doc
            with pytest.raises(activation.InitialActivationError):
                activation.activate_initial_epoch(t.chain_id,REASON,runtime=runtime,translate=str)
            return True
        finally: connection.close()
    def competing(*args,**kwargs):
        empty(*args,**kwargs)
        if not seen:
            # A separate physical connection/thread reaches the same saved
            # owner lock. NOWAIT must refuse it before any second activation.
            with ThreadPoolExecutor(max_workers=1) as pool:
                seen.append(pool.submit(other_connection).result(timeout=10))
    monkeypatch.setattr(activation,'_empty_first_epoch',competing)
    assert not t.activate()['reused'] and t.database.commits==commits+1
    assert t.activate()['reused'] and t.unit()['state_version']==1 and seen
