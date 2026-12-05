"""Real saved renewal preparation/pause under retained Unit Company routing.

Private Unix SQL and synthetic CA/framework data only. No transport is invoked.
Legacy delivery closure is deliberately not inferred from local activation.
"""

import json
import base64
import hashlib
import os
from unittest.mock import Mock
from uuid import uuid4

import pytest
from cryptography import x509
from cryptography.x509.oid import NameOID

from zatca_erpgulf.zatca_erpgulf import native_renewal as renewal, renewal_pause, renewal_request
from zatca_erpgulf.zatca_erpgulf.api_routing import resolve_api_route
from zatca_erpgulf.zatca_erpgulf.renewal_custody import RenewalStore, OLD_FIELDS
from zatca_erpgulf.zatca_erpgulf.worker_transaction import owned_worker_transaction
from zatca_erpgulf.zatca_erpgulf.tests.test_legacy_epoch_proof_mariadb import (
    continuity,boundary,materials,connections,isolated_server,tables,
)
from zatca_erpgulf.zatca_erpgulf.tests.test_native_onboarding_mariadb import CONFIG


pytestmark=pytest.mark.skipif(os.environ.get('ZATCA_RUN_ISOLATED_MARIADB')!='1',reason='Owned Unix SQL only')
REASON='Local pending renewal with the authenticated Unit Company.'


def configure(t):
    current=t.runtime.get_doc(t.selected.doctype,t.selected.name)
    certificate=x509.load_der_x509_certificate(base64.b64decode(current.custom_certificate,validate=True))
    names=certificate.extensions.get_extension_for_class(x509.SubjectAlternativeName).value.get_values_for_type(x509.DirectoryName)
    serial=next(attribute.value for name in names for attribute in name.get_attributes_for_oid(NameOID.SURNAME))
    configuration=CONFIG.replace('1-TEST|2-TEST|3-SYNTHETIC',serial)
    t.change(t.selected,'custom_csr_config',configuration)
    return configuration


def chain(t):
    return t.database.sql('SELECT * FROM `tabZATCA Issuing Chain` WHERE name=%s',(t.review_id,),as_dict=True)[0]


def prepare(t):
    try:return renewal.prepare_renewal(t.review_id,REASON,runtime=t.runtime)
    except renewal.NativeRenewalError as error:pytest.fail(error.code,pytrace=False)


@pytest.mark.parametrize('continuity',[(kind,index,1,source,'owned')
    for kind,index in [('company',0),('device',2),('linked',1)] for source in ('sales','pos')],indirect=True)
def test_pending_preparation_and_local_pause_use_retained_source_company_without_transport(continuity):
    t=continuity;configure(t);before=chain(t)
    old={key:t.runtime.get_doc(t.selected.doctype,t.selected.name).get(key) for key in OLD_FIELDS}
    pending=prepare(t)
    with owned_worker_transaction(t.runtime) as owner:
        header,_material=RenewalStore(owner).pending(before['owner_key'])
        assert header['company']==t.b.company.name and header['owner_name']==t.selected.name
        route=resolve_api_route(vars(t.b.company),'production/csids',method='PATCH',onboarding_only=True)
        assert header['base_url_sha256']==hashlib.sha256(route.url.removesuffix('/production/csids').encode()).hexdigest()
    assert renewal.prepare_renewal(t.review_id,REASON,runtime=t.runtime).record_id==pending.record_id
    paused=renewal_pause.transition_local_pause(pending.record_id,'pause',runtime=t.runtime,translate=str)
    assert paused['drain_verified'] is False
    cancelled=renewal_pause.transition_local_pause(pending.record_id,'cancel',runtime=t.runtime,translate=str)
    assert cancelled['drain_verified'] is False and chain(t)['last_icv']==before['last_icv']
    assert chain(t)['previous_hash']==before['previous_hash']
    assert {key:t.runtime.get_doc(t.selected.doctype,t.selected.name).get(key) for key in OLD_FIELDS}==old
    t.b.request.assert_not_called()


@pytest.mark.parametrize('continuity',[('linked',1,1,'sales','owned')],indirect=True)
@pytest.mark.parametrize('change',['device-unlinked','old-invoice-removed','owner-route-differs'])
def test_company_owned_unit_lifecycle_does_not_depend_on_an_old_invoice_or_delegating_device(continuity,change):
    t=continuity;configure(t)
    if change=='device-unlinked':t.change(t.b.device,'custom__use_company_certificate__keys','0')
    elif change=='old-invoice-removed':
        with t.connection.cursor() as cursor:cursor.execute('DELETE FROM `tabSales Invoice` WHERE name=%s',(t.source.name,))
        t.connection.commit()
    else:
        t.change(t.b.linked,'custom_select','Sandbox')
        t.b.linked.custom_production_url='https://owner.invalid/core/'
    pending=prepare(t)
    row=t.database.sql('SELECT preparation_header FROM `tabZATCA CSID Renewal` WHERE name=%s',(pending.record_id,),as_dict=True)[0]
    assert json.loads(row['preparation_header'])['company']==t.b.company.name
    t.b.request.assert_not_called()


@pytest.mark.parametrize('continuity',[('device',2,1,'sales','owned')],indirect=True)
def test_device_link_change_cannot_replace_the_unit_source_company_with_another_same_vat_company(continuity):
    t=continuity;configure(t);t.change(t.b.device,'custom_linked_doctype',t.b.linked.name)
    pending=prepare(t)
    row=t.database.sql('SELECT preparation_header FROM `tabZATCA CSID Renewal` WHERE name=%s',(pending.record_id,),as_dict=True)[0]
    assert json.loads(row['preparation_header'])['company']==t.b.company.name


@pytest.mark.parametrize('continuity',[('linked',1,1,'sales','owned')],indirect=True)
@pytest.mark.parametrize('fault',['source-read','owner-write','unit-read','chain-read','unit-cipher','unit-company',
    'unit-selector','unit-missing','source-environment','source-tax','owner-tax','activation-cipher'])
def test_current_unit_company_or_permission_drift_never_stages_a_key_or_falls_back_to_owner_settings(continuity,monkeypatch,fault):
    t=continuity;configure(t)
    generate=Mock(side_effect=AssertionError('No new key'))
    monkeypatch.setattr(renewal.ec,'generate_private_key',generate)
    if fault.endswith('-read') or fault=='owner-write':
        def permission(dt,op,*,doc,user,raise_exception=True):
            return not ((fault=='source-read' and dt=='Company' and doc.name==t.b.company.name and op=='read')
                or (fault=='owner-write' and dt==t.selected.doctype and doc.name==t.selected.name and op=='write')
                or (fault=='unit-read' and dt=='ZATCA EGS Unit' and op=='read')
                or (fault=='chain-read' and dt=='ZATCA Issuing Chain' and op=='read'))
        t.runtime.has_permission=permission
    elif fault=='source-environment':t.change(t.b.company,'custom_select','Sandbox')
    elif fault=='source-tax':t.b.company.tax_id='OTHER'
    elif fault=='owner-tax':t.b.linked.tax_id='OTHER'
    else:
        with t.connection.cursor() as cursor:
            if fault=='unit-cipher':
                cursor.execute('UPDATE `tabZATCA EGS Unit` SET identity_ciphertext=%s WHERE name=%s',('PRIVATE',t.review_id))
            elif fault=='unit-company':
                header=json.loads(t.database.sql('SELECT identity_header FROM `tabZATCA EGS Unit` WHERE name=%s',
                    (t.review_id,),as_dict=True)[0]['identity_header'])
                from zatca_erpgulf.zatca_erpgulf.dispatch_record_codec import encode_record_header
                header['company']=t.b.linked.name
                cursor.execute('UPDATE `tabZATCA EGS Unit` SET identity_header=%s WHERE name=%s',
                    (encode_record_header(header).decode(),t.review_id))
            elif fault=='unit-selector':
                cursor.execute('UPDATE `tabZATCA EGS Unit` SET active_epoch_id=%s WHERE name=%s',(str(uuid4()),t.review_id))
            elif fault=='unit-missing':
                cursor.execute('UPDATE `tabZATCA Issuing Chain` SET native_unit_id=NULL WHERE name=%s',(t.review_id,))
            else:
                cursor.execute('UPDATE `tabZATCA Issuing Chain` SET activation_ciphertext=%s WHERE name=%s',('PRIVATE',t.review_id))
        t.connection.commit()
    before=chain(t);commits=t.database.commits
    with pytest.raises(renewal.NativeRenewalError) as caught:renewal.prepare_renewal(t.review_id,REASON,runtime=t.runtime)
    assert 'PRIVATE' not in str(caught.value) and caught.value.__context__ is None and not caught.value.commit_uncertain
    generate.assert_not_called()
    assert chain(t)==before and t.database.commits==commits
    assert not t.database.sql('SELECT name FROM `tabZATCA CSID Renewal` WHERE old_chain=%s',(t.review_id,),as_dict=True)
    t.b.request.assert_not_called()


@pytest.mark.parametrize('continuity',[('device',2,1,'sales','owned')],indirect=True)
def test_switching_a_device_to_company_credentials_requires_review_of_its_old_unit(continuity,monkeypatch):
    t=continuity;configure(t);t.change(t.b.device,'custom__use_company_certificate__keys','1')
    generate=Mock(side_effect=AssertionError('No new key'));monkeypatch.setattr(renewal.ec,'generate_private_key',generate)
    with pytest.raises(renewal.NativeRenewalError) as caught:renewal.prepare_renewal(t.review_id,REASON,runtime=t.runtime)
    assert caught.value.code=='epoch_company_owner_changed';generate.assert_not_called()


@pytest.mark.parametrize('continuity',[('linked',1,1,'sales','owned')],indirect=True)
def test_source_company_change_during_key_generation_rolls_back_without_partial_preparation(continuity,monkeypatch):
    t=continuity;configure(t);generate=renewal.ec.generate_private_key;before=chain(t);commits=t.database.commits
    def changed(*args,**kwargs):
        t.b.company.custom_production_url='https://changed.invalid/core/'
        return generate(*args,**kwargs)
    monkeypatch.setattr(renewal.ec,'generate_private_key',changed)
    with pytest.raises(renewal.NativeRenewalError) as caught:renewal.prepare_renewal(t.review_id,REASON,runtime=t.runtime)
    assert caught.value.code=='native_renewal_source_changed' and chain(t)==before and t.database.commits==commits
    assert not t.database.sql('SELECT name FROM `tabZATCA CSID Renewal` WHERE old_chain=%s',(t.review_id,),as_dict=True)


@pytest.mark.parametrize('continuity',[('linked',1,1,'sales','owned')],indirect=True)
def test_routing_fix_does_not_remove_the_legacy_delivery_hold_or_authorize_root_transport(continuity,monkeypatch):
    t=continuity;configure(t);pending=prepare(t)
    with t.connection.cursor() as cursor:
        cursor.execute('ALTER TABLE `tabCompany` ADD COLUMN IF NOT EXISTS custom_otp VARCHAR(140)')
        cursor.execute('UPDATE `tabCompany` SET custom_otp=%s WHERE name=%s',('123456',t.selected.name))
    t.connection.commit()
    renewal_pause.transition_local_pause(pending.record_id,'pause',runtime=t.runtime,translate=str)
    invoke=Mock(side_effect=AssertionError('No transport'));monkeypatch.setattr(renewal_request,'invoke_renewal_request',invoke)
    with pytest.raises(renewal.NativeRenewalError) as caught:
        renewal_request.request_native_renewal(pending.record_id,runtime=t.runtime,translate=str)
    assert caught.value.code=='renewal_activation_legacy_history'
    invoke.assert_not_called();t.b.request.assert_not_called()
    assert not t.database.sql('SELECT name FROM `tabZATCA Onboarding Attempt` WHERE chain=%s',(pending.record_id,),as_dict=True)


@pytest.mark.parametrize('continuity',[('linked',1,1,'sales','owned')],indirect=True)
def test_local_pause_also_authenticates_the_current_activation_before_opening_pending_material(continuity):
    t=continuity;configure(t);pending=prepare(t)
    with t.connection.cursor() as cursor:
        cursor.execute('UPDATE `tabZATCA Issuing Chain` SET activation_ciphertext=%s WHERE name=%s',('PRIVATE',t.review_id))
    t.connection.commit();before=chain(t);commits=t.database.commits
    with pytest.raises(renewal.NativeRenewalError) as caught:
        renewal_pause.transition_local_pause(pending.record_id,'pause',runtime=t.runtime,translate=str)
    assert caught.value.code in ('dispatch_ciphertext_encoding','dispatch_ciphertext_size','dispatch_record_integrity')
    assert chain(t)==before and t.database.commits==commits
    row=t.database.sql('SELECT state,pause_header FROM `tabZATCA CSID Renewal` WHERE name=%s',
        (pending.record_id,),as_dict=True)[0]
    assert row['state']=='CSR_READY' and row['pause_header'] is None
