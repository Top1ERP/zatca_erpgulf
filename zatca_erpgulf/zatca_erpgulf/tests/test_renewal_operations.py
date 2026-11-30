"""Pending POST transport and one-message RPC contracts, intercepted HTTP only."""

import base64
from dataclasses import replace
import hashlib
import inspect
import json
import pickle
from types import SimpleNamespace
from unittest.mock import Mock
from uuid import uuid4

import pytest

from zatca_erpgulf.zatca_erpgulf import renewal_transport as transport,renewal_operations as operations
from zatca_erpgulf.zatca_erpgulf.api_routing import resolve_api_route
from zatca_erpgulf.zatca_erpgulf.credential_snapshot import authentication_certificate_der
from zatca_erpgulf.zatca_erpgulf.native_transport import NativeTransportError
from zatca_erpgulf.zatca_erpgulf.native_renewal import NativeRenewalError
from zatca_erpgulf.zatca_erpgulf.worker_transaction import OWNED_WORKER
from zatca_erpgulf.zatca_erpgulf.tests.test_native_transport import exchange
from zatca_erpgulf.zatca_erpgulf.tests.test_onboarding_response import material


def invocation(material,endpoint):
    data=json.loads(material.body)
    authorization='Basic '+base64.b64encode((data['binarySecurityToken']+':'+data['secret']).encode()).decode()
    route=resolve_api_route({'custom_select':'Production','custom_production_url':'https://example.invalid/core'},endpoint,onboarding_only=True)
    body=b'{"SYNTHETIC":"EXACT"}'
    return transport.RenewalFollowupInvocation(*(str(uuid4()) for _ in range(5)),'a'*64,
        hashlib.sha256(authentication_certificate_der(authorization)).hexdigest(),'fictional.invalid','operator',route,
        hashlib.sha256(body).hexdigest(),body,authorization)


@pytest.mark.parametrize('endpoint',['compliance/invoices','production/csids'])
@pytest.mark.parametrize('status',[200,400,401,406,503])
def test_pending_followup_uses_one_post_without_otp_fallback_or_status_inference(exchange,material,endpoint,status):
    value=invocation(material,endpoint);exchange.response.status_code=status
    result=transport.invoke_renewal_followup(value,runtime=exchange.runtime)
    prepared=exchange.adapter.send.call_args.args[0]
    assert prepared.method=='POST' and prepared.body is value.request_bytes
    assert prepared.headers['Authorization']==value.authorization and 'OTP' not in prepared.headers
    assert result.http_status==status and 'PRIVATE' not in repr(value)
    exchange.adapter.send.assert_called_once()
    with pytest.raises(TypeError):pickle.dumps(value)


@pytest.mark.parametrize('fault',['site','actor','body','certificate','root','old-auth','endpoint'])
def test_wrong_pending_capability_cannot_create_an_http_adapter(exchange,material,fault):
    value=invocation(material,'compliance/invoices')
    changes={'site':dict(site='OTHER'),'actor':dict(actor='OTHER'),'body':dict(request_bytes=b'OTHER'),
        'certificate':dict(compliance_certificate_sha256='f'*64),'root':dict(root_attempt='INVALID'),
        'old-auth':dict(authorization='Basic PRIVATE-OLD'),
        'endpoint':dict(route=replace(value.route,endpoint='invoices/reporting/single'))}[fault]
    with pytest.raises(NativeTransportError):transport.invoke_renewal_followup(replace(value,**changes),runtime=exchange.runtime)
    exchange.factory.assert_not_called()


def test_pending_transport_refuses_an_active_owned_transaction(exchange,material):
    token=OWNED_WORKER.set(object())
    try:
        with pytest.raises(NativeTransportError):transport.invoke_renewal_followup(invocation(material,'compliance/invoices'),runtime=exchange.runtime)
    finally:OWNED_WORKER.reset(token)
    exchange.factory.assert_not_called()


def test_rpc_preserves_uncertain_failure_with_one_translated_message_and_english_code(monkeypatch):
    runtime=SimpleNamespace(flags={'parent':True},log_error=Mock())
    monkeypatch.setattr(operations,'frappe',runtime);monkeypatch.setattr(operations,'_',lambda text:'AR:'+text)
    def failed(*args,**options):
        assert runtime.flags['mute_messages'] is True
        raise NativeRenewalError('renewal_operation_commit_unknown',commit_uncertain=True)
    monkeypatch.setattr(operations,'run_renewal_checks',failed)
    with pytest.raises(NativeRenewalError) as caught:inspect.unwrap(operations.run_saved_renewal_operation)('SYNTHETIC','checks')
    assert caught.value.commit_uncertain and str(caught.value)=='AR:'+operations.REVIEW
    assert runtime.flags=={'parent':True}
    assert runtime.log_error.call_args.kwargs['message']=='renewal_operation_commit_unknown'
