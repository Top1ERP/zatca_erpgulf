"""Retained source references are local holds, never receipt capabilities."""

import json
import inspect
from datetime import datetime
from pathlib import Path
from unittest.mock import Mock
from types import SimpleNamespace
from uuid import uuid4

import pytest

from zatca_erpgulf.zatca_erpgulf import legacy_source_retention as retention
from zatca_erpgulf.zatca_erpgulf import legacy_source_reference_restore as restore
from zatca_erpgulf.zatca_erpgulf.native_invoice_lifecycle import NativeInvoiceLifecycleError
from zatca_erpgulf.zatca_erpgulf.dispatch_store import DispatchStoreError
from zatca_erpgulf.zatca_erpgulf.service_owned_record import ServiceOwnedIssuanceRecord
from zatca_erpgulf.zatca_erpgulf.doctype.zatca_legacy_source_reference.zatca_legacy_source_reference import ZATCALegacySourceReference


@pytest.mark.parametrize('sources', [(), [('Sales Invoice', 'A')], (('Customer', 'A'),),
    (('Sales Invoice', 'A'), ('Sales Invoice', 'A'))])
def test_invalid_or_duplicate_source_set_never_reaches_storage(sources):
    query = Mock()
    with pytest.raises((DispatchStoreError, ValueError)):
        retention.stage_references(query, capture_id=str(uuid4()), review_id=str(uuid4()),
            kind='PAGE', sources=sources, actor='TEST', occurred=datetime(2026, 12, 5))
    query.assert_not_called()


def test_references_have_only_service_owned_read_permissions_and_exact_lookup_indexes():
    assert issubclass(ZATCALegacySourceReference, ServiceOwnedIssuanceRecord)
    path = Path(__file__).resolve().parents[1] / 'doctype' / 'zatca_legacy_source_reference' / 'zatca_legacy_source_reference.json'
    body = json.loads(path.read_text())
    assert body['permissions'] == [{'role': 'System Manager', 'read': 1}]
    assert not body['allow_import'] and not body['allow_rename']
    fields = {field['fieldname']: field for field in body['fields']}
    assert all(field['fieldtype'] == 'Data' for field in fields.values())
    assert fields['reference_key']['unique']
    for field in ('source_name', 'capture_id'):
        assert fields[field]['search_index']
    # No ERP Link can silently retarget these immutable historic identities.
    assert not any(field['fieldtype'] in ('Link', 'Dynamic Link') for field in fields.values())


@pytest.mark.parametrize('parent', ['zatca_issuing_chain', 'zatca_legacy_history_page'])
def test_pre_upgrade_coverage_is_not_defaulted_to_a_fictional_complete_count(parent):
    path = Path(__file__).resolve().parents[1] / 'doctype' / parent / (parent + '.json')
    field = next(field for field in json.loads(path.read_text())['fields']
        if field['fieldname'] == 'legacy_source_reference_count')
    assert field['read_only'] and field['hidden'] and field['no_copy']
    assert not field.get('default')


@pytest.mark.parametrize('log_fails', [False, True])
def test_restore_public_failure_aggregates_and_translates_without_private_context(monkeypatch, log_fails):
    runtime = SimpleNamespace(flags={'parent': True}, log_error=Mock(side_effect=RuntimeError('PRIVATE LOG') if log_fails else None))
    monkeypatch.setattr(restore, 'frappe', runtime)
    monkeypatch.setattr(restore, '_', lambda message: 'AR:' + message)
    service = Mock(side_effect=RuntimeError('PRIVATE SQL XML PASSWORD'))
    monkeypatch.setattr(restore, 'restore_captured_references', service)
    with pytest.raises(NativeInvoiceLifecycleError) as caught: inspect.unwrap(restore.restore_saved_source_references)(str(uuid4()))
    assert str(caught.value) == 'AR:' + restore.REVIEW and caught.value.__context__ is None
    assert 'PRIVATE' not in repr(runtime.log_error.call_args)
    runtime.log_error.assert_called_once()
    service.assert_called_once()
    assert runtime.flags == {'parent': True}


@pytest.mark.parametrize('optional_page', [None, ''])
def test_optional_blank_form_link_selects_root_without_sending_a_null_string(monkeypatch, optional_page):
    runtime = SimpleNamespace(flags={'parent': True}, log_error=Mock())
    monkeypatch.setattr(restore, 'frappe', runtime)
    monkeypatch.setattr(restore, '_', lambda message: 'AR:' + message)
    service = Mock(return_value=dict(status='REFERENCES_VERIFIED', accepted=False))
    monkeypatch.setattr(restore, 'restore_captured_references', service)
    result = inspect.unwrap(restore.restore_saved_source_references)('REVIEW', optional_page)
    service.assert_called_once_with('REVIEW', None, runtime=runtime)
    assert result['message'] == 'AR:' + restore.RESTORED and result['accepted'] is False
    assert runtime.flags == {'parent': True}
