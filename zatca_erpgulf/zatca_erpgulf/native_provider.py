"""Adopt owned issuance from saved Sales/POS entry and worker identifiers.

Unmarked legacy owners retain their paths unless native-only policy closes them.
Native markers are persistent opt-in;
turning rollout off never sends them through legacy counters/HTTP. This facade
does not install/activate a chain, create an ERP document, publish File/QR output,
repair history or authorize automatic unknown-outcome retries.
"""

from .credential_material import NATIVE_OWNER_MARKER as MARKER
from .credential_settings import _resolve_owner_record_from_saved_company
from .dispatch_record_codec import _identifier,DispatchRecordError
from .issuing_attempt import IssuingAttemptError
from .native_dispatch import (
    dispatch_saved_invoice,prepare_saved_invoice,read_retained_invoice,
    NativeDispatchOutcome,RetainedNativeIssuance,NativeDispatchError,
)
from .native_delivery import delivery_decision,native_delivery,NativeDeliveryError
from .native_onboarding import native_mode_enabled,NativeOnboardingError
from .native_preparation import active_preparation
from .dispatch_store import DispatchStoreError
from .worker_transaction import WorkerTransactionError
from .permission_compat import saved_row_has_permission
from .operation_messages import mute_operation_messages
from .zatca_runtime import is_zatca_invoice_enabled,resolve_zatca_phase,PHASE_2_VALUE
from .native_only_policy import configured as native_only_configured, enabled as native_only_enabled, REVIEW as NATIVE_ONLY_REVIEW


REVIEW='The native ZATCA invoice operation needs review. Check its saved issuance and response before retrying; no automatic replacement was performed.'
RENEWAL_HOLD='This issuing unit is paused for certificate renewal. Review its saved renewal before preparing or sending more invoices. Existing originals and responses remain retained.'
ACCEPTED=('REPORTING_MATCHED','REPORTING_DUPLICATE_MATCHED','CLEARANCE_MATCHED','CLEARANCE_DUPLICATE_MATCHED')


class NativeProviderError(IssuingAttemptError):
    def __init__(self,code):
        super().__init__(code)
        self.template=(NATIVE_ONLY_REVIEW if code.startswith('native_only_') else
            RENEWAL_HOLD if code=='dispatch_chain_renewal_hold' else REVIEW)
        self.args=(self.template,)


def _schema_available(runtime):
    getter=getattr(runtime,'get_meta',None)
    if not callable(getter):
        return False
    meta=getter('Company')
    has_field=getattr(meta,'has_field',None)
    return callable(has_field) and has_field(MARKER) is True


def _permitted(runtime,document,*,write=False):
    for operation in ('read','write') if write else ('read',):
        if not saved_row_has_permission(runtime.has_permission,document.doctype,operation,
                doc=document,user=runtime.session.user):
            raise NativeProviderError('native_provider_source_access')


def _selection(runtime,doctype,invoice_name,source,*,write=True):
    """Resolve saved ownership; publication needs READ, processing also WRITE."""
    hint=source.get('custom_zatca_issuing_unit') if source is not None else None
    strict = write and native_only_configured(runtime)
    if not strict and not (type(hint) is str and hint.startswith('egs:')) and not _schema_available(runtime):
        return None
    source=runtime.get_doc(doctype,invoice_name)
    if source.doctype!=doctype or source.name!=invoice_name:
        raise NativeProviderError('native_provider_source_identity')
    _permitted(runtime,source,write=write)
    company=runtime.get_doc('Company',source.company)
    _permitted(runtime,company)
    source_marker=source.get('custom_zatca_issuing_unit')
    source_native=type(source_marker) is str and source_marker.startswith('egs:')
    if source_native:
        _identifier(source_marker[4:])
        return source,company  # Retained reads do not need current owner settings.
    strict = (strict and is_zatca_invoice_enabled(company) and resolve_zatca_phase(company)==PHASE_2_VALUE
        and native_only_enabled(runtime))
    if not source_native and not _schema_available(runtime):
        if strict:
            raise NativeProviderError('native_only_schema_required')
        return None
    def load(doctype,name):
        value=runtime.get_doc(doctype,name)
        if (value.doctype,value.name)!=(doctype,name):
            raise NativeProviderError('native_provider_owner_identity')
        _permitted(runtime,value)
        return value
    selected,_kind=_resolve_owner_record_from_saved_company(company,source,load_doc=load)
    marker=selected.get(MARKER)
    if marker not in (None,''):
        _identifier(marker)
    if not source_native and marker in (None,''):
        if strict:
            raise NativeProviderError('native_only_registration_required')
        return None
    _permitted(runtime,selected)
    return source,company


def _result(doctype,name,value):
    if type(value) is RetainedNativeIssuance:
        status='PREPARED' if value.state=='PREPARED' else 'ERROR' if value.state=='REJECTED' else 'REVIEW'
        return {'status':status,'accepted':False,'source_doctype':doctype,'source_name':name,
                'issuance_id':value.record_id,'state':value.state,'reused':value.reused}
    if type(value) is not NativeDispatchOutcome:
        raise NativeProviderError('native_provider_result_contract')
    accepted=value.current and value.outcome in ACCEPTED
    status='SUCCESS' if accepted else 'ERROR' if value.outcome=='VALIDATION_REJECTED' else 'REVIEW'
    return {'status':status,'accepted':accepted,'source_doctype':doctype,'source_name':name,
            'issuance_id':value.issuance_id,'attempt_id':value.attempt_id,'outcome':value.outcome,
            'current':value.current,'warning_count':value.warning_count,'has_warnings':value.has_warnings,
            'reused':value.reused_accepted,'source_projected':value.source_projected}


def _run(doctype,invoice_name,*,runtime,translate,build,intent,source,expected_issuance_id=None,retry_attempt_id=None,retry_fence_token=None):
    if doctype not in ('Sales Invoice','POS Invoice') or type(invoice_name) is not str or not invoice_name or not callable(build):
        raise NativeProviderError('native_provider_source_identity')
    if active_preparation(runtime) is not None:
        return None  # The fixed generator now runs inside its owned preparation.
    if expected_issuance_id is None and intent in ('entry','manual','scheduled','submit'):
        if retry_attempt_id is not None or retry_fence_token is not None:
            raise NativeProviderError('native_explicit_retry_operation')
        from .legacy_projection import maybe_reuse_reviewed_legacy
        historical=maybe_reuse_reviewed_legacy(doctype,invoice_name,runtime=runtime,translate=translate)
        if historical is not None: return historical
    selection=_selection(runtime,doctype,invoice_name,source)
    if selection is None:
        return None
    source,company=selection
    with mute_operation_messages(runtime):
        try:
            return _run_selected(doctype,invoice_name,runtime=runtime,translate=translate,build=build,
                intent=intent,source=source,company=company,expected_issuance_id=expected_issuance_id,
                retry_attempt_id=retry_attempt_id,retry_fence_token=retry_fence_token)
        except Exception as error:
            from .template_vat_source import DeclaredVatError
            from .pos_financial_xml import PosFinancialError
            if isinstance(error,(DeclaredVatError,PosFinancialError)):
                # Child throws were muted by this scope. The outer boundary
                # must present the fiscal reason once after restoring flags.
                error._native_financial_display_deferred=True
            raise


def _run_selected(doctype,invoice_name,*,runtime,translate,build,intent,source,company,expected_issuance_id=None,retry_attempt_id=None,retry_fence_token=None):
    if not is_zatca_invoice_enabled(company) or resolve_zatca_phase(company)!=PHASE_2_VALUE:
        return {'status':'SKIPPED','accepted':False,'reason':'company_policy_changed'}
    retained=read_retained_invoice(doctype,invoice_name,runtime=runtime,
        **({'require_origin':True} if intent=='recovery' else {}))
    if expected_issuance_id is not None and (retained is None or retained.issuance_id!=expected_issuance_id):
        raise NativeProviderError('native_expected_issuance_changed')
    expected={} if expected_issuance_id is None else {'expected_issuance_id':expected_issuance_id}
    if retained is not None and retained.accepted:
        value=dispatch_saved_invoice(doctype,invoice_name,runtime=runtime,translate=translate,build=build,**expected)
        return _result(doctype,invoice_name,value)
    if not native_mode_enabled(runtime):
        raise NativeProviderError('native_provider_rollout_disabled')
    retry=intent=='retry'
    if retry:
        if (retained is None or expected_issuance_id is None or retry_attempt_id is None or retry_fence_token is None
                or retained.state not in ('DISPATCHING','OUTCOME_UNKNOWN') or retained.attempt_id!=retry_attempt_id):
            raise NativeProviderError('native_explicit_retry_binding')
    elif retry_attempt_id is not None or retry_fence_token is not None:
        raise NativeProviderError('native_explicit_retry_operation')
    if not retry and retained is not None and retained.state!='PREPARED':
        # A closed schedule cannot hide an already uncertain/rejected original
        # behind a harmless waiting result. Ordinary processing never retries it.
        return {'status':'ERROR' if retained.state=='REJECTED' else 'REVIEW','accepted':False,
            'source_doctype':doctype,'source_name':invoice_name,'issuance_id':retained.issuance_id,
            'state':retained.state,'reused':True}
    effective_intent='manual' if retry else intent
    origin=None
    if intent=='recovery':
        if (retained is None or expected_issuance_id is None or retained.attempt_id is not None
                or retained.generation_origin is None):
            raise NativeProviderError('native_recovery_origin_required')
        origin=retained.generation_origin
        if origin['actor']!=runtime.session.user or origin['action']!='DISPATCH':
            raise NativeProviderError('native_recovery_actor_or_authorization')
        effective_intent=origin['intent']
    customer=runtime.get_doc('Customer',source.customer)
    _permitted(runtime,customer)
    original_xml=retained.original_xml if retained is not None and (retained.state=='PREPARED' or retry) else None
    decision=delivery_decision(company,customer,effective_intent,original_xml=original_xml)
    if origin is not None and (decision.method!=origin['method'] or decision.simplified!=origin['simplified']
            or decision.action=='PREPARE'):
        raise NativeProviderError('native_recovery_policy_changed')
    if decision.action=='SKIP':
        # This branch precedes preparation/reservation/transport. Only a still
        # enabled Background schedule outside its current window may wait; other
        # policy changes remain a review and cannot authorize automatic replay.
        reason='outside_company_window' if effective_intent=='scheduled' and decision.method=='Background' else 'company_policy_changed'
        return {'status':'SKIPPED','accepted':False,'reason':reason}
    if retained is not None and decision.action=='PREPARE':
        return _result(doctype,invoice_name,RetainedNativeIssuance(retained.issuance_id,retained.state,True,doctype,invoice_name))
    # Bind ordinary retained dispatch as well as attached-XML admission to the
    # exact version supplying its classification; no newer version can replace it.
    if retained is not None and not expected:
        expected={'expected_issuance_id':retained.issuance_id}
    with native_delivery(runtime,source,effective_intent,decision,original_xml=original_xml):
        operation=prepare_saved_invoice if decision.action=='PREPARE' else dispatch_saved_invoice
        value=operation(doctype,invoice_name,runtime=runtime,translate=translate,build=build,**expected,
            **({'retry_attempt_id':retry_attempt_id,'retry_fence_token':retry_fence_token} if retry else {}))
    return _result(doctype,invoice_name,value)


def maybe_process_native_invoice(doctype,invoice_name,*,runtime,translate,build,intent='entry',source=None):
    """Internal fixed-callsite facade; None means the legacy path remains selected.

    All caller-supplied invoice/Company/credential content is ignored. The build
    callback belongs to the server entry, never a serialized or whitelisted input.
    No HTTP200/local status/UUID alone becomes a successful public result.
    """
    return reviewed_native_operation(lambda:_run(doctype,invoice_name,runtime=runtime,translate=translate,
        build=build,intent=intent,source=source),runtime=runtime,translate=translate)


def reviewed_native_operation(operation,*,runtime,translate):
    """One English diagnostic and translated review for fixed native adapters."""
    from .template_vat_source import DeclaredVatError
    from .pos_financial_xml import PosFinancialError
    failed=None
    try:
        return operation()
    except (DeclaredVatError, PosFinancialError) as error:
        # Financial builders already emit one translated review and canonical
        # English diagnostic. Preserve that exception instead of appending a
        # generic native error and losing the actual fiscal rejection code.
        if error.diagnostic_logged and not getattr(error,'_native_financial_display_deferred',False):
            raise
        if not error.diagnostic_logged:
            runtime.log_error(title='Native ZATCA financial review', message=f'{error.code}: {error}')
            error.diagnostic_logged=True
        display=(error.display_message(translate) if isinstance(error,PosFinancialError)
                 else translate(error.template))
        error._native_financial_display_deferred=False
        runtime.throw(display,exc=error)
        raise
    except Exception as error:
        failed=error.code if isinstance(error,(IssuingAttemptError,NativeDispatchError,NativeDeliveryError,
            NativeOnboardingError,DispatchStoreError,DispatchRecordError,WorkerTransactionError)) else 'native_provider_operation_review'
    review=NativeProviderError(failed)
    runtime.log_error(title='Native ZATCA invoice review',message=f'{failed}: {review.template}')
    review.diagnostic_logged=True
    runtime.throw(translate(review.template),exc=review)
    raise review


def process_native_saved_source(source,*,runtime,translate,intent):
    """Use the original fixed validator/route dispatcher inside native preparation."""
    if source.doctype=='Sales Invoice':
        from .sign_invoice import _process_submitted_invoice
    elif source.doctype=='POS Invoice':
        from .pos_sign import _process_submitted_invoice
    else:
        raise NativeProviderError('native_provider_doctype')
    return maybe_process_native_invoice(source.doctype,source.name,runtime=runtime,translate=translate,
        build=lambda locked:_process_submitted_invoice(locked,bypass_background_check=True),intent=intent,source=source)
