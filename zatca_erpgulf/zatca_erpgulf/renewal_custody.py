"""Encrypted pending renewal material, separate from active owner credentials.

Only the owned renewal service uses this fixed table. It retains exact old
settings and a new key/CSR, never an OTP, active-epoch decision or remote claim.
"""

import base64
from dataclasses import dataclass
from datetime import datetime
import hashlib
import json
from types import MappingProxyType

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec

from .chain_registration import reason_bytes
from .credential_identity import claimed_egs_identity_key, declared_egs_identity_key
from .credential_material import NATIVE_CREDENTIAL_FIELDS, CredentialOwner, authorization_for_owner, owner_kind_for_binding
from .credential_snapshot import _bind_material, authentication_certificate_der
from .csr_draft import _configuration
from .csr_template import CSR_LABELS, csr_attributes, encode_customoid
from .dispatch_record_codec import DispatchRecordError, _identifier, encode_record_header, decode_record_header
from .dispatch_store import DispatchStore, _fingerprint
from .native_legacy_consumers import require_range_engines
from .response_json import parse_wire_response


TABLE = '`tabZATCA CSID Renewal`'
OLD_FIELDS = (*NATIVE_CREDENTIAL_FIELDS, 'custom_csr_config')
MAX_BYTES = 4 * 1024 * 1024
MAX_CIPHERTEXT = 3 + 4 * ((MAX_BYTES + 30) // 3)
FIELDS = ('record_id', 'owner_key', 'old_chain', 'owner_doctype', 'owner_name', 'company',
    'environment', 'seller_tax_id', 'egs_identity_key', 'old_certificate_sha256', 'old_public_key_sha256',
    'old_material_sha256', 'new_public_key_sha256', 'csr_sha256', 'configuration_sha256', 'base_url_sha256',
    'reason_sha256', 'payload_sha256', 'created_by', 'created_at_utc', 'http_method')
INDEX_FIELDS = ('record_id', 'owner_key', 'old_chain', 'environment', 'egs_identity_key',
    'old_certificate_sha256', 'new_public_key_sha256', 'csr_sha256')
PAUSE_FIELDS = ('record_id', 'old_chain', 'owner_key', 'preparation_sha256', 'last_icv',
    'previous_hash', 'tail_issuance', 'chain_version', 'paused_by', 'paused_at_utc')
CANCEL_FIELDS = ('record_id', 'old_chain', 'owner_key', 'preparation_sha256', 'pause_sha256',
    'chain_version', 'cancelled_by', 'cancelled_at_utc')
PAUSE_BODY = b'zatca-renewal-local-pause/v1'
CANCEL_BODY = b'zatca-renewal-cancelled-before-request/v1'


class RenewalCustodyError(DispatchRecordError):
    pass


def sha256(value):
    return hashlib.sha256(value).hexdigest()


def _json(value):
    try:
        encoded = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':'), allow_nan=False).encode('utf-8')
    except (ValueError, TypeError, UnicodeError):
        raise RenewalCustodyError('renewal_payload_encoding') from None
    if not 0 < len(encoded) <= MAX_BYTES:
        raise RenewalCustodyError('renewal_payload_size')
    return encoded


def old_material(values):
    if set(values) != set(OLD_FIELDS):
        raise RenewalCustodyError('renewal_old_fields')
    if any(value is not None and (type(value) is not str or len(value) > 512 * 1024) for value in values.values()):
        raise RenewalCustodyError('renewal_old_material_size')
    return _json(values)


def encode_payload(old, private_key, csr, reason):
    old_material(old)
    if (type(private_key) is not str or not 0 < len(private_key) <= 65536
            or type(csr) is not bytes or not 0 < len(csr) <= 65536):
        raise RenewalCustodyError('renewal_new_material_size')
    reason_bytes(reason)
    return _json(dict(old=old, new_private_key=private_key, csr=base64.b64encode(csr).decode(), reason=reason))


def validate_header(header):
    if type(header) is not dict or set(header) != set(FIELDS):
        raise RenewalCustodyError('renewal_header_fields')
    for field in ('record_id', 'old_chain'):
        _identifier(header[field])
    for field in FIELDS:
        if field.endswith('_sha256') or field in ('owner_key', 'egs_identity_key'):
            _fingerprint(header[field])
    from .native_dispatch import owner_key
    from .native_registration import _name
    for field in ('owner_name', 'company', 'seller_tax_id', 'created_by'):
        _name(header[field])
    if (header['owner_doctype'] not in ('Company', 'ZATCA Multiple Setting')
            or header['environment'] not in CSR_LABELS or header['http_method'] != 'PATCH'
            or header['record_id'] == header['old_chain']
            or header['owner_key'] != owner_key(header['owner_doctype'], header['owner_name'], header['environment'])):
        raise RenewalCustodyError('renewal_header_binding')
    try:
        clock = datetime.strptime(header['created_at_utc'], '%Y-%m-%dT%H:%M:%S.%f')
        valid = clock.strftime('%Y-%m-%dT%H:%M:%S.%f') == header['created_at_utc']
    except (ValueError, TypeError):
        valid = False
    if not valid:
        raise RenewalCustodyError('renewal_header_clock')
    return encode_record_header(header)


@dataclass(frozen=True, repr=False)
class RenewalMaterial:
    old: object
    private_key: str
    csr: bytes
    reason: str

    def __reduce_ex__(self, protocol):
        raise TypeError('renewal_material_not_serializable')


def open_payload(header, payload):
    """Authenticate shape and local material bindings, without signing authority."""
    if type(payload) is not bytes or not 0 < len(payload) <= MAX_BYTES or sha256(payload) != header['payload_sha256']:
        raise RenewalCustodyError('renewal_payload_binding')
    failed = False
    try:
        value = parse_wire_response(payload)
        if set(value) != {'old', 'new_private_key', 'csr', 'reason'} or _json(value) != payload:
            raise ValueError
        old = value['old']; encoded_old = old_material(old)
        csr = base64.b64decode(value['csr'], validate=True)
        if encode_payload(old, value['new_private_key'], csr, value['reason']) != payload:
            raise ValueError
        configuration = old['custom_csr_config']; values = _configuration(configuration)
        if (sha256(encoded_old) != header['old_material_sha256']
                or sha256(reason_bytes(value['reason'])) != header['reason_sha256']
                or sha256(csr) != header['csr_sha256'] or sha256(configuration.encode()) != header['configuration_sha256']
                or values['csr.organization.identifier'] != header['seller_tax_id'] or values['csr.country.name'] != 'SA'
                or declared_egs_identity_key(header['environment'], header['seller_tax_id'], values['csr.serial.number']) != header['egs_identity_key']):
            raise ValueError
        kind = owner_kind_for_binding(header['company'],header['owner_doctype'],header['owner_name'])
        owner = CredentialOwner(header['company'], header['owner_doctype'], header['owner_name'], kind, old)
        auth = authorization_for_owner(owner, 'production')
        certificate_text = base64.b64encode(authentication_certificate_der(auth.header)).decode()
        bound = _bind_material(owner, 'production', certificate_text)
        if (sha256(bound.certificate_der) != header['old_certificate_sha256']
                or sha256(bound.public_key_der) != header['old_public_key_sha256']
                or claimed_egs_identity_key(bound.certificate, header['environment']) != header['egs_identity_key']):
            raise ValueError
        key = serialization.load_pem_private_key(value['new_private_key'].encode(), password=None)
        request = x509.load_pem_x509_csr(csr)
        public = request.public_key()
        options = (serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo)
        subject, signing_label, alternative = csr_attributes(values, encode_customoid(CSR_LABELS[header['environment']]))
        if (not isinstance(key, ec.EllipticCurvePrivateKey) or key.curve.name != 'secp256k1'
                or not isinstance(public, ec.EllipticCurvePublicKey) or public.curve.name != 'secp256k1'
                or not request.is_signature_valid or not isinstance(request.signature_hash_algorithm, hashes.SHA256)
                or request.public_bytes(serialization.Encoding.PEM) != csr
                or key.public_key().public_bytes(*options) != public.public_bytes(*options)
                or sha256(public.public_bytes(*options)) != header['new_public_key_sha256']
                or header['new_public_key_sha256'] == header['old_public_key_sha256']
                or request.subject != subject or len(request.extensions) != 2
                or request.extensions.get_extension_for_oid(signing_label.oid).value != signing_label
                or request.extensions.get_extension_for_class(x509.SubjectAlternativeName).value != alternative
                or any(extension.critical for extension in request.extensions)):
            raise ValueError
    except Exception:
        failed = True
    if failed:
        raise RenewalCustodyError('renewal_material_binding')
    return RenewalMaterial(MappingProxyType(old), value['new_private_key'], csr, value['reason'])


class RenewalStore(DispatchStore):
    def __init__(self, owner):
        super().__init__(owner.database, storage_namespace=owner.storage_namespace,
            cipher=owner.cipher, owner_check=owner.owner_current)
        require_range_engines(owner, ('tabZATCA CSID Renewal',))
        columns = self._sql('SELECT COLUMN_NAME AS column_name,DATA_TYPE AS data_type,'
            'CHARACTER_MAXIMUM_LENGTH AS capacity FROM information_schema.columns '
            'WHERE table_schema=DATABASE() AND table_name=%s', ('tabZATCA CSID Renewal',))
        found = {row['column_name']: row for row in columns}
        if any(found.get(field, {}).get('data_type') != 'longtext' for field in ('preparation_header', 'preparation_ciphertext',
                'pause_header', 'pause_ciphertext', 'cancel_header', 'cancel_ciphertext')):
            raise RenewalCustodyError('renewal_storage_columns')
        for field in (*INDEX_FIELDS, 'pending_owner_key', 'state'):
            column = found.get(field, {})
            if column.get('data_type') not in ('char', 'varchar') or type(column.get('capacity')) is not int or column['capacity'] < 64:
                raise RenewalCustodyError('renewal_storage_columns')
        indexes = self._sql('SELECT INDEX_NAME AS index_name,NON_UNIQUE AS non_unique,SEQ_IN_INDEX AS position,'
            'COLUMN_NAME AS column_name,SUB_PART AS prefix FROM information_schema.statistics '
            'WHERE table_schema=DATABASE() AND table_name=%s', ('tabZATCA CSID Renewal',))
        for field in ('record_id', 'pending_owner_key'):
            if not any(row['column_name'] == field and row['non_unique'] == 0 and row['position'] == 1 and row['prefix'] is None
                    and sum(other['index_name'] == row['index_name'] for other in indexes) == 1 for row in indexes):
                raise RenewalCustodyError('renewal_storage_index')

    def pending(self, owner_key, *, allow_paused=False):
        """Current owner-row lock in the service serializes this unique slot."""
        return self._pending(owner_key, ('CSR_READY', 'PAUSED_LOCAL') if allow_paused else ('CSR_READY',))

    def exchange_pending(self, owner_key):
        """Remote-step custody is separate from pre-request pause/cancellation."""
        return self._pending(owner_key, ('PAUSED_LOCAL', 'RENEWAL_PENDING', 'RENEWAL_RESPONSE',
            'RENEWAL_CCSID_READY', 'RENEWAL_FINAL_PENDING', 'RENEWAL_FINAL_RESPONSE', 'RENEWAL_FINAL_READY'))

    def _pending(self, owner_key, states):
        with self._operation():
            _fingerprint(owner_key)
            rows = self._sql('SELECT '+','.join(INDEX_FIELDS)+',pending_owner_key,state,'
                'SUBSTRING(preparation_header,1,32769) AS header,SUBSTRING(preparation_ciphertext,1,%s) AS ciphertext '
                'FROM '+TABLE+' WHERE pending_owner_key=%s LIMIT 2 FOR UPDATE NOWAIT', (MAX_CIPHERTEXT + 1, owner_key))
            if not rows:
                self.require_closed_history(owner_key)
                return None
            if len(rows) != 1:
                raise RenewalCustodyError('renewal_pending_ambiguous')
            row = rows[0]; encoded = row['header'].encode('utf-8')
            header = dict(decode_record_header(encoded)); validate_header(header)
            if (row['pending_owner_key'] != owner_key or row['state'] not in states
                    or any(row[field] != header[field] for field in INDEX_FIELDS)
                    or len(row['ciphertext']) > MAX_CIPHERTEXT):
                raise RenewalCustodyError('renewal_pending_binding')
            payload = self._cipher.open(header['record_id'], 'csid-renewal', encoded, row['ciphertext'])
            return MappingProxyType(header), open_payload(header, payload)

    def require_closed_history(self, owner_key):
        """A missing pending pointer is not permission to replace unknown work.

        Local cancellations are rare; bound retained metadata, never reread all
        historic private-key payloads. This authenticates the recorded closure,
        not perpetual integrity of every cancelled payload byte.
        """
        rows = self._sql('SELECT name,record_id,owner_key,old_chain,pending_owner_key,state,candidate_epoch_id,'
            'SUBSTRING(preparation_header,1,32769) AS preparation_header,'
            'SUBSTRING(pause_header,1,8193) AS pause_header,SUBSTRING(pause_ciphertext,1,513) AS pause_ciphertext,'
            'SUBSTRING(cancel_header,1,8193) AS cancel_header,SUBSTRING(cancel_ciphertext,1,513) AS cancel_ciphertext '
            'FROM '+TABLE+' WHERE owner_key=%s ORDER BY name LIMIT 65 LOCK IN SHARE MODE NOWAIT', (owner_key,))
        if len(rows) > 64:
            raise RenewalCustodyError('renewal_closed_history_limit')
        for row in rows:
            if (row['state'] not in ('CANCELLED_LOCAL', 'ACTIVATED_LOCAL')
                    or row['pending_owner_key'] is not None or row['name'] != row['record_id']):
                raise RenewalCustodyError('renewal_unclosed_history')
            header = dict(decode_record_header(row['preparation_header'].encode()))
            validate_header(header)
            if any(header[field] != row[field] for field in ('record_id', 'old_chain', 'owner_key')):
                raise RenewalCustodyError('renewal_closed_history_binding')
            pause = self.open_transition(row, header, 'pause')
            if row['state'] == 'ACTIVATED_LOCAL':
                from .renewal_activation_proof import open_activation
                candidate = self.lock_recorded_chain(_identifier(row['candidate_epoch_id']), owner_key)
                proof = open_activation(self, candidate)
                if (proof['renewal_id'] != row['record_id'] or proof['previous_chain'] != row['old_chain']
                        or proof['preparation_sha256'] != sha256(encode_record_header(header))
                        or any(proof['old_' + key] != pause[key] for key in ('last_icv', 'previous_hash', 'tail_issuance'))
                        or any(row[key] not in (None, '') for key in ('cancel_header', 'cancel_ciphertext'))):
                    raise RenewalCustodyError('renewal_activated_history_binding')
                continue
            cancelled = self.open_transition(row, header, 'cancel')
            if (cancelled['pause_sha256'] != sha256(encode_record_header(pause))
                    or cancelled['chain_version'] <= pause['chain_version']):
                raise RenewalCustodyError('renewal_closed_pause_binding')

    def transition_row(self, record_id):
        _identifier(record_id)
        rows = self._sql('SELECT state,pending_owner_key,'
            'SUBSTRING(pause_header,1,8193) AS pause_header,SUBSTRING(pause_ciphertext,1,513) AS pause_ciphertext,'
            'SUBSTRING(cancel_header,1,8193) AS cancel_header,SUBSTRING(cancel_ciphertext,1,513) AS cancel_ciphertext '
            'FROM '+TABLE+' WHERE name=%s FOR UPDATE NOWAIT', (record_id,))
        if len(rows) != 1:
            raise RenewalCustodyError('renewal_transition_missing')
        return rows[0]

    def open_transition(self, row, preparation, kind):
        """Authenticate a small immutable local transition under its own domain."""
        from .native_registration import _name
        from .dispatch_store import _counter
        if kind not in ('pause', 'cancel'):
            raise RenewalCustodyError('renewal_transition_kind')
        encoded = row[kind+'_header']
        ciphertext = row[kind+'_ciphertext']
        if type(encoded) is not str or not 0 < len(encoded) <= 8192 or type(ciphertext) is not str or len(ciphertext) > 512:
            raise RenewalCustodyError('renewal_transition_size')
        raw = encoded.encode(); header = dict(decode_record_header(raw))
        if (set(header) != set(PAUSE_FIELDS if kind == 'pause' else CANCEL_FIELDS)
                or any(header[field] != preparation[field] for field in ('record_id', 'old_chain', 'owner_key'))
                or header['preparation_sha256'] != sha256(encode_record_header(dict(preparation)))
                or type(header['chain_version']) is not int or not 1 <= header['chain_version'] < 2**31):
            raise RenewalCustodyError('renewal_transition_binding')
        actor, stamp = ('paused_by', 'paused_at_utc') if kind == 'pause' else ('cancelled_by', 'cancelled_at_utc')
        _name(header[actor])
        if header[actor] == 'Guest':
            raise RenewalCustodyError('renewal_transition_actor')
        try:
            clock = datetime.strptime(header[stamp], '%Y-%m-%dT%H:%M:%S.%f')
            valid = clock.strftime('%Y-%m-%dT%H:%M:%S.%f') == header[stamp]
        except (ValueError, TypeError): valid = False
        if not valid:
            raise RenewalCustodyError('renewal_transition_clock')
        if kind == 'pause':
            _counter(header['last_icv'], zero=True); _name(header['previous_hash'])
            if header['tail_issuance'] is not None: _identifier(header['tail_issuance'])
        else: _fingerprint(header['pause_sha256'])
        if self._cipher.open(header['record_id'], 'renewal-'+kind, raw, ciphertext) != (PAUSE_BODY if kind == 'pause' else CANCEL_BODY):
            raise RenewalCustodyError('renewal_transition_payload')
        return header

    def stage(self, header, payload):
        with self._operation():
            encoded = validate_header(header); open_payload(header, payload)
            encrypted = self._cipher.seal(header['record_id'], 'csid-renewal', encoded, payload)
            clock = datetime.strptime(header['created_at_utc'], '%Y-%m-%dT%H:%M:%S.%f')
            values = {field: header[field] for field in INDEX_FIELDS}
            values.update(name=header['record_id'], pending_owner_key=header['owner_key'], state='CSR_READY',
                preparation_header=encoded.decode(), preparation_ciphertext=encrypted,
                owner=header['created_by'], modified_by=header['created_by'], creation=clock, modified=clock, docstatus=0)
            self._insert(TABLE, values)
