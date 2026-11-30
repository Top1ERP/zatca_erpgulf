"""Accepted linked correction disposition on fixture SQL and metadata XML only.

No authority API, installed ERP site, authentic acceptance or real dummy Company.
"""

import os
import json
from uuid import uuid4

import pytest

from zatca_erpgulf.zatca_erpgulf import renewal_activation as activation
from zatca_erpgulf.zatca_erpgulf.delivery_disposition import inspect_delivery_family
from zatca_erpgulf.zatca_erpgulf.native_renewal import NativeRenewalError
from zatca_erpgulf.zatca_erpgulf.worker_transaction import owned_worker_transaction
from zatca_erpgulf.zatca_erpgulf.tests.test_renewal_readiness_mariadb import issuer, original
from zatca_erpgulf.zatca_erpgulf.tests.test_renewal_activation_mariadb import final_ready
from zatca_erpgulf.zatca_erpgulf.tests.test_renewal_pause_mariadb import prepared, chain, repository
from zatca_erpgulf.zatca_erpgulf.tests.test_native_renewal_mariadb import active
from zatca_erpgulf.zatca_erpgulf.tests.test_native_enrollment_mariadb import flow
from zatca_erpgulf.zatca_erpgulf.tests.test_native_onboarding_mariadb import target, boundary, materials, connections, isolated_server, tables


pytestmark = pytest.mark.skipif(os.environ.get('ZATCA_RUN_ISOLATED_MARIADB') != '1', reason='Fixture-owned private Unix SQL only')


def rows(t, table):
    return t.database.sql('SELECT * FROM `tab' + table + '` WHERE chain=%s ORDER BY name', (t.chain_id,), as_dict=True)


@pytest.mark.parametrize('target', ['company', 'device'], indirect=True)
@pytest.mark.parametrize('doctype', ['Sales Invoice', 'POS Invoice'])
def test_readiness_and_activation_close_an_exact_accepted_correction_without_accepting_the_old_original(issuer, doctype):
    t = issuer
    first = original(t, 'rejected', doctype=doctype)
    # Interleaving another source is valid: correction ICV need not be adjacent.
    original(t, doctype=doctype)
    current = original(t, replaces=first, doctype=doctype)
    before = rows(t, 'ZATCA Issuance')
    t.transition()
    commits = t.database.commits
    result = t.review()
    assert result['originals_checked'] == '3' and result['originals_without_acceptance'] == '1'
    assert result['corrected_rejections_closed'] == '1' and result['originals_requiring_review'] == '0'
    assert result['native_delivery_closed'] and result['drain_verified'] is False
    assert rows(t, 'ZATCA Issuance') == before and t.database.commits == commits
    final_ready(t)
    assert t.activate()['active'] and t.activate()['reused']
    assert rows(t, 'ZATCA Issuance') == before and chain(t)['last_icv'] == '3'
    with owned_worker_transaction(t.runtime) as owner:
        store = repository(owner)
        old = store.lock_recorded_chain(t.chain_id, chain(t)['owner_key'])
        disposition = inspect_delivery_family(store, old, doctype=doctype, name=first['source_name'], company=t.b.company.name)
        assert not disposition[first['record_id']].accepted and disposition[first['record_id']].corrected_rejection_closed
        assert disposition[current['record_id']].accepted and not disposition[current['record_id']].corrected_rejection_closed
    t.b.request.assert_not_called()


def test_several_verified_rejections_close_only_after_the_last_link_is_accepted(issuer):
    t = issuer
    first = original(t, 'rejected')
    second = original(t, 'rejected', replaces=first)
    original(t, replaces=second)
    t.transition()
    result = t.review()
    assert result['originals_without_acceptance'] == result['corrected_rejections_closed'] == '2'
    assert result['native_delivery_closed'] and result['originals_requiring_review'] == '0'


def test_mutable_invoice_and_attempt_labels_cannot_replace_exact_response_evidence(issuer):
    t = issuer
    first = original(t, 'rejected')
    child = original(t, replaces=first)
    with t.connection.cursor() as cursor:
        cursor.execute('UPDATE `tabZATCA Issuance` SET state=%s WHERE name=%s', ('REPORTED', first['record_id']))
        cursor.execute('UPDATE `tabZATCA Issuance` SET state=%s WHERE name=%s', ('REJECTED', child['record_id']))
        cursor.execute('UPDATE `tabZATCA Dispatch Attempt` SET outcome=%s WHERE issuance=%s', ('REPORTING_MATCHED', first['record_id']))
        cursor.execute('UPDATE `tabZATCA Dispatch Attempt` SET outcome=%s WHERE issuance=%s', ('VALIDATION_REJECTED', child['record_id']))
    t.connection.commit()
    before = rows(t, 'ZATCA Issuance')
    t.transition()
    result = t.review()
    assert result['native_delivery_closed'] and result['corrected_rejections_closed'] == '1'
    assert result['originals_without_acceptance'] == '1' and rows(t, 'ZATCA Issuance') == before


def test_latest400_and_accepted_correction_do_not_erase_an_earlier_unreceived_attempt(issuer):
    t = issuer
    first = original(t, 'unknown')
    previous = t.database.sql('SELECT record_id FROM `tabZATCA Dispatch Attempt` WHERE issuance=%s',
        (first['record_id'],), as_dict=True)[0]['record_id']
    with t.connection.cursor() as cursor:
        cursor.execute('UPDATE `tabZATCA Dispatch Attempt` SET lease_expires_at_utc=DATE_SUB(UTC_TIMESTAMP(),INTERVAL 1 MINUTE) '
            'WHERE name=%s', (previous,))
    t.connection.commit()
    with owned_worker_transaction(t.runtime) as owner:
        store = repository(owner)
        held = store.lock_active_chain(chain(t)['owner_key'])
        issued = store.lock_issuance(held, first['record_id'])
        attempt = store.start_attempt(held, issued, record_id=str(uuid4()), fence_token=str(uuid4()),
            actor=owner.actor, now_utc=owner.utc_now(), supersedes_attempt=previous)
        owner.commit()
    body = json.dumps(dict(reportingStatus='NOT_REPORTED', validationResults=dict(status='ERROR',
        infoMessages=[], warningMessages=[], errorMessages=[dict(type='ERROR', status='ERROR', message='Synthetic rejection')]))).encode()
    with owned_worker_transaction(t.runtime) as owner:
        store = repository(owner)
        held = store.lock_recorded_chain(t.chain_id, chain(t)['owner_key'])
        issued = store.lock_issuance(held, first['record_id'])
        store.retain_receipt(held, issued, attempt_id=attempt['record_id'], fence_token=attempt['fence_token'],
            http_status=400, request_id='SYNTHETIC-LATEST', body=body)
        owner.commit()
    original(t, replaces=first)
    t.transition()
    with pytest.raises(NativeRenewalError):
        t.review()


def test_over_budget_families_are_held_instead_of_truncated_as_completed(issuer, monkeypatch):
    from zatca_erpgulf.zatca_erpgulf import delivery_disposition
    t = issuer
    first = original(t, 'rejected')
    second = original(t, 'rejected', replaces=first)
    original(t, replaces=second)
    t.transition()
    monkeypatch.setattr(delivery_disposition, 'MAX_VERSIONS', 2)
    with pytest.raises(NativeRenewalError):
        t.review()


@pytest.mark.parametrize('mode', ['prepared', 'unknown', 'technical', 'rejected', 'accepted-with-later-unknown'])
def test_an_incomplete_or_uncertain_correction_never_closes_the_original_rejection(issuer, mode):
    t = issuer
    first = original(t, 'rejected')
    original(t, mode, replaces=first)
    t.transition()
    result = t.review()
    assert result['corrected_rejections_closed'] == '0' and not result['native_delivery_closed']
    final_ready(t)
    with pytest.raises(NativeRenewalError):
        t.activate()
    assert t.candidate()['active'] == 0 and chain(t)['active'] == 1


@pytest.mark.parametrize('mode', ['accepted', 'technical', 'unknown'])
def test_an_accepted_child_cannot_rewrite_nonrejection_parent_history(issuer, mode):
    t = issuer
    first = original(t, mode)
    if mode == 'unknown':
        # Retire only this fixture's lease so the low-level journal can stage
        # the deliberately invalid linked version; no runtime policy is bypassed.
        with t.connection.cursor() as cursor:
            cursor.execute('UPDATE `tabZATCA Issuing Chain` SET active_attempt=NULL WHERE name=%s', (t.chain_id,))
        t.connection.commit()
    original(t, replaces=first)
    t.transition()
    with pytest.raises(NativeRenewalError):
        t.review()


@pytest.mark.parametrize('fault', ['fork', 'foreign-child', 'missing-parent', 'version-gap', 'header-cipher', 'receipt-cipher'])
def test_partial_or_forked_correction_custody_is_reviewed_instead_of_inferred_complete(issuer, fault):
    t = issuer
    first = original(t, 'rejected')
    child = original(t, replaces=first)
    extra = None
    with t.connection.cursor() as cursor:
        if fault in ('fork', 'foreign-child'):
            identifier = str(uuid4())
            extra = identifier
            cursor.execute('INSERT INTO `tabZATCA Issuance` (name,record_id,replaces_issuance,chain,source_doctype,source_name,source_version) '
                'VALUES (%s,%s,%s,%s,%s,%s,%s)', (identifier, identifier,
                    first['record_id'] if fault == 'fork' else child['record_id'], str(uuid4()), 'Sales Invoice', 'FOREIGN', 1))
        elif fault == 'missing-parent':
            cursor.execute('DELETE FROM `tabZATCA Issuance` WHERE name=%s', (first['record_id'],))
        elif fault == 'version-gap':
            cursor.execute('UPDATE `tabZATCA Issuance` SET source_version=3 WHERE name=%s', (child['record_id'],))
        elif fault == 'header-cipher':
            cursor.execute('UPDATE `tabZATCA Issuance` SET artifact_ciphertext=%s WHERE name=%s', ('INVALID', child['record_id']))
        else:
            cursor.execute('UPDATE `tabZATCA Dispatch Attempt` SET receipt_ciphertext=%s WHERE issuance=%s', ('INVALID', first['record_id']))
    t.connection.commit()
    t.transition()
    try:
        with pytest.raises(NativeRenewalError):
            t.review()
    finally:
        # These are deliberately corrupt rows in this fixture server. Do not
        # let this case's deleted parent create another case's orphan census.
        with t.connection.cursor() as cursor:
            if fault == 'missing-parent':
                cursor.execute('DELETE FROM `tabZATCA Dispatch Attempt` WHERE issuance=%s', (first['record_id'],))
            if extra is not None:
                cursor.execute('DELETE FROM `tabZATCA Issuance` WHERE name=%s', (extra,))
        t.connection.commit()


def test_correction_families_may_cross_the_review_page_boundary_without_double_counting(issuer):
    t = issuer
    first = original(t, 'rejected')
    for _ in range(32):
        original(t)
    original(t, replaces=first)
    t.transition()
    result = t.review()
    assert result['originals_checked'] == '34' and result['corrected_rejections_closed'] == '1'
    assert result['native_delivery_closed'] and result['originals_without_acceptance'] == '1'


def test_prior_v1_activation_custody_remains_readable_without_reconstructing_an_epoch(issuer):
    from zatca_erpgulf.zatca_erpgulf.dispatch_record_codec import decode_record_header, encode_record_header
    from zatca_erpgulf.zatca_erpgulf.renewal_activation_proof import DOMAIN, validate_activation
    from zatca_erpgulf.zatca_erpgulf.renewal_custody import sha256
    t = issuer
    final_ready(t)
    result = t.activate()
    with owned_worker_transaction(t.runtime) as owner:
        store = repository(owner)
        current = store.lock_recorded_chain(result['chain_id'], chain(t)['owner_key'])
        row = store._sql('SELECT activation_header,activation_ciphertext FROM `tabZATCA Issuing Chain` WHERE name=%s',
            (current['record_id'],))[0]
        header = dict(decode_record_header(row['activation_header'].encode()))
        body = dict(decode_record_header(owner.cipher.open(current['record_id'], DOMAIN,
            row['activation_header'].encode(), row['activation_ciphertext'])))
        review = dict(decode_record_header(body['delivery_review'].encode()))
        # Encode an old V1 fixture with its original exact field set/domain.
        review.pop('corrected_rejections_closed')
        review.pop('dispositions_sha256')
        review['scope'] = 'LOCKED_NATIVE_CUSTODY_V1'
        body['delivery_review'] = encode_record_header(review).decode()
        header['delivery_review_sha256'] = sha256(encode_record_header(review))
        encoded = validate_activation(header)
        cipher = owner.cipher.seal(current['record_id'], DOMAIN, encoded, encode_record_header(body))
        owner.database.sql('UPDATE `tabZATCA Issuing Chain` SET activation_header=%s,activation_ciphertext=%s WHERE name=%s',
            (encoded.decode(), cipher, current['record_id']))
        owner.commit()
    before = t.candidate()
    assert t.activate()['reused'] and t.candidate() == before
