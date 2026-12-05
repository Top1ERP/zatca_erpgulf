"""Exact structured legacy/native activation custody; no authority/ERP calls."""

import csv
from pathlib import Path
from uuid import uuid4

import pytest

from zatca_erpgulf.zatca_erpgulf.renewal_activation_proof import validate_delivery_review
from zatca_erpgulf.zatca_erpgulf.dispatch_store import DispatchStoreError
from zatca_erpgulf.zatca_erpgulf.dispatch_record_codec import DispatchRecordError
from zatca_erpgulf.zatca_erpgulf.renewal_readiness import LEGACY_SUMMARY
from zatca_erpgulf.zatca_erpgulf.tests.test_renewal_activation import proof


def combined():
    parent = proof()
    review = dict(originals='100', requests='0', inventory_sha256='a'*64, chain_version=9,
        corrected_rejections_closed='1', dispositions_sha256='b'*64, scope='LOCKED_LEGACY_AND_NATIVE_CUSTODY_V3',
        native_originals='2', legacy_originals='98', legacy_attempts='99', legacy_dispositions_sha256='c'*64,
        legacy_review_id=parent['previous_chain'])
    return parent, review


def test_combined_census_has_exact_total_and_distinct_prefix_and_tail_counts():
    parent, review = combined()
    validate_delivery_review(review, parent)


@pytest.mark.parametrize('key,value', [('originals', '98'), ('native_originals', '0'), ('legacy_originals', '99'),
    ('legacy_originals', '0'), ('legacy_attempts', '97'), ('legacy_attempts', 99), ('native_originals', '02'),
    ('legacy_dispositions_sha256', 'INVALID'), ('legacy_review_id', str(uuid4())),
    ('corrected_rejections_closed', '3'), ('scope', 'LOCKED_NATIVE_CUSTODY_V2'), ('approved', True)])
def test_combined_census_cannot_hide_a_gap_or_relabel_corrections_or_prefix(key, value):
    parent, review = combined(); review[key] = value
    with pytest.raises((DispatchStoreError, DispatchRecordError)):
        validate_delivery_review(review, parent)


def test_legacy_readiness_aggregate_has_an_arabic_display_translation():
    with (Path(__file__).resolve().parents[2]/'translations'/'ar.csv').open() as stream:
        catalog = {row[0]:row[1] for row in csv.reader(stream) if len(row) >= 2}
    assert LEGACY_SUMMARY in catalog and catalog[LEGACY_SUMMARY] != LEGACY_SUMMARY
    assert all(str(n) in catalog[LEGACY_SUMMARY].format(11, 22, 33, 44) for n in (11, 22, 33, 44))
