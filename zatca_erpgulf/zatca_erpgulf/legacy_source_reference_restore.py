"""Explicit bounded recovery of an index from authenticated captured custody.

No XML, source, status, old header, counter or receipt is repaired. An unknown
existing reference is held, never replaced. Current Source WRITE and saved
Source/File/page READ protect every selected captured source. Generation flags,
current signing keys and the active certificate do not govern historical reads.
"""

import hashlib

import frappe
from frappe import _

from .dispatch_record_codec import _identifier
from .dispatch_store import DispatchStoreError
from .legacy_archive import locate_captured_review, open_captured_review
from .legacy_source_retention import TABLE, require_reference_storage, stage_references, reference_key
from .native_registration import _saved, _readable
from .operation_messages import mute_operation_messages
from .worker_transaction import owned_worker_transaction


MAX_INDEX_WALK_PAGES = 4096
REVIEW = 'The captured source references could not be restored. Review the saved custody and current invoice and attachment permissions. No invoice, XML, counter or submission outcome was changed.'
RESTORED = 'Captured source references are verified for the selected root or page. This only protects saved history; it does not confirm ZATCA acceptance. No invoice, XML or counter was changed and nothing was sent.'


def _selected_page(capture, page_id):
    """Authenticate reachability from the retained head before opening its XML."""
    if capture.head is None:
        raise DispatchStoreError('legacy_retention_restore_no_head')
    identifier, expected = capture.head['last_page'], capture.head['last_page_sha256']
    number, through = capture.head['page_number'], capture.head['through_icv']
    for _step in range(MAX_INDEX_WALK_PAGES):
        _saved(capture.runtime, 'ZATCA Legacy History Page', identifier, capture.owner.actor)
        row = capture.row('name', identifier)
        if (row is None or hashlib.sha256(row[1]).hexdigest() != expected
                or row[0]['page_number'] != number or row[0]['through_icv'] != through):
            raise DispatchStoreError('legacy_retention_restore_page_binding')
        if identifier == page_id:
            return capture.opened(identifier)[1]
        identifier, expected = row[0]['previous_page'], row[0]['previous_sha256']
        number, through = number - 1, row[0]['after_icv']
        if identifier is None:
            break
    raise DispatchStoreError('legacy_retention_restore_page_unreachable')


def _restore(query, *, capture_id, review_id, kind, sources, actor, occurred):
    if not sources or len(sources) > 1024:
        raise DispatchStoreError('legacy_retention_restore_sources')
    require_reference_storage(query)
    table = 'tabZATCA Issuing Chain' if kind == 'ROOT' else 'tabZATCA Legacy History Page'
    parents = query('SELECT legacy_source_reference_count AS count FROM `' + table + '` '
        'WHERE name=%s FOR UPDATE NOWAIT', (capture_id,))
    if len(parents) != 1:
        raise DispatchStoreError('legacy_retention_restore_parent')
    before = parents[0]['count']
    if before is not None and (type(before) is not int or before not in (0, len(sources))):
        raise DispatchStoreError('legacy_retention_restore_count')
    rows = query('SELECT name,record_id,reference_key,capture_kind,review_id,source_doctype,source_name '
        'FROM ' + TABLE + ' WHERE capture_id=%s LIMIT 1025 FOR UPDATE NOWAIT', (capture_id,))
    if len(rows) > len(sources) or len(sources) != len(set(sources)):
        raise DispatchStoreError('legacy_retention_restore_reference')
    found = set()
    for row in rows:
        identity = row['source_doctype'], row['source_name']
        _identifier(row['record_id'])
        if (row['name'] != row['record_id'] or identity not in sources or identity in found
                or row['capture_kind'] != kind or row['review_id'] != review_id
                or row['reference_key'] != reference_key(kind, capture_id, *identity)):
            raise DispatchStoreError('legacy_retention_restore_reference')
        found.add(identity)
    missing = tuple(source for source in sources if source not in found)
    if missing:
        stage_references(query, capture_id=capture_id, review_id=review_id, kind=kind,
            sources=missing, actor=actor, occurred=occurred)
    if before != len(sources):
        query('UPDATE `' + table + '` SET legacy_source_reference_count=%s '
            'WHERE name=%s AND legacy_source_reference_count <=> %s', (len(sources), capture_id, before))
        if query('SELECT ROW_COUNT() AS changed') != [{'changed': 1}]:
            raise DispatchStoreError('legacy_retention_restore_compare')
    return bool(missing or before != len(sources))


def restore_captured_references(review_id, page_id=None, *, runtime):
    """One explicitly selected root/page; no site discovery or automatic repair."""
    _identifier(review_id)
    if page_id is not None:
        _identifier(page_id)
    with owned_worker_transaction(runtime) as owner:
        repository, chain, locator, root = locate_captured_review(review_id, runtime=runtime, owner=owner)
        _readable(runtime, root, owner.actor, write=True)
        _header, capture = open_captured_review(repository, chain, locator, runtime=runtime, owner=owner)
        if page_id is None:
            kind, identifier, sources = 'ROOT', review_id, ((root.doctype, root.name),)
        else:
            contents = _selected_page(capture, page_id)
            sources = tuple((record['source']['doctype'], record['source']['name'])
                for record in contents.records if not record['boundary'])
            for doctype, name in sources:
                _saved(runtime, doctype, name, owner.actor, write=True)
            kind, identifier = 'PAGE', page_id
        changed = _restore(capture.sql, capture_id=identifier, review_id=review_id, kind=kind,
            sources=sources, actor=owner.actor, occurred=owner.utc_now())
        if changed:
            owner.commit()
        return dict(review_id=review_id, page_id=page_id, status='REFERENCES_VERIFIED',
            source_count=len(sources), reused=not changed, accepted=False)


@frappe.whitelist(methods=['POST'])
def restore_saved_source_references(review_id, page_id=None):
    """Saved identifiers only; one translated outcome and static English logging."""
    # Form URL encoding represents an optional blank Link as the empty string.
    if page_id == '':
        page_id = None
    code = None
    try:
        with mute_operation_messages(frappe):
            result = restore_captured_references(review_id, page_id, runtime=frappe)
    except Exception as error:
        from .legacy_archive import LegacyArchiveError
        from .chain_registration import ChainRegistrationError
        code = error.code if isinstance(error, (DispatchStoreError, LegacyArchiveError, ChainRegistrationError)) else 'legacy_retention_restore_unconfirmed'
    if code is not None:
        try:
            frappe.log_error(title='ZATCA captured source reference restoration', message=code)
        except Exception:
            pass
        from .native_invoice_lifecycle import NativeInvoiceLifecycleError
        raise NativeInvoiceLifecycleError(code, _(REVIEW))
    return dict(result, message=_(RESTORED))
