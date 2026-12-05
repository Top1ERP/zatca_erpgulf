"""Actual capture writers and destructive hooks on private InnoDB only."""

import os
from types import SimpleNamespace
from unittest.mock import Mock
from uuid import uuid4

import pytest

from zatca_erpgulf.zatca_erpgulf import native_invoice_lifecycle as guard
from zatca_erpgulf.zatca_erpgulf import legacy_source_reference_restore as restore
from zatca_erpgulf.zatca_erpgulf.dispatch_record_codec import DispatchRecordCipher
from zatca_erpgulf.zatca_erpgulf.legacy_source_retention import TABLE
from zatca_erpgulf.zatca_erpgulf.tests.test_native_registration_mariadb import (
    legacy, boundary, materials, isolated_server, connections, tables,
)
from zatca_erpgulf.zatca_erpgulf.tests.test_legacy_history_capture_mariadb import capturing
from zatca_erpgulf.zatca_erpgulf.tests.test_native_owned_pipeline_mariadb import OwnedDatabase


pytestmark = pytest.mark.skipif(os.environ.get('ZATCA_RUN_ISOLATED_MARIADB') != '1',
    reason='Fixture-owned Unix-socket SQL only')
ACTIONS = ('before_cancel', 'on_trash', 'before_rename')
CASES = [(kind, index, '3', source) for kind, index in [('company', 0), ('device', 2), ('linked', 1)]
    for source in ('sales', 'pos')]


@pytest.fixture
def retained(capturing):
    t = capturing
    def metadata(dt):
        return SimpleNamespace(get_table_fields=lambda: [], has_field=lambda field: field in
            ('custom_zatca_native_chain', 'custom_zatca_issuing_unit'))
    t.runtime.get_meta = metadata
    with t.connection.cursor() as cursor:
        for table in ('tabZATCA Issuance', 'tabZATCA Submission Intent'):
            cursor.execute('CREATE INDEX IF NOT EXISTS lifecycle_source_name ON `' + table + '` (source_name)')
    t.connection.commit()
    def inspect(doctype=t.source.doctype, name=t.source.name, action='before_cancel', **kwargs):
        return guard.inspect_source_lifecycle(t.runtime.get_doc(doctype, name), runtime=t.runtime, method=action, **kwargs)
    def unissued(doctype='Sales Invoice', name=None):
        name = name or 'UNISSUED-' + str(uuid4())
        t.database.sql('INSERT INTO `tab' + doctype + '` (name,company,docstatus,custom_uuid) VALUES (%s,%s,1,%s)',
            (name, t.source.company, str(uuid4())))
        return doctype, name
    t.inspect = inspect; t.unissued = unissued
    return t


@pytest.mark.parametrize('legacy', CASES, indirect=True)
def test_root_is_retained_before_any_page_even_with_all_mutable_identity_outputs_erased(retained):
    t = retained
    row = t.database.sql('SELECT * FROM ' + TABLE + ' WHERE capture_id=%s', (t.review_id,), as_dict=True)
    assert len(row) == 1 and row[0]['capture_kind'] == 'ROOT'
    t.database.sql('UPDATE `tab' + t.source.doctype + '` SET custom_uuid=NULL,custom_zatca_icv=NULL,'
        'custom_zatca_issuing_unit=NULL WHERE name=%s', (t.source.name,))
    t.runtime.conf['zatca_native_dispatch'] = 0
    t.b.company.custom_phase_1_or_2 = 'Phase-1'
    before = (t.database.commits, t.database.transaction_writes)
    for action in ACTIONS:
        with pytest.raises(guard.NativeInvoiceLifecycleError) as caught: t.inspect(action=action)
        assert caught.value.code == 'legacy_retention_saved_source'
    assert (t.database.commits, t.database.transaction_writes) == before
    t.b.request.assert_not_called()


@pytest.mark.parametrize('legacy', CASES, indirect=True)
@pytest.mark.parametrize('position', [0, 1])
def test_all_cross_doctype_page_positions_are_retained_without_a_delivery_review_or_receipt(retained, position):
    t = retained; first = t.capture(); t.capture(first.history_page.next_after_icv)
    # Three fresh positions, not four: the second page repeats one boundary.
    refs = t.database.sql('SELECT * FROM ' + TABLE + ' WHERE review_id=%s AND capture_kind=%s',
        (t.review_id, 'PAGE'), as_dict=True)
    assert len(refs) == 3
    target = t.history_files[position]
    t.database.sql('UPDATE `tab' + target['doctype'] + '` SET custom_uuid=NULL,custom_zatca_icv=NULL,'
        'custom_zatca_issuing_unit=NULL WHERE name=%s', (target['source'],))
    for action in ACTIONS:
        with pytest.raises(guard.NativeInvoiceLifecycleError) as caught:
            t.inspect(target['doctype'], target['source'], action)
        assert caught.value.code == 'legacy_retention_saved_source'
    # Unrelated sources, including the same name in the other Source table,
    # retain ordinary ERP lifecycle behavior. UUID alone does not grant a hold.
    other = 'POS Invoice' if target['doctype'] == 'Sales Invoice' else 'Sales Invoice'
    t.inspect(*t.unissued(other, target['source']))
    t.b.request.assert_not_called()


def test_merge_protects_the_retained_target_without_mutating_the_unissued_source(retained):
    t = retained; doctype, name = t.unissued(t.source.doctype)
    with pytest.raises(guard.NativeInvoiceLifecycleError) as caught:
        t.inspect(doctype, name, 'before_rename', old=name, new=t.source.name, merge=True)
    assert caught.value.code == 'legacy_retention_saved_source'


@pytest.mark.parametrize('fault', ['old-root', 'old-page', 'missing-root-reference', 'missing-one-page-reference'])
def test_unindexed_or_partial_capture_coverage_never_becomes_zero_history(retained, fault):
    t = retained; first = t.capture(); t.capture(first.history_page.next_after_icv)
    doctype, name = t.unissued()
    before = t.database.commits
    try:
        if fault == 'old-root':
            t.database.sql('UPDATE `tabZATCA Issuing Chain` SET legacy_source_reference_count=NULL WHERE name=%s', (t.review_id,))
        elif fault == 'old-page':
            t.database.sql('UPDATE `tabZATCA Legacy History Page` SET legacy_source_reference_count=0 WHERE review_id=%s', (t.review_id,))
        else:
            kind = 'ROOT' if fault == 'missing-root-reference' else 'PAGE'
            t.database.sql('DELETE FROM ' + TABLE + ' WHERE review_id=%s AND capture_kind=%s LIMIT 1', (t.review_id, kind))
        with pytest.raises(guard.NativeInvoiceLifecycleError) as caught: t.inspect(doctype, name)
        assert caught.value.code == 'legacy_retention_coverage_unconfirmed'
        assert t.database.commits == before
    finally: t.database.rollback()


def test_failed_capture_head_compare_rolls_back_references_with_the_entire_new_page(retained, monkeypatch):
    t = retained
    sql = t.database.sql
    def failed(statement, values=(), **kwargs):
        result = sql(statement, values, **kwargs)
        return [{'changed': 0}] if statement == 'SELECT ROW_COUNT() AS changed' else result
    monkeypatch.setattr(t.database, 'sql', failed)
    with pytest.raises(Exception): t.capture()
    assert not t.pages()
    refs = sql('SELECT capture_kind FROM ' + TABLE + ' WHERE review_id=%s', (t.review_id,), as_dict=True)
    assert refs == [{'capture_kind': 'ROOT'}]
    assert t.database.commits == 1


def test_committed_page_membership_is_seen_behind_a_parent_repeatable_read_view(retained):
    t = retained; target = t.history_files[0]
    t.database.sql('SELECT COUNT(*) FROM ' + TABLE)
    other_database = OwnedDatabase(t.connections())
    t.runtime.local.db = other_database
    try: t.capture()
    finally: t.runtime.local.db = t.database
    with pytest.raises(guard.NativeInvoiceLifecycleError) as caught:
        t.inspect(target['doctype'], target['source'])
    assert caught.value.code == 'legacy_retention_saved_source'


def test_negative_retention_lookup_keeps_the_source_lock_until_the_parent_finishes(retained):
    t = retained; doctype, name = t.unissued()
    t.connection.commit()
    callbacks = {key: tuple(getattr(t.database, key)._functions) for key in ('after_commit', 'after_rollback')}
    commits = t.database.commits
    t.inspect(doctype, name)
    other = t.connections()
    try:
        with other.cursor() as cursor:
            with pytest.raises(Exception):
                cursor.execute('SELECT name FROM `tab' + doctype + '` WHERE name=%s FOR UPDATE NOWAIT', (name,))
    finally: other.rollback()
    assert {key: tuple(getattr(t.database, key)._functions) for key in callbacks} == callbacks
    assert t.database.commits == commits


def test_missing_index_holds_before_any_unbounded_source_scan(retained):
    t = retained; doctype, name = t.unissued(); t.connection.commit()
    with t.connection.cursor() as cursor: cursor.execute('DROP INDEX source_name ON ' + TABLE)
    try:
        with pytest.raises(guard.NativeInvoiceLifecycleError) as caught: t.inspect(doctype, name)
        assert caught.value.code == 'legacy_retention_index'
    finally:
        t.database.rollback()
        with t.connection.cursor() as cursor: cursor.execute('CREATE INDEX source_name ON ' + TABLE + ' (source_name)')


@pytest.mark.parametrize('kind', ['root-before-pages', 'root', 'first-page', 'last-page'])
def test_explicit_restoration_recovers_only_the_index_from_retained_custody_and_replays_without_writes(retained, kind):
    t = retained
    pages = []
    if kind != 'root-before-pages':
        first = t.capture(); t.capture(first.history_page.next_after_icv); pages = t.pages()
    page_id = pages[0 if kind == 'first-page' else -1]['name'] if 'page' in kind and kind != 'root-before-pages' else None
    identifier = page_id or t.review_id
    table = 'tabZATCA Legacy History Page' if page_id else 'tabZATCA Issuing Chain'
    original = t.database.sql('SELECT * FROM `' + table + '` WHERE name=%s', (identifier,), as_dict=True)[0]
    t.database.sql('DELETE FROM ' + TABLE + ' WHERE capture_id=%s', (identifier,))
    t.database.sql('UPDATE `' + table + '` SET legacy_source_reference_count=NULL WHERE name=%s', (identifier,))
    t.database.commit()
    t.runtime.conf['zatca_native_dispatch'] = 0
    t.change(t.selected, 'custom_private_key', 'CURRENT KEY MUST NOT BE READ')
    t.path.unlink()  # The File record/ACL survives; captured XML is the source.
    t.runtime.get_site_path = Mock(side_effect=AssertionError('No current disk XML'))
    result = restore.restore_captured_references(t.review_id, page_id, runtime=t.runtime)
    assert result['status'] == 'REFERENCES_VERIFIED' and result['accepted'] is False and not result['reused']
    assert result['source_count'] == (2 if kind == 'first-page' else 1)
    after = t.database.sql('SELECT * FROM `' + table + '` WHERE name=%s', (identifier,), as_dict=True)[0]
    assert after == original  # Only the derived missing count was restored.
    t.database.rollback()
    writes, commits = t.database.transaction_writes, t.database.commits
    again = restore.restore_captured_references(t.review_id, page_id, runtime=t.runtime)
    assert again['reused'] and again['source_count'] == result['source_count']
    assert t.database.transaction_writes == writes and t.database.commits == commits
    t.inspect(*t.unissued())
    t.b.request.assert_not_called(); t.runtime.get_site_path.assert_not_called()


@pytest.mark.parametrize('denial', ['manager', 'root-write', 'page-source-write', 'page-file-read'])
def test_restoration_permissions_precede_index_writes_and_page_xml_opening_respects_saved_acl(retained, monkeypatch, denial):
    t = retained; t.capture(); page_id = t.pages()[0]['name']; kinds = []
    target = t.history_files[0]
    original_open = DispatchRecordCipher.open
    def opening(cipher, identifier, kind, header, body):
        kinds.append(kind); return original_open(cipher, identifier, kind, header, body)
    monkeypatch.setattr(DispatchRecordCipher, 'open', opening)
    if denial == 'manager': t.runtime.get_roles = lambda actor: []
    else:
        name, operation = ((t.source.name, 'write') if denial == 'root-write' else
            (target['source'], 'write') if denial == 'page-source-write' else (target['file'], 'read'))
        t.runtime.has_permission = lambda dt, op, *, doc, user, raise_exception=True: (doc.name, op) != (name, operation)
    before = t.database.commits
    code = ('legacy_archive_manager_required' if denial == 'manager' else
        'registration_capture_read_permission' if denial == 'page-file-read' else 'registration_source_permission')
    with pytest.raises(Exception) as caught: restore.restore_captured_references(t.review_id, page_id, runtime=t.runtime)
    assert caught.value.code == code
    assert t.database.commits == before
    if denial != 'page-source-write': assert 'legacy-history-page' not in kinds
    t.b.request.assert_not_called()


def test_a_misbound_existing_reference_is_not_replaced_or_deleted_by_restoration(retained):
    t = retained
    t.database.sql('UPDATE ' + TABLE + ' SET source_name=%s WHERE capture_id=%s', ('WRONG-SOURCE', t.review_id))
    t.database.commit()
    try:
        with pytest.raises(Exception, match='legacy_retention_restore_reference'):
            restore.restore_captured_references(t.review_id, runtime=t.runtime)
        assert t.database.sql('SELECT source_name FROM ' + TABLE + ' WHERE capture_id=%s',
            (t.review_id,), as_dict=True) == [{'source_name': 'WRONG-SOURCE'}]
    finally:
        t.database.rollback()
        with t.connection.cursor() as cursor:
            cursor.execute('UPDATE ' + TABLE + ' SET source_name=%s WHERE capture_id=%s', (t.source.name, t.review_id))
        t.connection.commit()


def test_lost_restoration_commit_acknowledgment_reuses_exact_saved_reference_ids(retained, monkeypatch):
    t = retained
    t.database.sql('DELETE FROM ' + TABLE + ' WHERE capture_id=%s', (t.review_id,))
    t.database.sql('UPDATE `tabZATCA Issuing Chain` SET legacy_source_reference_count=NULL WHERE name=%s', (t.review_id,))
    t.database.commit(); commit = t.database.commit
    def lost(): commit(); raise RuntimeError('PRIVATE ACK')
    monkeypatch.setattr(t.database, 'commit', lost)
    with pytest.raises(Exception): restore.restore_captured_references(t.review_id, runtime=t.runtime)
    monkeypatch.setattr(t.database, 'commit', commit)
    existing = t.database.sql('SELECT * FROM ' + TABLE + ' WHERE capture_id=%s', (t.review_id,), as_dict=True)
    t.database.rollback()
    result = restore.restore_captured_references(t.review_id, runtime=t.runtime)
    assert result['reused']
    assert t.database.sql('SELECT * FROM ' + TABLE + ' WHERE capture_id=%s', (t.review_id,), as_dict=True) == existing


def test_saved_page_outside_the_selected_review_is_never_indexed(retained):
    t = retained; t.capture()
    before = t.database.commits
    with pytest.raises(Exception, match='page_unreachable'):
        restore.restore_captured_references(t.review_id, str(uuid4()), runtime=t.runtime)
    assert t.database.commits == before


def test_failed_restoration_compare_rolls_back_new_references_without_changing_custody(retained, monkeypatch):
    t = retained
    t.database.sql('DELETE FROM ' + TABLE + ' WHERE capture_id=%s', (t.review_id,))
    t.database.sql('UPDATE `tabZATCA Issuing Chain` SET legacy_source_reference_count=NULL WHERE name=%s', (t.review_id,))
    t.database.commit(); sql = t.database.sql
    def failed(statement, values=(), **kwargs):
        result = sql(statement, values, **kwargs)
        return [{'changed': 0}] if statement == 'SELECT ROW_COUNT() AS changed' else result
    monkeypatch.setattr(t.database, 'sql', failed)
    with pytest.raises(Exception, match='legacy_retention_restore_compare'):
        restore.restore_captured_references(t.review_id, runtime=t.runtime)
    assert not sql('SELECT name FROM ' + TABLE + ' WHERE capture_id=%s', (t.review_id,), as_dict=True)
    assert sql('SELECT legacy_source_reference_count AS count FROM `tabZATCA Issuing Chain` WHERE name=%s',
        (t.review_id,), as_dict=True) == [{'count': None}]
