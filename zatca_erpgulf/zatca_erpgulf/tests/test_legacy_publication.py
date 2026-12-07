"""Historical print-review profiles cannot masquerade as original generation."""

import inspect
from types import SimpleNamespace
from unittest.mock import Mock
from uuid import uuid4

import pytest

from zatca_erpgulf.zatca_erpgulf import legacy_publication as publication
from zatca_erpgulf.zatca_erpgulf import legacy_publication_store as store
from zatca_erpgulf.zatca_erpgulf.native_publication import NativePublicationError
from zatca_erpgulf.zatca_erpgulf.tests.test_credential_selection import Document


def header():
    return dict(profile=store.PROFILE, source_profile=store.SOURCE_PROFILE, record_id=str(uuid4()),
        delivery_review=str(uuid4()), delivery_header_sha256='1'*64, company='SYNTHETIC',
        source_doctype='Sales Invoice', source_name='INV', source_unit='company:OLD', invoice_uuid=str(uuid4()),
        icv='1', xml_sha256='2'*64, source_sha256='3'*64, financial_value_sha256='4'*64,
        version=1, previous_record=None, previous_header_sha256='0'*64, reason_sha256='5'*64,
        reviewed_by='TEST', reviewed_at_utc='2026-12-07T10:11:12.123456')


def test_reconciled_source_profile_is_distinct_and_has_no_accepted_or_approved_flag():
    value = header(); assert store.validate_header(value)
    assert 'generation' not in value['source_profile'].lower()
    assert not {'accepted', 'approved', 'print_ready'} & set(value)


@pytest.mark.parametrize('field,value', [('source_profile','GENERATION'), ('source_unit','egs:INVENTED'),
    ('version',0), ('version',65), ('version',True), ('previous_record',str(uuid4())),
    ('icv','0'), ('source_sha256','bad'), ('reviewed_at_utc','not-a-date')])
def test_invalid_publication_headers_are_not_repairable_declarations(field,value):
    current=header();current[field]=value
    with pytest.raises(Exception): store.validate_header(current)


def test_partial_document_cannot_create_a_native_source_publication_projection():
    with pytest.raises(Exception,match='legacy_publication_native_source_profile_required'):
        publication._source_sha(Document(doctype='Sales Invoice',name='INV'))


@pytest.mark.parametrize('log_fails',[False,True])
def test_public_review_aggregates_errors_in_the_user_language_without_private_context(monkeypatch,log_fails):
    runtime=SimpleNamespace(flags={},log_error=Mock(side_effect=RuntimeError('PRIVATE LOG') if log_fails else None))
    monkeypatch.setattr(publication,'frappe',runtime);monkeypatch.setattr(publication,'_',lambda text:'AR:'+text)
    def failed(*args,**kwargs):
        assert runtime.flags['mute_messages'] is True
        raise RuntimeError('PRIVATE XML SQL KEY')
    monkeypatch.setattr(publication,'review_historical_publication',failed)
    with pytest.raises(NativePublicationError) as caught:
        inspect.unwrap(publication.review_saved_historical_publication)('ID','REASON')
    assert str(caught.value)=='AR:'+publication.REVIEW and caught.value.__context__ is None
    assert runtime.flags=={} and 'PRIVATE' not in repr(runtime.log_error.call_args)
