"""Recovery envelope contracts, privacy and translated public errors only."""

import csv
import inspect
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock
from uuid import uuid4

import pytest

from zatca_erpgulf.zatca_erpgulf import legacy_delivery_review as service
from zatca_erpgulf.zatca_erpgulf import legacy_delivery_codec as codec
from zatca_erpgulf.zatca_erpgulf.dispatch_record_codec import DispatchRecordCipher, DispatchRecordError
from zatca_erpgulf.zatca_erpgulf.dispatch_store import DispatchStoreError
from zatca_erpgulf.zatca_erpgulf.local_integrity_evidence import PROFILE, REHASHED
from zatca_erpgulf.zatca_erpgulf.tests.test_native_response import evidence
from zatca_erpgulf.zatca_erpgulf.tests.test_artifact_evidence import SELLER


def header(indicator='0200000', code='388'):
    value, request, xml = evidence(indicator=indicator,code=code)
    value.update(record_id=str(uuid4()), unit_id=str(uuid4()), review_id=str(uuid4()), page_id=str(uuid4()),
        company='SYNTHETIC', source_doctype='Sales Invoice', file_id='FILE', owner_key='a'*64,
        owner_doctype='Company', owner_name='SYNTHETIC', seller_tax_id=SELLER, source_unit='company:synthetic',
        source_docstatus=1, review_evidence_sha256='b'*64, capture_page_sha256='c'*64, unit_header_sha256='d'*64,
        certificate_sha256='e'*64, public_key_sha256='f'*64, xml_sha256=codec.sha(xml), integrity_profile=PROFILE,
        signature_profile=REHASHED, profile=codec.PROFILE, initial_outcome='UNCONFIRMED', created_by='test-manager',
        created_at_utc='2026-12-05T10:00:00.000000', reason_sha256=codec.sha(b'Local review'))
    value.update(delivery_key=codec.delivery_key(value['unit_id'], value['invoice_uuid'], value['icv']),
        invoice_key=codec.invoice_key(value['environment'], value['invoice_uuid']))
    return value, request, xml


@pytest.mark.parametrize('indicator',['0100000','0200000'])
@pytest.mark.parametrize('code',['388','381','383','386'])
def test_frozen_review_preserves_xml_and_envelope_without_fabricating_old_acceptance(indicator,code):
    value, request, xml = header(indicator,code); encoded = codec.validate_header(value)
    payload = codec.pack_request(request, 'Local review')
    assert codec.open_request(value, payload) == (request, xml)
    cipher = DispatchRecordCipher(b'T'*32, site='fictional.invalid', storage_namespace=str(uuid4()))
    sealed = cipher.seal(value['record_id'], codec.DOMAIN, encoded, payload)
    assert cipher.open(value['record_id'], codec.DOMAIN, encoded, sealed) == payload
    with pytest.raises(DispatchRecordError): cipher.open(value['record_id'], 'artifact', encoded, sealed)
    assert value['initial_outcome'] == 'UNCONFIRMED' and 'accepted' not in value


def test_frozen_operation_cannot_be_replaced_by_an_endpoint_from_current_settings():
    value, request, _xml = header();value['endpoint']='invoices/clearance/single'
    with pytest.raises(DispatchStoreError,match='legacy_delivery_operation_binding'):
        codec.open_request(value,codec.pack_request(request,'Local review'))


@pytest.mark.parametrize('field,value', [('initial_outcome','REPORTED'), ('profile','NATIVE_ISSUANCE'),
    ('signature_profile','UNVERIFIED'), ('source_docstatus',True), ('source_docstatus',0),
    ('endpoint','compliance/invoices'), ('owner_doctype','Customer'), ('created_by','Guest'),
    ('icv','077'), ('invoice_key','0'*64), ('delivery_key','0'*64), ('created_at_utc','2026-12-05'),
    ('accepted',True), ('approved',True)])
def test_review_headers_cannot_be_promoted_or_normalized_into_a_send_capability(field,value):
    candidate, _request, _xml = header(); candidate[field] = value
    with pytest.raises((DispatchStoreError, DispatchRecordError)): codec.validate_header(candidate)


@pytest.mark.parametrize('fault', ['reason', 'body', 'xml'])
def test_request_and_reason_are_bound_to_the_same_captured_identity(fault):
    candidate, request, _xml = header()
    if fault == 'reason': payload = codec.pack_request(request, 'Different reason')
    elif fault == 'body': payload = codec.pack_request(request+b' ', 'Local review')
    else:
        candidate['xml_sha256'] = '0'*64; payload = codec.pack_request(request, 'Local review')
    with pytest.raises((DispatchStoreError, ValueError)): codec.open_request(candidate, payload)


@pytest.mark.parametrize('logging_fails', [False, True])
def test_public_error_restores_message_ownership_and_preserves_uncertain_commit(monkeypatch, logging_fails):
    runtime = SimpleNamespace(flags={'parent':True}, log_error=Mock(
        side_effect=RuntimeError('PRIVATE LOG') if logging_fails else None))
    monkeypatch.setattr(service, 'frappe', runtime); monkeypatch.setattr(service, '_', lambda text:'AR:'+text)
    def failed(*args, **kwargs):
        assert runtime.flags['mute_messages'] is True
        raise service.LegacyDeliveryReviewError('legacy_delivery_commit_unknown', commit_uncertain=True)
    monkeypatch.setattr(service, 'prepare_delivery_review', failed)
    with pytest.raises(service.LegacyDeliveryReviewError) as caught:
        inspect.unwrap(service.prepare_saved_delivery_review)('ID','Sales Invoice','SOURCE','FILE','PRIVATE REASON')
    assert str(caught.value) == 'AR:'+service.REVIEW and caught.value.__context__ is None
    assert caught.value.commit_uncertain and runtime.flags == {'parent':True}
    assert runtime.log_error.call_args.kwargs['message'] == 'legacy_delivery_commit_unknown'


def test_local_review_messages_and_form_actions_have_arabic_catalog_entries():
    with (Path(__file__).resolve().parents[2]/'translations/ar.csv').open(newline='',encoding='utf-8') as file:
        catalog = dict(csv.reader(file))
    for text in (service.REVIEW, service.SAVED, 'Prepare Legacy Delivery Review', 'Legacy Delivery Review Reason',
            'Save Local Review', 'View Local Delivery Review', 'Previous Submission Outcome', 'UNCONFIRMED',
            'Save a local review of the captured original. Its previous submission outcome remains unconfirmed. Nothing will be sent.'):
        assert text in catalog and any('\u0600' <= c <= '\u06ff' for c in catalog[text])
