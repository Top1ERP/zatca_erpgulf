"""Allocator-only pause contracts, distinct from native/fleet activation."""

from datetime import datetime
from uuid import uuid4

import pytest

from zatca_erpgulf.zatca_erpgulf.dispatch_record_codec import DispatchRecordError
from zatca_erpgulf.zatca_erpgulf.dispatch_store import DispatchStoreError
from zatca_erpgulf.zatca_erpgulf.legacy_allocation_hold import validate_header


def header():
    return dict(record_id=str(uuid4()),review_id=str(uuid4()),unit_id=str(uuid4()),owner_key='a'*64,
        owner_doctype='Company',owner_name='SYNTHETIC',company='SOURCE',environment='Production',seller_tax_id='TEST-VAT',
        certificate_sha256='b'*64,public_key_sha256='c'*64,legacy_counter='SYNTHETIC-Counter',source_unit='company:legacy',
        last_icv='9007199254740993',previous_hash='SYNTHETIC-PIH',review_evidence_sha256='d'*64,
        unit_header_sha256='e'*64,paused_by='test-manager',paused_at_utc=datetime(2026,12,2).isoformat(timespec='microseconds'))


def test_positive_observed_head_and_distinct_resume_contract():
    value=header(); assert validate_header(value)
    resumed=dict(value,pause_sha256='f'*64,resumed_by='test-manager',resumed_at_utc=value['paused_at_utc'])
    assert validate_header(resumed,resumed=True)
    with pytest.raises(DispatchStoreError): validate_header(resumed)
    with pytest.raises(DispatchStoreError): validate_header(value,resumed=True)


@pytest.mark.parametrize('key,value',[('last_icv','0'),('last_icv','27.0'),('last_icv',27),
    ('source_unit',None),('source_unit','egs:opaque'),('owner_key','PRIVATE'),('paused_by','Guest'),
    ('paused_at_utc','2026-12-02'),('environment','production'),('company','')])
def test_invalid_head_identity_and_clock_are_not_normalized(key,value):
    source=header(); source[key]=value
    with pytest.raises((DispatchStoreError,DispatchRecordError)) as caught: validate_header(source)
    assert 'PRIVATE' not in str(caught.value)


@pytest.mark.parametrize('key',['approved','drained','transport_stopped','active'])
def test_no_fleet_or_activation_flag_is_accepted(key):
    value=header(); value[key]=True
    with pytest.raises(DispatchStoreError,match='legacy_allocation_header_fields'): validate_header(value)


def test_resume_cannot_precede_the_retained_pause_clock():
    value=header(); value.update(pause_sha256='f'*64,resumed_by='manager',resumed_at_utc='2026-12-01T00:00:00.000000')
    with pytest.raises(DispatchStoreError): validate_header(value,resumed=True)
