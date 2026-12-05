"""Archive input, exact-byte response and translated error contracts only."""

import csv
import inspect
import pickle
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock
from uuid import uuid4

import pytest

from zatca_erpgulf.zatca_erpgulf import legacy_archive as archive


@pytest.mark.parametrize('field,value', [('review_id', 'bad'), ('review_id', True),
    ('doctype', 'Company'), ('invoice_name', ''), ('invoice_name', ' PAD '),
    ('invoice_name', 'A\nB'), ('file_id', '../\nSECRET'), ('file_id', None)])
def test_invalid_identifiers_never_enter_a_transaction(monkeypatch, field, value):
    enter = Mock(side_effect=AssertionError('No transaction'))
    monkeypatch.setattr(archive, 'owned_worker_transaction', enter)
    args = dict(review_id=str(uuid4()), doctype='Sales Invoice', invoice_name='INV', file_id='FILE')
    args[field] = value
    with pytest.raises(Exception):
        archive.read_captured_xml(**args, runtime=object())
    enter.assert_not_called()


def test_diagnostic_response_preserves_bytes_and_has_no_guessed_charset(monkeypatch):
    identity = str(uuid4())
    content = '<?xml version="1.0" encoding="UTF-16"?><Invoice>عربي</Invoice>'.encode('utf-16')
    artifact = archive.CapturedXML(identity, str(uuid4()), content, 'a' * 64)
    runtime = SimpleNamespace(flags={'parent': True}, log_error=Mock())
    monkeypatch.setattr(archive, 'frappe', runtime)
    read = Mock(return_value=artifact)
    monkeypatch.setattr(archive, 'read_captured_xml', read)
    response = inspect.unwrap(archive.download_captured_xml)(identity, 'POS Invoice', 'PRIVATE SOURCE', 'PRIVATE FILE')
    assert response.get_data() == content
    assert response.headers['Content-Type'] == 'application/xml'
    assert 'no-store' in response.headers['Cache-Control']
    assert response.headers['X-Content-Type-Options'] == 'nosniff'
    assert response.headers['Content-Disposition'] == f'attachment; filename=LEGACY_CAPTURE_{identity}_aaaaaaaaaaaaaaaa.xml'
    assert 'PRIVATE' not in str(response.headers) and 'xml_bytes' not in repr(artifact)
    assert runtime.flags == {'parent': True}
    runtime.log_error.assert_not_called()
    assert read.call_args.args == (identity, 'POS Invoice', 'PRIVATE SOURCE', 'PRIVATE FILE')
    with pytest.raises(TypeError): pickle.dumps(artifact)


@pytest.mark.parametrize('failure', ['unknown', 'archive', 'registration'])
@pytest.mark.parametrize('logging_fails', [False, True])
def test_private_failure_has_one_translated_message_and_static_english_diagnostic(monkeypatch, failure, logging_fails):
    runtime = SimpleNamespace(flags={'parent': True}, log_error=Mock(
        side_effect=RuntimeError('PRIVATE LOG') if logging_fails else None))
    monkeypatch.setattr(archive, 'frappe', runtime)
    monkeypatch.setattr(archive, '_', lambda text: 'AR:' + text)
    error = {'unknown': RuntimeError('PRIVATE PATH/KEY/XML'),
        'archive': archive.LegacyArchiveError('legacy_archive_file_missing'),
        'registration': archive.ChainRegistrationError('registration_capture_read_permission')}[failure]
    def failed(*args, **kwargs):
        assert runtime.flags['mute_messages'] is True
        raise error
    monkeypatch.setattr(archive, 'read_captured_xml', failed)
    with pytest.raises(archive.LegacyArchiveError) as caught:
        inspect.unwrap(archive.download_captured_xml)('ID', 'Sales Invoice', 'SOURCE', 'FILE')
    assert str(caught.value) == 'AR:' + archive.REVIEW
    assert caught.value.__context__ is None and runtime.flags == {'parent': True}
    assert 'PRIVATE' not in runtime.log_error.call_args.kwargs['message']
    assert runtime.log_error.call_args.kwargs['message'] == (
        'legacy_archive_unconfirmed' if failure == 'unknown' else error.code)


def test_all_archive_labels_and_error_have_arabic_translations():
    with (Path(__file__).resolve().parents[2] / 'translations/ar.csv').open(newline='', encoding='utf-8') as file:
        catalog = dict(csv.reader(file))
    for text in (archive.REVIEW, 'Download Captured Legacy XML', 'Captured XML Attachment',
            'Download exact captured XML for inspection. This does not confirm ZATCA acceptance.',
            'Invoice Type', 'Invoice', 'Download'):
        assert text in catalog and any('\u0600' <= c <= '\u06ff' for c in catalog[text])
