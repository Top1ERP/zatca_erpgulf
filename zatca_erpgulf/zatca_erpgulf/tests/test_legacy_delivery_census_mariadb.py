"""Actual prefix recovery, renewal PATCH and epoch activation on private SQL.

Every HTTP exchange is intercepted. Synthetic CA/framework/financial data do not
qualify installed ERP, authority acceptance, SDK signatures or physical fleet
drain. No delivery census/activation substitute is used in this suite.
"""

import base64
from datetime import timedelta
import json
import os
from types import SimpleNamespace
from unittest.mock import Mock
from uuid import uuid4

from cryptography import x509
from cryptography.x509.oid import NameOID
import pytest

from zatca_erpgulf.zatca_erpgulf import legacy_recovery, renewal_request, renewal_transport
from zatca_erpgulf.zatca_erpgulf import renewal_readiness
from zatca_erpgulf.zatca_erpgulf.dispatch_store import DispatchStore
from zatca_erpgulf.zatca_erpgulf.epoch_activation import active_epoch_proof
from zatca_erpgulf.zatca_erpgulf.legacy_delivery_census import retained_legacy_anchor, inspect_legacy_prefix
from zatca_erpgulf.zatca_erpgulf.legacy_delivery_review import prepare_delivery_review
from zatca_erpgulf.zatca_erpgulf.native_dispatch import reserve_saved_issuance, read_retained_invoice
from zatca_erpgulf.zatca_erpgulf.native_renewal import prepare_renewal, NativeRenewalError
from zatca_erpgulf.zatca_erpgulf.native_transport import NativeResponse
from zatca_erpgulf.zatca_erpgulf.renewal_activation import activate_renewal_epoch
from zatca_erpgulf.zatca_erpgulf.renewal_pause import transition_local_pause
from zatca_erpgulf.zatca_erpgulf.worker_transaction import owned_worker_transaction, WorkerTransaction, OWNED_WORKER
from zatca_erpgulf.zatca_erpgulf.tests.test_legacy_recovery_mariadb import (
    ready, reported, REASON, boundary, materials, connections, isolated_server, tables,
)
from zatca_erpgulf.zatca_erpgulf.tests.test_legacy_archive_mariadb import target
from zatca_erpgulf.zatca_erpgulf.tests.test_renewal_source_company_mariadb import configure
from zatca_erpgulf.zatca_erpgulf.tests.test_onboarding_response import issued_body


pytestmark = pytest.mark.skipif(os.environ.get('ZATCA_RUN_ISOLATED_MARIADB') != '1', reason='Private Unix SQL only')


def repository(owner):
    return DispatchStore(owner.database, storage_namespace=owner.storage_namespace,
        cipher=owner.cipher, owner_check=owner.owner_current)


def chain(t, identifier=None):
    return t.database.sql('SELECT * FROM `tabZATCA Issuing Chain` WHERE name=%s',
        (identifier or t.review_id,), as_dict=True)[0]


def close_prefix(t, *, skip=(), reply=None):
    records = []
    for position in range(t.seed):
        name, file_id, path = target(t, position)
        t.original_xml = path.read_bytes()
        existing = t.database.sql('SELECT name FROM `tabZATCA Legacy Delivery Review` '
            'WHERE source_doctype=%s AND source_name=%s', (t.source.doctype, name), as_dict=True)
        if existing:
            assert len(existing) == 1
            t.delivery_id = existing[0]['name']
        else:
            review = prepare_delivery_review(t.review_id, t.source.doctype, name, file_id, REASON, runtime=t.runtime)
            t.delivery_id = review['record_id']
        records.append(t.delivery_id)
        if position not in skip:
            t.reply = reply or NativeResponse(200, 'SYNTHETIC', reported())
            t.recover()
    return records


def census(t):
    with owned_worker_transaction(t.runtime) as owner:
        store = repository(owner); held = store.lock_recorded_chain(t.review_id, chain(t)['owner_key'])
        anchor = retained_legacy_anchor(store, held, runtime=t.runtime, owner=owner)
        return inspect_legacy_prefix(store, held, anchor, runtime=t.runtime, owner=owner)


def pause(t, identifier=None):
    configure(t)
    t.pending = prepare_renewal(identifier or t.review_id, REASON, runtime=t.runtime)
    with t.connection.cursor() as cursor:
        cursor.execute('ALTER TABLE `tab'+t.selected.doctype+'` ADD COLUMN IF NOT EXISTS custom_otp VARCHAR(140)')
        cursor.execute('UPDATE `tab'+t.selected.doctype+'` SET custom_otp=%s WHERE name=%s', ('123456', t.selected.name))
    t.connection.commit()
    transition_local_pause(t.pending.record_id, 'pause', runtime=t.runtime, translate=str)


def root_exchange(t, monkeypatch):
    current = t.runtime.get_doc(t.selected.doctype, t.selected.name)
    leaf = x509.load_der_x509_certificate(base64.b64decode(current.custom_certificate))
    names = leaf.extensions.get_extension_for_class(x509.SubjectAlternativeName).value.get_values_for_type(x509.DirectoryName)
    serial = next(a.value for name in names for a in name.get_attributes_for_oid(NameOID.SURNAME))
    calls = []
    def exchange(url, body, headers, **options):
        assert OWNED_WORKER.get() is None and t.database.transaction_writes == 0
        assert options['method'] == 'PATCH' and url.endswith('/production/csids')
        assert headers['OTP'] == '123456'
        observer = t.connections()
        try:
            with observer.cursor() as cursor:
                cursor.execute('SELECT state,renewal_attempt FROM `tabZATCA CSID Renewal` WHERE name=%s FOR UPDATE NOWAIT',
                    (t.pending.record_id,))
                state, attempt = cursor.fetchone()
                assert state == 'RENEWAL_PENDING' and attempt
                cursor.execute('SELECT name FROM `tabZATCA Issuing Chain` WHERE name=%s FOR UPDATE NOWAIT', (t.review_id,))
                assert cursor.fetchone()
        finally:
            observer.close()
        calls.append((url, body))
        csr = x509.load_pem_x509_csr(base64.b64decode(json.loads(body)['csr']))
        return NativeResponse(200, 'SYNTHETIC', issued_body(csr, serial=serial))
    monkeypatch.setattr(renewal_transport, '_exchange', exchange)
    return calls


def request_root(t):
    try:
        return renewal_request.request_native_renewal(t.pending.record_id, runtime=t.runtime, translate=str)
    except NativeRenewalError as error:
        pytest.fail(error.code, pytrace=False)


def actual_owner_metadata(t):
    """Fixture columns, not a generic proxy claiming absent optional aliases."""
    metadata = t.runtime.get_meta
    columns = {dt: {r['field'] for r in t.database.sql('SELECT COLUMN_NAME AS field FROM information_schema.columns '
        'WHERE table_schema=DATABASE() AND table_name=%s', ('tab'+dt,), as_dict=True)}
        for dt in ('Company', 'ZATCA Multiple Setting')}
    def actual(dt):
        if dt not in columns:
            return metadata(dt)
        return SimpleNamespace(get_field=lambda key: SimpleNamespace(fieldtype='Long Text') if key in columns[dt] else None,
            has_field=lambda key: key in columns[dt], get_table_fields=lambda: [])
    t.runtime.get_meta = actual


@pytest.mark.parametrize('ready', [(kind, index, source, False) for kind, index in
    [('company', 0), ('device', 2), ('linked', 1)] for source in ('sales', 'pos')], indirect=True)
def test_complete_actual_prefix_enables_root_and_activation_then_new_certificate_issues_one(ready, monkeypatch):
    t = ready; original = chain(t); old_counter = t.database.sql('SELECT * FROM `tabZATCA ICV Counter` WHERE name=%s', (t.counter.name,), as_dict=True)
    close_prefix(t); result = census(t)
    assert result['closed'] and result['originals'] == result['attempts'] == '3'
    assert chain(t)['last_icv'] == original['last_icv'] and chain(t)['previous_hash'] == original['previous_hash']
    pause(t)
    readiness = renewal_readiness.review_native_readiness(t.pending.record_id, runtime=t.runtime, translate=str)
    assert readiness['native_delivery_closed'] and readiness['legacy_delivery_closed']
    assert readiness['originals_checked'] == '0' and readiness['legacy_originals_checked'] == '3'
    assert not readiness['drain_verified']
    calls = root_exchange(t, monkeypatch)
    issued = request_root(t)
    assert issued['state'] == 'RENEWAL_FINAL_READY' and len(calls) == 1
    successor = issued['candidate_epoch_id']; actual_owner_metadata(t)
    activated = activate_renewal_epoch(t.pending.record_id, REASON, runtime=t.runtime, translate=str)
    assert activated['active'] and not activated['reused']
    assert activate_renewal_epoch(t.pending.record_id, REASON, runtime=t.runtime, translate=str)['reused']
    previous = chain(t)
    assert previous['active'] == 0 and previous['last_icv'] == original['last_icv']
    assert previous['previous_hash'] == original['previous_hash']
    source = t.fresh(); t.prepare(source)
    artifact = read_retained_invoice(source.doctype, source.name, runtime=t.runtime)
    assert artifact.icv == '1' and not artifact.accepted
    with owned_worker_transaction(t.runtime) as owner:
        store = repository(owner); current = store.lock_active_chain(previous['owner_key'])
        proof = active_epoch_proof(store, current)
        assert proof['epoch_number'] == 2 and proof['unit_id'] == t.review_id
        header = chain(t, successor)['activation_header']
        encoded = header.encode()
        body = owner.cipher.open(successor, 'egs-renewal-activation', encoded,
            chain(t, successor)['activation_ciphertext'])
        review = json.loads(json.loads(body)['delivery_review'])
        assert review['scope'] == 'LOCKED_LEGACY_AND_NATIVE_CUSTODY_V3'
        assert review['originals'] == review['legacy_originals'] == '3' and review['native_originals'] == '0'
    assert t.database.sql('SELECT * FROM `tabZATCA ICV Counter` WHERE name=%s', (t.counter.name,), as_dict=True) == old_counter
    assert len(calls) == 1
    t.b.request.assert_not_called(); t.source.save.assert_not_called(); t.source.db_set.assert_not_called()


@pytest.mark.parametrize('mode', ['not-reviewed', 'not-sent', 'technical', 'rejected', 'unknown'])
def test_incomplete_prefix_never_reserves_or_invokes_root_even_if_source_says_reported(ready, monkeypatch, mode):
    t = ready
    if mode == 'not-reviewed':
        t.recover()
    elif mode in ('not-sent', 'unknown'):
        close_prefix(t, skip=(1,))
        if mode == 'unknown':
            # Each retained CSID has its own ICV2. The private database keeps
            # other cases' histories, so the counter alone is not an identity.
            rows = t.database.sql('SELECT name FROM `tabZATCA Legacy Delivery Review` WHERE review_id=%s AND icv=%s',
                (t.review_id, '2'), as_dict=True)
            assert len(rows) == 1
            t.delivery_id = rows[0]['name']
            legacy_recovery._prepare(t.delivery_id, REASON, runtime=t.runtime)
    else:
        reply = NativeResponse(503, 'SYNTHETIC', b'{}') if mode == 'technical' else NativeResponse(400, 'SYNTHETIC',
            json.dumps(dict(reportingStatus='NOT_REPORTED', validationResults=dict(status='ERROR', infoMessages=[], warningMessages=[],
                errorMessages=[dict(type='ERROR', status='ERROR', message='Synthetic rejection')]))).encode())
        close_prefix(t, reply=reply)
    with t.connection.cursor() as cursor:
        cursor.execute('UPDATE `tab'+t.source.doctype+'` SET custom_zatca_status=%s WHERE custom_zatca_issuing_unit=%s', ('REPORTED', t.source.custom_zatca_issuing_unit))
    t.connection.commit()
    invoke = Mock(side_effect=AssertionError('No root call'))
    monkeypatch.setattr(renewal_request, 'invoke_renewal_request', invoke)
    if mode == 'unknown':
        configure(t)
        before = chain(t); commits = t.database.commits
        # A reserved, unobserved recovery still owns the common issuer slot.
        # The real active-chain guard must stop even pending renewal creation;
        # do not weaken that earlier hold to reach the later delivery census.
        with pytest.raises(NativeRenewalError) as caught:
            prepare_renewal(t.review_id, REASON, runtime=t.runtime)
        assert caught.value.code == 'dispatch_chain_legacy_recovery_hold'
        assert chain(t) == before and t.database.commits == commits
        assert not t.database.sql('SELECT name FROM `tabZATCA CSID Renewal` WHERE old_chain=%s',
            (t.review_id,), as_dict=True)
        invoke.assert_not_called()
        return
    pause(t)
    before = chain(t); commits = t.database.commits
    with pytest.raises(NativeRenewalError):
        renewal_request.request_native_renewal(t.pending.record_id, runtime=t.runtime, translate=str)
    assert chain(t) == before and t.database.commits == commits
    assert not t.database.sql('SELECT name FROM `tabZATCA Onboarding Attempt` WHERE chain=%s', (t.pending.record_id,), as_dict=True)
    invoke.assert_not_called()


@pytest.mark.parametrize('fault', ['review-cipher', 'attempt-cipher', 'receipt-cipher', 'page-cipher', 'source-read',
    'file-read', 'attempt-read', 'counter-read', 'extra-counter', 'orphan-attempt'])
def test_changed_private_evidence_or_permissions_stop_actual_root_before_reservation(ready, monkeypatch, fault):
    t = ready; close_prefix(t); pause(t)
    if fault.endswith('-read'):
        denied = {'source-read': t.source.doctype, 'file-read': 'File', 'attempt-read': 'ZATCA Legacy Delivery Attempt',
            'counter-read': 'ZATCA ICV Counter'}[fault]
        t.runtime.has_permission = lambda dt, op, *, doc, user, raise_exception=True: not (dt == denied and op == 'read')
    else:
        with t.connection.cursor() as cursor:
            if fault == 'extra-counter':
                cursor.execute('INSERT INTO `tabZATCA ICV Counter` (name,issuing_unit,active) VALUES (%s,%s,0)',
                    ('EXTRA', t.counter.issuing_unit))
            elif fault == 'orphan-attempt':
                orphan_id = str(uuid4())
                cursor.execute('INSERT INTO `tabZATCA Legacy Delivery Attempt` (name,record_id,delivery_review,owner_key,chain) '
                    'VALUES (%s,%s,%s,%s,%s)', (orphan_id, orphan_id, str(uuid4()), chain(t)['owner_key'], t.review_id))
            else:
                table, field = {'review-cipher': ('ZATCA Legacy Delivery Review', 'request_ciphertext'),
                    'attempt-cipher': ('ZATCA Legacy Delivery Attempt', 'reason_ciphertext'),
                    'receipt-cipher': ('ZATCA Legacy Delivery Attempt', 'receipt_ciphertext'),
                    'page-cipher': ('ZATCA Legacy History Page', 'page_ciphertext')}[fault]
                locator = 'review_id' if table == 'ZATCA Legacy History Page' else 'chain' if table == 'ZATCA Legacy Delivery Attempt' else 'review_id'
                cursor.execute('UPDATE `tab'+table+'` SET `'+field+'`=%s WHERE `'+locator+'`=%s', ('PRIVATE INVALID', t.review_id))
        t.connection.commit()
    calls = root_exchange(t, monkeypatch); commits = t.database.commits
    try:
        with pytest.raises(NativeRenewalError) as caught:
            renewal_request.request_native_renewal(t.pending.record_id, runtime=t.runtime, translate=str)
        assert 'PRIVATE' not in str(caught.value) and caught.value.__context__ is None
        assert not calls and t.database.commits == commits
    finally:
        if fault == 'orphan-attempt':
            with t.connection.cursor() as cursor:
                cursor.execute('DELETE FROM `tabZATCA Legacy Delivery Attempt` WHERE name=%s', (orphan_id,))
            t.connection.commit()


def test_preflight_rechecks_prefix_receipts_after_root_reservation_and_never_uses_stale_report(ready, monkeypatch):
    t = ready; close_prefix(t); pause(t); calls = root_exchange(t, monkeypatch)
    preflight = renewal_request._preflight
    def changed(value, *, runtime):
        with t.connection.cursor() as cursor:
            cursor.execute('UPDATE `tabZATCA Legacy Delivery Attempt` SET receipt_ciphertext=%s WHERE chain=%s LIMIT 1', ('PRIVATE INVALID', t.review_id))
        t.connection.commit()
        return preflight(value, runtime=runtime)
    monkeypatch.setattr(renewal_request, '_preflight', changed)
    with pytest.raises(NativeRenewalError):
        renewal_request.request_native_renewal(t.pending.record_id, runtime=t.runtime, translate=str)
    assert not calls
    row = t.database.sql('SELECT state,renewal_attempt FROM `tabZATCA CSID Renewal` WHERE name=%s', (t.pending.record_id,), as_dict=True)[0]
    assert row['state'] == 'RENEWAL_PENDING' and row['renewal_attempt']


def native_original(t, *, accept=True):
    source = t.fresh(); saved = t.prepare(source)
    invocation = reserve_saved_issuance(source.doctype, source.name, runtime=t.runtime, translate=str)
    if accept:
        with owned_worker_transaction(t.runtime) as owner:
            store = repository(owner); held = store.lock_recorded_chain(invocation.chain_id, chain(t)['owner_key'])
            original = store.lock_issuance(held, saved.record_id)
            store.retain_receipt(held, original, attempt_id=invocation.attempt_id, fence_token=invocation.fence_token,
                http_status=200, request_id='SYNTHETIC', body=reported())
            owner.commit()
    return saved


@pytest.mark.parametrize('accept', [False, True])
def test_native_tail_is_reviewed_separately_from_positive_prefix_without_counter_reset(ready, monkeypatch, accept):
    t = ready; close_prefix(t); native_original(t, accept=accept); before = chain(t)
    assert before['last_icv'] == '4'
    pause(t); calls = root_exchange(t, monkeypatch)
    if not accept:
        with pytest.raises(NativeRenewalError):
            renewal_request.request_native_renewal(t.pending.record_id, runtime=t.runtime, translate=str)
        assert not calls
    else:
        result = request_root(t)
        assert result['state'] == 'RENEWAL_FINAL_READY' and len(calls) == 1
        actual_owner_metadata(t)
        activated = activate_renewal_epoch(t.pending.record_id, REASON, runtime=t.runtime, translate=str)
        assert activated['active'] and chain(t)['last_icv'] == '4'
        assert chain(t)['previous_hash'] == before['previous_hash']


def test_epoch_three_does_not_revive_or_reset_the_retained_legacy_allocator(ready, monkeypatch):
    t = ready; close_prefix(t); pause(t); first_calls = root_exchange(t, monkeypatch)
    successor = request_root(t)['candidate_epoch_id']
    actual_owner_metadata(t); activate_renewal_epoch(t.pending.record_id, REASON, runtime=t.runtime, translate=str)
    pause(t, successor); second_calls = root_exchange(t, monkeypatch)
    third = request_root(t)['candidate_epoch_id']
    activate_renewal_epoch(t.pending.record_id, REASON, runtime=t.runtime, translate=str)
    source = t.fresh(); t.prepare(source)
    assert read_retained_invoice(source.doctype, source.name, runtime=t.runtime).icv == '1'
    with owned_worker_transaction(t.runtime) as owner:
        store = repository(owner); active = store.lock_active_chain(chain(t)['owner_key'])
        assert active['record_id'] == third and active_epoch_proof(store, active)['epoch_number'] == 3
    assert len(first_calls) == len(second_calls) == 1 and chain(t)['last_icv'] == '3'
    counter = t.runtime.get_doc(t.counter.doctype, t.counter.name)
    assert counter.active == 0 and counter.last_issued_icv == '3'


@pytest.mark.parametrize('ready', [('company', 0, 'sales', False, 65)], indirect=True)
def test_full_census_exhausts_more_than_one_captured_page_and_every_recovery_review(ready, monkeypatch):
    t = ready; close_prefix(t); result = census(t)
    assert result['closed'] and result['originals'] == result['attempts'] == '65'
    pages = t.database.sql('SELECT COUNT(*) AS n FROM `tabZATCA Legacy History Page` WHERE review_id=%s',
        (t.review_id,), as_dict=True)[0]['n']
    assert pages == 2
    pause(t); calls = root_exchange(t, monkeypatch)
    assert request_root(t)['state'] == 'RENEWAL_FINAL_READY'
    assert len(calls) == 1 and chain(t)['last_icv'] == '65'


@pytest.mark.parametrize('ready', [('company', 0, 'sales', False, 1, 'paused')], indirect=True)
def test_superseding_proposal_keeps_unit_identity_and_exact_preexisting_recovery_original(ready, monkeypatch):
    t = ready; unit_id = t.review_id; old_delivery = t.delivery_id
    original = json.loads(chain(t)['registration_header'])
    t.review(expected_xml_sha256=original['xml_sha256'], history_review_id=unit_id,
        history_page_after='0', legacy_allocation_operation='resume')
    newer = t.review(expected_xml_sha256=original['xml_sha256'], reason=REASON, supersedes_review_id=unit_id)
    def operation(**options):
        return t.review(expected_xml_sha256=original['xml_sha256'], reason=REASON,
            history_review_id=newer.record_id, history_page_after='0', **options)
    assert operation(legacy_unit_mapping=True).unit_mapping.unit_id == unit_id
    operation(history_capture=True); operation(history_audit=True)
    held = operation(legacy_allocation_operation='pause').allocation_hold
    assert operation(legacy_epoch_activation=True).active
    t.review_id = newer.record_id; t.hold_id = held.hold_id
    assert close_prefix(t) == [old_delivery] and census(t)['closed']
    pause(t); calls = root_exchange(t, monkeypatch)
    successor = request_root(t)['candidate_epoch_id']
    actual_owner_metadata(t); activate_renewal_epoch(t.pending.record_id, REASON, runtime=t.runtime, translate=str)
    assert chain(t, successor)['native_unit_id'] == unit_id != t.review_id
    source = t.fresh(); t.prepare(source)
    assert read_retained_invoice(source.doctype, source.name, runtime=t.runtime).icv == '1'
    assert chain(t)['last_icv'] == '1' and len(calls) == 1


def test_known_later_match_cannot_erase_an_earlier_unknown_call_in_the_prefix(ready, monkeypatch):
    t = ready; close_prefix(t, skip=(1,))
    selected = target(t, 1); t.original_xml = selected[2].read_bytes()
    t.delivery_id = t.database.sql('SELECT name FROM `tabZATCA Legacy Delivery Review` WHERE source_name=%s',
        (selected[0],), as_dict=True)[0]['name']
    clock = [t.database.sql('SELECT UTC_TIMESTAMP(6) AS now', as_dict=True)[0]['now']]
    monkeypatch.setattr(WorkerTransaction, 'utc_now', lambda owner: (owner.require_owner() or clock[0]))
    unknown = legacy_recovery._prepare(t.delivery_id, REASON, runtime=t.runtime)
    clock[0] += timedelta(seconds=121)
    t.reply = NativeResponse(200, 'SYNTHETIC', reported())
    matched = t.recover(mode='retry', previous_attempt=unknown.reference.attempt_id,
        previous_fence=unknown.reference.fence_token)
    assert matched['matching_responses'] == matched['unknown_attempts'] == 1
    result = census(t)
    assert not result['closed'] and result['unknown'] == result['unaccepted'] == '1'
    pause(t); calls = root_exchange(t, monkeypatch)
    with pytest.raises(NativeRenewalError) as caught:
        renewal_request.request_native_renewal(t.pending.record_id, runtime=t.runtime, translate=str)
    assert caught.value.code == 'renewal_activation_legacy_delivery_open' and not calls


@pytest.mark.parametrize('ready', [('company', 0, 'sales', True)], indirect=True)
def test_standard_prefix_requires_retained303_and_explicit_reporting_for_each_original(ready, monkeypatch):
    t = ready
    close_prefix(t, skip=tuple(range(t.seed)))
    for position in range(t.seed):
        name, _file, path = target(t, position); t.original_xml = path.read_bytes()
        t.delivery_id = t.database.sql('SELECT name FROM `tabZATCA Legacy Delivery Review` WHERE source_name=%s',
            (name,), as_dict=True)[0]['name']
        t.reply = NativeResponse(303, 'SYNTHETIC', b'')
        disabled = t.recover()
        assert not disabled['recorded_delivery_closed']
        t.reply = NativeResponse(200, 'SYNTHETIC', reported())
        assert t.recover(mode='fallback', previous_attempt=disabled['attempt_id'],
            previous_fence=disabled['fence_token'])['recorded_delivery_closed']
    result = census(t)
    assert result['closed'] and result['originals'] == '3' and result['attempts'] == '6'
    pause(t); calls = root_exchange(t, monkeypatch)
    assert request_root(t)['state'] == 'RENEWAL_FINAL_READY' and len(calls) == 1


def test_official_duplicate_reporting_responses_close_the_exact_complete_prefix(ready, monkeypatch):
    t = ready
    duplicate = NativeResponse(409, 'SYNTHETIC', json.dumps(dict(reportingStatus='NOT_REPORTED',
        validationResults=dict(status='ERROR', infoMessages=[], warningMessages=[], errorMessages=[dict(type='ERROR',
            status='ERROR', message='Invoice was already reported successfully earlier.')]))).encode())
    close_prefix(t, reply=duplicate)
    assert census(t)['closed']
    pause(t); calls = root_exchange(t, monkeypatch)
    assert request_root(t)['state'] == 'RENEWAL_FINAL_READY' and len(calls) == 1


def test_candidate_does_not_override_changed_prefix_evidence_at_local_activation(ready, monkeypatch):
    t = ready; close_prefix(t); pause(t); calls = root_exchange(t, monkeypatch)
    successor = request_root(t)['candidate_epoch_id']; actual_owner_metadata(t)
    with t.connection.cursor() as cursor:
        cursor.execute('UPDATE `tabZATCA Legacy Delivery Attempt` SET receipt_ciphertext=%s WHERE chain=%s LIMIT 1',
            ('PRIVATE INVALID', t.review_id))
    t.connection.commit(); old = chain(t); candidate = chain(t, successor); commits = t.database.commits
    with pytest.raises(NativeRenewalError) as caught:
        activate_renewal_epoch(t.pending.record_id, REASON, runtime=t.runtime, translate=str)
    assert 'PRIVATE' not in str(caught.value) and chain(t) == old and chain(t, successor) == candidate
    assert t.database.commits == commits and len(calls) == 1
