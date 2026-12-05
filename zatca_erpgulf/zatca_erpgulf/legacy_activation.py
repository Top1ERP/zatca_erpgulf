"""Owned local same-certificate handoff from a paused reviewed legacy head.

Internal to native_registration's fresh source/issuer/File review. No RPC, form,
scheduler or transport adopts this writer. Installed fleet and historical
delivery/unknown-outcome adoption remain separate release requirements. Neither
the policy flag nor a complete integrity audit attests remote acceptance/drain.
"""

from dataclasses import dataclass

from .chain_registration import decode_registration_header
from .dispatch_record_codec import decode_record_header, _identifier
from .dispatch_store import DispatchStoreError
from .epoch_activation import active_epoch_proof, require_no_pending_requests
from .legacy_epoch_proof import DOMAIN, POLICY, validate_activation, _retained_prefix, _allocation_pause
from .legacy_history_audit import audit_capture
from .legacy_history_capture import HistoryCaptureStore
from .legacy_unit_store import LegacyUnitStore
from .native_legacy_history import _count_slots
from .native_registration import _saved
from .renewal_custody import sha256


@dataclass(frozen=True, repr=False)
class LegacyActivationResult:
    chain_id: str
    unit_id: str
    last_icv: str
    reused: bool


def _access(runtime, owner, store, chain):
    _saved(runtime,'ZATCA Issuing Chain',chain['record_id'],owner.actor)
    rows = store._sql('SELECT legacy_allocation_hold_id FROM `tabZATCA Issuing Chain` WHERE name=%s '
        'FOR UPDATE NOWAIT',(chain['record_id'],))
    if len(rows) != 1 or rows[0]['legacy_allocation_hold_id'] is None:
        raise DispatchStoreError('legacy_activation_pause_required')
    hold_id = rows[0]['legacy_allocation_hold_id']
    _saved(runtime,'ZATCA Legacy Allocation Hold',hold_id,owner.actor)
    return hold_id


def replay_activation(runtime, owner, scope, store, chain, target, observed, reason):
    """Recover a committed switch, including after native head advancement."""
    hold_id = _access(runtime,owner,store,chain)
    links = store._sql('SELECT native_unit_id FROM `tabZATCA Issuing Chain` WHERE name=%s '
        'LOCK IN SHARE MODE NOWAIT',(chain['record_id'],))
    if len(links) != 1:
        raise DispatchStoreError('legacy_activation_unit_missing')
    _saved(runtime,'ZATCA EGS Unit',_identifier(links[0]['native_unit_id']),owner.actor)
    _saved(runtime,'ZATCA ICV Counter',observed['legacy_counter'],owner.actor,write=True)
    proof = active_epoch_proof(store,chain)
    review, _xml, _reason = store.open_reviewed_registration(chain)
    ignored = {'record_id','reviewed_by','reviewed_at_utc','supersedes_review'}
    if (any(review[key] != observed[key] for key in review.keys()-ignored)
            or proof['allocation_hold_id'] != hold_id or proof['reason_sha256'] != sha256(reason)
            or proof['seed_icv'] != observed['icv'] or proof['seed_pih'] != observed['invoice_hash']
            or target.get('custom_zatca_native_chain') != chain['record_id']
            or target.get('custom_pih') != chain['previous_hash']):
        raise DispatchStoreError('legacy_activation_replay_binding')
    scope.confirm_current()
    return LegacyActivationResult(chain['record_id'],proof['unit_id'],chain['last_icv'],True)


def _no_native_work(runtime, owner, store, chain):
    """Current known native work only; never infer that old workers stopped."""
    from .native_identity_inventory import require_range_engines
    require_range_engines(owner,('tabZATCA Issuance',))
    if store._sql('SELECT name FROM `tabZATCA Issuance` WHERE chain=%s LIMIT 1 LOCK IN SHARE MODE NOWAIT',
            (chain['record_id'],)):
        raise DispatchStoreError('legacy_activation_existing_native_work')
    require_no_pending_requests(owner,runtime,store,chain['record_id'],code='legacy_activation_pending_native_work')


def activate_reviewed_epoch(runtime, owner, scope, store, chain, target, review, material, reason):
    """Called only inside the unchanged inactive review's owned transaction.

    Refresh every captured page with the existing bounded audit segments before
    the one atomic switch. Total maintenance work scales with the whole prefix;
    no interactive latency claim is made. Locks never span an HTTP invocation.
    """
    hold_id = _access(runtime,owner,store,chain)
    _saved(runtime,'ZATCA ICV Counter',review['legacy_counter'],owner.actor,write=True)
    if target.get('custom_zatca_native_chain') not in (None,'') or target.get('custom_pih') != review['invoice_hash']:
        raise DispatchStoreError('legacy_activation_owner_binding')
    mapped = LegacyUnitStore(runtime,owner,credential_owner_doctype=target.doctype).bind_reviewed_unit(
        chain['record_id'],material,create=False)
    rows = store._sql('SELECT c.native_unit_id,c.epoch_number,c.previous_epoch_chain,c.epoch_certificate_key,'
        'c.activation_header,c.activation_ciphertext,u.active_epoch_id,u.state_version,'
        'SUBSTRING(u.identity_header,1,8193) AS unit_header FROM `tabZATCA Issuing Chain` c '
        'JOIN `tabZATCA EGS Unit` u ON u.name=%s WHERE c.name=%s FOR UPDATE NOWAIT',
        (mapped.unit_id,chain['record_id']))
    if (len(rows) != 1 or rows[0]['active_epoch_id'] is not None or rows[0]['state_version'] != 0
            or rows[0]['epoch_number'] not in (None,0)
            or any(rows[0][key] is not None for key in ('native_unit_id','previous_epoch_chain',
                'epoch_certificate_key','activation_header','activation_ciphertext'))):
        raise DispatchStoreError('legacy_activation_partial_state')
    unit_bytes = rows[0]['unit_header'].encode()
    unit = dict(decode_record_header(unit_bytes))
    hold = store._sql('SELECT SUBSTRING(pause_header,1,8193) AS header FROM `tabZATCA Legacy Allocation Hold` '
        'WHERE name=%s FOR UPDATE NOWAIT',(hold_id,))
    if len(hold) != 1 or type(hold[0]['header']) is not str:
        raise DispatchStoreError('legacy_activation_pause_required')
    clock = owner.utc_now()
    proof = dict(record_id=chain['record_id'],unit_id=mapped.unit_id,owner_key=chain['owner_key'],
        unit_header_sha256=sha256(unit_bytes),epoch_certificate_key=unit['initial_epoch_key'],
        certificate_sha256=chain['certificate_sha256'],public_key_sha256=chain['public_key_sha256'],
        epoch_number=1,unit_version=1,chain_version=1,seed_icv=review['icv'],seed_pih=review['invoice_hash'],
        activated_by=owner.actor,activated_at_utc=clock.strftime('%Y-%m-%dT%H:%M:%S.%f'),reason_sha256=sha256(reason),
        review_evidence_sha256=chain['registration_evidence_sha256'],allocation_hold_id=hold_id,
        allocation_pause_sha256=sha256(hold[0]['header'].encode()),continuity_policy=POLICY)
    _allocation_pause(store,chain,proof,review)  # Authenticate the already-paused counter; never pause implicitly.
    _no_native_work(runtime,owner,store,chain)
    if _count_slots(owner,review['source_unit']) != int(review['icv']):
        raise DispatchStoreError('legacy_activation_current_coverage')
    capture = HistoryCaptureStore(runtime,owner,review,chain)
    result = audit_capture(capture,restart=True)
    while not result.traversal_complete:
        result = audit_capture(capture)
    headers = store._sql('SELECT SUBSTRING(registration_header,1,32769) AS review_header,'
        'SUBSTRING(legacy_history_header,1,32769) AS capture_header,'
        'SUBSTRING(legacy_audit_header,1,32769) AS audit_header FROM `tabZATCA Issuing Chain` '
        'WHERE name=%s FOR UPDATE NOWAIT',(chain['record_id'],))[0]
    _review, encoded_review = decode_registration_header(headers['review_header'])
    proof.update(review_header_sha256=sha256(encoded_review),capture_head_sha256=sha256(headers['capture_header'].encode()),
        audit_header_sha256=sha256(headers['audit_header'].encode()))
    encoded = validate_activation(proof)
    _retained_prefix(store,chain,proof)
    scope.confirm_current()
    # Three compare-and-swap writes share this transaction with the refreshed
    # audit. Any failure rolls all of them back; the old counter stays paused.
    store._sql('UPDATE `tabZATCA EGS Unit` SET active_epoch_id=%s,state_version=1,modified=%s,modified_by=%s '
        'WHERE name=%s AND active_epoch_id IS NULL AND state_version=0',
        (chain['record_id'],clock,owner.actor,mapped.unit_id))
    store._changed_once()
    store._sql('UPDATE `tabZATCA Issuing Chain` SET native_unit_id=%s,epoch_number=1,epoch_certificate_key=%s,'
        'activation_header=%s,activation_ciphertext=%s,state_version=1,active=1,active_owner_key=owner_key,'
        'registration_review_key=NULL,modified=%s,modified_by=%s WHERE name=%s AND active=0 AND state_version=0 '
        'AND active_owner_key IS NULL AND registration_review_key=owner_key AND tail_issuance IS NULL '
        'AND active_attempt IS NULL AND native_unit_id IS NULL AND activation_header IS NULL AND activation_ciphertext IS NULL',
        (mapped.unit_id,unit['initial_epoch_key'],encoded.decode(),owner.cipher.seal(chain['record_id'],DOMAIN,encoded,reason),
            clock,owner.actor,chain['record_id']))
    store._changed_once()
    store._sql('UPDATE `tab'+target.doctype+'` SET custom_zatca_native_chain=%s WHERE name=%s '
        'AND COALESCE(custom_zatca_native_chain,\'\')=\'\' AND custom_pih <=> %s',
        (chain['record_id'],target.name,review['invoice_hash']))
    store._changed_once()
    current = store.lock_active_chain(chain['owner_key'])
    if active_epoch_proof(store,current) != proof:
        raise DispatchStoreError('legacy_activation_readback')
    return LegacyActivationResult(chain['record_id'],mapped.unit_id,review['icv'],False)
