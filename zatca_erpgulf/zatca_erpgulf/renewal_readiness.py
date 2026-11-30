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
from .native_response import assess_native_receipt
from .operation_messages import mute_operation_messages
from .renewal_exchange import RenewalExchangeStore
from .submission_intent import open_intent
from .worker_transaction import owned_worker_transaction, WorkerTransactionError


PAGE_SIZE = 32
ACCEPTED = frozenset(('REPORTING_MATCHED', 'REPORTING_DUPLICATE_MATCHED', 'CLEARANCE_MATCHED', 'CLEARANCE_DUPLICATE_MATCHED'))
REVIEW = 'The native delivery review could not be completed. Review saved originals, attempts and queued requests before continuing. No request was sent and no invoice counter was changed.'
SUMMARY = 'Native delivery review: {0} originals checked; {1} originals without matching acceptance; {2} attempts without a retained response; {3} nonterminal queued requests; {4} unattributed records needing review; {5} active-attempt or ledger-coverage holds. This does not prove that all workers stopped or authorize certificate renewal.'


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


def _original(store, chain, row, *, runtime, owner):
    source = _source(runtime, owner, row)
    issuance = store.lock_issuance(chain, row['record_id'])
    header, original = store.open_issuance(row['record_id'])
    if (header['chain'] != chain['record_id'] or source.company != header['company']
            or (header['source_doctype'], header['source_name']) != (source.doctype, source.name)
            or int(header['icv']) > int(chain['last_icv'])
            or header['icv_key'] != hashlib.sha256((chain['record_id']+'\0'+header['icv']).encode()).hexdigest()):
        raise DispatchStoreError('renewal_readiness_original_binding')
    # Zero-attempt PREPARED originals still need delivery. A mutable REPORTED
    # label cannot hide this condition or create an accepted receipt.
    attempts = store._sql('SELECT name FROM `tabZATCA Dispatch Attempt` WHERE issuance=%s LIMIT 1 '
        'LOCK IN SHARE MODE NOWAIT', (header['record_id'],))
    if not attempts:
        return False, 0
    history = store.lock_attempt_history(chain, issuance)
    accepted = False; unknown = 0; budget = 16 * 1024 * 1024
    for attempt in history:
        if attempt['state'] != 'RESPONSE_RETAINED':
            unknown += 1
            continue
        receipt, body = store.open_receipt(attempt['record_id'])
        budget -= len(body)
        if budget < 0:
            raise DispatchStoreError('renewal_readiness_response_budget')
        fallback = store.open_clearance_fallback(issuance) if receipt['endpoint'] != header['endpoint'] else None
        assessment = assess_native_receipt(header, original, receipt, body, fallback_receipt=fallback)
        accepted = accepted or assessment.outcome in ACCEPTED
    return accepted, unknown


def _inspect_page(store, chain, phase, after, *, runtime, owner):
    """One bounded read transaction; late receipts can proceed between pages."""
    result = dict(checked=0, unaccepted=0, unknown=0, scanned=0, requests=0, open_requests=0, unattributed=0)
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
    for candidate in rows:
        if phase == 'originals':
            accepted, missing = _original(store, chain, candidate, runtime=runtime, owner=owner)
            result['checked'] += 1; result['unaccepted'] += not accepted; result['unknown'] += missing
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
        totals = dict(checked=0, unaccepted=0, unknown=0, scanned=0, requests=0, open_requests=0, unattributed=0)
        for phase in ('originals', 'requests', 'final'):
            cursor = ''
            while True:
                current, chunk, cursor = _review_page(renewal_id, phase, cursor, runtime=runtime)
                if anchor is not None and current != anchor:
                    raise NativeRenewalError('renewal_readiness_changed_between_pages')
                anchor = current
                for key in totals: totals[key] += chunk[key]
                if cursor is None: break
        if totals['checked'] != chunk['total'] or totals['scanned'] != chunk['request_total']:
            raise NativeRenewalError('renewal_readiness_census_changed')
        unattributed = totals['unattributed']+chunk['orphans']
        coverage = anchor[3] not in ('NEW_EGS', 'RENEWED_CSID') or chunk['total'] != int(anchor[2])
        result = dict(renewal_id=renewal_id, old_chain=anchor[0], chain_version=anchor[1],
            originals_checked=str(totals['checked']), originals_without_acceptance=str(totals['unaccepted']),
            attempts_without_response=str(totals['unknown']), requests_checked=str(totals['requests']),
            nonterminal_requests=str(totals['open_requests']), unattributed_records=str(unattributed),
            active_attempt_present=chunk['active_attempt'], ledger_coverage_unverified=coverage,
            additional_holds=str(int(chunk['active_attempt'])+int(coverage)),
            native_delivery_closed=not (totals['unaccepted'] or totals['unknown'] or totals['open_requests']
                or unattributed or chunk['active_attempt'] or coverage), drain_verified=False)
        result['message'] = translate(SUMMARY).format(*(result[key] for key in ('originals_checked',
            'originals_without_acceptance', 'attempts_without_response', 'nonterminal_requests', 'unattributed_records', 'additional_holds')))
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
