"""Owned root PATCH on private fixture SQL with transport fully intercepted.

The actual source coordinator, wire guard and custody run together. CA, ERP,
receipts and originals are synthetic; no installed or authority action occurs.
"""

from dataclasses import replace
import json
import os
from unittest.mock import Mock

import pytest

from zatca_erpgulf.zatca_erpgulf import renewal_request as request, renewal_transport as transport
from zatca_erpgulf.zatca_erpgulf.native_renewal import NativeRenewalError
from zatca_erpgulf.zatca_erpgulf.native_transport import NativeResponse, NativeTransportError
from zatca_erpgulf.zatca_erpgulf.renewal_exchange import RenewalExchangeStore
from zatca_erpgulf.zatca_erpgulf.worker_transaction import OWNED_WORKER, owned_worker_transaction
from zatca_erpgulf.zatca_erpgulf.tests.test_renewal_readiness_mariadb import issuer, original
from zatca_erpgulf.zatca_erpgulf.tests.test_renewal_exchange_mariadb import paused
from zatca_erpgulf.zatca_erpgulf.tests.test_renewal_pause_mariadb import prepared, chain
from zatca_erpgulf.zatca_erpgulf.tests.test_native_renewal_mariadb import active
from zatca_erpgulf.zatca_erpgulf.tests.test_native_enrollment_mariadb import flow
from zatca_erpgulf.zatca_erpgulf.tests.test_native_onboarding_mariadb import target, boundary, materials, connections, isolated_server, tables


pytestmark = pytest.mark.skipif(os.environ.get('ZATCA_RUN_ISOLATED_MARIADB') != '1', reason='Fixture-owned private Unix SQL only')


@pytest.fixture
def coordinated(issuer, paused, monkeypatch):
    t = paused
    sent = []
    t.status = 428
    # Reuse the response-only fixture helper, after saving genuine native
    # originals in each test and pausing. No fixture pre-reserves a root call.
    def exchange(url, body, headers, **options):
        assert OWNED_WORKER.get() is None and options['method'] == 'PATCH'
        observer = t.connections()
        try:
            with observer.cursor() as cursor:
                cursor.execute('SELECT state,renewal_attempt FROM `tabZATCA CSID Renewal` '
                    'WHERE name=%s FOR UPDATE NOWAIT', (t.pending.record_id,))
                state, attempt = cursor.fetchone()
                assert state == 'RENEWAL_PENDING'
                cursor.execute('SELECT state,request_header FROM `tabZATCA Onboarding Attempt` '
                    'WHERE name=%s FOR UPDATE NOWAIT', (attempt,))
                state, header = cursor.fetchone()
                assert state == 'RESERVED'
                assert json.loads(header)['http_method'] == 'PATCH'
                cursor.execute('SELECT name FROM `tabZATCA Issuing Chain` WHERE name=%s FOR UPDATE NOWAIT', (t.chain_id,))
                assert cursor.fetchone() == (t.chain_id,)
        finally:
            observer.close()
        sent.append((url, body, headers))
        return t.response(t.status)
    t.sent = sent
    t.exchange = Mock(side_effect=exchange)
    monkeypatch.setattr(transport, '_exchange', t.exchange)
    t.run = lambda: request.request_native_renewal(t.pending.record_id, runtime=t.runtime, translate=str)
    return t


def before_pause_original(t, *args, **options):
    """Build fixture data before a real owned pause, never bypass runtime hold."""
    t.transition('cancel')
    values = original(t, *args, **options)
    t.pending = t.prepare_renewal()
    t.transition()
    return values


def current_renewal(t):
    # Cancellation followed by another preparation leaves immutable history.
    # SQL row order does not identify which flow this operation is inspecting.
    rows = [row for row in t.renewals() if row['record_id'] == t.pending.record_id]
    assert len(rows) == 1
    return rows[0]


@pytest.mark.parametrize('target', ['company', 'device'], indirect=True)
@pytest.mark.parametrize('status,state', [(200, 'RENEWAL_FINAL_READY'), (428, 'RENEWAL_CCSID_READY')])
def test_native_request_commits_before_one_patch_and_preserves_all_active_material(coordinated, status, state):
    t = coordinated
    before_pause_original(t)
    t.status = status
    old = chain(t)
    result = t.run()
    assert result['state'] == state and not result['candidate_active']
    assert len(t.sent) == 1 and t.run()['reused'] and len(t.sent) == 1
    url, body, headers = t.sent[0]
    assert json.loads(body) == {'csr': t.pending.csr_data}
    assert headers['OTP'] == '123456' and headers['Authorization'].startswith('Basic ')
    assert url.endswith('/production/csids') and chain(t) == old
    saved = t.runtime.get_doc(t.selected.doctype, t.selected.name)
    assert all(saved.get(key) == value for key, value in t.old_values.items())
    assert 'Authorization' not in str(result) and 'csr' not in result
    t.b.request.assert_not_called()


def test_empty_native_ledger_is_valid_but_does_not_grant_activation(coordinated):
    t = coordinated
    assert t.run()['state'] == 'RENEWAL_CCSID_READY'
    assert len(t.sent) == 1 and chain(t)['last_icv'] == '0'


@pytest.mark.parametrize('mode', ['prepared', 'unknown', 'technical', 'rejected', 'accepted-with-later-unknown'])
def test_open_old_delivery_refuses_root_reservation_and_http(coordinated, mode):
    t = coordinated
    before_pause_original(t, mode)
    commits = t.database.commits
    with pytest.raises(NativeRenewalError):
        t.run()
    assert t.database.commits == commits and not t.sent
    assert current_renewal(t)['renewal_attempt'] is None


def test_accepted_linked_correction_closes_old_rejection_before_request(coordinated):
    t = coordinated
    t.transition('cancel')
    first = original(t, 'rejected')
    original(t, replaces=first)
    t.pending = t.prepare_renewal()
    t.transition()
    assert t.run()['state'] == 'RENEWAL_CCSID_READY' and len(t.sent) == 1


@pytest.mark.parametrize('fault', ['otp', 'permission', 'route', 'head', 'actor', 'digest'])
def test_preflight_changes_preserve_one_unknown_request_without_http(coordinated, monkeypatch, fault):
    t = coordinated
    preflight = request._preflight
    def changed(value, *, runtime):
        if fault == 'permission':
            runtime.has_permission = lambda dt, operation, *, doc, user, raise_exception=True: dt != 'ZATCA EGS Unit'
        elif fault == 'actor':
            runtime.session.user = 'OTHER'
        elif fault == 'digest':
            value = replace(value, delivery_sha256='f' * 64)
        else:
            with t.connection.cursor() as cursor:
                if fault == 'otp':
                    cursor.execute('UPDATE `tab' + t.selected.doctype + '` SET custom_otp=%s WHERE name=%s', ('654321', t.selected.name))
                elif fault == 'route':
                    cursor.execute('UPDATE `tabCompany` SET custom_production_url=%s WHERE name=%s', ('https://other.invalid/core', t.b.company.name))
                else:
                    cursor.execute('UPDATE `tabZATCA Issuing Chain` SET last_icv=%s WHERE name=%s', ('1', t.chain_id))
            t.connection.commit()
        return preflight(value, runtime=runtime)
    monkeypatch.setattr(request, '_preflight', changed)
    with pytest.raises(NativeRenewalError):
        t.run()
    assert not t.sent and t.exchange.call_count == 0
    assert current_renewal(t)['state'] == 'RENEWAL_PENDING'


def test_timeout_never_grants_another_request_even_with_new_otp(coordinated):
    t = coordinated
    t.exchange.side_effect = NativeTransportError('synthetic_timeout', invoked=True)
    with pytest.raises(NativeRenewalError):
        t.run()
    t.exchange.reset_mock()
    with pytest.raises(NativeRenewalError) as caught:
        t.run()
    assert caught.value.code == 'renewal_request_outcome_unknown'
    t.exchange.assert_not_called()


@pytest.mark.parametrize('status', [400, 401, 503])
def test_negative_receipt_is_retained_before_admission_and_cannot_be_sent_again(coordinated, status):
    t = coordinated
    t.exchange.side_effect = lambda *args, **options: NativeResponse(status, 'SYNTHETIC', b'{"errors":[]}')
    with pytest.raises(NativeRenewalError):
        t.run()
    t.exchange.assert_called_once()
    assert current_renewal(t)['state'] == 'RENEWAL_RESPONSE'
    with pytest.raises(NativeRenewalError):
        t.run()
    t.exchange.assert_called_once()
    with owned_worker_transaction(t.runtime) as owner:
        value = RenewalExchangeStore(owner).open_attempt(current_renewal(t)['renewal_attempt'])
        assert value[2]['http_status'] == status and value[3] == b'{"errors":[]}'


def test_late_permission_revocation_does_not_discard_exact_response(coordinated):
    t = coordinated
    exchange = t.exchange.side_effect
    def revoke(*args, **kwargs):
        response = exchange(*args, **kwargs)
        t.runtime.has_permission = lambda dt, operation, *, doc, user, raise_exception=True: dt != 'ZATCA EGS Unit'
        return response
    t.exchange.side_effect = revoke
    with pytest.raises(NativeRenewalError):
        t.run()
    assert len(t.sent) == 1 and current_renewal(t)['state'] == 'RENEWAL_RESPONSE'
    t.runtime.has_permission = lambda dt, operation, *, doc, user, raise_exception=True: True
    try:
        result = t.run()
    except NativeRenewalError as error:
        pytest.fail(error.code)
    assert result['state'] == 'RENEWAL_CCSID_READY' and len(t.sent) == 1


@pytest.mark.parametrize('stage', ['reservation', 'receipt', 'admission'])
def test_lost_commit_ack_keeps_saved_request_or_response_without_retransmission(coordinated, monkeypatch, stage):
    t = coordinated
    commit = t.database.commit
    count = 0
    def lost():
        nonlocal count
        commit()
        count += 1
        if count == {'reservation': 1, 'receipt': 2, 'admission': 3}[stage]:
            raise RuntimeError('PRIVATE LOST ACK')
    monkeypatch.setattr(t.database, 'commit', lost)
    with pytest.raises(NativeRenewalError) as caught:
        t.run()
    assert caught.value.commit_uncertain
    monkeypatch.setattr(t.database, 'commit', commit)
    sent = len(t.sent)
    if stage == 'reservation':
        with pytest.raises(NativeRenewalError):
            t.run()
        assert sent == 0
    else:
        assert t.run()['state'] == 'RENEWAL_CCSID_READY' and sent == 1
    assert len(t.sent) == sent


def test_receipt_replay_does_not_require_the_now_expired_or_cleared_otp(coordinated):
    t = coordinated
    t.run()
    with t.connection.cursor() as cursor:
        cursor.execute('UPDATE `tab' + t.selected.doctype + '` SET custom_otp=%s WHERE name=%s', ('', t.selected.name))
    t.connection.commit()
    assert t.run()['reused'] and len(t.sent) == 1


@pytest.mark.parametrize('otp', ['', '١٢٣٤٥٦', '12345\n'])
def test_invalid_saved_otp_never_reserves_a_request(coordinated, otp):
    t = coordinated
    with t.connection.cursor() as cursor:
        cursor.execute('UPDATE `tab' + t.selected.doctype + '` SET custom_otp=%s WHERE name=%s', (otp, t.selected.name))
    t.connection.commit()
    with pytest.raises(NativeRenewalError) as caught:
        t.run()
    assert caught.value.code == 'renewal_request_otp_required'
    assert not t.sent and current_renewal(t)['renewal_attempt'] is None


def test_second_operator_during_http_observes_unknown_reservation_and_cannot_send(coordinated):
    t = coordinated
    exchange = t.exchange.side_effect
    observed = []
    def competing(*args, **kwargs):
        with pytest.raises(NativeRenewalError) as caught:
            t.run()
        observed.append(caught.value.code)
        return exchange(*args, **kwargs)
    t.exchange.side_effect = competing
    assert t.run()['state'] == 'RENEWAL_CCSID_READY'
    assert observed == ['renewal_request_outcome_unknown'] and len(t.sent) == 1


def test_late_head_drift_keeps_response_but_refuses_candidate_admission(coordinated):
    t = coordinated
    exchange = t.exchange.side_effect
    captured = []
    def changed(*args, **kwargs):
        response = exchange(*args, **kwargs)
        captured.append(response.body)
        with t.connection.cursor() as cursor:
            cursor.execute('UPDATE `tabZATCA Issuing Chain` SET last_icv=%s WHERE name=%s', ('1', t.chain_id))
        t.connection.commit()
        return response
    t.exchange.side_effect = changed
    with pytest.raises(NativeRenewalError):
        t.run()
    assert len(t.sent) == 1 and current_renewal(t)['state'] == 'RENEWAL_RESPONSE'
    assert current_renewal(t)['candidate_epoch_id'] is None
    with owned_worker_transaction(t.runtime) as owner:
        _header, _body, receipt, raw = RenewalExchangeStore(owner).open_attempt(current_renewal(t)['renewal_attempt'])
        assert receipt['http_status'] == 428 and raw == captured[0]


def test_first_document_after_coordinated_renewal_uses_one_and_preserves_old_ledger(coordinated):
    from zatca_erpgulf.zatca_erpgulf.renewal_activation import activate_renewal_epoch
    t = coordinated
    before_pause_original(t)
    t.status = 200
    candidate = t.run()['candidate_epoch_id']
    old = chain(t)
    activate_renewal_epoch(t.pending.record_id, 'Synthetic coordinated renewal activation.', runtime=t.runtime, translate=str)
    previous = chain(t)
    assert previous['last_icv'] == old['last_icv'] == '1' and previous['active'] == 0
    old_chain_id = t.chain_id
    t.chain_id = candidate
    issued = original(t)
    assert issued['icv'] == '1' and len(t.sent) == 1
    assert t.database.sql('SELECT last_icv FROM `tabZATCA Issuing Chain` WHERE name=%s', (old_chain_id,), as_dict=True)[0]['last_icv'] == '1'


def test_preflight_reopens_delivery_evidence_instead_of_reusing_previous_report(coordinated, monkeypatch):
    t = coordinated
    issued = before_pause_original(t)
    preflight = request._preflight
    def changed(value, *, runtime):
        with t.connection.cursor() as cursor:
            cursor.execute('UPDATE `tabZATCA Dispatch Attempt` SET receipt_ciphertext=%s WHERE issuance=%s',
                ('SYNTHETIC INVALID', issued['record_id']))
        t.connection.commit()
        return preflight(value, runtime=runtime)
    monkeypatch.setattr(request, '_preflight', changed)
    with pytest.raises(NativeRenewalError):
        t.run()
    assert current_renewal(t)['state'] == 'RENEWAL_PENDING' and not t.sent
