"""428 -> bound check custody -> Final -> inactive epoch on private Unix SQL.

XML fixtures are unsigned observations with synthetic embedded certificates,
not SDK/signature/financial acceptance. No sender, live site or authority is used.
"""

import base64
from datetime import datetime, timezone
import json
import os
from uuid import UUID, uuid5, uuid4

from cryptography import x509
from cryptography.hazmat.primitives import serialization
import pytest

from zatca_erpgulf.zatca_erpgulf.api_routing import resolve_api_route
from zatca_erpgulf.zatca_erpgulf.artifact_evidence import inspect_invoice_artifact
from zatca_erpgulf.zatca_erpgulf.certificate_evidence import parse_public_certificate_text
from zatca_erpgulf.zatca_erpgulf.compliance_evidence import ComplianceEvidenceError
from zatca_erpgulf.zatca_erpgulf.dispatch_store import DispatchStoreError
from zatca_erpgulf.zatca_erpgulf.native_renewal import NativeRenewalError
from zatca_erpgulf.zatca_erpgulf.native_transport import NativeResponse
from zatca_erpgulf.zatca_erpgulf.renewal_followup import RenewalFollowupStore, STEP_CLASSIFICATION
from zatca_erpgulf.zatca_erpgulf.renewal_response_review import review_retained_renewal
from zatca_erpgulf.zatca_erpgulf.worker_transaction import owned_worker_transaction, WorkerTransactionError
from zatca_erpgulf.zatca_erpgulf.tests import test_native_enrollment_mariadb as enrollment_tests
from zatca_erpgulf.zatca_erpgulf.tests import test_renewal_exchange_mariadb as exchange_tests
from zatca_erpgulf.zatca_erpgulf.tests.test_renewal_exchange_mariadb import paused, prepared, chain, active
from zatca_erpgulf.zatca_erpgulf.tests.test_native_onboarding_mariadb import target as saved_target, boundary, materials, connections, isolated_server, tables
from zatca_erpgulf.zatca_erpgulf.tests.test_onboarding_response import issued_body
from zatca_erpgulf.zatca_erpgulf.tests.test_issuance_candidate import content
from zatca_erpgulf.zatca_erpgulf.tests.test_artifact_evidence import SELLER, UUID as XML_UUID
from zatca_erpgulf.zatca_erpgulf.tests.test_compliance_evidence import response as check_response


pytestmark = pytest.mark.skipif(os.environ.get('ZATCA_RUN_ISOLATED_MARIADB') != '1', reason='Fixture-owned private Unix SQL only')


@pytest.fixture
def functionality():
    return '1100'


@pytest.fixture
def ccsid_after():
    return datetime(2035, 1, 1)


@pytest.fixture
def target(boundary, materials, monkeypatch, connections, tables, request, functionality):
    t = saved_target.__wrapped__(boundary, materials, monkeypatch, connections, tables, request)
    t.b.company.tax_id = SELLER
    t.configuration = t.configuration.replace('TEST-VAT', SELLER).replace('csr.invoice.type=1100', 'csr.invoice.type=' + functionality)
    with t.connection.cursor() as cursor:
        for doc in (t.b.company, t.b.device):
            doc.custom_csr_config = t.configuration
            cursor.execute('UPDATE `tab' + doc.doctype + '` SET custom_csr_config=%s WHERE name=%s', (t.configuration, doc.name))
    t.connection.commit()

    def synthetic(csr, **options):
        options.setdefault('taxpayer', SELLER)
        return issued_body(csr, **options)

    monkeypatch.setattr(enrollment_tests, 'issued_body', synthetic)
    monkeypatch.setattr(exchange_tests, 'issued_body', synthetic)
    return t


@pytest.fixture
def flow(target, monkeypatch):
    return enrollment_tests.flow.__wrapped__(target, monkeypatch)


@pytest.fixture
def followup(paused, ccsid_after):
    t = paused
    root, _ = t.reserve()
    t.retain(root, t.response(428, after=ccsid_after))
    t.admit()
    settings = vars(t.b.company)
    t.check_route = resolve_api_route(settings, 'compliance/invoices', onboarding_only=True)
    t.final_route = resolve_api_route(settings, 'production/csids', onboarding_only=True)
    with owned_worker_transaction(t.runtime) as owner:
        context = RenewalFollowupStore(owner).context(t.pending.record_id, observed_at=owner.utc_now().replace(tzinfo=timezone.utc))
    t.steps = context.requirements.required_steps
    certificate = parse_public_certificate_text(context.issued.certificate_text)[0]

    def sample(step, cert=certificate):
        _, code, prefix = STEP_CLASSIFICATION[step]
        xml = content(cert.public_bytes(serialization.Encoding.DER), code=code, indicator=prefix + '00000')
        xml = xml.replace(XML_UUID.encode(), str(uuid5(UUID(t.pending.record_id), step)).encode())
        artifact = inspect_invoice_artifact(xml)
        return json.dumps(dict(uuid=artifact.uuid, invoiceHash=artifact.invoice_digest, invoice=base64.b64encode(xml).decode()), separators=(',', ':')).encode()

    def reserve(step, body=None):
        with owned_worker_transaction(t.runtime) as owner:
            header = RenewalFollowupStore(owner).reserve_check(t.pending.record_id, step, body or sample(step), route=t.check_route)
            owner.commit()
            return header

    def retain(header, response):
        with owned_worker_transaction(t.runtime) as owner:
            changed = RenewalFollowupStore(owner).retain(t.pending.record_id, header['record_id'], header['fence_token'], response)
            if changed:
                owner.commit()
            return changed

    def complete(*, omit=None, status=200, bad=None):
        saved = []
        for step in t.steps:
            if step == omit:
                continue
            header = reserve(step)
            saved.append(header)
            if step == bad:
                continue
            reply = NativeResponse(status, 'SYNTHETIC-CHECK', json.dumps(check_response(step=step, previous=status == 406)).encode())
            retain(header, reply)
        return saved

    def final():
        with owned_worker_transaction(t.runtime) as owner:
            result = RenewalFollowupStore(owner).reserve_final(t.pending.record_id, route=t.final_route, compliance_route=t.check_route)
            owner.commit()
            return result

    def production():
        csr = x509.load_pem_x509_csr(base64.b64decode(t.pending.csr_data))
        return NativeResponse(200, 'SYNTHETIC-FINAL', issued_body(csr, taxpayer=SELLER, serial=t.serial, request_id=3003))

    t.sample = sample
    t.check = reserve
    t.capture = retain
    t.complete = complete
    t.final = final
    t.production = production
    t.review = lambda: review_retained_renewal(t.pending.record_id, runtime=t.runtime, translate=str)
    return t


@pytest.mark.parametrize('target', ['company', 'device'], indirect=True)
@pytest.mark.parametrize('functionality', ['1000', '0100', '1100'])
def test_three_or_six_required_checks_lead_to_exact_final_and_one_inactive_epoch(followup, functionality):
    t = followup
    old = chain(t)
    headers = t.complete()
    request, body = t.final()
    assert len(headers) == (6 if functionality == '1100' else 3)
    assert json.loads(body) == {'compliance_request_id': '1001'} and request['http_method'] == 'POST'
    assert request['endpoint'] == 'production/csids' and request['previous_attempt'] == t.renewals()[0]['renewal_attempt']
    assert t.renewals()[0]['state'] == 'RENEWAL_FINAL_PENDING'
    reply = t.production()
    assert t.capture(request, reply)
    result = t.review()
    assert result['state'] == 'RENEWAL_FINAL_READY' and not result['candidate_active']
    assert result['candidate_epoch_id'] != t.chain_id and chain(t) == old
    commits = t.database.commits
    assert t.review()['reused'] and t.database.commits == commits
    assert not t.capture(request, reply) and t.database.commits == commits
    assert t.database.sql('SELECT active_epoch_id FROM `tabZATCA EGS Unit` WHERE record_id=%s',
        (t.chain_id,), as_dict=True)[0]['active_epoch_id'] == t.chain_id
    assert len(t.flow.calls) == t.initial_calls
    t.b.request.assert_not_called()


@pytest.mark.parametrize('fault', ['missing', 'unknown', 'marker', 'wrong406', 'authorization'])
def test_incomplete_unknown_or_mismatched_checks_cannot_reserve_final(followup, fault):
    t = followup
    step = t.steps[0]
    if fault in ('missing', 'unknown'):
        t.complete(**({'omit': step} if fault == 'missing' else {'bad': step}))
    else:
        headers = t.complete(bad=step)
        header = next(h for h in headers if h['step'] == step)
        body = check_response(step='OTHER' if fault == 'wrong406' else step, previous=fault == 'wrong406')
        if fault == 'marker':
            body['_zatca_compliance_status'] = 'PASS'
        t.capture(header, NativeResponse(401 if fault == 'authorization' else 406 if fault == 'wrong406' else 200, 'SYNTHETIC', json.dumps(body).encode()))
    commits = t.database.commits
    with pytest.raises(DispatchStoreError):
        t.final()
    assert t.renewals()[0]['state'] == 'RENEWAL_CCSID_READY' and t.renewals()[0]['final_attempt'] is None
    assert t.database.commits == commits


def test_one_unknown_check_never_reserves_a_replacement_or_another_step_identity(followup):
    t = followup
    header = t.check(t.steps[0])
    commits = t.database.commits
    with pytest.raises(DispatchStoreError):
        t.check(t.steps[0])
    assert t.database.commits == commits
    with owned_worker_transaction(t.runtime) as owner:
        saved, body, receipt, response = RenewalFollowupStore(owner).open_attempt(header['record_id'])
        assert receipt is None and response is None and body == t.sample(t.steps[0])


@pytest.mark.parametrize('status', [400, 401, 503])
def test_final_rejection_or_technical_failure_stays_retained_without_an_epoch_or_retry(followup, status):
    t = followup
    t.complete()
    header, _ = t.final()
    reply = NativeResponse(status, 'SYNTHETIC', b'{"code":"PRIVATE-REJECTION"}')
    t.capture(header, reply)
    with pytest.raises(NativeRenewalError):
        t.review()
    with pytest.raises(DispatchStoreError):
        t.final()
    assert t.renewals()[0]['state'] == 'RENEWAL_FINAL_RESPONSE' and t.renewals()[0]['candidate_epoch_id'] is None
    with owned_worker_transaction(t.runtime) as owner:
        assert RenewalFollowupStore(owner).open_attempt(header['record_id'])[3] == reply.body


def test_late_final_response_is_preserved_after_old_head_drift_but_admission_holds(followup):
    t = followup
    t.complete()
    header, _ = t.final()
    reply = t.production()
    with t.connection.cursor() as cursor:
        cursor.execute('UPDATE `tabZATCA Issuing Chain` SET last_icv=%s WHERE name=%s', ('28', t.chain_id))
    t.connection.commit()
    assert t.capture(header, reply)
    with pytest.raises(NativeRenewalError):
        t.review()
    assert t.renewals()[0]['candidate_epoch_id'] is None
    with owned_worker_transaction(t.runtime) as owner:
        assert RenewalFollowupStore(owner).open_attempt(header['record_id'])[3] == reply.body


def test_final_reservation_lost_commit_ack_remains_spent_without_an_automatic_retry(followup, monkeypatch):
    t = followup
    t.complete()
    commit = t.database.commit

    def lost():
        commit()
        raise RuntimeError('PRIVATE LOST ACK')

    with monkeypatch.context() as patch:
        patch.setattr(t.database, 'commit', lost)
        with pytest.raises(WorkerTransactionError) as caught:
            t.final()
        assert caught.value.commit_uncertain
    assert t.renewals()[0]['state'] == 'RENEWAL_FINAL_PENDING'
    with pytest.raises(DispatchStoreError):
        t.final()
    with pytest.raises(NativeRenewalError):
        t.review()
    assert t.renewals()[0]['candidate_epoch_id'] is None


def test_exact_step406_receipts_are_complete_without_relabelling_them_as_http200(followup):
    t = followup
    t.complete(status=406)
    header, _ = t.final()
    t.capture(header, t.production())
    assert t.review()['candidate_epoch_id']
    with owned_worker_transaction(t.runtime) as owner:
        store = RenewalFollowupStore(owner)
        context = store.context(t.pending.record_id, observed_at=owner.utc_now().replace(tzinfo=timezone.utc))
        checks = store.checks(context, route=t.check_route)
        assert all(c.http_status == 406 and c.outcome == 'ALREADY_COMPLETED_MATCHED_OBSERVATION' for c in checks.exchanges)


@pytest.mark.parametrize('ccsid_after', [datetime(2027, 1, 1)])
def test_historical_compliance_expiry_does_not_replace_current_final_certificate_validation(followup, monkeypatch, ccsid_after):
    t = followup
    t.complete()
    header, _ = t.final()
    t.capture(header, t.production())
    sql = t.database.sql

    def clock(statement, values=(), **options):
        return [{'utc_now': datetime(2030, 1, 1)}] if statement == 'SELECT UTC_TIMESTAMP(6) AS utc_now' else sql(statement, values, **options)

    monkeypatch.setattr(t.database, 'sql', clock)
    assert t.review()['state'] == 'RENEWAL_FINAL_READY'


def test_backwards_receipt_clock_preserves_raw_bytes_and_blocks_final(followup, monkeypatch):
    t = followup
    header = t.check(t.steps[0])
    sql = t.database.sql
    reply = NativeResponse(200, 'SYNTHETIC', json.dumps(check_response()).encode())

    def clock(statement, values=(), **options):
        return [{'utc_now': datetime(2020, 1, 1)}] if statement == 'SELECT UTC_TIMESTAMP(6) AS utc_now' else sql(statement, values, **options)

    with monkeypatch.context() as patch:
        patch.setattr(t.database, 'sql', clock)
        assert t.capture(header, reply)
    with owned_worker_transaction(t.runtime) as owner:
        assert RenewalFollowupStore(owner).open_attempt(header['record_id'])[3] == reply.body
    with pytest.raises((ComplianceEvidenceError, DispatchStoreError)):
        t.final()
    assert t.renewals()[0]['final_attempt'] is None


def test_old_active_certificate_cannot_substitute_for_the_pending_compliance_certificate(followup):
    t = followup
    old = parse_public_certificate_text(t.old_values['custom_certificate'])[0]
    commits = t.database.commits
    with pytest.raises(DispatchStoreError, match='dispatch_store_operation_failed'):
        t.check(t.steps[0], t.sample(t.steps[0], cert=old))
    assert t.database.commits == commits
    assert t.database.sql('SELECT COUNT(*) AS n FROM `tabZATCA Onboarding Attempt` WHERE chain=%s AND endpoint=%s',
        (t.pending.record_id, 'compliance/invoices'), as_dict=True)[0]['n'] == 0


def test_an_unattributed_attempt_blocks_final_even_when_all_known_steps_passed(followup):
    t = followup
    t.complete()
    identifier = str(uuid4())
    with t.connection.cursor() as cursor:
        cursor.execute('INSERT INTO `tabZATCA Onboarding Attempt` (name,record_id,chain,state) VALUES (%s,%s,%s,%s)',
            (identifier, identifier, t.pending.record_id, 'RESERVED'))
    t.connection.commit()
    with pytest.raises(DispatchStoreError, match='renewal_followup_unattributed_attempt'):
        t.final()
    assert t.renewals()[0]['final_attempt'] is None


def test_final_admission_lost_commit_ack_reuses_one_successor_without_another_request(followup, monkeypatch):
    t = followup
    t.complete()
    header, _ = t.final()
    t.capture(header, t.production())
    old = chain(t)
    commit = t.database.commit

    def lost():
        commit()
        raise RuntimeError('PRIVATE LOST ACK')

    with monkeypatch.context() as patch:
        patch.setattr(t.database, 'commit', lost)
        with pytest.raises(NativeRenewalError) as caught:
            t.review()
        assert caught.value.commit_uncertain
    candidate = t.renewals()[0]['candidate_epoch_id']
    commits = t.database.commits
    result = t.review()
    assert result['reused'] and result['candidate_epoch_id'] == candidate
    assert t.database.commits == commits and chain(t) == old
