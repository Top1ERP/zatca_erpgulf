"""Local readiness boundary display, never a remote or installed rehearsal."""

import csv
import inspect
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from zatca_erpgulf.zatca_erpgulf import renewal_readiness as readiness
from zatca_erpgulf.zatca_erpgulf.native_renewal import NativeRenewalError


def test_one_translated_review_failure_has_a_static_english_log_and_no_nested_popup(monkeypatch):
    runtime = SimpleNamespace(flags={'parent': True}, log_error=Mock())
    monkeypatch.setattr(readiness, 'frappe', runtime); monkeypatch.setattr(readiness, '_', lambda text:'AR:'+text)
    def fail(*args, **kwargs):
        assert runtime.flags['mute_messages'] is True
        raise NativeRenewalError('renewal_readiness_source_permission')
    monkeypatch.setattr(readiness, 'review_native_readiness', fail)
    with pytest.raises(NativeRenewalError) as caught:
        inspect.unwrap(readiness.review_saved_native_readiness)('SYNTHETIC')
    assert caught.value.__context__ is None and str(caught.value) == 'AR:'+readiness.REVIEW
    assert runtime.flags == {'parent': True} and runtime.log_error.call_args.kwargs['message'] == 'renewal_readiness_source_permission'


def test_arabic_aggregate_preserves_all_count_placeholders():
    with (Path(__file__).resolve().parents[2]/'translations'/'ar.csv').open() as stream:
        catalog = {row[0]:row[1] for row in csv.reader(stream) if len(row) >= 2}
    for key in (readiness.REVIEW, readiness.SUMMARY, 'Review Native Delivery Readiness', 'Native Delivery Readiness Review'):
        assert key in catalog and catalog[key] != key
    assert all(str(value) in catalog[readiness.SUMMARY].format(11,22,33,44,55,66,77) for value in (11,22,33,44,55,66,77))
