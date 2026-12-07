"""Explicit local bookkeeping reconciliation from retained legacy acceptance.

This consumes actual receipt custody and a reconciled Source publication, not
an uploaded response, mutable log or approval flag. Only the two existing
bookkeeping fields change, in a separate clean owned transaction. No credential,
transport, invoice save hook, QR, File, financial value or counter is touched.
"""

import re

import frappe
from frappe import _

from .dispatch_record_codec import _identifier
from .dispatch_store import DispatchStoreError
from .legacy_delivery_review import LegacyDeliveryReviewStore, _require_manager
from .legacy_publication import _load, _source_binding, _source_sha, _view
from .native_projection import write_accepted_bookkeeping
from .native_registration import _saved
from .operation_messages import mute_operation_messages
from .worker_transaction import owned_worker_transaction


REVIEW = 'The saved legacy acceptance could not be reconciled. Review the current invoice, publication review, exact saved response and permissions. No request was sent and no invoice counter was changed.'
SAVED = 'The invoice status was reconciled with its exact saved acceptance response. No request was sent. The invoice amounts, XML, QR code and counter were preserved.'


class LegacyProjectionError(RuntimeError):
    http_status_code = 417

    def __init__(self, code, message=REVIEW):
        self.code = code
        super().__init__(message)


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
        current, recovery, row, retained, publication, xml = loaded
        if retained.header['record_id'] != record_id:
            raise DispatchStoreError('legacy_projection_review_changed')
        history = recovery.source_history(row, retained, runtime=runtime)
        if not history['attempts']:
            raise DispatchStoreError('legacy_projection_acceptance_required')
        last = history['attempts'][-1]
        request = last['request']
        if (request['record_id'], request['fence_token']) != (attempt_id, fence_token):
            raise DispatchStoreError('legacy_projection_attempt_changed')
        status, _kind, accepted, _content, _qr, _parties = _view(original, xml, history)
        if not accepted or status not in ('REPORTED', 'CLEARED'):
            raise DispatchStoreError('legacy_projection_acceptance_required')
        # Open the same independently authenticated receipt again for its exact
        # wire body. Never synthesize JSON from a parsed status or UI response.
        saved_request, _row, receipt, body = recovery.open_attempt(attempt_id)
        if saved_request != request or receipt != last['receipt'] or type(body) is not bytes:
            raise DispatchStoreError('legacy_projection_receipt_changed')
        text = body.decode('utf-8')
        result = dict(record_id=record_id, attempt_id=attempt_id, status=status, accepted=True, updated=False)
        if not write_accepted_bookkeeping(owner, current, status, text,
                invoice_uuid=original['invoice_uuid'], icv=original['icv'], source_unit=original['source_unit']):
            return result
        refreshed = _saved(runtime, source.doctype, source.name, owner.actor, write=True)
        _source_binding(refreshed, original)
        if (_source_sha(refreshed) != publication['source_sha256']
                or refreshed.get('custom_zatca_status') != status or refreshed.get('custom_zatca_full_response') != text):
            raise DispatchStoreError('legacy_projection_readback')
        owner.commit()
        return dict(result, updated=True)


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
