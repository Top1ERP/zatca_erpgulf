"""Committed native renewal PATCH coordination, without a public entrypoint.

The owned native census is mandatory both before reservation and immediately
before invocation. An installed fleet/legacy handoff is still a separate adoption
requirement: no RPC, form button, scheduler or invoice hook calls this service.
Tests intercept transport completely; they do not authorize any authority call.
"""

from dataclasses import dataclass, field
import re

from .api_routing import resolve_api_route
from .credential_material import CredentialOwner, authorization_for_owner, owner_kind_for_binding
from .dispatch_record_codec import encode_record_header
from .epoch_activation import active_epoch_proof
from .native_registration import _saved
from .native_renewal import NativeRenewalError
from .native_transport import NativeResponse
from .renewal_access import load_saved_renewal
from .renewal_custody import sha256
from .renewal_delivery import require_native_delivery_closure
from .renewal_exchange import RenewalExchangeStore
from .renewal_response_review import review_retained_renewal, REVIEW
from .renewal_transport import RenewalInvocation, invoke_renewal_request
from .worker_transaction import owned_worker_transaction


@dataclass(frozen=True, repr=False)
class PreparedRenewalRequest:
    """Transient result, never a stored or caller-supplied drain approval."""
    record_id: str
    delivery_sha256: str | None = None
    invocation: object = field(default=None, repr=False)

    def __reduce_ex__(self, protocol):
        raise TypeError('prepared_renewal_request_not_serializable')


def _current(renewal_id, *, runtime, owner):
    binding, company, store, _pointers = load_saved_renewal(
        renewal_id, runtime=runtime, owner=owner,
    )
    preparation, material, pause, row = store._context(renewal_id, paused_head=True)
    target = _saved(runtime, binding['owner_doctype'], binding['owner_name'], owner.actor, write=True)
    return binding, company, store, preparation, material, pause, row, target


def _credentials(company, material, target):
    values = company.as_dict() if hasattr(company, 'as_dict') else vars(company)
    route = resolve_api_route(values, 'production/csids', onboarding_only=True, method='PATCH')
    otp = target.get('custom_otp')
    if type(otp) is not str or re.fullmatch(r'[0-9]{6}', otp.strip()) is None:
        raise NativeRenewalError('renewal_request_otp_required')
    credential = CredentialOwner(company.name, target.doctype, target.name,
        owner_kind_for_binding(company.name,target.doctype,target.name), material.old)
    authorization = authorization_for_owner(credential, 'production').header
    # Expired Production material may be presented only for renewal authentication;
    # this path never creates a fiscal original or grants invoice signing access.
    return route, otp.strip(), authorization


def _delivery(owner, runtime, target, store, binding, preparation):
    chain = store.lock_recorded_chain(binding['old_chain'], binding['owner_key'])
    active_epoch_proof(store, chain)
    review = require_native_delivery_closure(owner, runtime, target, store, chain, preparation)
    return sha256(encode_record_header(review))


def _prepare(renewal_id, *, runtime):
    with owned_worker_transaction(runtime) as owner:
        binding, company, store, preparation, material, pause, row, target = _current(
            renewal_id, runtime=runtime, owner=owner,
        )
        if row['renewal_attempt'] is not None:
            header, receipt, _response = store._bound_attempt(
                row['renewal_attempt'], preparation, material, pause, row,
            )
            if receipt is None:
                raise NativeRenewalError('renewal_request_outcome_unknown')
            # Receipt replay needs neither the current OTP nor a second request.
            return PreparedRenewalRequest(header['record_id'])
        if row['state'] != 'PAUSED_LOCAL':
            raise NativeRenewalError('renewal_request_pause_required')
        route, otp, authorization = _credentials(company, material, target)
        delivery_sha256 = _delivery(owner, runtime, target, store, binding, preparation)
        header, body = store.reserve_renewal(
            renewal_id, actor=owner.actor, occurred_at=owner.utc_now(),
        )
        invocation = RenewalInvocation(
            header['record_id'], renewal_id, binding['old_chain'], header['fence_token'],
            binding['owner_key'], header['preparation_sha256'], header['pause_sha256'],
            binding['old_certificate_sha256'], owner.site, owner.actor, route,
            header['request_sha256'], body, otp, authorization,
        )
        owner.commit()
        return PreparedRenewalRequest(header['record_id'], delivery_sha256, invocation)


def _preflight(prepared, *, runtime):
    value = prepared.invocation
    with owned_worker_transaction(runtime) as owner:
        binding, company, store, preparation, material, pause, row, target = _current(
            value.renewal_id, runtime=runtime, owner=owner,
        )
        header, receipt, _response = store._bound_attempt(
            value.record_id, preparation, material, pause, row,
        )
        _request, body, _receipt, _raw = store.open_attempt(value.record_id)
        route, otp, authorization = _credentials(company, material, target)
        if (
            row['state'] != 'RENEWAL_PENDING' or receipt is not None
            or prepared.record_id != value.record_id
            or owner.site != value.site or owner.actor != value.actor
            or binding['old_chain'] != value.old_chain_id or binding['owner_key'] != value.owner_key
            or header['fence_token'] != value.fence_token or header['request_sha256'] != value.request_sha256
            or header['preparation_sha256'] != value.preparation_sha256
            or header['pause_sha256'] != value.pause_sha256
            or header['old_certificate_sha256'] != value.old_certificate_sha256
            or body != value.request_bytes or route != value.route
            or otp != value.otp or authorization != value.authorization
            or _delivery(owner, runtime, target, store, binding, preparation) != prepared.delivery_sha256
        ):
            raise NativeRenewalError('renewal_request_preflight_changed')


def _retain(invocation, response, *, runtime):
    """Preserve exact late evidence even if current source permissions changed."""
    if (
        type(response) is not NativeResponse or runtime.local.site != invocation.site
        or runtime.session.user != invocation.actor
    ):
        raise NativeRenewalError('renewal_request_response_owner')
    with owned_worker_transaction(runtime) as owner:
        store = RenewalExchangeStore(owner)
        header, _body, _receipt, _raw = store.open_attempt(invocation.record_id)
        if (
            header['chain'] != invocation.renewal_id or header['created_by'] != owner.actor
            or header['old_chain'] != invocation.old_chain_id or header['owner_key'] != invocation.owner_key
            or header['request_sha256'] != invocation.request_sha256
        ):
            raise NativeRenewalError('renewal_request_response_owner')
        if store.retain_renewal_response(
            invocation.renewal_id, invocation.record_id, invocation.fence_token, response,
        ):
            owner.commit()


def request_native_renewal(renewal_id, *, runtime, translate):
    """One native PATCH; unknown outcomes cannot create a replacement request.

    Internal integration only. There is no caller approval flag, route, OTP,
    credential or response argument. Current saved custody supplies them all.
    """
    try:
        prepared = _prepare(renewal_id, runtime=runtime)
        if prepared.invocation is not None:
            _preflight(prepared, runtime=runtime)
            response = invoke_renewal_request(prepared.invocation, runtime=runtime)
            _retain(prepared.invocation, response, runtime=runtime)
        return review_retained_renewal(renewal_id, runtime=runtime, translate=translate)
    except Exception as error:
        value = getattr(error, 'code', None)
        code = value if type(value) is str and re.fullmatch(r'[a-z][a-z0-9_]{0,100}', value) else 'renewal_request_review'
        uncertain = getattr(error, 'commit_uncertain', False) is True
    raise NativeRenewalError(code, translate(REVIEW), commit_uncertain=uncertain)
