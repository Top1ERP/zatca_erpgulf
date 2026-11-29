"""Successor-epoch proof shape, using only synthetic metadata."""

from uuid import uuid4

import pytest

from zatca_erpgulf.zatca_erpgulf.dispatch_record_codec import DispatchRecordError
from zatca_erpgulf.zatca_erpgulf.dispatch_store import DispatchStoreError
from zatca_erpgulf.zatca_erpgulf.egs_unit_store import certificate_epoch_key
from zatca_erpgulf.zatca_erpgulf.renewal_epoch import validate_epoch_header, SEED_POLICY


def header():
    return dict(record_id=str(uuid4()),unit_id=str(uuid4()),previous_chain=str(uuid4()),
        owner_key='a'*64,owner_doctype='Company',owner_name='SYNTHETIC',company='SYNTHETIC',environment='Production',
        seller_tax_id='TEST-VAT',epoch_number=2,epoch_certificate_key=certificate_epoch_key('Production','b'*64),
        certificate_sha256='b'*64,public_key_sha256='c'*64,renewal_id=str(uuid4()),renewal_attempt=str(uuid4()),
        preparation_sha256='d'*64,pause_sha256='e'*64,request_sha256='f'*64,receipt_header_sha256='1'*64,
        unit_header_sha256='2'*64,parent_activation_sha256='3'*64,old_certificate_sha256='4'*64,
        old_public_key_sha256='5'*64,old_chain_version=3,old_last_icv='27',old_previous_hash='SYNTHETIC-HASH',
        old_tail_issuance=None,unit_version=1,registered_by='test-manager',registered_at_utc='2026-11-29T03:00:00.000000',
        seed_policy=SEED_POLICY)


def test_candidate_registration_defers_the_seed_and_never_declares_activation():
    value=header(); assert validate_epoch_header(value)
    assert value['seed_policy']==SEED_POLICY and not {'seed_pih','active','authorization','private_key'} & value.keys()


@pytest.mark.parametrize('key,value',[('epoch_number',1),('epoch_number',True),('unit_version',0),('old_chain_version',0),
    ('old_last_icv','01'),('old_last_icv',27),('seed_policy','INITIAL_PREVIOUS_HASH'),('registered_by','Guest'),
    ('registered_at_utc','2026-11-29'),('epoch_certificate_key','0'*64),('previous_chain','INVALID'),('old_tail_issuance','INVALID')])
def test_invalid_successor_or_counter_declarations_are_held(key,value):
    candidate=header();candidate[key]=value
    with pytest.raises((DispatchStoreError,DispatchRecordError)): validate_epoch_header(candidate)


@pytest.mark.parametrize('prior',['unit_id','previous_chain','renewal_id'])
def test_successor_cannot_reuse_an_existing_entity_identifier(prior):
    candidate=header();candidate['record_id']=candidate[prior]
    with pytest.raises(DispatchStoreError):validate_epoch_header(candidate)
