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


def require_native_delivery_closure(owner, runtime, target, store, chain, preparation):
    """One locked native census; no mutable ready flag or caller approval.

    Technical/unknown/unsent originals hold. Verified rejections may close only
    through their exact accepted correction family. Legacy adoption is separate.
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

