"""Actual pending signing/coordinator on fixture SQL and intercepted HTTP only.

Real local signatures/QR and custody run together; no SDK, real CA, installed
ERP, authority endpoint or actual dummy-company rehearsal is exercised.
"""

import base64
from datetime import timezone
import json
import os
from unittest.mock import Mock

from cryptography import x509
from cryptography.hazmat.primitives import hashes,serialization
from cryptography.hazmat.primitives.asymmetric import ec
from lxml import etree
import pytest

from zatca_erpgulf.zatca_erpgulf import renewal_operations as operations,sign_invoice,sign_invoice_first
from zatca_erpgulf.zatca_erpgulf.credential_snapshot import authentication_certificate_der
from zatca_erpgulf.zatca_erpgulf.native_renewal import NativeRenewalError
from zatca_erpgulf.zatca_erpgulf.native_transport import NativeResponse,NativeTransportError
from zatca_erpgulf.zatca_erpgulf.local_integrity_evidence import inspect_local_integrity, REHASHED
from zatca_erpgulf.zatca_erpgulf.tests.test_credential_selection import Document
from zatca_erpgulf.zatca_erpgulf.tests.test_renewal_followup_mariadb import followup,paused,prepared,chain,active,flow,target,functionality,ccsid_after,boundary,materials,connections,isolated_server,tables,check_response


pytestmark=pytest.mark.skipif(os.environ.get('ZATCA_RUN_ISOLATED_MARIADB')!='1',reason='Fixture-owned private Unix SQL only')


@pytest.fixture
def coordinated(followup,monkeypatch):
    t=followup;name='SYNTHETIC-ADDRESS-'+t.pending.record_id
    with t.connection.cursor() as cursor:
        cursor.execute('CREATE TABLE IF NOT EXISTS `tabAddress` (name VARCHAR(140) PRIMARY KEY,address_line1 VARCHAR(140),'
            'address_line2 VARCHAR(140),city VARCHAR(140),custom_building_number VARCHAR(140),pincode VARCHAR(140),state VARCHAR(140)) ENGINE=InnoDB')
        cursor.execute('INSERT INTO `tabAddress` VALUES (%s,%s,%s,%s,%s,%s,%s)',(name,'Test Street','District','Riyadh','1234','12345',''))
    t.connection.commit();load=t.runtime.get_doc
    def get_doc(dt,identity,**options):
        if dt!='Address':return load(dt,identity,**options)
        suffix=' FOR UPDATE NOWAIT' if options.get('for_update') else ''
        row=t.database.sql('SELECT * FROM `tabAddress` WHERE name=%s'+suffix,(identity,),as_dict=True)[0]
        return Document(doctype=dt,**dict(row),links=[Document(link_doctype='Company',link_name=t.b.company.name)])
    t.runtime.get_doc=get_doc
    def get_all(dt,**options):
        assert dt=='Dynamic Link' and options['filters']['link_name']==t.b.company.name
        return [name]
    t.runtime.get_all=get_all;t.runtime.flags={}
    monkeypatch.setattr(sign_invoice,'frappe',t.runtime);monkeypatch.setattr(sign_invoice_first,'frappe',t.runtime)
    sent=[]
    def invoke(value,*,runtime):
        assert runtime is t.runtime
        # Another physical connection sees the committed reservation and can
        # take its lock NOWAIT: neither preparation nor preflight survives HTTP.
        observer=t.connections()
        try:
            with observer.cursor() as cursor:
                cursor.execute('SELECT state,request_header FROM `tabZATCA Onboarding Attempt` WHERE name=%s FOR UPDATE NOWAIT',(value.record_id,))
                state,header=cursor.fetchone();assert state=='RESERVED';header=json.loads(header)
                cursor.execute('SELECT name FROM `tabZATCA Issuing Chain` WHERE name=%s FOR UPDATE NOWAIT',(t.chain_id,))
                assert cursor.fetchone()==(t.chain_id,)
        finally:observer.close()
        sent.append(value)
        if value.route.endpoint=='production/csids':return t.production()
        payload=json.loads(value.request_bytes);xml=base64.b64decode(payload['invoice'])
        cert=x509.load_der_x509_certificate(authentication_certificate_der(value.authorization))
        root=etree.fromstring(xml);ns={'ds':'http://www.w3.org/2000/09/xmldsig#',
            'cac':'urn:oasis:names:specification:ubl:schema:xsd:CommonAggregateComponents-2',
            'cbc':'urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2'}
        embedded=root.find('.//ds:X509Certificate',ns).text
        assert base64.b64decode(embedded)==cert.public_bytes(serialization.Encoding.DER)
        signature=base64.b64decode(root.find('.//ds:SignatureValue',ns).text)
        cert.public_key().verify(signature,base64.b64decode(payload['invoiceHash']),ec.ECDSA(hashes.SHA256()))
        assert sign_invoice._onboarding_invoice_hash(xml.decode())[1]==payload['invoiceHash']
        observed=inspect_local_integrity(xml)
        assert observed.invoice_digest_matches and observed.signature_profile==REHASHED
        # No current credential getter may supply this separately bound sample.
        assert cert.fingerprint(hashes.SHA256()).hex()==value.compliance_certificate_sha256
        encoded=root.xpath("./cac:AdditionalDocumentReference[cbc:ID='QR']/cac:Attachment/cbc:EmbeddedDocumentBinaryObject",namespaces=ns)[0].text
        qr=base64.b64decode(encoded);tags={};offset=0
        while offset<len(qr):
            tag,length=qr[offset:offset+2];tags[tag]=qr[offset+2:offset+2+length];offset+=length+2
        assert tags[8]==cert.public_key().public_bytes(serialization.Encoding.DER,serialization.PublicFormat.SubjectPublicKeyInfo)
        if header['step'].startswith('SIMPLIFIED'):assert tags[9]==cert.signature
        else:assert 9 not in tags
        return NativeResponse(200,'SYNTHETIC-CHECK',json.dumps(check_response(step=header['step'])).encode())
    sender=Mock(side_effect=invoke);monkeypatch.setattr(operations,'invoke_renewal_followup',sender)
    t.sent=sent;t.sender=sender
    t.run_checks=lambda:operations.run_renewal_checks(t.pending.record_id,runtime=t.runtime,translate=str)
    t.run_final=lambda:operations.request_renewal_final(t.pending.record_id,runtime=t.runtime,translate=str)
    return t


@pytest.mark.parametrize('target',['company','device'],indirect=True)
@pytest.mark.parametrize('functionality',['1000','0100','1100'])
def test_signed_checks_and_final_use_pending_credentials_and_preserve_active_material(coordinated,functionality):
    t=coordinated;old=chain(t);result=t.run_checks();count=6 if functionality=='1100' else 3
    assert result['passed']==count and result['failed']==0 and len(t.sent)==count
    assert t.run_checks()['passed']==count and len(t.sent)==count
    final=t.run_final();assert final['state']=='RENEWAL_FINAL_READY' and not final['candidate_active']
    assert len(t.sent)==count+1 and t.run_final()['reused'] and len(t.sent)==count+1
    saved=t.runtime.get_doc(t.selected.doctype,t.selected.name)
    assert all(saved.get(key)==value for key,value in t.old_values.items()) and chain(t)==old
    t.b.request.assert_not_called()


def test_pending_signing_never_reads_the_current_signing_key_certificate_or_public_key(coordinated,monkeypatch):
    t=coordinated
    for name in ('get_signing_key','get_signing_certificate','get_certificate_public_key'):
        monkeypatch.setattr(sign_invoice_first,name,Mock(side_effect=AssertionError('Current credentials must not be used')))
    assert t.run_checks()['passed']==6 and len(t.sent)==6


def test_unknown_delivery_is_not_resigned_or_sent_again_on_an_explicit_later_run(coordinated,monkeypatch):
    t=coordinated;sender=operations.invoke_renewal_followup
    monkeypatch.setattr(operations,'invoke_renewal_followup',Mock(side_effect=NativeTransportError('synthetic_timeout',invoked=True)))
    with pytest.raises(NativeRenewalError):t.run_checks()
    monkeypatch.setattr(operations,'invoke_renewal_followup',sender)
    result=t.run_checks();assert result['passed']==5 and result['failed']==1 and len(t.sent)==5
    assert t.run_checks()['failed']==1 and len(t.sent)==5
    with pytest.raises(NativeRenewalError):t.run_final()
    assert len(t.sent)==5 and t.renewals()[0]['final_attempt'] is None


def test_source_change_after_reservation_is_refused_before_http(coordinated,monkeypatch):
    t=coordinated;preflight=operations._preflight
    def changed(value,*,runtime):
        runtime.has_permission=lambda dt,op,*,doc,user,raise_exception=True:dt!='ZATCA EGS Unit'
        return preflight(value,runtime=runtime)
    monkeypatch.setattr(operations,'_preflight',changed)
    with pytest.raises(NativeRenewalError):t.run_checks()
    assert not t.sent and t.sender.call_count==0


def test_missing_address_permission_prevents_sample_storage_and_http(coordinated):
    t=coordinated;t.runtime.has_permission=lambda dt,op,*,doc,user,raise_exception=True:dt!='Address'
    with pytest.raises(NativeRenewalError):t.run_checks()
    assert not t.sent and t.sender.call_count==0
    assert t.database.sql('SELECT COUNT(*) AS n FROM `tabZATCA Onboarding Attempt` WHERE chain=%s AND endpoint=%s',
        (t.pending.record_id,'compliance/invoices'),as_dict=True)[0]['n']==0
