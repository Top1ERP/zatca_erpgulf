"""Authenticated certificate-epoch activation at native issuing admission.

Historical original/receipt reads remain independent of current activation.
Initial envelopes retain their format; renewed epochs and same-certificate
legacy continuity use separate proofs. None is CA trust or fleet attestation.
"""

from datetime import datetime
import hashlib

from .chain_registration import reason_bytes
from .dispatch_record_codec import _identifier, encode_record_header, decode_record_header
from .dispatch_store import DispatchStoreError, _fingerprint
from .egs_unit_store import BODY as UNIT_BODY, validate_unit_header, unit_envelope_contract
from .invoice_xml_core import INITIAL_PREVIOUS_HASH


FIELDS = ('record_id','unit_id','unit_header_sha256','owner_key','epoch_certificate_key',
    'certificate_sha256','public_key_sha256','epoch_number','unit_version','chain_version',
    'seed_icv','seed_pih','activated_by','activated_at_utc','reason_sha256')


def validate_activation(header):
    if type(header) is not dict or set(header) != set(FIELDS):
        raise DispatchStoreError('epoch_activation_fields')
    _validate_activation_identity(header)
    if (header['record_id'] != header['unit_id'] or header['seed_icv'] != '0'
            or header['seed_pih'] != INITIAL_PREVIOUS_HASH
            or any(type(header[key]) is not int or header[key] != 1 for key in ('epoch_number','unit_version'))
            or type(header['chain_version']) is not int or not 1 <= header['chain_version'] < 2**31):
        raise DispatchStoreError('epoch_activation_initial_contract')
    return encode_record_header(header)


def _validate_activation_identity(header):
    """Shared syntax only; each origin keeps its own seed/epoch contract."""
    _identifier(header['record_id']); _identifier(header['unit_id'])
    for key in ('unit_header_sha256','owner_key','epoch_certificate_key','certificate_sha256','public_key_sha256','reason_sha256'):
        _fingerprint(header[key])
    actor = header['activated_by']
    if type(actor) is not str or not 0 < len(actor) <= 140 or actor != actor.strip() or actor == 'Guest' or any(ord(c)<32 for c in actor):
        raise DispatchStoreError('epoch_activation_actor')
    try:
        clock = datetime.strptime(header['activated_at_utc'], '%Y-%m-%dT%H:%M:%S.%f')
        valid = clock.strftime('%Y-%m-%dT%H:%M:%S.%f') == header['activated_at_utc']
    except (TypeError, ValueError): valid = False
    if not valid: raise DispatchStoreError('epoch_activation_clock')


def require_no_pending_requests(owner, runtime, store, chain_id, *, code):
    """Lock known scheduling custody; closed states are not invoice acceptance.

    Unassigned work may belong to this issuer, so it holds. Source permissions
    precede decrypting each claimable/incomplete request. No fleet/external
    worker or in-flight transport conclusion follows from an empty local set.
    """
    from .native_registration import _saved
    from .submission_intent import open_intent
    from .native_identity_inventory import require_range_engines
    _identifier(chain_id)
    require_range_engines(owner,('tabZATCA Submission Intent',))
    after = ''
    while True:
        rows = store._sql('SELECT name,source_doctype,source_name FROM `tabZATCA Submission Intent` '
            'WHERE name>%s AND (state IS NULL OR state NOT IN (\'COMPLETE\',\'RETIRED\')) '
            'ORDER BY name LIMIT 32 LOCK IN SHARE MODE NOWAIT',(after,))
        if not rows: return
        for row in rows:
            _saved(runtime,row['source_doctype'],row['source_name'],owner.actor)
            saved, header = open_intent(owner,row['name'],lock=True,allow_staged=True)
            if saved['state'] not in ('COMPLETE','RETIRED') and header.get('chain') in (None,chain_id):
                raise DispatchStoreError(code)
            after = _identifier(row['name'])


def active_epoch_proof(store, chain):
    """Current locking admission floor for newly registered logical units.

    Every native issuing admission needs an authenticated unit and activation.
    A flat registration is historical custody, not permission to issue. This
    helper never creates/adopts a unit or activates a registration automatically.
    """
    rows = store._sql('SELECT c.native_unit_id,c.epoch_number,c.previous_epoch_chain,c.epoch_certificate_key,'
        'SUBSTRING(c.activation_header,1,8193) AS activation_header,'
        'SUBSTRING(c.activation_ciphertext,1,8193) AS activation_ciphertext,'
        'u.name AS unit_name,u.record_id AS unit_id,u.identity_key AS unit_identity_key,'
        'u.initial_chain,u.initial_epoch_key,u.active_epoch_id,u.state_version AS unit_version,'
        'SUBSTRING(u.identity_header,1,8193) AS unit_header,'
        'SUBSTRING(u.identity_ciphertext,1,513) AS unit_ciphertext '
        'FROM `tabZATCA Issuing Chain` c LEFT JOIN `tabZATCA EGS Unit` u ON u.owner_key=c.owner_key '
        'WHERE c.name=%s LOCK IN SHARE MODE NOWAIT', (chain['record_id'],))
    if len(rows) != 1: raise DispatchStoreError('epoch_activation_storage')
    row = rows[0]
    if row['unit_id'] is None:
        raise DispatchStoreError('epoch_activation_unit_missing')
    if chain['registration_kind'] == 'LEGACY_REVIEWED':
        from .legacy_epoch_proof import verify_current
        return verify_current(store, chain, row)
    renewed = chain['registration_kind'] == 'RENEWED_CSID'
    if (row['unit_name'] != row['unit_id']
            or row['native_unit_id'] != row['unit_id'] or row['active_epoch_id'] != chain['record_id']
            or type(row['unit_version']) is not int or not 1 <= row['unit_version'] < 2**31
            or row['unit_version'] != row['epoch_number']
            or not renewed and (row['unit_id'] != chain['record_id'] or row['unit_version'] != 1
                or row['previous_epoch_chain'] is not None)
            or chain['active'] != 1 or chain['active_owner_key'] != chain['owner_key']):
        raise DispatchStoreError('epoch_activation_selector')
    if any(type(row[key]) is not str or not 0 < len(row[key]) <= 8192 for key in
            (('unit_header','unit_ciphertext') if renewed else
             ('unit_header','unit_ciphertext','activation_header','activation_ciphertext'))):
        raise DispatchStoreError('epoch_activation_envelope')
    unit = dict(decode_record_header(row['unit_header'].encode()))
    if renewed:
        _encoded, unit_domain, unit_body = unit_envelope_contract(unit)
    else:
        validate_unit_header(unit)
        unit_domain, unit_body = 'egs-unit', UNIT_BODY
    if (any(unit[key] != chain[key] for key in ('owner_key','owner_doctype','owner_name','environment','seller_tax_id'))
            or unit['record_id'] != row['unit_id']
            or unit['identity_key'] != row['unit_identity_key'] or unit['initial_chain'] != row['initial_chain']
            or unit['initial_epoch_key'] != row['initial_epoch_key']
            or not renewed and (unit['initial_chain'] != chain['record_id']
                or unit['initial_epoch_key'] != row['epoch_certificate_key']
                or unit['initial_certificate_sha256'] != chain['certificate_sha256']
                or unit['initial_public_key_sha256'] != chain['public_key_sha256']
                or unit['initial_intent_sha256'] != chain['registration_evidence_sha256'])
            or store._cipher.open(row['unit_id'],unit_domain,row['unit_header'].encode(),row['unit_ciphertext']) != unit_body):
        raise DispatchStoreError('epoch_activation_unit_binding')
    if renewed:
        from .renewal_activation_proof import verify_current
        return verify_current(store, chain, row, unit)
    proof = dict(decode_record_header(row['activation_header'].encode())); validate_activation(proof)
    expected = dict(record_id=chain['record_id'],unit_id=row['unit_id'],owner_key=chain['owner_key'],
        unit_header_sha256=hashlib.sha256(row['unit_header'].encode()).hexdigest(),
        epoch_certificate_key=row['epoch_certificate_key'],certificate_sha256=chain['certificate_sha256'],
        public_key_sha256=chain['public_key_sha256'])
    if any(proof[key] != value for key,value in expected.items()) or chain['state_version'] < proof['chain_version']:
        raise DispatchStoreError('epoch_activation_proof_binding')
    body = store._cipher.open(chain['record_id'],'egs-activation',row['activation_header'].encode(),row['activation_ciphertext'])
    if hashlib.sha256(body).hexdigest() != proof['reason_sha256'] or reason_bytes(body.decode('utf-8')) != body:
        raise DispatchStoreError('epoch_activation_reason')
    return proof
