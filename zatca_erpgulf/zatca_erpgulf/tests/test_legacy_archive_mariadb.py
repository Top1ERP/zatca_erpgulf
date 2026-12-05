"""Actual capture retrieval before/after activation on fixture-owned Unix SQL.

These are synthetic signed invoices and framework metadata, not installed ERP,
fiscal publication, certificate trust, remote receipt or rollout acceptance.
"""

import hashlib
import inspect
import json
import os
from uuid import uuid4

import pytest

from zatca_erpgulf.zatca_erpgulf import legacy_archive as archive
from zatca_erpgulf.zatca_erpgulf.dispatch_record_codec import DispatchRecordCipher, DispatchRecordError
from zatca_erpgulf.zatca_erpgulf.worker_transaction import WorkerTransactionError
from zatca_erpgulf.zatca_erpgulf.tests.test_legacy_epoch_proof_mariadb import (
    continuity, boundary, materials, connections, isolated_server, tables,
)


pytestmark = pytest.mark.skipif(os.environ.get('ZATCA_RUN_ISOLATED_MARIADB') != '1',
    reason='Fixture-owned Unix SQL only')


def target(t, position=0):
    name = t.original_names[position]
    rows = t.database.sql('SELECT name,file_name FROM `tabFile` WHERE attached_to_doctype=%s '
        'AND attached_to_name=%s', (t.source.doctype, name), as_dict=True)
    assert len(rows) == 1
    return name, rows[0]['name'], t.path.with_name(rows[0]['file_name'])


def read(t, selection=None):
    name, file_id, _path = selection or target(t)
    return archive.read_captured_xml(t.review_id, t.source.doctype, name, file_id, runtime=t.runtime)


def snapshot(t):
    return {table: t.database.sql('SELECT * FROM `tab'+table+'` WHERE '+column+'=%s', (value,), as_dict=True)
        for table, column, value in [('ZATCA Issuing Chain', 'name', t.review_id),
            ('ZATCA ICV Counter', 'name', t.counter.name), ('ZATCA EGS Unit', 'name', t.review_id),
            (t.source.doctype, 'custom_zatca_issuing_unit', t.source.custom_zatca_issuing_unit),
            ('ZATCA Legacy History Page', 'review_id', t.review_id)]}


@pytest.mark.parametrize('continuity', [(kind, index, 3, source, mode)
    for kind, index in [('company', 0), ('device', 2), ('linked', 1)]
    for source in ('sales', 'pos') for mode in ('paused', 'owned')], indirect=True)
def test_retrieval_uses_capture_after_original_file_loss_without_current_signing_settings(continuity, monkeypatch):
    t = continuity; selection = target(t); expected = selection[2].read_bytes()
    selection[2].unlink()
    t.path.unlink()  # Root registration XML also comes from encrypted custody.
    t.runtime.conf.update(zatca_native_dispatch=0, zatca_native_only=0)
    t.change(t.b.company, 'custom_zatca_invoice_enabled', 0)
    t.change(t.b.company, 'custom_phase_1_or_2', 'Phase-1')
    # Archive READ requires neither owner WRITE nor current signing material.
    t.change(t.selected, 'custom_private_key', 'INVALID CURRENT KEY')
    t.runtime.has_permission = lambda dt, op, *, doc, user, raise_exception=True: op == 'read'
    before = snapshot(t); commits = t.database.commits
    artifact = read(t, selection)
    assert artifact.xml_bytes == expected and artifact.sha256 == hashlib.sha256(expected).hexdigest()
    assert snapshot(t) == before and t.database.commits == commits
    assert not selection[2].exists() and 'PRIVATE' not in repr(artifact)
    t.source.save.assert_not_called(); t.source.db_set.assert_not_called(); t.b.request.assert_not_called()
    monkeypatch.setattr(archive, 'frappe', t.runtime)
    response = inspect.unwrap(archive.download_captured_xml)(t.review_id, t.source.doctype, *selection[:2])
    assert response.get_data() == expected and response.headers['Content-Type'] == 'application/xml'
    assert 'no-store' in response.headers['Cache-Control']
    assert t.database.commits == commits


@pytest.mark.parametrize('continuity', [('company', 0, 65, 'sales', 'owned')], indirect=True)
def test_numeric_page_selection_excludes_repeated_boundary_and_preserves_every_selected_byte(continuity):
    t = continuity; commits = t.database.commits; pages = []
    for position in (0, 63, 64):
        selection = target(t, position); result = read(t, selection)
        assert result.xml_bytes == selection[2].read_bytes()
        pages.append(result.page_id)
    assert pages[0] == pages[1] and pages[2] != pages[1]
    assert t.database.commits == commits


@pytest.mark.parametrize('continuity', [('company', 0, 3, 'sales', 'owned')], indirect=True)
@pytest.mark.parametrize('denial', ['manager', 'chain', 'company', 'root-source', 'root-file',
    'target-source', 'target-file', 'page', 'sibling-source', 'sibling-file'])
def test_saved_permissions_precede_xml_decryption_and_hold_without_writes(continuity, monkeypatch, denial):
    t = continuity; selected = target(t); sibling = target(t, 1)
    forbidden = {'chain': ('ZATCA Issuing Chain', t.review_id), 'company': ('Company', t.source.company),
        'root-source': (t.source.doctype, t.source.name), 'root-file': ('File', t.file_doc.name),
        'target-source': (t.source.doctype, selected[0]), 'target-file': ('File', selected[1]),
        'sibling-source': (t.source.doctype, sibling[0]), 'sibling-file': ('File', sibling[1])}
    if denial == 'manager': t.runtime.get_roles = lambda actor: []
    def permitted(dt, op, *, doc, user, raise_exception=True):
        return op == 'read' and (dt, doc.name) != forbidden.get(denial) and not (
            denial == 'page' and dt == 'ZATCA Legacy History Page')
    t.runtime.has_permission = permitted
    opened = []; original = DispatchRecordCipher.open
    def opening(cipher, identifier, kind, header, body):
        opened.append(kind); return original(cipher, identifier, kind, header, body)
    monkeypatch.setattr(DispatchRecordCipher, 'open', opening)
    commits = t.database.commits; before = snapshot(t)
    with pytest.raises((archive.LegacyArchiveError, archive.ChainRegistrationError)):
        read(t, selected)
    assert 'legacy-history-page' not in opened
    if denial not in ('page', 'sibling-source', 'sibling-file'): assert 'chain-registration' not in opened
    assert t.database.commits == commits and snapshot(t) == before


@pytest.mark.parametrize('continuity', [('company', 0, 3, 'sales', 'owned')], indirect=True)
@pytest.mark.parametrize('fault', ['root-file-public', 'root-file-link', 'root-uuid', 'target-unit',
    'target-uuid', 'target-icv', 'target-company', 'target-file-public', 'target-file-link',
    'missing-root', 'missing-file', 'wrong-file'])
def test_changed_saved_resource_bindings_never_fall_back_to_file_contents(continuity, fault):
    t = continuity; selected = target(t)
    with t.connection.cursor() as cursor:
        if fault in ('missing-root', 'missing-file'):
            table, name = (t.source.doctype, t.source.name) if fault == 'missing-root' else ('File', selected[1])
            cursor.execute('DELETE FROM `tab'+table+'` WHERE name=%s', (name,))
        elif fault.startswith('root-file') or fault.startswith('target-file'):
            name = t.file_doc.name if fault.startswith('root') else selected[1]
            field, value = ('is_private', 0) if fault.endswith('public') else ('attached_to_name', 'OTHER')
            cursor.execute('UPDATE `tabFile` SET `'+field+'`=%s WHERE name=%s', (value, name))
        elif fault == 'wrong-file':
            file_id = 'EXTRA-' + str(uuid4())
            cursor.execute('INSERT INTO `tabFile` (name,attached_to_doctype,attached_to_name,is_private) '
                'VALUES (%s,%s,%s,1)', (file_id, t.source.doctype, selected[0]))
            selected = (selected[0], file_id, selected[2])
        else:
            field, value = {'root-uuid': ('custom_uuid', str(uuid4())),
                'target-unit': ('custom_zatca_issuing_unit', 'OTHER'), 'target-uuid': ('custom_uuid', str(uuid4())),
                'target-icv': ('custom_zatca_icv', '99'), 'target-company': ('company', t.b.linked.name)}[fault]
            cursor.execute('UPDATE `tab'+t.source.doctype+'` SET `'+field+'`=%s WHERE name=%s',
                (value, t.source.name if fault.startswith('root') else selected[0]))
    t.connection.commit(); commits = t.database.commits; before = snapshot(t)
    # Missing rows are a fixture getter IndexError; the public route sanitizes it.
    expected_error = IndexError if fault in ('missing-root', 'missing-file') else (
        archive.LegacyArchiveError, archive.ChainRegistrationError)
    with pytest.raises(expected_error):
        read(t, selected)
    assert t.database.commits == commits and snapshot(t) == before


@pytest.mark.parametrize('continuity', [('company', 0, 3, 'pos', 'owned')], indirect=True)
@pytest.mark.parametrize('fault', ['head-cipher', 'page-cipher', 'access-cipher', 'index', 'review-cipher'])
def test_corrupt_authenticated_capture_is_not_rebuilt_or_written(continuity, fault):
    t = continuity
    with t.connection.cursor() as cursor:
        if fault in ('head-cipher', 'review-cipher'):
            field = 'legacy_history_ciphertext' if fault == 'head-cipher' else 'registration_ciphertext'
            cursor.execute('UPDATE `tabZATCA Issuing Chain` SET `'+field+'`=%s WHERE name=%s', ('v1.PRIVATE', t.review_id))
        else:
            field, value = {'page-cipher': ('page_ciphertext', 'v1.PRIVATE'),
                'access-cipher': ('access_ciphertext', 'v1.PRIVATE'), 'index': ('through_icv', '999')}[fault]
            cursor.execute('UPDATE `tabZATCA Legacy History Page` SET `'+field+'`=%s WHERE review_id=%s', (value, t.review_id))
    t.connection.commit(); commits = t.database.commits; before = snapshot(t)
    # The internal store uses its own static crypto exception; public sanitizes.
    expected_error = archive.ChainRegistrationError if fault == 'index' else DispatchRecordError
    with pytest.raises(expected_error) as caught: read(t)
    assert 'PRIVATE' not in str(caught.value)
    assert t.database.commits == commits and snapshot(t) == before


@pytest.mark.parametrize('continuity', [('company', 0, 1, 'sales', 'paused')], indirect=True)
def test_superseded_review_remains_readable_without_becoming_a_current_issuer(continuity):
    t = continuity; expected = read(t).xml_bytes
    root = json.loads(snapshot(t)['ZATCA Issuing Chain'][0]['registration_header'])
    t.review(expected_xml_sha256=root['xml_sha256'], history_review_id=t.review_id,
        history_page_after='0', legacy_allocation_operation='resume')
    newer = t.review(expected_xml_sha256=root['xml_sha256'], reason='New retained review.', supersedes_review_id=t.review_id)
    assert newer.record_id != t.review_id
    commits = t.database.commits; before = snapshot(t)
    assert read(t).xml_bytes == expected and t.database.commits == commits and snapshot(t) == before
    assert not before['ZATCA Issuing Chain'][0]['active']


def test_archive_is_not_a_complete_audit_or_a_current_allocation_capability(continuity):
    t = continuity; expected = read(t).xml_bytes
    with t.connection.cursor() as cursor:
        cursor.execute('UPDATE `tabZATCA Issuing Chain` SET legacy_audit_header=NULL,legacy_audit_ciphertext=NULL WHERE name=%s',
            (t.review_id,))
        cursor.execute('UPDATE `tabZATCA ICV Counter` SET last_issued_icv=%s WHERE name=%s', ('999', t.counter.name))
        cursor.execute('UPDATE `tabZATCA EGS Unit` SET identity_ciphertext=%s WHERE name=%s', ('v1.PRIVATE', t.review_id))
    t.connection.commit(); commits = t.database.commits; before = snapshot(t)
    result = read(t)
    assert result.xml_bytes == expected and not hasattr(result, 'accepted')
    assert snapshot(t) == before and t.database.commits == commits


@pytest.mark.parametrize('continuity', [('company', 0, 1, 'pos', 'owned')], indirect=True)
def test_cancelled_source_is_inspectable_without_granting_a_fiscal_print_or_current_financial_match(continuity):
    t = continuity; expected = read(t).xml_bytes
    t.change(t.source, 'docstatus', 2)
    t.source.grand_total = '999999'
    t.source.custom_zatca_status = 'REPORTED'
    commits = t.database.commits; before = snapshot(t)
    result = read(t)
    assert result.xml_bytes == expected and not hasattr(result, 'accepted')
    assert not hasattr(result, 'publication') and snapshot(t) == before and t.database.commits == commits


@pytest.mark.parametrize('parent', ['write', 'callback'])
def test_foreign_pending_state_is_preserved_without_commit_or_rollback(continuity, parent):
    t = continuity; commits = t.database.commits
    if parent == 'write':
        t.database.sql('UPDATE `tabZATCA ICV Counter` SET last_issued_icv=%s WHERE name=%s', ('999', t.counter.name))
    else: t.database.before_commit._functions.append(lambda: None)
    with pytest.raises(WorkerTransactionError, match='parent_state'): read(t)
    assert t.database.commits == commits
    if parent == 'write':
        assert t.database.transaction_writes == 1
        assert t.database.sql('SELECT last_issued_icv FROM `tabZATCA ICV Counter` WHERE name=%s',
            (t.counter.name,), as_dict=True) == [{'last_issued_icv': '999'}]
    else: assert len(t.database.before_commit._functions) == 1
