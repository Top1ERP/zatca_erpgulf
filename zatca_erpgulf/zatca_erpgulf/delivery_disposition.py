"""Read-only native delivery disposition, including exact correction families.

Rejecting an original never changes it into an accepted invoice. A separate
disposition may close that rejection when its immutable linked correction is
accepted. The caller owns current source ACL, chain locks and transaction scope.
No status, response, original, counter, credential or authority call is written.
"""

from dataclasses import dataclass
import hashlib
from types import MappingProxyType

from .dispatch_record_codec import _identifier, encode_record_header
from .dispatch_store import DispatchStoreError, _counter
from .native_response import assess_native_receipt
from .rejection_history import is_verified_rejection_sequence


MAX_VERSIONS = 64
MAX_FAMILY_BYTES = 64 * 1024 * 1024
MAX_RECEIPT_BYTES = 16 * 1024 * 1024
ACCEPTED = frozenset(('REPORTING_MATCHED', 'REPORTING_DUPLICATE_MATCHED',
    'CLEARANCE_MATCHED', 'CLEARANCE_DUPLICATE_MATCHED'))


@dataclass(frozen=True)
class DeliveryDisposition:
    accepted: bool
    attempts_without_response: int
    corrected_rejection_closed: bool
    evidence_sha256: str


def _attempts(store, chain, issuance, header, original, budget):
    digest = hashlib.sha256(b'zatca-native-delivery-attempts/v1\0')
    rows = store._sql('SELECT name FROM `tabZATCA Dispatch Attempt` WHERE issuance=%s '
        'LIMIT 1 LOCK IN SHARE MODE NOWAIT', (header['record_id'],))
    if not rows:
        return False, 0, False, digest.digest(), budget
    outcomes = []
    unknown = 0
    response_budget = MAX_RECEIPT_BYTES
    for attempt in store.lock_attempt_history(chain, issuance):
        if attempt['state'] != 'RESPONSE_RETAINED':
            unknown += 1
            outcomes.append(None)
            digest.update(encode_record_header(dict(record_id=attempt['record_id'], state='NO_RETAINED_RESPONSE')))
            continue
        receipt, body = store.open_receipt(attempt['record_id'])
        response_budget -= len(body)
        budget -= len(body)
        if response_budget < 0 or budget < 0:
            raise DispatchStoreError('delivery_disposition_response_budget')
        fallback = store.open_clearance_fallback(issuance) if receipt['endpoint'] != header['endpoint'] else None
        assessment = assess_native_receipt(header, original, receipt, body, fallback_receipt=fallback)
        outcomes.append(assessment.outcome)
        digest.update(hashlib.sha256(encode_record_header(dict(receipt))).digest())
        digest.update(assessment.outcome.encode() + b'\0')
    return any(outcome in ACCEPTED for outcome in outcomes), unknown, is_verified_rejection_sequence(outcomes), digest.digest(), budget


def inspect_delivery_family(store, chain, *, doctype, name, company):
    """Bound all versions of one authorized saved source in the same epoch.

    Source versions form a single correction chain. Global child references are
    checked too: a fork or cross-source child cannot hide outside this family.
    Each original/receipt is opened once per family; results retain small digests
    only and may be cached solely inside the caller's one locked transaction.
    """
    if doctype not in ('Sales Invoice', 'POS Invoice'):
        raise DispatchStoreError('delivery_disposition_source_type')
    rows = store._sql('SELECT name,record_id,source_version,replaces_issuance FROM `tabZATCA Issuance` '
        'WHERE chain=%s AND source_doctype=%s AND source_name=%s ORDER BY source_version,name '
        'LIMIT %s LOCK IN SHARE MODE NOWAIT', (chain['record_id'], doctype, name, MAX_VERSIONS + 1))
    if not rows or len(rows) > MAX_VERSIONS:
        raise DispatchStoreError('delivery_disposition_family_limit')
    observed = []
    budget = MAX_FAMILY_BYTES
    prior = None
    for version, row in enumerate(rows, 1):
        _identifier(row['name'])
        if (row['name'] != row['record_id'] or type(row['source_version']) is not int
                or row['source_version'] != version or row['replaces_issuance'] != prior):
            raise DispatchStoreError('delivery_disposition_family_order')
        issuance = store.lock_issuance(chain, row['record_id'])
        header, original = store.open_issuance(row['record_id'])
        if (
            any(header[key] != value for key, value in dict(chain=chain['record_id'], company=company,
                source_doctype=doctype, source_name=name, source_version=version, replaces_issuance=prior,
                environment=chain['environment'], certificate_sha256=chain['certificate_sha256'],
                public_key_sha256=chain['public_key_sha256']).items())
            or _counter(header['icv']) > _counter(chain['last_icv'], zero=True)
            or header['icv_key'] != hashlib.sha256((chain['record_id'] + '\0' + header['icv']).encode()).hexdigest()
        ):
            raise DispatchStoreError('delivery_disposition_original_binding')
        if observed:
            previous = observed[-1][0]
            if (_counter(header['icv']) <= _counter(previous['icv'])
                    or header['invoice_uuid'] == previous['invoice_uuid']
                    or header['invoice_hash'] == previous['invoice_hash']):
                raise DispatchStoreError('delivery_disposition_correction_identity')
        budget -= len(original)
        if budget < 0:
            raise DispatchStoreError('delivery_disposition_family_budget')
        accepted, unknown, rejected, attempts_digest, budget = _attempts(store, chain, issuance, header, original, budget)
        digest = hashlib.sha256(b'zatca-native-original-disposition/v1\0' +
            hashlib.sha256(encode_record_header(dict(header))).digest() + attempts_digest).digest()
        observed.append((header, accepted, unknown, rejected, digest,
            any(issuance.get(key) not in (None, '') for key in ('late_acceptance_header', 'late_acceptance_ciphertext'))))
        prior = header['record_id']
    # Every expected child must also be the only global reference to its parent.
    # These are locator reads only; foreign private originals are never opened.
    for index, (header, *_rest) in enumerate(observed):
        children = store._sql('SELECT name,record_id FROM `tabZATCA Issuance` WHERE replaces_issuance=%s '
            'LIMIT 2 LOCK IN SHARE MODE NOWAIT', (header['record_id'],))
        expected = [] if index == len(observed) - 1 else [observed[index + 1][0]['record_id']]
        if ([child['record_id'] for child in children] != expected
                or any(child['name'] != child['record_id'] for child in children)):
            raise DispatchStoreError('delivery_disposition_correction_fork')
    results = {}
    descendant = None
    for header, accepted, unknown, rejected, digest, late in reversed(observed):
        corrected = False
        if descendant is not None:
            if not rejected or late:
                raise DispatchStoreError('delivery_disposition_rejection_required')
            corrected = (descendant.accepted or descendant.corrected_rejection_closed) and not descendant.attempts_without_response
            digest = hashlib.sha256(digest + bytes.fromhex(descendant.evidence_sha256)).digest()
        digest = hashlib.sha256(digest + encode_record_header(dict(accepted=accepted,
            attempts_without_response=unknown, corrected_rejection_closed=corrected))).hexdigest()
        disposition = DeliveryDisposition(accepted, unknown, corrected, digest)
        results[header['record_id']] = disposition
        descendant = disposition
    return MappingProxyType(results)
