"""Explicit local review of a retained renewal response, with no authority call."""

import frappe
from frappe import _

from .dispatch_record_codec import _identifier, DispatchRecordError
from .dispatch_store import DispatchStoreError
from .native_onboarding import native_mode_enabled
from .native_registration import _saved
from .native_renewal import NativeRenewalError
from .operation_messages import mute_operation_messages
from .renewal_access import load_saved_renewal
from .worker_transaction import owned_worker_transaction, WorkerTransactionError
from .api_routing import resolve_api_route


REVIEW = 'The saved renewal response could not be verified. Review the retained request and current issuer settings. No request was sent, no certificate was activated and no invoice counter was reset.'
COMPLIANCE = 'The retained renewal response matches the pending CSR and contains a Compliance CSID. Use these pending credentials for the required compliance checks and final Production CSID. Current credentials and invoice counters were not changed.'
PRODUCTION = 'The retained renewal response matches the pending CSR. Its Production CSID was registered as a separate inactive epoch of the same logical unit. Activation and the renewal PIH seed require a separate reviewed transition. Current credentials and invoice counters were not changed.'


def review_retained_renewal(renewal_id, *, runtime, translate):
    """Authorize current saved identities before opening pending secret custody."""
    try:
        _identifier(renewal_id)
        if not native_mode_enabled(runtime):
            raise NativeRenewalError('renewal_response_review_disabled')
        with owned_worker_transaction(runtime) as owner:
            binding,company,store,pointers = load_saved_renewal(renewal_id,runtime=runtime,owner=owner)
            from datetime import timezone
            if pointers['final_attempt'] is not None:
                from .renewal_followup import RenewalFollowupStore
                settings=company.as_dict() if hasattr(company,'as_dict') else vars(company)
                store=RenewalFollowupStore(owner)
                issued,reused=store.admit_final(renewal_id,observed_at=owner.utc_now().replace(tzinfo=timezone.utc),
                    compliance_route=resolve_api_route(settings,'compliance/invoices',onboarding_only=True))
            else:
                issued, reused = store.admit_renewal_response(renewal_id,
                    observed_at=owner.utc_now().replace(tzinfo=timezone.utc))
            # The secret-bearing result is not projected, logged, queued or
            # returned. Its exact encrypted response remains the source of truth.
            del issued
            current = store._sql('SELECT state,candidate_epoch_id FROM `tabZATCA CSID Renewal` WHERE name=%s LOCK IN SHARE MODE NOWAIT',
                (renewal_id,))[0]
            state = current['state']
            if current['candidate_epoch_id'] is not None:
                _saved(runtime,'ZATCA Issuing Chain',current['candidate_epoch_id'],owner.actor)
            if not reused:
                owner.commit()
            return dict(renewal_id=renewal_id, old_chain=binding['old_chain'], state=state,
                reused=reused, candidate_active=False,candidate_epoch_id=current['candidate_epoch_id'],
                message=translate(COMPLIANCE if state == 'RENEWAL_CCSID_READY' else PRODUCTION))
    except Exception as error:
        code = error.code if isinstance(error, (NativeRenewalError, DispatchRecordError, DispatchStoreError,
            WorkerTransactionError)) else 'renewal_response_review_failed'
        uncertain = getattr(error, 'commit_uncertain', False) is True
    raise NativeRenewalError(code, REVIEW, commit_uncertain=uncertain)


@frappe.whitelist(methods=['POST'])
def review_saved_renewal_response(renewal_id):
    code = None; uncertain = False
    try:
        with mute_operation_messages(frappe):
            result = review_retained_renewal(renewal_id, runtime=frappe, translate=_)
    except Exception as error:
        code = error.code if isinstance(error, NativeRenewalError) else 'renewal_response_review_failed'
        uncertain = getattr(error, 'commit_uncertain', False) is True
    if code is not None:
        try: frappe.log_error(title='ZATCA retained renewal response review', message=code)
        except Exception: pass
        raise NativeRenewalError(code, _(REVIEW), commit_uncertain=uncertain)
    return result
