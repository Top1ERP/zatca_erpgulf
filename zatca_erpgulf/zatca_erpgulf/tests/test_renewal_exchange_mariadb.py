"""Private SQL renewal custody with synthetic certificates, never authority HTTP.

These tests call the low-level store, not a remotely enabled renewal coordinator.
They do not qualify drain, SDK/CA trust or installed ERP/epoch activation.
"""

import base64
from datetime import timezone
import json
import os

from cryptography import x509
import pytest

from zatca_erpgulf.zatca_erpgulf.renewal_exchange import RenewalExchangeStore
from zatca_erpgulf.zatca_erpgulf.renewal_response_review import review_retained_renewal
from zatca_erpgulf.zatca_erpgulf.dispatch_store import DispatchStoreError
from zatca_erpgulf.zatca_erpgulf.native_renewal import NativeRenewalError
from zatca_erpgulf.zatca_erpgulf.native_transport import NativeResponse
from zatca_erpgulf.zatca_erpgulf.native_identity_inventory import IdentityInventoryError
from zatca_erpgulf.zatca_erpgulf.onboarding_store import OnboardingStore
from zatca_erpgulf.zatca_erpgulf.worker_transaction import owned_worker_transaction, WorkerTransactionError
from zatca_erpgulf.zatca_erpgulf.tests.test_renewal_pause_mariadb import prepared, chain
from zatca_erpgulf.zatca_erpgulf.tests.test_native_renewal_mariadb import active
from zatca_erpgulf.zatca_erpgulf.tests.test_native_enrollment_mariadb import flow
from zatca_erpgulf.zatca_erpgulf.tests.test_native_onboarding_mariadb import target, boundary, materials, connections, isolated_server, tables
from zatca_erpgulf.zatca_erpgulf.tests.test_onboarding_response import issued_body


pytestmark = pytest.mark.skipif(os.environ.get('ZATCA_RUN_ISOLATED_MARIADB') != '1', reason='Fixture-owned private Unix SQL only')


@pytest.fixture
def paused(prepared):
    t = prepared; t.transition()
    def reserve():
        with owned_worker_transaction(t.runtime) as owner:
            result = RenewalExchangeStore(owner).reserve_renewal(t.pending.record_id, actor=owner.actor, occurred_at=owner.utc_now())
            owner.commit(); return result
    def response(status=428, **options):
        request = x509.load_pem_x509_csr(base64.b64decode(t.pending.csr_data))
        options.setdefault('serial', t.serial)
        data = json.loads(issued_body(request, **options))
        data['dispositionMessage'] = 'NOT_COMPLIANT' if status == 428 else 'ISSUED'; data['tokenType'] = None
        return NativeResponse(status, 'SYNTHETIC-RENEWAL', json.dumps(data).encode())
    def retain(header, reply):
        with owned_worker_transaction(t.runtime) as owner:
            changed = RenewalExchangeStore(owner).retain_renewal_response(t.pending.record_id,
                header['record_id'], header['fence_token'], reply)
            if changed: owner.commit()
            return changed
    def admit():
        with owned_worker_transaction(t.runtime) as owner:
            value, reused = RenewalExchangeStore(owner).admit_renewal_response(t.pending.record_id,
                observed_at=owner.utc_now().replace(tzinfo=timezone.utc))
            if not reused: owner.commit()
            return value, reused
    t.reserve = reserve; t.response = response; t.retain = retain; t.admit = admit
    return t


@pytest.mark.parametrize('target', ['company', 'device'], indirect=True)
@pytest.mark.parametrize('status,state', [(200, 'RENEWAL_FINAL_READY'), (428, 'RENEWAL_CCSID_READY')])
def test_request_receipt_and_candidate_remain_separate_from_current_credentials_and_counter(paused, status, state):
    t = paused; old = chain(t); header, request = t.reserve(); reply = t.response(status)
    assert header['http_method'] == 'PATCH' and header['chain'] == t.pending.record_id and header['old_chain'] == t.chain_id
    assert json.loads(request) == {'csr': t.pending.csr_data}
    assert t.renewals()[0]['state'] == 'RENEWAL_PENDING'
    assert t.retain(header, reply) and t.renewals()[0]['state'] == 'RENEWAL_RESPONSE'
    value, reused = t.admit(); assert not reused and value.public_key_sha256 == header['public_key_sha256']
    assert t.renewals()[0]['state'] == state and chain(t)['last_icv'] == old['last_icv']
    assert chain(t)['certificate_sha256'] == old['certificate_sha256'] and chain(t)['renewal_hold'] == t.pending.record_id
    saved = t.runtime.get_doc(t.selected.doctype, t.selected.name)
    assert all(saved.get(key) == value for key, value in t.old_values.items())
    commits = t.database.commits
    assert not t.retain(header, reply) and t.admit()[1] and t.database.commits == commits
    with owned_worker_transaction(t.runtime) as owner:
        h, b, receipt, body = RenewalExchangeStore(owner).open_attempt(header['record_id'])
        assert dict(h) == header and b == request and body == reply.body and receipt['http_status'] == status
        with pytest.raises(DispatchStoreError): OnboardingStore(owner.database,
            storage_namespace=owner.storage_namespace, cipher=owner.cipher, owner_check=owner.owner_current).open_attempt(header['record_id'])
    assert len(t.flow.calls) == t.initial_calls; t.b.request.assert_not_called()


def test_reservation_with_unknown_outcome_cannot_be_replaced_cancelled_or_overwritten(paused):
    t = paused; header, _ = t.reserve(); commits = t.database.commits
    with pytest.raises(DispatchStoreError): t.reserve()
    with pytest.raises(NativeRenewalError): t.transition('cancel')
    with pytest.raises(DispatchStoreError): t.admit()
    assert t.database.commits == commits and t.renewals()[0]['renewal_attempt'] == header['record_id']


@pytest.mark.parametrize('fault', ['malformed', 'wrong-key', 'wrong-vat', 'wrong-unit', 'technical', 'bare428'])
def test_nonadmissible_response_stays_retained_without_a_second_reservation(paused, fault):
    from cryptography.hazmat.primitives.asymmetric import ec
    t = paused; header, _ = t.reserve()
    reply = t.response(**({'key': ec.generate_private_key(ec.SECP256K1())} if fault == 'wrong-key' else
        {'taxpayer': 'OTHER'} if fault == 'wrong-vat' else {'serial': 'OTHER'} if fault == 'wrong-unit' else {}))
    if fault in ('malformed', 'technical', 'bare428'):
        reply = NativeResponse(503 if fault == 'technical' else 428, '', b'PRIVATE' if fault == 'malformed' else b'{}')
    assert t.retain(header, reply); commits = t.database.commits
    with pytest.raises(DispatchStoreError, match='renewal_response_binding_review') as caught: t.admit()
    assert caught.value.__context__ is None
    with pytest.raises(DispatchStoreError): t.reserve()
    assert t.database.commits == commits and t.renewals()[0]['state'] == 'RENEWAL_RESPONSE'
    with owned_worker_transaction(t.runtime) as owner:
        assert RenewalExchangeStore(owner).open_attempt(header['record_id'])[3] == reply.body


@pytest.mark.parametrize('stage', ['reservation', 'receipt', 'admission'])
def test_lost_commit_ack_keeps_one_exact_request_and_recovers_saved_response(paused, monkeypatch, stage):
    t = paused; header = reply = None
    if stage != 'reservation': header, _ = t.reserve(); reply = t.response()
    if stage == 'admission': t.retain(header, reply)
    commit = t.database.commit
    def lost(): commit(); raise RuntimeError('PRIVATE LOST ACK')
    monkeypatch.setattr(t.database, 'commit', lost)
    with pytest.raises(WorkerTransactionError) as caught:
        if stage == 'reservation': t.reserve()
        elif stage == 'receipt': t.retain(header, reply)
        else: t.admit()
    assert caught.value.commit_uncertain
    monkeypatch.setattr(t.database, 'commit', commit); commits = t.database.commits
    if stage == 'reservation':
        with pytest.raises(DispatchStoreError): t.reserve()
    elif stage == 'receipt': assert not t.retain(header, reply)
    else: assert t.admit()[1]
    assert t.database.commits == commits
    assert t.database.sql('SELECT COUNT(*) AS n FROM `tabZATCA Onboarding Attempt` WHERE chain=%s',
        (t.pending.record_id,), as_dict=True)[0]['n'] == 1


@pytest.mark.parametrize('fault', ['fence', 'receipt-replacement', 'head'])
def test_wrong_fence_or_changed_head_never_projects_a_candidate(paused, fault):
    t = paused; header, _ = t.reserve(); reply = t.response()
    if fault == 'fence':
        with pytest.raises(DispatchStoreError): t.retain(dict(header, fence_token='INVALID'), reply)
        assert t.renewals()[0]['state'] == 'RENEWAL_PENDING'
    elif fault == 'receipt-replacement':
        t.retain(header, reply)
        with pytest.raises(DispatchStoreError): t.retain(header, NativeResponse(428, '', b'CHANGED'))
    else:
        with t.connection.cursor() as cursor:
            cursor.execute('UPDATE `tabZATCA Issuing Chain` SET last_icv=%s WHERE name=%s', ('28', t.chain_id))
        t.connection.commit()
        assert t.retain(header, reply)  # Preserve late evidence before current admission.
        with pytest.raises(DispatchStoreError): t.admit()


def test_failure_after_request_insert_rolls_back_the_attempt_and_pending_pointer(paused, monkeypatch):
    t = paused; changed = RenewalExchangeStore._changed_once
    def fail(store): changed(store); raise RuntimeError('PRIVATE WRITE')
    monkeypatch.setattr(RenewalExchangeStore, '_changed_once', fail)
    with pytest.raises(RuntimeError): t.reserve()
    assert t.renewals()[0]['state'] == 'PAUSED_LOCAL' and t.renewals()[0]['renewal_attempt'] is None
    assert t.database.sql('SELECT COUNT(*) AS n FROM `tabZATCA Onboarding Attempt` WHERE chain=%s',
        (t.pending.record_id,), as_dict=True)[0]['n'] == 0


@pytest.mark.parametrize('status,state', [(200, 'RENEWAL_FINAL_READY'), (428, 'RENEWAL_CCSID_READY')])
def test_saved_review_adopts_real_custody_without_transport_secret_projection_or_activation(paused, status, state):
    t = paused; header, _ = t.reserve(); t.retain(header, t.response(status)); commits = t.database.commits
    result = review_retained_renewal(t.pending.record_id, runtime=t.runtime, translate=lambda text:'AR:'+text)
    assert result['state'] == state and result['candidate_active'] is False and not result['reused']
    assert 'AR:' in result['message'] and 'PRIVATE' not in str(result) and t.database.commits == commits+1
    assert set(result) == {'renewal_id', 'old_chain', 'state', 'reused', 'candidate_active', 'candidate_epoch_id', 'message'}
    assert (result['candidate_epoch_id'] is not None) is (status==200)
    assert review_retained_renewal(t.pending.record_id, runtime=t.runtime, translate=str)['reused']
    assert t.database.commits == commits+1 and len(t.flow.calls) == t.initial_calls
    assert chain(t)['last_icv'] == '27' and chain(t)['renewal_hold'] == t.pending.record_id


@pytest.mark.parametrize('denial', ['manager', 'owner-read', 'owner-write', 'company-read', 'chain-read', 'renewal-read', 'unit-read', 'rollout'])
def test_current_permissions_precede_pending_material_decryption(paused, monkeypatch, denial):
    t = paused; header, _ = t.reserve(); t.retain(header, t.response()); commits = t.database.commits
    if denial == 'manager': t.runtime.get_roles = lambda actor: []
    elif denial == 'rollout': t.runtime.conf['zatca_native_dispatch'] = 0
    else:
        t.runtime.has_permission = lambda dt, op, *, doc, user, raise_exception=True: not (
            denial.startswith('owner-') and dt == t.selected.doctype and doc.name == t.selected.name and op == denial.removeprefix('owner-')
            or denial == 'company-read' and dt == 'Company' and op == 'read'
            or denial == 'chain-read' and dt == 'ZATCA Issuing Chain'
            or denial == 'renewal-read' and dt == 'ZATCA CSID Renewal'
            or denial == 'unit-read' and dt == 'ZATCA EGS Unit')
    from unittest.mock import Mock
    decrypt = Mock(side_effect=AssertionError('Private pending custody must remain closed'))
    monkeypatch.setattr(RenewalExchangeStore, '_context', decrypt)
    with pytest.raises(NativeRenewalError): review_retained_renewal(t.pending.record_id, runtime=t.runtime, translate=str)
    decrypt.assert_not_called()
    assert t.database.commits == commits and t.renewals()[0]['state'] == 'RENEWAL_RESPONSE'


@pytest.mark.parametrize('status',[200,428])
def test_saved_review_lost_commit_ack_recovers_the_same_candidate_without_another_request(paused, monkeypatch,status):
    t = paused; header, _ = t.reserve(); t.retain(header, t.response(status)); commit = t.database.commit
    def lost(): commit(); raise RuntimeError('PRIVATE LOST ACK')
    monkeypatch.setattr(t.database, 'commit', lost)
    with pytest.raises(NativeRenewalError) as caught:
        review_retained_renewal(t.pending.record_id, runtime=t.runtime, translate=str)
    assert caught.value.commit_uncertain and caught.value.__context__ is None
    monkeypatch.setattr(t.database, 'commit', commit); commits = t.database.commits
    candidate=t.renewals()[0]['candidate_epoch_id']
    assert review_retained_renewal(t.pending.record_id, runtime=t.runtime, translate=str)['reused']
    assert t.database.commits == commits and t.renewals()[0]['renewal_attempt'] == header['record_id']
    assert t.renewals()[0]['candidate_epoch_id']==candidate and (candidate is not None) is (status==200)


@pytest.mark.parametrize('table', ['tabZATCA Issuing Chain', 'tabZATCA CSID Renewal', 'tabZATCA Onboarding Attempt'])
def test_nontransactional_request_storage_cannot_leave_a_partial_reservation(paused, table):
    t = paused; commits = t.database.commits
    try:
        with t.connection.cursor() as cursor: cursor.execute('ALTER TABLE `'+table+'` ENGINE=MyISAM')
        error, code = ((IdentityInventoryError, 'native_identity_inventory_engine') if table == 'tabZATCA CSID Renewal'
            else (DispatchStoreError, 'onboarding_transactional_storage'))
        with pytest.raises(error, match=code): t.reserve()
        assert t.database.commits == commits and t.renewals()[0]['state'] == 'PAUSED_LOCAL'
        assert t.renewals()[0]['renewal_attempt'] is None
        assert t.database.sql('SELECT COUNT(*) AS n FROM `tabZATCA Onboarding Attempt` WHERE chain=%s',
            (t.pending.record_id,), as_dict=True)[0]['n'] == 0
    finally:
        t.connection.rollback()
        with t.connection.cursor() as cursor: cursor.execute('ALTER TABLE `'+table+'` ENGINE=InnoDB')
