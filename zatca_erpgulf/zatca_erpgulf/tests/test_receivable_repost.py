"""Native scheduling, controller/permission dispatch and narrow history seam."""

import ast
import csv
from pathlib import Path
from types import MethodType, SimpleNamespace
from unittest.mock import Mock

import frappe
import pytest

from .repost_native_fixture import load
from zatca_erpgulf.zatca_erpgulf import receivable_repost as service
from zatca_erpgulf.zatca_erpgulf import receivable_writeoff_history as history
from zatca_erpgulf.zatca_erpgulf.template_vat_source import DeclaredVatError


def context(monkeypatch, major):
    monkeypatch.setattr(frappe.local, 'flags', frappe._dict(in_test=True), raising=False)
    runtime = SimpleNamespace(qb=None, enqueue=Mock(return_value=object()),
        msgprint=Mock(), in_test=False, flags=frappe._dict(), log_error=Mock())
    def throw(message, exc=RuntimeError, **kw): raise exc(message) if isinstance(exc, type) else exc
    runtime.throw = throw
    native, scopes = load(major, runtime)
    monkeypatch.setattr(service, 'frappe', runtime)
    monkeypatch.setattr(service, '_major', lambda: major)
    monkeypatch.setattr(service, 'native', native)
    monkeypatch.setattr(service, '_', str)
    document = frappe._dict(name='OWNED-REPOST', docstatus=1, vouchers=[],
        doctype='Repost Accounting Ledger', scheduled_job=None,
        check_permission=Mock(), db_set=Mock(), _raise_error_if_reposting_in_progress=Mock())
    return runtime, native, scopes, document


@pytest.mark.parametrize('count', [1, 5, 6, 12])
def test_native15_submit_retains_inline_threshold_and_background_options(monkeypatch, count):
    runtime, native, scopes, document = context(monkeypatch, 15)
    document.vouchers = [frappe._dict()] * count
    worker = Mock(return_value=object())
    monkeypatch.setattr(service, 'run_v15', worker)
    method = MethodType(getattr(native, 'RepostAccountingLedger.on_submit'), document)
    original = scopes['accounts/doctype/repost_accounting_ledger/repost_accounting_ledger.py']['start_repost']
    result = service.on_submit(document, method)
    assert scopes['accounts/doctype/repost_accounting_ledger/repost_accounting_ledger.py']['start_repost'] is original
    if count <= 5:
        worker.assert_called_once_with(document.name)
        runtime.enqueue.assert_not_called()
    else:
        worker.assert_not_called()
        runtime.enqueue.assert_called_once_with(service.WORKER15,
            account_repost_doc=document.name, is_async=True,
            job_name='repost_accounting_ledger_'+document.name, enqueue_after_commit=True)
        runtime.msgprint.assert_called_once()
    assert result is None


@pytest.mark.parametrize('in_test', [False, True])
def test_native16_start_preserves_status_lock_permission_job_id_and_all_queue_options(monkeypatch, in_test):
    runtime, native, scopes, document = context(monkeypatch, 16)
    runtime.in_test = in_test
    runtime.db = SimpleNamespace(get_value=Mock(return_value=''))
    scope = scopes['accounts/doctype/repost_accounting_ledger/repost_accounting_ledger.py']
    scope.update(is_scheduler_inactive=lambda: False, create_job_id=lambda value: 'OWNED:'+value)
    original = scope['_enqueue_repost']
    method = MethodType(getattr(native, 'RepostAccountingLedger.start_repost'), document)
    assert service.start(document, method) is None
    runtime.db.get_value.assert_called_once_with(document.doctype, document.name, 'status', for_update=True)
    document.check_permission.assert_called_once_with('write')
    document._raise_error_if_reposting_in_progress.assert_called_once()
    document.db_set.assert_called_once_with(dict(status='Queued', scheduled_job='OWNED:repost_accounting_ledger::OWNED-REPOST'))
    runtime.enqueue.assert_called_once_with(service.WORKER16, repost_doc_name=document.name,
        commit=not in_test, queue='long', timeout=1500,
        job_id='repost_accounting_ledger::'+document.name, deduplicate=True,
        enqueue_after_commit=True, now=in_test)
    assert scope['_enqueue_repost'] is original


@pytest.mark.parametrize('denial', ['permission', 'running', 'Completed', 'Cancelled', 'unsubmitted'])
def test_native16_start_denials_never_enqueue(monkeypatch, denial):
    runtime, native, scopes, document = context(monkeypatch, 16)
    runtime.db = SimpleNamespace(get_value=Mock(return_value=denial))
    scopes['accounts/doctype/repost_accounting_ledger/repost_accounting_ledger.py'].update(is_scheduler_inactive=lambda: False)
    if denial == 'permission': document.check_permission.side_effect = PermissionError('OWNED DENIAL')
    elif denial == 'running': document._raise_error_if_reposting_in_progress.side_effect = RuntimeError('OWNED RUNNING')
    elif denial == 'unsubmitted': document.docstatus = 0
    method = MethodType(getattr(native, 'RepostAccountingLedger.start_repost'), document)
    with pytest.raises((RuntimeError, PermissionError)): service.start(document, method)
    runtime.enqueue.assert_not_called()
    document.db_set.assert_not_called()


def test_native16_submit_keeps_its_document_start_dispatch_and_return(monkeypatch):
    runtime, native, scopes, document = context(monkeypatch, 16)
    document.start_repost = Mock()
    method = MethodType(getattr(native, 'RepostAccountingLedger.on_submit'), document)
    assert service.on_submit(document, method) is None
    document.start_repost.assert_called_once_with()


@pytest.mark.parametrize('major', [15, 16])
def test_legacy_endpoint_permission_denial_precedes_worker_or_document_start(monkeypatch, major):
    runtime, native, scopes, document = context(monkeypatch, major)
    runtime.get_doc = Mock(return_value=document)
    document.check_permission.side_effect = PermissionError('OWNED DENIAL')
    worker = Mock()
    document.start_repost = Mock()
    monkeypatch.setattr(service, 'run_v15', worker)
    with pytest.raises(PermissionError): service.start_repost(document.name)
    worker.assert_not_called(); document.start_repost.assert_not_called()


def test_enqueue_facade_leaves_unrelated_native_jobs_and_return_identity_unchanged(monkeypatch):
    runtime, native, scopes, document = context(monkeypatch, 16)
    result = service._enqueue_services().enqueue('unrelated.job', queue='short', value=1)
    assert result is runtime.enqueue.return_value
    runtime.enqueue.assert_called_once_with('unrelated.job', queue='short', value=1)


def test_controller_and_legacy_hook_select_only_the_declared_adapters():
    root = Path(__file__).resolve().parents[2]
    tree = ast.parse((root/'hooks.py').read_text())
    mappings = {node.targets[0].id: ast.literal_eval(node.value) for node in tree.body
        if isinstance(node, ast.Assign) and isinstance(node.targets[0], ast.Name)
        and node.targets[0].id in ('override_doctype_class', 'override_whitelisted_methods')}
    assert mappings['override_doctype_class']['Repost Accounting Ledger'] == 'zatca_erpgulf.overrides.repost_accounting_ledger.ZatcaRepostAccountingLedger'
    assert mappings['override_whitelisted_methods'][service.NATIVE15] == 'zatca_erpgulf.zatca_erpgulf.receivable_repost.start_repost'


@pytest.mark.parametrize('major,count', [(15, 1), (15, 6), (16, 1)])
def test_actual_override_submit_reaches_native_versioned_scheduling_without_a_site(monkeypatch, major, count):
    runtime, native, scopes, document = context(monkeypatch, major)
    document.vouchers = [frappe._dict()] * count
    methods = {'on_submit': getattr(native, 'RepostAccountingLedger.on_submit')}
    if major == 16:
        methods['start_repost'] = getattr(native, 'RepostAccountingLedger.start_repost')
        runtime.db = SimpleNamespace(get_value=Mock(return_value=''))
        scopes['accounts/doctype/repost_accounting_ledger/repost_accounting_ledger.py'].update(
            is_scheduler_inactive=lambda: False, create_job_id=lambda value: value)
    parent = type('NativeRepost', (frappe._dict,), methods)
    path = Path(__file__).resolve().parents[2]/'overrides/repost_accounting_ledger.py'
    node = next(node for node in ast.parse(path.read_bytes()).body if isinstance(node, ast.ClassDef))
    scope = dict(RepostAccountingLedger=parent, receivable_repost=service, frappe=frappe)
    exec(compile(ast.fix_missing_locations(ast.Module(body=[node], type_ignores=[])), str(path), 'exec'), scope)
    instance = scope[node.name](document)
    worker = Mock()
    monkeypatch.setattr(service, 'run_v15', worker)
    instance.on_submit()
    if major == 15 and count == 1:
        worker.assert_called_once_with(instance.name)
        runtime.enqueue.assert_not_called()
    else:
        worker.assert_not_called()
        assert runtime.enqueue.call_args.args[0] == (service.WORKER15 if major == 15 else service.WORKER16)


def test_history_capture_reads_under_lock_then_owns_a_deep_copied_frame(monkeypatch):
    from .test_receivable_writeoff_history import entries, document
    runtime, native, scopes, unused = context(monkeypatch, 15)
    runtime.flags.through_repost_accounting_ledger = True
    monkeypatch.setattr(history, 'frappe', runtime)
    old, doc = entries(), document()
    reader = Mock(return_value=old)
    monkeypatch.setattr(history, '_stored', reader)
    monkeypatch.setattr(history.admission, 'before_reversal', Mock())
    history.capture_before_delete(doc)
    reader.assert_called_once_with(doc, lock=True)
    frame = history._frame(doc)
    old[0].credit = 1
    assert frame.entries[0].credit == 179.6
    history.discard_frame(doc)
    assert not history._frames()


@pytest.mark.parametrize('arabic', [False, True])
def test_one_history_review_uses_the_user_language_but_keeps_an_english_log(monkeypatch, arabic):
    root = Path(__file__).resolve().parents[2]
    with (root/'translations/ar.csv').open(newline='') as stream:
        rows = [row for row in csv.reader(stream) if row and row[0] == history.REVIEW]
    assert len(rows) == 1 and len(rows[0]) == 2
    display = rows[0][1] if arabic else history.REVIEW
    runtime, native, scopes, doc = context(monkeypatch, 15)
    shown = []
    def throw(message, exc): shown.append(message); raise exc
    runtime.throw = throw
    monkeypatch.setattr(history, 'frappe', runtime)
    monkeypatch.setattr(history, '_', lambda value: display)
    monkeypatch.setattr(history, '_stored', Mock(side_effect=AssertionError('unexpected read')))
    from .test_receivable_writeoff_history import document
    with pytest.raises(DeclaredVatError) as caught: history.capture_before_delete(document())
    assert shown == [display]
    runtime.log_error.assert_called_once()
    assert history.REVIEW in caught.value.canonical
    assert history.REVIEW in runtime.log_error.call_args.kwargs['message']
    if arabic: assert display not in runtime.log_error.call_args.kwargs['message']
