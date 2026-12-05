"""Attempt contracts and read-only public presentation; no site/HTTP access."""

import ast
import csv
import inspect
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock
from uuid import uuid4

import pytest

from zatca_erpgulf.zatca_erpgulf import legacy_recovery as service, legacy_recovery_codec as codec
from zatca_erpgulf.zatca_erpgulf.dispatch_record_codec import DispatchRecordCipher, DispatchRecordError
from zatca_erpgulf.zatca_erpgulf.dispatch_store import DispatchStoreError
from zatca_erpgulf.zatca_erpgulf.legacy_delivery_codec import sha


def header():
    review=str(uuid4())
    return dict(profile='LEGACY_RECOVERY_ATTEMPT_V1',record_id=str(uuid4()),delivery_review=review,
        attempt_key=codec.attempt_key(review,1),previous_attempt=None,previous_fence=None,previous_receipt_sha256=None,fallback_attempt=None,
        attempt_number=1,fence_token=str(uuid4()),mode='initial',unit_id=str(uuid4()),owner_key='a'*64,
        chain=str(uuid4()),environment='Production',endpoint='invoices/reporting/single',base_url_sha256='b'*64,
        delivery_header_sha256='c'*64,request_sha256='d'*64,created_by='test-manager',
        created_at_utc='2026-12-05T10:00:00.000000',lease_expires_at_utc='2026-12-05T10:02:00.000000',
        reason_sha256=sha(b'Explicit recovery'))


def test_attempt_and_raw_response_domains_keep_empty_body_and_identity_distinct():
    h=header();encoded=codec.validate_request(h)
    cipher=DispatchRecordCipher(b'T'*32,site='fictional.invalid',storage_namespace=str(uuid4()))
    sealed=cipher.seal(h['record_id'],codec.REQUEST_DOMAIN,encoded,b'Explicit recovery')
    codec.check_reason(h,cipher.open(h['record_id'],codec.REQUEST_DOMAIN,encoded,sealed))
    receipt=dict(h,http_status=303,response_sha256=sha(b''),request_id='SYNTHETIC',received_at_utc='2026-12-05T10:01:00.000000')
    body=codec.validate_receipt(receipt,h)
    raw=cipher.seal(h['record_id'],codec.RESPONSE_DOMAIN,body,b'\x01')
    assert cipher.open(h['record_id'],codec.RESPONSE_DOMAIN,body,raw)==b'\x01'
    with pytest.raises(DispatchRecordError):cipher.open(h['record_id'],codec.REQUEST_DOMAIN,body,raw)


@pytest.mark.parametrize('key,value',[('attempt_number',True),('attempt_number',0),('mode','automatic'),
    ('previous_attempt',str(uuid4())),('previous_fence',str(uuid4())),('fallback_attempt',str(uuid4())),
    ('lease_expires_at_utc','2026-12-05T09:00:00.000000'),('created_by','Guest'),('endpoint','production/csids'),
    ('attempt_key','0'*64),('request_sha256','PRIVATE'),('approved',True)])
def test_missing_or_approval_shaped_attempts_do_not_validate(key,value):
    h=header();h[key]=value
    with pytest.raises((DispatchStoreError,DispatchRecordError)):codec.validate_request(h)


@pytest.mark.parametrize('key,value',[('http_status',True),('http_status',600),('request_sha256','0'*64),
    ('fence_token',str(uuid4())),('request_id','BAD\nVALUE'),('response_sha256','PRIVATE'),
    ('received_at_utc','2026-12-05')])
def test_receipt_must_match_the_exact_request_and_observation(key,value):
    h=header();r=dict(h,http_status=200,response_sha256='e'*64,request_id='SYNTHETIC',received_at_utc='2026-12-05T10:01:00.000000')
    r[key]=value
    with pytest.raises((DispatchStoreError,DispatchRecordError)):codec.validate_receipt(r,h)


def test_only_the_inspector_is_a_public_endpoint():
    tree=ast.parse(inspect.getsource(service))
    public=[node.name for node in tree.body if isinstance(node,ast.FunctionDef) and any(
        isinstance(d,ast.Call) and isinstance(d.func,ast.Attribute) and d.func.attr=='whitelist' for d in node.decorator_list)]
    assert public==['inspect_saved_recovery']


def test_inspector_failure_has_one_translated_message_without_private_context(monkeypatch):
    runtime=SimpleNamespace(flags={'parent':True},log_error=Mock())
    monkeypatch.setattr(service,'frappe',runtime);monkeypatch.setattr(service,'_',lambda text:'AR:'+text)
    def failed(*args,**kwargs):
        assert runtime.flags['mute_messages'] is True
        raise RuntimeError('PRIVATE XML/AUTH/REASON')
    monkeypatch.setattr(service,'inspect_recovery_review',failed)
    with pytest.raises(service.LegacyRecoveryError) as caught:inspect.unwrap(service.inspect_saved_recovery)('ID')
    assert caught.value.__context__ is None and str(caught.value)=='AR:'+service.REVIEW
    assert runtime.flags=={'parent':True} and runtime.log_error.call_args.kwargs['message']=='legacy_recovery_review_unconfirmed'


def test_inspector_labels_and_summary_have_arabic_catalog_entries():
    with (Path(__file__).resolve().parents[2]/'translations/ar.csv').open(newline='',encoding='utf-8') as file:catalog=dict(csv.reader(file))
    for text in (service.REVIEW,service.SUMMARY,'Inspect Recovery History','Saved Recovery History'):
        assert text in catalog and any('\u0600'<=c<='\u06ff' for c in catalog[text])


def test_receipt_clock_adjustment_does_not_discard_a_complete_raw_observation():
    h=header()
    receipt=dict(h,http_status=200,response_sha256='e'*64,request_id='SYNTHETIC',
        received_at_utc='2026-12-05T09:59:59.000000')
    # Wall-clock observations are not proof of what was known at reservation.
    assert codec.validate_receipt(receipt,h)
