"""Actual generated financial XML through eight retained-file consumers.

Canonical builders/custody and private SQL/files are real. Framework/CA inputs
and responses are synthetic; network/site initialization remain denied.
"""

import os
import json
from unittest.mock import Mock

import pytest

from zatca_erpgulf.zatca_erpgulf import native_dispatch
from zatca_erpgulf.zatca_erpgulf import native_transport
from zatca_erpgulf.zatca_erpgulf.native_transport import NativeResponse
from zatca_erpgulf.zatca_erpgulf.tests.test_canonical_runtime_mariadb import (
    canonical, case, boundary, materials, connections, isolated_server, tables,
)
from zatca_erpgulf.zatca_erpgulf.tests.test_legacy_submission_context import ADAPTERS
from zatca_erpgulf.zatca_erpgulf.tests.test_native_existing_xml_mariadb import attach_original


pytestmark=pytest.mark.skipif(os.environ.get('ZATCA_RUN_ISOLATED_MARIADB')!='1',reason='Owned Unix SQL only')
ENTRIES=tuple((n,route,kind) for n,(_module,_api,_wrapper,source,requires,_timeout) in enumerate(ADAPTERS)
    for route in ((0,) if source=='sales' else (1,)) for kind in ('company','device','linked')
    if not (requires and kind=='company'))


def attached(c,tmp_path,monkeypatch,*,prepared=True):
    desired=c.company.custom_send_invoice_to_zatca
    with c.connection.cursor() as cursor:
        cursor.execute('UPDATE `tabCompany` SET custom_send_invoice_to_zatca=%s WHERE name=%s',('Batches',c.company.name))
    c.connection.commit()
    source,view,path,file_id=attach_original(c,tmp_path,monkeypatch,prepared=prepared)
    with c.connection.cursor() as cursor:
        cursor.execute('UPDATE `tabCompany` SET custom_send_invoice_to_zatca=%s WHERE name=%s',(desired,c.company.name))
    c.connection.commit()
    c.no_metadata=Mock(side_effect=AssertionError('Retained XML consumer cannot regenerate'))
    c.no_signing=Mock(side_effect=AssertionError('Retained XML consumer cannot sign again'))
    monkeypatch.setattr(c.module,'prepare_invoice_generation',c.no_metadata)
    monkeypatch.setattr(c.module,'sign_invoice_xml',c.no_signing)
    return source,view,path,file_id


def consume(c,entry,source,view,path,wrapper):
    module,api,wrapper_name,*_rest=ADAPTERS[entry]
    current=c.runtime.get_doc(source.doctype,source.name)
    if wrapper:return getattr(module,wrapper_name)(current,'/private/files/original.xml',source.name)
    return getattr(module,api)(view.invoice_uuid,view.invoice_hash,str(path),source.name,current)


@pytest.mark.parametrize(('case','canonical','entry'),[
    ((route,kind,mode,True),(financial,currency,16),n) for n,route,kind in ENTRIES
    for mode in ('Live','Batches') for financial in ('invoice-template-15','item-template-mixed-rates')
    for currency in ('SAR','USD')],indirect=['case','canonical'])
@pytest.mark.parametrize('wrapper',[False,True])
def test_real_canonical_original_is_reused_by_every_existing_xml_entry(canonical,tmp_path,monkeypatch,entry,wrapper):
    c=canonical;desired=c.company.custom_send_invoice_to_zatca
    source,view,path,file_id=attached(c,tmp_path,monkeypatch)
    assert view.state=='PREPARED' and not c.requests and c.head()=='1' and not c.built
    count=c.database.sql('SELECT COUNT(*) AS n FROM `tabFile` WHERE attached_to_doctype=%s AND attached_to_name=%s',
        (source.doctype,source.name),as_dict=True)[0]['n']
    result=consume(c,entry,source,view,path,wrapper)
    assert result['accepted'] is (desired=='Live') and result['issuance_id']==view.issuance_id
    assert len(c.requests)==int(desired=='Live') and c.head()=='1'
    if desired=='Live':
        assert c.requests[0][2]==view.original_xml
        c.selected.custom_private_key='INVALID CURRENT KEY';c.selected.custom_zatca_native_chain=None
        c.runtime.conf['zatca_native_dispatch']=0
        assert consume(c,entry,source,view,path,wrapper)['accepted'] and len(c.requests)==1
    else:
        again=consume(c,entry,source,view,path,wrapper)
        assert again['status']=='PREPARED' and not again['accepted'] and not c.requests
    assert path.read_bytes()==view.original_xml
    assert native_dispatch.read_retained_invoice(source.doctype,source.name,runtime=c.runtime).original_xml==view.original_xml
    assert c.database.sql('SELECT COUNT(*) AS n FROM `tabFile` WHERE attached_to_doctype=%s AND attached_to_name=%s',
        (source.doctype,source.name),as_dict=True)[0]['n']==count==1
    c.no_metadata.assert_not_called();c.no_signing.assert_not_called();c.b.request.assert_not_called()
    c.source.save.assert_not_called();c.source.db_set.assert_not_called()


@pytest.mark.parametrize(('case','entry'),[((route,kind,'Live',True),n) for n,route,kind in ENTRIES],indirect=['case'])
@pytest.mark.parametrize('fault',['bytes','file-read','wrong-source'])
def test_untrusted_file_cannot_send_the_real_prepared_canonical_original(canonical,tmp_path,monkeypatch,entry,fault):
    c=canonical;source,view,path,file_id=attached(c,tmp_path,monkeypatch)
    if fault=='bytes':path.write_bytes(view.original_xml+b' ')
    elif fault=='file-read':
        c.runtime.has_permission=lambda dt,operation,*,doc,user,raise_exception=True:dt!='File'
    else:
        c.database.sql('UPDATE `tabFile` SET attached_to_name=%s WHERE name=%s',('ANOTHER-SOURCE',file_id));c.database.commit()
    with pytest.raises(Exception):consume(c,entry,source,view,path,False)
    assert not c.requests and c.head()=='1'
    current=native_dispatch.read_retained_invoice(source.doctype,source.name,runtime=c.runtime)
    assert current.state=='PREPARED' and current.original_xml==view.original_xml
    c.no_metadata.assert_not_called();c.no_signing.assert_not_called()
    c.source.save.assert_not_called();c.source.db_set.assert_not_called()


@pytest.mark.parametrize(('case','canonical','entry'),[
    ((route,kind,'Live',False),('invoice-template-15',currency,16),n) for n,route,kind in ENTRIES
    for currency in ('SAR','USD')],indirect=['case','canonical'])
@pytest.mark.parametrize('wrapper',[False,True])
def test_real_cleared_standard_original_is_cached_without_reporting_it_again(canonical,tmp_path,monkeypatch,entry,wrapper):
    c=canonical;source,view,path,_file_id=attached(c,tmp_path,monkeypatch,prepared=False)
    assert view.accepted and view.state=='CLEARED' and len(c.requests)==1
    c.runtime.conf['zatca_native_dispatch']=0;c.selected.custom_private_key='INVALID CURRENT KEY'
    c.selected.custom_zatca_native_chain=None
    result=consume(c,entry,source,view,path,wrapper)
    assert result['accepted'] and result['reused'] and result['issuance_id']==view.issuance_id
    assert len(c.requests)==1 and c.requests[0][0].endswith('/clearance/single') and c.head()=='1'
    assert path.read_bytes()==view.original_xml
    c.no_metadata.assert_not_called();c.no_signing.assert_not_called()
    c.source.save.assert_not_called();c.source.db_set.assert_not_called()


@pytest.mark.parametrize(('case','entry'),[((route,kind,'Live',True),n) for n,route,kind in ENTRIES],indirect=['case'])
@pytest.mark.parametrize(('status','state','result_status'),[(401,'OUTCOME_UNKNOWN','REVIEW'),(400,'REJECTED','ERROR')])
def test_real_file_consumer_never_blindly_retries_a_failed_retained_original(canonical,tmp_path,monkeypatch,entry,status,state,result_status):
    c=canonical;source,view,path,_file_id=attached(c,tmp_path,monkeypatch)
    exchange=native_transport._exchange
    def failed(*args,**options):
        exchange(*args,**options)
        body=json.dumps(dict(reportingStatus='NOT_REPORTED',validationResults=dict(status='ERROR',infoMessages=[],
            warningMessages=[],errorMessages=[dict(type='ERROR',status='ERROR',code='TEST',message='Synthetic rejection')]))).encode()
        return NativeResponse(status,'SYNTHETIC',body if status==400 else b'Synthetic unauthorized response')
    monkeypatch.setattr(native_transport,'_exchange',failed)
    assert consume(c,entry,source,view,path,False)['status']==result_status
    current=native_dispatch.read_retained_invoice(source.doctype,source.name,runtime=c.runtime)
    assert current.state==state and current.original_xml==view.original_xml
    assert consume(c,entry,source,view,path,False)['status']==result_status
    assert len(c.requests)==1 and c.head()=='1' and path.read_bytes()==view.original_xml
    c.no_metadata.assert_not_called();c.no_signing.assert_not_called()
    c.source.save.assert_not_called();c.source.db_set.assert_not_called()
