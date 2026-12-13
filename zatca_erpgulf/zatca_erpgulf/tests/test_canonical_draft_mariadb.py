"""Real submit-hook validators through canonical worker generation, offline.

ERP submit/accounting are explicit SQL doubles. Application submit hooks,
savepoints, parent callbacks, durable commands, builders and custody are real.
This does not qualify installed ERP/File/GL or authority acceptance.
"""

import inspect
import os
from datetime import datetime
from contextvars import Context
from contextlib import contextmanager
from functools import wraps
from pathlib import Path
import traceback
from unittest.mock import Mock

import pytest

from zatca_erpgulf.zatca_erpgulf import (
    draft_submission, sign_invoice, pos_sign, submission_intent_worker, background_worker, native_transport,
)
from zatca_erpgulf.zatca_erpgulf.native_dispatch import read_retained_invoice
from zatca_erpgulf.zatca_erpgulf.tests.test_canonical_runtime_mariadb import (
    canonical, case, boundary, materials, connections, isolated_server, tables,
)
from zatca_erpgulf.zatca_erpgulf.tests.test_legacy_runtime_reuse_mariadb import collection_parent
from zatca_erpgulf.zatca_erpgulf.tests.test_native_owned_pipeline_mariadb import OwnedDatabase
from zatca_erpgulf.zatca_erpgulf.submission_intent import METHOD
from zatca_erpgulf.zatca_erpgulf.worker_transaction import WorkerTransactionError


pytestmark = pytest.mark.skipif(os.environ.get('ZATCA_RUN_ISOLATED_MARIADB') != '1',
    reason='Fixture-owned Unix SQL only')


@pytest.fixture
def draft(canonical, monkeypatch):
    c = canonical
    c.runtime.flags = {}
    c.company.custom_submit_or_not = 1
    c.database.value_cache = {}
    c.no_build = Mock(side_effect=AssertionError('Unused synthetic worker builder'))
    with c.connection.cursor() as cursor:
        cursor.execute('CREATE TABLE IF NOT EXISTS `fixture_canonical_draft_ledger` '
            '(source_name VARCHAR(140) PRIMARY KEY,value INT) ENGINE=InnoDB')
        cursor.execute('UPDATE `tab' + c.source.doctype + '` SET docstatus=0,custom_zatca_status=%s WHERE name=%s',
            ('Not Submitted', c.source.name))
    c.connection.commit()
    module = sign_invoice if c.source.doctype == 'Sales Invoice' else pos_sign
    c.metadata = Mock(wraps=module.prepare_invoice_generation)
    monkeypatch.setattr(module, 'prepare_invoice_generation', c.metadata)
    c.after_hook = lambda: None
    c.failures = []
    process = submission_intent_worker._process
    @wraps(process)
    def observed(*args, **options):
        try:
            return process(*args, **options)
        except Exception as error:
            c.failures.append(type(error).__name__ + ':' + str(getattr(error, 'code', '')) + ':'
                + ','.join(Path(frame.filename).name + ':' + str(frame.lineno)
                    for frame in traceback.extract_tb(error.__traceback__)))
            raise
    monkeypatch.setattr(submission_intent_worker, '_process', observed)
    get_doc = c.runtime.get_doc
    def saved(dt, name=None, **options):
        document = get_doc(dt, name, **options)
        if dt == c.source.doctype and name == c.source.name:
            document.reload = Mock(side_effect=lambda: vars(document).update(vars(get_doc(dt, name))))
            def submit():
                # The framework lifecycle/accounting seam is synthetic, while
                # the actual application on_submit entry and validators run.
                c.database.sql('UPDATE `tab' + dt + '` SET docstatus=1 WHERE name=%s', (name,))
                c.database.sql('INSERT INTO `fixture_canonical_draft_ledger` VALUES (%s,1)', (name,))
                document.docstatus = 1
                inspect.unwrap(module.zatca_background_on_submit)(document)
                c.after_hook()
                return document
            document.submit = Mock(side_effect=submit)
        return document
    monkeypatch.setattr(c.runtime, 'get_doc', saved)
    with collection_parent(c, monkeypatch):
        permission = c.runtime.has_permission
        c.runtime.has_permission = lambda dt, operation, *, doc, user, raise_exception=True: (
            dt == 'Customer' and operation == 'read'
            or permission(dt, operation, doc=doc, user=user, raise_exception=raise_exception))
        c.rows = lambda: c.database.sql('SELECT * FROM `tabZATCA Submission Intent` WHERE source_name=%s',
            (c.source.name,), as_dict=True)
        c.ledger = lambda: c.database.sql('SELECT * FROM `fixture_canonical_draft_ledger` WHERE source_name=%s',
            (c.source.name,), as_dict=True)
        c.submit = lambda operation: draft_submission.submit_draft(c.runtime.get_doc(c.source.doctype, c.source.name),
            runtime=c.runtime, translate=str, operation=operation)
        def collect(operation):
            if operation == 'manual':
                method = module.resubmit_invoices if c.source.doctype == 'Sales Invoice' else module.resubmit_invoices_pos
                return inspect.unwrap(method)([c.source.name])
            get_all = c.runtime.get_all
            monkeypatch.setattr(c.runtime, 'get_all', lambda dt, **options: (
                [{'name': c.source.name}] if dt == c.source.doctype else get_all(dt, **options)))
            monkeypatch.setattr(background_worker, 'frappe', c.runtime)
            monkeypatch.setattr(background_worker, 'now_datetime', lambda: datetime(2026, 11, 19, 10))
            callback = Mock(side_effect=AssertionError('No inline transport callback'))
            background_worker.run_pending_background_invoices(c.source.doctype, callback, commit_per_invoice=False)
            callback.assert_not_called()
        c.collect = collect
        c.worker = lambda identifier: submission_intent_worker.run_submission_intent(identifier,
            runtime=c.runtime, translate=str, build=lambda source: module._process_submitted_invoice(
                source, bypass_background_check=True))
        yield c


@pytest.mark.parametrize(('case', 'canonical'), [
    ((n, kind, 'Background', True), (financial, currency, major))
    for n in (0, 1) for kind in ('company', 'device', 'linked')
    for financial in ('invoice-template-15', 'item-template-mixed-rates')
    for currency in ('SAR', 'USD') for major in (15, 16)], indirect=True)
@pytest.mark.parametrize('operation', ['manual', 'scheduled'])
def test_actual_draft_hook_and_canonical_worker_preserve_commit_ownership(draft, operation):
    c = draft
    commits = c.database.commits
    c.collect(operation)
    assert c.runtime.get_doc(c.source.doctype, c.source.name).docstatus == 1
    assert len(c.ledger()) == 1 and c.rows()[0]['state'] == 'STAGED'
    assert c.head() == '0' and not c.requests and c.database.commits == commits
    c.metadata.assert_not_called()
    c.runtime.enqueue.assert_not_called()
    c.database.commit()
    ready = c.rows()[0]
    assert ready['state'] == 'READY' and c.runtime.enqueue.call_count == 1
    queued = c.runtime.enqueue.call_args
    assert queued.args == (METHOD,) and queued.kwargs['record_id'] == ready['record_id']
    assert set(queued.kwargs) == {'queue', 'timeout', 'is_async', 'now', 'enqueue_after_commit',
        'job_id', 'deduplicate', 'record_id'}
    c.metadata.assert_not_called()
    assert c.head() == '0' and not c.requests
    result = c.worker(ready['record_id'])
    assert result['status'] == 'COMPLETE' and result['operation_status'] == 'SUCCESS', result
    assert c.metadata.call_count == 1 and c.head() == '1' and len(c.requests) == 1
    retained = read_retained_invoice(c.source.doctype, c.source.name, runtime=c.runtime)
    assert retained.accepted and retained.original_xml == c.requests[0][2]
    c.source.save.assert_not_called()
    c.source.db_set.assert_not_called()


PRIMARY = [(n, kind, 'Background', True)
    for n in (0, 1) for kind in ('company', 'device', 'linked')]


@contextmanager
def fresh_worker_session(c):
    """Another physical session; fixture framework objects remain synthetic."""
    connection = c.connections()
    database, head, flags = c.database, c.head, c.runtime.flags
    current = OwnedDatabase(connection)
    def value(dt, filters, fieldname, *, cache=False):
        assert cache is False
        if dt == 'Company':
            assert set(filters) == {'name'} and fieldname == 'abbr'
            return current.sql('SELECT abbr FROM `tabCompany` WHERE name=%s LOCK IN SHARE MODE NOWAIT',
                (filters['name'],), as_dict=True)[0]['abbr']
        assert dt == 'File' and fieldname == 'file_url'
        rows = current.sql('SELECT name FROM `tabFile` WHERE attached_to_doctype=%s AND attached_to_name=%s '
            'AND file_name LIKE %s', (filters['attached_to_doctype'], filters['attached_to_name'],
            filters['file_name'][1]), as_dict=True)
        assert not rows
        return None
    current.get_value = value
    def exists(dt, name):
        assert dt in ('Company', c.source.doctype, 'File')
        return bool(current.sql('SELECT name FROM `tab' + dt + '` WHERE name=%s', (name,), as_dict=True))
    current.exists = exists
    try:
        c.database = c.runtime.local.db = current
        c.runtime.flags = {}
        c.head = lambda: current.sql('SELECT last_icv FROM `tabZATCA Issuing Chain` WHERE name=%s',
            (c.identifier,), as_dict=True)[0]['last_icv']
        yield
    finally:
        c.database = c.runtime.local.db = database
        c.head, c.runtime.flags = head, flags
        connection.rollback()
        connection.close()


@pytest.mark.parametrize('case', PRIMARY, indirect=True)
@pytest.mark.parametrize('operation', ['manual', 'scheduled'])
def test_real_draft_parent_rollback_releases_no_queue_or_native_original(draft, operation):
    c = draft
    commits = c.database.commits
    c.collect(operation)
    assert c.rows()[0]['state'] == 'STAGED' and c.ledger()
    c.database.rollback()
    assert not c.rows() and not c.ledger()
    assert c.runtime.get_doc(c.source.doctype, c.source.name).docstatus == 0
    assert c.head() == '0' and not c.requests and c.database.commits == commits
    c.metadata.assert_not_called()
    c.runtime.enqueue.assert_not_called()


@pytest.mark.parametrize('case', PRIMARY, indirect=True)
def test_late_erp_failure_after_real_submit_hook_rolls_back_its_command_and_ledger(draft):
    c = draft
    c.after_hook = Mock(side_effect=ValueError('SYNTHETIC LATE ERP VALIDATION'))
    commits = c.database.commits
    with pytest.raises(ValueError, match='SYNTHETIC LATE ERP'):
        c.submit('manual')
    assert not c.rows() and not c.ledger()
    assert c.runtime.get_doc(c.source.doctype, c.source.name).docstatus == 0
    assert c.head() == '0' and not c.requests and c.database.commits == commits
    c.metadata.assert_not_called()
    c.runtime.enqueue.assert_not_called()


@pytest.mark.parametrize('case', PRIMARY, indirect=True)
def test_committed_draft_survives_lost_parent_ack_before_queue_registration(draft, monkeypatch):
    c = draft
    c.collect('manual')
    identifier = c.rows()[0]['record_id']
    commit = c.connection.commit
    def lost():
        # Fail at the actual connection boundary: before_commit already ran,
        # while normal DB bookkeeping/after_commit cannot claim a known result.
        commit()
        raise RuntimeError('SYNTHETIC LOST PARENT ACK')
    monkeypatch.setattr(c.connection, 'commit', lost)
    with pytest.raises(RuntimeError, match='SYNTHETIC LOST PARENT ACK'):
        c.database.commit()
    c.metadata.assert_not_called()
    c.runtime.enqueue.assert_not_called()
    assert not c.requests
    with pytest.raises(WorkerTransactionError):
        c.worker(identifier)  # Do not reset the uncertain parent's state to enter.
    with fresh_worker_session(c):
        assert c.rows()[0]['state'] == 'READY' and c.ledger() and c.head() == '0'
        assert c.runtime.get_doc(c.source.doctype, c.source.name).docstatus == 1
        assert Context().run(c.worker, identifier)['status'] == 'COMPLETE', c.failures
        assert c.head() == '1' and len(c.requests) == 1 and c.metadata.call_count == 1
        original = read_retained_invoice(c.source.doctype, c.source.name, runtime=c.runtime)
        assert original.accepted and original.original_xml == c.requests[0][2]
    monkeypatch.setattr(c.connection, 'commit', commit)


@pytest.mark.parametrize('case', PRIMARY, indirect=True)
def test_competing_fresh_context_cannot_reclaim_a_running_canonical_draft_worker(draft, monkeypatch):
    c = draft
    c.collect('manual')
    c.database.commit()
    identifier = c.rows()[0]['record_id']
    exchange = native_transport._exchange
    observed = []
    def competing(*args, **options):
        before = dict(c.rows()[0])
        assert before['state'] == 'RUNNING' and before['fence_token']
        with fresh_worker_session(c):
            # Deterministic in-flight interleaving, not an installed queue or
            # OS-process claim: fresh ContextVars and another physical session
            # must decide solely from the already committed command/fence.
            result = Context().run(c.worker, identifier)
            assert result == {'status': 'RUNNING', 'intent_id': identifier}
            observed.append(result)
        assert c.rows()[0] == before and c.metadata.call_count == 1
        return exchange(*args, **options)
    monkeypatch.setattr(native_transport, '_exchange', competing)
    assert c.worker(identifier)['status'] == 'COMPLETE'
    assert len(observed) == 1 and len(c.requests) == 1 and c.head() == '1'
    assert c.worker(identifier) == {'status': 'COMPLETE', 'intent_id': identifier}
    assert len(c.requests) == 1 and c.metadata.call_count == 1


@pytest.mark.parametrize('case', PRIMARY, indirect=True)
def test_lost_http_response_keeps_the_canonical_original_and_does_not_restart_the_job(draft, monkeypatch):
    c = draft
    c.collect('manual')
    c.database.commit()
    identifier = c.rows()[0]['record_id']
    exchange = native_transport._exchange
    def lost(*args, **options):
        exchange(*args, **options)  # Intercepted invocation; reply is not retained.
        raise native_transport.NativeTransportError('native_transport_unconfirmed', invoked=True)
    monkeypatch.setattr(native_transport, '_exchange', lost)
    assert c.worker(identifier)['status'] == 'REVIEW'
    original = read_retained_invoice(c.source.doctype, c.source.name, runtime=c.runtime)
    assert original.state == 'OUTCOME_UNKNOWN' and not original.accepted
    assert original.original_xml == c.requests[0][2] and c.head() == '1'
    with fresh_worker_session(c):
        assert Context().run(c.worker, identifier) == {'status': 'REVIEW', 'intent_id': identifier}
    c.collect('manual')
    assert len(c.rows()) == 1 and c.rows()[0]['state'] == 'REVIEW'
    assert len(c.requests) == 1 and c.metadata.call_count == 1 and c.head() == '1'
    after = read_retained_invoice(c.source.doctype, c.source.name, runtime=c.runtime)
    assert after.original_xml == original.original_xml and after.invoice_uuid == original.invoice_uuid
    assert after.icv == original.icv and not after.accepted
