"""Fixed-callsite native facade with explicit orchestration doubles only."""

from types import SimpleNamespace
from unittest.mock import Mock
import inspect
import csv
from pathlib import Path

import pytest

from zatca_erpgulf.zatca_erpgulf import native_provider as provider, native_delivery as delivery, deferred_submission
from zatca_erpgulf.zatca_erpgulf.native_dispatch import NativeDispatchOutcome,RetainedNativeIssuance,RetainedNativeView
from zatca_erpgulf.zatca_erpgulf.tests.test_credential_selection import Document
from zatca_erpgulf.zatca_erpgulf.tests.test_item_template_mode import ROUTES,isolated,route_boundary
from zatca_erpgulf.ksa_compliance import field_compat


UNIT='30000000-0000-4000-8000-000000000001'
CLASSIFIED_XML=(b'<Invoice xmlns="urn:oasis:names:specification:ubl:schema:xsd:Invoice-2" '
    b'xmlns:cbc="urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2">'
    b'<cbc:InvoiceTypeCode name="0200000">388</cbc:InvoiceTypeCode></Invoice>')


@pytest.mark.parametrize('kind', ['sales', 'pos'])
@pytest.mark.parametrize('logged', [True, False])
@pytest.mark.parametrize('language', ['en', 'ar'])
def test_native_financial_errors_preserve_one_localized_review_and_english_diagnostic(kind, logged, language):
    from zatca_erpgulf.zatca_erpgulf.template_vat_source import DeclaredVatError, SOURCE
    from zatca_erpgulf.zatca_erpgulf.pos_financial_xml import PosFinancialError, RECALCULATE
    with (Path(__file__).resolve().parents[2] / 'translations/ar.csv').open() as stream:
        catalog = {row[0]: row[1] for row in csv.reader(stream) if len(row) > 1}
    translate = (lambda text: catalog.get(text, text)) if language == 'ar' else str
    error = (DeclaredVatError('fiscal_source', SOURCE, 'ERP=240.00; XML=230.00') if kind == 'sales'
             else PosFinancialError('reconciliation', RECALCULATE, 'ERP=240.00; XML=230.00'))
    display = error.display_message(translate) if kind == 'pos' else translate(error.template)
    def throwing(message, *, exc):
        raise exc
    runtime = SimpleNamespace(throw=Mock(side_effect=throwing), log_error=Mock())
    def operation():
        if logged:
            runtime.log_error(title='Builder financial review', message=f'{error.code}: {error}')
            error.diagnostic_logged = True
            runtime.throw(display, exc=error)
        raise error
    with pytest.raises(type(error)) as caught:
        provider.reviewed_native_operation(operation, runtime=runtime, translate=translate)
    assert caught.value is error and error.diagnostic_logged
    runtime.throw.assert_called_once_with(display, exc=error)
    runtime.log_error.assert_called_once()
    diagnostic = runtime.log_error.call_args.kwargs['message']
    assert error.code in diagnostic and 'ERP=240.00; XML=230.00' in diagnostic
    assert 'لم' not in diagnostic and not isinstance(caught.value, provider.NativeProviderError)
    if language == 'ar':
        assert display != error.template and any('\u0600' <= character <= '\u06ff' for character in display)


@pytest.fixture
def entry(monkeypatch):
    # This orchestration-only fixture supplies no SQL or historical store. Real
    # classification/cached custody is covered by the private runtime suites.
    from zatca_erpgulf.zatca_erpgulf import legacy_projection
    monkeypatch.setattr(legacy_projection,'maybe_reuse_reviewed_legacy',Mock(return_value=None))
    source=Document(doctype='Sales Invoice',name='SYNTHETIC',company='COMPANY',customer='BUYER',docstatus=1)
    company=Document(doctype='Company',name='COMPANY',custom_zatca_native_chain=UNIT,
        custom_zatca_invoice_enabled=1,custom_phase_1_or_2='Phase-2',custom_send_invoice_to_zatca='Live')
    customer=Document(doctype='Customer',name='BUYER',b2c=1)
    docs={(doc.doctype,doc.name):doc for doc in (source,company,customer)}
    def throw(message,*,exc):raise exc
    def permission(doctype,operation,*,doc,user,raise_exception=True):return True
    runtime=SimpleNamespace(local=SimpleNamespace(site='fictional.invalid'),session=SimpleNamespace(user='operator'),
        flags={},conf={'zatca_native_dispatch':1},get_meta=lambda dt:SimpleNamespace(has_field=lambda field:True),
        get_doc=Mock(side_effect=lambda dt,name:docs[dt,name]),has_permission=permission,
        log_error=Mock(),throw=Mock(side_effect=throw))
    monkeypatch.setattr(delivery,'get_alias_value',lambda group,doc,default:doc.get('b2c',default))
    monkeypatch.setattr(field_compat,'field_exists',lambda dt,name:hasattr(company,name))
    read=Mock(return_value=None)
    prepare=Mock(return_value=RetainedNativeIssuance('ISSUANCE','PREPARED',False,source.doctype,source.name))
    dispatch=Mock(return_value=NativeDispatchOutcome('ISSUANCE','ATTEMPT','REPORTING_MATCHED',True,0,False))
    monkeypatch.setattr(provider,'read_retained_invoice',read)
    monkeypatch.setattr(provider,'prepare_saved_invoice',prepare)
    monkeypatch.setattr(provider,'dispatch_saved_invoice',dispatch)
    build=Mock()
    def run(intent='entry'):
        return provider.maybe_process_native_invoice(source.doctype,source.name,runtime=runtime,translate=lambda text:'AR:'+text,
            build=build,intent=intent)
    return SimpleNamespace(source=source,company=company,customer=customer,runtime=runtime,read=read,
        prepare=prepare,dispatch=dispatch,run=run,build=build,docs=docs)


@pytest.mark.parametrize('kind', ['sales', 'pos'])
@pytest.mark.parametrize('parent_mute', [None, False, True])
@pytest.mark.parametrize('outer_review', [False, True])
def test_muted_native_child_financial_error_is_presented_once_after_exact_flag_restore(
        entry, monkeypatch, kind, parent_mute, outer_review):
    from zatca_erpgulf.zatca_erpgulf.template_vat_source import DeclaredVatError, SOURCE
    from zatca_erpgulf.zatca_erpgulf.pos_financial_xml import PosFinancialError, RECALCULATE
    e = entry
    if parent_mute is not None:
        e.runtime.flags['mute_messages'] = parent_mute
    before = e.runtime.flags.copy()
    error = DeclaredVatError('fiscal_source', SOURCE) if kind == 'sales' else PosFinancialError('reconciliation', RECALCULATE)
    visible, flags = [], []
    def throwing(message, *, exc):
        flags.append(e.runtime.flags.copy())
        if not e.runtime.flags.get('mute_messages'):
            visible.append(message)
        raise exc
    e.runtime.throw = Mock(side_effect=throwing)
    def operation(*args, **options):
        assert e.runtime.flags['mute_messages'] is True
        e.runtime.log_error(title='Builder financial review', message=f'{error.code}: {error}')
        error.diagnostic_logged = True
        e.runtime.throw('Muted child display', exc=error)
    monkeypatch.setattr(provider, '_run_selected', operation)
    with pytest.raises(type(error)) as caught:
        if outer_review:
            provider.reviewed_native_operation(e.run, runtime=e.runtime, translate=str)
        else:
            e.run()
    assert caught.value is error and e.runtime.flags == before and flags[-1] == before
    assert len(visible) == (0 if parent_mute is True else 1)
    assert 'Muted child display' not in visible
    e.runtime.log_error.assert_called_once()
    assert e.runtime.throw.call_count == 2  # One muted child and one outer owner.


@pytest.mark.parametrize('method,intent,status',[('Live','entry','SUCCESS'),('Batches','submit','PREPARED'),
    ('Background','entry','PREPARED'),('Batches','manual','SUCCESS')])
def test_native_operation_uses_the_owned_service_without_synthetic_authority_success(entry,method,intent,status):
    e=entry;e.company.custom_send_invoice_to_zatca=method
    result=e.run(intent)
    assert result['status']==status and result['accepted'] is (status=='SUCCESS')
    operation=e.dispatch if status=='SUCCESS' else e.prepare
    operation.assert_called_once()
    assert operation.call_args.kwargs['build'] is e.build and 'PRIVATE' not in str(result)
    assert delivery.CURRENT.get() is None


def test_unmarked_legacy_owner_does_not_enter_native_custody(entry):
    e=entry;e.company.custom_zatca_native_chain=None
    assert e.run() is None
    e.read.assert_not_called();e.prepare.assert_not_called();e.dispatch.assert_not_called()


def test_cached_verified_acceptance_needs_no_current_customer_key_or_enabled_rollout(entry):
    e=entry;e.source.custom_zatca_issuing_unit='egs:'+UNIT;e.runtime.conf['zatca_native_dispatch']=0
    e.company.custom_private_key='INVALID';del e.docs['Customer','BUYER']
    e.read.return_value=RetainedNativeView('ISSUANCE','ATTEMPT','REPORTED','REPORTING_MATCHED',True,0,False,b'PRIVATE-XML',None)
    result=e.run();assert result['accepted'] is True
    assert all(call.args[0]!='Customer' for call in e.runtime.get_doc.call_args_list)
    e.prepare.assert_not_called()


@pytest.mark.parametrize('state,status',[('PREPARED','PREPARED'),('REJECTED','ERROR'),('OUTCOME_UNKNOWN','REVIEW')])
def test_hold_policy_keeps_exact_custody_without_regeneration_or_retry(entry,state,status):
    e=entry;e.company.custom_send_invoice_to_zatca='Batches'
    e.read.return_value=RetainedNativeView('ISSUANCE',None,state,'RETAINED_ORIGINAL',False,0,False,CLASSIFIED_XML,None)
    result=e.run();assert result['status']==status and not result['accepted']
    e.prepare.assert_not_called();e.dispatch.assert_not_called()


@pytest.mark.parametrize('state',['REJECTED','DISPATCHING','OUTCOME_UNKNOWN','REVIEW_REQUIRED'])
def test_ordinary_manual_or_live_processing_does_not_blindly_retry_an_unconfirmed_attempt(entry,state):
    e=entry;e.read.return_value=RetainedNativeView('ISSUANCE','ATTEMPT',state,'RETAINED_ORIGINAL',False,0,False,b'PRIVATE',None)
    result=e.run('manual')
    assert not result['accepted'] and result['status'] in ('ERROR','REVIEW')
    e.prepare.assert_not_called();e.dispatch.assert_not_called()


@pytest.mark.parametrize('outcome,current',[('AUTHORIZATION_FAILED',True),('VALIDATION_REJECTED',True),('REPORTING_MATCHED',False)])
def test_unauthorized_rejected_or_stale_outcome_is_never_success(entry,outcome,current):
    entry.dispatch.return_value=NativeDispatchOutcome('ISSUANCE','ATTEMPT',outcome,current,0,False)
    result=entry.run();assert result['status']!='SUCCESS' and not result['accepted']


def test_native_review_has_one_translated_boundary_and_redacted_english_diagnostic(entry):
    e=entry
    def failed_child(*args,**kwargs):
        assert e.runtime.flags['mute_messages'] is True
        raise RuntimeError('PRIVATE-TOKEN-ERROR')
    e.dispatch.side_effect=failed_child
    with pytest.raises(provider.NativeProviderError) as failed:e.run()
    assert failed.value.__context__ is None and 'PRIVATE' not in str(failed.value)
    assert e.runtime.throw.call_args.args[0].startswith('AR:')
    e.runtime.throw.assert_called_once();e.runtime.log_error.assert_called_once()
    assert 'AR:' not in str(e.runtime.log_error.call_args) and 'PRIVATE' not in str(e.runtime.log_error.call_args)
    assert e.runtime.flags=={}


@pytest.mark.parametrize('route',ROUTES[:6])
def test_each_generator_hands_its_fixed_builder_to_the_facade_before_identity_preparation(route_boundary,monkeypatch,route):
    b=route_boundary;module,name,doctype,_=route;b.doc.doctype=doctype
    facade=Mock(return_value={'status':'PREPARED','accepted':False})
    monkeypatch.setattr(provider,'maybe_process_native_invoice',facade)
    result=inspect.unwrap(getattr(module,name))(b.doc.name)
    assert result['status']=='PREPARED'
    facade.assert_called_once()
    assert facade.call_args.args==(doctype,b.doc.name) and callable(facade.call_args.kwargs['build'])
    module.salesinvoice_data.assert_not_called()


def test_deferred_worker_consults_native_custody_before_a_legacy_success_status(entry,monkeypatch):
    e=entry;e.source.custom_zatca_status='REPORTED'
    facade=Mock(return_value={'status':'REVIEW','accepted':False})
    monkeypatch.setattr(provider,'maybe_process_native_invoice',facade)
    legacy=Mock()
    result=deferred_submission._execute_saved_invoice(e.source.doctype,e.source.name,runtime=e.runtime,
        translate=lambda text:text,process=legacy)
    assert result['status']=='REVIEW'
    facade.assert_called_once();legacy.assert_not_called()


@pytest.mark.parametrize('route',ROUTES[:2])
def test_manual_collection_returns_deferred_request_without_calling_legacy_resubmission(entry,monkeypatch,route):
    from zatca_erpgulf.zatca_erpgulf import collection_intent
    e=entry;module,_fn,doctype,_purpose=route
    e.docs.pop((e.source.doctype,e.source.name));e.source.doctype=doctype;e.docs[doctype,e.source.name]=e.source
    monkeypatch.setattr(module,'frappe',e.runtime)
    monkeypatch.setattr(module,'_',lambda text:text)
    owned=Mock(return_value={'status':'DEFERRED','accepted':False})
    monkeypatch.setattr(collection_intent,'register_native_collection',owned)
    legacy=Mock();monkeypatch.setattr(module,'zatca_background_on_submit',legacy)
    function=module.resubmit_invoices if doctype=='Sales Invoice' else module.resubmit_invoices_pos
    result=inspect.unwrap(function)([e.source.name])
    assert result[e.source.name]['status']=='DEFERRED' and result[e.source.name]['accepted'] is False
    assert owned.call_args.kwargs['intent']=='manual'
    legacy.assert_not_called()


def test_pos_manual_draft_uses_its_own_document_when_authorized_for_submission(entry,monkeypatch):
    from contextlib import nullcontext
    from zatca_erpgulf.zatca_erpgulf import native_draft_transaction
    # Collection identity only; actual savepoint ownership has private SQL tests.
    monkeypatch.setattr(native_draft_transaction,'protect_native_draft',lambda *args,**kwargs:nullcontext())
    from zatca_erpgulf.zatca_erpgulf import pos_sign
    e=entry;e.docs.pop((e.source.doctype,e.source.name));e.source.doctype='POS Invoice';e.source.docstatus=0
    e.docs['POS Invoice',e.source.name]=e.source;e.source.submit=Mock();e.company.custom_submit_or_not=1
    monkeypatch.setattr(pos_sign,'frappe',e.runtime)
    monkeypatch.setattr(pos_sign,'get_alias_value',lambda group,doc,default:doc.get('b2c',default))
    inspect.unwrap(pos_sign.resubmit_invoices_pos)([e.source.name])
    e.source.submit.assert_called_once()


@pytest.mark.parametrize('method,enabled,phase,reason',[('Background',1,'Phase-2','outside_company_window'),
    ('Batches',1,'Phase-2','company_policy_changed'),('Background',0,'Phase-2','company_policy_changed'),
    ('Background',1,'Phase-1','company_policy_changed')])
def test_only_current_enabled_background_window_skip_is_identified_as_safe_wait(entry,monkeypatch,method,enabled,phase,reason):
    from datetime import datetime
    e=entry;e.company.custom_send_invoice_to_zatca=method;e.company.custom_zatca_invoice_enabled=enabled
    e.company.custom_phase_1_or_2=phase;e.company.custom_start_time='09:00:00';e.company.custom_end_time='11:00:00'
    monkeypatch.setattr(delivery,'now_datetime',lambda:datetime(2026,11,20,13))
    assert e.run('scheduled')=={'status':'SKIPPED','accepted':False,'reason':reason}
    e.prepare.assert_not_called();e.dispatch.assert_not_called()


@pytest.mark.parametrize('state',['REJECTED','DISPATCHING','OUTCOME_UNKNOWN','REVIEW_REQUIRED'])
def test_uncertain_or_rejected_retained_original_is_not_hidden_by_a_closed_schedule(entry,monkeypatch,state):
    from datetime import datetime
    e=entry;e.company.custom_send_invoice_to_zatca='Background'
    e.company.custom_start_time='09:00:00';e.company.custom_end_time='11:00:00'
    e.read.return_value=RetainedNativeView('ISSUANCE','ATTEMPT',state,'RETAINED_ORIGINAL',False,0,False,b'PRIVATE',None)
    monkeypatch.setattr(delivery,'now_datetime',lambda:datetime(2026,11,20,13))
    result=e.run('scheduled')
    assert result['status']==('ERROR' if state=='REJECTED' else 'REVIEW') and result['state']==state
    assert 'reason' not in result
    e.prepare.assert_not_called();e.dispatch.assert_not_called()
