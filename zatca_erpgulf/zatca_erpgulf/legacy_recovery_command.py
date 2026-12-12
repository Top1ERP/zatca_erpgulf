"""Explicit legacy recovery through the existing committed outbox and worker.

Registration owns no commit, generation or HTTP. The immutable command selects
one initial/retry/303 action. Its header digest is retained in the actual attempt
reason, binding reservation and later local reconciliation without inventing a
native original or importing an old mutable response as authority evidence.
"""

from datetime import datetime
import re

import frappe
from frappe import _

from .collection_intent import CollectionIntent, CollectionSubmissionError, arm_collection_request
from .dispatch_record_codec import _identifier, encode_record_header, decode_record_header
from .legacy_delivery_codec import sha
from .legacy_delivery_review import load_delivery_review
from .legacy_financial_review import compare_captured_in_transaction
from .legacy_recovery import _current, recover_legacy_delivery_review, reference
from .legacy_recovery_codec import stamp
from .legacy_recovery_store import LegacyRecoveryStore, MATCHED, RETRYABLE
from .operation_messages import mute_operation_messages
from .submission_intent import (TABLE, LEGACY_RECOVERY_KINDS, SubmissionIntentError,
    open_intent, fiscal_sha, validate_header, require_bound_source, LEGACY_CACHE_KINDS)
from .worker_transaction import owned_worker_transaction


REVIEW = 'The legacy recovery request could not be registered safely. Review the saved original, financial data, exact previous attempt, permissions and open requests. No request was sent by this action.'
REGISTERED = 'An explicit legacy recovery request was registered for the background worker after commit. It will use the exact saved XML, UUID and counter. An uncertain result will not be retried automatically. This action does not confirm ZATCA acceptance.'
RECORDED = 'The exact saved legacy response was verified and the stopped request was completed locally. ZATCA acceptance is not confirmed. Nothing was sent.'
FLAG = '_zatca_legacy_recovery_requests'
RESOLUTION_BODY = b'zatca-legacy-command-resolution/v1'
CACHE_RESOLUTION_BODY = b'zatca-legacy-cache-resolution/v1'


class LegacyRecoveryCommandError(RuntimeError):
    http_status_code = 417

    def __init__(self, code, message=REVIEW):
        self.code = code; self.fatal = True
        super().__init__(message)


def command_reason(header):
    """The existing authenticated reason capsule binds the entire command."""
    if header.get('request_kind') not in LEGACY_RECOVERY_KINDS:
        raise SubmissionIntentError('legacy_command_kind')
    return 'Explicit saved legacy recovery command '+header['record_id']+'; header SHA256 '+sha(validate_header(header))+'.'


def command_attempt(header, history):
    expected = sha(command_reason(header).encode())
    found = [item for item in history['attempts'] if item['request']['reason_sha256'] == expected]
    if len(found) > 1:
        raise SubmissionIntentError('legacy_command_multiple_attempts')
    if not found: return None
    item = found[0]; request = item['request']
    if any(request[key] != value for key, value in dict(delivery_review=header['legacy_delivery_review_id'],
            chain=header['chain'], created_by=header['actor'], mode=LEGACY_RECOVERY_KINDS[header['request_kind']],
            previous_attempt=header.get('retry_attempt_id'), previous_fence=header.get('retry_fence_token')).items()):
        raise SubmissionIntentError('legacy_command_attempt_binding')
    return item


def admit_action(history, kind, prior, fence, *, now):
    mode = LEGACY_RECOVERY_KINDS[kind]
    attempts = history['attempts']
    if history['matched']:
        raise SubmissionIntentError('legacy_command_acceptance_already_recorded')
    if mode == 'initial':
        if attempts or prior is not None or fence is not None:
            raise SubmissionIntentError('legacy_command_initial_changed')
        return
    if not attempts or (attempts[-1]['request']['record_id'], attempts[-1]['request']['fence_token']) != (prior, fence):
        raise SubmissionIntentError('legacy_command_previous_changed')
    last = attempts[-1]
    if mode == 'fallback':
        if last['outcome'] != 'CLEARANCE_DISABLED':
            raise SubmissionIntentError('legacy_command_fallback_required')
    elif (last['receipt'] is not None and last['outcome'] not in RETRYABLE
            or last['receipt'] is None and now < stamp(last['request']['lease_expires_at_utc'])):
        raise SubmissionIntentError('legacy_command_retry_required')


def _inspect(record_id, kind, prior, fence, *, runtime):
    with owned_worker_transaction(runtime) as owner:
        store = LegacyRecoveryStore(owner)
        loaded = load_delivery_review(record_id, runtime=runtime, owner=owner, store=store, require_source_write=True)
        history = store.history(loaded, runtime=runtime)
        admit_action(history, kind, prior, fence, now=owner.utc_now())
        _current(loaded, runtime=runtime, owner=owner)
        source = loaded.captured.source; before = fiscal_sha(source)
        original = loaded.retained.header
        compared = compare_captured_in_transaction(original['review_id'], source.doctype, source.name,
            original['file_id'], runtime=runtime, owner=owner)
        if compared.status not in ('IDENTICAL', 'VALUE_EQUIVALENT') or fiscal_sha(source) != before:
            raise SubmissionIntentError('legacy_command_financial_difference')
        return source.doctype, source.name, before


class LegacyRecoveryIntent(CollectionIntent):
    OPERATIONS = ('recovery',)
    REPLACE_REVIEW_OPERATIONS = ()

    def __init__(self, runtime, doctype, name, *, kind, record_id, prior, fence, reviewed_digest):
        self.kind, self.review, self.prior, self.prior_fence = kind, record_id, prior, fence
        self.reviewed_digest = reviewed_digest
        super().__init__(runtime, doctype, name, intent='recovery')

    def validate_expected_input(self, intent, expected):
        if intent != 'recovery' or expected is not None:
            raise SubmissionIntentError('legacy_command_native_origin')

    def utc_now(self):
        rows = self.sql('SELECT UTC_TIMESTAMP(6) AS now', ())
        if len(rows) != 1 or type(rows[0].get('now')) is not datetime:
            raise SubmissionIntentError('legacy_command_parent_clock')
        return rows[0]['now']

    def snapshot(self):
        observed = super().snapshot()
        source, company, chain, digest, latest = observed
        if latest is not None or digest != self.reviewed_digest:
            raise SubmissionIntentError('legacy_command_source_changed')
        store = LegacyRecoveryStore(self)
        loaded = load_delivery_review(self.review, runtime=self.runtime, owner=self, store=store, require_source_write=True)
        if (loaded.captured.source.doctype, loaded.captured.source.name) != self.source:
            raise SubmissionIntentError('legacy_command_review_source')
        history = store.history(loaded, runtime=self.runtime)
        admit_action(history, self.kind, self.prior, self.prior_fence, now=self.utc_now())
        current, _values, _auth = _current(loaded, runtime=self.runtime, owner=self)
        if current['record_id'] != chain:
            raise SubmissionIntentError('legacy_command_chain_changed')
        expected = dict(request_kind=self.kind, source_doctype=source.doctype, source_name=source.name,
            company=company.name, chain=chain, actor=self.actor, source_sha256=digest, expected_issuance_id=None,
            legacy_delivery_review_id=self.review, retry_attempt_id=self.prior, retry_fence_token=self.prior_fence)
        rows = self.sql('SELECT name,state FROM '+TABLE+' WHERE source_doctype=%s AND source_name=%s '
            'AND state NOT IN (%s,%s) FOR UPDATE NOWAIT', (*self.source, 'COMPLETE', 'RETIRED'))
        for row in rows:
            _row, header = open_intent(self, row['name'], lock=True, allow_staged=True)
            if row['state'] in ('STAGED','READY','WAITING') and all(header.get(k) == v for k,v in expected.items()):
                continue
            old = command_attempt(header, history) if header.get('request_kind') in LEGACY_RECOVERY_KINDS else None
            if (self.kind != 'legacy-recovery-v1' and row['state'] in ('RUNNING','REVIEW') and old is not None
                    and old['request']['attempt_number'] <= history['attempts'][-1]['request']['attempt_number']):
                # The authenticated contiguous history proves every such old
                # command is an ancestor of the explicitly selected last call.
                # Keep all unresolved ancestors, including a third retry chain.
                continue
            raise SubmissionIntentError('legacy_command_open_work')
        return observed

    def safe_latest(self): return self.latest is None

    def header_fields(self):
        fields = dict(super().header_fields(), request_kind=self.kind, legacy_delivery_review_id=self.review)
        if self.prior is not None: fields.update(retry_attempt_id=self.prior, retry_fence_token=self.prior_fence)
        return fields


def register_legacy_recovery(record_id, kind, previous_attempt=None, previous_fence=None, *, runtime, translate):
    _identifier(record_id)
    if kind not in LEGACY_RECOVERY_KINDS:
        raise SubmissionIntentError('legacy_command_kind')
    if (LEGACY_RECOVERY_KINDS[kind] == 'initial') != (previous_attempt is None and previous_fence is None):
        raise SubmissionIntentError('legacy_command_previous_required')
    if previous_attempt is not None:
        _identifier(previous_attempt); _identifier(previous_fence)
    cache = runtime.flags.setdefault(FLAG, {})
    key = (runtime.local.site, runtime.session.user, record_id, kind, previous_attempt, previous_fence)
    if key in cache:
        cache[key].require_owner()
        return dict(cache[key].result(), record_id=record_id)
    dt, name, digest = _inspect(record_id, kind, previous_attempt, previous_fence, runtime=runtime)
    for event in ('before_commit','after_commit','after_rollback'):
        if not callable(getattr(getattr(runtime.db,event,None),'add',None)):
            raise SubmissionIntentError('legacy_command_callbacks')
    request = LegacyRecoveryIntent(runtime, dt, name, kind=kind, record_id=record_id,
        prior=previous_attempt, fence=previous_fence, reviewed_digest=digest)
    return dict(arm_collection_request(request,runtime=runtime,translate=translate,cache=cache,key=key), record_id=record_id)


def saved_command_result(owner, header, *, runtime, settle=False):
    store = LegacyRecoveryStore(owner)
    loaded = load_delivery_review(header['legacy_delivery_review_id'], runtime=runtime, owner=owner, store=store, require_source_write=True)
    source = loaded.captured.source
    if ((source.doctype,source.name,source.company) != (header['source_doctype'],header['source_name'],header['company'])
            or fiscal_sha(source) != header['source_sha256']):
        raise SubmissionIntentError('legacy_command_source_changed')
    history = store.history(loaded, runtime=runtime); item = command_attempt(header, history)
    if item is not None and settle and item['receipt'] is not None and item['active']:
        store.settle(reference(item['request'],owner))
        rows = store.rows('name=%s',(header['legacy_delivery_review_id'],))
        loaded.row.update(rows[0]); history = store.history(loaded,runtime=runtime); item = command_attempt(header,history)
    return loaded, history, item


def _result(loaded, history, item):
    if item is None or item['receipt'] is None or item['active']:
        return dict(status='REVIEW',accepted=False)
    accepted = bool(item is history['attempts'][-1] and item['outcome'] in MATCHED and history['closed'])
    return dict(status='SUCCESS' if accepted else 'RECORDED',accepted=accepted)


def run_legacy_recovery_command(header, *, runtime):
    with owned_worker_transaction(runtime) as owner:
        loaded, history, item = saved_command_result(owner,header,runtime=runtime)
        require_bound_source(runtime,loaded.captured.source,header['chain'],owner=owner)
        if item is not None: return _result(loaded,history,item)
        admit_action(history,header['request_kind'],header.get('retry_attempt_id'),header.get('retry_fence_token'),now=owner.utc_now())
        _current(loaded,runtime=runtime,owner=owner)
    recover_legacy_delivery_review(header['legacy_delivery_review_id'],command_reason(header),runtime=runtime,
        mode=LEGACY_RECOVERY_KINDS[header['request_kind']],previous_attempt=header.get('retry_attempt_id'),previous_fence=header.get('retry_fence_token'))
    with owned_worker_transaction(runtime) as owner:
        loaded,history,item = saved_command_result(owner,header,runtime=runtime)
        return _result(loaded,history,item)


def require_unstarted_command(owner, header, *, runtime):
    # Revocation must remain possible after approved fiscal data changes. It
    # grants no new execution or acceptance; authenticate the original/history
    # without imposing the execution-time fiscal digest on this negative action.
    store = LegacyRecoveryStore(owner)
    loaded = load_delivery_review(header['legacy_delivery_review_id'],runtime=runtime,owner=owner,
        store=store,require_source_write=True)
    source = loaded.captured.source
    if (source.doctype,source.name,source.company) != (header['source_doctype'],header['source_name'],header['company']):
        raise SubmissionIntentError('legacy_command_retirement_source')
    item = command_attempt(header,store.history(loaded,runtime=runtime))
    if item is not None:
        raise SubmissionIntentError('legacy_command_attempt_already_reserved')


def _resolution_profile(header):
    if header.get('request_kind') in LEGACY_CACHE_KINDS:
        return 'legacy-cache-resolution',CACHE_RESOLUTION_BODY,'legacy_cached_acceptance_reconciled'
    if header.get('request_kind') in LEGACY_RECOVERY_KINDS:
        return 'legacy-command-resolution',RESOLUTION_BODY,'legacy_saved_response_reconciled'
    raise SubmissionIntentError('legacy_resolution_origin')


def open_command_resolution(owner,row,header):
    domain,body,reason=_resolution_profile(header)
    fields = {'record_id','intent_sha256','resolved_by','resolved_at_utc','prior_state','prior_fence',
        'reason','delivery_review','attempt_id','outcome','original_xml_sha256','accepted'}
    if any(type(row.get(field)) is not str or not 0 < len(row[field]) <= 8192
            for field in ('resolution_header','resolution_ciphertext')):
        raise SubmissionIntentError('legacy_command_resolution_envelope')
    proof = dict(decode_record_header(row['resolution_header'].encode()))
    if (set(proof) != fields or proof['record_id'] != header['record_id']
            or proof['intent_sha256'] != sha(validate_header(header)) or proof['prior_state'] not in ('RUNNING','REVIEW')
            or proof['prior_fence'] != row['fence_token'] or row['active_key'] is not None
            or proof['delivery_review'] != header['legacy_delivery_review_id']
            or proof['reason'] != reason or type(proof['accepted']) is not bool
            or proof['outcome'] not in MATCHED | RETRYABLE | {'VALIDATION_REJECTED','CLEARANCE_DISABLED'}
            or proof['accepted'] and proof['outcome'] not in MATCHED
            or header.get('request_kind') in LEGACY_CACHE_KINDS and proof['accepted'] is not True):
        raise SubmissionIntentError('legacy_command_resolution_binding')
    _identifier(proof['attempt_id']); _identifier(proof['delivery_review'])
    if proof['prior_state']=='RUNNING' or proof['prior_fence'] is not None:_identifier(proof['prior_fence'])
    from .dispatch_store import _fingerprint
    from .saved_form_source import saved_form_name
    _fingerprint(proof['original_xml_sha256']); saved_form_name(proof['resolved_by'])
    if proof['resolved_by']=='Guest':raise SubmissionIntentError('legacy_command_resolution_actor')
    stamp(proof['resolved_at_utc'])
    if owner.cipher.open(header['record_id'],domain,encode_record_header(proof),row['resolution_ciphertext']) != body:
        raise SubmissionIntentError('legacy_command_resolution_integrity')
    return proof


def reconcile_command_result(owner,row,header,*,runtime):
    repeated = row['state']=='COMPLETE'
    previous = open_command_resolution(owner,row,header) if repeated else None
    loaded,history,item = saved_command_result(owner,header,runtime=runtime,settle=not repeated)
    result = _result(loaded,history,item)
    if result['status'] not in ('SUCCESS','RECORDED'):
        raise SubmissionIntentError('legacy_command_response_required')
    evidence = dict(delivery_review=header['legacy_delivery_review_id'],attempt_id=item['request']['record_id'],
        outcome=item['outcome'],original_xml_sha256=loaded.retained.header['xml_sha256'],accepted=result['accepted'])
    response = dict(status='COMPLETE',intent_id=header['record_id'],operation_status='RECORDED',reused=repeated,**evidence)
    if repeated:
        if any(previous[key] != value for key,value in evidence.items()):
            raise SubmissionIntentError('legacy_command_resolution_evidence_changed')
        return response
    return complete_legacy_resolution(owner,row,header,evidence,runtime=runtime)


def complete_legacy_resolution(owner,row,header,evidence,*,runtime):
    """Shared local capsule write after each typed caller verifies its evidence."""
    domain,body,reason=_resolution_profile(header)
    current,current_header = open_intent(owner,header['record_id'],lock=True)
    if current_header != header or (current['state'],current['fence_token']) != (row['state'],row['fence_token']):
        raise SubmissionIntentError('legacy_command_resolution_claim_changed')
    clock = owner.utc_now()
    proof = dict(record_id=header['record_id'],intent_sha256=sha(validate_header(header)),resolved_by=owner.actor,
        resolved_at_utc=clock.strftime('%Y-%m-%dT%H:%M:%S.%f'),prior_state=row['state'],prior_fence=row['fence_token'],
        reason=reason,**evidence)
    encoded = encode_record_header(proof)
    cipher = owner.cipher.seal(header['record_id'],domain,encoded,body)
    owner.database.sql('UPDATE '+TABLE+' SET state=%s,active_key=NULL,result_code=%s,resolution_header=%s,'
        'resolution_ciphertext=%s,modified=%s,finished_at_utc=%s,modified_by=%s,state_version=state_version+1 '
        'WHERE name=%s AND state=%s AND fence_token <=> %s',('COMPLETE',
            'legacy_cache_reconciled' if header.get('request_kind') in LEGACY_CACHE_KINDS else 'legacy_response_reconciled',
            encoded.decode(),cipher,clock,clock,owner.actor,header['record_id'],row['state'],row['fence_token']))
    if owner.database.sql('SELECT ROW_COUNT() AS affected',as_dict=True)[0]['affected'] != 1:
        raise SubmissionIntentError('legacy_command_resolution_update_changed')
    confirmed,_header = open_intent(owner,header['record_id'],lock=True)
    if confirmed['state'] != 'COMPLETE' or _header != header:
        raise SubmissionIntentError('legacy_command_resolution_readback')
    owner.commit()
    return dict(status='COMPLETE',intent_id=header['record_id'],operation_status='RECORDED',reused=False,**evidence)


@frappe.whitelist(methods=['POST'])
def queue_legacy_recovery(record_id, kind, previous_attempt=None, previous_fence=None):
    code = None; logged = False
    try:
        with mute_operation_messages(frappe):
            result = register_legacy_recovery(record_id,kind,previous_attempt,previous_fence,runtime=frappe,translate=_)
    except Exception as error:
        value = getattr(error,'code',None)
        code = value if type(value) is str and re.fullmatch(r'[a-z][a-z0-9_]{0,100}',value) else 'legacy_command_unconfirmed'
        logged = isinstance(error,CollectionSubmissionError) and error.diagnostic_logged
    if code is not None:
        if not logged:
            try: frappe.log_error(title='ZATCA saved legacy recovery request',message=code)
            except Exception: pass
        raise LegacyRecoveryCommandError(code,_(REVIEW))
    return dict(result,message=_(REGISTERED))
