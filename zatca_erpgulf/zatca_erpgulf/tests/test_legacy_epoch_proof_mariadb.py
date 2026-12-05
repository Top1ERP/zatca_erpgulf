"""Positive-head native admission with explicit activation fixture modes.

Default codec tests supply a synthetic activation. The owned/paused modes serve
the separate actual activation suite. Review, signed history/capture/audit and
allocation pause use actual services on private Unix-only SQL. No installed
acceptance, fleet proof, authority call or response acceptance is fabricated.
"""

import base64
import hashlib
import json
import os
from datetime import datetime,timezone
from dataclasses import replace
from functools import partial
from types import SimpleNamespace
from unittest.mock import Mock
from uuid import uuid4

import pytest

from zatca_erpgulf.zatca_erpgulf import legacy_epoch_proof as proof
from zatca_erpgulf.zatca_erpgulf.dispatch_record_codec import DispatchRecordError
from zatca_erpgulf.zatca_erpgulf.dispatch_store import DispatchStore,DispatchStoreError
from zatca_erpgulf.zatca_erpgulf.epoch_activation import active_epoch_proof
from zatca_erpgulf.zatca_erpgulf.invoice_xml_core import INITIAL_PREVIOUS_HASH
from zatca_erpgulf.zatca_erpgulf.issuing_attempt import issuing_attempt
from zatca_erpgulf.zatca_erpgulf.issuing_attempt import ACTIVE,confirm_issuing_transport
from zatca_erpgulf.zatca_erpgulf.native_dispatch import prepare_saved_invoice,reserve_saved_issuance,read_retained_invoice
from zatca_erpgulf.zatca_erpgulf.native_preparation import native_preparation,PreparedRequestHandoff
from zatca_erpgulf.zatca_erpgulf.worker_transaction import owned_worker_transaction
from zatca_erpgulf.zatca_erpgulf.tests.test_native_registration_mariadb import (
    boundary,materials,legacy,connections,isolated_server,tables,
)
from zatca_erpgulf.zatca_erpgulf.tests.test_legacy_unit_store_mariadb import IDENTITY
from zatca_erpgulf.zatca_erpgulf.tests.test_native_preparation import registration
from zatca_erpgulf.zatca_erpgulf.tests.test_credential_selection import Document


pytestmark=pytest.mark.skipif(os.environ.get('ZATCA_RUN_ISOLATED_MARIADB')!='1',reason='Owned Unix SQL only')
REASON=b'Synthetic continuity activation fixture, not an installed handoff.'


def checksum(value):return hashlib.sha256(value).hexdigest()


def build_integrity_checked_sample(t,source):
    """Use the existing automatic signer's stabilization for synthetic history.

    The generic native test builder feeds a compact automatic template to the
    ordinary signer; its namespace expansion changes that fixture's final body
    hash. Do not repair production signing or weaken audit admission for it.
    Bind the real current Production snapshot explicitly to the established
    automatic signer instead. This remains a synthetic metadata/amount builder.
    """
    from lxml import etree
    from zatca_erpgulf.zatca_erpgulf import sign_invoice,sign_invoice_first,submission_context
    from zatca_erpgulf.zatca_erpgulf.native_preparation import ACTIVE_PREPARATION
    from zatca_erpgulf.zatca_erpgulf.signed_xml_pipeline import SigningTools
    from zatca_erpgulf.zatca_erpgulf.invoice_payload import read_invoice_payload
    from zatca_erpgulf.zatca_erpgulf.tests.test_native_preparation import reader
    ticket=ACTIVE_PREPARATION.get();scope=ACTIVE.get();material=scope.signing_material()
    _,raw=sign_invoice._build_onboarding_invoice_xml(t.b.company,'Simplified Invoice',
        issue_instant=datetime(2026,11,10,9,5,42,tzinfo=timezone.utc))
    root=etree.fromstring(raw.encode())
    ns={'cbc':'urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2',
        'cac':'urn:oasis:names:specification:ubl:schema:xsd:CommonAggregateComponents-2'}
    root.find('cbc:ID',ns).text=source.name;root.find('cbc:UUID',ns).text=ticket.invoice_uuid
    if ticket.replacement_timestamp is not None:
        root.find('cbc:IssueDate',ns).text=ticket.replacement_timestamp.xml_date
        root.find('cbc:IssueTime',ns).text=ticket.replacement_timestamp.xml_time
    root.xpath("./cac:AdditionalDocumentReference[cbc:ID='ICV']/cbc:UUID",namespaces=ns)[0].text=ticket.icv
    root.xpath("./cac:AdditionalDocumentReference[cbc:ID='PIH']/cac:Attachment/cbc:EmbeddedDocumentBinaryObject",namespaces=ns)[0].text=ticket.previous_hash
    tools=SigningTools.from_namespace(vars(sign_invoice_first))
    tools=replace(tools,**{name:partial(getattr(sign_invoice_first,name),_snapshot=material) for name in (
        'digital_signature','extract_certificate_details','certificate_hash','signxml_modify',
        'populate_the_ubl_extensions_output','generate_tlv_xml')})
    signed=sign_invoice._sign_onboarding_xml(etree.tostring(root).decode(),t.b.company,tools=tools)
    scope.expect_prepared_payload(ticket.invoice_uuid,signed.encoded_hash)
    path=sign_invoice_first.structuring_signedxml(source.name,signed.xml)
    from zatca_erpgulf.zatca_erpgulf.legacy_delivery_codec import captured_endpoint
    submission_context.get_submission_context('TC',source,source.name,captured_endpoint(signed.xml.encode()),expected_doctype=source.doctype)
    read_invoice_payload(ticket.invoice_uuid,signed.encoded_hash,path,read_xml=reader)
    confirm_issuing_transport('TC',source,runtime=scope.runtime)


@pytest.fixture
def continuity(boundary,materials,monkeypatch,connections,tables,tmp_path,request):
    options=getattr(request,'param',('company',0,1,'sales'))
    kind,index,count,source_kind=options[:4]
    activation_mode=options[4] if len(options)>4 else 'synthetic'
    t=legacy.__wrapped__(boundary,materials,monkeypatch,connections,tables,tmp_path,
        SimpleNamespace(param=(kind,index,'1',source_kind,'Simplified Invoice',IDENTITY)))
    previous=INITIAL_PREVIOUS_HASH
    original_names=[]
    for position in range(1,count+1):
        source=t.source if position==count else Document(**(vars(t.source)|dict(name=t.source.name+'-H'+str(position))))
        t.prototypes[source.doctype,source.name]=source
        values=registration(t.b,t.selected,t.materials[index])
        values.update(last_icv=str(position-1),previous_hash=previous)
        with pytest.raises(PreparedRequestHandoff) as ready:
            with native_preparation(t.b.frappe,source_identity=(source.doctype,source.name),company_name=t.b.company.name,
                    chain=values,invoice_uuid=str(uuid4()),owner_check=lambda:True):
                with issuing_attempt('TC',source,purpose='production',runtime=t.b.frappe,translate=str,invoice_doc=source):
                    build_integrity_checked_sample(t,source)
        packet=ready.value.packet;xml=base64.b64decode(json.loads(packet.request_bytes)['invoice'])
        source.custom_uuid=packet.invoice_uuid;source.custom_zatca_icv=str(position)
        if position==count:
            t.change(source,'custom_uuid',packet.invoice_uuid);t.change(source,'custom_zatca_icv',str(position))
            t.path.write_bytes(xml);root_xml=xml
        else:
            filename='PREFIX-'+str(uuid4())+'.xml';t.path.with_name(filename).write_bytes(xml)
            with t.connection.cursor() as cursor:
                cursor.execute('INSERT INTO `tab'+source.doctype+'` (name,company,docstatus,custom_uuid,custom_zatca_icv,'
                    'custom_zatca_issuing_unit) VALUES (%s,%s,1,%s,%s,%s)',
                    (source.name,source.company,source.custom_uuid,str(position),source.custom_zatca_issuing_unit))
                cursor.execute('INSERT INTO `tabFile` (name,attached_to_doctype,attached_to_name,is_private,file_name,file_url) '
                    'VALUES (%s,%s,%s,1,%s,%s)',('FILE-'+str(uuid4()),source.doctype,source.name,filename,'/private/files/'+filename))
            t.connection.commit()
        original_names.append(source.name);previous=packet.invoice_hash
    t.change(t.selected,'custom_pih',previous);t.change(t.counter,'last_issued_icv',str(count))
    review=t.review(expected_xml_sha256=checksum(root_xml));t.review_id=review.record_id
    def operation(**options):
        return t.review(expected_xml_sha256=checksum(root_xml),history_review_id=review.record_id,history_page_after='0',**options)
    operation(legacy_unit_mapping=True)
    cursor='0'
    while True:
        captured=t.review(expected_xml_sha256=checksum(root_xml),history_review_id=review.record_id,
            history_page_after=cursor,history_capture=True)
        cursor=captured.history_page.next_after_icv
        if cursor is None:break
    audit=operation(history_audit=True).audit
    assert audit.traversal_complete and audit.checked_sources==str(count) and audit.genesis_match is True
    assert audit.crypto_hash_mismatches==audit.crypto_unverified_signatures==audit.crypto_unavailable_sources=='0', (
        audit.crypto_hash_mismatches,audit.crypto_unverified_signatures,audit.crypto_unavailable_sources)
    held=operation(legacy_allocation_operation='pause').allocation_hold
    t.activate=lambda:operation(legacy_epoch_activation=True)
    t.runtime.conf.update(zatca_native_dispatch=1,zatca_native_only=1)
    if activation_mode=='owned':
        activated=t.activate()
        assert activated.active and not activated.activation.reused
        h=json.loads(t.database.sql('SELECT activation_header FROM `tabZATCA Issuing Chain` WHERE name=%s',
            (review.record_id,),as_dict=True)[0]['activation_header'])
    elif activation_mode=='paused':
        h=None
    else:
        h=synthetic_activation(t,review,held,count,previous)
    t.selected.custom_zatca_native_chain=review.record_id if h is not None else None
    t.runtime.get_meta=lambda dt:SimpleNamespace(get_table_fields=lambda:[],has_field=lambda field:True,get_field=lambda name:SimpleNamespace(fieldtype='Data'))
    with t.connection.cursor() as cursor:
        for doctype in ('Sales Invoice','POS Invoice'):
            columns=t.database.sql('SELECT COLUMN_NAME AS field FROM information_schema.columns WHERE table_schema=DATABASE() '
                'AND table_name=%s',('tab'+doctype,),as_dict=True)
            names={row['field'] for row in columns}
            for name,declaration in (('custom_zatca_status','VARCHAR(140)'),('custom_zatca_full_response','LONGTEXT')):
                if name not in names:cursor.execute('ALTER TABLE `tab'+doctype+'` ADD COLUMN `'+name+'` '+declaration)
    t.connection.commit()
    def fresh(doctype=t.source.doctype):
        name='NATIVE-'+str(uuid4())
        source=Document(**(vars(t.source)|dict(doctype=doctype,name=name,custom_uuid=None,custom_zatca_icv=None,
            custom_zatca_issuing_unit=None,custom_zatca_status=None,custom_zatca_full_response=None,save=Mock(),db_set=Mock())))
        t.prototypes[doctype,name]=source
        with t.connection.cursor() as cursor:
            cursor.execute('INSERT INTO `tab'+doctype+'` (name,company,docstatus) VALUES (%s,%s,1)',(name,source.company))
        t.connection.commit()
        return source
    t.fresh=fresh;t.seed=count;t.seed_hash=previous;t.hold_id=held.hold_id;t.root_proof=h;t.original_names=tuple(original_names)
    t.prepare=lambda source:prepare_saved_invoice(source.doctype,source.name,runtime=t.runtime,translate=str,build=lambda doc:build_integrity_checked_sample(t,doc))
    return t


def synthetic_activation(t,review,held,count,previous):
    """Explicit codec reader fixture; the separate owned mode uses the writer."""
    with owned_worker_transaction(t.runtime) as owner:
        root=owner.database.sql('SELECT * FROM `tabZATCA Issuing Chain` WHERE name=%s FOR UPDATE',(review.record_id,),as_dict=True)[0]
        unit=owner.database.sql('SELECT * FROM `tabZATCA EGS Unit` WHERE name=%s FOR UPDATE',(review.record_id,),as_dict=True)[0]
        hold=owner.database.sql('SELECT * FROM `tabZATCA Legacy Allocation Hold` WHERE name=%s FOR UPDATE',(held.hold_id,),as_dict=True)[0]
        h=dict(record_id=review.record_id,unit_id=unit['record_id'],owner_key=root['owner_key'],
            unit_header_sha256=checksum(unit['identity_header'].encode()),epoch_certificate_key=unit['initial_epoch_key'],
            certificate_sha256=root['certificate_sha256'],public_key_sha256=root['public_key_sha256'],
            epoch_number=1,unit_version=1,chain_version=1,seed_icv=str(count),seed_pih=previous,
            activated_by=owner.actor,activated_at_utc=owner.utc_now().strftime('%Y-%m-%dT%H:%M:%S.%f'),reason_sha256=checksum(REASON),
            review_header_sha256=checksum(root['registration_header'].encode()),review_evidence_sha256=root['registration_evidence_sha256'],
            capture_head_sha256=checksum(root['legacy_history_header'].encode()),audit_header_sha256=checksum(root['legacy_audit_header'].encode()),
            allocation_hold_id=held.hold_id,allocation_pause_sha256=checksum(hold['pause_header'].encode()),continuity_policy=proof.POLICY)
        encoded=proof.validate_activation(h)
        owner.database.sql('UPDATE `tabZATCA Issuing Chain` SET native_unit_id=%s,epoch_number=1,epoch_certificate_key=%s,'
            'activation_header=%s,activation_ciphertext=%s,state_version=1,active=1,active_owner_key=owner_key,'
            'registration_review_key=NULL WHERE name=%s',
            (unit['record_id'],unit['initial_epoch_key'],encoded.decode(),owner.cipher.seal(review.record_id,proof.DOMAIN,encoded,REASON),review.record_id))
        owner.database.sql('UPDATE `tabZATCA EGS Unit` SET active_epoch_id=%s,state_version=1 WHERE name=%s',
            (review.record_id,unit['record_id']))
        owner.database.sql('UPDATE `tab'+t.selected.doctype+'` SET custom_zatca_native_chain=%s WHERE name=%s',
            (review.record_id,t.selected.name))
        owner.commit()
    return h


def open_proof(t):
    with owned_worker_transaction(t.runtime) as owner:
        store=DispatchStore(owner.database,storage_namespace=owner.storage_namespace,cipher=owner.cipher,owner_check=owner.owner_current)
        return active_epoch_proof(store,store.lock_active_chain(t.root_proof['owner_key']))


@pytest.mark.parametrize('continuity',[(kind,index,count,source) for kind,index in [('company',0),('device',2),('linked',1)]
    for count in (1,27) for source in ('sales','pos')],indirect=True)
def test_genuine_prefix_continues_at_next_icv_and_pih_without_modifying_old_records(continuity):
    t=continuity;assert open_proof(t)['seed_icv']==str(t.seed)
    before=t.database.sql('SELECT * FROM `tabZATCA ICV Counter` WHERE name=%s',(t.counter.name,),as_dict=True)
    old=t.database.sql('SELECT name,custom_uuid,custom_zatca_icv,custom_zatca_issuing_unit FROM `tab'+t.source.doctype+'` '
        'WHERE custom_zatca_issuing_unit=%s ORDER BY name',(t.source.custom_zatca_issuing_unit,),as_dict=True)
    source=t.fresh();first=t.prepare(source)
    view=read_retained_invoice(source.doctype,source.name,runtime=t.runtime)
    assert view.icv==str(t.seed+1) and not view.accepted and first.state=='PREPARED'
    from zatca_erpgulf.zatca_erpgulf.artifact_evidence import inspect_invoice_artifact
    parsed=inspect_invoice_artifact(view.original_xml)
    assert parsed.previous_hash==t.seed_hash and parsed.icv==t.seed+1
    assert t.prepare(source).reused and open_proof(t)['seed_icv']==str(t.seed)
    assert t.database.sql('SELECT * FROM `tabZATCA ICV Counter` WHERE name=%s',(t.counter.name,),as_dict=True)==before
    assert t.database.sql('SELECT name,custom_uuid,custom_zatca_icv,custom_zatca_issuing_unit FROM `tab'+t.source.doctype+'` '
        'WHERE custom_zatca_issuing_unit=%s ORDER BY name',(t.source.custom_zatca_issuing_unit,),as_dict=True)==old
    second=t.fresh();t.prepare(second)
    following=read_retained_invoice(second.doctype,second.name,runtime=t.runtime)
    assert following.icv==str(t.seed+2) and inspect_invoice_artifact(following.original_xml).previous_hash==view.invoice_hash
    invocation=reserve_saved_issuance(source.doctype,source.name,runtime=t.runtime,translate=str)
    assert invocation.issuance_id==first.record_id and not hasattr(invocation,'accepted')
    assert open_proof(t)['seed_icv']==str(t.seed)
    t.b.request.assert_not_called()


@pytest.mark.parametrize('fault',['counter-active','counter-position','hold-cipher','hold-state','audit-cipher',
    'audit-header','capture-cipher','unit-cipher','proof-cipher','proof-header','review-header'])
def test_partial_or_tampered_continuity_never_grants_new_generation(continuity,fault):
    t=continuity
    with t.connection.cursor() as cursor:
        if fault.startswith('counter-'):
            key,value=('active',1) if fault=='counter-active' else ('last_issued_icv','0')
            cursor.execute('UPDATE `tabZATCA ICV Counter` SET `'+key+'`=%s WHERE name=%s',(value,t.counter.name))
        elif fault.startswith('hold-'):
            key,value=('pause_ciphertext','v1.PRIVATE') if fault=='hold-cipher' else ('state','RESUMED')
            cursor.execute('UPDATE `tabZATCA Legacy Allocation Hold` SET `'+key+'`=%s WHERE name=%s',(value,t.hold_id))
        elif fault=='unit-cipher':
            cursor.execute('UPDATE `tabZATCA EGS Unit` SET identity_ciphertext=%s WHERE name=%s',('v1.PRIVATE',t.review_id))
        else:
            key={'audit-cipher':'legacy_audit_ciphertext','audit-header':'legacy_audit_header',
                'capture-cipher':'legacy_history_ciphertext','proof-cipher':'activation_ciphertext',
                'proof-header':'activation_header','review-header':'registration_header'}[fault]
            value='{}' if key.endswith('_header') else 'v1.PRIVATE'
            cursor.execute('UPDATE `tabZATCA Issuing Chain` SET `'+key+'`=%s WHERE name=%s',(value,t.review_id))
    t.connection.commit();source=t.fresh();commits=t.database.commits
    with pytest.raises((DispatchStoreError,DispatchRecordError)) as failed:t.prepare(source)
    expected={'counter-active':'legacy_activation_counter_binding','counter-position':'legacy_activation_counter_binding',
        'hold-state':'legacy_activation_pause_binding','audit-header':'dispatch_header_shape',
        'proof-header':'dispatch_header_shape','review-header':'dispatch_header_shape'}
    if fault in expected:assert failed.value.code==expected[fault]
    else:assert failed.value.code in ('dispatch_ciphertext_encoding','dispatch_record_integrity','dispatch_ciphertext_size')
    assert t.database.commits==commits and not t.database.sql('SELECT name FROM `tabZATCA Issuance` WHERE chain=%s',
        (t.review_id,),as_dict=True)
    t.b.request.assert_not_called()
