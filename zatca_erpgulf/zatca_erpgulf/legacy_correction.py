"""Internal preparation of a linked correction for a verified legacy rejection.

No public RPC, scheduler or sending entrypoint. Shared native preparation owns
new identity/signing/counter advancement and atomically retains the link. Caller
arguments are saved record IDs/fences/reason, never a response or approval flag.
"""

from dataclasses import dataclass

from .chain_registration import reason_bytes
from .dispatch_record_codec import _identifier, encode_record_header
from .dispatch_store import DispatchStoreError
from .legacy_correction_store import LegacyCorrectionStore
from .legacy_delivery_codec import sha
from .legacy_delivery_review import load_delivery_review
from .legacy_recovery import _current
from .legacy_recovery_store import LegacyRecoveryStore
from .rejection_history import is_verified_rejection_sequence
from .worker_transaction import owned_worker_transaction


@dataclass(frozen=True, repr=False)
class LegacyCorrectionAdmission:
    loaded: object
    rejected: object
    reason: str
    existing: object = None

    def __reduce_ex__(self, protocol):
        raise TypeError('legacy_correction_admission_not_serializable')


def require_rejected_history(loaded, history, attempt_id, fence_token):
    """Use the common conservative rejection policy over every retained call."""
    attempts = history['attempts']
    if (not attempts or loaded.row['active_attempt'] is not None or history['unknown'] or history['matched']
            or not is_verified_rejection_sequence([item['outcome'] for item in attempts])
            or attempts[-1]['request']['record_id'] != attempt_id or attempts[-1]['request']['fence_token'] != fence_token):
        raise DispatchStoreError('legacy_correction_verified_rejection_required')
    return attempts[-1]


def admit_legacy_correction(request, source, chain, *, runtime, owner):
    """Reopen current original/permissions/issuer and all receipts under locks."""
    review_id, attempt_id, fence_token, reason = request
    for identifier in (review_id, attempt_id, fence_token):
        _identifier(identifier)
    text = reason_bytes(reason)
    store = LegacyRecoveryStore(owner)
    loaded = load_delivery_review(review_id, runtime=runtime, owner=owner, store=store, require_source_write=True)
    original = loaded.retained.header
    if ((original['source_doctype'], original['source_name'], original['company']) !=
            (source.doctype, source.name, source.company) or original['owner_key'] != chain['owner_key']):
        raise DispatchStoreError('legacy_correction_original_source')
    history = store.history(loaded, runtime=runtime)
    if any(item['request']['chain'] != chain['record_id'] for item in history['attempts']):
        raise DispatchStoreError('legacy_correction_attempt_epoch')
    rejected = require_rejected_history(loaded, history, attempt_id, fence_token)
    links = LegacyCorrectionStore(owner)
    existing = links.rows('delivery_review=%s', (review_id,))
    if existing:
        if len(existing) != 1:
            raise DispatchStoreError('legacy_correction_link_ambiguous')
        header = links.opened(existing[0], runtime=runtime)
        require_link_binding(header, loaded, rejected)
        if header['reason_sha256'] != sha(text) or header['native_chain'] != chain['record_id']:
            raise DispatchStoreError('legacy_correction_replay_changed')
        _source, _first, latest, _disposition = links.native_family(header, runtime=runtime)
        return LegacyCorrectionAdmission(loaded, rejected, reason, latest)
    current, _values, _authorization = _current(loaded, runtime=runtime, owner=owner)
    if (current['record_id'] != chain['record_id'] or chain['registration_kind'] != 'LEGACY_REVIEWED'
            or any(current[field] != chain[field] for field in ('last_icv', 'previous_hash', 'state_version'))
            or source.get('custom_uuid') != original['invoice_uuid']
            or str(source.get('custom_zatca_icv')) != original['icv']
            or source.get('custom_zatca_issuing_unit') != original['source_unit']):
        raise DispatchStoreError('legacy_correction_current_issuer')
    return LegacyCorrectionAdmission(loaded, rejected, reason)


def require_link_binding(link, loaded, rejected):
    original = loaded.retained.header
    if any(link[field] != value for field, value in dict(delivery_review=original['record_id'],
            unit_id=original['unit_id'], legacy_header_sha256=sha(encode_record_header(dict(original))),
            source_doctype=original['source_doctype'], source_name=original['source_name'], company=original['company'],
            legacy_source_unit=original['source_unit'], legacy_invoice_uuid=original['invoice_uuid'], legacy_icv=original['icv'],
            rejected_attempt=rejected['request']['record_id'], rejected_fence=rejected['request']['fence_token'],
            rejected_receipt_sha256=sha(encode_record_header(rejected['receipt']))).items()):
        raise DispatchStoreError('legacy_correction_rejection_link_binding')


def inspect_linked_correction(loaded, history, *, chain, runtime, owner):
    """Return exact linked disposition; original rejection remains immutable."""
    links = LegacyCorrectionStore(owner)
    rows = links.rows('delivery_review=%s', (loaded.retained.header['record_id'],))
    if not rows:
        return None
    if len(rows) != 1:
        raise DispatchStoreError('legacy_correction_link_ambiguous')
    link = links.opened(rows[0], runtime=runtime)
    rejected = require_rejected_history(loaded, history, link['rejected_attempt'], link['rejected_fence'])
    require_link_binding(link, loaded, rejected)
    if link['legacy_chain'] != chain['record_id']:
        raise DispatchStoreError('legacy_correction_link_epoch')
    _source, _first, _latest, disposition = links.native_family(link, runtime=runtime)
    closed = ((disposition.accepted or disposition.corrected_rejection_closed)
        and not disposition.attempts_without_response)
    return dict(closed=closed, header_sha256=sha(encode_record_header(link)),
        disposition_sha256=disposition.evidence_sha256)


def prepare_legacy_corrected_rejection(review_id, attempt_id, fence_token, reason, *, runtime, translate, build):
    """Prepare only; actual source output/bridge/original commit is atomic."""
    for identifier in (review_id, attempt_id, fence_token):
        _identifier(identifier)
    reason_bytes(reason)
    with owned_worker_transaction(runtime) as owner:
        loaded = load_delivery_review(review_id, runtime=runtime, owner=owner, require_source_write=True)
        dt, name = loaded.captured.source.doctype, loaded.captured.source.name
    from .native_dispatch import _prepare_saved_invoice
    return _prepare_saved_invoice(dt, name, runtime=runtime, translate=translate, build=build,
        legacy_rejection=(review_id, attempt_id, fence_token, reason))
