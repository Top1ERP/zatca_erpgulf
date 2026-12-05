"""Borrowed operator approval and fixed prepare-only worker for legacy rejection.

Registration never commits, generates or sends. A committed request binds the
saved fiscal projection, original actor/epoch and exact legacy rejection fence.
The existing worker prepares native custody only; delivery stays independent.
"""

from datetime import datetime
import re

import frappe
from frappe import _

from .collection_intent import CollectionIntent, CollectionSubmissionError, arm_collection_request
from .dispatch_record_codec import _identifier
from .dispatch_store import DispatchStore
from .legacy_correction import admit_legacy_correction, prepare_legacy_corrected_rejection, require_rejected_history
from .legacy_delivery_review import load_delivery_review
from .legacy_recovery import _current
from .legacy_recovery_store import LegacyRecoveryStore
from .native_dispatch import _require_current_correction_policy, read_retained_in_transaction
from .operation_messages import mute_operation_messages
from .submission_intent import TABLE, SubmissionIntentError, open_intent, require_bound_source
from .worker_transaction import owned_worker_transaction


REVIEW = 'The legacy correction request could not be registered safely. Review the saved rejection, current invoice, permissions and existing requests. Nothing was generated or sent by this action.'
REGISTERED = 'A request to prepare the legacy correction locally was registered for the background worker after commit. It uses the approved saved data, a new UUID and the next invoice counter. The rejected original stays preserved. No invoice or customer was created and this action does not authorize sending.'
REASON = 'Explicit local correction preparation approved from the saved legacy delivery review.'
FLAG = '_zatca_legacy_corrected_preparation_requests'
KIND = 'legacy-correction-v1'


class LegacyCorrectedPreparationError(RuntimeError):
    http_status_code = 417

    def __init__(self, code, message=REVIEW):
        self.code = code; self.fatal = True
        super().__init__(message)


def _repository(owner):
    return DispatchStore(owner.database, storage_namespace=owner.storage_namespace,
        cipher=owner.cipher, owner_check=owner.owner_current)


def _inspect(record_id, attempt_id, fence_token, *, runtime):
    with owned_worker_transaction(runtime) as owner:
        store = LegacyRecoveryStore(owner)
        loaded = load_delivery_review(record_id, runtime=runtime, owner=owner, store=store, require_source_write=True)
        history = store.history(loaded, runtime=runtime)
        require_rejected_history(loaded, history, attempt_id, fence_token)
        _current(loaded, runtime=runtime, owner=owner)
        return loaded.captured.source.doctype, loaded.captured.source.name


class LegacyCorrectionIntent(CollectionIntent):
    OPERATIONS = ('correction',)
    REPLACE_REVIEW_OPERATIONS = ()  # Retire an unissued failed approval explicitly.

    def __init__(self, runtime, doctype, name, *, record_id, attempt_id, fence_token):
        self.legacy_review = record_id; self.rejected_attempt = attempt_id; self.rejected_fence = fence_token
        super().__init__(runtime, doctype, name, intent='correction')

    def utc_now(self):
        rows = self.sql('SELECT UTC_TIMESTAMP(6) AS now', ())
        if len(rows) != 1 or type(rows[0].get('now')) is not datetime:
            raise SubmissionIntentError('legacy_correction_parent_clock')
        return rows[0]['now']

    def snapshot(self):
        observed = super().snapshot()
        source, company, chain_id, digest, latest = observed
        if latest is not None:
            raise LegacyCorrectedPreparationError('legacy_correction_request_native_exists')
        repository = _repository(self); chain = repository.lock_chain_reference(chain_id)
        admit_legacy_correction((self.legacy_review, self.rejected_attempt, self.rejected_fence, REASON),
            source, chain, runtime=self.runtime, owner=self)
        expected = dict(request_kind=KIND, source_doctype=source.doctype, source_name=source.name,
            company=company.name, chain=chain_id, actor=self.actor, source_sha256=digest, expected_issuance_id=None,
            legacy_delivery_review_id=self.legacy_review, rejected_attempt_id=self.rejected_attempt,
            rejected_fence_token=self.rejected_fence)
        # A changed approval cannot strand an older failed/unknown command after
        # generation. Explicitly retire unissued review first; only an identical
        # staged/ready/waiting request may coalesce through its unique slot.
        rows = self.sql('SELECT name,state FROM '+TABLE+' WHERE source_doctype=%s AND source_name=%s '
            'AND state NOT IN (%s,%s) FOR UPDATE NOWAIT', (source.doctype, source.name, 'COMPLETE', 'RETIRED'))
        for row in rows:
            _saved, header = open_intent(self, row['name'], lock=True, allow_staged=True)
            if row['state'] not in ('STAGED', 'READY', 'WAITING') or any(header.get(k) != v for k, v in expected.items()):
                raise LegacyCorrectedPreparationError('legacy_correction_request_open_work')
        return observed

    def safe_latest(self):
        return self.latest is None

    def require_collection_schema(self):
        super().require_collection_schema()
        rows = self.sql('SELECT data_type AS kind,character_maximum_length AS capacity,is_nullable AS nullable '
            'FROM information_schema.columns WHERE table_schema=DATABASE() AND table_name=%s AND column_name=%s',
            ('tabZATCA Submission Intent', 'legacy_delivery_review_id'))
        if (len(rows) != 1 or rows[0]['kind'] not in ('char', 'varchar') or type(rows[0]['capacity']) is not int
                or rows[0]['capacity'] < 140 or rows[0]['nullable'] != 'YES'):
            raise SubmissionIntentError('legacy_correction_request_schema')

    def header_fields(self):
        return dict(super().header_fields(), request_kind=KIND, legacy_delivery_review_id=self.legacy_review,
            rejected_attempt_id=self.rejected_attempt, rejected_fence_token=self.rejected_fence)


def register_legacy_corrected_preparation(record_id, attempt_id, fence_token, *, runtime, translate):
    for identifier in (record_id, attempt_id, fence_token):
        _identifier(identifier)
    cache = runtime.flags.setdefault(FLAG, {})
    key = (runtime.local.site, runtime.session.user, record_id, attempt_id, fence_token)
    if key in cache:
        cache[key].require_owner()
        return dict(cache[key].result(), record_id=record_id)
    dt, name = _inspect(record_id, attempt_id, fence_token, runtime=runtime)
    for event in ('before_commit', 'after_commit', 'after_rollback'):
        if not callable(getattr(getattr(runtime.db, event, None), 'add', None)):
            raise LegacyCorrectedPreparationError('legacy_correction_request_callbacks')
    request = LegacyCorrectionIntent(runtime, dt, name, record_id=record_id, attempt_id=attempt_id, fence_token=fence_token)
    result = arm_collection_request(request, runtime=runtime, translate=translate, cache=cache, key=key)
    return dict(result, record_id=record_id)


def require_legacy_corrected_result(owner, view, header, *, runtime):
    """A new native original alone cannot complete this different-origin command."""
    if header.get('request_kind') != KIND:
        raise LegacyCorrectedPreparationError('legacy_correction_request_kind')
    source = runtime.get_doc(header['source_doctype'], header['source_name'], for_update=True)
    # This is retained-evidence verification, also used by explicit recovery.
    # The worker separately enforces current preparation policy before calling
    # it; reconciliation needs no current signing key, phase or rollout grant.
    require_bound_source(runtime, source, header['chain'], owner=owner)
    chain = _repository(owner).lock_chain_reference(header['chain'])
    admission = admit_legacy_correction((header['legacy_delivery_review_id'], header['rejected_attempt_id'],
        header['rejected_fence_token'], REASON), source, chain, runtime=runtime, owner=owner)
    if admission.existing is None or admission.existing['record_id'] != view.issuance_id or view.chain_id != header['chain']:
        raise LegacyCorrectedPreparationError('legacy_correction_request_link_required')


def run_legacy_corrected_command(header, *, runtime, translate, build):
    if header.get('request_kind') != KIND:
        raise LegacyCorrectedPreparationError('legacy_correction_request_kind')
    dt, name = header['source_doctype'], header['source_name']
    with owned_worker_transaction(runtime) as owner:
        source = runtime.get_doc(dt, name, for_update=True)
        _require_current_correction_policy(runtime, owner, source)
        require_bound_source(runtime, source, header['chain'], owner=owner)
        view = read_retained_in_transaction(dt, name, runtime=runtime, owner=owner, require_current_source=True)
        if view is not None:
            require_legacy_corrected_result(owner, view, header, runtime=runtime)
            if not view.accepted and not (view.state == 'PREPARED' and view.attempt_id is None):
                raise LegacyCorrectedPreparationError('legacy_correction_request_linked_outcome')
            return dict(status='SUCCESS' if view.accepted else 'PREPARED', accepted=view.accepted,
                issuance_id=view.issuance_id, reused=True)
    prepared = prepare_legacy_corrected_rejection(header['legacy_delivery_review_id'], header['rejected_attempt_id'],
        header['rejected_fence_token'], REASON, runtime=runtime, translate=translate, build=build)
    return dict(status='PREPARED', accepted=False, issuance_id=prepared.record_id, reused=prepared.reused)


@frappe.whitelist(methods=['POST'])
def queue_legacy_corrected_preparation(record_id, attempt_id, fence_token):
    code = None; logged = False
    try:
        with mute_operation_messages(frappe):
            result = register_legacy_corrected_preparation(record_id, attempt_id, fence_token, runtime=frappe, translate=_)
    except Exception as error:
        value = getattr(error, 'code', None)
        code = value if type(value) is str and re.fullmatch(r'[a-z][a-z0-9_]{0,100}', value) else 'legacy_correction_request_unconfirmed'
        logged = isinstance(error, CollectionSubmissionError) and error.diagnostic_logged
    if code is not None:
        if not logged:
            try: frappe.log_error(title='ZATCA legacy corrected XML request review', message=code)
            except Exception: pass
        raise LegacyCorrectedPreparationError(code, _(REVIEW))
    return dict(result, message=_(REGISTERED))
