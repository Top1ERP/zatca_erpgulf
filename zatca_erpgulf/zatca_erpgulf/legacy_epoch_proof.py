"""Read a sealed same-certificate legacy continuity activation at a positive ICV.

This module never creates an activation, imports an invoice or changes a counter.
It supplies active admission for the owned handoff and retained parent evidence
for a later successor epoch, without reviving the retired issuer.
Retained prefix integrity is distinct from authority acceptance or fleet drain;
existing legacy-history renewal holds remain necessary.
"""

from .chain_registration import CHAIN_BINDING, decode_registration_header, reason_bytes
from .dispatch_record_codec import _identifier, decode_record_header, encode_record_header
from .dispatch_store import DispatchStoreError, _counter, _fingerprint
from .egs_unit_store import certificate_epoch_key
from .epoch_activation import FIELDS as BASE_FIELDS, _validate_activation_identity
from .legacy_unit_store import BODY as UNIT_BODY, validate_legacy_unit_header
from .legacy_history_capture import HEAD_PAYLOAD, validate_capture_head
from .legacy_history_audit import PAYLOAD as AUDIT_BODY, require_complete_integrity_audit
from .legacy_allocation_hold import BODY as HOLD_BODY, PAUSE_DOMAIN, validate_header as validate_pause
from .renewal_custody import sha256


DOMAIN = 'egs-legacy-activation'
POLICY = 'PRESERVE_REVIEWED_HEAD_V1'
FIELDS = (*BASE_FIELDS,'review_header_sha256','review_evidence_sha256','capture_head_sha256',
    'audit_header_sha256','allocation_hold_id','allocation_pause_sha256','continuity_policy')


def validate_activation(header):
    if type(header) is not dict or set(header) != set(FIELDS):
        raise DispatchStoreError('legacy_activation_fields')
    _validate_activation_identity(header)
    _identifier(header['allocation_hold_id'])
    for key in ('review_header_sha256','review_evidence_sha256','capture_head_sha256',
            'audit_header_sha256','allocation_pause_sha256'):
        _fingerprint(header[key])
    _counter(header['seed_icv'])
    value = header['seed_pih']
    if (header['continuity_policy'] != POLICY or type(value) is not str or not 0 < len(value) <= 140
            or value != value.strip() or any(ord(c)<32 for c in value)
            or any(type(header[key]) is not int or header[key] != 1 for key in ('epoch_number','unit_version'))
            or type(header['chain_version']) is not int or not 1 <= header['chain_version'] < 2**31):
        raise DispatchStoreError('legacy_activation_contract')
    return encode_record_header(header)


def _encoded(value, limit=8192):
    if type(value) is not str or not 0 < len(value) <= limit:
        raise DispatchStoreError('legacy_activation_envelope')
    return value.encode()


def _retained_prefix(store, chain, proof):
    rows = store._sql('SELECT legacy_allocation_hold_id,'
        'SUBSTRING(registration_header,1,32769) AS review_header,'
        'SUBSTRING(legacy_history_header,1,32769) AS capture_header,'
        'SUBSTRING(legacy_history_ciphertext,1,513) AS capture_ciphertext,'
        'SUBSTRING(legacy_audit_header,1,32769) AS audit_header,'
        'SUBSTRING(legacy_audit_ciphertext,1,513) AS audit_ciphertext '
        'FROM `tabZATCA Issuing Chain` WHERE name=%s LOCK IN SHARE MODE NOWAIT',(chain['record_id'],))
    if len(rows) != 1: raise DispatchStoreError('legacy_activation_prefix_missing')
    row = rows[0]
    review, review_bytes = decode_registration_header(row['review_header'])
    if (any(review[key] != chain[key] for key in CHAIN_BINDING)
            or sha256(review_bytes) != proof['review_header_sha256']
            or chain['registration_evidence_sha256'] != proof['review_evidence_sha256']
            or review['icv'] != proof['seed_icv'] or review['invoice_hash'] != proof['seed_pih']
            or row['legacy_allocation_hold_id'] != proof['allocation_hold_id']):
        raise DispatchStoreError('legacy_activation_review_binding')
    encoded = _encoded(row['capture_header'],32768)
    head = dict(decode_record_header(encoded))
    validate_capture_head(head,review_id=chain['record_id'],review_sha=proof['review_evidence_sha256'])
    if (sha256(encoded) != proof['capture_head_sha256'] or head['through_icv'] != proof['seed_icv']
            or store._cipher.open(chain['record_id'],'legacy-history-head',encoded,row['capture_ciphertext']) != HEAD_PAYLOAD):
        raise DispatchStoreError('legacy_activation_capture_binding')
    audit_bytes = _encoded(row['audit_header'],32768)
    audit = dict(decode_record_header(audit_bytes))
    if (sha256(audit_bytes) != proof['audit_header_sha256']
            or store._cipher.open(chain['record_id'],'legacy-history-audit',audit_bytes,row['audit_ciphertext']) != AUDIT_BODY):
        raise DispatchStoreError('legacy_activation_audit_binding')
    require_complete_integrity_audit(audit,review_id=chain['record_id'],review_sha=proof['review_evidence_sha256'],head=head)
    if head['known_positions'] != proof['seed_icv']:
        raise DispatchStoreError('legacy_activation_prefix_coverage')
    return review


def _allocation_pause(store, chain, proof, review):
    rows = store._sql('SELECT name,record_id,unit_id,review_id,owner_key,active_owner_key,state,state_version,'
        'SUBSTRING(pause_header,1,8193) AS header,SUBSTRING(pause_ciphertext,1,513) AS ciphertext,'
        'resume_header,resume_ciphertext FROM `tabZATCA Legacy Allocation Hold` WHERE name=%s LOCK IN SHARE MODE NOWAIT',
        (proof['allocation_hold_id'],))
    if len(rows) != 1: raise DispatchStoreError('legacy_activation_pause_missing')
    row = rows[0]; encoded = _encoded(row['header'])
    pause = dict(decode_record_header(encoded)); validate_pause(pause)
    expected = dict(record_id=proof['allocation_hold_id'],unit_id=proof['unit_id'],review_id=chain['record_id'],
        owner_key=chain['owner_key'],review_evidence_sha256=proof['review_evidence_sha256'],
        unit_header_sha256=proof['unit_header_sha256'],last_icv=proof['seed_icv'],previous_hash=proof['seed_pih'])
    if (any(pause[key] != value for key,value in expected.items())
            or any(pause[key] != review[key] for key in ('owner_doctype','owner_name','company','environment',
                'seller_tax_id','certificate_sha256','public_key_sha256','source_unit','legacy_counter'))
            or any(row[key] != pause[key] for key in ('record_id','unit_id','review_id','owner_key'))
            or row['name'] != proof['allocation_hold_id'] or row['state'] != 'PAUSED'
            or type(row['state_version']) is not int or row['state_version'] != 0
            or row['active_owner_key'] != chain['owner_key'] or row['resume_header'] is not None or row['resume_ciphertext'] is not None
            or sha256(encoded) != proof['allocation_pause_sha256']
            or store._cipher.open(row['name'],PAUSE_DOMAIN,encoded,row['ciphertext']) != HOLD_BODY):
        raise DispatchStoreError('legacy_activation_pause_binding')
    counters = store._sql('SELECT active,last_issued_icv,last_invoice,last_invoice_doctype,company,issuing_unit,'
        'environment,counter_key FROM `tabZATCA ICV Counter` WHERE name=%s LOCK IN SHARE MODE NOWAIT',(pause['legacy_counter'],))
    if len(counters) != 1: raise DispatchStoreError('legacy_activation_counter_missing')
    counter = counters[0]
    if (type(counter['active']) is not int or counter['active'] != 0
            or type(counter['last_issued_icv']) not in (int,str) or str(counter['last_issued_icv']) != proof['seed_icv']
            or (counter['last_invoice'],counter['last_invoice_doctype']) != (review['source_name'],review['source_doctype'])
            or counter['company'] != review['company'] or counter['issuing_unit'] != review['source_unit']
            or counter['environment'] != 'Production' or counter['counter_key'] != pause['legacy_counter']):
        raise DispatchStoreError('legacy_activation_counter_binding')


def verify_current(store, chain, row):
    """Authenticate current continuity, without issuing an activation itself."""
    if (row['unit_name'] != row['unit_id'] or row['native_unit_id'] != row['unit_id']
            or row['active_epoch_id'] != chain['record_id'] or type(row['unit_version']) is not int
            or row['unit_version'] != 1 or type(row['epoch_number']) is not int
            or row['epoch_number'] != 1 or row['previous_epoch_chain'] is not None
            or chain['active'] != 1 or chain['active_owner_key'] != chain['owner_key']):
        raise DispatchStoreError('legacy_activation_selector')
    unit_bytes = _encoded(row['unit_header']); unit = dict(decode_record_header(unit_bytes))
    validate_legacy_unit_header(unit)
    if (any(unit[key] != chain[key] for key in ('owner_key','owner_doctype','owner_name','environment','seller_tax_id'))
            or unit['record_id'] != row['unit_id'] or unit['identity_key'] != row['unit_identity_key']
            or unit['initial_chain'] != row['initial_chain'] or unit['initial_epoch_key'] != row['initial_epoch_key']
            or unit['initial_epoch_key'] != row['epoch_certificate_key']
            or unit['initial_epoch_key'] != certificate_epoch_key(chain['environment'],chain['certificate_sha256'])
            or unit['initial_certificate_sha256'] != chain['certificate_sha256']
            or unit['initial_public_key_sha256'] != chain['public_key_sha256']
            or store._cipher.open(row['unit_id'],'egs-legacy-unit',unit_bytes,row['unit_ciphertext']) != UNIT_BODY):
        raise DispatchStoreError('legacy_activation_unit_binding')
    proof, review = _open_activation(store, chain, row=row)
    if review['company'] != unit['company']:
        raise DispatchStoreError('legacy_activation_company_binding')
    return proof


def open_activation(store, chain, *, row=None):
    """Authenticate retained continuity after a successor retires this epoch.

    No current Unit selector or active-owner status is inferred here. Current
    issuance must still use verify_current. The saved prefix, audit, allocator
    pause/counter and positive seed remain authenticated historical obligations.
    """
    return _open_activation(store, chain, row=row)[0]


def _open_activation(store, chain, *, row):
    if row is None:
        rows = store._sql('SELECT native_unit_id,epoch_number,previous_epoch_chain,epoch_certificate_key,'
            'SUBSTRING(activation_header,1,8193) AS activation_header,'
            'SUBSTRING(activation_ciphertext,1,8193) AS activation_ciphertext '
            'FROM `tabZATCA Issuing Chain` WHERE name=%s LOCK IN SHARE MODE NOWAIT', (chain['record_id'],))
        if len(rows) != 1:
            raise DispatchStoreError('legacy_activation_missing')
        row = rows[0]
    encoded = _encoded(row['activation_header']); proof = dict(decode_record_header(encoded))
    validate_activation(proof)
    expected = dict(record_id=chain['record_id'],unit_id=row['native_unit_id'],owner_key=chain['owner_key'],
        epoch_certificate_key=row['epoch_certificate_key'],
        certificate_sha256=chain['certificate_sha256'],public_key_sha256=chain['public_key_sha256'])
    if 'unit_header' in row:
        expected['unit_header_sha256'] = sha256(_encoded(row['unit_header']))
    if (chain['registration_kind'] != 'LEGACY_REVIEWED' or type(row['epoch_number']) is not int or row['epoch_number'] != 1
            or row['previous_epoch_chain'] is not None
            or any(proof[key] != value for key,value in expected.items()) or chain['state_version'] < proof['chain_version']
            or _counter(chain['last_icv'],zero=True) < _counter(proof['seed_icv'])
            or (chain['last_icv'] == proof['seed_icv'] and
                (chain['previous_hash'] != proof['seed_pih'] or chain['tail_issuance'] is not None))
            or (chain['last_icv'] != proof['seed_icv'] and chain['tail_issuance'] is None)):
        raise DispatchStoreError('legacy_activation_proof_binding')
    if chain['tail_issuance'] is not None:
        _identifier(chain['tail_issuance'])
    reason = store._cipher.open(chain['record_id'],DOMAIN,encoded,row['activation_ciphertext'])
    if sha256(reason) != proof['reason_sha256'] or reason_bytes(reason.decode()) != reason:
        raise DispatchStoreError('legacy_activation_reason')
    review = _retained_prefix(store,chain,proof)
    _allocation_pause(store,chain,proof,review)
    return proof, review
