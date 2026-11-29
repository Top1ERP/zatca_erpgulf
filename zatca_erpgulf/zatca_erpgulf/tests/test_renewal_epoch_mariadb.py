"""Inactive successor admission with synthetic CA/HTTP and private Unix SQL.

No renewal sender, installed site, authority call or epoch activation is used.
"""

import os
from datetime import timezone
from uuid import uuid4

import pytest

from zatca_erpgulf.zatca_erpgulf.dispatch_record_codec import DispatchRecordError
from zatca_erpgulf.zatca_erpgulf.dispatch_store import DispatchStoreError
from zatca_erpgulf.zatca_erpgulf.native_renewal import NativeRenewalError
from zatca_erpgulf.zatca_erpgulf.renewal_exchange import RenewalExchangeStore
from zatca_erpgulf.zatca_erpgulf.renewal_response_review import review_retained_renewal
from zatca_erpgulf.zatca_erpgulf.worker_transaction import owned_worker_transaction
from zatca_erpgulf.zatca_erpgulf.tests.test_renewal_exchange_mariadb import paused, prepared, chain, active, flow, target, boundary, materials, connections, isolated_server, tables


pytestmark=pytest.mark.skipif(os.environ.get('ZATCA_RUN_ISOLATED_MARIADB')!='1',reason='Fixture-owned private Unix SQL only')


def epoch(t):
    pointer=t.renewals()[0]['candidate_epoch_id']
    return t.database.sql('SELECT * FROM `tabZATCA Issuing Chain` WHERE name=%s',(pointer,),as_dict=True)[0]


def unit(t):
    return t.database.sql('SELECT * FROM `tabZATCA EGS Unit` WHERE record_id=%s',(t.chain_id,),as_dict=True)[0]


def retained(t,status=200):
    request,_=t.reserve();response=t.response(status);t.retain(request,response)
    return request,response


@pytest.mark.parametrize('target',['company','device'],indirect=True)
def test_renewed_certificate_gets_one_inactive_successor_under_the_existing_unit(paused):
    t=paused;retained(t);old=chain(t);before=unit(t)
    result=review_retained_renewal(t.pending.record_id,runtime=t.runtime,translate=str);candidate=epoch(t)
    assert result['candidate_epoch_id']==candidate['record_id'] and result['candidate_active'] is False
    assert candidate['record_id']!=t.chain_id and candidate['native_unit_id']==t.chain_id
    assert candidate['previous_epoch_chain']==t.chain_id and candidate['epoch_number']==2
    assert candidate['registration_kind']=='RENEWED_CSID' and candidate['certificate_sha256']!=old['certificate_sha256']
    assert candidate['active']==0 and candidate['active_owner_key'] is None and candidate['last_icv']=='0'
    assert candidate['previous_hash'] is None and candidate['tail_issuance'] is None
    assert candidate['registration_ciphertext'] and 'PRIVATE' not in str(result)
    assert chain(t)==old and unit(t)==before and before['active_epoch_id']==t.chain_id
    saved=t.runtime.get_doc(t.selected.doctype,t.selected.name)
    assert all(saved.get(key)==value for key,value in t.old_values.items())
    commits=t.database.commits
    replay=review_retained_renewal(t.pending.record_id,runtime=t.runtime,translate=str)
    assert replay['reused'] and replay['candidate_epoch_id']==candidate['record_id'] and t.database.commits==commits
    with owned_worker_transaction(t.runtime) as owner:
        store=RenewalExchangeStore(owner)
        saved=store.lock_recorded_chain(candidate['record_id'],candidate['owner_key'])
        assert saved['previous_hash'] is None
        with pytest.raises(DispatchStoreError):store._require_active(saved)
    from zatca_erpgulf.zatca_erpgulf.initial_epoch_activation import activate_initial_epoch,InitialActivationError
    with pytest.raises(InitialActivationError):
        activate_initial_epoch(candidate['record_id'],'A successor is not an initial enrollment.',runtime=t.runtime,translate=str)
    assert chain(t)==old and unit(t)==before and epoch(t)==candidate and t.database.commits==commits
    assert len(t.flow.calls)==t.initial_calls;t.b.request.assert_not_called()


def test_compliance428_cannot_register_a_production_epoch(paused):
    t=paused;retained(t,428);t.admit()
    assert t.renewals()[0]['candidate_epoch_id'] is None
    assert t.database.sql('SELECT COUNT(*) AS n FROM `tabZATCA Issuing Chain` WHERE previous_epoch_chain=%s',
        (t.chain_id,),as_dict=True)[0]['n']==0


def test_candidate_and_final_state_roll_back_together_but_the_exact_receipt_survives(paused,monkeypatch):
    t=paused;request,response=retained(t);before=chain(t);before_unit=unit(t)
    changed=RenewalExchangeStore._changed_once
    def failed(store):changed(store);raise RuntimeError('PRIVATE FINAL CAS')
    with monkeypatch.context() as patch:
        patch.setattr(RenewalExchangeStore,'_changed_once',failed)
        with pytest.raises(RuntimeError):t.admit()
    assert t.renewals()[0]['state']=='RENEWAL_RESPONSE' and t.renewals()[0]['candidate_epoch_id'] is None
    assert t.database.sql('SELECT COUNT(*) AS n FROM `tabZATCA Issuing Chain` WHERE previous_epoch_chain=%s',
        (t.chain_id,),as_dict=True)[0]['n']==0
    assert chain(t)==before and unit(t)==before_unit
    with owned_worker_transaction(t.runtime) as owner:
        assert RenewalExchangeStore(owner).open_attempt(request['record_id'])[3]==response.body
    assert not t.admit()[1] and epoch(t)['active']==0


@pytest.mark.parametrize('fault',['pointer-missing','pointer-old','deleted','ciphertext','header','unit','predecessor','active','seed','certificate'])
def test_partial_or_corrupt_successor_cannot_be_reconstructed_by_response_review(paused,fault):
    t=paused;retained(t);t.admit();candidate=epoch(t);old=chain(t);commits=t.database.commits
    with t.connection.cursor() as cursor:
        if fault=='pointer-missing':cursor.execute('UPDATE `tabZATCA CSID Renewal` SET candidate_epoch_id=NULL WHERE name=%s',(t.pending.record_id,))
        elif fault=='pointer-old':cursor.execute('UPDATE `tabZATCA CSID Renewal` SET candidate_epoch_id=%s WHERE name=%s',(t.chain_id,t.pending.record_id))
        elif fault=='deleted':cursor.execute('DELETE FROM `tabZATCA Issuing Chain` WHERE name=%s',(candidate['record_id'],))
        else:
            column,value={'ciphertext':('registration_ciphertext','INVALID'),'header':('registration_header','{}'),
                'unit':('native_unit_id',str(uuid4())),'predecessor':('previous_epoch_chain',str(uuid4())),
                'active':('active',1),'seed':('previous_hash','INFERRED-SEED'),'certificate':('certificate_sha256','f'*64)}[fault]
            cursor.execute('UPDATE `tabZATCA Issuing Chain` SET `'+column+'`=%s WHERE name=%s',(value,candidate['record_id']))
    t.connection.commit()
    with pytest.raises((DispatchStoreError,DispatchRecordError)):t.admit()
    assert t.database.commits==commits and chain(t)==old
    assert t.database.sql('SELECT COUNT(*) AS n FROM `tabZATCA Issuing Chain` WHERE owner_key=%s',
        (old['owner_key'],),as_dict=True)[0]['n']==(1 if fault=='deleted' else 2)


def test_an_existing_successor_without_a_pointer_is_history_not_permission_for_a_new_one(paused):
    t=paused;retained(t);identifier=str(uuid4())
    with t.connection.cursor() as cursor:
        cursor.execute('INSERT INTO `tabZATCA Issuing Chain` (name,record_id,previous_epoch_chain) VALUES (%s,%s,%s)',
            (identifier,identifier,t.chain_id))
    t.connection.commit();commits=t.database.commits
    with pytest.raises(DispatchStoreError,match='renewal_epoch_existing_history'):t.admit()
    assert t.renewals()[0]['state']=='RENEWAL_RESPONSE' and t.renewals()[0]['candidate_epoch_id'] is None
    assert t.database.commits==commits


def test_successor_read_permission_is_checked_before_private_pending_custody_on_replay(paused,monkeypatch):
    from unittest.mock import Mock
    t=paused;retained(t);t.admit();candidate=epoch(t)
    t.runtime.has_permission=lambda dt,op,*,doc,user,raise_exception=True:not (
        dt=='ZATCA Issuing Chain' and doc.name==candidate['record_id'])
    decrypt=Mock(side_effect=AssertionError('Private pending custody must stay closed'))
    monkeypatch.setattr(RenewalExchangeStore,'_context',decrypt)
    with pytest.raises(NativeRenewalError):review_retained_renewal(t.pending.record_id,runtime=t.runtime,translate=str)
    decrypt.assert_not_called()


def test_competing_admission_keeps_one_committed_successor_and_then_reuses_it(paused,monkeypatch):
    from concurrent.futures import ThreadPoolExecutor
    from zatca_erpgulf.zatca_erpgulf.renewal_epoch import RenewalEpochStore
    from zatca_erpgulf.zatca_erpgulf.tests.test_native_owned_pipeline_mariadb import OwnedDatabase,Runtime
    t=paused;retained(t);bind=RenewalEpochStore.bind_candidate;seen=[]
    def contender():
        connection=t.connections()
        try:
            runtime=Runtime(t.runtime.original,OwnedDatabase(connection));runtime.conf.update(t.runtime.conf)
            with pytest.raises(DispatchStoreError,match='dispatch_store_busy'):
                with owned_worker_transaction(runtime) as owner:
                    RenewalExchangeStore(owner).admit_renewal_response(t.pending.record_id,
                        observed_at=owner.utc_now().replace(tzinfo=timezone.utc))
            return True
        finally:connection.close()
    def competing(store,*args,**kwargs):
        candidate=bind(store,*args,**kwargs)
        if not seen:
            with ThreadPoolExecutor(max_workers=1) as pool:seen.append(pool.submit(contender).result(timeout=10))
        return candidate
    monkeypatch.setattr(RenewalEpochStore,'bind_candidate',competing)
    assert not t.admit()[1];candidate=epoch(t)
    assert t.admit()[1] and epoch(t)==candidate and seen==[True]
    assert t.database.sql('SELECT COUNT(*) AS n FROM `tabZATCA Issuing Chain` WHERE previous_epoch_chain=%s',
        (t.chain_id,),as_dict=True)[0]['n']==1


@pytest.mark.parametrize('table,index',[('tabZATCA CSID Renewal','candidate_epoch_id'),('tabZATCA Issuing Chain','previous_epoch_chain')])
def test_missing_successor_uniqueness_is_refused_before_registration(paused,table,index):
    t=paused;retained(t)
    try:
        with t.connection.cursor() as cursor:cursor.execute('ALTER TABLE `'+table+'` DROP INDEX `'+index+'`')
        with pytest.raises(DispatchStoreError):t.admit()
        assert t.renewals()[0]['state']=='RENEWAL_RESPONSE' and t.renewals()[0]['candidate_epoch_id'] is None
    finally:
        t.connection.rollback()
        with t.connection.cursor() as cursor:cursor.execute('ALTER TABLE `'+table+'` ADD UNIQUE (`'+index+'`)')
