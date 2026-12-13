"""Actual ordinary builders through native custody; no prepared-XML substitute.

SQL/Source/framework/CA data are fixture-owned and synthetic. Application builders
and custody are real; framework I/O and transport are fixture boundaries. No
installed lifecycle or official SDK acceptance is claimed.
"""

import base64
from datetime import datetime
import json
import inspect
import os
import traceback
from pathlib import Path
from functools import wraps
from types import SimpleNamespace
from unittest.mock import Mock
from uuid import uuid4

from lxml import etree
import pytest

from zatca_erpgulf.ksa_compliance import field_compat
from zatca_erpgulf.zatca_erpgulf import (
    icv, qr_timestamp, native_transport, native_publication,
    historical_financial_xml, customer_address, sign_invoice, pos_sign,
    submission_intent_worker, background_worker, debug_xml, pos_debug_xml,
)
from zatca_erpgulf.zatca_erpgulf.invoice_generation_data import prepare_invoice_generation
from zatca_erpgulf.zatca_erpgulf.native_dispatch import read_retained_invoice
from zatca_erpgulf.zatca_erpgulf import native_dispatch, exact_retry
from zatca_erpgulf.zatca_erpgulf.native_transport import NativeResponse
from zatca_erpgulf.zatca_erpgulf.tests.test_baseline_tax_compatibility import fixture_data, MODULES
from zatca_erpgulf.zatca_erpgulf.tests.test_legacy_publication_mariadb import NativeRecord
from zatca_erpgulf.zatca_erpgulf.tests.test_native_provider_mariadb import (
    case as provider_case, boundary, connections, isolated_server, tables,
)
from zatca_erpgulf.zatca_erpgulf.tests.test_issuing_attempt import materials as issuing_materials
from zatca_erpgulf.zatca_erpgulf.tests import test_native_provider_mariadb as provider_fixture
from zatca_erpgulf.zatca_erpgulf.tests.test_legacy_runtime_reuse_mariadb import collection_parent


pytestmark=pytest.mark.skipif(os.environ.get('ZATCA_RUN_ISOLATED_MARIADB')!='1',reason='Owned Unix SQL only')
ROUTES=tuple((n,kind) for n in range(6) for kind in ('company','device','linked') if not (n in (2,4) and kind=='company'))
VAT='300000000000003'


@pytest.fixture
def materials():
    return issuing_materials.__wrapped__(seller_tax_id=VAT)


@pytest.fixture
def case(boundary,materials,monkeypatch,connections,tables,request):
    setup=provider_fixture.setup
    def numeric_owner(b,*args,**options):
        owner=setup(b,*args,**options)
        b.company.tax_id=b.linked.tax_id=VAT
        return owner
    monkeypatch.setattr(provider_fixture,'setup',numeric_owner)
    return provider_case.__wrapped__(boundary,materials,monkeypatch,connections,tables,request)


def native_record(doc,doctype,*,name=None,parent=None,parentfield=None):
    values=vars(doc).copy();values['doctype']=doctype
    values['name']=name or values.get('name') or 'SYNTHETIC-'+uuid4().hex
    if parent is not None:
        values.update(parent=parent.name,parenttype=parent.doctype,parentfield=parentfield)
    return NativeRecord(**values)


@pytest.fixture
def canonical(case,monkeypatch,request):
    c=case
    from zatca_erpgulf.zatca_erpgulf import financial_xml_gate
    monkeypatch.setattr(financial_xml_gate, 'require_financial_xml', financial_xml_gate._CANONICAL_REQUIRE_FINANCIAL_XML)
    financial_case,currency,major=getattr(request,'param',('invoice-template-15','SAR',16))
    source,masters,_mode=fixture_data(financial_case,major,currency,False)
    identity={key:c.source.get(key) for key in ('doctype','name','company','customer','docstatus','custom_zatca_pos_name')}
    vars(c.source).update(vars(source));vars(c.source).update(identity)
    c.source.posting_date='2026-11-19';c.source.posting_time='10:00:00';c.source.due_date='2026-11-19'
    c.source.custom_zatca_export_invoice=0;c.source.cost_center=None
    c.source.modified=datetime(2026,11,19,10);c.source.outstanding_amount=c.source.grand_total
    c.source.company_name='Synthetic issuer';c.source.customer_name='Synthetic buyer'
    c.company.default_currency='SAR';c.company.custom_costcenter=0;c.company.modified=datetime(2026,11,19,9)
    c.company.custom_registration_type='CRN';c.company.custom_company_registration='1010000000'
    c.company.custom_submit_line_item_discount_to_zatca=0
    c.customer.customer_name='Synthetic buyer';c.customer.tax_id='300000000000013' if not c.customer.custom_b2c else ''
    c.customer.custom_buyer_id_type='NAT';c.customer.custom_buyer_id='1234567890'
    c.source.customer_address='SYNTHETIC-ADDRESS';c.customer.customer_primary_address='SYNTHETIC-ADDRESS'
    for field,dt in (('items','Sales Invoice Item' if c.source.doctype=='Sales Invoice' else 'POS Invoice Item'),
            ('taxes','Sales Taxes and Charges'),('item_wise_tax_details','Item Wise Tax Detail')):
        if c.source.get(field) is not None:
            setattr(c.source,field,[native_record(row,dt,parent=c.source,parentfield=field) for row in c.source.get(field)])
    masters.pop(('Company',source.company))
    masters={key:native_record(value,key[0],name=key[1]) for key,value in masters.items()}
    for doc in masters.values():
        if doc.get('taxes'):
            child_type='Item Tax Template Detail' if doc.doctype=='Item Tax Template' else 'Sales Taxes and Charges'
            doc.taxes=[native_record(row,child_type,parent=doc,parentfield='taxes') for row in doc.taxes]
    address=NativeRecord(doctype='Address',name='SYNTHETIC-ADDRESS',address_line1='Test Street',address_line2='District',
        custom_building_number='1234',city='Riyadh',pincode='12345',state='',country='Saudi Arabia')
    get_doc=c.runtime.get_doc
    def saved(dt,name,**options):
        if type(name) is str and (dt,name) in masters:return masters[dt,name]
        if dt=='Address':return address
        result=get_doc(dt,name,**options)
        return native_record(result,dt) if dt in ('Sales Invoice','POS Invoice') else result
    monkeypatch.setattr(c.runtime,'get_doc',saved)
    c.runtime.get_installed_apps=lambda:[]
    c.runtime.DoesNotExistError=c.runtime.ValidationError
    def all_rows(dt,**options):
        assert dt=='Address'
        return [address]
    c.runtime.get_all=all_rows
    get_value=c.database.get_value
    def value(dt,filters,fieldname,*,cache=False):
        if dt!='File':return get_value(dt,filters,fieldname,cache=cache)
        assert fieldname=='file_url'
        rows=c.runtime.db.sql('SELECT name FROM `tabFile` WHERE attached_to_doctype=%s AND attached_to_name=%s '
            'AND file_name LIKE %s',(filters['attached_to_doctype'],filters['attached_to_name'],filters['file_name'][1]),as_dict=True)
        assert not rows  # This new-issuance fixture has no earlier File.
        return None
    monkeypatch.setattr(c.database,'get_value',value)
    metadata=c.runtime.get_meta
    def meta(dt):
        if dt in ('Company','ZATCA Multiple Setting'):return metadata(dt)
        if dt=='ZATCA Legacy Delivery Review':return SimpleNamespace(has_field=lambda field:False)
        fields=(set(vars(c.source)) | {'custom_uuid','custom_zatca_icv','custom_zatca_issuing_unit',
            'custom_zatca_status','custom_zatca_full_response'}) if dt in ('Sales Invoice','POS Invoice') else set()
        return SimpleNamespace(get_table_fields=lambda:[],has_field=lambda field:field in fields,
            get_field=lambda field:SimpleNamespace(fieldtype='Data'))
    c.runtime.get_meta=meta
    c.runtime.get_traceback=lambda:'SYNTHETIC FRAMEWORK TRACE'
    for module in (*MODULES,icv,customer_address):
        monkeypatch.setattr(module,'frappe',c.runtime)
        if hasattr(module,'_'):monkeypatch.setattr(module,'_',str)
    monkeypatch.setattr(field_compat,'frappe',c.runtime)
    monkeypatch.setattr(qr_timestamp,'get_system_timezone',lambda:'UTC')
    monkeypatch.setattr(c.module,'prepare_invoice_generation',prepare_invoice_generation)
    c.requests=[];c.sent=[]
    def exchange(url,body,headers,**options):
        from zatca_erpgulf.zatca_erpgulf.worker_transaction import OWNED_WORKER
        assert OWNED_WORKER.get() is None and c.database.transaction_writes==0
        wire=json.loads(body);xml=base64.b64decode(wire['invoice'])
        # A separate connection sees the exact original/attempt already saved
        # and may lock the issuer: no database lock spans this invocation.
        observer=c.connections()
        try:
            with observer.cursor() as cursor:
                cursor.execute('SELECT last_icv FROM `tabZATCA Issuing Chain` WHERE name=%s FOR UPDATE NOWAIT',(c.identifier,))
                ns={'cac':'urn:oasis:names:specification:ubl:schema:xsd:CommonAggregateComponents-2',
                    'cbc':'urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2'}
                counter=etree.fromstring(xml).xpath("./cac:AdditionalDocumentReference[cbc:ID='ICV']/cbc:UUID/text()",namespaces=ns)
                assert cursor.fetchone()==(counter[0],)
                cursor.execute('SELECT COUNT(*) FROM `tabZATCA Dispatch Attempt` a JOIN `tabZATCA Issuance` i '
                    'ON i.record_id=a.issuance WHERE i.chain=%s AND a.state=%s',(c.identifier,'STARTED'))
                assert cursor.fetchone()==(1,)
        finally:observer.rollback();observer.close()
        c.sent.append(body);c.requests.append((url,wire,xml))
        outcome=dict(validationResults=dict(status='PASS',errorMessages=[],warningMessages=[],infoMessages=[]))
        if url.endswith('/clearance/single'):
            outcome.update(clearanceStatus='CLEARED',clearedInvoice=base64.b64encode(xml).decode())
        else:outcome['reportingStatus']='REPORTED'
        return NativeResponse(200,'SYNTHETIC',json.dumps(outcome).encode())
    monkeypatch.setattr(native_transport,'_exchange',exchange)
    return c


@pytest.mark.parametrize(('case','canonical'),[
    ((n,kind,'Live',True),(financial,currency,major)) for n,kind in ROUTES
    for financial in ('invoice-template-15','item-template-mixed-rates')
    for currency in ('SAR','USD') for major in (15,16)],indirect=True)
def test_actual_ordinary_generation_to_exact_saved_acceptance_and_publication(canonical,monkeypatch):
    c=canonical;before=c.runtime.get_doc(c.source.doctype,c.source.name)
    financial=historical_financial_xml.render_current_financial_xml(before,runtime=c.runtime)
    try:result=c.run()
    except Exception as error:
        pytest.fail('Canonical runtime review code: '+getattr(error,'code',type(error).__name__),pytrace=False)
    if not result.get('accepted'):
        pytest.fail('Canonical runtime did not accept: '+str(result.get('status')),pytrace=False)
    assert len(c.requests)==1 and c.head()=='1' and not c.built
    retained=read_retained_invoice(c.source.doctype,c.source.name,runtime=c.runtime)
    assert retained.accepted and retained.original_xml==c.requests[0][2]
    assert historical_financial_xml.compare_financial_xml(retained.original_xml,financial).status in ('IDENTICAL','VALUE_EQUIVALENT')
    artifact=native_publication.read_publication_artifact(c.source.doctype,c.source.name,runtime=c.runtime)
    assert artifact.accepted and artifact.xml_bytes==retained.original_xml
    no_metadata=Mock(side_effect=AssertionError('Accepted original cannot be regenerated'))
    no_signing=Mock(side_effect=AssertionError('Accepted original cannot be signed again'))
    monkeypatch.setattr(c.module,'prepare_invoice_generation',no_metadata)
    monkeypatch.setattr(c.module,'sign_invoice_xml',no_signing)
    c.selected.custom_private_key='INVALID CURRENT KEY'
    again=c.run();assert again['accepted'] and again['reused'] and len(c.requests)==1 and c.head()=='1'
    no_metadata.assert_not_called();no_signing.assert_not_called()
    c.source.save.assert_not_called();c.source.db_set.assert_not_called();c.b.request.assert_not_called()


@pytest.mark.parametrize(('case','canonical'),[
    ((n,kind,'Live',False),(financial,currency,major)) for n in (0,1) for kind in ('company','device','linked')
    for financial in ('invoice-template-15','item-template-mixed-rates')
    for currency in ('SAR','USD') for major in (15,16)],indirect=True)
def test_actual_primary_standard_uses_cleared_xml_in_both_source_types(canonical):
    c=canonical
    financial=historical_financial_xml.render_current_financial_xml(c.runtime.get_doc(c.source.doctype,c.source.name),runtime=c.runtime)
    result=c.run()
    assert result['accepted'] and result['outcome']=='CLEARANCE_MATCHED' and len(c.requests)==1
    assert c.requests[0][0].endswith('/clearance/single') and c.head()=='1'
    artifact=native_publication.read_publication_artifact(c.source.doctype,c.source.name,runtime=c.runtime)
    assert artifact.accepted and artifact.source_kind=='STANDARD_CLEARED_XML' and artifact.xml_bytes==c.requests[0][2]
    assert historical_financial_xml.compare_financial_xml(artifact.xml_bytes,financial).status in ('IDENTICAL','VALUE_EQUIVALENT')


@pytest.mark.parametrize('case',[(n,kind,'Background',True) for n in (0,1) for kind in ('company','device','linked')],indirect=True)
@pytest.mark.parametrize('origin',['manual','scheduled'])
def test_actual_collector_commit_and_fixed_worker_use_full_validators_and_real_builders(canonical,monkeypatch,origin):
    c=canonical;c.runtime.flags={};c.no_build=Mock(side_effect=AssertionError('Unused harness builder'))
    with collection_parent(c,monkeypatch):
        permission=c.runtime.has_permission
        c.runtime.has_permission=lambda dt,operation,*,doc,user,raise_exception=True:(dt=='Customer' and operation=='read'
            or permission(dt,operation,doc=doc,user=user,raise_exception=raise_exception))
        if origin=='manual':
            module=sign_invoice if c.source.doctype=='Sales Invoice' else pos_sign
            method=module.resubmit_invoices if c.source.doctype=='Sales Invoice' else module.resubmit_invoices_pos
            request=inspect.unwrap(method)([c.source.name])[c.source.name]
        else:
            c.database.sql('UPDATE `tab'+c.source.doctype+'` SET custom_zatca_status=%s WHERE name=%s',('Not Submitted',c.source.name))
            c.database.commit()
            get_all=c.runtime.get_all
            c.runtime.get_all=lambda dt,**options:([{'name':c.source.name}] if dt==c.source.doctype else get_all(dt,**options))
            monkeypatch.setattr(background_worker,'frappe',c.runtime)
            monkeypatch.setattr(background_worker,'now_datetime',lambda:datetime(2026,11,19,10))
            legacy=Mock(side_effect=AssertionError('No inline callback'))
            background_worker.run_pending_background_invoices(c.source.doctype,legacy,commit_per_invoice=False)
            legacy.assert_not_called()
            rows=c.database.sql('SELECT name FROM `tabZATCA Submission Intent` WHERE source_name=%s',(c.source.name,),as_dict=True)
            assert len(rows)==1;request={'request_id':rows[0]['name']}
        assert c.head()=='0' and not c.requests and not c.runtime.enqueue.called
        c.database.commit();assert c.runtime.enqueue.call_count==1 and not c.requests
        # Run fixed worker orchestration through its runtime seam with the same
        # submitted-invoice validator/dispatcher used by the queue target.
        def fixed_build(source):
            module=sign_invoice if source.doctype=='Sales Invoice' else pos_sign
            return module._process_submitted_invoice(source,bypass_background_check=True)
        failures=[];process=submission_intent_worker._process
        @wraps(process)
        def observed(*args,**options):
            try:return process(*args,**options)
            except Exception as error:
                failures.append(type(error).__name__+':'+str(getattr(error,'code',getattr(error,'name','')))+':'+
                    ','.join(Path(frame.filename).name+':'+str(frame.lineno) for frame in traceback.extract_tb(error.__traceback__)))
                raise
        monkeypatch.setattr(submission_intent_worker,'_process',observed)
        result=submission_intent_worker.run_submission_intent(request['request_id'],runtime=c.runtime,translate=str,build=fixed_build)
        if result['status']!='COMPLETE':pytest.fail('Canonical worker review: '+';'.join(failures),pytrace=False)
        assert result['status']=='COMPLETE' and result['operation_status']=='SUCCESS' and c.head()=='1'
        assert len(c.requests)==1
        c.no_build.assert_not_called()


@pytest.mark.parametrize(('case','canonical'),[
    ((n,kind,'Live',True),(financial,currency,major)) for n in (0,1) for kind in ('company','device','linked')
    for financial in ('invoice-template-15','item-template-mixed-rates')
    for currency in ('SAR','USD') for major in (15,16)],indirect=True)
def test_actual_debug_after_issuance_preserves_native_custody_and_uses_same_financial_builders(canonical,monkeypatch):
    c=canonical;assert c.run()['accepted'];before=c.runtime.get_doc(c.source.doctype,c.source.name).as_dict()
    original=read_retained_invoice(c.source.doctype,c.source.name,runtime=c.runtime)
    commits=c.database.commits;files=[];get_doc=c.runtime.get_doc
    def saved(dt,name=None,**options):
        if type(dt) is not dict:return get_doc(dt,name,**options)
        assert dt['doctype']=='File' and dt['is_private']==1 and dt['file_name'].startswith('DEBUG_INVOICE_')
        attachment=NativeRecord(**dt,flags={});files.append(attachment)
        def save():
            attachment.name='SYNTHETIC-FILE-'+str(len(files))
            attachment.file_url='/private/files/'+attachment.file_name
        attachment.save=Mock(side_effect=save)
        return attachment
    monkeypatch.setattr(c.runtime,'get_doc',saved)
    module=debug_xml if c.source.doctype=='Sales Invoice' else pos_debug_xml
    monkeypatch.setattr(module,'frappe',c.runtime);monkeypatch.setattr(module,'_',str)
    result=inspect.unwrap(module.debug_call)(c.source.name)
    if result['status']!='success':pytest.fail('Canonical Debug failed: '+str(result.get('technical_details','')),pytrace=False)
    assert len(files)==1 and result['attachment']['is_private']==1
    assert historical_financial_xml.compare_financial_xml(original.original_xml,files[0].content.encode('utf-8')).status in ('IDENTICAL','VALUE_EQUIVALENT')
    assert c.head()=='1' and len(c.requests)==1 and c.database.commits==commits
    assert c.runtime.get_doc(c.source.doctype,c.source.name).as_dict()==before
    files[0].save.assert_called_once_with();c.source.save.assert_not_called();c.source.db_set.assert_not_called()


@pytest.mark.parametrize('case',[(n,kind,'Live',True) for n in (0,1) for kind in ('company','device','linked')],indirect=True)
@pytest.mark.parametrize('status',[401,500,503])
def test_actual_generated_original_survives_technical_failure_and_explicit_committed_exact_retry(canonical,monkeypatch,status):
    c=canonical;exchange=native_transport._exchange
    def failed(*args,**options):
        exchange(*args,**options)
        return NativeResponse(status,'SYNTHETIC',b'{"message":"Synthetic technical response"}')
    monkeypatch.setattr(native_transport,'_exchange',failed)
    assert not c.run()['accepted'];first=read_retained_invoice(c.source.doctype,c.source.name,runtime=c.runtime)
    assert first.state=='OUTCOME_UNKNOWN' and len(c.requests)==1 and c.head()=='1'
    assert not c.run()['accepted'] and len(c.requests)==1
    prior=c.database.sql('SELECT fence_token,receipt_ciphertext,lease_expires_at_utc FROM `tabZATCA Dispatch Attempt` '
        'WHERE name=%s',(first.attempt_id,),as_dict=True)[0]
    monkeypatch.setattr(native_transport,'_exchange',exchange)
    c.runtime.flags={};c.no_build=Mock(side_effect=AssertionError('Exact retry cannot regenerate'))
    c.runtime.get_roles=lambda actor:['System Manager']
    with collection_parent(c,monkeypatch):
        permission=c.runtime.has_permission
        c.runtime.has_permission=lambda dt,operation,*,doc,user,raise_exception=True:(dt=='Customer' and operation=='read'
            or permission(dt,operation,doc=doc,user=user,raise_exception=raise_exception))
        request=exact_retry.register_exact_retry(first.issuance_id,first.attempt_id,prior['fence_token'],runtime=c.runtime,translate=str)
        assert request['status']=='DEFERRED' and not request['accepted'] and len(c.requests)==1
        c.database.commit()
        assert c.execute(request['request_id'])['status']=='COMPLETE'
    current=read_retained_invoice(c.source.doctype,c.source.name,runtime=c.runtime)
    assert current.accepted and current.invoice_uuid==first.invoice_uuid and current.icv==first.icv=='1'
    assert current.original_xml==first.original_xml and c.head()=='1'
    assert len(c.requests)==2 and c.sent[0]==c.sent[1]
    assert c.database.sql('SELECT fence_token,receipt_ciphertext,lease_expires_at_utc FROM `tabZATCA Dispatch Attempt` '
        'WHERE name=%s',(first.attempt_id,),as_dict=True)[0]==prior
    c.no_build.assert_not_called()


@pytest.mark.parametrize('case',[(n,kind,'Live',True) for n in (0,1) for kind in ('company','device','linked')],indirect=True)
def test_actual_rejected_builder_correction_uses_new_identity_and_current_pih_without_financial_change(canonical,monkeypatch):
    c=canonical;exchange=native_transport._exchange
    def rejected(*args,**options):
        exchange(*args,**options)
        return NativeResponse(400,'SYNTHETIC',json.dumps(dict(reportingStatus='NOT_REPORTED',validationResults=dict(
            status='ERROR',infoMessages=[],warningMessages=[],errorMessages=[dict(type='ERROR',code='TEST',status='ERROR',
                message='Synthetic verified rejection')]))).encode())
    monkeypatch.setattr(native_transport,'_exchange',rejected)
    result=c.run();assert result['status']=='ERROR' and not result['accepted']
    first=read_retained_invoice(c.source.doctype,c.source.name,runtime=c.runtime)
    assert first.state=='REJECTED' and not c.run()['accepted'] and len(c.requests)==1
    old=c.database.sql('SELECT invoice_hash,artifact_sha256 FROM `tabZATCA Issuance` WHERE name=%s',
        (first.issuance_id,),as_dict=True)[0]
    before=c.runtime.get_doc(c.source.doctype,c.source.name)
    posting=before.posting_date,before.posting_time
    c.runtime.get_roles=lambda actor:['System Manager']
    replacement=native_dispatch.prepare_corrected_rejection(c.source.doctype,c.source.name,runtime=c.runtime,
        translate=str,build=lambda doc:getattr(c.module,c.fn)(doc.name),rejected_issuance_id=first.issuance_id,
        rejected_attempt_id=first.attempt_id,use_current_issue_time=True)
    assert replacement.state=='PREPARED' and not replacement.reused and c.head()=='2' and len(c.requests)==1
    saved=c.database.sql('SELECT previous_hash,replaces_issuance,source_version FROM `tabZATCA Issuance` WHERE name=%s',
        (replacement.record_id,),as_dict=True)[0]
    assert saved==dict(previous_hash=old['invoice_hash'],replaces_issuance=first.issuance_id,source_version=2)
    monkeypatch.setattr(native_transport,'_exchange',exchange)
    never=Mock(side_effect=AssertionError('Corrected original is already retained'))
    sent=native_dispatch.dispatch_saved_invoice(c.source.doctype,c.source.name,runtime=c.runtime,translate=str,build=never)
    assert sent.current and sent.outcome=='REPORTING_MATCHED' and c.head()=='2' and len(c.requests)==2
    current=read_retained_invoice(c.source.doctype,c.source.name,runtime=c.runtime)
    assert current.accepted and current.icv=='2' and current.invoice_uuid!=first.invoice_uuid
    assert historical_financial_xml.compare_financial_xml(first.original_xml,current.original_xml).status in ('IDENTICAL','VALUE_EQUIVALENT')
    assert c.database.sql('SELECT invoice_hash,artifact_sha256 FROM `tabZATCA Issuance` WHERE name=%s',
        (first.issuance_id,),as_dict=True)[0]==old
    after=c.runtime.get_doc(c.source.doctype,c.source.name)
    assert (after.posting_date,after.posting_time)==posting
    never.assert_not_called();c.source.save.assert_not_called();c.source.db_set.assert_not_called()
