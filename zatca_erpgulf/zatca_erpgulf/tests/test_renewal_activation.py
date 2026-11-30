"""Successor proof shape, domain isolation and one-message display boundary."""

import csv
import inspect
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock
from uuid import uuid4

import pytest

from zatca_erpgulf.zatca_erpgulf import renewal_activation as activation
from zatca_erpgulf.zatca_erpgulf.renewal_activation_proof import validate_activation, validate_delivery_review, SEED_POLICY, DOMAIN
from zatca_erpgulf.zatca_erpgulf.dispatch_record_codec import DispatchRecordCipher, DispatchRecordError
from zatca_erpgulf.zatca_erpgulf.dispatch_store import DispatchStoreError
from zatca_erpgulf.zatca_erpgulf.invoice_xml_core import INITIAL_PREVIOUS_HASH
from zatca_erpgulf.zatca_erpgulf.native_renewal import NativeRenewalError


def proof():
    return dict(record_id=str(uuid4()), unit_id=str(uuid4()), owner_key='a' * 64,
        unit_header_sha256='b' * 64, epoch_certificate_key='c' * 64, certificate_sha256='d' * 64,
        public_key_sha256='e' * 64, epoch_number=2, unit_version=2, chain_version=1,
        seed_icv='0', seed_pih=INITIAL_PREVIOUS_HASH, activated_by='test-manager',
        activated_at_utc='2026-11-30T00:00:00.000000', reason_sha256='f' * 64,
        previous_chain=str(uuid4()), previous_activation_sha256='1' * 64,
        registration_sha256='2' * 64, renewal_id=str(uuid4()), preparation_sha256='3' * 64,
        old_chain_version=10, old_last_icv='100', old_previous_hash='SYNTHETIC-OLD-HASH',
        old_tail_issuance=str(uuid4()), post_material_sha256='4' * 64,
        delivery_review_sha256='5' * 64, seed_policy=SEED_POLICY)


@pytest.mark.parametrize('key,value', [('seed_icv', '1'), ('seed_pih', 'OLD-HASH'), ('epoch_number', 1),
    ('epoch_number', True), ('unit_version', 1), ('chain_version', 0), ('old_chain_version', 0),
    ('old_last_icv', '01'), ('old_last_icv', 100), ('previous_chain', 'INVALID'),
    ('seed_policy', 'REUSE_OLD_HEAD'), ('activated_by', 'Guest'), ('activated_at_utc', '2026-11-30')])
def test_a_reset_or_incomplete_successor_claim_is_not_an_activation(key, value):
    candidate = proof()
    assert validate_activation(candidate)
    candidate[key] = value
    with pytest.raises((DispatchStoreError, DispatchRecordError)):
        validate_activation(candidate)


def test_successor_proof_has_a_distinct_authenticated_domain():
    candidate = proof()
    encoded = validate_activation(candidate)
    cipher = DispatchRecordCipher(b'T' * 32, site='fictional.invalid', storage_namespace=str(uuid4()))
    body = b'SYNTHETIC LOCAL TRANSITION'
    sealed = cipher.seal(candidate['record_id'], DOMAIN, encoded, body)
    assert cipher.open(candidate['record_id'], DOMAIN, encoded, sealed) == body
    with pytest.raises(DispatchRecordError):
        cipher.open(candidate['record_id'], 'egs-activation', encoded, sealed)


@pytest.mark.parametrize('version', [1, 2])
def test_original_and_corrected_delivery_review_formats_remain_distinct_readable_contracts(version):
    candidate = proof()
    review = dict(originals='100', requests='0', inventory_sha256='a' * 64, chain_version=9,
        scope='LOCKED_NATIVE_CUSTODY_V' + str(version))
    if version == 2:
        review.update(corrected_rejections_closed='99', dispositions_sha256='b' * 64)
    validate_delivery_review(review, candidate)


@pytest.mark.parametrize('key,value', [('corrected_rejections_closed', '101'), ('corrected_rejections_closed', 1),
    ('corrected_rejections_closed', '01'), ('dispositions_sha256', 'INVALID'), ('scope', 'LOCKED_NATIVE_CUSTODY_V1'),
    ('scope', 'APPROVED_BY_CALLER')])
def test_corrected_delivery_review_cannot_forge_counts_or_be_relabelled_as_old_custody(key, value):
    candidate = proof()
    review = dict(originals='100', requests='0', inventory_sha256='a' * 64, chain_version=9,
        scope='LOCKED_NATIVE_CUSTODY_V2', corrected_rejections_closed='99', dispositions_sha256='b' * 64)
    review[key] = value
    with pytest.raises((DispatchStoreError, DispatchRecordError)):
        validate_delivery_review(review, candidate)


def test_rpc_preserves_uncertainty_with_one_translated_error_and_static_english_log(monkeypatch):
    runtime = SimpleNamespace(flags={'parent': True}, log_error=Mock())
    monkeypatch.setattr(activation, 'frappe', runtime)
    monkeypatch.setattr(activation, '_', lambda text: 'AR:' + text)
    def failed(*args, **options):
        assert runtime.flags['mute_messages'] is True
        raise NativeRenewalError('renewal_activation_commit_unknown', commit_uncertain=True)
    monkeypatch.setattr(activation, 'activate_renewal_epoch', failed)
    with pytest.raises(NativeRenewalError) as caught:
        inspect.unwrap(activation.activate_saved_renewal_epoch)('SYNTHETIC', 'REASON')
    assert caught.value.commit_uncertain and caught.value.__context__ is None
    assert str(caught.value) == 'AR:' + activation.REVIEW and runtime.flags == {'parent': True}
    assert runtime.log_error.call_args.kwargs['message'] == 'renewal_activation_commit_unknown'


def test_activation_messages_have_arabic_display_entries():
    with (Path(__file__).resolve().parents[2] / 'translations' / 'ar.csv').open() as stream:
        catalog = {row[0]: row[1] for row in csv.reader(stream) if len(row) >= 2}
    for key in (activation.REVIEW, activation.ACTIVATED, activation.REUSED, 'Activate Renewed CSID Epoch'):
        assert key in catalog and catalog[key] != key
