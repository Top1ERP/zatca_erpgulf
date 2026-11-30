"""Owned428 follow-up coordination, separate from fiscal invoice submission.

Commit exact reservation, release locks, recheck saved source, invoke once, and
retain exact response before interpreting it. Current credentials/counters and
the active epoch are never replaced. Only identifiers enter the fixed RPC.
"""

from dataclasses import dataclass, field
from datetime import timezone
import re

import frappe
from frappe import _

from .api_routing import resolve_api_route
from .compliance_evidence import STEP_CLASSIFICATION
from .native_onboarding import native_mode_enabled
from .native_registration import _saved
from .native_renewal import NativeRenewalError
from .native_transport import NativeResponse
from .operation_messages import mute_operation_messages
from .renewal_access import load_saved_renewal
from .renewal_followup import RenewalFollowupStore, check_id, MATCHED
from .renewal_response_review import review_retained_renewal
from .renewal_samples import build_pending_sample
from .renewal_transport import RenewalFollowupInvocation, invoke_renewal_followup
from .worker_transaction import owned_worker_transaction


REVIEW = 'The renewal operation could not be confirmed. Review the saved requests and responses before repeating. No automatic replacement, credential activation or invoice counter reset was performed.'
SUMMARY = 'Renewal compliance checks: {0} passed; {1} require review. These are onboarding test documents. Current credentials and invoice counters were not changed.'
PASSED = 'The exact saved compliance response matches this pending certificate and document type.'
HELD = 'This check requires review of its saved request and response. No automatic retry was performed.'


@dataclass(frozen=True, repr=False)
class PreparedFollowup:
    record_id: str
    invocation: object = field(default=None, repr=False)

    def __reduce_ex__(self, protocol):
        raise TypeError('prepared_renewal_followup_not_serializable')


def _route(company, endpoint):
    values = company.as_dict() if hasattr(company, 'as_dict') else vars(company)
    return resolve_api_route(values, endpoint, onboarding_only=True)


def _load(renewal_id, runtime, owner):
    binding, company, _root, pointers = load_saved_renewal(
        renewal_id, runtime=runtime, owner=owner
    )
    return binding, company, RenewalFollowupStore(owner), pointers


def _address(company, runtime, owner):
    names = runtime.get_all(
        'Dynamic Link',
        filters=dict(link_doctype='Company', link_name=company.name, parenttype='Address'),
        pluck='parent', limit=1,
    )
    owner.require_owner()
    if len(names) != 1:
        raise NativeRenewalError('renewal_sample_company_address')
    address = _saved(runtime, 'Address', names[0], owner.actor)
    if not any(
        link.get('link_doctype') == 'Company' and link.get('link_name') == company.name
        for link in (address.get('links') or ())
    ):
        raise NativeRenewalError('renewal_sample_company_address')
    return address


def _prepare(renewal_id, step, *, runtime):
    with owned_worker_transaction(runtime) as owner:
        binding, company, store, pointers = _load(renewal_id, runtime, owner)
        final = step is None
        if final and pointers['final_attempt'] is not None:
            return PreparedFollowup(pointers['final_attempt'])
        context = store.context(
            renewal_id, observed_at=owner.utc_now().replace(tzinfo=timezone.utc)
        )
        if final:
            route = _route(company, 'production/csids')
            header, body = store.reserve_final(
                renewal_id, route=route,
                compliance_route=_route(company, 'compliance/invoices'),
            )
        else:
            identifier = check_id(renewal_id, step)
            if context.row['state'] != 'RENEWAL_CCSID_READY':
                raise NativeRenewalError('renewal_checks_state')
            if store._sql(
                'SELECT name FROM `tabZATCA Onboarding Attempt` WHERE name=%s LOCK IN SHARE MODE NOWAIT',
                (identifier,),
            ):
                store._open_bound(context, identifier)
                return PreparedFollowup(identifier)
            route = _route(company, 'compliance/invoices')
            address = _address(company, runtime, owner)
            body = build_pending_sample(
                company, context, step, route=route,
                observed_at=owner.utc_now().replace(tzinfo=timezone.utc), address=address,
            )
            header = store.reserve_check(renewal_id, step, body, route=route)
        invocation = RenewalFollowupInvocation(
            header['record_id'], renewal_id, binding['old_chain'], header['root_attempt'],
            header['fence_token'], binding['owner_key'], context.issued.certificate_sha256,
            owner.site, owner.actor, route, header['request_sha256'], body,
            'Basic ' + context.issued.authorization,
        )
        owner.commit()
        return PreparedFollowup(header['record_id'], invocation)


def _preflight(invocation, *, runtime):
    with owned_worker_transaction(runtime) as owner:
        binding, company, store, _pointers = _load(invocation.renewal_id, runtime, owner)
        context = store.context(
            invocation.renewal_id, observed_at=owner.utc_now().replace(tzinfo=timezone.utc)
        )
        header, body, receipt, _response = store._open_bound(context, invocation.record_id)
        if (
            owner.site != invocation.site or owner.actor != invocation.actor
            or binding['old_chain'] != invocation.old_chain_id
            or binding['owner_key'] != invocation.owner_key or receipt is not None
            or header['fence_token'] != invocation.fence_token or body != invocation.request_bytes
            or header['request_sha256'] != invocation.request_sha256
            or header['root_attempt'] != invocation.root_attempt
            or _route(company, header['endpoint']) != invocation.route
            or context.issued.certificate_sha256 != invocation.compliance_certificate_sha256
            or 'Basic ' + context.issued.authorization != invocation.authorization
        ):
            raise NativeRenewalError('renewal_followup_preflight_changed')


def _retain(invocation, response, *, runtime):
    if (
        type(response) is not NativeResponse or runtime.local.site != invocation.site
        or runtime.session.user != invocation.actor
    ):
        raise NativeRenewalError('renewal_followup_response_owner')
    with owned_worker_transaction(runtime) as owner:
        store = RenewalFollowupStore(owner)
        header, _body, _receipt, _raw = store.open_attempt(invocation.record_id)
        if (
            header['chain'] != invocation.renewal_id or header['created_by'] != owner.actor
            or header['owner_key'] != invocation.owner_key
            or header['request_sha256'] != invocation.request_sha256
        ):
            raise NativeRenewalError('renewal_followup_response_owner')
        if store.retain(
            invocation.renewal_id, invocation.record_id, invocation.fence_token, response
        ):
            owner.commit()


def _invoke(prepared, *, runtime):
    if prepared.invocation is None:
        return
    _preflight(prepared.invocation, runtime=runtime)
    response = invoke_renewal_followup(prepared.invocation, runtime=runtime)
    _retain(prepared.invocation, response, runtime=runtime)


def _check_result(renewal_id, step, *, runtime, translate):
    with owned_worker_transaction(runtime) as owner:
        _binding, company, store, _pointers = _load(renewal_id, runtime, owner)
        context = store.context(
            renewal_id, observed_at=owner.utc_now().replace(tzinfo=timezone.utc)
        )
        checks = store.checks(context, route=_route(company, 'compliance/invoices'))
        matched = [check for check in checks.exchanges if check.step == step]
        if len(matched) != 1:
            raise NativeRenewalError('renewal_followup_check_missing')
        accepted = matched[0].outcome in MATCHED
        return dict(
            type=STEP_CLASSIFICATION[step][0], status='PASS' if accepted else 'REVIEW',
            message=translate(PASSED if accepted else HELD),
        )


def run_renewal_checks(renewal_id, *, runtime, translate):
    """One explicit collection; prior requests are read, never resent/resigned."""
    try:
        if not native_mode_enabled(runtime):
            raise NativeRenewalError('renewal_checks_disabled')
        with owned_worker_transaction(runtime) as owner:
            _binding, _company, store, _pointers = _load(renewal_id, runtime, owner)
            context = store.context(
                renewal_id, observed_at=owner.utc_now().replace(tzinfo=timezone.utc)
            )
            if context.row['state'] != 'RENEWAL_CCSID_READY':
                raise NativeRenewalError('renewal_checks_state')
            steps = context.requirements.required_steps
        results = []
        for step in steps:
            prepared = _prepare(renewal_id, step, runtime=runtime)
            _invoke(prepared, runtime=runtime)
            results.append(_check_result(renewal_id, step, runtime=runtime, translate=translate))
        passed = sum(row['status'] == 'PASS' for row in results)
        return dict(
            renewal_id=renewal_id, operation='checks', results=results,
            passed=passed, failed=len(results) - passed, candidate_active=False,
            message=translate(SUMMARY).format(passed, len(results) - passed),
        )
    except Exception as error:
        code = _code(error)
        uncertain = getattr(error, 'commit_uncertain', False) is True
    raise NativeRenewalError(code, REVIEW, commit_uncertain=uncertain)


def request_renewal_final(renewal_id, *, runtime, translate):
    try:
        if not native_mode_enabled(runtime):
            raise NativeRenewalError('renewal_final_disabled')
        prepared = _prepare(renewal_id, None, runtime=runtime)
        _invoke(prepared, runtime=runtime)
        result = review_retained_renewal(renewal_id, runtime=runtime, translate=translate)
        return dict(result, operation='final')
    except Exception as error:
        code = _code(error)
        uncertain = getattr(error, 'commit_uncertain', False) is True
    raise NativeRenewalError(code, REVIEW, commit_uncertain=uncertain)


def _code(error):
    value = getattr(error, 'code', None)
    return value if type(value) is str and re.fullmatch(r'[a-z][a-z0-9_]{0,100}', value) else 'renewal_operation_review'


@frappe.whitelist(methods=['POST'])
def run_saved_renewal_operation(renewal_id, operation):
    code = None
    uncertain = False
    try:
        with mute_operation_messages(frappe):
            if operation == 'checks':
                result = run_renewal_checks(renewal_id, runtime=frappe, translate=_)
            elif operation == 'final':
                result = request_renewal_final(renewal_id, runtime=frappe, translate=_)
            else:
                raise NativeRenewalError('renewal_operation_invalid')
    except Exception as error:
        code = _code(error)
        uncertain = getattr(error, 'commit_uncertain', False) is True
    if code is not None or result.get('failed', 0):
        try:
            frappe.log_error(
                title='ZATCA pending renewal operation',
                message=code or 'renewal_compliance_checks_require_review',
            )
        except Exception:
            pass
    if code is not None:
        raise NativeRenewalError(code, _(REVIEW), commit_uncertain=uncertain)
    return result
