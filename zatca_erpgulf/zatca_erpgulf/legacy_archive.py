"""Read exact captured legacy XML independently of the current issuing epoch.

This is operator evidence retrieval, not fiscal publication or an acceptance
projection. Retained capture bytes never fall back to mutable File contents.
Current saved-row READ is required even for retired or superseded reviews.
"""

from dataclasses import dataclass
import hashlib

import frappe
from frappe import _

from .chain_registration import ChainRegistrationError, decode_registration_header
from .dispatch_record_codec import _identifier
from .dispatch_store import DispatchStore, DispatchStoreError
from .legacy_history_capture import HistoryCaptureStore, TABLE
from .native_registration import _icv, _name, _saved
from .native_publication import _response
from .operation_messages import mute_operation_messages
from .worker_transaction import owned_worker_transaction


REVIEW = 'The captured XML could not be retrieved. Review the saved history, current invoice and attachment permissions and their bindings. Nothing was created or sent.'


class LegacyArchiveError(RuntimeError):
    http_status_code = 417

    def __init__(self, code, message=REVIEW):
        self.code = code
        super().__init__(message)


@dataclass(frozen=True, repr=False)
class CapturedXML:
    review_id: str
    page_id: str
    xml_bytes: bytes
    sha256: str

    def __reduce_ex__(self, protocol):
        raise TypeError('legacy_archive_not_serializable')


def _source(runtime, owner, doctype, name, review, *, write=False):
    document = _saved(runtime, doctype, name, owner.actor, write=write)
    if (type(document.get('docstatus')) is not int or document.docstatus not in (1, 2)
            or document.get('company') != review['company']):
        raise LegacyArchiveError('legacy_archive_source_binding')
    return document


def _source_identity(runtime, owner, document, review):
    """Resolve history only after current source and attachment permissions."""
    from .legacy_correction_store import resolve_legacy_source
    try:
        original_uuid, original_icv = resolve_legacy_source(document, company=review['company'],
            legacy_unit=review['source_unit'], runtime=runtime, owner=owner)
    except DispatchStoreError as error:
        raise LegacyArchiveError(error.code) from None
    return original_uuid, original_icv


def _file(runtime, owner, file_id, source):
    document = _saved(runtime, 'File', file_id, owner.actor)
    if (document.get('attached_to_doctype'), document.get('attached_to_name'), document.get('is_private')) != (
            source.doctype, source.name, 1):
        raise LegacyArchiveError('legacy_archive_file_binding')


@dataclass(frozen=True, repr=False)
class CapturedSource:
    """Transaction-bound saved evidence; never a public or queued capability."""
    owner: object
    repository: object
    chain: object
    review: object
    source: object
    capture: object
    artifact: CapturedXML

    def __reduce_ex__(self, protocol):
        raise TypeError('legacy_capture_source_not_serializable')


def _identity(review_id, doctype, invoice_name, file_id):
    _identifier(review_id)
    if doctype not in ('Sales Invoice', 'POS Invoice'):
        raise LegacyArchiveError('legacy_archive_source_type')
    _name(invoice_name); _name(file_id)


def read_captured_xml(review_id, doctype, invoice_name, file_id, *, runtime):
    """Exact-byte read, retaining the existing clean owned transaction contract."""
    _identity(review_id, doctype, invoice_name, file_id)
    with owned_worker_transaction(runtime) as owner:
        return load_captured_source(review_id, doctype, invoice_name, file_id,
            runtime=runtime, owner=owner).artifact


def load_captured_source(review_id, doctype, invoice_name, file_id, *, runtime, owner, require_source_write=False):
    """Current saved permissions and capture custody in an already-owned scope.

    This permits an internal review producer to persist its request atomically
    with these reads. The ordinary download keeps READ-only source admission.
    No signing, source save, acceptance projection or transport occurs here.
    """
    _identity(review_id, doctype, invoice_name, file_id)
    if type(require_source_write) is not bool:
        raise LegacyArchiveError('legacy_archive_permission_operation')
    repository, chain, locator, _root = locate_captured_review(review_id, runtime=runtime, owner=owner)
    target = _source(runtime, owner, doctype, invoice_name, locator, write=require_source_write)
    _file(runtime, owner, file_id, target)
    target_uuid, icv = _source_identity(runtime, owner, target, locator)
    header, capture = open_captured_review(repository, chain, locator, runtime=runtime, owner=owner)
    # Exact integer range excludes the repeated boundary in the next page.
    # DECIMAL(65,0) covers every canonical counter (at most 64 digits).
    pages = capture.sql('SELECT name FROM '+TABLE+' WHERE review_id=%s '
        'AND CAST(after_icv AS DECIMAL(65,0)) < CAST(%s AS DECIMAL(65,0)) '
        'AND CAST(through_icv AS DECIMAL(65,0)) >= CAST(%s AS DECIMAL(65,0)) '
        'LIMIT 2 FOR UPDATE NOWAIT', (review_id, icv, icv))
    if capture.head is None or len(pages) != 1:
        raise LegacyArchiveError('legacy_archive_page_missing')
    page_id = pages[0]['name']
    _saved(runtime, 'ZATCA Legacy History Page', page_id, owner.actor)
    indexed = capture.row('name', page_id)
    if (indexed is None or indexed[0]['page_number'] > capture.head['page_number']
            or int(indexed[0]['through_icv']) > int(capture.head['through_icv'])
            or not int(indexed[0]['after_icv']) < int(icv) <= int(indexed[0]['through_icv'])):
        raise LegacyArchiveError('legacy_archive_page_binding')
    _page, contents = capture.opened(page_id)
    matches = [file['xml'] for record in contents.records
        if not record['boundary'] and (record['source']['doctype'], record['source']['name'],
            record['source']['custom_uuid'], record['source']['icv']) == (
            doctype, invoice_name, target_uuid, icv)
        for file in record['files'] if file['file_id'] == file_id]
    if len(matches) != 1:
        raise LegacyArchiveError('legacy_archive_file_missing')
    owner.require_owner()
    content = matches[0]
    artifact = CapturedXML(review_id, page_id, content, hashlib.sha256(content).hexdigest())
    return CapturedSource(owner, repository, chain, header, target, capture, artifact)


def locate_captured_review(review_id, *, runtime, owner):
    """Lock saved root/Company/File permissions before opening protected XML.

    The returned locator is still an unauthenticated header. Consumers must call
    open_captured_review after checking their own target permissions. Keeping
    these steps separate preserves the diagnostic reader's target-before-XML
    boundary while supporting explicit projection upgrades without a page.
    """
    _identifier(review_id)
    owner.require_owner()
    if 'System Manager' not in runtime.get_roles(owner.actor):
        raise LegacyArchiveError('legacy_archive_manager_required')
    _saved(runtime, 'ZATCA Issuing Chain', review_id, owner.actor)
    repository = DispatchStore(owner.database, storage_namespace=owner.storage_namespace,
        cipher=owner.cipher, owner_check=owner.owner_current)
    chain = repository.lock_chain_reference(review_id)
    if chain['registration_kind'] != 'LEGACY_REVIEWED':
        raise LegacyArchiveError('legacy_archive_review_required')
    rows = owner.database.sql('SELECT SUBSTRING(registration_header,1,32769) AS header '
        'FROM `tabZATCA Issuing Chain` WHERE name=%s LOCK IN SHARE MODE NOWAIT', (review_id,), as_dict=True)
    owner.require_owner()
    if len(rows) != 1:
        raise LegacyArchiveError('legacy_archive_review_missing')
    locator, _encoded = decode_registration_header(rows[0]['header'])
    _saved(runtime, 'Company', locator['company'], owner.actor)
    root = _source(runtime, owner, locator['source_doctype'], locator['source_name'], locator)
    _file(runtime, owner, locator['file_id'], root)
    root_uuid, root_icv = _source_identity(runtime, owner, root, locator)
    if (root_uuid, root_icv) != (locator['source_uuid'], locator['icv']):
        raise LegacyArchiveError('legacy_archive_root_binding')
    return repository, chain, locator, root


def open_captured_review(repository, chain, locator, *, runtime, owner):
    """Authenticate the exact retained root, with no current issuer/key lookup."""
    header, _root_xml, _reason = repository.open_reviewed_registration(chain)
    if dict(header) != dict(locator):
        raise LegacyArchiveError('legacy_archive_locator_changed')
    capture = HistoryCaptureStore(runtime, owner, header, chain)
    return header, capture


@frappe.whitelist(methods=['GET'])
def download_captured_xml(review_id, doctype, invoice_name, file_id):
    """Authenticated diagnostic download; identifiers only and one display error."""
    code = None
    try:
        with mute_operation_messages(frappe):
            artifact = read_captured_xml(review_id, doctype, invoice_name, file_id, runtime=frappe)
            result = _response(artifact.xml_bytes, 'application/xml',
                filename=f'LEGACY_CAPTURE_{artifact.review_id}_{artifact.sha256[:16]}.xml')
    except Exception as error:
        code = error.code if isinstance(error, (LegacyArchiveError, ChainRegistrationError)) else 'legacy_archive_unconfirmed'
    if code is not None:
        try:
            frappe.log_error(title='ZATCA captured XML retrieval', message=code)
        except Exception:
            pass
        raise LegacyArchiveError(code, _(REVIEW))
    return result
