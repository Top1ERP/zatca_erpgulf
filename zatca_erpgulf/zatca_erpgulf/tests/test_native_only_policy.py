"""Opt-in legacy closure across production entry/metadata/wire boundaries."""

import csv
import inspect
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock
import xml.etree.ElementTree as ET

import pytest

from zatca_erpgulf.ksa_compliance import field_compat
from zatca_erpgulf.zatca_erpgulf import createxml,posxml,icv,qr_timestamp,native_provider as provider
from zatca_erpgulf.zatca_erpgulf.issuing_attempt import confirm_issuing_transport
from zatca_erpgulf.zatca_erpgulf.native_only_policy import CONFIG,REVIEW,NativeOnlyError,configured,enabled,reject_legacy_production
from zatca_erpgulf.zatca_erpgulf.native_preparation import capture_before_legacy_side_effects
from zatca_erpgulf.zatca_erpgulf.tests.test_native_provider import entry
from zatca_erpgulf.zatca_erpgulf.tests.test_item_template_mode import ROUTES
from zatca_erpgulf.zatca_erpgulf.tests.test_issuing_attempt import boundary,materials,setup
from zatca_erpgulf.zatca_erpgulf.tests.test_legacy_submission_context import (
    ADAPTERS,legacy_boundary as legacy_fixture,call_adapter,assert_artifacts_unchanged,
)
from zatca_erpgulf.zatca_erpgulf.tests.test_submission_context import boundary as submission_fixture,select_owner,run_adapter
from zatca_erpgulf.zatca_erpgulf.tests.test_legacy_counter_fence import counter as counter_fixture


@pytest.mark.parametrize('value,result',[(None,False),(False,False),(0,False),(True,True),(1,True)])
def test_policy_is_explicit_and_default_off(value,result):
    runtime=SimpleNamespace(conf={CONFIG:value})
    assert configured(runtime) is result and enabled(runtime) is result
    if result:
        with pytest.raises(NativeOnlyError):reject_legacy_production(runtime)
    else:reject_legacy_production(runtime)


@pytest.mark.parametrize('value',['0','1','',1.0,2,[],{}])
def test_malformed_explicit_policy_never_means_allow_legacy(value):
    runtime=SimpleNamespace(conf={CONFIG:value})
    assert configured(runtime)
    with pytest.raises(NativeOnlyError,match=REVIEW):reject_legacy_production(runtime)


@pytest.mark.parametrize('operation',[configured,enabled])
def test_unreadable_config_does_not_reopen_legacy_or_expose_loader_details(operation):
    runtime=SimpleNamespace(conf=SimpleNamespace(get=Mock(side_effect=RuntimeError('PRIVATE-CONFIG-DETAILS'))))
    with pytest.raises(NativeOnlyError) as failed:operation(runtime)
    assert failed.value.code=='native_only_configuration_unavailable' and failed.value.__context__ is None
    assert 'PRIVATE' not in str(failed.value)


@pytest.mark.parametrize('schema',[False,True])
def test_unmarked_owner_is_held_even_if_native_schema_is_unavailable(entry,schema):
    e=entry;e.company.custom_zatca_native_chain=None;e.runtime.conf[CONFIG]=1
    e.runtime.get_meta=lambda dt:SimpleNamespace(has_field=lambda field:schema)
    with pytest.raises(provider.NativeProviderError) as failed:e.run()
    assert failed.value.code==('native_only_registration_required' if schema else 'native_only_schema_required')
    assert failed.value.__context__ is None
    e.read.assert_not_called();e.prepare.assert_not_called();e.dispatch.assert_not_called();e.build.assert_not_called()
    e.runtime.log_error.assert_called_once();e.runtime.throw.assert_called_once()


@pytest.mark.parametrize('phase,active',[('Phase-1',1),('Phase-2',0)])
def test_inactive_or_phase1_unmarked_company_keeps_its_local_path(entry,phase,active):
    e=entry;e.company.custom_zatca_native_chain=None;e.runtime.conf[CONFIG]=1
    e.company.custom_phase_1_or_2=phase;e.company.custom_zatca_invoice_enabled=active
    assert e.run() is None
    e.prepare.assert_not_called();e.dispatch.assert_not_called()


def test_legacy_read_only_publication_does_not_require_migration(entry):
    e=entry;e.company.custom_zatca_native_chain=None;e.runtime.conf[CONFIG]=1
    assert provider._selection(e.runtime,e.source.doctype,e.source.name,e.source,write=False) is None


@pytest.mark.parametrize('route',ROUTES[:6])
def test_six_real_generators_stop_before_their_metadata_or_identity_writers(entry,monkeypatch,route):
    e=entry;module,name,doctype,_=route
    e.docs.pop((e.source.doctype,e.source.name));e.source.doctype=doctype;e.docs[doctype,e.source.name]=e.source
    e.company.custom_zatca_native_chain=None;e.runtime.conf[CONFIG]=1
    monkeypatch.setattr(module,'frappe',e.runtime);monkeypatch.setattr(module,'_',str)
    metadata=Mock(side_effect=AssertionError('No legacy generation'))
    monkeypatch.setattr(module,'prepare_invoice_generation',metadata)
    with pytest.raises(provider.NativeProviderError):inspect.unwrap(getattr(module,name))(e.source.name)
    metadata.assert_not_called();e.prepare.assert_not_called();e.dispatch.assert_not_called()


@pytest.fixture
def legacy_case(monkeypatch,tmp_path):
    b=submission_fixture.__wrapped__(monkeypatch)
    b=legacy_fixture.__wrapped__(b,monkeypatch,tmp_path)
    b.frappe.conf={CONFIG:1}
    b.company.custom_zatca_invoice_enabled=1;b.company.custom_phase_1_or_2='Phase-2'
    b.frappe.has_permission=lambda dt,operation,*,doc,user,raise_exception=True:True
    b.frappe.get_meta=lambda dt:SimpleNamespace(has_field=lambda field:False)
    def throw(message,*,exc=None,**kwargs):raise exc if exc is not None else AssertionError(message)
    b.frappe.throw=Mock(side_effect=throw)
    monkeypatch.setattr(field_compat,'field_exists',lambda dt,name:hasattr(b.company,name))
    return b


@pytest.mark.parametrize('adapter',ADAPTERS)
@pytest.mark.parametrize('wrapper',[False,True])
@pytest.mark.parametrize('owner',['company','device','linked'])
def test_eight_presigned_entrypoints_hold_before_file_body_and_http(legacy_case,adapter,wrapper,owner):
    b=legacy_case;source=getattr(b,adapter[3]);select_owner(b,source,owner)
    with pytest.raises(provider.NativeProviderError):call_adapter(b,adapter,wrapper=wrapper)
    assert_artifacts_unchanged(b);b.post.assert_not_called();b.frappe.db.commit.assert_not_called()
    b.frappe.db.set_value.assert_not_called();b.frappe.log_error.assert_called_once();b.frappe.throw.assert_called_once()


@pytest.mark.parametrize('operation',['reporting','clearance'])
@pytest.mark.parametrize('owner',['company','device','linked'])
@pytest.mark.parametrize('source_kind',['sales','pos'])
def test_primary_raw_api_cannot_skip_owned_handoff_to_reach_file_or_http(legacy_case,operation,owner,source_kind):
    from zatca_erpgulf.zatca_erpgulf import sign_invoice,pos_sign
    b=legacy_case;source=getattr(b,source_kind);select_owner(b,source,owner)
    # Primary APIs require their normal unambiguous QR state before payload
    # capture. The pre-signed adapter fixture deliberately has unresolved links.
    source.ksa_einv_qr=None
    module=sign_invoice if source_kind=='sales' else pos_sign
    with pytest.raises(NativeOnlyError):run_adapter(b,module,operation)
    b.post.assert_not_called();b.frappe.db.commit.assert_not_called();b.frappe.db.set_value.assert_not_called()
    assert not b.files


@pytest.mark.parametrize('route',ROUTES[2:6])
@pytest.mark.parametrize('owner',['device','linked'])
def test_secondary_reporting_functions_stop_before_legacy_side_effects(legacy_case,monkeypatch,route,owner):
    b=legacy_case;module,_name,doctype,_=route
    source=b.sales if doctype=='Sales Invoice' else b.pos
    source.ksa_einv_qr=None;select_owner(b,source,owner)
    monkeypatch.setattr(module,'frappe',b.frappe);monkeypatch.setattr(module,'_',str)
    monkeypatch.setattr(module,'xml_base64_decode',Mock(return_value=b.xml))
    method=module.reporting_api_sales_withoutxml if doctype=='Sales Invoice' else module.reporting_api_pos_without_xml
    with pytest.raises(NativeOnlyError):method('test-uuid','test-hash','unused.xml',source.name,source)
    b.post.assert_not_called();b.frappe.db.commit.assert_not_called();b.frappe.db.set_value.assert_not_called()
    assert not b.files


@pytest.mark.parametrize('route',ROUTES[:6])
@pytest.mark.parametrize('compliance_type',['1','6'])
def test_explicit_compliance_dispatch_precedes_production_policy(entry,monkeypatch,route,compliance_type):
    e=entry;module,name,doctype,_=route;e.runtime.conf[CONFIG]=1
    monkeypatch.setattr(module,'frappe',e.runtime)
    expected={'purpose':'compliance','fixture_only':True}
    dispatch=Mock(return_value=expected)
    monkeypatch.setattr(module,'dispatch_generator_compliance',dispatch)
    assert inspect.unwrap(getattr(module,name))(e.source.name,compliance_type=compliance_type)==expected
    dispatch.assert_called_once()
    assert dispatch.call_args.args[:3]==(doctype,e.source.name,compliance_type)
    e.prepare.assert_not_called();e.dispatch.assert_not_called()


@pytest.mark.parametrize('stored',[None,77])
def test_allocation_and_recorded_identity_shortcut_both_require_owned_production(monkeypatch,stored):
    c=counter_fixture.__wrapped__(monkeypatch);c.runtime.conf={CONFIG:1};c.source.custom_zatca_icv=stored
    with pytest.raises(NativeOnlyError):icv.get_icv(c.source)
    c.db.set_value.assert_not_called();c.db.sql.assert_not_called();c.source.db_set.assert_not_called()
    # Existing read-only Debug and separate Compliance purpose retain behavior.
    assert icv.get_icv(c.source,debug=True)==('101' if stored is None else '77')
    assert icv.get_icv(c.source,'Compliance')=='101'


@pytest.mark.parametrize('source_kind',['sales','pos'])
def test_recorded_uuid_metadata_and_last_wire_guard_cannot_bypass_policy(boundary,materials,monkeypatch,source_kind):
    b=boundary;setup(b,monkeypatch,'company');source=getattr(b,source_kind)
    b.frappe.conf={CONFIG:1};source.posting_date='2026-11-16';source.posting_time='09:05:42'
    source.custom_uuid='40000000-0000-4000-8000-000000000002';source.custom_zatca_icv=77;source.db_set=Mock()
    monkeypatch.setattr(qr_timestamp,'get_system_timezone',lambda:'UTC')
    module=createxml if source_kind=='sales' else posxml
    monkeypatch.setattr(module,'frappe',b.frappe);monkeypatch.setattr(module,'_',str)
    with pytest.raises(NativeOnlyError):module.salesinvoice_data(ET.Element('Invoice'),source.name)
    with pytest.raises(NativeOnlyError):confirm_issuing_transport('TC',source,runtime=b.frappe)
    with pytest.raises(NativeOnlyError):capture_before_legacy_side_effects('TC',source,runtime=b.frappe)
    # Explicit request-only Compliance is not a production fallback.
    confirm_issuing_transport('TC',source,runtime=b.frappe,purpose='compliance')
    _root,_uuid,_doc=module.salesinvoice_data(ET.Element('Invoice'),source.name,purpose='debug')
    source.db_set.assert_not_called();b.request.assert_not_called();b.frappe.db.commit.assert_not_called()


def test_wire_guard_observes_policy_enabled_after_scope_entry(boundary,materials,monkeypatch):
    from zatca_erpgulf.zatca_erpgulf.tests.test_issuing_attempt import scope
    b=boundary;setup(b,monkeypatch,'company');b.frappe.conf={CONFIG:0}
    with scope(b,b.sales) as issuer:
        b.frappe.conf[CONFIG]=1
        with pytest.raises(NativeOnlyError):confirm_issuing_transport('TC',b.sales,runtime=b.frappe)
        assert not issuer.transport_started
    b.request.assert_not_called();b.frappe.db.commit.assert_not_called()


def test_public_review_uses_actual_arabic_catalog_and_one_english_log(entry):
    e=entry;e.company.custom_zatca_native_chain=None;e.runtime.conf[CONFIG]=1
    with (Path(__file__).resolve().parents[2]/'translations/ar.csv').open() as stream:
        catalog={row[0]:row[1] for row in csv.reader(stream) if len(row)>1}
    translate=lambda text:catalog.get(text,text)
    with pytest.raises(provider.NativeProviderError):
        provider.maybe_process_native_invoice(e.source.doctype,e.source.name,runtime=e.runtime,
            translate=translate,build=e.build)
    assert e.runtime.throw.call_args.args[0]==catalog[REVIEW] and catalog[REVIEW]!=REVIEW
    assert REVIEW in e.runtime.log_error.call_args.kwargs['message']
    assert catalog[REVIEW] not in e.runtime.log_error.call_args.kwargs['message']
    e.runtime.throw.assert_called_once();e.runtime.log_error.assert_called_once()
