"""Authenticated local successor activation, independent of current credentials.

An activation retains the previous generated head, exact candidate registration
and local delivery review. New CSID genesis does not overwrite the predecessor.
The fixed seed follows the per-CSID interpretation documented in
docs/zatca_unification/CSID_COUNTER_EPOCHS.md; it is not a CA or fleet attestation.
"""

from datetime import datetime

from .chain_registration import reason_bytes
from .dispatch_record_codec import _identifier, encode_record_header, decode_record_header
from .dispatch_store import DispatchStoreError, _fingerprint, _counter
from .invoice_xml_core import INITIAL_PREVIOUS_HASH
from .renewal_custody import sha256


DOMAIN = 'egs-renewal-activation'
SEED_POLICY = 'NEW_CSID_FIRST_DOCUMENT_V1'
FIELDS = (
    'record_id', 'unit_id', 'owner_key', 'unit_header_sha256',
    'epoch_certificate_key', 'certificate_sha256', 'public_key_sha256',
    'epoch_number', 'unit_version', 'chain_version', 'seed_icv', 'seed_pih',
    'activated_by', 'activated_at_utc', 'reason_sha256', 'previous_chain',
    'previous_activation_sha256', 'registration_sha256', 'renewal_id',
    'preparation_sha256', 'old_chain_version', 'old_last_icv',
    'old_previous_hash', 'old_tail_issuance', 'post_material_sha256',
    'delivery_review_sha256', 'seed_policy',
)


def validate_activation(header):
    if type(header) is not dict or set(header) != set(FIELDS):
        raise DispatchStoreError('renewal_activation_fields')
    for key in ('record_id', 'unit_id', 'previous_chain', 'renewal_id'):
        _identifier(header[key])
    if header['old_tail_issuance'] is not None:
        _identifier(header['old_tail_issuance'])
    for key in FIELDS:
        if key.endswith('_sha256') or key in ('owner_key', 'epoch_certificate_key'):
            _fingerprint(header[key])
    _counter(header['old_last_icv'], zero=True)
    if (
        header['record_id'] in (header['unit_id'], header['previous_chain'], header['renewal_id'])
        or header['seed_icv'] != '0' or header['seed_pih'] != INITIAL_PREVIOUS_HASH
        or header['seed_policy'] != SEED_POLICY
        or any(type(header[key]) is not int or not minimum <= header[key] < 2**31
            for key, minimum in (('epoch_number', 2), ('unit_version', 2),
                ('chain_version', 1), ('old_chain_version', 1)))
        or header['unit_version'] != header['epoch_number']
    ):
        raise DispatchStoreError('renewal_activation_binding')
    for key in ('activated_by', 'old_previous_hash'):
        value = header[key]
        if type(value) is not str or not 0 < len(value) <= 140 or value != value.strip() or any(ord(c) < 32 for c in value):
            raise DispatchStoreError('renewal_activation_identity')
    if header['activated_by'] == 'Guest':
        raise DispatchStoreError('renewal_activation_actor')
    try:
        clock = datetime.strptime(header['activated_at_utc'], '%Y-%m-%dT%H:%M:%S.%f')
        valid = clock.strftime('%Y-%m-%dT%H:%M:%S.%f') == header['activated_at_utc']
    except (TypeError, ValueError):
        valid = False
    if not valid:
        raise DispatchStoreError('renewal_activation_clock')
    return encode_record_header(header)


def validate_delivery_review(review, proof):
    """Read V1/V2 custody, V3 prefix/tail and V4 distinct correction counts."""
    fields = {'originals', 'requests', 'inventory_sha256', 'chain_version', 'scope'}
    if type(review) is not dict:
        raise DispatchStoreError('renewal_activation_delivery_binding')
    version = review.get('scope')
    if version in ('LOCKED_NATIVE_CUSTODY_V2', 'LOCKED_LEGACY_AND_NATIVE_CUSTODY_V3', 'LOCKED_LEGACY_AND_NATIVE_CUSTODY_V4'):
        fields |= {'corrected_rejections_closed', 'dispositions_sha256'}
        if version in ('LOCKED_LEGACY_AND_NATIVE_CUSTODY_V3', 'LOCKED_LEGACY_AND_NATIVE_CUSTODY_V4'):
            fields |= {'native_originals', 'legacy_originals', 'legacy_attempts',
                'legacy_dispositions_sha256', 'legacy_review_id'}
            if version == 'LOCKED_LEGACY_AND_NATIVE_CUSTODY_V4':
                fields.add('legacy_corrected_rejections_closed')
    elif version != 'LOCKED_NATIVE_CUSTODY_V1':
        raise DispatchStoreError('renewal_activation_delivery_binding')
    if (
        set(review) != fields or review['originals'] != proof['old_last_icv']
        or type(review['chain_version']) is not int or review['chain_version'] + 1 != proof['old_chain_version']
    ):
        raise DispatchStoreError('renewal_activation_delivery_binding')
    count = _counter(review['originals'], zero=True)
    _counter(review['requests'], zero=True)
    _fingerprint(review['inventory_sha256'])
    if version in ('LOCKED_LEGACY_AND_NATIVE_CUSTODY_V3', 'LOCKED_LEGACY_AND_NATIVE_CUSTODY_V4'):
        native = _counter(review['native_originals'], zero=True)
        legacy = _counter(review['legacy_originals'])
        if (native + legacy != count or _counter(review['legacy_attempts']) < legacy
                or review['legacy_review_id'] != proof['previous_chain']):
            raise DispatchStoreError('renewal_activation_delivery_binding')
        _identifier(review['legacy_review_id'])
        _fingerprint(review['legacy_dispositions_sha256'])
        if (version == 'LOCKED_LEGACY_AND_NATIVE_CUSTODY_V4'
                and _counter(review['legacy_corrected_rejections_closed']) > legacy):
            raise DispatchStoreError('renewal_activation_delivery_binding')
        count = native
    if version != 'LOCKED_NATIVE_CUSTODY_V1':
        if _counter(review['corrected_rejections_closed'], zero=True) > count:
            raise DispatchStoreError('renewal_activation_delivery_binding')
        _fingerprint(review['dispositions_sha256'])


def open_activation(store, chain):
    """Open this immutable proof, even after a later successor deactivates it."""
    rows = store._sql(
        'SELECT native_unit_id,epoch_number,previous_epoch_chain,epoch_certificate_key,'
        'SUBSTRING(activation_header,1,8193) AS header,'
        'SUBSTRING(activation_ciphertext,1,32769) AS ciphertext '
        'FROM `tabZATCA Issuing Chain` WHERE name=%s LOCK IN SHARE MODE NOWAIT',
        (chain['record_id'],),
    )
    if len(rows) != 1:
        raise DispatchStoreError('renewal_activation_missing')
    row = rows[0]
    if (
        type(row['header']) is not str or not 0 < len(row['header']) <= 8192
        or type(row['ciphertext']) is not str or not 0 < len(row['ciphertext']) <= 32768
    ):
        raise DispatchStoreError('renewal_activation_envelope')
    encoded = row['header'].encode()
    proof = dict(decode_record_header(encoded))
    validate_activation(proof)
    if (
        any(proof[key] != chain[key] for key in
            ('record_id', 'owner_key', 'certificate_sha256', 'public_key_sha256'))
        or proof['unit_id'] != row['native_unit_id']
        or proof['epoch_number'] != row['epoch_number']
        or proof['previous_chain'] != row['previous_epoch_chain']
        or proof['epoch_certificate_key'] != row['epoch_certificate_key']
        or chain['registration_kind'] != 'RENEWED_CSID'
        or chain['state_version'] < proof['chain_version']
    ):
        raise DispatchStoreError('renewal_activation_chain_binding')
    body = store._cipher.open(chain['record_id'], DOMAIN, encoded, row['ciphertext'])
    # The public proof binds the structured body; no current secret or remote
    # acceptance flag is inferred from a mutable chain/renewal status.
    data = dict(decode_record_header(body))
    if set(data) != {'reason', 'delivery_review'} or type(data['delivery_review']) is not str:
        raise DispatchStoreError('renewal_activation_body')
    review = decode_record_header(data['delivery_review'].encode())
    validate_delivery_review(dict(review), proof)
    if (
        sha256(reason_bytes(data['reason'])) != proof['reason_sha256']
        or sha256(encode_record_header(dict(review))) != proof['delivery_review_sha256']
    ):
        raise DispatchStoreError('renewal_activation_body_binding')
    return proof


def verify_current(store, chain, row, unit):
    """Constant-depth admission: authenticate this transition and its parent.

    Prior transitions were admitted before sealing this proof. Their immutable
    envelope digest is retained here; invoice issuance need not walk every past
    epoch or reparse historical certificates on each document.
    """
    from .renewal_epoch import validate_epoch_header, BODY

    proof = open_activation(store, chain)
    registrations = store._sql(
        'SELECT SUBSTRING(registration_header,1,8193) AS header,'
        'SUBSTRING(registration_ciphertext,1,513) AS ciphertext '
        'FROM `tabZATCA Issuing Chain` WHERE name=%s LOCK IN SHARE MODE NOWAIT',
        (chain['record_id'],),
    )
    if len(registrations) != 1:
        raise DispatchStoreError('renewal_activation_registration')
    registration = registrations[0]
    if type(registration['header']) is not str or not 0 < len(registration['header']) <= 8192:
        raise DispatchStoreError('renewal_activation_registration')
    encoded = registration['header'].encode()
    registered = dict(decode_record_header(encoded))
    validate_epoch_header(registered)
    if (
        sha256(encoded) != proof['registration_sha256']
        or sha256(encoded + BODY) != chain['registration_evidence_sha256']
        or store._cipher.open(chain['record_id'], 'egs-renewal-epoch', encoded, registration['ciphertext']) != BODY
        or any(registered[key] != proof[key] for key in
            ('record_id', 'unit_id', 'owner_key', 'epoch_number', 'epoch_certificate_key',
             'certificate_sha256', 'public_key_sha256', 'renewal_id', 'preparation_sha256',
             'unit_header_sha256', 'old_last_icv', 'old_previous_hash', 'old_tail_issuance'))
        or registered['previous_chain'] != proof['previous_chain']
        or registered['parent_activation_sha256'] != proof['previous_activation_sha256']
        or registered['unit_version'] + 1 != proof['unit_version']
        or registered['company'] != unit['company']
        or any(registered[key] != chain[key] for key in
            ('owner_doctype', 'owner_name', 'environment', 'seller_tax_id'))
        or proof['unit_header_sha256'] != sha256(row['unit_header'].encode())
        or proof['unit_version'] != row['unit_version']
    ):
        raise DispatchStoreError('renewal_activation_registration_binding')
    flows = store._sql(
        'SELECT name,old_chain,owner_key,pending_owner_key,state,candidate_epoch_id,'
        'renewal_attempt,final_attempt,SUBSTRING(preparation_header,1,32769) AS preparation_header '
        'FROM `tabZATCA CSID Renewal` WHERE name=%s LOCK IN SHARE MODE NOWAIT',
        (proof['renewal_id'],),
    )
    if len(flows) != 1:
        raise DispatchStoreError('renewal_activation_flow_missing')
    flow = flows[0]
    if (
        flow['name'] != proof['renewal_id'] or flow['old_chain'] != proof['previous_chain']
        or flow['owner_key'] != proof['owner_key'] or flow['pending_owner_key'] is not None
        or flow['state'] != 'ACTIVATED_LOCAL' or flow['candidate_epoch_id'] != chain['record_id']
        or (flow['final_attempt'] or flow['renewal_attempt']) != registered['renewal_attempt']
        or type(flow['preparation_header']) is not str or not 0 < len(flow['preparation_header']) <= 32768
        or sha256(flow['preparation_header'].encode()) != proof['preparation_sha256']
    ):
        raise DispatchStoreError('renewal_activation_flow_binding')
    parent = store.lock_recorded_chain(proof['previous_chain'], chain['owner_key'])
    previous = store._sql(
        'SELECT native_unit_id,epoch_number,renewal_hold,'
        'SUBSTRING(activation_header,1,8193) AS header,'
        'SUBSTRING(activation_ciphertext,1,32769) AS ciphertext '
        'FROM `tabZATCA Issuing Chain` WHERE name=%s LOCK IN SHARE MODE NOWAIT',
        (parent['record_id'],),
    )[0]
    if (
        type(previous['header']) is not str or not 0 < len(previous['header']) <= 8192
        or sha256(previous['header'].encode()) != proof['previous_activation_sha256']
        or parent['active'] != 0 or parent['active_owner_key'] is not None
        or previous['native_unit_id'] != proof['unit_id']
        or type(previous['epoch_number']) is not int or previous['epoch_number'] + 1 != proof['epoch_number']
        or previous['renewal_hold'] != proof['renewal_id']
        or parent['state_version'] < proof['old_chain_version']
        or any(parent[key] != proof['old_' + key] for key in ('last_icv', 'previous_hash', 'tail_issuance'))
        or parent['certificate_sha256'] != registered['old_certificate_sha256']
        or parent['public_key_sha256'] != registered['old_public_key_sha256']
    ):
        raise DispatchStoreError('renewal_activation_parent_binding')
    parent_header = dict(decode_record_header(previous['header'].encode()))
    if parent['registration_kind'] == 'RENEWED_CSID':
        open_activation(store, parent)
    elif parent['registration_kind'] == 'LEGACY_REVIEWED':
        from .legacy_epoch_proof import open_activation as open_legacy_activation
        parent_header = open_legacy_activation(store, parent)
    else:
        from .epoch_activation import validate_activation as validate_initial
        validate_initial(parent_header)
        parent_body = store._cipher.open(parent['record_id'], 'egs-activation',
            previous['header'].encode(), previous['ciphertext'])
        if sha256(parent_body) != parent_header['reason_sha256'] or reason_bytes(parent_body.decode()) != parent_body:
            raise DispatchStoreError('renewal_activation_parent_proof')
    if (any(parent_header[key] != parent[key] for key in ('record_id', 'owner_key', 'certificate_sha256', 'public_key_sha256'))
            or parent_header['unit_id'] != proof['unit_id']
            or parent_header['unit_header_sha256'] != proof['unit_header_sha256']):
        raise DispatchStoreError('renewal_activation_parent_proof')
    return proof
