"""Distinct retained legacy origin; no fake enrollment or initial activation."""

from uuid import uuid4

import pytest

from zatca_erpgulf.zatca_erpgulf.dispatch_record_codec import DispatchRecordError
from zatca_erpgulf.zatca_erpgulf.dispatch_store import DispatchStoreError
from zatca_erpgulf.zatca_erpgulf.egs_unit_store import validate_unit_header
from zatca_erpgulf.zatca_erpgulf.legacy_unit_store import ORIGIN, validate_legacy_unit_header
from zatca_erpgulf.zatca_erpgulf.tests.test_egs_unit_store import header as initial_header


def header():
    result = initial_header()
    for key in ('initial_final_attempt', 'initial_intent_sha256', 'initial_receipt_sha256'):
        del result[key]
    result.update(origin=ORIGIN, review_evidence_sha256='e'*64, legacy_source_unit='company:synthetic',
        legacy_counter='SYNTHETIC-Counter-Production', observed_icv='9007199254740993', observed_pih='SYNTHETIC-PIH')
    return result


def test_legacy_observation_and_initial_enrollment_are_not_interchangeable():
    assert validate_legacy_unit_header(header())
    assert validate_unit_header(initial_header())
    with pytest.raises(DispatchStoreError, match='egs_unit_header_fields'): validate_unit_header(header())
    with pytest.raises(DispatchStoreError, match='legacy_unit_header_fields'): validate_legacy_unit_header(initial_header())


@pytest.mark.parametrize('field,value', [('origin','NEW_EGS'), ('observed_icv','0'), ('observed_icv','27.0'),
    ('observed_icv',27), ('observed_icv','027'), ('observed_pih',''), ('legacy_counter',' A'),
    ('legacy_source_unit','egs:'+str(uuid4())), ('review_evidence_sha256','PRIVATE'),
    ('initial_chain',str(uuid4())), ('initial_epoch_key','0'*64), ('registered_by','Guest')])
def test_invalid_origin_or_observed_anchor_is_not_normalized(field, value):
    value_header = header(); value_header[field] = value
    with pytest.raises((DispatchStoreError, DispatchRecordError)) as caught:
        validate_legacy_unit_header(value_header)
    assert 'PRIVATE' not in str(caught.value)


@pytest.mark.parametrize('field', ['initial_final_attempt', 'initial_receipt_sha256', 'approved', 'active'])
def test_no_caller_approval_or_invented_initial_receipt(field):
    value = header(); value[field] = 'ignored'
    with pytest.raises(DispatchStoreError, match='legacy_unit_header_fields'): validate_legacy_unit_header(value)
