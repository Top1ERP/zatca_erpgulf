"""Owned local issuer pause/cancellation, before any remote renewal request.

Pause closes generation/reservation admission. It is not proof that previously
reserved transports ended, invoices were accepted, or the whole worker fleet
drained. Historical custody stays readable and can retain late responses.
"""

import frappe
from frappe import _

from .dispatch_record_codec import _identifier, encode_record_header
from .native_onboarding import native_mode_enabled
from .native_registration import _saved
from .native_renewal import _load_current, NativeRenewalError
from .operation_messages import mute_operation_messages
from .renewal_custody import RenewalStore, TABLE, PAUSE_BODY, CANCEL_BODY, sha256, validate_header
from .dispatch_record_codec import decode_record_header
from .worker_transaction import owned_worker_transaction
from .native_identity_inventory import require_range_engines


REVIEW = 'The local renewal pause could not be confirmed. Review the saved renewal and issuer history before continuing. No renewal request was sent and no invoice counter was reset.'
PAUSED = 'New invoice generation and new dispatch reservations are paused for this issuer. Previously reserved calls and queued requests still need review; this does not prove that all workers stopped. No renewal request was sent.'
CANCELLED = 'The issuer pause was released and this local renewal preparation was cancelled before any recorded renewal request. The retained key, CSR and pause history were preserved. Current credentials and invoice counters were not replaced.'
COUNTS = 'Saved originals needing review: {0}. Attempts without a retained response: {1}. These are current metadata counts, not proof of acceptance or a complete queue audit.'
CHAIN = '`tabZATCA Issuing Chain`'


def _count(store, statement, values):
    rows = store._sql(statement, values)
    if len(rows) != 1 or type(rows[0].get('total')) is not int or rows[0]['total'] < 0:
        raise NativeRenewalError('renewal_pause_count')
    return str(rows[0]['total'])


def _observation(store, chain_id):
    originals = _count(store, 'SELECT COUNT(*) AS total FROM `tabZATCA Issuance` '
        'WHERE chain=%s AND COALESCE(state,\'\') NOT IN (%s,%s,%s) LOCK IN SHARE MODE NOWAIT',
        (chain_id, 'REPORTED', 'CLEARED', 'REJECTED'))
    attempts = _count(store, 'SELECT COUNT(*) AS total FROM `tabZATCA Dispatch Attempt` a '
        'JOIN `tabZATCA Issuance` i ON i.record_id=a.issuance WHERE i.chain=%s '
        'AND (COALESCE(a.state,\'\')<>%s OR a.receipt_ciphertext IS NULL) LOCK IN SHARE MODE NOWAIT',
        (chain_id, 'RESPONSE_RETAINED'))
    return originals, attempts


def _result(record_id, chain_id, state, reused, *, store, translate):
    counts = _observation(store, chain_id)
    text = translate(PAUSED if state == 'PAUSED_LOCAL' else CANCELLED)
    return dict(renewal_id=record_id, old_chain=chain_id, state=state, reused=reused,
        drain_verified=False, originals_needing_review=counts[0], attempts_without_response=counts[1],
        message=text+'<br>'+translate(COUNTS).format(*counts))


def _hold(store, chain_id):
    rows = store._sql('SELECT renewal_hold FROM '+CHAIN+' WHERE name=%s FOR UPDATE NOWAIT', (chain_id,))
    if len(rows) != 1:
        raise NativeRenewalError('renewal_pause_chain_missing')
    return rows[0]['renewal_hold']


def _head_matches(proof, chain):
    if (any(proof[key] != chain[key] for key in ('last_icv', 'previous_hash', 'tail_issuance'))
            or chain['state_version'] < proof['chain_version']):
        raise NativeRenewalError('renewal_pause_head_changed')


def _no_remote_request(store, renewal_id):
    # Renewal orchestration must reserve its request with this flow ID before
    # transport. Checking the actual table also holds after a partial state copy.
    rows = store._sql('SELECT name FROM `tabZATCA Onboarding Attempt` WHERE chain=%s '
        'LIMIT 1 LOCK IN SHARE MODE NOWAIT', (renewal_id,))
    if rows:
        raise NativeRenewalError('renewal_pause_remote_request_exists')


def _require_storage(owner, binding):
    require_range_engines(owner, tuple(dict.fromkeys(('tabZATCA Issuing Chain', 'tabZATCA CSID Renewal',
        'tabZATCA Onboarding Attempt', 'tabCompany', 'tab'+binding['owner_doctype']))))
    rows = owner.database.sql('SELECT TABLE_NAME AS table_name,COLUMN_NAME AS column_name,DATA_TYPE AS data_type,'
        'CHARACTER_MAXIMUM_LENGTH AS capacity,IS_NULLABLE AS nullable FROM information_schema.columns '
        'WHERE table_schema=DATABASE() AND ((table_name=%s AND column_name=%s) OR (table_name=%s AND column_name=%s))',
        ('tabZATCA Issuing Chain', 'renewal_hold', 'tabZATCA Onboarding Attempt', 'chain'), as_dict=True)
    owner.require_owner()
    expected = {('tabZATCA Issuing Chain', 'renewal_hold'), ('tabZATCA Onboarding Attempt', 'chain')}
    if (len(rows) != 2 or {(row['table_name'],row['column_name']) for row in rows} != expected
            or any(row['data_type'] not in ('char','varchar') or type(row['capacity']) is not int or row['capacity'] < 36 for row in rows)
            or any(row['column_name']=='renewal_hold' and row['nullable']!='YES' for row in rows)):
        raise NativeRenewalError('renewal_pause_storage')


def _advance(store, chain, held_by, new_hold):
    if chain['state_version'] >= 2**31-1:
        raise NativeRenewalError('renewal_pause_version_limit')
    store._sql('UPDATE '+CHAIN+' SET renewal_hold=%s,state_version=state_version+1 '
        'WHERE name=%s AND state_version=%s AND active=1 AND active_owner_key=%s '
        'AND renewal_hold <=> %s AND last_icv=%s AND previous_hash=%s AND tail_issuance <=> %s',
        (new_hold, chain['record_id'], chain['state_version'], chain['owner_key'], held_by,
            chain['last_icv'], chain['previous_hash'], chain['tail_issuance']))
    store._changed_once()


def _run(renewal_id, operation, *, runtime, translate):
    _identifier(renewal_id)
    if operation not in ('pause', 'cancel') or type(operation) is not str:
        raise NativeRenewalError('renewal_pause_operation')
    if not native_mode_enabled(runtime):
        raise NativeRenewalError('renewal_pause_disabled')
    with owned_worker_transaction(runtime) as owner:
        if 'System Manager' not in runtime.get_roles(owner.actor):
            raise NativeRenewalError('renewal_pause_manager_required')
        rows = owner.database.sql('SELECT record_id,old_chain,owner_key,'
            'SUBSTRING(preparation_header,1,32769) AS header FROM '+TABLE+' WHERE name=%s', (renewal_id,), as_dict=True)
        owner.require_owner()
        if len(rows) != 1 or rows[0]['record_id'] != renewal_id:
            raise NativeRenewalError('renewal_pause_locator')
        locator = rows[0]
        _identifier(locator['old_chain'])
        binding, _old, _values, _expired = _load_current(locator['old_chain'], runtime=runtime, owner=owner, inspect_paused=True)
        _saved(runtime, 'ZATCA CSID Renewal', renewal_id, owner.actor)
        _require_storage(owner, binding)
        store = RenewalStore(owner)
        chain = store.lock_recorded_chain(locator['old_chain'], binding['owner_key'])
        header = dict(decode_record_header(locator['header'].encode())); validate_header(header)
        if (any(header[key] != value for key, value in binding.items()) or locator['owner_key'] != header['owner_key']
                or header['record_id'] != renewal_id):
            raise NativeRenewalError('renewal_pause_preparation_changed')
        row = store.transition_row(renewal_id)
        hold = _hold(store, chain['record_id'])
        if row['state'] == 'CANCELLED_LOCAL':
            if operation != 'cancel' or hold not in (None, '') or row['pending_owner_key'] is not None:
                raise NativeRenewalError('renewal_pause_cancelled_state')
            store.require_closed_history(header['owner_key'])
            _no_remote_request(store, renewal_id)
            return _result(renewal_id, chain['record_id'], 'CANCELLED_LOCAL', True, store=store, translate=translate)
        pending = store.pending(header['owner_key'], allow_paused=True)
        if pending is None or dict(pending[0]) != header:
            raise NativeRenewalError('renewal_pause_pending_changed')
        if row['state'] == 'PAUSED_LOCAL':
            if hold != renewal_id or row['pending_owner_key'] != header['owner_key']:
                raise NativeRenewalError('renewal_pause_hold_changed')
            pause = store.open_transition(row, header, 'pause')
            _head_matches(pause, chain)
            if any(row[field] not in (None, '') for field in ('cancel_header', 'cancel_ciphertext')):
                raise NativeRenewalError('renewal_pause_cancel_orphan')
            if operation == 'pause':
                return _result(renewal_id, chain['record_id'], 'PAUSED_LOCAL', True, store=store, translate=translate)
            _no_remote_request(store, renewal_id)
            proof = dict(record_id=renewal_id, old_chain=chain['record_id'], owner_key=header['owner_key'],
                preparation_sha256=sha256(encode_record_header(header)), pause_sha256=sha256(encode_record_header(pause)),
                chain_version=chain['state_version']+1, cancelled_by=owner.actor,
                cancelled_at_utc=owner.utc_now().strftime('%Y-%m-%dT%H:%M:%S.%f'))
            encoded = encode_record_header(proof)
            encrypted = owner.cipher.seal(renewal_id, 'renewal-cancel', encoded, CANCEL_BODY)
            _advance(store, chain, renewal_id, None)
            store._sql('UPDATE '+TABLE+' SET state=%s,pending_owner_key=NULL,cancel_header=%s,cancel_ciphertext=%s '
                'WHERE name=%s AND state=%s AND pending_owner_key=%s AND pause_header=%s',
                ('CANCELLED_LOCAL', encoded.decode(), encrypted, renewal_id, 'PAUSED_LOCAL',
                    header['owner_key'], row['pause_header']))
            store._changed_once()
            result = _result(renewal_id, chain['record_id'], 'CANCELLED_LOCAL', False, store=store, translate=translate)
        elif row['state'] == 'CSR_READY' and operation == 'pause':
            if hold not in (None, '') or any(row[field] not in (None, '') for field in
                    ('pause_header', 'pause_ciphertext', 'cancel_header', 'cancel_ciphertext')):
                raise NativeRenewalError('renewal_pause_orphan_transition')
            _no_remote_request(store, renewal_id)
            proof = dict(record_id=renewal_id, old_chain=chain['record_id'], owner_key=header['owner_key'],
                preparation_sha256=sha256(encode_record_header(header)), last_icv=chain['last_icv'],
                previous_hash=chain['previous_hash'], tail_issuance=chain['tail_issuance'],
                chain_version=chain['state_version']+1, paused_by=owner.actor,
                paused_at_utc=owner.utc_now().strftime('%Y-%m-%dT%H:%M:%S.%f'))
            encoded = encode_record_header(proof)
            encrypted = owner.cipher.seal(renewal_id, 'renewal-pause', encoded, PAUSE_BODY)
            _advance(store, chain, hold, renewal_id)
            store._sql('UPDATE '+TABLE+' SET state=%s,pause_header=%s,pause_ciphertext=%s '
                'WHERE name=%s AND state=%s AND pending_owner_key=%s AND preparation_header=%s',
                ('PAUSED_LOCAL', encoded.decode(), encrypted, renewal_id, 'CSR_READY', header['owner_key'], locator['header']))
            store._changed_once()
            result = _result(renewal_id, chain['record_id'], 'PAUSED_LOCAL', False, store=store, translate=translate)
        else:
            raise NativeRenewalError('renewal_pause_transition_state')
        owner.commit()
        return result


def transition_local_pause(renewal_id, operation, *, runtime, translate):
    try:
        return _run(renewal_id, operation, runtime=runtime, translate=translate)
    except Exception as error:
        from .dispatch_record_codec import DispatchRecordError
        from .dispatch_store import DispatchStoreError
        from .worker_transaction import WorkerTransactionError
        code = error.code if isinstance(error, (NativeRenewalError, DispatchRecordError, DispatchStoreError,
            WorkerTransactionError)) else 'renewal_pause_review'
        uncertain = getattr(error, 'commit_uncertain', False) is True
    raise NativeRenewalError(code, REVIEW, commit_uncertain=uncertain)


@frappe.whitelist(methods=['POST'])
def review_renewal_pause(renewal_id, operation):
    code = None; uncertain = False
    try:
        with mute_operation_messages(frappe):
            result = transition_local_pause(renewal_id, operation, runtime=frappe, translate=_)
    except Exception as error:
        code = error.code if isinstance(error, NativeRenewalError) else 'renewal_pause_review'
        uncertain = getattr(error, 'commit_uncertain', False) is True
    if code is not None:
        try: frappe.log_error(title='ZATCA local renewal pause', message=code)
        except Exception: pass
        raise NativeRenewalError(code, _(REVIEW), commit_uncertain=uncertain)
    return result
