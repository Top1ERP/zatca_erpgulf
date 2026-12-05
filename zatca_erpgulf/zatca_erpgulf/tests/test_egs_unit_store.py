"""Stable unit/CSID distinction and header contracts, no ERP or authority I/O."""

from datetime import datetime
from uuid import uuid4

import pytest

from zatca_erpgulf.zatca_erpgulf.egs_unit_store import certificate_epoch_key, validate_unit_header, unit_envelope_contract
from zatca_erpgulf.zatca_erpgulf.dispatch_store import DispatchStoreError
from zatca_erpgulf.zatca_erpgulf.dispatch_record_codec import DispatchRecordError


def header():
    identity = str(uuid4())
    return dict(record_id=identity, initial_chain=identity, initial_final_attempt=str(uuid4()),
        owner_key='a'*64, owner_doctype='Company', owner_name='SYNTHETIC', company='SYNTHETIC',
        environment='Production', seller_tax_id='TEST-VAT', identity_key='b'*64,
        initial_certificate_sha256='c'*64, initial_public_key_sha256='d'*64,
        initial_epoch_key=certificate_epoch_key('Production', 'c'*64), initial_intent_sha256='e'*64,
        initial_receipt_sha256='f'*64, registered_by='test-manager',
        registered_at_utc=datetime(2026,11,29).strftime('%Y-%m-%dT%H:%M:%S.%f'))


def test_certificate_identity_is_distinct_from_stable_unit_and_human_owner_names():
    h = header(); assert validate_unit_header(h)
    assert certificate_epoch_key('Production', 'c'*64) == certificate_epoch_key('Production', 'c'*64)
    assert certificate_epoch_key('Production', 'c'*64) != certificate_epoch_key('Simulation', 'c'*64)
    assert certificate_epoch_key('Production', 'c'*64) != certificate_epoch_key('Production', 'd'*64)


@pytest.mark.parametrize('field,value', [('record_id','INVALID'), ('initial_chain',str(uuid4())),
    ('owner_doctype','Sales Invoice'), ('environment',''), ('initial_epoch_key','0'*64),
    ('registered_by','Guest'), ('registered_at_utc','2026-11-29'), ('initial_certificate_sha256','PRIVATE')])
def test_invalid_identity_or_epoch_binding_is_held_without_private_diagnostics(field, value):
    h = header(); h[field] = value
    with pytest.raises((DispatchStoreError, DispatchRecordError)) as caught: validate_unit_header(h)
    assert 'PRIVATE' not in str(caught.value)


@pytest.mark.parametrize('origin', ['initial', 'legacy'])
def test_origin_contract_keeps_distinct_exact_cipher_domains(origin):
    from zatca_erpgulf.zatca_erpgulf.dispatch_record_codec import DispatchRecordCipher
    from zatca_erpgulf.zatca_erpgulf.tests.test_legacy_unit_store import header as legacy_header
    value = header() if origin == 'initial' else legacy_header()
    encoded, domain, body = unit_envelope_contract(value)
    expected = 'egs-unit' if origin == 'initial' else 'egs-legacy-unit'
    assert domain == expected
    cipher = DispatchRecordCipher(b'T' * 32, site='fictional.invalid', storage_namespace=str(uuid4()))
    sealed = cipher.seal(value['record_id'], domain, encoded, body)
    assert cipher.open(value['record_id'], domain, encoded, sealed) == body
    with pytest.raises(DispatchRecordError):
        cipher.open(value['record_id'], 'egs-legacy-unit' if origin == 'initial' else 'egs-unit', encoded, sealed)
    # Origin selection grants no compatibility with an enrollment writer.
    if origin == 'legacy':
        with pytest.raises(DispatchStoreError): validate_unit_header(value)


@pytest.mark.parametrize('fault', ['missing-origin', 'unknown-origin', 'invented-receipt', 'initial-with-origin', 'not-dict'])
def test_origin_selection_never_normalizes_an_unknown_or_mixed_unit_contract(fault):
    from zatca_erpgulf.zatca_erpgulf.tests.test_legacy_unit_store import header as legacy_header
    value = legacy_header()
    if fault == 'missing-origin': del value['origin']
    if fault == 'unknown-origin': value['origin'] = 'APPROVED'
    if fault == 'invented-receipt': value['initial_receipt_sha256'] = 'e' * 64
    if fault == 'initial-with-origin': value = header() | {'origin': 'LEGACY_REVIEW_V1'}
    if fault == 'not-dict': value = []
    with pytest.raises(DispatchStoreError): unit_envelope_contract(value)
