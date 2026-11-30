"""Owned local transition to a verified renewed CSID, without authority HTTP.

This service qualifies native custody only. Installed rollout must separately
establish the controlled issuer fleet; this code cannot attest external signers.
Existing signed originals remain on their recorded certificate epoch forever.
"""

import base64
import hashlib
from datetime import timezone
import re

import frappe
from frappe import _

from .api_routing import resolve_api_route
from .chain_registration import reason_bytes
from .credential_material import NATIVE_CREDENTIAL_FIELDS, NATIVE_OWNER_MARKER, NATIVE_OWNER_TABLES
from .dispatch_record_codec import _identifier, encode_record_header
from .epoch_activation import active_epoch_proof
from .invoice_xml_core import INITIAL_PREVIOUS_HASH
from .native_identity_inventory import require_distinct_new_declaration, require_range_engines, require_range_isolation
from .native_enrollment import _writes
from .native_onboarding import native_mode_enabled, _columns
from .native_registration import _saved
from .native_renewal import NativeRenewalError, _load_current
from .operation_messages import mute_operation_messages
from .renewal_access import load_saved_renewal
from .renewal_activation_proof import DOMAIN, SEED_POLICY, validate_activation
from .renewal_custody import OLD_FIELDS, old_material, sha256
from .renewal_epoch import RenewalEpochStore
from .renewal_followup import RenewalFollowupStore, utc
from .renewal_readiness import _inspect_page
from .worker_transaction import owned_worker_transaction


REVIEW = 'The renewed certificate epoch could not be activated. Review its saved certificate exchange, current issuer, old deliveries and pending work. No invoice was generated or sent and no old counter was reset.'
ACTIVATED = 'The renewed certificate was activated as a separate local epoch. Its first document will use ICV 1 and the new-CSID initial PIH. The previous certificate ledger and all saved originals were preserved. No invoice was generated or sent.'
REUSED = 'The saved renewal activation was verified. The selected epoch and its current counter were preserved. No credentials were replaced and no invoice was generated or sent.'


def _route(company, endpoint):
    settings = company.as_dict() if hasattr(company, 'as_dict') else vars(company)
    return resolve_api_route(settings, endpoint, onboarding_only=True)


def _load_replay(renewal_id, *, runtime, owner):
    """Authorize locators first; closed replay must not reopen old private keys."""
    _saved(runtime, 'ZATCA CSID Renewal', renewal_id, owner.actor)
    rows = owner.database.sql(
        'SELECT state,candidate_epoch_id,old_chain,owner_key,pending_owner_key '
        'FROM `tabZATCA CSID Renewal` WHERE name=%s LOCK IN SHARE MODE NOWAIT',
        (renewal_id,), as_dict=True,
    )
    owner.require_owner()
    if len(rows) != 1:
        raise NativeRenewalError('renewal_activation_missing')
    row = rows[0]
    if row['state'] != 'ACTIVATED_LOCAL':
        return None
    candidate_id = _identifier(row['candidate_epoch_id'])
    _saved(runtime, 'ZATCA Issuing Chain', candidate_id, owner.actor)
    _saved(runtime, 'ZATCA Issuing Chain', _identifier(row['old_chain']), owner.actor)
    binding, _old, _values, _expired = _load_current(candidate_id, runtime=runtime, owner=owner, inspect_paused=True)
    links = owner.database.sql('SELECT native_unit_id FROM `tabZATCA Issuing Chain` WHERE name=%s '
        'LOCK IN SHARE MODE NOWAIT', (candidate_id,), as_dict=True)
    owner.require_owner()
    if len(links) != 1:
        raise NativeRenewalError('renewal_activation_replay_unit')
    _saved(runtime, 'ZATCA EGS Unit', _identifier(links[0]['native_unit_id']), owner.actor)
    store = RenewalEpochStore(owner, credential_owner_doctype=binding['owner_doctype'])
    current = store.lock_recorded_chain(candidate_id, row['owner_key'])
    proof = active_epoch_proof(store, current)
    if proof['renewal_id'] != renewal_id or row['pending_owner_key'] is not None:
        raise NativeRenewalError('renewal_activation_replay_binding')
    saved = _saved(runtime, binding['owner_doctype'], binding['owner_name'], owner.actor, write=True)
    if sha256(old_material({key: saved.get(key) for key in OLD_FIELDS})) != proof['post_material_sha256']:
        raise NativeRenewalError('renewal_activation_replay_material')
    return current, proof


def _native_delivery_closure(owner, runtime, target, store, chain, preparation):
    """One locked native census; no mutable ready flag or caller approval.

    Technical/unknown/unsent originals hold. Verified rejections may close only
    through their exact accepted correction family. Legacy adoption is separate.
    The lock lifetime includes every page and the subsequent local CAS.
    """
    require_range_isolation(owner)
    inventory = require_distinct_new_declaration(runtime, owner, target, preparation['egs_identity_key'])
    related = tuple(row for row in inventory.owners if (row.doctype, row.name) == (target.doctype, target.name)
        or target.doctype == 'Company' and row.delegates_to_company and row.linked_company == target.name)
    aliases = tuple(sorted({row.legacy_unit for row in related}))
    tables = ('tabZATCA Issuance', 'tabZATCA Dispatch Attempt', 'tabZATCA Submission Intent', 'tabZATCA ICV Counter')
    for table in tables:
        store._sql('SELECT name FROM `' + table + '` LIMIT 0')
    require_range_engines(owner, tables)
    if (
        target.get('custom_zatca_icv_counter') or any(row.counter_reference for row in related)
        or store._sql('SELECT name FROM `tabZATCA ICV Counter` WHERE issuing_unit IN (' +
            ','.join('%s' for _ in aliases) + ') LIMIT 1 LOCK IN SHARE MODE NOWAIT', aliases)
    ):
        raise NativeRenewalError('renewal_activation_legacy_history')
    totals = dict(checked=0, unaccepted=0, unknown=0, scanned=0, requests=0, open_requests=0, unattributed=0, corrected=0)
    dispositions = hashlib.sha256(b'zatca-native-delivery-census/v2\0')
    for phase in ('originals', 'requests', 'final'):
        cursor = ''
        while True:
            chunk, cursor = _inspect_page(store, chain, phase, cursor, runtime=runtime, owner=owner)
            for key in totals:
                totals[key] += chunk[key]
            if phase == 'originals':
                dispositions.update(bytes.fromhex(chunk['dispositions_sha256']))
            if cursor is None:
                break
    if (
        totals['checked'] != chunk['total'] or totals['scanned'] != chunk['request_total']
        or chunk['total'] != int(chain['last_icv'])
        or totals['corrected'] > totals['unaccepted']
        or totals['unaccepted'] - totals['corrected'] or totals['unknown'] or totals['open_requests']
        or totals['unattributed'] or chunk['orphans'] or chunk['active_attempt']
    ):
        raise NativeRenewalError('renewal_activation_native_delivery_open')
    return dict(originals=str(totals['checked']), requests=str(totals['requests']),
        corrected_rejections_closed=str(totals['corrected']), dispositions_sha256=dispositions.hexdigest(),
        inventory_sha256=inventory.sha256, chain_version=chain['state_version'], scope='LOCKED_NATIVE_CUSTODY_V2')


def _material_writes(target, material, issued, compliance, candidate_id, *, runtime):
    # The reader vocabulary spans both owner doctypes. Foreign optional aliases
    # need not exist in this owner's schema; never UPDATE an absent column just
    # to clear it. Missing primary fields still fail the ordinary write checks.
    metadata = runtime.get_meta(target.doctype)
    values = {}
    for key in NATIVE_CREDENTIAL_FIELDS:
        if metadata.get_field(key) is not None:
            values[key] = ''
        elif target.get(key) not in (None, ''):
            raise NativeRenewalError('renewal_activation_unmapped_material')
    values.update(custom_private_key=material.private_key, custom_csr_data=base64.b64encode(material.csr).decode())
    # Initial native enrollment deliberately leaves the optional public-key
    # projection blank; preserve that policy and derive QR keys from the leaf.
    if compliance is not None:
        values.update(_writes(target, compliance, 'compliance'))
    values.update(_writes(target, issued, 'production/csids'))
    # These are spelling aliases of one generic signing field, not separate
    # purpose slots. Different leaves in both aliases would make the existing
    # reader refuse signing/Debug. Compliance keeps its own token and custody.
    for key in ('custom_certificate', 'custom_certficate'):
        if key in values:
            values[key] = issued.certificate_text
    values[NATIVE_OWNER_MARKER] = candidate_id
    return values


def _activate(renewal_id, reason, *, runtime, translate):
    _identifier(renewal_id)
    reason_data = reason_bytes(reason)
    if not native_mode_enabled(runtime):
        raise NativeRenewalError('renewal_activation_disabled')
    with owned_worker_transaction(runtime) as owner:
        if 'System Manager' not in runtime.get_roles(owner.actor):
            raise NativeRenewalError('renewal_activation_manager_required')
        replay = _load_replay(renewal_id, runtime=runtime, owner=owner)
        if replay is not None:
            current, proof = replay
            return dict(renewal_id=renewal_id, chain_id=current['record_id'], unit_id=proof['unit_id'],
                active=True, reused=True, last_icv=current['last_icv'], message=translate(REUSED))
        binding, company, root, pointers = load_saved_renewal(renewal_id, runtime=runtime, owner=owner)
        preparation, material, pause, row = root._context(renewal_id, paused_head=True)
        if row['state'] != 'RENEWAL_FINAL_READY' or pointers['candidate_epoch_id'] is None:
            raise NativeRenewalError('renewal_activation_final_required')
        target = _saved(runtime, binding['owner_doctype'], binding['owner_name'], owner.actor, write=True)
        store = RenewalEpochStore(owner, credential_owner_doctype=target.doctype)
        old = store.lock_recorded_chain(binding['old_chain'], binding['owner_key'])
        parent = active_epoch_proof(store, old)
        now = owner.utc_now()
        compliance = None
        if pointers['final_attempt'] is None:
            issued, _reused = root.admit_renewal_response(renewal_id, observed_at=now.replace(tzinfo=timezone.utc))
        else:
            followup = RenewalFollowupStore(owner)
            final, _body, _receipt, _response = followup.open_attempt(pointers['final_attempt'])
            compliance = followup.context(renewal_id, observed_at=utc(final['created_at_utc'])).issued
            issued, _reused = followup.admit_final(renewal_id, observed_at=now.replace(tzinfo=timezone.utc),
                compliance_route=_route(company, 'compliance/invoices'))
        candidate_id = _identifier(pointers['candidate_epoch_id'])
        candidate = store.lock_recorded_chain(candidate_id, old['owner_key'])
        registrations = store._sql('SELECT registration_header FROM `tabZATCA Issuing Chain` WHERE name=%s '
            'LOCK IN SHARE MODE NOWAIT', (candidate_id,))
        registered_raw = registrations[0]['registration_header'].encode()
        from .dispatch_record_codec import decode_record_header
        registration = dict(decode_record_header(registered_raw))
        expected = {key: value for key, value in registration.items() if key not in
            ('record_id', 'registered_by', 'registered_at_utc', 'old_chain_version')}
        store._verify(candidate_id, expected, old)
        review = _native_delivery_closure(owner, runtime, target, store, old, preparation)
        units = store._sql('SELECT active_epoch_id,state_version FROM `tabZATCA EGS Unit` WHERE record_id=%s FOR UPDATE NOWAIT',
            (registration['unit_id'],))
        if (len(units) != 1 or units[0]['active_epoch_id'] != old['record_id']
                or units[0]['state_version'] != registration['unit_version']):
            raise NativeRenewalError('renewal_activation_selector_changed')
        writes = _material_writes(target, material, issued, compliance, candidate_id, runtime=runtime)
        _columns(runtime, owner.database, target.doctype, writes)
        after_material = {key: writes.get(key, target.get(key)) for key in OLD_FIELDS}
        proof = dict(record_id=candidate_id, unit_id=registration['unit_id'], owner_key=old['owner_key'],
            unit_header_sha256=registration['unit_header_sha256'], epoch_certificate_key=registration['epoch_certificate_key'],
            certificate_sha256=candidate['certificate_sha256'], public_key_sha256=candidate['public_key_sha256'],
            epoch_number=registration['epoch_number'], unit_version=registration['unit_version'] + 1,
            chain_version=1, seed_icv='0', seed_pih=INITIAL_PREVIOUS_HASH, activated_by=owner.actor,
            activated_at_utc=now.strftime('%Y-%m-%dT%H:%M:%S.%f'), reason_sha256=sha256(reason_data),
            previous_chain=old['record_id'], previous_activation_sha256=sha256(encode_record_header(parent)),
            registration_sha256=sha256(registered_raw), renewal_id=renewal_id,
            preparation_sha256=registration['preparation_sha256'], old_chain_version=old['state_version'] + 1,
            old_last_icv=old['last_icv'], old_previous_hash=old['previous_hash'], old_tail_issuance=old['tail_issuance'],
            post_material_sha256=sha256(old_material(after_material)), delivery_review_sha256=sha256(encode_record_header(review)),
            seed_policy=SEED_POLICY)
        encoded = validate_activation(proof)
        body = encode_record_header(dict(reason=reason, delivery_review=encode_record_header(review).decode()))
        ciphertext = owner.cipher.seal(candidate_id, DOMAIN, encoded, body)
        store._sql('UPDATE `tabZATCA Issuing Chain` SET active=0,active_owner_key=NULL,state_version=state_version+1 '
            'WHERE name=%s AND active=1 AND active_owner_key=%s AND state_version=%s AND renewal_hold=%s',
            (old['record_id'], old['owner_key'], old['state_version'], renewal_id))
        store._changed_once()
        store._sql('UPDATE `tabZATCA Issuing Chain` SET active=1,active_owner_key=owner_key,previous_hash=%s,'
            'activation_header=%s,activation_ciphertext=%s,state_version=1 WHERE name=%s AND active=0 '
            'AND active_owner_key IS NULL AND last_icv=%s AND previous_hash IS NULL AND state_version=0',
            (INITIAL_PREVIOUS_HASH, encoded.decode(), ciphertext, candidate_id, '0'))
        store._changed_once()
        store._sql('UPDATE `tabZATCA EGS Unit` SET active_epoch_id=%s,state_version=state_version+1 WHERE record_id=%s '
            'AND active_epoch_id=%s AND state_version=%s',
            (candidate_id, registration['unit_id'], old['record_id'], registration['unit_version']))
        store._changed_once()
        store._sql('UPDATE ' + NATIVE_OWNER_TABLES[target.doctype] + ' SET ' +
            ','.join('`' + key + '`=%s' for key in writes) + ' WHERE name=%s', (*writes.values(), target.name))
        store._changed_once()
        store._sql('UPDATE `tabZATCA CSID Renewal` SET state=%s,pending_owner_key=NULL WHERE name=%s AND state=%s '
            'AND pending_owner_key=%s AND candidate_epoch_id=%s',
            ('ACTIVATED_LOCAL', renewal_id, 'RENEWAL_FINAL_READY', old['owner_key'], candidate_id))
        store._changed_once()
        current = store.lock_active_chain(old['owner_key'])
        if active_epoch_proof(store, current) != proof:
            raise NativeRenewalError('renewal_activation_readback')
        saved = _saved(runtime, target.doctype, target.name, owner.actor, write=True)
        if any(saved.get(key) != value for key, value in writes.items()):
            raise NativeRenewalError('renewal_activation_material_readback')
        owner.commit()
        return dict(renewal_id=renewal_id, chain_id=candidate_id, unit_id=registration['unit_id'],
            active=True, reused=False, last_icv='0', message=translate(ACTIVATED))


def activate_renewal_epoch(renewal_id, reason, *, runtime, translate):
    try:
        return _activate(renewal_id, reason, runtime=runtime, translate=translate)
    except Exception as error:
        value = getattr(error, 'code', None)
        code = value if type(value) is str and re.fullmatch(r'[a-z][a-z0-9_]{0,100}', value) else 'renewal_activation_review'
        uncertain = getattr(error, 'commit_uncertain', False) is True
    raise NativeRenewalError(code, REVIEW, commit_uncertain=uncertain)


@frappe.whitelist(methods=['POST'])
def activate_saved_renewal_epoch(renewal_id, reason):
    code = None
    uncertain = False
    try:
        with mute_operation_messages(frappe):
            result = activate_renewal_epoch(renewal_id, reason, runtime=frappe, translate=_)
    except Exception as error:
        code = error.code if isinstance(error, NativeRenewalError) else 'renewal_activation_review'
        uncertain = getattr(error, 'commit_uncertain', False) is True
    if code is not None:
        try:
            frappe.log_error(title='ZATCA renewed epoch activation', message=code)
        except Exception:
            pass
        raise NativeRenewalError(code, _(REVIEW), commit_uncertain=uncertain)
    return result
