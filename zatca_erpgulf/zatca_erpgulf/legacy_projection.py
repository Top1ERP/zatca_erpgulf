"""Explicit local bookkeeping reconciliation from retained legacy acceptance.

This consumes actual receipt custody and a reconciled Source publication, not
an uploaded response, mutable log or approval flag. Only the two existing
bookkeeping fields change, in a separate clean owned transaction. No credential,
transport, invoice save hook, QR, File, financial value or counter is touched.
"""

import re
from dataclasses import dataclass, field

import frappe
from frappe import _

from .dispatch_record_codec import _identifier
from .dispatch_store import DispatchStoreError
from .legacy_delivery_review import LegacyDeliveryReviewStore, _require_manager
from .legacy_publication import _load, _source_binding, _source_sha, _view, available, _managed
from .native_projection import write_accepted_bookkeeping
from .native_registration import _saved
from .operation_messages import mute_operation_messages
from .worker_transaction import owned_worker_transaction


REVIEW = 'The saved legacy acceptance could not be reconciled. Review the current invoice, publication review, exact saved response and permissions. No request was sent and no invoice counter was changed.'
SAVED = 'The invoice status was reconciled with its exact saved acceptance response. No request was sent. The invoice amounts, XML, QR code and counter were preserved.'
CACHED_REVIEW = 'This historical invoice needs its saved recovery, correction or publication review. No document was generated or sent. Use the explicit historical review actions before retrying.'


class LegacyProjectionError(RuntimeError):
    http_status_code = 417

    def __init__(self, code, message=REVIEW):
        self.code = code
        super().__init__(message)


@dataclass(frozen=True,repr=False)
class AcceptedLegacyEvidence:
    source: object = field(repr=False)
    original: object = field(repr=False)
    publication: object = field(repr=False)
    attempt_id: str
    outcome: str
    status: str
    response_text: str = field(repr=False)

    def __reduce_ex__(self,protocol):
        raise TypeError('legacy_accepted_evidence_not_serializable')


def reconcile_legacy_acceptance(record_id, attempt_id, fence_token, *, runtime):
    """An explicit saved fence, current Source WRITE and exact closed history.

    Reviewed publication supplies the independently retained original and full
    current Source profile. Current signing keys, rollout flags, phase settings
    and the old attachment bytes are irrelevant to this LOCAL reconciliation.
    Caller-owned pending work is never committed, rolled back or adopted.
    """
    for identifier in (record_id, attempt_id, fence_token):
        _identifier(identifier)
    with owned_worker_transaction(runtime) as owner:
        _require_manager(runtime, owner)
        _saved(runtime, 'ZATCA Legacy Delivery Review', record_id, owner.actor)
        repository = LegacyDeliveryReviewStore(owner)
        rows = repository.rows('name=%s', (record_id,))
        if len(rows) != 1:
            raise DispatchStoreError('legacy_projection_review_missing')
        original = repository.header(rows[0])
        source = _saved(runtime, original['source_doctype'], original['source_name'], owner.actor, write=True)
        _saved(runtime, 'Company', original['company'], owner.actor)
        _source_binding(source, original)
        loaded = _load(source.doctype, source.name, runtime=runtime, owner=owner)
        if loaded is None:
            raise DispatchStoreError('legacy_projection_publication_required')
        if loaded[3].header['record_id'] != record_id:
            raise DispatchStoreError('legacy_projection_review_changed')
        return project_loaded_acceptance(owner,loaded,runtime=runtime,expected_attempt=attempt_id,expected_fence=fence_token)


def inspect_loaded_acceptance(owner, loaded, *, runtime, expected_attempt=None, expected_fence=None):
    """Read exact Source-authorized acceptance without writing or committing.

    The explicit operator API separately checks Manager/Review access. An
    ordinary cached operation uses the independent Source-authorized print
    copy, never private operator-record permissions or current signing keys.
    """
    current, recovery, row, retained, publication, xml = loaded
    original = dict(retained.header)
    source = _saved(runtime,current.doctype,current.name,owner.actor,write=True)
    _source_binding(source,original)
    if _source_sha(source) != publication['source_sha256']:
        raise DispatchStoreError('legacy_projection_source_changed')
    history = recovery.source_history(row, retained, runtime=runtime)
    if not history['attempts']:
        raise DispatchStoreError('legacy_projection_acceptance_required')
    last = history['attempts'][-1]
    request = last['request']
    if ((expected_attempt is not None or expected_fence is not None)
            and (request['record_id'], request['fence_token']) != (expected_attempt, expected_fence)):
        raise DispatchStoreError('legacy_projection_attempt_changed')
    attempt_id = request['record_id']
    status, _kind, accepted, _content, _qr, _parties = _view(original, xml, history)
    if not accepted or status not in ('REPORTED', 'CLEARED'):
        raise DispatchStoreError('legacy_projection_acceptance_required')
    # Open the same independently authenticated receipt again for its exact
    # wire body. Never synthesize JSON from a parsed status or UI response.
    saved_request, _row, receipt, body = recovery.open_attempt(attempt_id)
    if saved_request != request or receipt != last['receipt'] or type(body) is not bytes:
        raise DispatchStoreError('legacy_projection_receipt_changed')
    text = body.decode('utf-8')
    return AcceptedLegacyEvidence(source,original,publication,attempt_id,last['outcome'],status,text)


def stage_loaded_acceptance(owner, loaded, *, runtime, expected_attempt=None, expected_fence=None):
    """Stage only two bookkeeping outputs; caller owns commit and rollback."""
    evidence=inspect_loaded_acceptance(owner,loaded,runtime=runtime,expected_attempt=expected_attempt,expected_fence=expected_fence)
    source,original,publication=evidence.source,evidence.original,evidence.publication
    result = dict(record_id=original['record_id'], attempt_id=evidence.attempt_id, status=evidence.status, accepted=True,
        publication_id=publication['record_id'], outcome=evidence.outcome, updated=False)
    if not write_accepted_bookkeeping(owner, source, evidence.status, evidence.response_text,
            invoice_uuid=original['invoice_uuid'], icv=original['icv'], source_unit=original['source_unit']):
        return result
    refreshed = _saved(runtime, source.doctype, source.name, owner.actor, write=True)
    _source_binding(refreshed, original)
    if (_source_sha(refreshed) != publication['source_sha256']
            or refreshed.get('custom_zatca_status') != evidence.status or refreshed.get('custom_zatca_full_response') != evidence.response_text):
        raise DispatchStoreError('legacy_projection_readback')
    return dict(result, updated=True)


def project_loaded_acceptance(owner, loaded, *, runtime, expected_attempt=None, expected_fence=None):
    """Owned projection; parent registration uses the read-only inspector."""
    result=stage_loaded_acceptance(owner,loaded,runtime=runtime,expected_attempt=expected_attempt,expected_fence=expected_fence)
    if result['updated']:owner.commit()
    return result


def maybe_reuse_reviewed_legacy(doctype, invoice_name, *, runtime, translate, admit_original=None):
    """Cached accepted operation only; a historical hold never selects a signer.

    An attached-XML caller supplies its fixed server admission callback to check
    its exact Source-bound attachment and optional supplied original identity.
    No client callback, response, URL or approval flag reaches this service.
    """
    if not available(runtime) or not _managed(doctype,invoice_name,runtime=runtime): return None
    def review(**identifiers):
        return dict(status='REVIEW',accepted=False,source_doctype=doctype,source_name=invoice_name,
            origin='RECONCILED_LEGACY',reused=True,message=translate(CACHED_REVIEW),**identifiers)
    with owned_worker_transaction(runtime) as owner:
        from .zatca_runtime import is_zatca_invoice_enabled, resolve_zatca_phase, PHASE_2_VALUE
        saved=_saved(runtime,doctype,invoice_name,owner.actor,write=True)
        company=_saved(runtime,'Company',saved.company,owner.actor)
        if not is_zatca_invoice_enabled(company) or resolve_zatca_phase(company)!=PHASE_2_VALUE:
            return dict(status='SKIPPED',accepted=False,reason='company_policy_changed')
        try:
            loaded = _load(doctype,invoice_name,runtime=runtime,owner=owner)
        except DispatchStoreError as error:
            if error.code == 'legacy_publication_review_required': return review()
            raise
        if loaded is None: return None
        source,_store,_row,retained,publication,xml = loaded
        from .submission_intent import CURRENT, LEGACY_CACHE_KINDS, require_bound_source, _chain
        if CURRENT.get() is not None:
            header=CURRENT.get().header
            if header.get('request_kind') in LEGACY_CACHE_KINDS:
                if (header['legacy_delivery_review_id'],header['legacy_publication_id']) != (
                        retained.header['record_id'],publication['record_id']):
                    raise DispatchStoreError('legacy_cache_review_changed')
                chain=retained.header['review_id']
            else:
                company = _saved(runtime,'Company',source.company,owner.actor)
                chain=_chain(runtime,source,company)
            require_bound_source(runtime,source,chain,owner=owner)
        if admit_original is not None: admit_original(source,dict(retained.header),xml)
        try:
            projected = project_loaded_acceptance(owner,loaded,runtime=runtime)
        except DispatchStoreError as error:
            if error.code in ('legacy_projection_acceptance_required','legacy_publication_response_review',
                    'legacy_publication_standard_response_required'):
                return review(legacy_delivery_review_id=retained.header['record_id'],publication_id=publication['record_id'])
            raise
        return dict(status='SUCCESS',accepted=True,source_doctype=doctype,source_name=invoice_name,
            origin='RECONCILED_LEGACY',legacy_delivery_review_id=projected['record_id'],
            publication_id=projected['publication_id'],attempt_id=projected['attempt_id'],
            state=projected['status'],outcome=projected['outcome'],reused=True,source_projected=True)


@frappe.whitelist(methods=['POST'])
def reconcile_saved_legacy_acceptance(record_id, attempt_id, fence_token):
    code = None
    try:
        with mute_operation_messages(frappe):
            result = reconcile_legacy_acceptance(record_id, attempt_id, fence_token, runtime=frappe)
    except Exception as error:
        value = getattr(error, 'code', None)
        code = value if type(value) is str and re.fullmatch(r'[a-z][a-z0-9_]{0,100}', value) else 'legacy_projection_unconfirmed'
    if code is not None:
        try: frappe.log_error(title='ZATCA saved legacy acceptance reconciliation', message=code)
        except Exception: pass
        raise LegacyProjectionError(code, _(REVIEW))
    return dict(result, message=_(SAVED))
