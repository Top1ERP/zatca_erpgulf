"""Exact-capture recovery behind explicit committed legacy commands.

The separate command registration/fixed worker owns explicit initial/retry/303
admission; this module exposes only a read-only RPC. Tests replace transport
completely. Fleet activation and actual authority calls remain separately gated.
"""

from dataclasses import dataclass, field
from datetime import timezone
import re

import frappe
from frappe import _
from cryptography import x509

from .api_routing import resolve_api_route
from .credential_material import CredentialOwner, NATIVE_OWNER_MARKER, authorization_for_owner
from .credential_snapshot import authentication_certificate_der
from .dispatch_record_codec import _identifier
from .dispatch_store import DispatchStoreError
from .egs_unit_store import certificate_epoch_key
from .epoch_activation import active_epoch_proof
from .epoch_company import load_epoch_company
from .legacy_archive import load_captured_source
from .legacy_delivery_codec import sha
from .legacy_delivery_review import load_delivery_review
from .legacy_recovery_codec import validate_request, stamp
from .legacy_recovery_store import LegacyRecoveryStore
from .native_onboarding import native_mode_enabled
from .native_only_policy import enabled as native_only_enabled
from .native_registration import _saved
from .native_transport import NativeInvocation, NativeResponse, invoke_saved_request
from .operation_messages import mute_operation_messages
from .worker_transaction import owned_worker_transaction, OWNED_WORKER, current_database, _callbacks_empty
from .zatca_runtime import is_zatca_invoice_enabled, resolve_zatca_phase, PHASE_2_VALUE


REVIEW = 'The saved legacy recovery operation needs review. Preserve the recorded attempts and responses before continuing. No invoice was regenerated and no invoice counter was changed.'
SUMMARY = 'Recovery review: {0} attempts; {1} matching responses; {2} attempts without a retained response. Matching delivery without unresolved recorded attempts: {3}. This does not establish complete EGS or worker history.'
LINKED_CORRECTION = 'A linked correction already exists. Review its preparation request or current invoice instead of registering another correction. The rejected original remains preserved.'


class LegacyRecoveryError(RuntimeError):
    http_status_code = 417

    def __init__(self, code, message=REVIEW, *, commit_uncertain=False):
        self.code, self.commit_uncertain = code, commit_uncertain
        super().__init__(message)


@dataclass(frozen=True, repr=False)
class RecoveryReference:
    review_id: str
    attempt_id: str
    fence_token: str
    attempt_sha256: str
    chain_id: str
    request_sha256: str
    site: str
    actor: str

    def __reduce_ex__(self, protocol):
        raise TypeError('legacy_recovery_reference_not_serializable')


@dataclass(frozen=True, repr=False)
class RecoveryInvocation:
    reference: RecoveryReference
    transport: NativeInvocation = field(repr=False)
    certificate_sha256: str

    def __reduce_ex__(self, protocol):
        raise TypeError('legacy_recovery_invocation_not_serializable')


def reference(request, owner):
    return RecoveryReference(request['delivery_review'],request['record_id'],request['fence_token'],
        sha(validate_request(request)),request['chain'],request['request_sha256'],owner.site,owner.actor)


def _current(loaded, *, runtime, owner):
    """Current saved production authentication, without parsing a signing key.

    Only the still-selected legacy certificate can recover its old originals.
    Local renewal must be cancelled before starting another recovery request;
    late response custody remains available independently of that hold.
    """
    if not native_mode_enabled(runtime) or not native_only_enabled(runtime):
        raise DispatchStoreError('legacy_recovery_policy_required')
    original=loaded.retained.header; source=loaded.captured.source; store=loaded.store
    if source.get('custom_zatca_issuing_unit') != original['source_unit']:
        raise DispatchStoreError('legacy_recovery_corrected_original')
    if source.get('docstatus')!=1 or original['source_docstatus']!=1:
        raise DispatchStoreError('legacy_recovery_submitted_source_required')
    target=_saved(runtime,original['owner_doctype'],original['owner_name'],owner.actor,write=True)
    units=store._sql('SELECT active_epoch_id FROM `tabZATCA EGS Unit` WHERE name=%s FOR UPDATE NOWAIT',(original['unit_id'],))
    if len(units)!=1:raise DispatchStoreError('legacy_recovery_active_unit_required')
    chain_id=_identifier(units[0]['active_epoch_id'])
    company,kind,environment=load_epoch_company(chain_id,target,runtime=runtime,owner=owner)
    chain=store.lock_chain_reference(chain_id)
    proof=active_epoch_proof(store,chain)
    if (chain['registration_kind']!='LEGACY_REVIEWED' or chain['active']!=1
            or chain['active_owner_key']!=original['owner_key'] or target.get(NATIVE_OWNER_MARKER)!=chain_id
            or chain['owner_key']!=original['owner_key'] or proof['unit_id']!=original['unit_id']
            or int(original['icv'])>int(proof['seed_icv']) or chain['active_attempt'] is not None
            or chain['certificate_sha256']!=original['certificate_sha256']
            or chain['public_key_sha256']!=original['public_key_sha256']
            or environment!=original['environment'] or not is_zatca_invoice_enabled(company)
            or resolve_zatca_phase(company)!=PHASE_2_VALUE):
        raise DispatchStoreError('legacy_recovery_current_issuer_changed')
    holds=store._sql('SELECT renewal_hold,legacy_recovery_attempt FROM `tabZATCA Issuing Chain` WHERE name=%s '
        'FOR UPDATE NOWAIT',(chain_id,))
    if (len(holds)!=1 or holds[0]['renewal_hold'] not in (None,'')
            or holds[0]['legacy_recovery_attempt']!=loaded.row['active_attempt']):
        raise DispatchStoreError('legacy_recovery_current_hold')
    if chain_id!=original['review_id']:
        current=load_captured_source(chain_id,source.doctype,source.name,original['file_id'],
            runtime=runtime,owner=owner,require_source_write=True)
        if current.artifact.xml_bytes!=loaded.captured.artifact.xml_bytes:
            raise DispatchStoreError('legacy_recovery_current_capture_changed')
    values=company.as_dict() if hasattr(company,'as_dict') else vars(company)
    # Endpoint is selected after reviewing the recorded initial/retry/303 action.
    route=resolve_api_route(values,original['endpoint'])
    if route.environment!=original['environment'] or sha(route.url.removesuffix('/'+route.endpoint).encode())!=original['base_url_sha256']:
        raise DispatchStoreError('legacy_recovery_route_changed')
    credentials=CredentialOwner(company.name,target.doctype,target.name,kind,
        target.as_dict() if hasattr(target,'as_dict') else vars(target))
    authorization=authorization_for_owner(credentials,'production').header
    der=authentication_certificate_der(authorization)
    leaf=x509.load_der_x509_certificate(der)
    before=getattr(leaf,'not_valid_before_utc',None)
    after=getattr(leaf,'not_valid_after_utc',None)
    before=before if before is not None else leaf.not_valid_before.replace(tzinfo=timezone.utc)
    after=after if after is not None else leaf.not_valid_after.replace(tzinfo=timezone.utc)
    now=owner.utc_now().replace(tzinfo=timezone.utc)
    if (sha(der)!=original['certificate_sha256'] or not before<=now<after
            or certificate_epoch_key(environment,sha(der))!=proof['epoch_certificate_key']):
        raise DispatchStoreError('legacy_recovery_authentication_changed')
    from .submission_intent import require_bound_source
    require_bound_source(runtime,source,chain_id,owner=owner)
    return chain,values,authorization


def _prepare(record_id,reason,*,runtime,mode='initial',previous_attempt=None,previous_fence=None):
    _identifier(record_id)
    with owned_worker_transaction(runtime) as owner:
        store=LegacyRecoveryStore(owner)
        loaded=load_delivery_review(record_id,runtime=runtime,owner=owner,store=store,require_source_write=True)
        history=store.history(loaded,runtime=runtime)
        if mode=='initial' and history['attempts']:
            prior=history['attempts'][-1]
            if prior['receipt'] is None:raise DispatchStoreError('legacy_recovery_explicit_retry_required')
            if store.settle(reference(prior['request'],owner)):owner.commit()
            return None
        chain,values,authorization=_current(loaded,runtime=runtime,owner=owner)
        request=store.reserve(loaded,history,chain=chain,mode=mode,reason=reason,
            previous_attempt=previous_attempt,previous_fence=previous_fence)
        route=resolve_api_route(values,request['endpoint'])
        ref=reference(request,owner)
        invocation=RecoveryInvocation(ref,NativeInvocation(record_id,ref.attempt_id,ref.fence_token,request['owner_key'],
            ref.chain_id,owner.site,owner.actor,route,authorization,request['request_sha256'],loaded.retained.request_bytes),
            loaded.retained.header['certificate_sha256'])
        owner.commit()
        return invocation


def _preflight(invocation,*,runtime):
    ref=invocation.reference
    with owned_worker_transaction(runtime) as owner:
        store=LegacyRecoveryStore(owner)
        loaded=load_delivery_review(ref.review_id,runtime=runtime,owner=owner,store=store,require_source_write=True)
        history=store.history(loaded,runtime=runtime)
        chain,values,authorization=_current(loaded,runtime=runtime,owner=owner)
        last=history['attempts'][-1];request=last['request']
        route=resolve_api_route(values,request['endpoint'])
        if (owner.site!=ref.site or owner.actor!=ref.actor or loaded.row['active_attempt']!=ref.attempt_id
                or last['receipt'] is not None or reference(request,owner)!=ref or chain['record_id']!=ref.chain_id
                or route!=invocation.transport.route or authorization!=invocation.transport.authorization
                or loaded.retained.request_bytes!=invocation.transport.request_bytes
                or owner.utc_now()>=stamp(request['lease_expires_at_utc'])):
            raise DispatchStoreError('legacy_recovery_preflight_changed')


def invoke_recovery(invocation,*,runtime):
    """Internal adapter only; exact request, no DB lock, TLS/no automatic retry."""
    if type(invocation) is not RecoveryInvocation:
        raise DispatchStoreError('legacy_recovery_transport_binding')
    ref=invocation.reference;value=invocation.transport
    database=current_database(runtime)
    if (type(value) is not NativeInvocation or OWNED_WORKER.get() is not None
            or type(getattr(database,'transaction_writes',None)) is not int or database.transaction_writes!=0
            or not _callbacks_empty(database)
            or runtime.local.site!=ref.site or runtime.session.user!=ref.actor
            or value.issuance_id!=ref.review_id or value.attempt_id!=ref.attempt_id or value.fence_token!=ref.fence_token
            or value.request_sha256!=ref.request_sha256 or sha(value.request_bytes)!=ref.request_sha256
            or sha(authentication_certificate_der(value.authorization))!=invocation.certificate_sha256):
        raise DispatchStoreError('legacy_recovery_transport_binding')
    return invoke_saved_request(value,runtime=runtime)


def _retain(invocation,response,*,runtime):
    ref=invocation.reference
    if type(response) is not NativeResponse or runtime.local.site!=ref.site or runtime.session.user!=ref.actor:
        raise DispatchStoreError('legacy_recovery_response_owner')
    with owned_worker_transaction(runtime) as owner:
        if LegacyRecoveryStore(owner).retain(ref,response):owner.commit()
    # A settlement failure cannot roll back the committed raw response.
    with owned_worker_transaction(runtime) as owner:
        if LegacyRecoveryStore(owner).settle(ref):owner.commit()


def inspect_recovery_review(record_id,*,runtime,translate=str):
    _identifier(record_id)
    with owned_worker_transaction(runtime) as owner:
        store=LegacyRecoveryStore(owner)
        loaded=load_delivery_review(record_id,runtime=runtime,owner=owner,store=store)
        history=store.history(loaded,runtime=runtime)
        last=history['attempts'][-1] if history['attempts'] else None
        linked=loaded.captured.source.get('custom_zatca_issuing_unit') != loaded.retained.header['source_unit']
        return dict(record_id=record_id,attempt_count=len(history['attempts']),matching_responses=history['matched'],
            linked_correction_present=linked,
            unknown_attempts=history['unknown'],recorded_delivery_closed=history['closed'],
            attempt_id=None if last is None else last['request']['record_id'],
            fence_token=None if last is None else last['request']['fence_token'],
            outcome='UNCONFIRMED' if last is None else last['outcome'] or 'OUTCOME_UNKNOWN',
            message=translate(SUMMARY).format(len(history['attempts']),history['matched'],history['unknown'],
                translate('Yes' if history['closed'] else 'No'))+(' '+translate(LINKED_CORRECTION) if linked else ''))


def recover_legacy_delivery_review(record_id,reason,*,runtime,mode='initial',previous_attempt=None,previous_fence=None):
    """Internal coordinator used by the committed command's fixed worker.

    Unknown commit/HTTP outcomes never replay automatically. Raw receipt commits
    precede settlement/assessment; source statuses, keys, XML and ICV stay intact.
    """
    try:
        invocation=_prepare(record_id,reason,runtime=runtime,mode=mode,
            previous_attempt=previous_attempt,previous_fence=previous_fence)
        if invocation is not None:
            _preflight(invocation,runtime=runtime)
            response=invoke_recovery(invocation,runtime=runtime)
            _retain(invocation,response,runtime=runtime)
        return inspect_recovery_review(record_id,runtime=runtime)
    except Exception as error:
        value=getattr(error,'code',None)
        code=value if type(value) is str and re.fullmatch(r'[a-z][a-z0-9_]{0,100}',value) else 'legacy_recovery_unconfirmed'
        uncertain=getattr(error,'commit_uncertain',False) is True
    raise LegacyRecoveryError(code,commit_uncertain=uncertain)


@frappe.whitelist(methods=['GET'])
def inspect_saved_recovery(record_id):
    code=None
    try:
        with mute_operation_messages(frappe):
            result=inspect_recovery_review(record_id,runtime=frappe,translate=_)
    except Exception as error:
        value=getattr(error,'code',None)
        code=value if type(value) is str and re.fullmatch(r'[a-z][a-z0-9_]{0,100}',value) else 'legacy_recovery_review_unconfirmed'
    if code is not None:
        try:frappe.log_error(title='ZATCA saved legacy recovery review',message=code)
        except Exception:pass
        raise LegacyRecoveryError(code,_(REVIEW))
    return result
