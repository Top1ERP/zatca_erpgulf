"""Local pause/resume and real repository admission on fixture-owned SQL only."""

import hashlib
import os
from uuid import uuid4

import pytest

from zatca_erpgulf.zatca_erpgulf import renewal_pause as pause
from zatca_erpgulf.zatca_erpgulf.native_renewal import NativeRenewalError
from zatca_erpgulf.zatca_erpgulf.renewal_custody import RenewalStore, RenewalCustodyError
from zatca_erpgulf.zatca_erpgulf.dispatch_store import DispatchStore, DispatchStoreError
from zatca_erpgulf.zatca_erpgulf.worker_transaction import owned_worker_transaction
from zatca_erpgulf.zatca_erpgulf.tests.test_native_renewal_mariadb import active
from zatca_erpgulf.zatca_erpgulf.tests.test_native_enrollment_mariadb import flow
from zatca_erpgulf.zatca_erpgulf.tests.test_native_onboarding_mariadb import target, boundary, materials, connections, isolated_server, tables
from zatca_erpgulf.zatca_erpgulf.tests.test_native_dispatch_store_mariadb import header, BODY


pytestmark = pytest.mark.skipif(os.environ.get('ZATCA_RUN_ISOLATED_MARIADB') != '1', reason='Fixture-owned Unix SQL only')


@pytest.fixture
def prepared(active):
    t = active; t.pending = t.prepare_renewal()
    t.transition = lambda op='pause': pause.transition_local_pause(t.pending.record_id, op, runtime=t.runtime, translate=str)
    return t


def repository(owner):
    return DispatchStore(owner.database, storage_namespace=owner.storage_namespace,
        cipher=owner.cipher, owner_check=owner.owner_current)


def chain(t):
    return t.database.sql('SELECT * FROM `tabZATCA Issuing Chain` WHERE name=%s', (t.chain_id,), as_dict=True)[0]


def stage_original(t):
    with owned_worker_transaction(t.runtime) as owner:
        repo = repository(owner); held = repo.lock_active_chain(chain(t)['owner_key']); values = header(held)
        icv = str(int(held['last_icv'])+1)
        values.update(icv=icv, icv_key=hashlib.sha256((t.chain_id+'\0'+icv).encode()).hexdigest(),
            previous_hash=held['previous_hash'], certificate_sha256=held['certificate_sha256'], public_key_sha256=held['public_key_sha256'])
        repo.stage_issuance(held, values, BODY, actor=owner.actor, occurred_at=owner.utc_now()); owner.commit()
    return values


@pytest.mark.parametrize('target', ['company', 'device'], indirect=True)
def test_pause_and_cancel_keep_current_material_counter_and_immutable_transition_history(prepared):
    t = prepared; before = chain(t); commits = t.database.commits
    result = t.transition()
    assert result['state'] == 'PAUSED_LOCAL' and result['drain_verified'] is False
    assert chain(t)['renewal_hold'] == t.pending.record_id and chain(t)['last_icv'] == before['last_icv']
    assert t.database.commits == commits+1
    again = t.transition(); assert again['reused'] and t.database.commits == commits+1
    old = t.renewals()[0]
    resumed = t.transition('cancel')
    assert resumed['state'] == 'CANCELLED_LOCAL' and not resumed['drain_verified']
    closed = t.renewals()[0]
    assert closed['pause_header'] == old['pause_header'] and closed['pause_ciphertext'] == old['pause_ciphertext']
    assert closed['pending_owner_key'] is None and closed['cancel_ciphertext']
    assert chain(t)['renewal_hold'] is None and chain(t)['last_icv'] == before['last_icv']
    assert t.transition('cancel')['reused']
    current = t.runtime.get_doc(t.selected.doctype, t.selected.name)
    assert all(current.get(name) == value for name, value in t.old_values.items())
    new = t.prepare_renewal()
    assert new.record_id != t.pending.record_id and not new.reused and len(t.renewals()) == 2
    assert len(t.flow.calls) == t.initial_calls


@pytest.mark.parametrize('operation', ['generation', 'reservation', 'active-lookup'])
def test_common_repository_floor_blocks_new_work_even_from_recorded_chain_capability(prepared, operation):
    t = prepared
    saved = stage_original(t) if operation == 'reservation' else None
    t.transition(); before = chain(t)
    with pytest.raises(DispatchStoreError, match='dispatch_chain_renewal_hold'):
        with owned_worker_transaction(t.runtime) as owner:
            repo = repository(owner)
            if operation == 'active-lookup': repo.lock_active_chain(before['owner_key'])
            else:
                held = repo.lock_recorded_chain(t.chain_id, before['owner_key'])
                values = header(held); values.update(certificate_sha256=held['certificate_sha256'], public_key_sha256=held['public_key_sha256'])
                if operation == 'generation': repo.stage_issuance(held, values, BODY, actor=owner.actor, occurred_at=owner.utc_now())
                else:
                    issued = repo.lock_issuance(held, saved['record_id'])
                    repo.start_attempt(held, issued, record_id=str(uuid4()), fence_token=str(uuid4()), actor=owner.actor, now_utc=owner.utc_now())
    assert chain(t)['last_icv'] == before['last_icv']


def test_partial_pointer_loss_cannot_open_generation_while_the_saved_renewal_is_paused(prepared):
    t = prepared; t.transition()
    with t.connection.cursor() as cursor:
        cursor.execute('UPDATE `tabZATCA Issuing Chain` SET renewal_hold=NULL WHERE name=%s', (t.chain_id,))
    t.connection.commit()
    with pytest.raises(DispatchStoreError, match='renewal_hold'):
        with owned_worker_transaction(t.runtime) as owner: repository(owner).lock_active_chain(chain(t)['owner_key'])
    with pytest.raises(NativeRenewalError): t.transition('cancel')


@pytest.mark.parametrize('operation', ['pause', 'cancel'])
def test_lost_commit_acknowledgment_reuses_the_committed_transition(prepared, monkeypatch, operation):
    t = prepared
    if operation == 'cancel': t.transition()
    commit = t.database.commit
    def lost(): commit(); raise RuntimeError('PRIVATE ACK')
    monkeypatch.setattr(t.database, 'commit', lost)
    with pytest.raises(NativeRenewalError) as caught: t.transition(operation)
    assert caught.value.commit_uncertain and 'PRIVATE' not in str(caught.value)
    before = t.renewals()[0]; commits = t.database.commits
    monkeypatch.setattr(t.database, 'commit', commit)
    assert t.transition(operation)['reused'] and t.database.commits == commits
    assert t.renewals()[0] == before


@pytest.mark.parametrize('fault', ['pause-cipher', 'head', 'cancel-proof', 'request'])
def test_changed_or_unconfirmed_history_cannot_resume_or_replace_the_pending_flow(prepared, fault):
    t = prepared; t.transition(); commits = t.database.commits
    with t.connection.cursor() as cursor:
        if fault == 'pause-cipher': cursor.execute('UPDATE `tabZATCA CSID Renewal` SET pause_ciphertext=%s WHERE name=%s', ('INVALID', t.pending.record_id))
        elif fault == 'head': cursor.execute('UPDATE `tabZATCA Issuing Chain` SET last_icv=%s WHERE name=%s', ('28', t.chain_id))
        elif fault == 'cancel-proof': cursor.execute('UPDATE `tabZATCA CSID Renewal` SET cancel_header=%s WHERE name=%s', ('ORPHAN', t.pending.record_id))
        else:
            identity = str(uuid4())
            cursor.execute('INSERT INTO `tabZATCA Onboarding Attempt` (name,record_id,chain) VALUES (%s,%s,%s)', (identity, identity, t.pending.record_id))
    t.connection.commit()
    with pytest.raises(NativeRenewalError): t.transition('cancel')
    assert t.database.commits == commits and chain(t)['renewal_hold'] == t.pending.record_id


def test_unknown_previous_preparation_cannot_be_replaced_by_clearing_its_pending_pointer(prepared):
    t = prepared
    with t.connection.cursor() as cursor:
        cursor.execute('UPDATE `tabZATCA CSID Renewal` SET pending_owner_key=NULL WHERE name=%s', (t.pending.record_id,))
    t.connection.commit()
    with pytest.raises(NativeRenewalError): t.prepare_renewal()
    assert len(t.renewals()) == 1


def test_atomic_compare_failure_restores_both_hold_and_renewal_state(prepared, monkeypatch):
    t = prepared; changed = RenewalStore._changed_once; calls = []; commits = t.database.commits
    def mismatch(store):
        calls.append(1)
        if len(calls) == 2: raise RenewalCustodyError('renewal_compare_fixture')
        changed(store)
    monkeypatch.setattr(RenewalStore, '_changed_once', mismatch)
    with pytest.raises(NativeRenewalError): t.transition()
    assert t.database.commits == commits and chain(t)['renewal_hold'] is None
    assert t.renewals()[0]['state'] == 'CSR_READY' and t.renewals()[0]['pause_header'] is None


def test_late_response_custody_survives_the_pause_and_does_not_advance_its_frozen_head(prepared):
    t = prepared; values = stage_original(t)
    with owned_worker_transaction(t.runtime) as owner:
        repo = repository(owner); held = repo.lock_active_chain(chain(t)['owner_key']); issued = repo.lock_issuance(held, values['record_id'])
        attempt = repo.start_attempt(held, issued, record_id=str(uuid4()), fence_token=str(uuid4()), actor=owner.actor, now_utc=owner.utc_now())
        owner.commit()
    result = t.transition()
    assert result['attempts_without_response'] == '1' and not result['drain_verified']
    with owned_worker_transaction(t.runtime) as owner:
        repo = repository(owner); held = repo.lock_recorded_chain(t.chain_id, chain(t)['owner_key']); issued = repo.lock_issuance(held, values['record_id'])
        saved, original = repo.open_issuance(values['record_id']); assert original == BODY
        repo.retain_receipt(held, issued, attempt_id=attempt['record_id'], fence_token=attempt['fence_token'],
            http_status=503, request_id='LOCAL-FIXTURE', body=b'fixture response'); owner.commit()
    result = t.transition()
    assert result['attempts_without_response'] == '0' and not result['drain_verified']
    assert chain(t)['last_icv'] == '28' and chain(t)['renewal_hold'] == t.pending.record_id


def test_cancelled_preparation_requires_authenticated_closure_before_a_new_key_can_be_prepared(prepared):
    t = prepared; t.transition(); t.transition('cancel')
    with t.connection.cursor() as cursor:
        cursor.execute('UPDATE `tabZATCA CSID Renewal` SET cancel_ciphertext=%s WHERE name=%s', ('INVALID', t.pending.record_id))
    t.connection.commit()
    with pytest.raises(NativeRenewalError): t.prepare_renewal()
    assert len(t.renewals()) == 1


@pytest.mark.parametrize('denied', ['manager', 'renewal-read', 'owner-write'])
def test_pause_has_its_own_current_permission_gate(prepared, denied):
    t = prepared; commits = t.database.commits
    if denied == 'manager': t.runtime.get_roles = lambda actor: []
    else:
        t.runtime.has_permission = lambda dt, op, *, doc, user, raise_exception=True: not (
            denied == 'renewal-read' and dt == 'ZATCA CSID Renewal' or denied == 'owner-write' and op == 'write')
    with pytest.raises(NativeRenewalError): t.transition()
    assert t.database.commits == commits and chain(t)['renewal_hold'] is None


@pytest.mark.parametrize('parent', ['write', 'callback'])
def test_pause_does_not_commit_or_discard_foreign_parent_state(prepared, parent):
    t = prepared; commits = t.database.commits
    if parent == 'write': t.database.sql('UPDATE `tabZATCA Issuing Chain` SET last_icv=%s WHERE name=%s', ('29', t.chain_id))
    else: t.database.before_commit._functions.append(lambda: None)
    with pytest.raises(NativeRenewalError): t.transition()
    assert t.database.commits == commits and t.renewals()[0]['state'] == 'CSR_READY'
    if parent == 'write': assert chain(t)['last_icv'] == '29' and t.database.transaction_writes == 1
    else: assert len(t.database.before_commit._functions) == 1


@pytest.mark.parametrize('table', ['tabZATCA Issuing Chain', 'tabZATCA CSID Renewal', 'tabZATCA Onboarding Attempt'])
def test_nontransactional_storage_is_refused_before_either_pause_write(prepared, table):
    t = prepared; commits = t.database.commits
    try:
        with t.connection.cursor() as cursor: cursor.execute('ALTER TABLE `'+table+'` ENGINE=MyISAM')
        with pytest.raises(NativeRenewalError): t.transition()
        assert t.database.commits == commits and chain(t)['renewal_hold'] is None
        assert t.renewals()[0]['state'] == 'CSR_READY'
    finally:
        t.connection.rollback()
        with t.connection.cursor() as cursor: cursor.execute('ALTER TABLE `'+table+'` ENGINE=InnoDB')


def test_hold_column_must_preserve_the_exact_nullable_identifier(prepared):
    t = prepared; commits = t.database.commits
    try:
        with t.connection.cursor() as cursor: cursor.execute('ALTER TABLE `tabZATCA Issuing Chain` MODIFY renewal_hold LONGTEXT')
        with pytest.raises(NativeRenewalError): t.transition()
        assert t.database.commits == commits and t.renewals()[0]['state'] == 'CSR_READY'
    finally:
        t.connection.rollback()
        with t.connection.cursor() as cursor: cursor.execute('ALTER TABLE `tabZATCA Issuing Chain` MODIFY renewal_hold VARCHAR(140) NULL')
