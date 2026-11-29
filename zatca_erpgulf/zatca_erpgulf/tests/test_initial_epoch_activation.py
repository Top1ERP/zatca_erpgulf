"""First activation proof and display boundaries; no installed site or HTTP."""

import csv
import inspect
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock
from uuid import uuid4

import pytest

from zatca_erpgulf.zatca_erpgulf import initial_epoch_activation as activation
from zatca_erpgulf.zatca_erpgulf.epoch_activation import validate_activation
from zatca_erpgulf.zatca_erpgulf.dispatch_record_codec import DispatchRecordError
from zatca_erpgulf.zatca_erpgulf.dispatch_store import DispatchStoreError
from zatca_erpgulf.zatca_erpgulf.invoice_xml_core import INITIAL_PREVIOUS_HASH


@pytest.mark.parametrize('field,value',[('seed_icv','1'),('seed_pih','OLD-HASH'),('epoch_number',True),
    ('unit_version',2),('chain_version',0),('activated_by','Guest'),('activated_at_utc','2026-11-29')])
def test_initial_proof_cannot_be_relabelled_as_a_reset_or_later_epoch(field,value):
    identity=str(uuid4())
    header=dict(record_id=identity,unit_id=identity,unit_header_sha256='a'*64,owner_key='b'*64,
        epoch_certificate_key='c'*64,certificate_sha256='d'*64,public_key_sha256='e'*64,
        epoch_number=1,unit_version=1,chain_version=1,seed_icv='0',seed_pih=INITIAL_PREVIOUS_HASH,
        activated_by='test-manager',activated_at_utc='2026-11-29T00:00:00.000000',reason_sha256='f'*64)
    assert validate_activation(header)
    header[field]=value
    with pytest.raises((DispatchStoreError,DispatchRecordError)): validate_activation(header)


def test_one_translated_error_preserves_commit_uncertainty_and_english_diagnostics(monkeypatch):
    runtime=SimpleNamespace(flags={'parent':True},log_error=Mock())
    monkeypatch.setattr(activation,'frappe',runtime);monkeypatch.setattr(activation,'_',lambda text:'AR:'+text)
    def failed(*args,**kwargs):
        assert runtime.flags['mute_messages'] is True
        raise activation.InitialActivationError('initial_activation_commit_unknown',commit_uncertain=True)
    monkeypatch.setattr(activation,'activate_initial_epoch',failed)
    with pytest.raises(activation.InitialActivationError) as caught:
        inspect.unwrap(activation.activate_saved_initial_epoch)('SYNTHETIC','REASON')
    assert caught.value.commit_uncertain and caught.value.__context__ is None
    assert str(caught.value)=='AR:'+activation.REVIEW and runtime.flags=={'parent':True}
    assert runtime.log_error.call_args.kwargs['message']=='initial_activation_commit_unknown'


def test_initial_activation_messages_have_arabic_display_entries():
    with (Path(__file__).resolve().parents[2]/'translations'/'ar.csv').open() as stream:
        catalog={row[0]:row[1] for row in csv.reader(stream) if len(row)>=2}
    for key in (activation.REVIEW,activation.ACTIVATED,activation.REUSED,'Activate Initial CSID Epoch'):
        assert key in catalog and catalog[key]!=key
