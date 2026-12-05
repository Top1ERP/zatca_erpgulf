"""Authenticated routing Company, not a caller-supplied same-VAT substitution."""

from types import SimpleNamespace
from unittest.mock import Mock
from uuid import uuid4

import pytest

from zatca_erpgulf.zatca_erpgulf.epoch_company import load_epoch_company
from zatca_erpgulf.zatca_erpgulf.dispatch_record_codec import DispatchRecordCipher, DispatchRecordError
from zatca_erpgulf.zatca_erpgulf.dispatch_store import DispatchStoreError
from zatca_erpgulf.zatca_erpgulf.credential_material import CredentialConfigurationError, owner_kind_for_binding
from zatca_erpgulf.zatca_erpgulf.chain_registration import ChainRegistrationError
from zatca_erpgulf.zatca_erpgulf.egs_unit_store import BODY as INITIAL_BODY, validate_unit_header
from zatca_erpgulf.zatca_erpgulf.legacy_unit_store import BODY as LEGACY_BODY, validate_legacy_unit_header
from zatca_erpgulf.zatca_erpgulf.native_dispatch import owner_key
from zatca_erpgulf.zatca_erpgulf.tests.test_egs_unit_store import header as initial_header
from zatca_erpgulf.zatca_erpgulf.tests.test_legacy_unit_store import header as legacy_header
from zatca_erpgulf.zatca_erpgulf.tests.test_credential_selection import Document


def setup(origin='initial',epoch=1):
    header=initial_header() if origin=='initial' else legacy_header()
    header['owner_key']=owner_key(header['owner_doctype'],header['owner_name'],header['environment'])
    if origin=='legacy':header['company']='SOURCE'
    encoded=(validate_unit_header if origin=='initial' else validate_legacy_unit_header)(header)
    cipher=DispatchRecordCipher(b'T'*32,site='fictional.invalid',storage_namespace=str(uuid4()))
    domain,body=('egs-unit',INITIAL_BODY) if origin=='initial' else ('egs-legacy-unit',LEGACY_BODY)
    chain_id=header['record_id'] if epoch==1 else str(uuid4())
    row={key:header[key] for key in ('owner_key','owner_doctype','owner_name','environment','seller_tax_id',
        'identity_key','initial_chain','initial_epoch_key')}
    row.update({('unit_'+key):header[key] for key in ('owner_key','owner_doctype','owner_name','environment')})
    row.update(native_unit_id=header['record_id'],unit_id=header['record_id'],unit_name=header['record_id'],
        active_epoch_id=chain_id,epoch_number=epoch,unit_version=epoch,header=encoded.decode(),
        ciphertext=cipher.seal(header['record_id'],domain,encoded,body))
    target=Document(doctype='Company',name=header['owner_name'],tax_id='TEST-VAT')
    company=target if origin=='initial' else Document(doctype='Company',name='SOURCE',tax_id='TEST-VAT')
    documents={('Company',target.name):target,('Company',company.name):company,
        ('ZATCA Issuing Chain',chain_id):Document(doctype='ZATCA Issuing Chain',name=chain_id),
        ('ZATCA EGS Unit',header['record_id']):Document(doctype='ZATCA EGS Unit',name=header['record_id'])}
    events=[]
    runtime=SimpleNamespace(session=SimpleNamespace(user='test-manager'),
        get_doc=lambda dt,name,**kwargs:documents[dt,name])
    def permission(dt,op,*,doc,user,raise_exception=True):
        events.append(('acl',dt,doc.name));return True
    runtime.has_permission=permission
    opening=cipher.open
    def opened(*args):events.append(('open',));return opening(*args)
    owner=SimpleNamespace(actor='test-manager',database=SimpleNamespace(sql=lambda *args,**kwargs:[row]),
        require_owner=lambda:None,cipher=SimpleNamespace(open=Mock(side_effect=opened)))
    return SimpleNamespace(header=header,row=row,target=target,company=company,runtime=runtime,owner=owner,
        events=events,chain_id=chain_id)


@pytest.mark.parametrize('origin',['initial','legacy'])
@pytest.mark.parametrize('epoch',[1,3])
def test_current_unit_supplies_the_same_company_across_certificate_epochs(origin,epoch):
    t=setup(origin,epoch)
    company,kind,environment=load_epoch_company(t.chain_id,t.target,runtime=t.runtime,owner=t.owner)
    assert company is t.company and kind==('company' if origin=='initial' else 'linked_company')
    assert environment=='Production' and t.events[-1]==('open',)
    assert ('acl','ZATCA EGS Unit',t.header['record_id']) in t.events
    assert ('acl','Company',t.company.name) in t.events


@pytest.mark.parametrize('fault',['unit-id','unit-selector','epoch','index-owner','index-environment','identity',
    'company-tax','owner-tax','cipher','header'])
def test_index_current_taxpayer_and_cipher_drift_never_select_another_company(fault):
    t=setup('legacy')
    if fault=='unit-id':t.row['unit_name']=str(uuid4())
    elif fault=='unit-selector':t.row['active_epoch_id']=str(uuid4())
    elif fault=='epoch':t.row['epoch_number']=1.0
    elif fault=='index-owner':t.row['unit_owner_name']='OTHER'
    elif fault=='index-environment':t.row['unit_environment']='Sandbox'
    elif fault=='identity':t.row['identity_key']='f'*64
    elif fault=='company-tax':t.company.tax_id='OTHER'
    elif fault=='owner-tax':t.target.tax_id='OTHER'
    elif fault=='cipher':t.row['ciphertext']='PRIVATE'
    else:t.row['header']='{}'
    with pytest.raises((DispatchStoreError,DispatchRecordError,CredentialConfigurationError)) as caught:
        load_epoch_company(t.chain_id,t.target,runtime=t.runtime,owner=t.owner)
    assert 'PRIVATE' not in str(caught.value)


@pytest.mark.parametrize('denied',['ZATCA Issuing Chain','ZATCA EGS Unit','Company'])
def test_resource_read_denial_precedes_unit_custody_opening(denied):
    t=setup('legacy')
    t.runtime.has_permission=lambda dt,op,*,doc,user,raise_exception=True:dt!=denied
    with pytest.raises(ChainRegistrationError):load_epoch_company(t.chain_id,t.target,runtime=t.runtime,owner=t.owner)
    t.owner.cipher.open.assert_not_called()


@pytest.mark.parametrize('doctype,name,company,kind',[('Company','A','A','company'),
    ('Company','B','A','linked_company'),('ZATCA Multiple Setting','D','A','multiple_setting')])
def test_retained_identity_classification_keeps_shared_company_and_device_distinct(doctype,name,company,kind):
    assert owner_kind_for_binding(company,doctype,name)==kind
