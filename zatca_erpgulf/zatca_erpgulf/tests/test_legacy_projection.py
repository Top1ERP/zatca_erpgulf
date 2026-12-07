"""Public local-reconciliation input and localized failure boundary."""

import inspect
from types import SimpleNamespace
from unittest.mock import Mock
from uuid import uuid4

import pytest

from zatca_erpgulf.zatca_erpgulf import legacy_projection as service


@pytest.mark.parametrize('position',range(3))
@pytest.mark.parametrize('value',[None,'../ROW',True])
def test_invalid_saved_identifiers_are_rejected_before_a_transaction(position,value,monkeypatch):
    owner=Mock(side_effect=AssertionError('No transaction'))
    monkeypatch.setattr(service,'owned_worker_transaction',owner)
    arguments=[str(uuid4()) for _ in range(3)];arguments[position]=value
    with pytest.raises(Exception):service.reconcile_legacy_acceptance(*arguments,runtime=object())
    owner.assert_not_called()


@pytest.mark.parametrize('log_fails',[False,True])
def test_rpc_aggregates_translated_display_and_static_english_diagnostics(monkeypatch,log_fails):
    runtime=SimpleNamespace(flags={},log_error=Mock(side_effect=RuntimeError('PRIVATE LOG') if log_fails else None))
    monkeypatch.setattr(service,'frappe',runtime);monkeypatch.setattr(service,'_',lambda value:'AR:'+value)
    def failed(*args,**options):
        assert runtime.flags['mute_messages'] is True
        raise RuntimeError('PRIVATE SQL XML RESPONSE')
    monkeypatch.setattr(service,'reconcile_legacy_acceptance',failed)
    with pytest.raises(service.LegacyProjectionError) as caught:
        inspect.unwrap(service.reconcile_saved_legacy_acceptance)('ID','ATTEMPT','FENCE')
    assert str(caught.value)=='AR:'+service.REVIEW and caught.value.__context__ is None
    assert runtime.flags=={} and 'PRIVATE' not in repr(runtime.log_error.call_args)


def test_rpc_success_translates_only_the_summary_without_translating_state(monkeypatch):
    runtime=SimpleNamespace(flags={})
    monkeypatch.setattr(service,'frappe',runtime);monkeypatch.setattr(service,'_',lambda value:'AR:'+value)
    monkeypatch.setattr(service,'reconcile_legacy_acceptance',lambda *args,**options:
        dict(record_id='ID',attempt_id='ATTEMPT',status='REPORTED',accepted=True,updated=False))
    result=inspect.unwrap(service.reconcile_saved_legacy_acceptance)('ID','ATTEMPT','FENCE')
    assert result['status']=='REPORTED' and result['message']=='AR:'+service.SAVED and runtime.flags=={}
