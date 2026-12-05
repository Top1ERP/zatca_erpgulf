"""Correction bridge custody and conservative rejection, without site/network."""

import ast
import csv
from pathlib import Path
from types import SimpleNamespace
from uuid import uuid4

import pytest

from zatca_erpgulf.zatca_erpgulf import legacy_correction as correction, legacy_correction_store as store
from zatca_erpgulf.zatca_erpgulf.dispatch_record_codec import DispatchRecordCipher, DispatchRecordError
from zatca_erpgulf.zatca_erpgulf.dispatch_store import DispatchStoreError
from zatca_erpgulf.zatca_erpgulf.renewal_activation_proof import validate_delivery_review
from zatca_erpgulf.zatca_erpgulf.renewal_readiness import LEGACY_CORRECTED_SUMMARY
from zatca_erpgulf.zatca_erpgulf.tests.test_legacy_delivery_census import combined


def header():
    value = {field:str(uuid4()) for field in ('record_id', 'delivery_review', 'unit_id', 'legacy_chain',
        'native_issuance', 'legacy_invoice_uuid', 'rejected_attempt', 'rejected_fence')}
    value.update(native_chain=value['legacy_chain'], source_doctype='Sales Invoice', source_name='LEGACY-1', company='SYNTHETIC',
        legacy_source_unit='company:synthetic', legacy_icv='1', legacy_header_sha256='a'*64, native_header_sha256='b'*64,
        rejected_receipt_sha256='c'*64, created_by='test-manager', created_at_utc='2026-12-05T00:00:00.000000',
        reason_sha256='d'*64, profile=store.PROFILE)
    value['source_key'] = store.source_key(value['unit_id'], value['source_doctype'], value['source_name'])
    return value


def test_bridge_reason_is_authenticated_in_a_distinct_domain_and_header():
    value = header(); encoded = store.validate_header(value)
    cipher = DispatchRecordCipher(b'T'*32, site='fictional.invalid', storage_namespace=str(uuid4()))
    sealed = cipher.seal(value['record_id'], store.DOMAIN, encoded, b'PRIVATE SYNTHETIC REASON')
    assert cipher.open(value['record_id'], store.DOMAIN, encoded, sealed) == b'PRIVATE SYNTHETIC REASON'
    with pytest.raises(DispatchRecordError):
        cipher.open(value['record_id'], 'legacy-delivery-review', encoded, sealed)
    changed = value | dict(native_issuance=str(uuid4()))
    with pytest.raises(DispatchRecordError):
        cipher.open(value['record_id'], store.DOMAIN, store.validate_header(changed), sealed)


@pytest.mark.parametrize('field,value', [('native_chain', str(uuid4())), ('source_key', 'e'*64),
    ('legacy_icv', '0'), ('legacy_icv', '01'), ('legacy_icv', 1), ('created_by', 'Guest'),
    ('created_at_utc', '2026-12-05'), ('legacy_source_unit', 'egs:OTHER'), ('source_doctype', 'Purchase Invoice'),
    ('rejected_fence', 'INVALID'), ('legacy_header_sha256', 'INVALID'), ('profile', 'APPROVED'), ('approved', True)])
def test_no_cross_epoch_or_unbound_approval_can_be_a_correction_bridge(field, value):
    candidate = header(); candidate[field] = value
    with pytest.raises((DispatchStoreError, DispatchRecordError)):
        store.validate_header(candidate)


@pytest.mark.parametrize('outcomes,allowed', [(['VALIDATION_REJECTED'], True),
    (['AUTHORIZATION_FAILED', 'VALIDATION_REJECTED'], True),
    (['CLEARANCE_DISABLED', 'VALIDATION_REJECTED'], True), ([], False),
    ([None, 'VALIDATION_REJECTED'], False), (['REPORTING_MATCHED', 'VALIDATION_REJECTED'], False),
    (['TECHNICAL_FAILURE', 'VALIDATION_REJECTED'], False), (['UNCONFIRMED', 'VALIDATION_REJECTED'], False)])
def test_legacy_correction_adopts_the_same_conservative_full_history_policy(outcomes, allowed):
    attempt, fence = str(uuid4()), str(uuid4())
    loaded = SimpleNamespace(row=dict(active_attempt=None))
    history = dict(unknown=int(None in outcomes), matched=int('REPORTING_MATCHED' in outcomes),
        attempts=[dict(outcome=outcome, request=dict(record_id=attempt, fence_token=fence)) for outcome in outcomes])
    if allowed:
        assert correction.require_rejected_history(loaded, history, attempt, fence) == history['attempts'][-1]
    else:
        with pytest.raises(DispatchStoreError):
            correction.require_rejected_history(loaded, history, attempt, fence)


@pytest.mark.parametrize('field,value', [('legacy_corrected_rejections_closed', '0'),
    ('legacy_corrected_rejections_closed', '99'), ('legacy_corrected_rejections_closed', 1),
    ('scope', 'LOCKED_LEGACY_AND_NATIVE_CUSTODY_V3')])
def test_v4_separates_closed_legacy_rejections_from_native_corrections(field, value):
    proof, review = combined()
    review.update(scope='LOCKED_LEGACY_AND_NATIVE_CUSTODY_V4', legacy_corrected_rejections_closed='1')
    validate_delivery_review(review, proof)
    review[field] = value
    with pytest.raises((DispatchStoreError, DispatchRecordError)):
        validate_delivery_review(review, proof)


def test_internal_legacy_correction_has_no_public_sending_or_preparation_rpc():
    tree = ast.parse(Path(correction.__file__).read_text())
    assert all(not node.decorator_list for node in tree.body if isinstance(node, ast.FunctionDef))


def test_correction_readiness_has_arabic_display_translation():
    with (Path(__file__).resolve().parents[2]/'translations'/'ar.csv').open() as stream:
        catalog = {row[0]:row[1] for row in csv.reader(stream) if len(row) >= 2}
    assert catalog[LEGACY_CORRECTED_SUMMARY] != LEGACY_CORRECTED_SUMMARY
