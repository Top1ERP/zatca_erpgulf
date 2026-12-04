"""Positive-head continuity is not initial/new-CSID genesis."""

from uuid import uuid4

import pytest

from zatca_erpgulf.zatca_erpgulf.epoch_activation import validate_activation as validate_initial
from zatca_erpgulf.zatca_erpgulf.legacy_epoch_proof import validate_activation,POLICY
from zatca_erpgulf.zatca_erpgulf.dispatch_store import DispatchStoreError
from zatca_erpgulf.zatca_erpgulf.dispatch_record_codec import DispatchRecordError
from zatca_erpgulf.zatca_erpgulf.invoice_xml_core import INITIAL_PREVIOUS_HASH


def initial_header():
    identity=str(uuid4())
    return dict(record_id=identity,unit_id=identity,unit_header_sha256='a'*64,owner_key='b'*64,
        epoch_certificate_key='c'*64,certificate_sha256='d'*64,public_key_sha256='e'*64,
        epoch_number=1,unit_version=1,chain_version=1,seed_icv='0',seed_pih=INITIAL_PREVIOUS_HASH,
        activated_by='test-manager',activated_at_utc='2026-11-29T00:00:00.000000',reason_sha256='f'*64)


def header():
    value=initial_header()
    value.update(seed_icv='27',seed_pih='RETAINED-LEGACY-HASH',continuity_policy=POLICY,
        review_header_sha256='1'*64,review_evidence_sha256='2'*64,capture_head_sha256='3'*64,
        audit_header_sha256='4'*64,allocation_hold_id=str(uuid4()),allocation_pause_sha256='5'*64)
    return value


def test_positive_continuity_and_genesis_formats_cannot_be_interchanged():
    assert validate_activation(header()) and validate_initial(initial_header())
    with pytest.raises(DispatchStoreError):validate_initial(header())
    with pytest.raises(DispatchStoreError):validate_activation(initial_header())


@pytest.mark.parametrize('key,value',[('seed_icv','0'),('seed_icv',27),('seed_icv','027'),('seed_icv','27.0'),
    ('seed_pih',''),('unit_version',2),('epoch_number',2),('continuity_policy','NEW_CSID_FIRST_DOCUMENT_V1'),
    ('allocation_hold_id','PRIVATE'),('review_header_sha256','PRIVATE'),('chain_version',0)])
def test_invalid_or_rebased_continuity_is_held_without_private_details(key,value):
    original=header();original[key]=value
    with pytest.raises((DispatchStoreError,DispatchRecordError)) as caught:validate_activation(original)
    assert 'PRIVATE' not in str(caught.value)


def test_first_observed_unit_and_current_review_may_be_distinct_ids():
    value=header();value['record_id']=str(uuid4())
    assert value['record_id']!=value['unit_id'] and validate_activation(value)


@pytest.mark.parametrize('key',['accepted','approved','drained','first_counter'])
def test_no_acceptance_or_operator_approval_flag_is_a_continuity_proof(key):
    value=header();value[key]=True
    with pytest.raises(DispatchStoreError,match='legacy_activation_fields'):validate_activation(value)
