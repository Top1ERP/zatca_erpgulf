"""Owned legacy allocation pause/recovery with actual private SQL/cipher.

Source/master material is synthetic; this is neither installed ERP nor a wire,
fleet-drain or native-activation rehearsal. All authority transport is denied.
"""

import json
import os
from types import SimpleNamespace

import pytest

from zatca_erpgulf.zatca_erpgulf import icv
from zatca_erpgulf.zatca_erpgulf.native_registration import ChainRegistrationError
from zatca_erpgulf.zatca_erpgulf.dispatch_record_codec import DispatchRecordCipher
from zatca_erpgulf.zatca_erpgulf.tests.test_native_registration_mariadb import (
    boundary,materials,legacy,connections,isolated_server,tables,
)
from zatca_erpgulf.zatca_erpgulf.tests.test_legacy_unit_store_mariadb import bind,unit,chain,IDENTITY


pytestmark=pytest.mark.skipif(os.environ.get('ZATCA_RUN_ISOLATED_MARIADB')!='1',reason='Owned Unix SQL only')


@pytest.fixture
def observed(boundary,materials,monkeypatch,connections,tables,tmp_path,request):
    kind,index,value,source=getattr(request,'param',('company',0,'27','sales'))
    t=legacy.__wrapped__(boundary,materials,monkeypatch,connections,tables,tmp_path,
        SimpleNamespace(param=(kind,index,value,source,'Simplified Invoice',IDENTITY)))
    t.reviewed=t.review(); bind(t,t.reviewed)
    t.control=lambda operation,**options:t.review(history_review_id=t.reviewed.record_id,history_page_after='0',
        legacy_allocation_operation=operation,**options)
    monkeypatch.setattr(icv,'frappe',t.runtime)
    monkeypatch.setattr(icv,'_',str)
    return t


def counter(t):
    return t.database.sql('SELECT * FROM `tabZATCA ICV Counter` WHERE name=%s',(t.counter.name,),as_dict=True)[0]


def hold(t):
    return t.database.sql('SELECT * FROM `tabZATCA Legacy Allocation Hold` WHERE review_id=%s',
        (t.reviewed.record_id,),as_dict=True)


@pytest.mark.parametrize('observed',[(kind,index,value,source)
    for kind,index in [('company',0),('device',2),('linked',1)] for value in ('27','9007199254740993')
    for source in ('sales','pos')],indirect=True)
def test_pause_resume_and_replays_preserve_every_position_and_immutable_origin(observed):
    t=observed; before=counter(t); first_unit=unit(t); first_chain=chain(t,t.reviewed.record_id)
    paused=t.control('pause').allocation_hold
    assert paused.state=='PAUSED' and not paused.reused and paused.last_icv==before['last_issued_icv']
    held_chain=dict(first_chain,legacy_allocation_hold_id=paused.hold_id)
    assert counter(t)==dict(before,active=0) and unit(t)==first_unit and chain(t,t.reviewed.record_id)==held_chain
    saved=hold(t); row,=saved
    assert row['active_owner_key'] and row['state_version']==0 and row['resume_header'] is None
    assert json.loads(row['pause_header'])['company']==t.b.company.name
    assert t.control('pause').allocation_hold.reused and hold(t)==saved and t.database.commits==3
    with pytest.raises(icv.LegacyCounterError): icv._locked_counter(t.counter.name)
    assert counter(t)==dict(before,active=0)
    resumed=t.control('resume').allocation_hold
    assert resumed.hold_id==paused.hold_id and resumed.state=='RESUMED' and not resumed.reused
    assert counter(t)==before and unit(t)==first_unit and chain(t,t.reviewed.record_id)==held_chain
    closed,=hold(t)
    assert closed['pause_header']==row['pause_header'] and closed['pause_ciphertext']==row['pause_ciphertext']
    assert closed['active_owner_key'] is None and closed['state_version']==1
    assert t.control('resume').allocation_hold.reused and t.database.commits==4
    assert icv._locked_counter(t.counter.name)==int(before['last_issued_icv'])
    with pytest.raises(ChainRegistrationError,match='legacy_allocation_review_already_resumed'): t.control('pause')
    t.b.request.assert_not_called()


@pytest.mark.parametrize('operation',['pause','resume'])
def test_lost_commit_ack_is_recovered_without_duplicate_hold_or_counter_rewind(observed,monkeypatch,operation):
    t=observed
    if operation=='resume': t.control('pause')
    commit=t.database.commit
    def unknown(): commit(); raise RuntimeError('PRIVATE-LOST-ACK')
    with monkeypatch.context() as patch:
        patch.setattr(t.database,'commit',unknown)
        with pytest.raises(ChainRegistrationError) as failed:t.control(operation)
    assert failed.value.commit_uncertain and failed.value.code=='registration_commit_unknown'
    assert failed.value.__context__ is None
    current=counter(t); saved=hold(t); commits=t.database.commits
    assert t.control(operation).allocation_hold.reused and counter(t)==current and hold(t)==saved
    assert t.database.commits==commits and len(saved)==1


@pytest.mark.parametrize('operation',['pause','resume'])
def test_partial_counter_or_capsule_write_rolls_back_both_sides(observed,monkeypatch,operation):
    t=observed
    if operation=='resume':t.control('pause')
    before=counter(t); saved=hold(t); commits=t.database.commits; sql=t.database.sql
    def broken(statement,values=(),**kwargs):
        result=sql(statement,values,**kwargs)
        if statement.startswith('UPDATE `tabZATCA ICV Counter` SET active='): raise RuntimeError('PRIVATE-DRIVER')
        return result
    with monkeypatch.context() as patch:
        patch.setattr(t.database,'sql',broken)
        with pytest.raises(ChainRegistrationError) as failed:t.control(operation)
    assert failed.value.__context__ is None and 'PRIVATE' not in str(failed.value)
    assert counter(t)==before and hold(t)==saved and t.database.commits==commits
    assert not t.control(operation).allocation_hold.reused


@pytest.mark.parametrize('fault',['delete-hold','pause-cipher','pause-header','state','slot','version','counter-active',
    'counter-position','partial-resume','unit-active','missing-reference'])
def test_tampered_or_missing_pause_cannot_be_repaired_by_resume(observed,fault):
    t=observed;t.control('pause'); saved,=hold(t)
    with t.connection.cursor() as cursor:
        if fault=='delete-hold':cursor.execute('DELETE FROM `tabZATCA Legacy Allocation Hold` WHERE name=%s',(saved['name'],))
        elif fault.startswith('counter-'):
            key,value=('active',1) if fault=='counter-active' else ('last_issued_icv','28')
            cursor.execute('UPDATE `tabZATCA ICV Counter` SET `'+key+'`=%s WHERE name=%s',(value,t.counter.name))
        elif fault=='unit-active':
            cursor.execute('UPDATE `tabZATCA EGS Unit` SET active_epoch_id=%s WHERE name=%s',
                (t.reviewed.record_id,t.reviewed.record_id))
        elif fault=='missing-reference':
            cursor.execute('UPDATE `tabZATCA Issuing Chain` SET legacy_allocation_hold_id=NULL WHERE name=%s',(t.reviewed.record_id,))
        else:
            key,value={'pause-cipher':('pause_ciphertext','v1.PRIVATE'),'pause-header':('pause_header','{}'),
                'state':('state','RESUMED'),'slot':('active_owner_key',None),'version':('state_version',1),
                'partial-resume':('resume_header','{}')}[fault]
            cursor.execute('UPDATE `tabZATCA Legacy Allocation Hold` SET `'+key+'`=%s WHERE name=%s',(value,saved['name']))
    t.connection.commit(); before=counter(t); holds=hold(t); commits=t.database.commits
    with pytest.raises(ChainRegistrationError):t.control('resume')
    assert counter(t)==before and hold(t)==holds and t.database.commits==commits


@pytest.mark.parametrize('fault',['counter-write','hold-read','owner-write','unit-read','source-read'])
def test_current_permissions_precede_state_change_and_hold_decryption(observed,monkeypatch,fault):
    t=observed;t.control('pause');before=counter(t)
    denied={'counter-write':('ZATCA ICV Counter','write'),'hold-read':('ZATCA Legacy Allocation Hold','read'),
        'owner-write':(t.selected.doctype,'write'),'unit-read':('ZATCA EGS Unit','read'),'source-read':(t.source.doctype,'read')}[fault]
    t.runtime.has_permission=lambda doctype,operation,*,doc,user,raise_exception=True:(doctype,operation)!=denied
    opened=[];original=DispatchRecordCipher.open
    def observe(self,record,kind,*args):opened.append(kind);return original(self,record,kind,*args)
    monkeypatch.setattr(DispatchRecordCipher,'open',observe)
    with pytest.raises(ChainRegistrationError):t.control('resume')
    assert 'legacy-allocation-pause' not in opened and counter(t)==before and t.database.commits==3


def test_an_inactive_counter_without_custody_is_not_a_pause_authorization(observed):
    t=observed;t.change(t.counter,'active',0)
    for operation in ('pause','resume'):
        with pytest.raises(ChainRegistrationError,match='legacy_allocation_pause_required'):t.control(operation)
    assert not hold(t) and t.database.commits==2 and counter(t)['active']==0


def test_a_current_counter_lock_prevents_competing_pause_without_any_wait_or_commit(observed):
    t=observed; other=t.connections()
    try:
        with other.cursor() as cursor:cursor.execute('SELECT name FROM `tabZATCA ICV Counter` WHERE name=%s FOR UPDATE',(t.counter.name,))
        # The existing saved counter read itself uses NOWAIT and stops first.
        with pytest.raises(ChainRegistrationError):t.control('pause')
    finally:other.rollback();other.close()
    assert counter(t)['active']==1 and not hold(t) and t.database.commits==2
    assert not t.control('pause').allocation_hold.reused


def test_resume_without_pause_does_not_create_custody_or_touch_counter(observed):
    t=observed;before=counter(t)
    with pytest.raises(ChainRegistrationError,match='legacy_allocation_pause_required'):t.control('resume')
    assert counter(t)==before and not hold(t) and t.database.commits==2


def test_control_requires_an_existing_observation_instead_of_creating_one(observed):
    t=observed
    with t.connection.cursor() as cursor:cursor.execute('DELETE FROM `tabZATCA EGS Unit` WHERE name=%s',(t.reviewed.record_id,))
    t.connection.commit()
    with pytest.raises(ChainRegistrationError,match='legacy_unit_observation_required'):t.control('pause')
    assert not unit(t) and not hold(t) and counter(t)['active']==1 and t.database.commits==2


def test_missing_closed_hold_cannot_be_rebuilt_as_a_new_pause_at_the_same_review(observed):
    t=observed;t.control('pause');t.control('resume');before=counter(t);commits=t.database.commits
    with t.connection.cursor() as cursor:
        cursor.execute('DELETE FROM `tabZATCA Legacy Allocation Hold` WHERE review_id=%s',(t.reviewed.record_id,))
    t.connection.commit()
    for operation in ('pause','resume'):
        with pytest.raises(ChainRegistrationError,match='legacy_allocation_saved_reference_missing'):t.control(operation)
    assert not hold(t) and counter(t)==before and t.database.commits==commits


def test_fresh_explicit_review_can_pause_again_while_earlier_closed_proof_stays_immutable(observed):
    t=observed;t.control('pause');t.control('resume');closed=hold(t);old_id=t.reviewed.record_id
    reason='A fresh allocator pause after the earlier explicit resume.'
    current=t.review(reason=reason,supersedes_review_id=old_id)
    result=t.review(reason=reason,history_review_id=current.record_id,history_page_after='0',
        legacy_allocation_operation='pause').allocation_hold
    assert result.review_id==current.record_id and result.unit_id==old_id and result.hold_id!=closed[0]['record_id']
    assert hold(t)==closed and counter(t)['active']==0 and counter(t)['last_issued_icv']=='27'
    with pytest.raises(ChainRegistrationError):t.control('resume')
    assert hold(t)==closed and counter(t)['active']==0


@pytest.mark.parametrize('column',['resume_header','resume_ciphertext','pause_ciphertext'])
def test_closed_resume_proof_is_authenticated_before_replay(observed,column):
    t=observed;t.control('pause');t.control('resume');saved,=hold(t)
    with t.connection.cursor() as cursor:
        cursor.execute('UPDATE `tabZATCA Legacy Allocation Hold` SET `'+column+'`=%s WHERE name=%s',
            ('{}' if column.endswith('_header') else 'v1.PRIVATE',saved['name']))
    t.connection.commit();before=counter(t);commits=t.database.commits
    with pytest.raises(ChainRegistrationError):t.control('resume')
    assert counter(t)==before and t.database.commits==commits


def test_native_only_policy_still_permits_owned_legacy_review_and_allocator_control(observed):
    from zatca_erpgulf.zatca_erpgulf.native_only_policy import CONFIG
    t=observed;t.runtime.conf[CONFIG]=1
    reason='Review existing history while legacy production paths are closed.'
    current=t.review(reason=reason,supersedes_review_id=t.reviewed.record_id)
    mapped=bind(t,current,reason=reason)
    assert mapped.unit_mapping.reused
    t.reviewed=current
    assert t.control('pause',reason=reason).allocation_hold.state=='PAUSED'
    assert t.control('resume',reason=reason).allocation_hold.state=='RESUMED'
    assert counter(t)['active']==1 and counter(t)['last_issued_icv']=='27'
    t.b.request.assert_not_called()
