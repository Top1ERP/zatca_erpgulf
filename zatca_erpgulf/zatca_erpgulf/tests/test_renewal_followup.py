"""Renewal follow-up wire/custody shape without framework, database or HTTP."""

from uuid import uuid4

import pytest

from zatca_erpgulf.zatca_erpgulf.renewal_followup import check_id,validate_header,utc,RenewalFollowupStore
from zatca_erpgulf.zatca_erpgulf.dispatch_record_codec import DispatchRecordError
from zatca_erpgulf.zatca_erpgulf.dispatch_store import DispatchStoreError


def header(final=False):
    flow=str(uuid4());root=str(uuid4());step=None if final else 'STANDARD'
    return dict(record_id=str(uuid4()) if final else check_id(flow,step),chain=flow,old_chain=str(uuid4()),
        owner_key='a'*64,company='SYNTHETIC',environment='Production',endpoint='production/csids' if final else 'compliance/invoices',
        base_url_sha256='b'*64,public_key_sha256='c'*64,csr_sha256='d'*64,configuration_sha256='e'*64,
        intent_sha256='f'*64,request_sha256='1'*64,previous_attempt=root,fence_token=str(uuid4()),
        created_by='test-manager',created_at_utc='2026-11-29T04:00:00.000000',http_method='POST',
        old_certificate_sha256='2'*64,preparation_sha256='f'*64,pause_sha256='3'*64,root_attempt=root,
        root_receipt_sha256='4'*64,compliance_certificate_sha256='5'*64,step=step,checks_sha256='6'*64 if final else None)


@pytest.mark.parametrize('final',[False,True])
def test_compliance_and_final_have_distinct_fixed_header_contracts(final):
    assert validate_header(header(final))


@pytest.mark.parametrize('key,value',[('http_method','PATCH'),('root_attempt',str(uuid4())),('step','INVALID'),
    ('record_id',str(uuid4())),('checks_sha256','7'*64),('root_receipt_sha256','PRIVATE'),('endpoint','compliance')])
def test_cross_root_or_wrong_phase_headers_are_held(key,value):
    values=header();values[key]=value
    with pytest.raises((DispatchStoreError,DispatchRecordError)) as caught:validate_header(values)
    assert 'PRIVATE' not in str(caught.value)


def test_receipt_capture_preserves_a_backwards_clock_for_later_admission_review():
    store=object.__new__(RenewalFollowupStore);values=header()
    receipt=dict(http_status=200,request_id='SYNTHETIC',received_at_utc='2026-11-28T04:00:00.000000')
    result=store.expected_receipt(values,receipt,b'RAW RESPONSE')
    assert result['received_at_utc']==receipt['received_at_utc'] and result['response_sha256']
    assert utc(values['created_at_utc'])>utc(receipt['received_at_utc'])


@pytest.mark.parametrize('clock',['2026-11-29T4:00:00.000000','2026-11-29','PRIVATE',None])
def test_noncanonical_receipt_clocks_are_rejected(clock):
    with pytest.raises(DispatchStoreError):utc(clock)
