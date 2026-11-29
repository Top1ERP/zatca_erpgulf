"""First stable unit/CSID epoch through real owned enrollment, fixture SQL only.

Certificate responses/framework objects are synthetic. No issuer is activated,
no installed Company is used and no authority call or trust result is claimed.
"""

import json
import os

import pytest

from zatca_erpgulf.zatca_erpgulf.egs_unit_store import EGSUnitStore, certificate_epoch_key
from zatca_erpgulf.zatca_erpgulf.native_onboarding import NativeOnboardingError
from zatca_erpgulf.zatca_erpgulf.tests.test_native_enrollment_mariadb import flow
from zatca_erpgulf.zatca_erpgulf.tests.test_native_onboarding_mariadb import target, boundary, materials, connections, isolated_server, tables


pytestmark = pytest.mark.skipif(os.environ.get('ZATCA_RUN_ISOLATED_MARIADB') != '1', reason='Fixture-owned private Unix SQL only')


def unit(f):
    rows = f.t.database.sql('SELECT * FROM `tabZATCA EGS Unit` WHERE record_id=%s', (f.prepared.record_id,), as_dict=True)
    return rows[0] if rows else None


def chain(f):
    return f.t.database.sql('SELECT * FROM `tabZATCA Issuing Chain` WHERE name=%s', (f.prepared.record_id,), as_dict=True)[0]


@pytest.mark.parametrize('target', ['company','device'], indirect=True)
def test_final_projection_and_initial_epoch_mapping_are_atomic_inactive_and_replayed_without_http(flow):
    f = flow; f.request(); assert unit(f) is None
    final = f.request('production/csids'); row = unit(f); ledger = chain(f); h = json.loads(row['identity_header'])
    assert row['record_id'] == ledger['native_unit_id'] == f.prepared.record_id
    assert ledger['epoch_number'] == 1 and ledger['previous_epoch_chain'] is None
    assert ledger['epoch_certificate_key'] == certificate_epoch_key('Production', ledger['certificate_sha256'])
    assert h['initial_final_attempt'] == final.record_id and h['initial_certificate_sha256'] == ledger['certificate_sha256']
    assert ledger['active'] == 0 and ledger['active_owner_key'] is None and ledger['last_icv'] == '0'
    assert 'PRIVATE' not in str(row) and 'PRIVATE KEY' not in str(row)
    commits = f.t.database.commits
    assert f.request('production/csids').reused and unit(f) == row
    assert f.t.database.commits == commits and len(f.calls) == 2
    f.t.b.request.assert_not_called(); f.t.selected.save.assert_not_called()


def test_final_admission_lost_commit_ack_recovers_one_logical_unit_and_epoch(flow, monkeypatch):
    f = flow; f.request(); commit = f.t.database.commit
    def lost():
        commit()
        if f.t.database.commits == 7: raise RuntimeError('PRIVATE LOST ACK')
    monkeypatch.setattr(f.t.database, 'commit', lost)
    with pytest.raises(NativeOnboardingError) as caught: f.request('production/csids')
    assert caught.value.commit_uncertain and caught.value.__context__ is None
    saved = unit(f); metadata = chain(f)
    monkeypatch.setattr(f.t.database, 'commit', commit)
    assert f.request('production/csids').reused and unit(f) == saved and chain(f) == metadata
    assert len(f.calls) == 2 and f.t.database.commits == 7


@pytest.mark.parametrize('fault', ['header','ciphertext','index','unit-pointer','epoch-number','epoch-key','previous-epoch','missing-unit','both-pointers'])
def test_incomplete_or_changed_mapping_cannot_be_recreated_by_replaying_the_final_button(flow, fault):
    f = flow; f.request(); f.request('production/csids'); t = f.t; commits = t.database.commits
    with t.connection.cursor() as cursor:
        if fault in ('missing-unit','both-pointers'):
            cursor.execute('DELETE FROM `tabZATCA EGS Unit` WHERE record_id=%s', (f.prepared.record_id,))
        if fault in ('header','ciphertext','index'):
            field = {'header':'identity_header','ciphertext':'identity_ciphertext','index':'owner_key'}[fault]
            cursor.execute('UPDATE `tabZATCA EGS Unit` SET `'+field+'`=%s WHERE record_id=%s', ('INVALID', f.prepared.record_id))
        elif fault in ('unit-pointer','epoch-number','epoch-key','previous-epoch'):
            field,value = {'unit-pointer':('native_unit_id',None),'epoch-number':('epoch_number',0),
                'epoch-key':('epoch_certificate_key','0'*64),'previous-epoch':('previous_epoch_chain',f.prepared.record_id)}[fault]
            cursor.execute('UPDATE `tabZATCA Issuing Chain` SET `'+field+'`=%s WHERE name=%s', (value,f.prepared.record_id))
        elif fault == 'both-pointers':
            cursor.execute('UPDATE `tabZATCA Issuing Chain` SET native_unit_id=NULL,epoch_number=0,epoch_certificate_key=NULL WHERE name=%s', (f.prepared.record_id,))
    t.connection.commit()
    with pytest.raises(NativeOnboardingError): f.request('production/csids')
    assert len(f.calls) == 2 and t.database.commits == commits and chain(f)['last_icv'] == '0' and chain(f)['active'] == 0


def test_mapping_failure_rolls_back_unit_chain_and_owner_projection_but_keeps_the_exact_response(flow, monkeypatch):
    f = flow; f.request(); t = f.t; changed = EGSUnitStore._changed_once
    def fail(store): changed(store); raise RuntimeError('PRIVATE MAPPING WRITE')
    with monkeypatch.context() as patch:
        patch.setattr(EGSUnitStore, '_changed_once', fail)
        with pytest.raises(NativeOnboardingError): f.request('production/csids')
    assert unit(f) is None and chain(f)['onboarding_state'] == 'FINAL_RESPONSE'
    assert chain(f)['native_unit_id'] is None and chain(f)['epoch_certificate_key'] is None
    assert t.runtime.get_doc(t.selected.doctype,t.selected.name).get('custom_basic_auth_from_production') is None
    assert f.request('production/csids').reused and unit(f) and len(f.calls) == 2


def test_optional_frappe_integer_zero_is_an_unbound_epoch_not_an_existing_counter(flow):
    f = flow; f.request()
    with f.t.connection.cursor() as cursor:
        cursor.execute('UPDATE `tabZATCA Issuing Chain` SET epoch_number=0 WHERE name=%s', (f.prepared.record_id,))
    f.t.connection.commit()
    f.request('production/csids')
    assert chain(f)['epoch_number'] == 1 and chain(f)['last_icv'] == '0'


@pytest.mark.parametrize('table', ['tabZATCA EGS Unit','tabZATCA Issuing Chain','tabZATCA Onboarding Attempt','owner'])
@pytest.mark.parametrize('target', ['company','device'], indirect=True)
def test_nontransactional_storage_refuses_projection_before_any_unit_insert(flow, table):
    f = flow; f.request(); t = f.t
    if table == 'owner': table = 'tab'+t.selected.doctype
    before = t.runtime.get_doc(t.selected.doctype,t.selected.name).get('custom_certificate')
    t.connection.rollback()
    try:
        with t.connection.cursor() as cursor: cursor.execute('ALTER TABLE `'+table+'` ENGINE=MyISAM')
        with pytest.raises(NativeOnboardingError): f.request('production/csids')
        assert unit(f) is None and chain(f)['onboarding_state'] == 'CCSID_READY' and chain(f)['native_unit_id'] is None
        assert len(f.calls) == 1
        current = t.runtime.get_doc(t.selected.doctype,t.selected.name)
        assert current.get('custom_certificate') == before
        assert not current.get('custom_basic_auth_from_production') and not current.get('custom_final_auth_csid')
    finally:
        t.connection.rollback()
        with t.connection.cursor() as cursor: cursor.execute('ALTER TABLE `'+table+'` ENGINE=InnoDB')
    assert not f.request('production/csids').reused and unit(f) and len(f.calls) == 2


def test_late_unit_engine_change_preserves_the_response_before_refusing_projection(flow):
    f = flow; f.request(); t = f.t; send = f.sender.side_effect
    def changed(value, **kwargs):
        reply = send(value, **kwargs)
        with t.connection.cursor() as cursor: cursor.execute('ALTER TABLE `tabZATCA EGS Unit` ENGINE=MyISAM')
        return reply
    f.sender.side_effect = changed
    try:
        with pytest.raises(NativeOnboardingError): f.request('production/csids')
        assert chain(f)['onboarding_state'] == 'FINAL_RESPONSE' and unit(f) is None
        assert not t.runtime.get_doc(t.selected.doctype,t.selected.name).get('custom_basic_auth_from_production')
    finally:
        t.connection.rollback()
        with t.connection.cursor() as cursor: cursor.execute('ALTER TABLE `tabZATCA EGS Unit` ENGINE=InnoDB')
    f.sender.side_effect = send
    assert f.request('production/csids').reused and unit(f) and len(f.calls) == 2
