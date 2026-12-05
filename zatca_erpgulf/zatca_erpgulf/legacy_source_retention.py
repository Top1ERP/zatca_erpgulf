"""Indexed destructive-operation holds for locally retained legacy sources.

References are negative retention evidence, never authority receipts. They contain
no XML, credentials or inferred acceptance. Writers already hold the saved source
locks and insert references in the same transaction as the root/page custody.
No repair, schema installation, transaction completion or transport occurs here.
"""

import hashlib
from uuid import uuid4

from .dispatch_record_codec import _identifier
from .dispatch_store import DispatchStoreError
from .saved_form_source import saved_form_name


TABLE_NAME = 'tabZATCA Legacy Source Reference'
TABLE = '`' + TABLE_NAME + '`'
KINDS = ('ROOT', 'PAGE')


def reference_key(kind, capture_id, doctype, name):
    identity = '\0'.join(('zatca-legacy-source-reference/v1', kind, capture_id, doctype, name))
    return hashlib.sha256(identity.encode('utf-8')).hexdigest()


def require_reference_storage(query):
    """Require bounded indexed lookups, rather than decrypting a site's history."""
    for table in (TABLE_NAME, 'tabZATCA Issuing Chain', 'tabZATCA Legacy History Page'):
        query('SELECT name FROM `' + table + '` LIMIT 0')
    engines = query('SELECT table_name,engine FROM information_schema.tables '
        'WHERE table_schema=DATABASE() AND table_name IN (%s,%s,%s)',
        (TABLE_NAME, 'tabZATCA Issuing Chain', 'tabZATCA Legacy History Page'))
    if len(engines) != 3 or any(row['engine'] != 'InnoDB' for row in engines):
        raise DispatchStoreError('legacy_retention_storage')
    indexes = query('SELECT column_name,non_unique,index_name,seq_in_index,sub_part '
        'FROM information_schema.statistics WHERE table_schema=DATABASE() AND table_name=%s', (TABLE_NAME,))
    for field in ('source_name', 'capture_id', 'reference_key'):
        if not any(row['column_name'] == field and row['seq_in_index'] == 1 and row['sub_part'] is None
                and (field != 'reference_key' or (row['non_unique'] == 0
                    and sum(other['index_name'] == row['index_name'] for other in indexes) == 1))
                for row in indexes):
            raise DispatchStoreError('legacy_retention_index')


def stage_references(query, *, capture_id, review_id, kind, sources, actor, occurred):
    """Append source locators only after the caller validates its captured input.

    The page's repeated boundary belongs to its original page; callers supply
    fresh positions only. Root and page references are deliberately distinct.
    A duplicate is an error: uncertain commits recover existing custody, without
    silently rebuilding this projection from current source fields.
    """
    _identifier(capture_id); _identifier(review_id)
    if kind not in KINDS or type(sources) is not tuple or not sources or len(sources) > 1024:
        raise DispatchStoreError('legacy_retention_input')
    checked = []
    for doctype, name in sources:
        if doctype not in ('Sales Invoice', 'POS Invoice'):
            raise DispatchStoreError('legacy_retention_source')
        saved_form_name(name)
        if (doctype, name) in checked:
            raise DispatchStoreError('legacy_retention_duplicate')
        checked.append((doctype, name))
    require_reference_storage(query)
    for doctype, name in checked:
        key = reference_key(kind, capture_id, doctype, name)
        record_id = str(uuid4())
        query('INSERT INTO ' + TABLE + ' (name,record_id,reference_key,capture_id,review_id,'
            'capture_kind,source_doctype,source_name,owner,modified_by,creation,modified,docstatus) '
            'VALUES (' + ','.join(('%s',) * 12) + ',0)',
            (record_id, record_id, key, capture_id, review_id, kind, doctype, name, actor, actor, occurred, occurred))
    return len(checked)


def require_source_not_retained(query, doctype, name):
    """Current locked negative evidence; no current phase/status/key is consulted.

    Missing pre-upgrade coverage or partial index loss is unresolved, including
    for a source whose mutable UUID/unit was erased. It requires a separate
    reviewed custody upgrade; a destructive hook never backfills old records.
    This reference is not an authorization to print, submit or reset a counter.
    """
    require_reference_storage(query)
    found = query('SELECT name FROM ' + TABLE + ' WHERE source_name=%s AND source_doctype=%s '
        'LIMIT 1 LOCK IN SHARE MODE NOWAIT', (name, doctype))
    if found:
        raise DispatchStoreError('legacy_retention_saved_source')
    for table, condition, kind in (
            ('tabZATCA Issuing Chain', "registration_kind='LEGACY_REVIEWED'", 'ROOT'),
            ('tabZATCA Legacy History Page', '1=1', 'PAGE')):
        # Both levels use locking reads: an older parent RR view must not hide a
        # committed capture/reference, nor turn a deleted reference into absence.
        missing = query('SELECT parent.name FROM `' + table + '` parent WHERE ' + condition +
            ' AND (parent.legacy_source_reference_count IS NULL OR parent.legacy_source_reference_count<=0 '
            'OR parent.legacy_source_reference_count != (SELECT COUNT(*) FROM ' + TABLE +
            ' refs WHERE refs.capture_id=parent.name AND refs.capture_kind=%s '
            'LOCK IN SHARE MODE NOWAIT)) LIMIT 1 LOCK IN SHARE MODE NOWAIT', (kind,))
        if missing:
            raise DispatchStoreError('legacy_retention_coverage_unconfirmed')
