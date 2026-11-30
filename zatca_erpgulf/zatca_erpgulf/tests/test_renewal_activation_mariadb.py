"""Actual local successor transitions on fixture-owned Unix SQL, never HTTP.

Enrollment/receipt/framework/CA and original XML are synthetic. These tests do
not authorize installed activation, authority calls or an actual dummy Company.
"""

import base64
from datetime import timezone
import os
from uuid import uuid4

from cryptography import x509
import pytest

from zatca_erpgulf.zatca_erpgulf import renewal_activation as activation
from zatca_erpgulf.zatca_erpgulf.dispatch_store import DispatchStoreError
from zatca_erpgulf.zatca_erpgulf.dispatch_record_codec import DispatchRecordError
from zatca_erpgulf.zatca_erpgulf.invoice_xml_core import INITIAL_PREVIOUS_HASH
from zatca_erpgulf.zatca_erpgulf.native_renewal import NativeRenewalError, prepare_renewal
from zatca_erpgulf.zatca_erpgulf.native_transport import NativeResponse
from zatca_erpgulf.zatca_erpgulf.renewal_exchange import RenewalExchangeStore
from zatca_erpgulf.zatca_erpgulf.renewal_pause import transition_local_pause
from zatca_erpgulf.zatca_erpgulf.worker_transaction import owned_worker_transaction
from zatca_erpgulf.zatca_erpgulf.tests.test_renewal_readiness_mariadb import issuer, original
from zatca_erpgulf.zatca_erpgulf.tests.test_renewal_pause_mariadb import prepared, chain, repository
from zatca_erpgulf.zatca_erpgulf.tests.test_native_renewal_mariadb import active
from zatca_erpgulf.zatca_erpgulf.tests.test_native_enrollment_mariadb import flow
from zatca_erpgulf.zatca_erpgulf.tests.test_native_onboarding_mariadb import target, boundary, materials, connections, isolated_server, tables
from zatca_erpgulf.zatca_erpgulf.tests.test_onboarding_response import issued_body
from zatca_erpgulf.zatca_erpgulf.tests.test_native_dispatch_store_mariadb import header, BODY


pytestmark = pytest.mark.skipif(os.environ.get('ZATCA_RUN_ISOLATED_MARIADB') != '1', reason='Fixture-owned private Unix SQL only')
REASON = 'Synthetic local successor transition qualification.'


def final_ready(t):
    t.transition()
    with owned_worker_transaction(t.runtime) as owner:
        root = RenewalExchangeStore(owner)
        request, _body = root.reserve_renewal(t.pending.record_id, actor=owner.actor, occurred_at=owner.utc_now())
        owner.commit()
    csr = x509.load_pem_x509_csr(base64.b64decode(t.pending.csr_data))
    reply = NativeResponse(200, 'SYNTHETIC-RENEWAL', issued_body(csr, serial=t.serial))
    with owned_worker_transaction(t.runtime) as owner:
        RenewalExchangeStore(owner).retain_renewal_response(t.pending.record_id, request['record_id'], request['fence_token'], reply)
        owner.commit()
    with owned_worker_transaction(t.runtime) as owner:
        RenewalExchangeStore(owner).admit_renewal_response(t.pending.record_id, observed_at=owner.utc_now().replace(tzinfo=timezone.utc))
        owner.commit()
    t.activate = lambda: activation.activate_renewal_epoch(t.pending.record_id, REASON, runtime=t.runtime, translate=str)
    t.candidate = lambda: t.database.sql('SELECT * FROM `tabZATCA Issuing Chain` WHERE previous_epoch_chain=%s',
        (t.chain_id,), as_dict=True)[0]
    return t


@pytest.fixture
def ready(issuer):
    original(issuer)
    return final_ready(issuer)


@pytest.mark.parametrize('target', ['company', 'device'], indirect=True)
def test_local_activation_preserves_the_old_ledger_and_selects_icv1_for_the_new_csid(ready):
    t = ready
    before = chain(t)
    old_id = t.chain_id
    candidate = t.candidate()
    try:
        result = t.activate()
    except NativeRenewalError as error:
        pytest.fail(error.code)
    assert result['active'] and not result['reused'] and result['last_icv'] == '0'
    current = t.candidate()
    old = chain(t)
    assert current['record_id'] == candidate['record_id'] and current['active'] == 1
    assert current['previous_hash'] == INITIAL_PREVIOUS_HASH and current['last_icv'] == '0'
    assert old['active'] == 0 and old['active_owner_key'] is None
    assert all(old[key] == before[key] for key in ('last_icv', 'previous_hash', 'tail_issuance', 'certificate_sha256'))
    assert t.renewals()[0]['state'] == 'ACTIVATED_LOCAL' and t.renewals()[0]['pending_owner_key'] is None
    with owned_worker_transaction(t.runtime) as owner:
        repo = repository(owner)
        held = repo.lock_active_chain(old['owner_key'])
        values = header(held)
        values.update(company=t.b.company.name, certificate_sha256=held['certificate_sha256'], public_key_sha256=held['public_key_sha256'])
        repo.stage_issuance(held, values, BODY, actor=owner.actor, occurred_at=owner.utc_now())
        owner.commit()
    assert values['icv'] == '1'
    saved = t.candidate()
    assert t.activate()['reused'] and t.candidate() == saved and chain(t)['last_icv'] == before['last_icv']
    with owned_worker_transaction(t.runtime) as owner:
        repo = repository(owner)
        previous = repo.lock_recorded_chain(old_id, old['owner_key'])
        assert repo.open_issuance(before['tail_issuance'])[1]
        with pytest.raises(DispatchStoreError):
            repo._require_active(previous)
    assert len(t.flow.calls) == t.initial_calls
    t.b.request.assert_not_called()


@pytest.mark.parametrize('mode', ['prepared', 'unknown', 'technical', 'rejected', 'accepted-with-later-unknown'])
def test_open_or_uncertain_old_delivery_holds_activation_and_keeps_credentials(issuer, mode):
    t = issuer
    original(t, mode)
    final_ready(t)
    before = chain(t)
    candidate = t.candidate()
    commits = t.database.commits
    with pytest.raises(NativeRenewalError):
        t.activate()
    assert chain(t) == before and t.candidate() == candidate and t.database.commits == commits
    saved = t.runtime.get_doc(t.selected.doctype, t.selected.name)
    assert all(saved.get(key) == value for key, value in t.old_values.items())


def test_lost_commit_ack_reuses_the_same_transition_without_resetting_the_selected_head(ready, monkeypatch):
    t = ready
    commit = t.database.commit
    def lost():
        commit()
        raise RuntimeError('PRIVATE LOST ACK')
    monkeypatch.setattr(t.database, 'commit', lost)
    with pytest.raises(NativeRenewalError) as caught:
        t.activate()
    assert caught.value.commit_uncertain
    before = t.candidate()
    monkeypatch.setattr(t.database, 'commit', commit)
    assert t.activate()['reused'] and t.candidate() == before


def test_another_renewal_retains_the_same_unit_and_immutable_prior_activation(ready):
    t = ready
    t.activate()
    first = chain(t)
    second = t.candidate()
    prior_renewal = t.pending.record_id
    t.chain_id = second['record_id']
    t.pending = prepare_renewal(t.chain_id, REASON, runtime=t.runtime)
    t.transition = lambda: transition_local_pause(t.pending.record_id, 'pause', runtime=t.runtime, translate=str)
    original(t)
    t.transition()
    assert t.review()['native_delivery_closed']
    final_ready(t)
    assert t.activate()['unit_id'] == first['record_id']
    third = t.candidate()
    assert third['epoch_number'] == 3 and third['last_icv'] == '0'
    assert t.database.sql('SELECT active_epoch_id,state_version FROM `tabZATCA EGS Unit` WHERE record_id=%s',
        (first['record_id'],), as_dict=True)[0] == dict(active_epoch_id=third['record_id'], state_version=3)
    assert t.database.sql('SELECT activation_header FROM `tabZATCA Issuing Chain` WHERE name=%s',
        (second['record_id'],), as_dict=True)[0]['activation_header'] == second['activation_header']
    with pytest.raises(NativeRenewalError):
        activation.activate_renewal_epoch(prior_renewal, REASON, runtime=t.runtime, translate=str)
    assert t.candidate() == third


@pytest.mark.parametrize('target', ['company', 'device'], indirect=True)
def test_foreign_optional_owner_aliases_need_not_have_physical_columns(ready):
    """Unlike the broad fixture, Company has no device-only custom aliases.

    Keep this test's required native primary columns. It does not claim that
    every raw installed legacy schema meets native enrollment prerequisites.
    """
    t = ready
    missing = ('custom_certficate', 'custom_final_auth_csid') if t.selected.doctype == 'Company' else ('custom_basic_auth_from_production',)
    metadata = t.runtime.get_meta
    from types import SimpleNamespace
    t.runtime.get_meta = lambda dt: SimpleNamespace(get_field=lambda key: None if dt == t.selected.doctype and key in missing
        else metadata(dt).get_field(key))
    try:
        with t.connection.cursor() as cursor:
            for key in missing:
                cursor.execute('ALTER TABLE `tab' + t.selected.doctype + '` DROP COLUMN `' + key + '`')
        result = t.activate()
        assert result['active'] and t.activate()['reused']
    finally:
        with t.connection.cursor() as cursor:
            for key in missing:
                cursor.execute('ALTER TABLE `tab' + t.selected.doctype + '` ADD COLUMN `' + key + '` LONGTEXT')


@pytest.mark.parametrize('fault', ['manager', 'rollout', 'owner-write', 'unit-read', 'old-source-read',
    'candidate-cipher', 'pending-pointer', 'legacy-counter', 'unit-selector'])
def test_changed_access_or_custody_cannot_partially_switch_the_epoch(ready, fault):
    t = ready
    if fault == 'manager':
        t.runtime.get_roles = lambda actor: []
    elif fault == 'rollout':
        t.runtime.conf['zatca_native_dispatch'] = 0
    elif fault in ('owner-write', 'unit-read', 'old-source-read'):
        t.runtime.has_permission = lambda dt, operation, *, doc, user, raise_exception=True: not (
            fault == 'owner-write' and operation == 'write'
            or fault == 'unit-read' and dt == 'ZATCA EGS Unit'
            or fault == 'old-source-read' and dt == 'Sales Invoice')
    else:
        with t.connection.cursor() as cursor:
            if fault == 'candidate-cipher':
                cursor.execute('UPDATE `tabZATCA Issuing Chain` SET registration_ciphertext=%s WHERE name=%s',
                    ('INVALID', t.candidate()['record_id']))
            elif fault == 'pending-pointer':
                cursor.execute('UPDATE `tabZATCA CSID Renewal` SET pending_owner_key=NULL WHERE name=%s', (t.pending.record_id,))
            elif fault == 'unit-selector':
                cursor.execute('UPDATE `tabZATCA EGS Unit` SET active_epoch_id=NULL WHERE record_id=%s', (t.chain_id,))
            else:
                from zatca_erpgulf.zatca_erpgulf.native_identity_inventory import _legacy_unit
                cursor.execute('INSERT INTO `tabZATCA ICV Counter` (name,issuing_unit) VALUES (%s,%s)',
                    (str(uuid4()), _legacy_unit(t.runtime.get_doc(t.selected.doctype, t.selected.name))))
        t.connection.commit()
    before = chain(t)
    candidate = t.candidate()
    commits = t.database.commits
    with pytest.raises(NativeRenewalError):
        t.activate()
    assert chain(t) == before and t.candidate() == candidate and t.database.commits == commits


@pytest.mark.parametrize('position', [1, 2, 3, 4, 5])
def test_each_transition_write_rolls_back_with_no_partial_material_or_selector(ready, monkeypatch, position):
    t = ready
    before = chain(t)
    candidate = t.candidate()
    saved = t.runtime.get_doc(t.selected.doctype, t.selected.name)
    changed = activation.RenewalEpochStore._changed_once
    calls = []
    def fail(store):
        changed(store)
        calls.append(1)
        if len(calls) == position:
            raise RuntimeError('PRIVATE TRANSITION WRITE')
    monkeypatch.setattr(activation.RenewalEpochStore, '_changed_once', fail)
    with pytest.raises(NativeRenewalError):
        t.activate()
    assert chain(t) == before and t.candidate() == candidate
    assert t.renewals()[0]['state'] == 'RENEWAL_FINAL_READY'
    current = t.runtime.get_doc(t.selected.doctype, t.selected.name)
    assert all(current.get(key) == saved.get(key) for key in activation.OLD_FIELDS)


def test_competing_connection_cannot_switch_the_same_owner_twice(ready, monkeypatch):
    from concurrent.futures import ThreadPoolExecutor
    from zatca_erpgulf.zatca_erpgulf.tests.test_native_owned_pipeline_mariadb import OwnedDatabase, Runtime
    t = ready
    changed = activation.RenewalEpochStore._changed_once
    seen = []
    def contender():
        import pymysql
        from zatca_erpgulf.zatca_erpgulf.tests.test_credential_selection import Document
        connection = t.connections()
        try:
            runtime = Runtime(t.runtime.original, OwnedDatabase(connection))
            runtime.conf.update(t.runtime.conf)
            runtime.get_roles = t.runtime.get_roles
            runtime.has_permission = t.runtime.has_permission
            def get_doc(doctype, name, **options):
                try:
                    rows = runtime.db.sql('SELECT * FROM `tab' + doctype + '` WHERE name=%s FOR UPDATE NOWAIT', (name,), as_dict=True)
                except pymysql.OperationalError as error:
                    assert error.args[0] in (1205, 3572)
                    raise DispatchStoreError('dispatch_store_busy') from None
                return Document(doctype=doctype, **dict(rows[0]))
            runtime.get_doc = get_doc
            with pytest.raises(NativeRenewalError) as caught:
                activation.activate_renewal_epoch(t.pending.record_id, REASON, runtime=runtime, translate=str)
            assert caught.value.code == 'dispatch_store_busy'
            return True
        finally:
            connection.close()
    def competing(store):
        changed(store)
        if not seen:
            with ThreadPoolExecutor(max_workers=1) as pool:
                seen.append(pool.submit(contender).result(timeout=10))
    monkeypatch.setattr(activation.RenewalEpochStore, '_changed_once', competing)
    assert not t.activate()['reused'] and seen == [True]
    assert t.activate()['reused'] and t.candidate()['last_icv'] == '0'


@pytest.mark.parametrize('fault', ['ciphertext', 'parent-head', 'parent-activation', 'unit-version', 'previous-chain',
    'flow-missing', 'flow-state', 'flow-pointer'])
def test_issuing_admission_holds_if_an_active_transition_or_its_parent_is_corrupt(ready, fault, monkeypatch):
    t = ready
    t.activate()
    candidate_id = t.candidate()['record_id']
    with t.connection.cursor() as cursor:
        if fault == 'ciphertext':
            cursor.execute('UPDATE `tabZATCA Issuing Chain` SET activation_ciphertext=%s WHERE name=%s', ('INVALID', candidate_id))
        elif fault == 'parent-head':
            cursor.execute('UPDATE `tabZATCA Issuing Chain` SET last_icv=%s WHERE name=%s', ('2', t.chain_id))
        elif fault == 'parent-activation':
            cursor.execute('UPDATE `tabZATCA Issuing Chain` SET activation_header=%s WHERE name=%s', ('{}', t.chain_id))
        elif fault == 'unit-version':
            cursor.execute('UPDATE `tabZATCA EGS Unit` SET state_version=3 WHERE record_id=%s', (t.chain_id,))
        elif fault == 'previous-chain':
            cursor.execute('UPDATE `tabZATCA Issuing Chain` SET previous_epoch_chain=%s WHERE name=%s', (str(uuid4()), candidate_id))
        elif fault == 'flow-missing':
            cursor.execute('DELETE FROM `tabZATCA CSID Renewal` WHERE name=%s', (t.pending.record_id,))
        else:
            column, value = ('state', 'RENEWAL_FINAL_READY') if fault == 'flow-state' else ('candidate_epoch_id', None)
            cursor.execute('UPDATE `tabZATCA CSID Renewal` SET `' + column + '`=%s WHERE name=%s', (value, t.pending.record_id))
    t.connection.commit()
    with owned_worker_transaction(t.runtime) as owner:
        with pytest.raises((DispatchStoreError, DispatchRecordError)):
            repository(owner).lock_active_chain(chain(t)['owner_key'])
    from unittest.mock import Mock
    from zatca_erpgulf.zatca_erpgulf import native_renewal
    generate = Mock(side_effect=AssertionError('No replacement key on broken lineage'))
    monkeypatch.setattr(native_renewal.ec, 'generate_private_key', generate)
    with pytest.raises(NativeRenewalError):
        prepare_renewal(candidate_id, REASON, runtime=t.runtime)
    generate.assert_not_called()
