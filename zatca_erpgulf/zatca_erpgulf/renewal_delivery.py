"""Locked native delivery admission shared by renewal and local activation.

This qualifies the saved native ledger, owner inventory and known legacy counters.
It cannot attest external signers or a controlled installed worker fleet. The
caller must hold the owned transaction through its subsequent guarded write.
"""

import hashlib

from .native_identity_inventory import (
    require_distinct_new_declaration, require_range_engines, require_range_isolation,
)
from .native_renewal import NativeRenewalError
from .renewal_readiness import _inspect_page
from .legacy_delivery_census import retained_legacy_anchor, inspect_legacy_prefix


def require_native_delivery_closure(owner, runtime, target, store, chain, preparation):
    """One locked native census; no mutable ready flag or caller approval.

    Technical/unknown/unsent originals hold. Verified rejections may close only
    through their exact accepted correction family. An activated legacy prefix
    requires its own complete captured-original/retained-response census.
    The lock lifetime includes every page and the subsequent local CAS.
    """
    require_range_isolation(owner)
    recovery = store._sql('SELECT c.legacy_recovery_attempt,a.name AS recovering_attempt '
        'FROM `tabZATCA Issuing Chain` c LEFT JOIN `tabZATCA Legacy Delivery Attempt` a '
        'ON a.active_owner_key=c.owner_key WHERE c.name=%s LOCK IN SHARE MODE NOWAIT', (chain['record_id'],))
    if len(recovery) != 1 or any(value is not None for value in recovery[0].values()):
        raise NativeRenewalError('renewal_activation_legacy_recovery_open')
    inventory = require_distinct_new_declaration(runtime, owner, target, preparation['egs_identity_key'])
    related = tuple(row for row in inventory.owners if (row.doctype, row.name) == (target.doctype, target.name)
        or target.doctype == 'Company' and row.delegates_to_company and row.linked_company == target.name)
    aliases = tuple(sorted({row.legacy_unit for row in related}))
    tables = ('tabZATCA Issuance', 'tabZATCA Dispatch Attempt', 'tabZATCA Submission Intent', 'tabZATCA ICV Counter')
    for table in tables:
        store._sql('SELECT name FROM `' + table + '` LIMIT 0')
    require_range_engines(owner, tables)
    anchor = retained_legacy_anchor(store, chain, runtime=runtime, owner=owner)
    allowed = None if anchor is None else anchor['unit']['legacy_counter']
    references = {row.counter_reference for row in related if row.counter_reference}
    if target.get('custom_zatca_icv_counter'):
        references.add(target.get('custom_zatca_icv_counter'))
    # Current token aliases can change on renewal. Keep the retained allocator
    # in the range explicitly, and reject every extra alias/reference counter.
    alias_values = tuple(sorted(set(aliases) | (set() if anchor is None else {anchor['unit']['legacy_source_unit']})))
    counter_names = store._sql('SELECT name FROM `tabZATCA ICV Counter` WHERE issuing_unit IN (' +
        ','.join('%s' for _ in alias_values) + ')'+(' OR name=%s' if allowed else '')+
        ' LOCK IN SHARE MODE NOWAIT', (*alias_values, allowed) if allowed else alias_values)
    if (references - (set() if allowed is None else {allowed})
            or {row['name'] for row in counter_names} != (set() if allowed is None else {allowed})):
        raise NativeRenewalError('renewal_activation_legacy_history')
    prefix = None
    seed = 0
    if chain['registration_kind'] == 'LEGACY_REVIEWED':
        if anchor is None:
            raise NativeRenewalError('renewal_activation_legacy_history')
        prefix = inspect_legacy_prefix(store, chain, anchor, runtime=runtime, owner=owner)
        if not prefix['closed']:
            raise NativeRenewalError('renewal_activation_legacy_delivery_open')
        seed = int(prefix['originals'])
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
    positions = store._sql('SELECT MIN(CAST(icv AS DECIMAL(65,0))) AS first_icv,'
        'MAX(CAST(icv AS DECIMAL(65,0))) AS last_icv FROM `tabZATCA Issuance` '
        'WHERE chain=%s LOCK IN SHARE MODE NOWAIT', (chain['record_id'],))
    # Every original was authenticated above, including its unique ICV key.
    # Cardinality plus exact numeric bounds proves the full native tail rather
    # than accepting an equal-sized set that overlaps the historical prefix.
    bounds = (None, None) if totals['checked'] == 0 else (str(seed + 1), chain['last_icv'])
    observed = None if len(positions) != 1 else tuple(
        None if positions[0][field] is None else str(positions[0][field]) for field in ('first_icv', 'last_icv'))
    if (
        totals['checked'] != chunk['total'] or totals['scanned'] != chunk['request_total']
        or chunk['total'] != int(chain['last_icv']) - seed
        or observed != bounds
        or totals['corrected'] > totals['unaccepted']
        or totals['unaccepted'] - totals['corrected'] or totals['unknown'] or totals['open_requests']
        or totals['unattributed'] or chunk['orphans'] or chunk['active_attempt']
    ):
        raise NativeRenewalError('renewal_activation_native_delivery_open')
    result = dict(originals=str(totals['checked'] + seed), requests=str(totals['requests']),
        corrected_rejections_closed=str(totals['corrected']), dispositions_sha256=dispositions.hexdigest(),
        inventory_sha256=inventory.sha256, chain_version=chain['state_version'], scope='LOCKED_NATIVE_CUSTODY_V2')
    if prefix is not None:
        result.update(scope='LOCKED_LEGACY_AND_NATIVE_CUSTODY_V3', native_originals=str(totals['checked']),
            legacy_originals=prefix['originals'], legacy_attempts=prefix['attempts'],
            legacy_dispositions_sha256=prefix['dispositions_sha256'], legacy_review_id=prefix['review_id'])
        if prefix['corrected'] != '0':
            result.update(scope='LOCKED_LEGACY_AND_NATIVE_CUSTODY_V4', legacy_corrected_rejections_closed=prefix['corrected'])
    return result

