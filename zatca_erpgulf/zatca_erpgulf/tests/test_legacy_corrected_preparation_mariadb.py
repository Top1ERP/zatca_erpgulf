"""Saved approval/parent commit/fixed worker on actual private legacy custody.

Synthetic ERP/CA data and denied/intercepted HTTP only; no installed Company or
authority operation. The production signer, journal and correction engine run.
"""

import json
import os
from unittest.mock import Mock

import pytest

from zatca_erpgulf.zatca_erpgulf import legacy_corrected_preparation as command, submission_intent_worker as worker
from zatca_erpgulf.zatca_erpgulf.native_dispatch import read_retained_invoice
from zatca_erpgulf.zatca_erpgulf.tests.test_legacy_correction_mariadb import (
    correctable, ready, boundary, materials, connections, isolated_server, tables,
    chain, state, build_integrity_checked_sample,
)
from zatca_erpgulf.zatca_erpgulf.tests.test_submission_intent_mariadb import Callbacks
from zatca_erpgulf.zatca_erpgulf.tests.test_native_publication_mariadb import NativeSource
from zatca_erpgulf.zatca_erpgulf.worker_transaction import CALLBACKS
from zatca_erpgulf.zatca_erpgulf.submission_intent_reconciliation import reconcile_saved_result
from zatca_erpgulf.zatca_erpgulf.submission_intent_retirement import retire_unissued_intent


pytestmark = pytest.mark.skipif(os.environ.get('ZATCA_RUN_ISOLATED_MARIADB') != '1', reason='Private Unix SQL only')


@pytest.fixture
def queued(correctable, monkeypatch):
    t = correctable; t.runtime.flags = {}; t.runtime.enqueue = Mock()
    saved_doc = t.runtime.get_doc
    def native_source(dt, name, **options):
        document = saved_doc(dt, name, **options)
        return NativeSource(**vars(document)) if dt in ('Sales Invoice', 'POS Invoice') else document
    monkeypatch.setattr(t.runtime, 'get_doc', native_source)
    for event in CALLBACKS: setattr(t.database, event, Callbacks())
    t.original_commit = t.database.commit; t.original_rollback = t.database.rollback
    def commit():
        t.database.before_rollback.reset(); t.database.after_rollback.reset()
        t.database.before_commit.run(); t.original_commit(); t.database.after_commit.run()
    def rollback():
        t.database.before_rollback.run(); t.original_rollback(); t.database.after_rollback.run()
        t.database.before_commit.reset(); t.database.after_commit.reset()
    monkeypatch.setattr(t.database, 'commit', commit); monkeypatch.setattr(t.database, 'rollback', rollback)
    with t.connection.cursor() as cursor:
        # Frappe creates these declared search indexes on installation. This
        # minimal JSON-to-SQL fixture otherwise models unique columns only.
        for table in ('ZATCA Issuance', 'ZATCA Submission Intent'):
            cursor.execute('CREATE INDEX IF NOT EXISTS source_history ON `tab'+table+'` (source_name)')
        cursor.execute('CREATE TABLE IF NOT EXISTS `tabUser` (name VARCHAR(140) PRIMARY KEY,enabled INT) ENGINE=InnoDB')
        cursor.execute('INSERT INTO `tabUser` VALUES (%s,1) ON DUPLICATE KEY UPDATE enabled=1', (t.runtime.session.user,))
    t.original_commit()
    def register():
        return command.register_legacy_corrected_preparation(t.legacy_delivery, t.rejected['attempt_id'],
            t.rejected['fence_token'], runtime=t.runtime, translate=str)
    t.register = register
    t.execute = lambda identifier, build=None: worker.run_submission_intent(identifier, runtime=t.runtime, translate=str,
        build=build or (lambda source:build_integrity_checked_sample(t, source)))
    yield t
    t.original_rollback()
    for event in CALLBACKS: getattr(t.database, event).reset()
    with t.connection.cursor() as cursor:
        cursor.execute('DELETE FROM `tabZATCA Submission Intent` WHERE source_doctype=%s AND source_name=%s',
            (t.source.doctype, t.selection[0]))
    t.connection.commit()


def row(t, identifier):
    return t.database.sql('SELECT * FROM `tabZATCA Submission Intent` WHERE name=%s', (identifier,), as_dict=True)[0]


@pytest.mark.parametrize('ready', [(kind, index, source, False) for kind, index in
    [('company', 0), ('device', 2), ('linked', 1)] for source in ('sales', 'pos')], indirect=True)
def test_parent_commit_then_fixed_worker_prepares_one_linked_original_and_never_sends(queued):
    t = queued; before = state(t); commits = t.database.commits; calls = len(t.exchanges)
    try:
        result = t.register()
    except Exception as error:
        pytest.fail(getattr(error, 'code', type(error).__name__), pytrace=False)
    assert result['status'] == 'DEFERRED' and not result['accepted']
    saved = row(t, result['request_id']); header = json.loads(saved['intent_header'])
    assert saved['state'] == 'STAGED' and header['request_kind'] == command.KIND
    assert header['expected_issuance_id'] is None and header['legacy_delivery_review_id'] == t.legacy_delivery
    assert t.database.commits == commits and state(t) == before
    t.runtime.enqueue.assert_not_called()
    assert t.register()['request_id'] == result['request_id']
    t.database.commit()
    assert row(t, result['request_id'])['state'] == 'READY'
    assert t.runtime.enqueue.call_count == 1 and t.runtime.enqueue.call_args.kwargs['record_id'] == result['request_id']
    builder = Mock(side_effect=lambda source:build_integrity_checked_sample(t, source))
    executed = t.execute(result['request_id'], builder)
    assert executed['status'] == 'COMPLETE' and executed['operation_status'] == 'PREPARED'
    builder.assert_called_once()
    assert row(t, result['request_id'])['active_key'] is None
    current = read_retained_invoice(t.source.doctype, t.selection[0], runtime=t.runtime, require_current_source=True)
    assert current.icv == '4' and current.state == 'PREPARED' and not current.accepted
    assert t.inspect()['linked_correction_present'] is True
    assert chain(t)['last_icv'] == '4' and len(t.exchanges) == calls
    again = Mock(side_effect=AssertionError('No regeneration'))
    assert t.execute(result['request_id'], again)['status'] == 'COMPLETE'
    again.assert_not_called()


def test_rollback_removes_only_the_local_approval_and_never_queues(queued):
    t = queued; before = state(t); result = t.register(); callback = t.database.after_commit._functions[0]
    t.database.rollback(); callback()
    assert not t.database.sql('SELECT name FROM `tabZATCA Submission Intent` WHERE name=%s', (result['request_id'],), as_dict=True)
    assert state(t) == before
    t.runtime.enqueue.assert_not_called()


def test_saved_ready_request_coalesces_without_rewriting_original_actor_or_header(queued):
    t = queued; first = t.register(); t.database.commit(); before = row(t, first['request_id'])
    second = t.register()
    assert second['reused'] and second['request_id'] == first['request_id']
    t.database.commit()
    assert row(t, first['request_id']) == before and chain(t)['last_icv'] == '3'


@pytest.mark.parametrize('fault', ['fiscal', 'phase', 'manager'])
def test_parent_before_commit_revalidates_current_source_policy_and_permissions(queued, fault):
    t = queued; result = t.register(); before = state(t); commits = t.database.commits
    if fault == 'fiscal': t.prototypes[t.source.doctype, t.selection[0]].posting_time = '15:16:17'
    elif fault == 'phase': t.change(t.b.company, 'custom_phase_1_or_2', 'Phase-1')
    else: t.runtime.get_roles = lambda actor: []
    with pytest.raises(Exception): t.database.commit()
    assert t.database.commits == commits and state(t) == before
    assert row(t, result['request_id'])['state'] == 'STAGED'
    t.runtime.enqueue.assert_not_called()
    t.database.rollback()


@pytest.mark.parametrize('fault', ['fiscal', 'phase', 'manager', 'source-write', 'owner-write', 'disabled-actor'])
def test_worker_uses_current_approved_actor_and_fiscal_data_without_silent_regeneration(queued, fault):
    t = queued; result = t.register(); t.database.commit(); before = state(t); calls = len(t.exchanges)
    if fault == 'fiscal': t.prototypes[t.source.doctype, t.selection[0]].posting_time = '15:16:17'
    elif fault == 'phase': t.change(t.b.company, 'custom_phase_1_or_2', 'Phase-1')
    elif fault == 'manager': t.runtime.get_roles = lambda actor: []
    elif fault == 'disabled-actor':
        with t.connection.cursor() as cursor:
            cursor.execute('UPDATE `tabUser` SET enabled=0 WHERE name=%s', (t.runtime.session.user,))
        t.connection.commit()
    else:
        denied = (t.source.doctype, t.selection[0]) if fault == 'source-write' else (t.selected.doctype, t.selected.name)
        t.runtime.has_permission = lambda dt, op, *, doc, user, raise_exception=True: not (op == 'write' and (dt, doc.name) == denied)
    builder = Mock(side_effect=AssertionError('No signing'))
    assert t.execute(result['request_id'], builder)['status'] == 'REVIEW'
    assert state(t) == before and len(t.exchanges) == calls
    builder.assert_not_called()


def test_unknown_worker_completion_requires_explicit_saved_link_reconciliation_without_replay(queued, monkeypatch):
    t = queued; result = t.register(); t.database.commit(); calls = len(t.exchanges)
    with monkeypatch.context() as patch:
        patch.setattr(worker, '_finish', Mock(side_effect=RuntimeError('PRIVATE FINISH LOST')))
        with pytest.raises(RuntimeError): t.execute(result['request_id'])
    saved = row(t, result['request_id']); assert saved['state'] == 'RUNNING' and chain(t)['last_icv'] == '4'
    no_build = Mock(side_effect=AssertionError('No retry'))
    assert t.execute(result['request_id'], no_build)['status'] == 'RUNNING'
    no_build.assert_not_called()
    complete = reconcile_saved_result(result['request_id'], 'RUNNING', saved['fence_token'], runtime=t.runtime)
    assert complete['status'] == 'COMPLETE' and not complete['accepted']
    assert row(t, result['request_id'])['active_key'] is None
    assert chain(t)['last_icv'] == '4' and len(t.exchanges) == calls


def test_generic_expected_none_cannot_complete_this_origin_after_its_legacy_link_is_missing(queued, monkeypatch):
    t = queued; result = t.register(); t.database.commit()
    with monkeypatch.context() as patch:
        patch.setattr(worker, '_finish', Mock(side_effect=RuntimeError('PRIVATE FINISH LOST')))
        with pytest.raises(RuntimeError): t.execute(result['request_id'])
    saved = row(t, result['request_id'])
    with t.connection.cursor() as cursor:
        cursor.execute('DELETE FROM `tabZATCA Legacy Correction` WHERE delivery_review=%s', (t.legacy_delivery,))
    t.connection.commit()
    current = read_retained_invoice(t.source.doctype, t.selection[0], runtime=t.runtime)
    assert current.state == 'PREPARED'  # The generic native reader alone succeeds.
    with pytest.raises(Exception):
        reconcile_saved_result(result['request_id'], 'RUNNING', saved['fence_token'], runtime=t.runtime)
    assert row(t, result['request_id'])['state'] == 'RUNNING' and chain(t)['last_icv'] == '4'


@pytest.mark.parametrize('change', ['rollout-disabled', 'phase-one', 'invalid-signing-key'])
def test_saved_result_reconciliation_does_not_need_current_generation_policy_or_key(queued, monkeypatch, change):
    t = queued; result = t.register(); t.database.commit()
    with monkeypatch.context() as patch:
        patch.setattr(worker, '_finish', Mock(side_effect=RuntimeError('PRIVATE FINISH LOST')))
        with pytest.raises(RuntimeError): t.execute(result['request_id'])
    saved = row(t, result['request_id'])
    if change == 'rollout-disabled': t.runtime.conf['zatca_native_dispatch'] = 0
    elif change == 'phase-one': t.change(t.b.company, 'custom_phase_1_or_2', 'Phase-1')
    else: t.change(t.selected, 'custom_private_key', 'INVALID-MUST-NOT-BE-PARSED')
    before = state(t); calls = len(t.exchanges)
    complete = reconcile_saved_result(result['request_id'], 'RUNNING', saved['fence_token'], runtime=t.runtime)
    assert complete['status'] == 'COMPLETE' and not complete['accepted']
    assert state(t) == before and len(t.exchanges) == calls


def test_existing_unissued_command_must_be_retired_before_a_different_origin_approval(queued):
    from zatca_erpgulf.zatca_erpgulf.collection_intent import register_native_collection
    t = queued; source = t.runtime.get_doc(t.source.doctype, t.selection[0])
    older = register_native_collection(source, runtime=t.runtime, translate=str, intent='manual')
    t.database.commit(); before = state(t)
    with pytest.raises(command.LegacyCorrectedPreparationError) as caught: t.register()
    assert caught.value.code == 'legacy_correction_request_open_work' and state(t) == before
    retired = retire_unissued_intent(older['request_id'], 'READY', None, runtime=t.runtime)
    assert retired['status'] == 'RETIRED' and state(t) == before
    newer = t.register(); t.database.commit()
    assert t.execute(newer['request_id'])['status'] == 'COMPLETE' and chain(t)['last_icv'] == '4'


def test_failed_unissued_worker_can_be_retired_before_reapproval_with_changed_source(queued):
    t = queued; older = t.register(); t.database.commit()
    source = t.prototypes[t.source.doctype, t.selection[0]]; source.posting_time = '15:16:17'
    assert t.execute(older['request_id'])['status'] == 'REVIEW'
    with pytest.raises(command.LegacyCorrectedPreparationError): t.register()
    assert retire_unissued_intent(older['request_id'], 'REVIEW', row(t, older['request_id'])['fence_token'], runtime=t.runtime)['status'] == 'RETIRED'
    newer = t.register(); t.database.commit()
    assert t.execute(newer['request_id'])['status'] == 'COMPLETE' and chain(t)['last_icv'] == '4'
