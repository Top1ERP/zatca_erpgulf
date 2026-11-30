"""Single renewal PATCH for a previously committed, drained issuer request.

This internal adapter grants no drain/activation permission. The coordinator
must qualify those separately before constructing this transient capability.
There is no RPC, worker entrypoint, retry or automatic POST fallback here.
"""

from dataclasses import dataclass, field
import hashlib
import re

from .api_routing import ApiRoute, ENVIRONMENT_FIELDS, resolve_api_route
from .dispatch_record_codec import _identifier
from .native_transport import NativeTransportError, _exchange
from .onboarding_response import MAX_RESPONSE_BYTES


@dataclass(frozen=True, repr=False)
class RenewalInvocation:
    record_id: str
    renewal_id: str
    old_chain_id: str
    fence_token: str
    owner_key: str
    preparation_sha256: str
    pause_sha256: str
    old_certificate_sha256: str
    site: str
    actor: str
    route: ApiRoute = field(repr=False)
    request_sha256: str
    request_bytes: bytes = field(repr=False)
    otp: str = field(repr=False)
    authorization: str = field(repr=False)

    def __reduce_ex__(self, protocol):
        raise TypeError('renewal_invocation_not_serializable')


def invoke_renewal_request(invocation, *, runtime):
    """Use the old Production credential plus OTP, and the new CSR body once."""
    from .deferred_submission import reject_submit_hook_transport
    from .worker_transaction import OWNED_WORKER
    from .credential_snapshot import authentication_certificate_der
    reject_submit_hook_transport(runtime, lambda message: message)
    failed = False
    try:
        value = invocation
        if OWNED_WORKER.get() is not None or type(value) is not RenewalInvocation or type(value.route) is not ApiRoute:
            raise ValueError
        for identifier in (value.record_id, value.renewal_id, value.old_chain_id, value.fence_token):
            _identifier(identifier)
        for digest in (value.owner_key, value.preparation_sha256, value.pause_sha256,
                       value.old_certificate_sha256, value.request_sha256):
            if type(digest) is not str or not re.fullmatch(r'[0-9a-f]{64}', digest):
                raise ValueError
        route = value.route
        if (route.endpoint != 'production/csids' or type(route.url) is not str or len(route.url) > 4096
                or not route.url.endswith('/'+route.endpoint)):
            raise ValueError
        resolved = resolve_api_route({'custom_select': route.environment,
            ENVIRONMENT_FIELDS[route.environment]: route.url[:-len('/'+route.endpoint)]}, route.endpoint,
            onboarding_only=True, method='PATCH')
        if (route != resolved or type(value.request_bytes) is not bytes
                or not 0 < len(value.request_bytes) <= 256 * 1024
                or hashlib.sha256(value.request_bytes).hexdigest() != value.request_sha256
                or runtime.local.site != value.site or runtime.session.user != value.actor
                or type(value.otp) is not str or not re.fullmatch(r'[0-9]{6}', value.otp)
                or type(value.authorization) is not str or not value.authorization.startswith('Basic ')
                or not 6 < len(value.authorization) <= 512 * 1024 + 6
                or any(ord(c) < 33 or ord(c) > 126 for c in value.authorization.removeprefix('Basic '))
                or hashlib.sha256(authentication_certificate_der(value.authorization)).hexdigest() != value.old_certificate_sha256):
            raise ValueError
        headers = {'accept': 'application/json', 'accept-language': 'en', 'Accept-Version': 'V2',
            'Content-Type': 'application/json', 'Accept-Encoding': 'identity',
            'OTP': value.otp, 'Authorization': value.authorization}
    except Exception:
        failed = True
    if failed:
        raise NativeTransportError('renewal_transport_binding')
    return _exchange(route.url, value.request_bytes, headers, max_response_bytes=MAX_RESPONSE_BYTES, method='PATCH')


@dataclass(frozen=True,repr=False)
class RenewalFollowupInvocation:
    """One committed pending-credential POST; never serialize or queue it."""
    record_id: str
    renewal_id: str
    old_chain_id: str
    root_attempt: str
    fence_token: str
    owner_key: str
    compliance_certificate_sha256: str
    site: str
    actor: str
    route: ApiRoute = field(repr=False)
    request_sha256: str
    request_bytes: bytes = field(repr=False)
    authorization: str = field(repr=False)

    def __reduce_ex__(self,protocol):raise TypeError('renewal_followup_invocation_not_serializable')


def invoke_renewal_followup(invocation,*,runtime):
    """Use pending Compliance authentication exactly once, after owned cleanup."""
    from .deferred_submission import reject_submit_hook_transport
    from .worker_transaction import OWNED_WORKER
    from .credential_snapshot import authentication_certificate_der
    reject_submit_hook_transport(runtime,lambda message:message)
    failed=False
    try:
        value=invocation
        if OWNED_WORKER.get() is not None or type(value) is not RenewalFollowupInvocation or type(value.route) is not ApiRoute:
            raise ValueError
        for identifier in (value.record_id,value.renewal_id,value.old_chain_id,value.root_attempt,value.fence_token):_identifier(identifier)
        for digest in (value.owner_key,value.compliance_certificate_sha256,value.request_sha256):
            if type(digest) is not str or not re.fullmatch(r'[0-9a-f]{64}',digest):raise ValueError
        route=value.route
        if (route.endpoint not in ('compliance/invoices','production/csids') or route.required_credential!='compliance'
                or type(route.url) is not str or len(route.url)>4096 or not route.url.endswith('/'+route.endpoint)):
            raise ValueError
        expected=resolve_api_route({'custom_select':route.environment,ENVIRONMENT_FIELDS[route.environment]:
            route.url.removesuffix('/'+route.endpoint)},route.endpoint,onboarding_only=True)
        if (route!=expected or type(value.request_bytes) is not bytes or not 0<len(value.request_bytes)<=16*1024*1024
                or hashlib.sha256(value.request_bytes).hexdigest()!=value.request_sha256
                or runtime.local.site!=value.site or runtime.session.user!=value.actor
                or hashlib.sha256(authentication_certificate_der(value.authorization)).hexdigest()!=value.compliance_certificate_sha256):
            raise ValueError
        headers={'accept':'application/json','accept-language':'en','Accept-Version':'V2','Content-Type':'application/json',
            'Accept-Encoding':'identity','Authorization':value.authorization}
    except Exception:failed=True
    if failed:raise NativeTransportError('renewal_followup_transport_binding')
    return _exchange(route.url,value.request_bytes,headers,max_response_bytes=MAX_RESPONSE_BYTES,method='POST')
