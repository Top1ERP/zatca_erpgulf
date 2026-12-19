"""Actual reconciled review and normal publication over owned private SQL only."""

import base64
from datetime import datetime
from functools import wraps
from io import BytesIO
import json
import os
from pathlib import Path
import traceback
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
import pikepdf

from zatca_erpgulf.zatca_erpgulf import legacy_publication as publication
from zatca_erpgulf.zatca_erpgulf import native_publication, native_pdf, legacy_recovery, native_transport
from zatca_erpgulf.zatca_erpgulf.legacy_delivery_review import prepare_delivery_review
from zatca_erpgulf.zatca_erpgulf.qr_xml_contract import _payload
from zatca_erpgulf.zatca_erpgulf.tests.test_legacy_financial_review_mariadb import (
    replay as financial_replay, boundary, materials, connections, isolated_server, tables,
)
from zatca_erpgulf.zatca_erpgulf.tests import test_native_registration_mariadb as registration_fixture
from zatca_erpgulf.zatca_erpgulf.worker_transaction import WorkerTransaction, OWNED_WORKER
from zatca_erpgulf.zatca_erpgulf.native_transport import NativeResponse
from zatca_erpgulf.zatca_erpgulf.tests.test_native_pdf import blank_pdf
from zatca_erpgulf.ksa_compliance import field_compat
from zatca_erpgulf.zatca_erpgulf.tests.test_legacy_unit_store_mariadb import IDENTITY
from zatca_erpgulf.zatca_erpgulf.tests.test_credential_selection import Document


pytestmark=pytest.mark.skipif(os.environ.get('ZATCA_RUN_ISOLATED_MARIADB')!='1',reason='Owned Unix SQL only')
REASON='Review the current synthetic invoice against its exact captured original for printing.'


@pytest.mark.parametrize('replay', [(kind, index, 'sales', case, currency, False, IDENTITY, True)
    for kind, index in [('company', 0), ('device', 2), ('linked', 1)]
    for case in ('item-template-mixed-rates', 'item-template-zero')
    for currency in ('SAR', 'USD')], indirect=True)
@pytest.mark.parametrize('mode', ['standalone', 'owned', 'preparing'])
def test_reviewed_advance_reference_reads_issued_groups_without_current_templates(
        printable, mode):
    from contextlib import nullcontext
    from lxml import etree
    from zatca_erpgulf.zatca_erpgulf.advance_reference_source import resolve_reference_source
    from zatca_erpgulf.zatca_erpgulf.artifact_evidence import NS
    from zatca_erpgulf.zatca_erpgulf.issuing_attempt import issuing_attempt
    from zatca_erpgulf.zatca_erpgulf.worker_transaction import owned_worker_transaction
    from zatca_erpgulf.zatca_erpgulf.native_dispatch import _business_tables
    t = printable
    t.publish()
    t.recover()  # Intercepted synthetic receipt; no authority endpoint is called.
    if not t.source.total_taxes_and_charges:
        for item in t.source.items:
            template = t.runtime.get_doc('Item Tax Template', item.item_tax_template)
            template.custom_zatca_tax_category, template.custom_exemption_reason_code = 'Exempted', 'VATEX-SA-29'
    root = etree.fromstring(t.xml)
    commits = t.database.commits
    transaction = owned_worker_transaction(t.runtime) if mode != 'standalone' else nullcontext()
    with transaction as owner:
        reading = owner.preparing(_business_tables(t.runtime, t.source)) if mode == 'preparing' else nullcontext()
        with reading, issuing_attempt(t.b.company.abbr, t.source, purpose='debug', runtime=t.runtime, translate=str) as scope:
            saved = t.runtime.get_doc('Sales Invoice', t.source.name)
            value = resolve_reference_source(scope, saved)
            assert value.source_kind == 'REVIEWED_HISTORICAL_ORIGINAL'
            assert value.issue_time == root.find('cbc:IssueTime', NS).text
            assert value.uuid == root.find('cbc:UUID', NS).text
            expected = {(node.find('cbc:ID', NS).text, node.find('cbc:Percent', NS).text)
                for node in root.xpath('./cac:TaxTotal/cac:TaxSubtotal/cac:TaxCategory', namespaces=NS)}
            assert {(group.code, f'{group.rate:.2f}') for group in value.groups} == expected
            assert resolve_reference_source(scope, saved) is value
    assert t.database.commits == commits and len(t.exchanges) == 1
    t.b.request.assert_not_called()


@pytest.mark.parametrize('replay', [('company', 0, 'sales', 'item-template-mixed-rates', 'SAR', False, IDENTITY, True)], indirect=True)
@pytest.mark.parametrize('fault', ['missing-receipt', 'missing-review', 'read-access'])
def test_historical_reference_requires_review_receipt_and_source_access(printable, fault):
    from zatca_erpgulf.zatca_erpgulf.advance_reference_source import resolve_reference_source
    from zatca_erpgulf.zatca_erpgulf.financial_xml_validation import FinancialXMLValidationError
    from zatca_erpgulf.zatca_erpgulf.issuing_attempt import issuing_attempt
    t = printable
    if fault != 'missing-review': t.publish()
    if fault == 'read-access':
        t.runtime.has_permission = lambda dt, operation, *, doc, user, raise_exception=True: dt != 'Sales Invoice'
    commits = t.database.commits
    with issuing_attempt(t.b.company.abbr, t.source, purpose='debug', runtime=t.runtime, translate=str) as scope:
        with pytest.raises(FinancialXMLValidationError) as caught:
            resolve_reference_source(scope, t.runtime.get_doc('Sales Invoice', t.source.name))
    assert str(caught.value).startswith('financial_reference_')
    assert t.database.commits == commits and not t.exchanges
    t.b.request.assert_not_called()


class NativeRecord(Document):
    def as_dict(self):
        return {key:value for key,value in vars(self).items() if not callable(value) and key not in ('meta','flags')}


@pytest.fixture
def replay(boundary,materials,monkeypatch,connections,tables,tmp_path,request):
    setup=registration_fixture.setup
    def configured(*args,**kwargs):
        result=setup(*args,**kwargs)
        args[0].company.custom_production_url='https://gw-fatoora.zatca.gov.sa/e-invoicing/core'
        return result
    monkeypatch.setattr(registration_fixture,'setup',configured)
    # Give the fixture a canonical unique SAN identity before any capture.
    options=getattr(request,'param',('company',0,'sales','invoice-template-15','SAR',False,IDENTITY))
    return financial_replay.__wrapped__(boundary,materials,monkeypatch,connections,tables,tmp_path,
        SimpleNamespace(param=options))


@pytest.fixture
def printable(replay,monkeypatch):
    t=replay
    t.review(expected_xml_sha256=t.checksum,history_review_id=t.review_id,history_page_after='0',legacy_unit_mapping=True)
    def operation(**options):
        return t.review(expected_xml_sha256=t.checksum,history_review_id=t.review_id,history_page_after='0',**options)
    assert operation(history_audit=True).audit.traversal_complete
    operation(legacy_allocation_operation='pause')
    t.runtime.conf.update(zatca_native_dispatch=1,zatca_native_only=1)
    assert operation(legacy_epoch_activation=True).active
    monkeypatch.setattr(WorkerTransaction,'utc_now',lambda owner:(owner.require_owner() or datetime(2026,12,5,13,14,15)))
    saved=prepare_delivery_review(t.review_id,t.source.doctype,t.source.name,t.file_doc.name,REASON,runtime=t.runtime)
    t.delivery_id=saved['record_id']
    for field,dt in (('items','Sales Invoice Item' if t.source.doctype=='Sales Invoice' else 'POS Invoice Item'),
            ('taxes','Sales Taxes and Charges'),('item_wise_tax_details','Item Wise Tax Detail')):
        if t.source.get(field) is not None:
            rows=[]
            for index,row in enumerate(t.source.get(field),1):
                values=vars(row).copy();values.update(doctype=dt,name=row.get('name') or field+'-'+str(index),
                    parent=t.source.name,parenttype=t.source.doctype,parentfield=field)
                rows.append(NativeRecord(**values))
            setattr(t.source,field,rows)
    t.source.company_name='Current ERP company label';t.source.customer_name='Current ERP buyer label'
    t.source.outstanding_amount=115;t.source.status='Unpaid';t.source.paid_amount=0
    with t.connection.cursor() as cursor:
        cursor.execute('ALTER TABLE `tab'+t.source.doctype+'` ADD COLUMN IF NOT EXISTS modified DATETIME(6)')
        cursor.execute('UPDATE `tab'+t.source.doctype+'` SET modified=%s WHERE name=%s',
            (datetime(2026,12,7,10,11,12,123456),t.source.name))
    t.connection.commit()
    get_doc=t.runtime.get_doc
    def read(dt,name,**options):
        result=get_doc(dt,name,**options)
        return NativeRecord(**vars(result)) if dt in ('Sales Invoice','POS Invoice') else result
    monkeypatch.setattr(t.runtime,'get_doc',read)
    t.runtime.get_meta=lambda dt:SimpleNamespace(get_table_fields=lambda:[],has_field=lambda field:True,
        get_field=lambda field:SimpleNamespace(fieldtype='Data'))
    monkeypatch.setattr(field_compat,'frappe',t.runtime)
    t.runtime.flags={};t.runtime.local.lang='en'
    monkeypatch.setattr(native_publication,'frappe',t.runtime);monkeypatch.setattr(native_publication,'_',str)
    t.publish=lambda reason=REASON:publication.review_historical_publication(t.delivery_id,reason,runtime=t.runtime)
    t.artifact=lambda:publication.read_historical_artifact(t.source.doctype,t.source.name,runtime=t.runtime)
    t.exchanges=[];t.reply=NativeResponse(200,'SYNTHETIC',json.dumps(dict(reportingStatus='REPORTED',
        validationResults=dict(status='PASS',infoMessages=[],warningMessages=[],errorMessages=[]))).encode())
    def exchange(url,body,headers,**options):
        assert OWNED_WORKER.get() is None and t.database.transaction_writes==0
        assert base64.b64decode(json.loads(body)['invoice'])==t.xml
        t.exchanges.append((url,body));return t.reply
    monkeypatch.setattr(native_transport,'_exchange',exchange)
    # Keep failing synthetic setup diagnostics useful without printing request,
    # authorization, XML, private keys or driver exception text.
    for phase in ('_prepare','_preflight','invoke_recovery','_retain'):
        target=getattr(legacy_recovery,phase)
        @wraps(target)
        def guarded(*args,_target=target,_phase=phase,**options):
            try:return _target(*args,**options)
            except Exception as error:
                frames=','.join(Path(frame.filename).name+':'+str(frame.lineno)
                    for frame in traceback.extract_tb(error.__traceback__))
                pytest.fail(_phase+':'+type(error).__name__+':'+str(getattr(error,'code',getattr(error,'name','')))+':'+frames,pytrace=False)
        monkeypatch.setattr(legacy_recovery,phase,guarded)
    def recover(**options):
        try:return legacy_recovery.recover_legacy_delivery_review(t.delivery_id,REASON,runtime=t.runtime,**options)
        except legacy_recovery.LegacyRecoveryError as error:pytest.fail(error.code,pytrace=False)
    t.recover=recover
    return t


@pytest.mark.parametrize('replay',[(kind,index,source,case,currency,False,IDENTITY)
    for kind,index in [('company',0),('device',2),('linked',1)] for source in ('sales','pos')
    for case in ('invoice-template-15','item-template-mixed-rates') for currency in ('SAR','USD')],indirect=True)
def test_actual_review_then_ordinary_source_reader_print_and_xml_use_the_retained_original(printable):
    t=printable;review=t.publish();assert review['version']==1 and not review['accepted']
    commits=t.database.commits
    t.runtime.get_roles=lambda actor:['Accounts User']
    t.runtime.has_permission=lambda dt,operation,*,doc,user,raise_exception=True:(operation=='read' and dt in
        ('Sales Invoice','POS Invoice','Company'))
    artifact=t.artifact()
    assert artifact.xml_bytes==t.xml and artifact.qr_payload==_payload(t.xml)[0] and not artifact.accepted
    assert artifact.source_kind=='SIMPLIFIED_GENERATED_XML' and artifact.state=='PREPARED'
    before=t.runtime.get_doc(t.source.doctype,t.source.name)
    rendered=t.runtime.get_doc(t.source.doctype,t.source.name)
    native_publication.before_print(rendered)
    native_publication.before_print(rendered)
    assert rendered.ksa_einv_qr.startswith('data:image/png;base64,')
    assert rendered.company_name==artifact.issued_parties.seller.registration_name
    assert rendered.customer_name==artifact.issued_parties.buyer.registration_name
    assert t.runtime.get_doc(t.source.doctype,t.source.name).company_name==before.company_name
    result=native_publication.preview_result(t.source.doctype,t.source.name,runtime=t.runtime,translate=str)
    assert result['status']=='READY' and result['publication_origin']=='RECONCILED_LEGACY'
    response=native_publication.xml_response(t.source.doctype,t.source.name,review['publication_id'],runtime=t.runtime,translate=str)
    assert response.get_data()==t.xml and 'no-store' in response.headers['Cache-Control']
    original=native_publication.xml_response(t.source.doctype,t.source.name,review['publication_id'],original=True,runtime=t.runtime,translate=str)
    assert original.get_data()==t.xml and t.database.commits==commits
    t.b.request.assert_not_called();t.source.save.assert_not_called();t.source.db_set.assert_not_called()


def test_a_current_full_profile_change_requires_explicit_revision_and_keeps_the_old_review(printable):
    t=printable;first=t.publish();t.source.custom_private_print_note='NEW CURRENT DATA'
    with pytest.raises(Exception,match='legacy_publication_source_changed'):t.artifact()
    second=t.publish('Review the added current Source field after checking the unchanged financial XML.')
    assert second['version']==2 and second['publication_id']!=first['publication_id']
    rows=t.database.sql('SELECT name,version,previous_record FROM `tabZATCA Legacy Publication` WHERE delivery_review=%s ORDER BY version',
        (t.delivery_id,),as_dict=True)
    assert len(rows)==2 and rows[1]['previous_record']==first['publication_id']
    assert t.artifact().issuance_id==second['publication_id'] and t.publish('Review the added current Source field after checking the unchanged financial XML.')['reused']


def test_collection_changes_are_allowed_but_fabricated_render_balances_are_not(printable):
    t=printable;t.publish();t.source.outstanding_amount=0;t.source.status='Paid'
    assert t.artifact().state=='PREPARED'
    rendered=t.runtime.get_doc(t.source.doctype,t.source.name);rendered.outstanding_amount=999
    with pytest.raises(Exception):native_publication.before_print(rendered)


def test_financial_differences_cannot_be_approved_by_a_reason_or_source_status(printable):
    t=printable;t.source.items[0].item_name='Changed current line';t.source.items[0].description='Changed current line'
    t.source.custom_zatca_status='REPORTED'
    with pytest.raises(Exception,match='legacy_publication_financial_difference'):t.publish()
    assert not t.database.sql('SELECT name FROM `tabZATCA Legacy Publication` WHERE delivery_review=%s',(t.delivery_id,),as_dict=True)


def test_unmanaged_phase1_does_not_start_native_storage_or_require_its_keys(printable,monkeypatch):
    t=printable;name=t.source.name+'-UNREGISTERED'
    t.database.sql('INSERT INTO `tab'+t.source.doctype+'` (name,company,docstatus) VALUES (%s,%s,1)',(name,t.source.company))
    t.database.commit()
    start=Mock(side_effect=AssertionError('No native storage for an unmanaged source'))
    monkeypatch.setattr(publication,'owned_worker_transaction',start)
    assert publication.read_historical_artifact(t.source.doctype,name,runtime=t.runtime) is None
    start.assert_not_called()


def test_source_and_company_read_denials_stop_publication_without_changing_custody(printable):
    t=printable;t.publish();commits=t.database.commits
    t.runtime.has_permission=lambda dt,operation,*,doc,user,raise_exception=True:dt!='Company'
    with pytest.raises(Exception):t.artifact()
    assert t.database.commits==commits


def test_missing_or_unreviewed_custody_cannot_fall_back_to_the_legacy_qr(printable):
    t=printable
    with pytest.raises(Exception,match='legacy_publication_review_required'):t.artifact()
    with pytest.raises(Exception):native_publication.before_print(t.runtime.get_doc(t.source.doctype,t.source.name))


def clearance(t,status=200):
    return NativeResponse(status,'SYNTHETIC',json.dumps(dict(clearanceStatus='CLEARED',
        clearedInvoice=base64.b64encode(t.xml).decode(),validationResults=dict(status='PASS',
            infoMessages=[],warningMessages=[],errorMessages=[]))).encode())


@pytest.mark.parametrize('status',[200,208])
@pytest.mark.parametrize('replay',[(kind,index,source,'item-template-mixed-rates','USD',True,IDENTITY)
    for kind,index in [('company',0),('device',2),('linked',1)] for source in ('sales','pos')],indirect=True)
def test_standard_print_requires_the_real_saved_matching_clearance_and_survives_current_key_changes(printable,status):
    t=printable;t.source.custom_zatca_status='CLEARED'
    with pytest.raises(Exception,match='legacy_publication_standard_response_required'):t.publish()
    t.reply=clearance(t,status);result=t.recover()
    assert result['outcome'] in ('CLEARANCE_MATCHED','CLEARANCE_DUPLICATE_MATCHED')
    saved=t.publish();calls=len(t.exchanges)
    t.change(t.selected,'custom_private_key','INVALID CURRENT KEY')
    t.change(t.b.company,'custom_phase_1_or_2','Phase-1');t.path.unlink()
    t.runtime.get_roles=lambda actor:['Accounts User']
    t.runtime.has_permission=lambda dt,operation,*,doc,user,raise_exception=True:(operation=='read' and dt in
        ('Sales Invoice','POS Invoice','Company'))
    artifact=t.artifact()
    assert artifact.accepted and artifact.state=='CLEARED' and artifact.source_kind=='STANDARD_CLEARED_XML'
    assert artifact.xml_bytes==t.xml and artifact.issuance_id==saved['publication_id'] and len(t.exchanges)==calls


@pytest.mark.parametrize('replay',[(kind,index,source,'invoice-template-15','SAR',True,IDENTITY)
    for kind,index in [('company',0),('device',2),('linked',1)] for source in ('sales','pos')],indirect=True)
def test_standard303_uses_only_its_bound_reporting_response(printable):
    t=printable;t.reply=NativeResponse(303,'SYNTHETIC',b'{}')
    first=t.recover();assert first['outcome']=='CLEARANCE_DISABLED'
    with pytest.raises(Exception,match='legacy_publication_standard_response_required'):t.publish()
    t.reply=NativeResponse(202,'SYNTHETIC',json.dumps(dict(reportingStatus='REPORTED',
        validationResults=dict(status='PASS',infoMessages=[],warningMessages=[],errorMessages=[]))).encode())
    t.recover(mode='fallback',previous_attempt=first['attempt_id'],previous_fence=first['fence_token'])
    t.publish();artifact=t.artifact()
    assert artifact.accepted and artifact.state=='REPORTED' and artifact.source_kind=='STANDARD_303_REPORTED_XML'
    assert len(t.exchanges)==2 and t.exchanges[0][1]==t.exchanges[1][1]


def test_a_matching_reporting_response_updates_only_the_derived_view_without_another_print_review(printable):
    t=printable;saved=t.publish();t.recover()
    current=t.artifact()
    assert current.accepted and current.state=='REPORTED' and current.issuance_id==saved['publication_id']
    assert current.xml_bytes==t.xml and len(t.exchanges)==1


def test_recognized_reporting409_is_not_confused_with_a_generic_duplicate_error(printable):
    t=printable;t.publish()
    t.reply=NativeResponse(409,'SYNTHETIC',json.dumps(dict(reportingStatus='NOT_REPORTED',validationResults=dict(status='ERROR',
        infoMessages=[],warningMessages=[],errorMessages=[dict(type='ERROR',status='ERROR',
            message='Invoice was already reported successfully earlier.')]))).encode())
    assert t.recover()['outcome']=='REPORTING_DUPLICATE_MATCHED'
    assert t.artifact().accepted and t.artifact().state=='REPORTED'


@pytest.mark.parametrize('status',[200,400])
def test_a_rejected_or_unconfirmed_new_response_holds_printing_but_retains_diagnostic_original(printable,status):
    t=printable;saved=t.publish();commits=t.database.commits
    t.reply=NativeResponse(status,'SYNTHETIC',json.dumps(dict(reportingStatus='NOT_REPORTED',validationResults=dict(status='ERROR',
        infoMessages=[],warningMessages=[],errorMessages=[dict(type='ERROR',status='ERROR',message='Synthetic rejection')]))).encode())
    t.recover();t.source.custom_zatca_status='REPORTED'
    with pytest.raises(Exception,match='legacy_publication_response_review'):t.artifact()
    result=native_publication.preview_result(t.source.doctype,t.source.name,runtime=t.runtime,translate=str)
    assert result['status']=='REVIEW' and 'qr_data_uri' not in result
    with pytest.raises(Exception):native_publication.before_print(t.runtime.get_doc(t.source.doctype,t.source.name))
    response=native_publication.xml_response(t.source.doctype,t.source.name,saved['publication_id'],
        original=True,runtime=t.runtime,translate=str)
    assert response.get_data()==t.xml and len(t.exchanges)==1


@pytest.mark.parametrize('status',[401,503])
def test_technical_or_auth_failure_does_not_invent_acceptance_or_regenerate_the_print_copy(printable,status):
    t=printable;t.publish();t.reply=NativeResponse(status,'SYNTHETIC',b'')
    t.recover();artifact=t.artifact()
    assert artifact.state=='OUTCOME_UNKNOWN' and not artifact.accepted and artifact.xml_bytes==t.xml


def test_lost_commit_acknowledgment_reuses_the_same_review_without_replacing_the_source(printable,monkeypatch):
    t=printable;commit=t.database.commit
    def lost():commit();raise RuntimeError('PRIVATE ACK')
    monkeypatch.setattr(t.database,'commit',lost)
    with pytest.raises(Exception):t.publish()
    monkeypatch.setattr(t.database,'commit',commit)
    rows=t.database.sql('SELECT name FROM `tabZATCA Legacy Publication` WHERE delivery_review=%s',(t.delivery_id,),as_dict=True)
    t.database.rollback();result=t.publish()
    assert result['reused'] and result['publication_id']==rows[0]['name'] and len(rows)==1


def test_failed_head_compare_rolls_back_the_new_print_review_with_no_orphan(printable,monkeypatch):
    t=printable;sql=t.database.sql;commits=t.database.commits
    def failed(statement,values=(),**kwargs):
        result=sql(statement,values,**kwargs)
        return [{'changed':0}] if statement=='SELECT ROW_COUNT() AS changed' else result
    monkeypatch.setattr(t.database,'sql',failed)
    with pytest.raises(Exception):t.publish()
    assert not sql('SELECT name FROM `tabZATCA Legacy Publication` WHERE delivery_review=%s',(t.delivery_id,),as_dict=True)
    assert t.database.commits==commits


@pytest.mark.parametrize('fault',['header','body','pointer','missing'])
def test_corrupt_print_custody_never_selects_an_old_file_or_source_status(printable,fault):
    t=printable;saved=t.publish();identifier=saved['publication_id']
    if fault=='header':t.database.sql('UPDATE `tabZATCA Legacy Publication` SET header=%s WHERE name=%s',('{}',identifier))
    elif fault=='body':t.database.sql('UPDATE `tabZATCA Legacy Publication` SET xml_ciphertext=%s WHERE name=%s',('v1.INVALID',identifier))
    elif fault=='pointer':t.database.sql('UPDATE `tabZATCA Legacy Delivery Review` SET publication_version=99 WHERE name=%s',(t.delivery_id,))
    else:t.database.sql('DELETE FROM `tabZATCA Legacy Publication` WHERE name=%s',(identifier,))
    t.database.commit()
    with pytest.raises(Exception):t.artifact()
    with pytest.raises(Exception):native_publication.before_print(t.runtime.get_doc(t.source.doctype,t.source.name))


@pytest.mark.parametrize('replay',[(kind,index,source,'item-template-mixed-rates','USD',False,IDENTITY)
    for kind,index in [('company',0),('device',2),('linked',1)] for source in ('sales','pos')],indirect=True)
def test_normal_pdf_download_embeds_the_exact_reviewed_original_without_file_writes(printable):
    t=printable;saved=t.publish();commits=t.database.commits
    def render(**options):
        assert options['as_pdf'] is True
        native_publication.before_print(options['doc'])
        return blank_pdf()
    t.runtime.get_print=render
    t.runtime.get_roles=lambda actor:['Accounts User']
    t.runtime.has_permission=lambda dt,operation,*,doc,user,raise_exception=True:(operation in ('read','print') and dt in
        ('Sales Invoice','POS Invoice','Company'))
    response=native_pdf.pdf_response(t.source.doctype,t.source.name,saved['publication_id'],runtime=t.runtime,translate=str)
    with pikepdf.Pdf.open(BytesIO(response.get_data())) as pdf:
        assert len(pdf.attachments)==1
        attachment=next(iter(pdf.attachments.values()))
        assert attachment.get_file().read_bytes()==t.xml
    assert t.database.commits==commits and not t.exchanges


def test_pdf_export_requires_actual_source_print_permission(printable):
    t=printable;saved=t.publish();t.runtime.get_print=Mock(side_effect=AssertionError('No rendering'))
    t.runtime.has_permission=lambda dt,operation,*,doc,user,raise_exception=True:operation=='read'
    with pytest.raises(Exception):native_pdf.pdf_response(t.source.doctype,t.source.name,saved['publication_id'],runtime=t.runtime,translate=str)
    t.runtime.get_print.assert_not_called()


@pytest.mark.parametrize('denial',['manager','source-write','file-read'])
def test_review_admission_requires_the_real_operator_and_current_saved_permissions(printable,denial):
    t=printable;commits=t.database.commits
    if denial=='manager':t.runtime.get_roles=lambda actor:['Accounts User']
    else:
        t.runtime.has_permission=lambda dt,operation,*,doc,user,raise_exception=True:not (
            denial=='source-write' and dt==t.source.doctype and operation=='write' or
            denial=='file-read' and dt=='File' and operation=='read')
    with pytest.raises(Exception):t.publish()
    assert not t.database.sql('SELECT name FROM `tabZATCA Legacy Publication` WHERE delivery_review=%s',
        (t.delivery_id,),as_dict=True)
    assert t.database.commits==commits and not t.exchanges


def test_review_never_takes_over_a_callers_pending_invoice_transaction(printable):
    t=printable;commits=t.database.commits
    t.database.sql('UPDATE `tab'+t.source.doctype+'` SET docstatus=2 WHERE name=%s',(t.source.name,))
    with pytest.raises(Exception):t.publish()
    assert t.database.transaction_writes==1 and t.database.commits==commits
    assert t.database.sql('SELECT docstatus FROM `tab'+t.source.doctype+'` WHERE name=%s',
        (t.source.name,),as_dict=True)[0]['docstatus']==2
    t.database.rollback()
    assert t.runtime.get_doc(t.source.doctype,t.source.name).docstatus==1


@pytest.mark.parametrize('change',['source','review','receipt'])
def test_normal_pdf_rechecks_source_review_and_response_after_rendering(printable,change):
    t=printable;saved=t.publish();t.runtime.local.lang='ar';renders=[]
    def render(**options):
        renders.append(options['doc'].name)
        native_publication.before_print(options['doc'])
        if change=='source':t.source.custom_private_print_note='Changed while rendering'
        elif change=='review':t.publish('Explicit newer review committed while the earlier PDF was rendering.')
        else:
            t.reply=NativeResponse(400,'SYNTHETIC',json.dumps(dict(reportingStatus='NOT_REPORTED',
                validationResults=dict(status='ERROR',infoMessages=[],warningMessages=[],
                    errorMessages=[dict(type='ERROR',status='ERROR',message='Synthetic rejection')]))).encode())
            t.recover()
        return blank_pdf()
    t.runtime.get_print=render
    with pytest.raises(native_publication.NativePublicationError) as caught:
        native_pdf.pdf_response(t.source.doctype,t.source.name,saved['publication_id'],runtime=t.runtime,translate=str,language='en')
    assert caught.value.__context__ is None and t.runtime.local.lang=='ar'
    assert renders==[t.source.name]
