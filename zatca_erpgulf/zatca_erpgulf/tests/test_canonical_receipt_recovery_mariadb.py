"""Actual canonical workers interrupted after receipt custody, strictly offline.

Real local activation, builders, worker/custody and explicit recovery compose
over synthetic framework/CA/replies and fixture-owned SQL. No installed ERP,
trusted authority receipt, SDK or real queue/process acceptance is claimed.
"""

import json
import os
from contextlib import contextmanager
from unittest.mock import Mock

import pytest

from zatca_erpgulf.zatca_erpgulf import (
    collection_intent, native_dispatch, native_projection, native_transport,
    submission_intent_worker as worker, submission_intent_reconciliation as recovery,
)
from zatca_erpgulf.zatca_erpgulf.native_transport import NativeResponse
from zatca_erpgulf.zatca_erpgulf.native_dispatch import NativeDispatchError
from zatca_erpgulf.zatca_erpgulf.native_provider import NativeProviderError
from zatca_erpgulf.zatca_erpgulf.dispatch_store import DispatchStoreError
from zatca_erpgulf.zatca_erpgulf.dispatch_record_codec import DispatchRecordError
from zatca_erpgulf.zatca_erpgulf.worker_transaction import WorkerTransactionError
from zatca_erpgulf.zatca_erpgulf.tests.test_canonical_epochs_mariadb import (
    target as epoch_target, issued_epoch, canonical, ready, flow, materials, boundary, connections, isolated_server, tables, OWNERS,
)
from zatca_erpgulf.zatca_erpgulf.tests.test_legacy_runtime_reuse_mariadb import collection_parent
from zatca_erpgulf.zatca_erpgulf.tests.test_canonical_draft_mariadb import fresh_worker_session


pytestmark = pytest.mark.skipif(os.environ.get('ZATCA_RUN_ISOLATED_MARIADB') != '1',
    reason='Fixture-owned Unix SQL only')


@pytest.fixture
def target(boundary, materials, monkeypatch, connections, tables, request):
    c = epoch_target.__wrapped__(boundary, materials, monkeypatch, connections, tables, request)
    # This is a captured policy label only. Both native exchanges and the old
    # test client are intercepted; the offline plugin denies real networking.
    c.b.company.custom_production_url = 'https://gw-fatoora.zatca.gov.sa/e-invoicing/core/'
    c.invoice_base_url = c.b.company.custom_production_url
    return c


@contextmanager
def queued(c, monkeypatch):
    c.runtime.flags = {}
    c.no_build = Mock(side_effect=AssertionError('Unused synthetic builder'))
    with collection_parent(c, monkeypatch):
        permission = c.runtime.has_permission
        c.runtime.has_permission = lambda dt, operation, *, doc, user, raise_exception=True: (
            dt == 'Customer' and operation == 'read'
            or permission(dt, operation, doc=doc, user=user, raise_exception=raise_exception))
        request = collection_intent.register_native_collection(
            c.runtime.get_doc(c.source.doctype, c.source.name), runtime=c.runtime, translate=str, intent='manual')
        c.database.commit()
        identifier = request['request_id']
        c.row = lambda: c.database.sql('SELECT * FROM `tabZATCA Submission Intent` WHERE name=%s',
            (identifier,), as_dict=True)[0]
        c.execute = lambda: worker.run_submission_intent(identifier, runtime=c.runtime, translate=str,
            build=lambda source: c.module._process_submitted_invoice(source, bypass_background_check=True))
        yield identifier


def response_exchange(c, monkeypatch, scenario):
    exchange = native_transport._exchange
    responses = []
    def invoke(url, body, headers, **options):
        base = exchange(url, body, headers, **options)
        if scenario == 'fallback303' and url.endswith('/clearance/single'):
            response = NativeResponse(303, 'SYNTHETIC-DISABLED', b'Clearance disabled')
        elif scenario == 'duplicate208':
            response = NativeResponse(208, 'SYNTHETIC-DUPLICATE', base.body)
        elif scenario == 'duplicate409':
            response = NativeResponse(409, 'SYNTHETIC-DUPLICATE', json.dumps(dict(reportingStatus='NOT_REPORTED',
                validationResults=dict(status='ERROR', infoMessages=[], warningMessages=[], errorMessages=[dict(
                    type='ERROR', status='ERROR', message='Invoice was already reported successfully earlier.')]))).encode())
        elif scenario == 'rejected400':
            response = NativeResponse(400, 'SYNTHETIC-REJECTED', json.dumps(dict(reportingStatus='NOT_REPORTED',
                validationResults=dict(status='ERROR', infoMessages=[], warningMessages=[], errorMessages=[dict(
                    type='ERROR', status='ERROR', code='QRCODE_INVALID', message='Synthetic rejection')]))).encode())
        elif scenario == 'technical503':
            response = NativeResponse(503, 'SYNTHETIC-TECHNICAL', b'{"message":"Synthetic unavailable"}')
        elif scenario == 'unconfirmed200':
            response = NativeResponse(200, 'SYNTHETIC-UNCONFIRMED', b'{}')
        else:
            response = base
        responses.append(response)
        return response
    monkeypatch.setattr(native_transport, '_exchange', invoke)
    return responses


CASES = [(owner, (doctype, scenario in ('report200', 'duplicate409')), scenario)
    for owner in OWNERS for doctype in ('Sales Invoice', 'POS Invoice')
    for scenario in ('report200', 'clear200', 'duplicate208', 'duplicate409', 'fallback303')]


@pytest.mark.parametrize(('target', 'issued_epoch', 'scenario'), CASES, indirect=['target', 'issued_epoch'])
@pytest.mark.parametrize('stop', ['assessment', 'projection'])
@pytest.mark.parametrize('canonical', [('invoice-template-15', 'SAR', 15),
    ('item-template-mixed-rates', 'USD', 16)], indirect=True)
def test_actual_worker_recovers_exact_saved_receipt_without_builder_or_http(canonical, monkeypatch, scenario, stop):
    c = canonical
    responses = response_exchange(c, monkeypatch, scenario)
    with queued(c, monkeypatch) as identifier:
        assess = native_dispatch.assess_retained_dispatch
        with monkeypatch.context() as fault:
            def interrupted(invocation, **options):
                if invocation.route.endpoint.endswith('reporting/single') or scenario != 'fallback303':
                    raise RuntimeError('SYNTHETIC STOP AFTER RECEIPT')
                return assess(invocation, **options)
            if stop == 'assessment':
                fault.setattr(native_dispatch, 'assess_retained_dispatch', interrupted)
            else:
                fault.setattr(native_dispatch, '_project_source_status', Mock(
                    side_effect=RuntimeError('SYNTHETIC STOP BEFORE PROJECTION')))
            assert c.execute()['status'] == 'REVIEW'
        count = 2 if scenario == 'fallback303' else 1
        assert len(c.requests) == count and c.head() == '1'
        original = native_dispatch.read_retained_invoice(c.source.doctype, c.source.name, runtime=c.runtime)
        assert original.original_xml == c.requests[0][2]
        if count == 2:
            assert c.sent[0] == c.sent[1] and responses[0].http_status == 303
        row = dict(c.row())
        assert row['state'] == 'REVIEW' and row['fence_token']
        before = c.runtime.get_doc(c.source.doctype, c.source.name)
        assert before.custom_zatca_status == 'Not Submitted' and before.custom_zatca_full_response == ''
        no_metadata = Mock(side_effect=AssertionError('Saved receipt cannot regenerate XML'))
        no_signing = Mock(side_effect=AssertionError('Saved receipt cannot sign XML again'))
        no_http = Mock(side_effect=AssertionError('Saved receipt recovery cannot send HTTP'))
        monkeypatch.setattr(c.module, 'prepare_invoice_generation', no_metadata)
        monkeypatch.setattr(c.module, 'sign_invoice_xml', no_signing)
        monkeypatch.setattr(native_transport, '_exchange', no_http)
        result = recovery.reconcile_saved_result(identifier, 'REVIEW', row['fence_token'], runtime=c.runtime)
        assert result['status'] == 'COMPLETE' and result['accepted']
        assert c.row()['state'] == 'COMPLETE' and c.row()['resolution_ciphertext']
        assert c.row()['intent_header'] == row['intent_header'] and c.row()['intent_ciphertext'] == row['intent_ciphertext']
        # Native command reconciliation intentionally changes its audit only.
        # Explicit accepted-status projection is its distinct existing action.
        source = c.runtime.get_doc(c.source.doctype, c.source.name)
        assert source.custom_zatca_status == before.custom_zatca_status
        assert source.custom_zatca_full_response == before.custom_zatca_full_response
        projection = native_projection.project_accepted_status(c.source.doctype, c.source.name, runtime=c.runtime)
        expected = 'CLEARED' if scenario in ('clear200', 'duplicate208') else 'REPORTED'
        source = c.runtime.get_doc(c.source.doctype, c.source.name)
        assert projection.updated and source.custom_zatca_status == expected
        assert source.custom_zatca_full_response == responses[-1].body.decode('utf-8')
        assert recovery.reconcile_saved_result(identifier, 'REVIEW', row['fence_token'], runtime=c.runtime)['reused']
        after = native_dispatch.read_retained_invoice(c.source.doctype, c.source.name, runtime=c.runtime)
        assert after.accepted and after.original_xml == original.original_xml
        assert after.invoice_uuid == original.invoice_uuid and after.icv == original.icv == '1'
        assert c.head() == '1' and len(c.requests) == count
        no_metadata.assert_not_called(); no_signing.assert_not_called(); no_http.assert_not_called()
        c.b.request.assert_not_called()


@pytest.mark.parametrize('target', OWNERS, indirect=True)
@pytest.mark.parametrize('issued_epoch', [('Sales Invoice', True), ('POS Invoice', True)], indirect=True)
@pytest.mark.parametrize('scenario', ['rejected400', 'technical503', 'unconfirmed200'])
def test_actual_saved_unaccepted_receipt_never_completes_the_request_or_projects_acceptance(canonical, monkeypatch, scenario):
    c = canonical
    response_exchange(c, monkeypatch, scenario)
    with queued(c, monkeypatch) as identifier:
        assert c.execute()['status'] == 'REVIEW'
        row = dict(c.row())
        original = native_dispatch.read_retained_invoice(c.source.doctype, c.source.name, runtime=c.runtime)
        assert not original.accepted and original.original_xml == c.requests[0][2]
        with pytest.raises((recovery.IntentReconciliationError, DispatchStoreError)):
            recovery.reconcile_saved_result(identifier, 'REVIEW', row['fence_token'], runtime=c.runtime)
        assert c.row() == row
        source = c.runtime.get_doc(c.source.doctype, c.source.name)
        assert source.custom_zatca_status == 'Not Submitted' and source.custom_zatca_full_response == ''
        assert c.head() == '1' and len(c.requests) == 1


@pytest.mark.parametrize('target', OWNERS, indirect=True)
@pytest.mark.parametrize('issued_epoch', [('Sales Invoice', True), ('POS Invoice', True)], indirect=True)
@pytest.mark.parametrize('fault', ['source-changed', 'source-write-denied', 'receipt-cipher'])
def test_actual_receipt_recovery_holds_changed_source_access_or_custody(canonical, monkeypatch, fault):
    c = canonical
    with queued(c, monkeypatch) as identifier:
        with monkeypatch.context() as stop:
            stop.setattr(native_dispatch, 'assess_retained_dispatch', Mock(side_effect=RuntimeError('SYNTHETIC STOP')))
            assert c.execute()['status'] == 'REVIEW'
        row = dict(c.row())
        original = native_dispatch.read_retained_invoice(c.source.doctype, c.source.name, runtime=c.runtime)
        if fault == 'source-changed':
            c.source.grand_total += 1
        elif fault == 'source-write-denied':
            permission = c.runtime.has_permission
            monkeypatch.setattr(c.runtime, 'has_permission', lambda dt, operation, *, doc, user, raise_exception=True:
                False if dt == c.source.doctype and operation == 'write'
                else permission(dt, operation, doc=doc, user=user, raise_exception=raise_exception))
        else:
            c.database.sql('UPDATE `tabZATCA Dispatch Attempt` SET receipt_ciphertext=%s WHERE record_id=%s',
                ('SYNTHETIC INVALID CIPHER', original.attempt_id))
            c.database.commit()
        with pytest.raises((recovery.IntentReconciliationError, NativeProviderError, NativeDispatchError,
                DispatchStoreError, DispatchRecordError)):
            recovery.reconcile_saved_result(identifier, 'REVIEW', row['fence_token'], runtime=c.runtime)
        assert c.row() == row and c.head() == '1' and len(c.requests) == 1
        source = c.runtime.get_doc(c.source.doctype, c.source.name)
        assert source.custom_zatca_status == 'Not Submitted' and source.custom_zatca_full_response == ''


@pytest.mark.parametrize('target', OWNERS, indirect=True)
@pytest.mark.parametrize('issued_epoch', [('Sales Invoice', True), ('POS Invoice', True)], indirect=True)
def test_failed_raw_receipt_storage_never_completes_or_reinvokes_actual_worker(canonical, monkeypatch):
    c = canonical
    with queued(c, monkeypatch) as identifier:
        with monkeypatch.context() as fault:
            fault.setattr(native_dispatch, 'retain_dispatch_observation', Mock(side_effect=RuntimeError('SYNTHETIC STORAGE FAILURE')))
            assert c.execute()['status'] == 'REVIEW'
        row = dict(c.row())
        original = native_dispatch.read_retained_invoice(c.source.doctype, c.source.name, runtime=c.runtime)
        assert not original.accepted and original.state == 'DISPATCHING'
        with pytest.raises(recovery.IntentReconciliationError):
            recovery.reconcile_saved_result(identifier, 'REVIEW', row['fence_token'], runtime=c.runtime)
        assert c.execute() == {'status': 'REVIEW', 'intent_id': identifier}
        assert c.row() == row and c.head() == '1' and len(c.requests) == 1


@pytest.mark.parametrize('target', OWNERS, indirect=True)
@pytest.mark.parametrize('issued_epoch', [(doctype, simplified)
    for doctype in ('Sales Invoice', 'POS Invoice') for simplified in (True, False)], indirect=True)
def test_lost_projection_commit_ack_recovers_from_a_fresh_session_without_compensation(canonical, monkeypatch):
    c = canonical
    with queued(c, monkeypatch) as identifier:
        commit = c.connection.commit
        lost = []
        def acknowledge():
            with c.connection.cursor() as cursor:
                cursor.execute('SELECT custom_zatca_status FROM `tab' + c.source.doctype + '` WHERE name=%s', (c.source.name,))
                status = cursor.fetchone()[0]
            commit()
            if status in ('REPORTED', 'CLEARED') and not lost:
                lost.append(True)
                raise RuntimeError('SYNTHETIC LOST PROJECTION COMMIT ACK')
        monkeypatch.setattr(c.connection, 'commit', acknowledge)
        with pytest.raises(WorkerTransactionError):
            c.execute()
        assert lost == [True] and len(c.requests) == 1
        no_metadata = Mock(side_effect=AssertionError('Unknown projection ACK cannot regenerate'))
        no_signing = Mock(side_effect=AssertionError('Unknown projection ACK cannot re-sign'))
        no_http = Mock(side_effect=AssertionError('Unknown projection ACK cannot resend'))
        monkeypatch.setattr(c.module, 'prepare_invoice_generation', no_metadata)
        monkeypatch.setattr(c.module, 'sign_invoice_xml', no_signing)
        monkeypatch.setattr(native_transport, '_exchange', no_http)
        # Do not reset the old transaction's write counter/callback ownership.
        # Only a new physical session can establish what actually committed.
        with fresh_worker_session(c):
            row = dict(c.row())
            assert row['state'] == 'RUNNING' and row['fence_token']
            source = c.runtime.get_doc(c.source.doctype, c.source.name)
            assert source.custom_zatca_status in ('REPORTED', 'CLEARED')
            response = source.custom_zatca_full_response
            original = native_dispatch.read_retained_invoice(c.source.doctype, c.source.name, runtime=c.runtime)
            assert original.accepted and original.original_xml == c.requests[0][2]
            result = recovery.reconcile_saved_result(identifier, 'RUNNING', row['fence_token'], runtime=c.runtime)
            assert result['accepted'] and c.row()['state'] == 'COMPLETE' and c.head() == '1'
            assert c.runtime.get_doc(c.source.doctype, c.source.name).custom_zatca_full_response == response
            assert not native_projection.project_accepted_status(c.source.doctype, c.source.name, runtime=c.runtime).updated
        no_metadata.assert_not_called(); no_signing.assert_not_called(); no_http.assert_not_called()
