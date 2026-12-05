"""Locked legacy-prefix delivery census used by actual renewal admission.

Preserve the original signed prefix and its paused allocator. Acceptance comes
only from authenticated recovery responses over exactly captured bytes, never a
source status, UUID, stale report or approval flag. This is local custody closure,
not an attestation that external workers stopped or an authority/SDK check.
"""

import hashlib

from .dispatch_record_codec import decode_record_header, encode_record_header
from .dispatch_store import DispatchStoreError
from .epoch_activation import active_epoch_proof
from .legacy_archive import load_captured_source
from .legacy_delivery_codec import delivery_key, invoice_key, sha
from .legacy_delivery_review import load_delivery_review
from .legacy_epoch_proof import open_activation
from .legacy_history_audit import iter_checked_prefix
from .legacy_recovery_store import LegacyRecoveryStore
from .legacy_unit_store import validate_legacy_unit_header, BODY
from .native_registration import _saved


def retained_legacy_anchor(store, chain, *, runtime, owner):
    """Find the one authenticated paused legacy allocator, even after renewal.

    A renewed epoch does not revive that allocator. Its authenticated retained
    Unit origin supplies the locator; mutable counter aliases cannot exempt an
    additional counter. Initial enrollment has no legacy exemption.
    """
    proof = active_epoch_proof(store, chain)
    unit_id = proof['unit_id']
    _saved(runtime, 'ZATCA EGS Unit', unit_id, owner.actor)
    rows = store._sql('SELECT SUBSTRING(identity_header,1,8193) AS header,'
        'SUBSTRING(identity_ciphertext,1,513) AS ciphertext FROM `tabZATCA EGS Unit` '
        'WHERE name=%s LOCK IN SHARE MODE NOWAIT', (unit_id,))
    if len(rows) != 1 or type(rows[0]['header']) is not str or len(rows[0]['header']) > 8192:
        raise DispatchStoreError('legacy_delivery_unit_missing')
    encoded = rows[0]['header'].encode(); unit = dict(decode_record_header(encoded))
    if 'origin' not in unit:
        return None
    validate_legacy_unit_header(unit)
    if (unit['record_id'] != unit_id or unit['owner_key'] != chain['owner_key']
            or owner.cipher.open(unit_id, 'egs-legacy-unit', encoded, rows[0]['ciphertext']) != BODY):
        raise DispatchStoreError('legacy_delivery_unit_binding')
    candidates = store._sql('SELECT name FROM `tabZATCA Issuing Chain` WHERE native_unit_id=%s '
        'AND registration_kind=%s AND activation_header IS NOT NULL LIMIT 2 LOCK IN SHARE MODE NOWAIT',
        (unit_id, 'LEGACY_REVIEWED'))
    if len(candidates) != 1:
        raise DispatchStoreError('legacy_delivery_epoch_ambiguous')
    identifier = candidates[0]['name']
    _saved(runtime, 'ZATCA Issuing Chain', identifier, owner.actor)
    _saved(runtime, 'ZATCA ICV Counter', unit['legacy_counter'], owner.actor)
    # Keep the caller's existing transaction ticket when this IS its epoch.
    # Re-locking the same row would replace that store's identity-bound ticket
    # and invalidate later native-tail original reads in the same census.
    legacy = chain if identifier == chain['record_id'] else store.lock_recorded_chain(identifier, chain['owner_key'])
    retained = open_activation(store, legacy)
    if (retained['unit_id'] != unit_id or retained['unit_header_sha256'] != sha(encoded)
            or identifier != chain['record_id'] and (legacy['active'] != 0 or legacy['active_owner_key'] is not None)):
        raise DispatchStoreError('legacy_delivery_epoch_binding')
    return dict(unit=unit, chain=legacy, proof=retained)


def inspect_legacy_prefix(store, chain, anchor, *, runtime, owner):
    """Authenticate every captured slot and recorded call in one owned census.

    A later match cannot erase an earlier call lacking a retained response.
    Verified rejections remain open until a separately bound correction process
    closes them. Merely generating a new native invoice cannot close a legacy
    rejection. The caller must retain all locks through its guarded write.
    """
    if chain['record_id'] != anchor['chain']['record_id'] or chain['registration_kind'] != 'LEGACY_REVIEWED':
        raise DispatchStoreError('legacy_delivery_prefix_epoch')
    unit, proof = anchor['unit'], anchor['proof']
    raw = store._sql('SELECT registration_header FROM `tabZATCA Issuing Chain` WHERE name=%s '
        'LOCK IN SHARE MODE NOWAIT', (chain['record_id'],))[0]['registration_header']
    from .chain_registration import decode_registration_header
    locator, _encoded = decode_registration_header(raw)
    root = load_captured_source(chain['record_id'], locator['source_doctype'], locator['source_name'],
        locator['file_id'], runtime=runtime, owner=owner)
    repository = LegacyRecoveryStore(owner)
    digest = hashlib.sha256(b'zatca-legacy-prefix-delivery/v1\0')
    checked = calls = unknown = unaccepted = corrected = linked = 0
    # Reverse page traversal plus each page's numeric order is deterministic.
    # Fresh integrity checks authenticate the page chain/PIH/body/signatures too.
    for records in iter_checked_prefix(root.capture):
        for record in records:
            source = record['source']
            rows = repository.rows('delivery_key=%s OR invoice_key=%s', (
                delivery_key(unit['record_id'], source['custom_uuid'], source['icv']),
                invoice_key(chain['environment'], source['custom_uuid'])))
            if len(rows) != 1:
                raise DispatchStoreError('renewal_activation_legacy_history')
            loaded = load_delivery_review(rows[0]['name'], runtime=runtime, owner=owner, store=repository)
            original = loaded.retained.header
            files = {f['file_id']: f['xml'] for f in record['files']}
            if (any(original[key] != value for key, value in dict(unit_id=unit['record_id'],
                    owner_key=chain['owner_key'], environment=chain['environment'],
                    certificate_sha256=chain['certificate_sha256'], public_key_sha256=chain['public_key_sha256'],
                    source_doctype=source['doctype'], source_name=source['name'],
                    invoice_uuid=source['custom_uuid'], icv=source['icv']).items())
                    or files.get(original['file_id']) != loaded.captured.artifact.xml_bytes):
                raise DispatchStoreError('legacy_delivery_prefix_original_binding')
            history = repository.history(loaded, runtime=runtime)
            digest.update(bytes.fromhex(sha(encode_record_header(dict(original)))))
            digest.update(encode_record_header(dict(state_version=loaded.row['state_version'],
                last_attempt=loaded.row['last_attempt'], active_attempt=loaded.row['active_attempt'])))
            for attempt in history['attempts']:
                if attempt['request']['chain'] != chain['record_id']:
                    raise DispatchStoreError('legacy_delivery_attempt_epoch')
                digest.update(encode_record_header(attempt['request']))
                # Absence is explicit evidence too; the shared flat-header codec
                # deliberately rejects an empty object as an invalid header.
                digest.update(b'0\0' if attempt['receipt'] is None else
                    b'1\0'+bytes.fromhex(sha(encode_record_header(attempt['receipt']))))
                digest.update(encode_record_header(dict(outcome=attempt['outcome'], active=attempt['active'])))
            from .legacy_correction import inspect_linked_correction
            correction = inspect_linked_correction(loaded, history, chain=chain, runtime=runtime, owner=owner)
            closed = history['closed']
            if correction is not None:
                linked += 1; corrected += correction['closed']; closed = correction['closed']
                digest.update(bytes.fromhex(correction['header_sha256']))
                digest.update(bytes.fromhex(correction['disposition_sha256']))
            checked += 1; calls += len(history['attempts']); unknown += history['unknown']
            unaccepted += not closed
    census = repository._sql('SELECT COUNT(*) AS total FROM `tabZATCA Legacy Delivery Review` '
        'WHERE unit_id=%s LOCK IN SHARE MODE NOWAIT', (unit['record_id'],))
    attempts = repository._sql('SELECT COUNT(*) AS total FROM `tabZATCA Legacy Delivery Attempt` a '
        'LEFT JOIN `tabZATCA Legacy Delivery Review` r ON r.record_id=a.delivery_review '
        'WHERE r.unit_id=%s OR a.owner_key=%s OR a.chain=%s OR r.record_id IS NULL '
        'LOCK IN SHARE MODE NOWAIT', (unit['record_id'], chain['owner_key'], chain['record_id']))
    from .legacy_correction_store import LegacyCorrectionStore, TABLE as LINKS
    link_count = LegacyCorrectionStore(owner)._sql('SELECT COUNT(*) AS total FROM '+LINKS+
        ' WHERE unit_id=%s LOCK IN SHARE MODE NOWAIT', (unit['record_id'],))
    if (checked != int(proof['seed_icv']) or len(census) != 1 or census[0]['total'] != checked
            or len(attempts) != 1 or attempts[0]['total'] != calls
            or len(link_count) != 1 or link_count[0]['total'] != linked):
        raise DispatchStoreError('legacy_delivery_prefix_census')
    owner.require_owner()
    return dict(originals=str(checked), attempts=str(calls), unknown=str(unknown), unaccepted=str(unaccepted), corrected=str(corrected),
        dispositions_sha256=digest.hexdigest(), review_id=chain['record_id'], closed=not (unknown or unaccepted))
