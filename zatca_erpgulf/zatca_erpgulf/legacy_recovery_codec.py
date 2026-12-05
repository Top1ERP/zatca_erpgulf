"""Append-only exact-request recovery attempt/response framing, never approval."""

from datetime import datetime

from .chain_registration import reason_bytes
from .dispatch_record_codec import _identifier, encode_record_header
from .dispatch_store import DispatchStoreError, ENDPOINTS, _fingerprint
from .legacy_delivery_codec import sha
from .legacy_history_capture_codec import _name


DOCTYPE = 'ZATCA Legacy Delivery Attempt'
TABLE = '`tab'+DOCTYPE+'`'
REQUEST_DOMAIN = 'legacy-recovery-attempt'
RESPONSE_DOMAIN = 'legacy-recovery-response'
INDEX_FIELDS = ('record_id', 'delivery_review', 'attempt_key', 'previous_attempt', 'attempt_number',
    'fence_token', 'owner_key', 'chain', 'endpoint')
FIELDS = {*INDEX_FIELDS, 'profile', 'previous_fence', 'previous_receipt_sha256', 'fallback_attempt', 'mode', 'unit_id', 'environment',
    'base_url_sha256', 'delivery_header_sha256', 'request_sha256', 'created_by', 'created_at_utc',
    'lease_expires_at_utc', 'reason_sha256'}
RECEIPT_FIELDS = {*FIELDS, 'http_status', 'response_sha256', 'request_id', 'received_at_utc'}
MAX_RESPONSE_BYTES = 16*1024*1024-1  # One framing byte preserves an empty body.


def stamp(value):
    try:
        parsed = datetime.strptime(value, '%Y-%m-%dT%H:%M:%S.%f')
        valid = parsed.strftime('%Y-%m-%dT%H:%M:%S.%f') == value
    except (ValueError, TypeError):
        valid = False
    if not valid: raise DispatchStoreError('legacy_recovery_clock')
    return parsed


def attempt_key(review_id, number):
    _identifier(review_id)
    if type(number) is not int or not 1 <= number < 2**31:
        raise DispatchStoreError('legacy_recovery_attempt_number')
    return sha(b'legacy-recovery-attempt/v1\0'+review_id.encode()+b'\0'+str(number).encode())


def validate_request(header):
    if type(header) is not dict or set(header) != FIELDS:
        raise DispatchStoreError('legacy_recovery_header_fields')
    for field in ('record_id', 'delivery_review', 'unit_id', 'chain', 'fence_token'):
        _identifier(header[field])
    for field in ('attempt_key', 'owner_key', 'base_url_sha256', 'delivery_header_sha256', 'request_sha256', 'reason_sha256'):
        _fingerprint(header[field])
    if (header['profile'] != 'LEGACY_RECOVERY_ATTEMPT_V1' or header['endpoint'] not in ENDPOINTS
            or header['environment'] not in ('Sandbox', 'Simulation', 'Production')
            or header['attempt_key'] != attempt_key(header['delivery_review'], header['attempt_number'])
            or header['created_by'] == 'Guest' or header['mode'] not in ('initial', 'retry', 'fallback')
            or stamp(header['lease_expires_at_utc']) <= stamp(header['created_at_utc'])):
        raise DispatchStoreError('legacy_recovery_header_binding')
    _name(header['created_by'])
    if header['fallback_attempt'] is not None: _identifier(header['fallback_attempt'])
    if header['previous_receipt_sha256'] is not None: _fingerprint(header['previous_receipt_sha256'])
    if header['attempt_number'] == 1:
        if (header['previous_attempt'] is not None or header['previous_fence'] is not None
                or header['previous_receipt_sha256'] is not None or header['fallback_attempt'] is not None or header['mode'] != 'initial'):
            raise DispatchStoreError('legacy_recovery_parent_binding')
    else:
        _identifier(header['previous_attempt']); _identifier(header['previous_fence'])
        if header['previous_attempt'] == header['record_id'] or header['mode'] == 'initial':
            raise DispatchStoreError('legacy_recovery_parent_binding')
    if header['mode'] == 'fallback' and (header['endpoint'] != ENDPOINTS[0]
            or header['fallback_attempt'] != header['previous_attempt'] or header['previous_receipt_sha256'] is None):
        raise DispatchStoreError('legacy_recovery_fallback_binding')
    return encode_record_header(header)


def validate_receipt(header, request):
    validate_request(dict(request))
    if (type(header) is not dict or set(header) != RECEIPT_FIELDS
            or any(header[field] != request[field] for field in FIELDS)
            or type(header['http_status']) is not int or not 100 <= header['http_status'] <= 599
            or type(header['request_id']) is not str or len(header['request_id']) > 1024
            or any(ord(c) < 32 or ord(c) == 127 for c in header['request_id'])):
        raise DispatchStoreError('legacy_recovery_receipt_binding')
    stamp(header['received_at_utc'])  # Observation only; a clock change must not discard the raw response.
    _fingerprint(header['response_sha256'])
    return encode_record_header(header)


def check_reason(header, reason):
    try: valid = type(reason) is bytes and reason_bytes(reason.decode()) == reason
    except (UnicodeError, ValueError): valid = False
    if not valid or sha(reason) != header['reason_sha256']:
        raise DispatchStoreError('legacy_recovery_reason_binding')
