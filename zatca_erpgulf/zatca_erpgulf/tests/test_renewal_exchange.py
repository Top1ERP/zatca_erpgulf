"""Renewal wire/purpose contracts using synthetic CSR, CA and HTTP only."""

from dataclasses import replace
import hashlib
import base64
import json
import pickle
import csv
import inspect
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from zatca_erpgulf.zatca_erpgulf import renewal_transport as transport
from zatca_erpgulf.zatca_erpgulf.api_routing import resolve_api_route
from zatca_erpgulf.zatca_erpgulf.native_transport import NativeTransportError
from zatca_erpgulf.zatca_erpgulf.credential_snapshot import authentication_certificate_der
from zatca_erpgulf.zatca_erpgulf.worker_transaction import OWNED_WORKER
from zatca_erpgulf.zatca_erpgulf.onboarding_response import parse_issued_csid, parse_renewed_csid, OnboardingResponseError
from zatca_erpgulf.zatca_erpgulf.tests.test_native_transport import exchange
from zatca_erpgulf.zatca_erpgulf.tests.test_onboarding_response import material, NOW, issued_body
from zatca_erpgulf.zatca_erpgulf import renewal_response_review as review
from zatca_erpgulf.zatca_erpgulf.native_renewal import NativeRenewalError


def invocation(exchange, material):
    data = json.loads(material.body)
    authorization = "Basic " + base64.b64encode((data["binarySecurityToken"] + ":" + data["secret"]).encode()).decode()
    fingerprint = hashlib.sha256(authentication_certificate_der(authorization)).hexdigest()
    route = resolve_api_route({'custom_select': 'Production', 'custom_production_url': 'https://example.invalid/core'},
        'production/csids', method='PATCH')
    body = b'{"csr":"SYNTHETIC"}'
    return transport.RenewalInvocation('30000000-0000-4000-8000-000000000001',
        '30000000-0000-4000-8000-000000000002', '30000000-0000-4000-8000-000000000003',
        '30000000-0000-4000-8000-000000000004', 'a'*64, 'b'*64, 'c'*64, fingerprint,
        'fictional.invalid', 'operator', route, hashlib.sha256(body).hexdigest(), body, '123456', authorization)


@pytest.mark.parametrize('status', [200, 400, 401, 428, 503])
def test_renewal_sends_one_patch_with_old_auth_and_otp_without_status_inference(exchange, material, status):
    value = invocation(exchange, material); exchange.response.status_code = status
    result = transport.invoke_renewal_request(value, runtime=exchange.runtime)
    prepared = exchange.adapter.send.call_args.args[0]
    assert prepared.method == 'PATCH' and prepared.body is value.request_bytes
    assert prepared.headers['Authorization'] == value.authorization and prepared.headers['OTP'] == '123456'
    assert 'Clearance-Status' not in prepared.headers and result.http_status == status
    exchange.factory.assert_called_once_with(max_retries=0)
    exchange.adapter.send.assert_called_once()
    assert 'PRIVATE' not in repr(value)
    with pytest.raises(TypeError): pickle.dumps(value)


@pytest.mark.parametrize('fault', ['otp', 'auth', 'digest', 'site', 'actor', 'old-chain', 'pause', 'preparation', 'purpose', 'endpoint', 'http', 'certificate'])
def test_invalid_renewal_capability_cannot_construct_an_http_adapter(exchange, material, fault):
    value = invocation(exchange, material)
    change = {'otp': {'otp': '12345\n'}, 'auth': {'authorization': 'Basic PRIVATE\n'},
        'digest': {'request_sha256': '0'*64}, 'site': {'site': 'OTHER'}, 'actor': {'actor': 'OTHER'},
        'old-chain': {'old_chain_id': 'INVALID'}, 'pause': {'pause_sha256': 'INVALID'},
        'preparation': {'preparation_sha256': 'INVALID'},
        'purpose': {'route': replace(value.route, required_credential='compliance')},
        'endpoint': {'route': replace(value.route, endpoint='compliance')},
        'http': {'route': replace(value.route, url='http://example.invalid/core/production/csids')},
        'certificate': {'old_certificate_sha256': 'f'*64}}[fault]
    with pytest.raises(NativeTransportError) as caught:
        transport.invoke_renewal_request(replace(value, **change), runtime=exchange.runtime)
    assert not caught.value.invoked and caught.value.__context__ is None
    exchange.factory.assert_not_called()


def test_a_partial_renewal_response_never_triggers_post_fallback_or_another_patch(exchange, material):
    exchange.response.raw.read1.side_effect = [b'PARTIAL', RuntimeError('PRIVATE')]
    with pytest.raises(NativeTransportError) as caught:
        transport.invoke_renewal_request(invocation(exchange, material), runtime=exchange.runtime)
    assert caught.value.invoked and caught.value.__context__ is None
    exchange.adapter.send.assert_called_once()
    assert exchange.adapter.send.call_args.args[0].method == 'PATCH'


def response_body(material, status):
    data = json.loads(material.body)
    data['dispositionMessage'] = 'NOT_COMPLIANT' if status == 428 else 'ISSUED'
    data['tokenType'] = None
    return json.dumps(data).encode()


@pytest.mark.parametrize('status', [200, 428])
def test_renewal_candidate_matches_new_csr_but_does_not_relax_initial_issuance(material, status):
    body = response_body(material, status)
    candidate = parse_renewed_csid(status, body, intent=material.header, csr=material.raw, observed_at=NOW)
    assert candidate.public_key_sha256 == material.header['public_key_sha256']
    assert 'PRIVATE' not in repr(candidate) and not hasattr(candidate, 'active')
    with pytest.raises(OnboardingResponseError):
        parse_issued_csid(status, body, intent=material.header, csr=material.raw, observed_at=NOW)


@pytest.mark.parametrize('fault', ['bare', 'disposition', 'missing-token', 'negative-request', 'errors', 'duplicate',
    'wrong-key', 'wrong-vat', 'wrong-unit', 'expired', 'status'])
def test_http428_requires_a_complete_valid_candidate_and_preserves_safe_errors(material, fault):
    body = response_body(material, 428); data = json.loads(body); status = 428
    if fault == 'bare': body = b'{}'
    elif fault == 'disposition': data['dispositionMessage'] = 'ISSUED'
    elif fault == 'missing-token': data['binarySecurityToken'] = None
    elif fault == 'negative-request': data['requestID'] = -2
    elif fault == 'errors': data['errors'] = ['PRIVATE']
    elif fault == 'duplicate': body = body[:-1]+b',"secret":"OTHER-PRIVATE"}'
    elif fault == 'status': status = 401
    else:
        from datetime import datetime
        from cryptography.hazmat.primitives.asymmetric import ec
        options = {'wrong-key': {'key': ec.generate_private_key(ec.SECP256K1())}, 'wrong-vat': {'taxpayer': 'OTHER'},
            'wrong-unit': {'serial': 'OTHER'}, 'expired': {'after': datetime(2025, 1, 1)}}[fault]
        data = json.loads(issued_body(material.csr, **options)); data['dispositionMessage'] = 'NOT_COMPLIANT'
    if fault not in ('bare', 'duplicate'): body = json.dumps(data).encode()
    with pytest.raises(OnboardingResponseError) as caught:
        parse_renewed_csid(status, body, intent=material.header, csr=material.raw, observed_at=NOW)
    assert caught.value.__context__ is None and 'PRIVATE' not in str(caught.value)


def test_review_has_one_translated_failure_and_a_static_english_diagnostic(monkeypatch):
    runtime = SimpleNamespace(flags={'parent': True}, log_error=Mock())
    monkeypatch.setattr(review, 'frappe', runtime); monkeypatch.setattr(review, '_', lambda text:'AR:'+text)
    def failed(*args, **kwargs):
        assert runtime.flags['mute_messages'] is True
        raise NativeRenewalError('renewal_response_review_commit_unknown', commit_uncertain=True)
    monkeypatch.setattr(review, 'review_retained_renewal', failed)
    with pytest.raises(NativeRenewalError) as caught:
        inspect.unwrap(review.review_saved_renewal_response)('SYNTHETIC')
    assert caught.value.__context__ is None and str(caught.value) == 'AR:'+review.REVIEW
    assert caught.value.commit_uncertain and runtime.flags == {'parent': True}
    assert runtime.log_error.call_args.kwargs['message'] == 'renewal_response_review_commit_unknown'


def test_review_display_messages_have_arabic_catalog_entries():
    path = Path(__file__).resolve().parents[2]/'translations'/'ar.csv'
    with path.open() as stream: catalog = {row[0]:row[1] for row in csv.reader(stream) if len(row) >= 2}
    for key in (review.REVIEW, review.COMPLIANCE, review.PRODUCTION, 'Review Saved Renewal Response', 'Saved Renewal Response Review'):
        assert key in catalog and catalog[key] != key


def test_root_transport_rejects_owned_sql_transaction_before_constructing_http(exchange, material):
    token = OWNED_WORKER.set(object())
    try:
        with pytest.raises(NativeTransportError):
            transport.invoke_renewal_request(invocation(exchange, material), runtime=exchange.runtime)
    finally:
        OWNED_WORKER.reset(token)
    exchange.factory.assert_not_called()
