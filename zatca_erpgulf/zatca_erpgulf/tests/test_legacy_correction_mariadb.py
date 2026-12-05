"""Actual legacy rejection to native preparation/link/receipt/renewal on private SQL.

Synthetic CA/framework/amounts, intercepted HTTP and Unix-only fixture database.
No installed ERP, authority acceptance, SDK or physical fleet claim.
"""

from datetime import datetime
import base64
import json
import os
from unittest.mock import Mock
from uuid import uuid4

import pytest

from zatca_erpgulf.zatca_erpgulf import legacy_correction as correction, legacy_correction_store as links
from zatca_erpgulf.zatca_erpgulf.legacy_archive import read_captured_xml
from zatca_erpgulf.zatca_erpgulf.legacy_source_reference_restore import restore_captured_references
from zatca_erpgulf.zatca_erpgulf.legacy_delivery_review import read_delivery_review
from zatca_erpgulf.zatca_erpgulf.native_dispatch import read_retained_invoice, reserve_saved_issuance, dispatch_saved_invoice
from zatca_erpgulf.zatca_erpgulf.renewal_activation import activate_renewal_epoch
from zatca_erpgulf.zatca_erpgulf import renewal_readiness, legacy_recovery
from zatca_erpgulf.zatca_erpgulf.native_renewal import NativeRenewalError
from zatca_erpgulf.zatca_erpgulf.legacy_delivery_codec import captured_endpoint
from zatca_erpgulf.zatca_erpgulf.native_transport import NativeResponse
from zatca_erpgulf.zatca_erpgulf.worker_transaction import WorkerTransaction, owned_worker_transaction
from zatca_erpgulf.zatca_erpgulf.tests.test_legacy_delivery_census_mariadb import (
    ready, boundary, materials, connections, isolated_server, tables,
    close_prefix, census, chain, target, repository, reported, pause, root_exchange, request_root, actual_owner_metadata,
)
from zatca_erpgulf.zatca_erpgulf.tests.test_legacy_epoch_proof_mariadb import build_integrity_checked_sample
from zatca_erpgulf.zatca_erpgulf.tests.test_legacy_recovery_mariadb import REASON


pytestmark = pytest.mark.skipif(os.environ.get('ZATCA_RUN_ISOLATED_MARIADB') != '1', reason='Private Unix SQL only')
CORRECTION_REASON = 'Prepare a distinct linked correction of this verified synthetic rejection.'


def rejection(*, clearance=False):
    status = dict(clearanceStatus='NOT_CLEARED') if clearance else dict(reportingStatus='NOT_REPORTED')
    return NativeResponse(400, 'SYNTHETIC', json.dumps(dict(status, validationResults=dict(status='ERROR',
        infoMessages=[], warningMessages=[], errorMessages=[dict(type='ERROR', status='ERROR', message='Synthetic verified rejection')]))).encode())


def matching_response(t):
    if captured_endpoint(t.original_xml) == 'invoices/reporting/single':
        return NativeResponse(200, 'SYNTHETIC', reported())
    return NativeResponse(200, 'SYNTHETIC', json.dumps(dict(clearanceStatus='CLEARED',
        clearedInvoice=base64.b64encode(t.original_xml).decode(),
        validationResults=dict(status='PASS', infoMessages=[], warningMessages=[], errorMessages=[]))).encode())


@pytest.fixture
def correctable(ready, monkeypatch, request):
    t = ready
    monkeypatch.setattr(WorkerTransaction, 'utc_now', lambda owner: (owner.require_owner() or datetime(2026, 12, 5, 13, 14, 15)))
    position = getattr(request, 'param', 0)
    close_prefix(t, skip=(position,), reply=lambda: matching_response(t))
    t.selection = target(t, position); t.original_xml = t.selection[2].read_bytes()
    t.reply = rejection(clearance=captured_endpoint(t.original_xml) == 'invoices/clearance/single')
    t.delivery_id = t.database.sql('SELECT name FROM `tabZATCA Legacy Delivery Review` WHERE source_name=%s',
        (t.selection[0],), as_dict=True)[0]['name']
    t.rejected = t.recover(); t.legacy_delivery = t.delivery_id; t.old_xml = t.original_xml
    t.delivery_id = t.legacy_delivery; t.original_xml = t.old_xml
    t.old_request = read_delivery_review(t.delivery_id, runtime=t.runtime).request_bytes
    def prepare(**options):
        arguments = dict(review_id=t.legacy_delivery, attempt_id=t.rejected['attempt_id'], fence_token=t.rejected['fence_token'],
            reason=CORRECTION_REASON, runtime=t.runtime, translate=str, build=lambda source: build_integrity_checked_sample(t, source))
        arguments.update(options)
        return correction.prepare_legacy_corrected_rejection(**arguments)
    t.correct = prepare
    return t


@pytest.mark.parametrize('ready', [(kind, index, source, False) for kind, index in
    [('company', 0), ('device', 2), ('linked', 1)] for source in ('sales', 'pos')], indirect=True)
def test_actual_linked_preparation_preserves_original_and_ledger_then_waits_for_matching_acceptance(correctable):
    t = correctable; before = chain(t); old_calls = len(t.exchanges)
    try:
        saved = t.correct()
    except Exception as error:
        pytest.fail(getattr(error, 'code', type(error).__name__), pytrace=False)
    assert saved.state == 'PREPARED' and not saved.reused and len(t.exchanges) == old_calls
    assert chain(t)['last_icv'] == '4' and t.runtime.get_doc(t.counter.doctype, t.counter.name).last_issued_icv == '3'
    name, file_id, _path = t.selection
    current = t.runtime.get_doc(t.source.doctype, name)
    assert current.custom_zatca_icv == '4' and current.custom_zatca_issuing_unit == 'egs:'+t.review_id
    assert read_captured_xml(t.review_id, t.source.doctype, name, file_id, runtime=t.runtime).xml_bytes == t.old_xml
    assert read_delivery_review(t.legacy_delivery, runtime=t.runtime).request_bytes == t.old_request
    view = read_retained_invoice(t.source.doctype, name, runtime=t.runtime)
    assert view.icv == '4' and not view.accepted
    result = census(t)
    assert not result['closed'] and result['corrected'] == '0' and result['unaccepted'] == '1'
    assert t.correct().record_id == saved.record_id and t.correct().reused
    invocation = reserve_saved_issuance(t.source.doctype, name, runtime=t.runtime, translate=str)
    with owned_worker_transaction(t.runtime) as owner:
        store = repository(owner); held = store.lock_recorded_chain(t.review_id, before['owner_key'])
        original = store.lock_issuance(held, saved.record_id)
        store.retain_receipt(held, original, attempt_id=invocation.attempt_id, fence_token=invocation.fence_token,
            http_status=200, request_id='SYNTHETIC', body=reported())
        owner.commit()
    assert census(t)['closed'] and census(t)['corrected'] == '1'
    assert t.inspect()['outcome'] == 'VALIDATION_REJECTED' and not t.inspect()['recorded_delivery_closed']
    assert read_captured_xml(t.review_id, t.source.doctype, name, file_id, runtime=t.runtime).xml_bytes == t.old_xml
    assert chain(t)['last_icv'] == '4' and len(t.exchanges) == old_calls
    t.b.request.assert_not_called(); t.source.save.assert_not_called(); t.source.db_set.assert_not_called()


def state(t):
    return {table:t.database.sql('SELECT * FROM `tab'+table+'` WHERE '+column+'=%s', (value,), as_dict=True)
        for table, column, value in [('ZATCA Issuing Chain', 'name', t.review_id),
            ('ZATCA ICV Counter', 'name', t.counter.name), ('ZATCA Legacy Correction', 'delivery_review', t.legacy_delivery),
            ('ZATCA Issuance', 'source_name', t.selection[0]), (t.source.doctype, 'name', t.selection[0])]}


def accept_native(t):
    source_name = t.selection[0]
    t.original_xml = read_retained_invoice(t.source.doctype, source_name, runtime=t.runtime).original_xml
    t.reply = matching_response(t)
    build = Mock(side_effect=AssertionError('Use retained correction'))
    result = dispatch_saved_invoice(t.source.doctype, source_name, runtime=t.runtime, translate=str, build=build)
    build.assert_not_called()
    assert result.outcome in ('REPORTING_MATCHED', 'CLEARANCE_MATCHED')
    return result


@pytest.mark.parametrize('correctable', [0, 2], indirect=True)
@pytest.mark.parametrize('ready', [(kind, index, source, False) for kind, index in
    [('company', 0), ('device', 2), ('linked', 1)] for source in ('sales', 'pos')], indirect=True)
def test_actual_native_dispatch_closes_link_then_real_renewal_preserves_both_originals(correctable, monkeypatch):
    t = correctable; saved = t.correct(); accepted = accept_native(t)
    assert accepted.issuance_id == saved.record_id and accepted.source_projected
    result = census(t)
    assert result['closed'] and result['corrected'] == '1' and result['originals'] == '3'
    assert not t.inspect()['recorded_delivery_closed'] and t.inspect()['outcome'] == 'VALIDATION_REJECTED'
    pause(t)
    review = renewal_readiness.review_native_readiness(t.pending.record_id, runtime=t.runtime, translate=str)
    assert review['native_delivery_closed'] and review['legacy_corrected_rejections_closed'] == '1'
    calls = root_exchange(t, monkeypatch); successor = request_root(t)['candidate_epoch_id']; actual_owner_metadata(t)
    try:
        activated = activate_renewal_epoch(t.pending.record_id, CORRECTION_REASON, runtime=t.runtime, translate=str)
    except NativeRenewalError as error:
        pytest.fail(error.code, pytrace=False)
    assert activated['active'] and len(calls) == 1 and chain(t)['last_icv'] == '4'
    name, file_id, _path = t.selection
    assert read_captured_xml(t.review_id, t.source.doctype, name, file_id, runtime=t.runtime).xml_bytes == t.old_xml
    assert read_delivery_review(t.legacy_delivery, runtime=t.runtime).request_bytes == t.old_request
    assert read_retained_invoice(t.source.doctype, name, runtime=t.runtime).accepted
    retained_index = restore_captured_references(t.review_id, runtime=t.runtime)
    assert retained_index['reused'] and retained_index['accepted'] is False
    with owned_worker_transaction(t.runtime) as owner:
        current = chain(t, successor)
        body = owner.cipher.open(successor, 'egs-renewal-activation', current['activation_header'].encode(), current['activation_ciphertext'])
        sealed = json.loads(json.loads(body)['delivery_review'])
        assert sealed['scope'] == 'LOCKED_LEGACY_AND_NATIVE_CUSTODY_V4'
        assert sealed['legacy_corrected_rejections_closed'] == '1' and sealed['native_originals'] == '1'
    source = t.fresh(); t.prepare(source)
    assert read_retained_invoice(source.doctype, source.name, runtime=t.runtime).icv == '1'
    assert t.runtime.get_doc(t.counter.doctype, t.counter.name).last_issued_icv == '3'


@pytest.mark.parametrize('correctable', [0, 2], indirect=True)
def test_reference_restoration_keeps_original_identity_after_a_real_native_correction_handoff(correctable):
    t = correctable; saved = t.correct()
    name, file_id, _path = t.selection
    before_source = vars(t.runtime.get_doc(t.source.doctype, name)).copy()
    pages = t.database.sql('SELECT name FROM `tabZATCA Legacy History Page` WHERE review_id=%s',
        (t.review_id,), as_dict=True)
    t.database.sql('DELETE FROM `tabZATCA Legacy Source Reference` WHERE review_id=%s', (t.review_id,))
    t.database.sql('UPDATE `tabZATCA Issuing Chain` SET legacy_source_reference_count=NULL WHERE name=%s', (t.review_id,))
    t.database.sql('UPDATE `tabZATCA Legacy History Page` SET legacy_source_reference_count=NULL WHERE review_id=%s', (t.review_id,))
    t.database.commit(); calls = len(t.exchanges)
    assert not restore_captured_references(t.review_id, runtime=t.runtime)['reused']
    for page in pages:
        assert not restore_captured_references(t.review_id, page['name'], runtime=t.runtime)['reused']
    assert vars(t.runtime.get_doc(t.source.doctype, name)) == before_source
    assert read_retained_invoice(t.source.doctype, name, runtime=t.runtime).issuance_id == saved.record_id
    assert read_captured_xml(t.review_id, t.source.doctype, name, file_id, runtime=t.runtime).xml_bytes == t.old_xml
    assert len(t.exchanges) == calls and chain(t)['last_icv'] == '4'


@pytest.mark.parametrize('stage', ['native-original', 'source-output', 'owner-pih', 'link-insert', 'link-readback'])
def test_each_local_preparation_failure_rolls_back_original_handoff_and_link_together(correctable, monkeypatch, stage):
    t = correctable; before = state(t); commits = t.database.commits; sql = t.database.sql
    if stage in ('source-output', 'owner-pih'):
        def fail(statement, values=(), **options):
            result = sql(statement, values, **options)
            if (stage == 'source-output' and statement.startswith('UPDATE `tab'+t.source.doctype+'` SET custom_uuid=')
                    or stage == 'owner-pih' and statement.startswith('UPDATE `tab'+t.selected.doctype+'` SET custom_pih=')):
                raise RuntimeError('PRIVATE SYNTHETIC FAILURE')
            return result
        monkeypatch.setattr(t.database, 'sql', fail)
    elif stage == 'native-original':
        original = links.DispatchStore.stage_issuance
        def fail(store, *args, **kwargs):
            original(store, *args, **kwargs)
            raise RuntimeError('PRIVATE SYNTHETIC FAILURE')
        monkeypatch.setattr(links.DispatchStore, 'stage_issuance', fail)
    else:
        method = 'insert_link' if stage == 'link-insert' else 'native_family'
        monkeypatch.setattr(links.LegacyCorrectionStore, method, Mock(side_effect=RuntimeError('PRIVATE SYNTHETIC FAILURE')))
    with pytest.raises(Exception):
        t.correct()
    assert state(t) == before and t.database.commits == commits


def test_lost_commit_ack_reuses_the_same_immutable_link_and_current_source_without_new_counter(correctable, monkeypatch):
    t = correctable; commit = t.database.commit
    def lost():
        commit()
        raise RuntimeError('PRIVATE LOST ACK')
    with monkeypatch.context() as patch:
        patch.setattr(t.database, 'commit', lost)
        with pytest.raises(Exception) as caught:
            t.correct()
        assert getattr(caught.value, 'commit_uncertain', False)
    before = state(t); reused = t.correct()
    assert reused.reused and chain(t)['last_icv'] == '4' and state(t) == before
    assert len(before['ZATCA Legacy Correction']) == len(before['ZATCA Issuance']) == 1


@pytest.mark.parametrize('fault', ['attempt', 'fence', 'reason', 'phase', 'source-write', 'owner-write'])
def test_unapproved_or_changed_current_inputs_never_generate_or_move_the_source(correctable, fault):
    t = correctable; options = {}
    if fault == 'attempt': options['attempt_id'] = str(uuid4())
    elif fault == 'fence': options['fence_token'] = str(uuid4())
    elif fault == 'reason': options['reason'] = ''
    elif fault == 'phase': t.change(t.b.company, 'custom_phase_1_or_2', 'Phase-1')
    else:
        denied = (t.source.doctype, t.selection[0]) if fault == 'source-write' else (t.selected.doctype, t.selected.name)
        t.runtime.has_permission = lambda dt, op, *, doc, user, raise_exception=True: not (op == 'write' and (dt, doc.name) == denied)
    before = state(t); commits = t.database.commits; build = Mock(side_effect=AssertionError('No signing'))
    with pytest.raises(Exception):
        t.correct(build=build, **options)
    build.assert_not_called()
    assert state(t) == before and t.database.commits == commits


@pytest.mark.parametrize('fault', ['link-cipher', 'link-index', 'native-cipher', 'source-uuid', 'source-unit', 'link-read', 'source-read'])
def test_historical_read_or_census_refuses_missing_binding_after_native_handoff(correctable, fault):
    t = correctable; saved = t.correct()
    if fault in ('link-read', 'source-read'):
        denied = links.DOCTYPE if fault == 'link-read' else t.source.doctype
        t.runtime.has_permission = lambda dt, op, *, doc, user, raise_exception=True: not (dt == denied and op == 'read')
    else:
        with t.connection.cursor() as cursor:
            if fault == 'link-cipher':
                cursor.execute('UPDATE '+links.TABLE+' SET reason_ciphertext=%s WHERE delivery_review=%s', ('PRIVATE INVALID', t.legacy_delivery))
            elif fault == 'link-index':
                cursor.execute('UPDATE '+links.TABLE+' SET native_issuance=%s WHERE delivery_review=%s', (str(uuid4()), t.legacy_delivery))
            elif fault == 'native-cipher':
                cursor.execute('UPDATE `tabZATCA Issuance` SET artifact_ciphertext=%s WHERE name=%s', ('PRIVATE INVALID', saved.record_id))
            else:
                field, value = ('custom_uuid', str(uuid4())) if fault == 'source-uuid' else ('custom_zatca_issuing_unit', 'egs:'+str(uuid4()))
                cursor.execute('UPDATE `tab'+t.source.doctype+'` SET `'+field+'`=%s WHERE name=%s', (value, t.selection[0]))
        t.connection.commit()
    before = state(t); commits = t.database.commits
    with pytest.raises(Exception):
        read_captured_xml(t.review_id, t.source.doctype, t.selection[0], t.selection[1], runtime=t.runtime)
    with pytest.raises(Exception):
        census(t)
    assert state(t) == before and t.database.commits == commits


@pytest.mark.parametrize('parent', ['writes', 'callbacks'])
def test_preparation_does_not_commit_or_discard_parent_work(correctable, parent, monkeypatch):
    t = correctable; before = state(t); commit = Mock(wraps=t.database.commit); rollback = Mock(wraps=t.database.rollback)
    monkeypatch.setattr(t.database, 'commit', commit); monkeypatch.setattr(t.database, 'rollback', rollback)
    if parent == 'writes': t.database.transaction_writes = 1
    else: t.database.after_commit._functions.append(lambda: None)
    with pytest.raises(Exception):
        t.correct()
    commit.assert_not_called(); rollback.assert_not_called()
    assert state(t) == before


def test_source_success_label_does_not_replace_an_absent_or_matching_original_rejection(ready):
    t = ready; matched = t.recover(); build = Mock(side_effect=AssertionError('No signing'))
    before = chain(t)
    with pytest.raises(Exception):
        correction.prepare_legacy_corrected_rejection(t.delivery_id, matched['attempt_id'], matched['fence_token'],
            CORRECTION_REASON, runtime=t.runtime, translate=str, build=build)
    assert chain(t) == before
    build.assert_not_called()


def test_earlier_unknown_call_prevents_correction_even_after_a_later_verified400(ready, monkeypatch):
    t = ready; clock = [datetime(2026, 12, 5, 13, 14, 15)]
    from datetime import timedelta
    monkeypatch.setattr(WorkerTransaction, 'utc_now', lambda owner: (owner.require_owner() or clock[0]))
    original = legacy_recovery._prepare(t.delivery_id, REASON, runtime=t.runtime)
    clock[0] += timedelta(seconds=121); t.reply = rejection()
    rejected = t.recover(mode='retry', previous_attempt=original.reference.attempt_id, previous_fence=original.reference.fence_token)
    assert rejected['unknown_attempts'] == 1
    build = Mock(side_effect=AssertionError('No signing')); before = chain(t)
    with pytest.raises(Exception):
        correction.prepare_legacy_corrected_rejection(t.delivery_id, rejected['attempt_id'], rejected['fence_token'],
            CORRECTION_REASON, runtime=t.runtime, translate=str, build=build)
    assert chain(t) == before
    build.assert_not_called()


def test_a_success_label_or_unrelated_native_invoice_cannot_close_a_prepared_correction(correctable, monkeypatch):
    t = correctable; t.correct()
    with t.connection.cursor() as cursor:
        cursor.execute('UPDATE `tab'+t.source.doctype+'` SET custom_zatca_status=%s WHERE name=%s', ('REPORTED', t.selection[0]))
    t.connection.commit()
    unrelated = t.fresh(); t.prepare(unrelated)
    t.original_xml = read_retained_invoice(unrelated.doctype, unrelated.name, runtime=t.runtime).original_xml
    t.reply = NativeResponse(200, 'SYNTHETIC', reported())
    accepted = dispatch_saved_invoice(unrelated.doctype, unrelated.name, runtime=t.runtime, translate=str,
        build=Mock(side_effect=AssertionError('Use retained unrelated original')))
    assert accepted.outcome == 'REPORTING_MATCHED'
    assert not census(t)['closed'] and census(t)['corrected'] == '0'
    pause(t); calls = root_exchange(t, monkeypatch)
    from zatca_erpgulf.zatca_erpgulf.renewal_request import request_native_renewal
    with pytest.raises(NativeRenewalError):
        request_native_renewal(t.pending.record_id, runtime=t.runtime, translate=str)
    assert not calls


def test_a_later_native_correction_closes_the_rejected_first_correction_and_preserves_legacy_source_identity(correctable, monkeypatch):
    from zatca_erpgulf.zatca_erpgulf.native_dispatch import prepare_corrected_rejection
    t = correctable; first = t.correct(); name = t.selection[0]
    invocation = reserve_saved_issuance(t.source.doctype, name, runtime=t.runtime, translate=str)
    from zatca_erpgulf.zatca_erpgulf.native_dispatch import retain_dispatch_observation, assess_retained_dispatch
    retain_dispatch_observation(invocation, rejection(), runtime=t.runtime)
    assessment, current = assess_retained_dispatch(invocation, runtime=t.runtime)
    assert current and assessment.outcome == 'VALIDATION_REJECTED' and not census(t)['closed']
    monkeypatch.setattr(WorkerTransaction, 'utc_now', lambda owner: (owner.require_owner() or datetime(2026, 12, 5, 13, 14, 16)))
    second = prepare_corrected_rejection(t.source.doctype, name, runtime=t.runtime, translate=str,
        build=lambda source: build_integrity_checked_sample(t, source), rejected_issuance_id=first.record_id,
        rejected_attempt_id=invocation.attempt_id, rejected_fence_token=invocation.fence_token, use_current_issue_time=True)
    assert second.record_id != first.record_id and chain(t)['last_icv'] == '5'
    assert not census(t)['closed']
    accept_native(t)
    result = census(t)
    assert result['closed'] and result['corrected'] == '1'
    assert read_captured_xml(t.review_id, t.source.doctype, name, t.selection[1], runtime=t.runtime).xml_bytes == t.old_xml
    assert t.correct().record_id == second.record_id and t.correct().reused
    pause(t); calls = root_exchange(t, monkeypatch)
    successor = request_root(t)['candidate_epoch_id']; actual_owner_metadata(t)
    activate_renewal_epoch(t.pending.record_id, CORRECTION_REASON, runtime=t.runtime, translate=str)
    with owned_worker_transaction(t.runtime) as owner:
        row = chain(t, successor)
        body = owner.cipher.open(successor, 'egs-renewal-activation', row['activation_header'].encode(), row['activation_ciphertext'])
        review = json.loads(json.loads(body)['delivery_review'])
        assert review['native_originals'] == '2' and review['corrected_rejections_closed'] == '1'
        assert review['legacy_corrected_rejections_closed'] == '1' and review['originals'] == '5'
    assert len(calls) == 1 and chain(t)['last_icv'] == '5'


def test_competing_connection_cannot_observe_a_partial_link_or_source_handoff(correctable, monkeypatch):
    t = correctable; original = links.LegacyCorrectionStore.insert_link; observed = []
    def competing(store, *args, **kwargs):
        header = original(store, *args, **kwargs)
        observer = t.connections()
        try:
            for query, values in [('SELECT name FROM `tabZATCA Issuing Chain` WHERE name=%s FOR UPDATE NOWAIT', (t.review_id,)),
                    ('SELECT name FROM '+links.TABLE+' WHERE delivery_review=%s FOR UPDATE NOWAIT', (t.legacy_delivery,)),
                    ('SELECT name FROM `tab'+t.source.doctype+'` WHERE name=%s FOR UPDATE NOWAIT', (t.selection[0],))]:
                with observer.cursor() as cursor:
                    with pytest.raises(Exception): cursor.execute(query, values)
                observer.rollback(); observed.append(True)
        finally:
            observer.close()
        return header
    monkeypatch.setattr(links.LegacyCorrectionStore, 'insert_link', competing)
    assert t.correct().state == 'PREPARED' and observed == [True, True, True]


@pytest.mark.parametrize('ready', [('company', 0, 'sales', kind) for kind in ('Simplified Invoice', 'Standard Invoice',
    'Simplified Credit Note', 'Standard Credit Note', 'Simplified Debit Note', 'Standard Debit Note')], indirect=True)
def test_template_classification_and_reporting_or_clearance_survive_the_exact_correction_link(correctable):
    from zatca_erpgulf.zatca_erpgulf.issuance_candidate import _invoice_classification
    t = correctable; old = _invoice_classification(t.old_xml)
    saved = t.correct()
    view = read_retained_invoice(t.source.doctype, t.selection[0], runtime=t.runtime)
    assert _invoice_classification(view.original_xml) == old
    assert captured_endpoint(view.original_xml) == captured_endpoint(t.old_xml)
    assert accept_native(t).issuance_id == saved.record_id
    assert census(t)['closed'] and census(t)['corrected'] == '1'
    assert read_captured_xml(t.review_id, t.source.doctype, t.selection[0], t.selection[1], runtime=t.runtime).xml_bytes == t.old_xml


def test_replaying_preparation_requires_the_current_fiscal_source_to_match_the_saved_correction(correctable):
    t = correctable; t.correct()
    source = t.prototypes[t.source.doctype, t.selection[0]]
    source.posting_time = '15:16:17'
    before = state(t); build = Mock(side_effect=AssertionError('No regeneration'))
    with pytest.raises(Exception):
        t.correct(build=build)
    assert state(t) == before
    build.assert_not_called()
    # Diagnostic original access still uses retained fiscal custody and current
    # saved READ, rather than pretending the mutable ERP clock was the old one.
    assert read_captured_xml(t.review_id, t.source.doctype, t.selection[0], t.selection[1], runtime=t.runtime).xml_bytes == t.old_xml


@pytest.mark.parametrize('correctable', [0, 2], indirect=True)
def test_old_attachment_permission_precedes_private_correction_original_opening(correctable, monkeypatch):
    from zatca_erpgulf.zatca_erpgulf.dispatch_record_codec import DispatchRecordCipher
    t = correctable; t.correct(); opened = []; opening = DispatchRecordCipher.open
    def observe(cipher, identifier, kind, header, body):
        opened.append(kind)
        return opening(cipher, identifier, kind, header, body)
    monkeypatch.setattr(DispatchRecordCipher, 'open', observe)
    t.runtime.has_permission = lambda dt, op, *, doc, user, raise_exception=True: not (dt == 'File' and doc.name == t.selection[1])
    with pytest.raises(Exception):
        read_captured_xml(t.review_id, t.source.doctype, t.selection[0], t.selection[1], runtime=t.runtime)
    assert 'artifact' not in opened and 'legacy-history-page' not in opened
