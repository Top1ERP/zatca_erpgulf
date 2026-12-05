"""An activation command shape cannot act as an approval or skip other steps."""

from types import SimpleNamespace
from unittest.mock import Mock
from uuid import uuid4

import pytest

from zatca_erpgulf.zatca_erpgulf import native_registration as registration
from zatca_erpgulf.zatca_erpgulf.chain_registration import ChainRegistrationError


@pytest.mark.parametrize('fault',['string','integer','none','no-review','cursor','supersedes','allocation',
    'unit','capture','audit','restart'])
def test_invalid_or_combined_activation_command_stops_before_transaction_or_secrets(monkeypatch,fault):
    transaction=Mock(side_effect=AssertionError('No transaction'))
    monkeypatch.setattr(registration,'owned_worker_transaction',transaction)
    options=dict(legacy_epoch_activation=True,history_review_id=str(uuid4()),history_page_after='0')
    if fault in ('string','integer','none'):options['legacy_epoch_activation']={'string':'true','integer':1,'none':None}[fault]
    elif fault=='no-review':options.update(history_review_id=None,history_page_after=None)
    elif fault=='cursor':options['history_page_after']='1'
    elif fault=='supersedes':options['supersedes_review_id']=str(uuid4())
    else:options[{'allocation':'legacy_allocation_operation','unit':'legacy_unit_mapping','capture':'history_capture',
        'audit':'history_audit','restart':'history_audit_restart'}[fault]]='pause' if fault=='allocation' else True
    with pytest.raises(ChainRegistrationError) as caught:
        registration.review_legacy_registration('Sales Invoice','SOURCE','COUNTER','FILE',runtime=SimpleNamespace(),
            translate=str,reason='Explicit local activation review.',expected_xml_sha256='a'*64,**options)
    assert caught.value.code=='registration_legacy_activation_operation' and caught.value.__context__ is None
    transaction.assert_not_called()
