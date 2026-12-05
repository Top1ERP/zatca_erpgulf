"""Frozen recovery-review request, distinct from an old HTTP receipt or issue.

The JSON envelope is new; its XML is the exact captured original. Preparing it
cannot establish whether a previous request was sent, accepted or rejected.
"""

from datetime import datetime
import hashlib

from .chain_registration import reason_bytes
from .dispatch_record_codec import _identifier, encode_record_header, MAX_PAYLOAD_BYTES
from .dispatch_store import _counter, _fingerprint, ENDPOINTS, DispatchStoreError
from .legacy_history_capture_codec import _name
from .local_integrity_evidence import PROFILE as INTEGRITY_PROFILE, PREHASHED, REHASHED
from .native_response import _original
from .issuance_candidate import _invoice_classification


PROFILE = 'RECOVERY_FROM_CAPTURE_V1'
DOMAIN = 'legacy-delivery-review'
DOCTYPE = 'ZATCA Legacy Delivery Review'
TABLE = '`tab'+DOCTYPE+'`'
INDEX_FIELDS = ('record_id', 'delivery_key', 'invoice_key', 'unit_id', 'review_id', 'page_id',
    'company', 'source_doctype', 'source_name', 'environment', 'invoice_uuid', 'icv', 'artifact_sha256', 'xml_sha256',
    'initial_outcome')
FIELDS = {*INDEX_FIELDS, 'profile', 'initial_outcome', 'file_id', 'owner_key', 'owner_doctype', 'owner_name',
    'seller_tax_id', 'source_unit', 'source_docstatus', 'review_evidence_sha256', 'capture_page_sha256',
    'unit_header_sha256', 'certificate_sha256', 'public_key_sha256', 'invoice_hash', 'previous_hash',
    'endpoint', 'base_url_sha256', 'integrity_profile', 'signature_profile',
    'created_by', 'created_at_utc', 'reason_sha256'}


def sha(value):
    return hashlib.sha256(value).hexdigest()


def captured_endpoint(xml):
    _code, indicator = _invoice_classification(xml)
    return ENDPOINTS[1] if indicator.startswith('01') else ENDPOINTS[0]


def delivery_key(unit_id, invoice_uuid, icv):
    _identifier(unit_id); _identifier(invoice_uuid); _counter(icv)
    return sha(b'legacy-delivery-review/v1\0'+unit_id.encode()+b'\0'+invoice_uuid.encode()+b'\0'+icv.encode())


def invoice_key(environment, invoice_uuid):
    if environment not in ('Sandbox', 'Simulation', 'Production'):
        raise DispatchStoreError('legacy_delivery_environment')
    _identifier(invoice_uuid)
    return sha(b'legacy-delivery-invoice/v1\0'+environment.encode()+b'\0'+invoice_uuid.encode())


def validate_header(header):
    if type(header) is not dict or set(header) != FIELDS:
        raise DispatchStoreError('legacy_delivery_header_fields')
    for field in ('record_id', 'unit_id', 'review_id', 'page_id', 'invoice_uuid'):
        _identifier(header[field])
    for field in FIELDS:
        if field.endswith('_sha256') or field in ('delivery_key', 'invoice_key', 'owner_key'):
            _fingerprint(header[field])
    for field in ('file_id', 'company', 'owner_name', 'seller_tax_id', 'source_name', 'source_unit',
            'invoice_hash', 'previous_hash', 'created_by'):
        _name(header[field])
    if (header['profile'] != PROFILE or header['initial_outcome'] != 'UNCONFIRMED'
            or header['source_doctype'] not in ('Sales Invoice', 'POS Invoice')
            or header['owner_doctype'] not in ('Company', 'ZATCA Multiple Setting')
            or header['endpoint'] not in ENDPOINTS or header['created_by'] == 'Guest'
            or type(header['source_docstatus']) is not int or header['source_docstatus'] not in (1, 2)
            or header['integrity_profile'] != INTEGRITY_PROFILE
            or header['signature_profile'] not in (PREHASHED, REHASHED)
            or header['delivery_key'] != delivery_key(header['unit_id'], header['invoice_uuid'], header['icv'])
            or header['invoice_key'] != invoice_key(header['environment'], header['invoice_uuid'])):
        raise DispatchStoreError('legacy_delivery_header_binding')
    try:
        stamp = datetime.strptime(header['created_at_utc'], '%Y-%m-%dT%H:%M:%S.%f')
        valid = stamp.strftime('%Y-%m-%dT%H:%M:%S.%f') == header['created_at_utc']
    except (ValueError, TypeError):
        valid = False
    if not valid:
        raise DispatchStoreError('legacy_delivery_clock')
    return encode_record_header(header)


def pack_request(request, reason):
    text = reason_bytes(reason)
    if type(request) is not bytes or not request or 2+len(text)+len(request) > MAX_PAYLOAD_BYTES:
        raise DispatchStoreError('legacy_delivery_request_size')
    return len(text).to_bytes(2, 'big')+text+request


def open_request(header, payload):
    validate_header(header)
    if type(payload) is not bytes or not 2 < len(payload) <= MAX_PAYLOAD_BYTES:
        raise DispatchStoreError('legacy_delivery_request_size')
    length = int.from_bytes(payload[:2], 'big')
    reason, request = payload[2:2+length], payload[2+length:]
    try:
        valid = reason_bytes(reason.decode()) == reason
    except (UnicodeError, ValueError):
        valid = False
    if not valid or sha(reason) != header['reason_sha256']:
        raise DispatchStoreError('legacy_delivery_reason_binding')
    xml, observed = _original(header, request)
    if sha(xml) != header['xml_sha256'] or observed.seller_tax_id != header['seller_tax_id']:
        raise DispatchStoreError('legacy_delivery_xml_binding')
    if header['endpoint'] != captured_endpoint(xml):
        raise DispatchStoreError('legacy_delivery_operation_binding')
    return request, xml
