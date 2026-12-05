"""Current native delivery review while the issuer is locally paused.

Authenticate originals and every retained attempt, not mutable success labels.
This is a native custody review, not proof of stopped legacy/external workers,
CA trust, a complete physical EGS inventory or permission to renew a certificate.
The report is point-in-time and never a caller-supplied activation/drain grant.
"""

import hashlib

import frappe
from frappe import _

from .dispatch_record_codec import _identifier, DispatchRecordError
from .dispatch_store import DispatchStoreError
from .native_identity_inventory import require_range_engines, require_range_isolation, IdentityInventoryError
from .native_onboarding import native_mode_enabled
from .native_registration import _saved
from .native_renewal import _load_current, NativeRenewalError
from .delivery_disposition import inspect_delivery_family
from .operation_messages import mute_operation_messages
from .renewal_exchange import RenewalExchangeStore
from .submission_intent import open_intent
from .worker_transaction import owned_worker_transaction, WorkerTransactionError


PAGE_SIZE = 32
REVIEW = 'The native delivery review could not be completed. Review saved originals, attempts and queued requests before continuing. No request was sent and no invoice counter was changed.'
SUMMARY = 'Native delivery review: {0} originals checked; {1} originals without matching acceptance ({6} closed by an accepted linked correction); {2} attempts without a retained response; {3} nonterminal queued requests; {4} unattributed records needing review; {5} active-attempt or ledger-coverage holds. This does not prove that all workers stopped or authorize certificate renewal.'
LEGACY_SUMMARY = 'Legacy prefix review: {0} captured originals checked; {1} recorded recovery attempts; {2} originals requiring delivery review; {3} attempts without a retained response. The paused legacy counter and original documents were preserved.'
LEGACY_CORRECTED_SUMMARY = 'Legacy verified rejections closed by accepted linked corrections: {0}.'


def _count(store, statement, values=()):
    rows = store._sql(statement, values)
    if len(rows) != 1 or type(rows[0].get('total')) is not int or rows[0]['total'] < 0:
        raise DispatchStoreError('renewal_readiness_census')
    return rows[0]['total']


def _page_rows(store, table, after, chain_id):
    """Fixed internal tables only; bounded keyset reads, no OFFSET/float ICV."""
    extra = ",state,(intent_header IS NULL AND intent_ciphertext IS NULL) AS unsealed" if table == '`tabZATCA Submission Intent`' else ''
    rows = store._sql('SELECT name,record_id,source_doctype,source_name'+extra+' FROM '+table+
        ' WHERE name>%s'+(' AND chain=%s' if table == '`tabZATCA Issuance`' else '')+
        ' ORDER BY name LIMIT %s LOCK IN SHARE MODE NOWAIT',
        (after, chain_id, PAGE_SIZE) if table == '`tabZATCA Issuance`' else (after, PAGE_SIZE))
    cursor = after
    for row in rows:
        _identifier(row['name'])
        if row['name'] != row['record_id'] or row['name'] <= cursor:
            raise DispatchStoreError('renewal_readiness_record_identity')
        cursor = row['name']
    return rows


def _source(runtime, owner, row):
    if row['source_doctype'] not in ('Sales Invoice', 'POS Invoice'):
        raise DispatchStoreError('renewal_readiness_source_type')
    # READ is required before decrypting private original/request custody.
    source = _saved(runtime, row['source_doctype'], row['source_name'], owner.actor)
    _saved(runtime, 'Company', source.company, owner.actor)
    return source


def _inspect_page(store, chain, phase, after, *, runtime, owner):
    """One bounded read transaction; late receipts can proceed between pages."""
    result = dict(checked=0, unaccepted=0, unknown=0, scanned=0, requests=0, open_requests=0, unattributed=0, corrected=0)
    if phase == 'final':
        result.update(total=_count(store, 'SELECT COUNT(*) AS total FROM `tabZATCA Issuance` WHERE chain=%s '
            'LOCK IN SHARE MODE NOWAIT', (chain['record_id'],)),
            request_total=_count(store, 'SELECT COUNT(*) AS total FROM `tabZATCA Submission Intent` LOCK IN SHARE MODE NOWAIT'),
            orphans=_count(store, 'SELECT COUNT(*) AS total FROM `tabZATCA Dispatch Attempt` a '
                'LEFT JOIN `tabZATCA Issuance` i ON i.record_id=a.issuance WHERE i.record_id IS NULL LOCK IN SHARE MODE NOWAIT'),
            active_attempt=chain['active_attempt'] is not None)
        return result, None
    table = '`tabZATCA Issuance`' if phase == 'originals' else '`tabZATCA Submission Intent`'
    rows = _page_rows(store, table, after, chain['record_id'])
    families = {}
    dispositions = hashlib.sha256(b'zatca-native-delivery-page/v2\0')
    for candidate in rows:
        if phase == 'originals':
            key = candidate['source_doctype'], candidate['source_name']
            if key not in families:
                source = _source(runtime, owner, candidate)
                families[key] = inspect_delivery_family(store, chain,
                    doctype=source.doctype, name=source.name, company=source.company)
            if candidate['record_id'] not in families[key]:
                raise DispatchStoreError('renewal_readiness_family_binding')
            disposition = families[key][candidate['record_id']]
            result['checked'] += 1
            result['unaccepted'] += not disposition.accepted
            result['unknown'] += disposition.attempts_without_response
            result['corrected'] += disposition.corrected_rejection_closed
            dispositions.update(candidate['record_id'].encode() + bytes.fromhex(disposition.evidence_sha256))
            continue
        # Intent chain identity exists in authenticated headers, not a SQL chain
        # column. Scan all headers; an unassigned stage cannot mean an empty queue.
        result['scanned'] += 1
        if candidate['unsealed']:
            result['unattributed'] += 1
            continue
        source = _source(runtime, owner, candidate)
        request, header = open_intent(owner, candidate['record_id'], lock=True, allow_staged=True)
        if (header['source_doctype'], header['source_name']) != (source.doctype, source.name):
            raise DispatchStoreError('renewal_readiness_request_binding')
        if header.get('chain') is None:
            result['unattributed'] += request['state'] != 'RETIRED'
            continue
        if header['chain'] != chain['record_id']:
            continue
        if header['company'] != source.company:
            raise DispatchStoreError('renewal_readiness_request_binding')
        result['requests'] += 1; result['open_requests'] += request['state'] not in ('COMPLETE', 'RETIRED')
    result['dispositions_sha256'] = dispositions.hexdigest() if phase == 'originals' else None
    return result, rows[-1]['name'] if rows else None


def _review_page(renewal_id, phase, after, *, runtime):
    if not native_mode_enabled(runtime):
        raise NativeRenewalError('renewal_readiness_disabled')
    with owned_worker_transaction(runtime) as owner:
        if 'System Manager' not in runtime.get_roles(owner.actor):
            raise NativeRenewalError('renewal_readiness_manager_required')
        rows = owner.database.sql('SELECT old_chain FROM `tabZATCA CSID Renewal` WHERE name=%s', (renewal_id,), as_dict=True)
        owner.require_owner()
        if len(rows) != 1:
            raise NativeRenewalError('renewal_readiness_missing')
        binding, _old, _values, _expired = _load_current(rows[0]['old_chain'], runtime=runtime, owner=owner, inspect_paused=True)
        _saved(runtime, 'ZATCA CSID Renewal', renewal_id, owner.actor)
        store = RenewalExchangeStore(owner)
        preparation, _material, _pause, row = store._context(renewal_id, paused_head=True)
        if any(preparation[key] != value for key, value in binding.items()):
            raise NativeRenewalError('renewal_readiness_source_changed')
        if row['state'] != 'PAUSED_LOCAL' or row['renewal_attempt'] is not None:
            raise DispatchStoreError('renewal_readiness_pre_request_required')
        chain = store.lock_recorded_chain(preparation['old_chain'], preparation['owner_key'])
        from .epoch_activation import active_epoch_proof
        active_epoch_proof(store, chain)
        require_range_isolation(owner)
        tables = ('tabZATCA Issuance', 'tabZATCA Dispatch Attempt', 'tabZATCA Submission Intent')
        for table in tables: store._sql('SELECT name FROM `'+table+'` LIMIT 0')
        require_range_engines(owner, tables)
        anchor = (chain['record_id'], chain['state_version'], chain['last_icv'], chain['registration_kind'],
            preparation['payload_sha256'], owner.actor)
        chunk, cursor = _inspect_page(store, chain, phase, after, runtime=runtime, owner=owner)
        if phase == 'final' and chain['registration_kind'] == 'LEGACY_REVIEWED':
            from .legacy_delivery_census import retained_legacy_anchor, inspect_legacy_prefix
            anchor_proof = retained_legacy_anchor(store, chain, runtime=runtime, owner=owner)
            chunk['legacy'] = inspect_legacy_prefix(store, chain, anchor_proof, runtime=runtime, owner=owner)
        return anchor, chunk, cursor


def review_native_readiness(renewal_id, *, runtime, translate):
    """Full current review in short owned batches; no cursor/approval from RPC.

    A changed chain revision aborts the whole report, including a late response.
    Each batch releases its read locks before the next. No commit or checkpoint
    is written. The result is a point-in-time report, never a renewal capability.
    """
    try:
        _identifier(renewal_id)
        if not native_mode_enabled(runtime):
            raise NativeRenewalError('renewal_readiness_disabled')
        anchor = None
        totals = dict(checked=0, unaccepted=0, unknown=0, scanned=0, requests=0, open_requests=0, unattributed=0, corrected=0)
        dispositions = hashlib.sha256(b'zatca-native-delivery-census/v2\0')
        for phase in ('originals', 'requests', 'final'):
            cursor = ''
            while True:
                current, chunk, cursor = _review_page(renewal_id, phase, cursor, runtime=runtime)
                if anchor is not None and current != anchor:
                    raise NativeRenewalError('renewal_readiness_changed_between_pages')
                anchor = current
                for key in totals: totals[key] += chunk[key]
                if phase == 'originals':
                    dispositions.update(bytes.fromhex(chunk['dispositions_sha256']))
                if cursor is None: break
        if (totals['checked'] != chunk['total'] or totals['scanned'] != chunk['request_total']
                or totals['corrected'] > totals['unaccepted']):
            raise NativeRenewalError('renewal_readiness_census_changed')
        unattributed = totals['unattributed']+chunk['orphans']
        legacy = chunk.get('legacy')
        seed = 0 if legacy is None else int(legacy['originals'])
        legacy_open = legacy is not None and not legacy['closed']
        coverage = anchor[3] not in ('NEW_EGS', 'RENEWED_CSID', 'LEGACY_REVIEWED') or chunk['total'] + seed != int(anchor[2])
        result = dict(renewal_id=renewal_id, old_chain=anchor[0], chain_version=anchor[1],
            originals_checked=str(totals['checked']), originals_without_acceptance=str(totals['unaccepted']),
            corrected_rejections_closed=str(totals['corrected']),
            originals_requiring_review=str(totals['unaccepted'] - totals['corrected']),
            dispositions_sha256=dispositions.hexdigest(),
            attempts_without_response=str(totals['unknown']), requests_checked=str(totals['requests']),
            nonterminal_requests=str(totals['open_requests']), unattributed_records=str(unattributed),
            active_attempt_present=chunk['active_attempt'], ledger_coverage_unverified=coverage,
            additional_holds=str(int(chunk['active_attempt'])+int(coverage)+int(legacy_open)),
            native_delivery_closed=not (totals['unaccepted'] - totals['corrected'] or totals['unknown'] or totals['open_requests']
                or unattributed or chunk['active_attempt'] or coverage or legacy_open), drain_verified=False)
        result['message'] = translate(SUMMARY).format(*(result[key] for key in ('originals_checked',
            'originals_without_acceptance', 'attempts_without_response', 'nonterminal_requests', 'unattributed_records', 'additional_holds', 'corrected_rejections_closed')))
        if legacy is not None:
            result.update(legacy_originals_checked=legacy['originals'], legacy_attempts_checked=legacy['attempts'],
                legacy_originals_requiring_review=legacy['unaccepted'], legacy_attempts_without_response=legacy['unknown'],
                legacy_delivery_closed=legacy['closed'], legacy_dispositions_sha256=legacy['dispositions_sha256'])
            result['legacy_corrected_rejections_closed'] = legacy['corrected']
            result['message'] += '\n'+translate(LEGACY_SUMMARY).format(legacy['originals'], legacy['attempts'], legacy['unaccepted'], legacy['unknown'])
            if legacy['corrected'] != '0':
                result['message'] += ' '+translate(LEGACY_CORRECTED_SUMMARY).format(legacy['corrected'])
        return result
    except Exception as error:
        code = error.code if isinstance(error, (NativeRenewalError, DispatchStoreError, DispatchRecordError,
            IdentityInventoryError, WorkerTransactionError)) else 'renewal_readiness_review'
    raise NativeRenewalError(code, REVIEW)


@frappe.whitelist(methods=['POST'])
def review_saved_native_readiness(renewal_id):
    code = None
    try:
        with mute_operation_messages(frappe):
            result = review_native_readiness(renewal_id, runtime=frappe, translate=_)
    except Exception as error:
        code = error.code if isinstance(error, NativeRenewalError) else 'renewal_readiness_review'
    if code is not None:
        try: frappe.log_error(title='ZATCA native renewal readiness review', message=code)
        except Exception: pass
        raise NativeRenewalError(code, _(REVIEW))
    return result
