"""Report-framework/result identity and localized review without a site."""

import ast
import __future__
import csv
import datetime
import hashlib
import json
from pathlib import Path
from types import SimpleNamespace
import sys
from unittest.mock import Mock

import frappe
from frappe.core.utils import ljust_list
from frappe.utils import cint, cstr, flt, sbool
import pytest

from zatca_erpgulf.zatca_erpgulf import receivable_report as service


ROOT = Path(__file__).resolve().parents[2]


def controller():
    tree = ast.parse((ROOT/'overrides/report.py').read_bytes())
    node = next(node for node in tree.body if isinstance(node, ast.ClassDef))
    native = Mock(return_value=object())
    parent = type('NativeReport', (), {'execute_module': lambda self, filters: native(filters)})
    namespace = {'Report': parent}
    exec(compile(ast.fix_missing_locations(ast.Module(body=[node], type_ignores=[])), 'report.py', 'exec'), namespace)
    return namespace[node.name](), native


@pytest.mark.parametrize('name,module', [('Accounts Payable Summary', 'Accounts'), ('General Ledger', 'Accounts'),
    ('Accounts Receivable', 'CUSTOM'), ('CUSTOM REPORT', 'CUSTOM')])
def test_other_report_executors_delegate_to_the_native_controller(name, module):
    report, native = controller()
    report.name, report.module = name, module
    filters = {'company': 'SYNTHETIC', 'custom': object()}
    result = report.execute_module(filters)
    native.assert_called_once_with(filters)
    assert result is native.return_value


@pytest.mark.parametrize('name,method', [('Accounts Receivable', 'execute'), ('Accounts Receivable Summary', 'execute_summary')])
def test_standard_ar_executor_runs_once_inside_the_report_controller(monkeypatch, name, method):
    report, native = controller()
    report.name, report.module = name, 'Accounts'
    execute = Mock(return_value=object())
    monkeypatch.setitem(sys.modules, 'zatca_erpgulf.overrides.receivable_report', SimpleNamespace(**{method: execute}))
    filters = {'company': 'SYNTHETIC', 'in_party_currency': 1}
    assert report.execute_module(filters) is execute.return_value
    execute.assert_called_once_with(filters)
    native.assert_not_called()


@pytest.mark.parametrize('result', [None, {'prepared_report': True}, {'result': [], 'chart': {'preserved': True}}, object()])
@pytest.mark.parametrize('name', ['Accounts Receivable', 'Accounts Receivable Summary', 'CUSTOM REPORT'])
def test_detail_rpc_keeps_complete_native_or_prepared_result_and_all_user_options(monkeypatch, result, name):
    native = Mock(return_value=result)
    monkeypatch.setitem(sys.modules, 'frappe.desk.query_report', SimpleNamespace(run=native))
    tree = ast.parse((ROOT/'overrides/advance_receivables.py').read_bytes())
    node = next(node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name == 'run_query_report')
    node.decorator_list = []
    namespace = {}
    exec(compile(ast.fix_missing_locations(ast.Module(body=[node], type_ignores=[])), 'advance_receivables.py', 'exec'), namespace)
    options = dict(filters='{"company":"SYNTHETIC"}', user='SYNTHETIC-USER', ignore_prepared_report=True,
        custom_columns=['custom'], is_tree=True, parent_field='parent', are_default_filters=False)
    assert namespace['run_query_report'](name, **options) is result
    native.assert_called_once_with(name, **options)


def test_report_override_is_registered_and_the_review_has_one_arabic_catalog_entry():
    tree = ast.parse((ROOT/'hooks.py').read_bytes())
    binding = next(ast.literal_eval(node.value) for node in tree.body if isinstance(node, ast.Assign)
        and any(isinstance(target, ast.Name) and target.id == 'override_doctype_class' for target in node.targets))
    assert binding['Report'] == 'zatca_erpgulf.overrides.report.ZatcaReport'
    with (ROOT/'translations/ar.csv').open(newline='') as stream:
        entries = [row for row in csv.reader(stream) if row and row[0] == service.REVIEW]
    assert len(entries) == 1 and len(entries[0]) == 2 and 'الدفعات المقدمة' in entries[0][1]


def test_legacy_summary_import_is_an_alias_without_a_second_implementation():
    tree = ast.parse((ROOT/'overrides/advance_receivables.py').read_bytes())
    assert not any(isinstance(node, ast.ClassDef) and node.name == 'ZatcaAccountsReceivableSummary' for node in tree.body)
    assert any(isinstance(node, ast.ImportFrom) and node.module == 'zatca_erpgulf.overrides.receivable_report'
        and any(item.name == 'ZatcaAccountsReceivableSummary' for item in node.names) for node in tree.body)


def native_framework(major, monkeypatch, **changes):
    """Execute pinned native routing/result bodies, with declared ORM/ACL services.

    No installed document, cache, timer, user or report record is opened. Report
    ACL decisions, metadata, linked columns and prepared storage are explicit
    service outputs. Native routing/normalization/totals and the real application
    controller/wrapper bodies execute without replacing their control flow.
    """
    oracle = json.loads((Path(__file__).with_name('fixtures')/'receivable_framework_oracle.json').read_text())
    assert oracle['15']['commit'] == '7b430f5eec8c0537f2f0cde9d30e175ae9068647'
    assert oracle['16']['commit'] == 'e8d41dd0061a32ee781caefe5d0b0d2bb7c15362'
    documents, calls = {}, []
    def deny(message, error=RuntimeError, **options):
        raise error(message)
    runtime = SimpleNamespace(_dict=frappe._dict, PermissionError=PermissionError, throw=deny,
        session=SimpleNamespace(user='SESSION-USER'), local=SimpleNamespace(site='FIXTURE-ONLY'),
        cache=SimpleNamespace(hset=Mock(), hget=Mock(return_value=.25)), log_error=Mock(),
        get_doc=lambda dt, name: documents[name], has_permission=Mock(return_value=True),
        db=SimpleNamespace(), get_attr=Mock(return_value=Mock(return_value=([], []))))
    timer = Mock()
    timer_factory = Mock(return_value=timer)
    columns = [dict(fieldname='voucher_no', fieldtype='Data'), dict(fieldname='outstanding', fieldtype='Currency')]
    chart, summary = {'type': 'percentage'}, [{'label': 'Recorded'}]
    execute = Mock(return_value=(columns, [dict(voucher_no='VISIBLE', outstanding=115.0)],
        'NATIVE MESSAGE', chart, summary, 0))
    prepared = Mock(return_value={'prepared_report': True, 'result': [], 'columns': columns})
    def filtered(dt, columns, rows, user):
        calls.append(('filtered', dt, user))
        return [row for row in rows if row.get('voucher_no') != 'DENIED']
    def custom_data(columns, rows):
        calls.append(('custom', columns))
        return [dict(row, custom_link='SAVED LINK') for row in rows]
    namespace = dict(frappe=runtime, _=str, datetime=datetime, threading=SimpleNamespace(Timer=timer_factory),
        enable_prepared_report=Mock(), get_report_module_dotted_path=lambda module, name: 'native.report',
        ljust_list=ljust_list, cint=cint, cstr=cstr, flt=flt, sbool=sbool, json=json,
        validate_filters_permissions=Mock(), get_prepared_report_result=prepared,
        add_data_to_monitor=Mock(), get_filtered_data=filtered, add_custom_column_data=custom_data,
        translate_report_data=lambda rows, total: rows, send_link_titles=Mock(),
        get_report_link_titles=Mock(return_value={}), safe_exec=Mock())
    methods = {}
    for record in oracle[str(major)]['files'].values():
        for name, source in record['excerpts'].items():
            assert hashlib.sha256(source.encode()).hexdigest() == record['excerpt_sha256'][name]
            node = ast.parse(source).body[0]
            node.decorator_list = []
            exec(compile(ast.fix_missing_locations(ast.Module(body=[node], type_ignores=[])),
                'pinned-frappe'+str(major)+'/'+name, 'exec', flags=__future__.annotations.compiler_flag), namespace)
            if name.startswith('Report.'):
                methods[node.name] = namespace.pop(node.name)
    native = type('PinnedNativeReport', (frappe._dict,), methods)
    tree = ast.parse((ROOT/'overrides/report.py').read_bytes())
    controller = next(node for node in tree.body if isinstance(node, ast.ClassDef))
    scope = {'Report': native}
    exec(compile(ast.fix_missing_locations(ast.Module(body=[controller], type_ignores=[])),
        'application/report.py', 'exec'), scope)
    report = scope['ZatcaReport'](name='Accounts Receivable', module='Accounts', report_type='Script Report',
        ref_doctype='Sales Invoice', is_standard='Yes', prepared_report=0, add_total_row=1,
        disabled=0, snapshot_report=0, disable_prepared_report_automation=0, is_permitted=lambda: True)
    report.update(changes)
    documents[report.name] = report
    monkeypatch.setitem(sys.modules, 'zatca_erpgulf.overrides.receivable_report', SimpleNamespace(
        execute=execute, execute_summary=execute))
    monkeypatch.setitem(sys.modules, 'frappe.desk.query_report', SimpleNamespace(run=namespace['run']))
    wrapper = next(node for node in ast.parse((ROOT/'overrides/advance_receivables.py').read_bytes()).body
        if isinstance(node, ast.FunctionDef) and node.name == 'run_query_report')
    wrapper.decorator_list = []
    exec(compile(ast.fix_missing_locations(ast.Module(body=[wrapper], type_ignores=[])),
        'application/advance_receivables.py', 'exec'), namespace)
    return SimpleNamespace(run=namespace['run_query_report'], native=native, report=report,
        runtime=runtime, namespace=namespace, documents=documents, calls=calls, execute=execute,
        prepared=prepared, timer=timer, timer_factory=timer_factory, chart=chart, summary=summary)


@pytest.mark.parametrize('major', [15, 16])
@pytest.mark.parametrize('denial', ['report-role', 'doctype-report', 'disabled'])
@pytest.mark.parametrize('name', ['Accounts Receivable', 'Accounts Receivable Summary'])
def test_native_framework_denies_access_before_the_qualified_executor(monkeypatch, major, denial, name):
    c = native_framework(major, monkeypatch, name=name)
    if denial == 'report-role': c.report.is_permitted = lambda: False
    elif denial == 'doctype-report': c.runtime.has_permission.return_value = False
    else: c.report.disabled = 1
    with pytest.raises((PermissionError, RuntimeError)):
        c.run(c.report.name, filters={'company': 'SYNTHETIC'})
    c.execute.assert_not_called()
    c.prepared.assert_not_called()
    c.timer_factory.assert_not_called()


@pytest.mark.parametrize('major', [15, 16])
@pytest.mark.parametrize('prepared', [False, True])
@pytest.mark.parametrize('name', ['Accounts Receivable', 'Accounts Receivable Summary'])
def test_native_prepared_or_live_routing_does_not_execute_the_report_twice(monkeypatch, major, prepared, name):
    c = native_framework(major, monkeypatch, prepared_report=int(prepared), name=name)
    filters = {'company': 'SYNTHETIC'}
    result = c.run(c.report.name, filters=filters, user='EXPLICIT-USER')
    expected_user = 'EXPLICIT-USER' if major == 15 else 'SESSION-USER'
    if prepared:
        assert result is c.prepared.return_value
        c.prepared.assert_called_once_with(c.report, filters, None, expected_user)
        c.execute.assert_not_called()
        c.timer_factory.assert_not_called()
    else:
        c.execute.assert_called_once_with(filters)
        assert result['chart'] is c.chart and result['report_summary'] is c.summary
        assert result['message'] == 'NATIVE MESSAGE' and result['execution_time'] == .25
        assert result['result'] == [dict(voucher_no='VISIBLE', outstanding=115.0), ['Total', 115.0]]
        assert ('filtered', 'Sales Invoice', expected_user) in c.calls
        c.prepared.assert_not_called()
        c.timer.start.assert_called_once()
        c.timer.cancel.assert_called_once()
    assert result['add_total_row'] is True or result['add_total_row'] == 1


@pytest.mark.parametrize('major', [15, 16])
@pytest.mark.parametrize('name', ['Accounts Receivable', 'Accounts Receivable Summary'])
def test_custom_report_retains_saved_columns_filters_and_native_user_filtering(monkeypatch, major, name):
    c = native_framework(major, monkeypatch, name=name)
    columns = [dict(fieldname='custom_link', link_field='voucher_no', insert_after_index=0)]
    c.documents['SAVED REPORT'] = frappe._dict(name='SAVED REPORT', report_type='Custom Report',
        reference_report=c.report.name, prepared_report=0,
        json=json.dumps(dict(columns=columns, filters={'company': 'SAVED COMPANY'})))
    c.execute.return_value = ([dict(fieldname='voucher_no', fieldtype='Data')],
        [dict(voucher_no='VISIBLE'), dict(voucher_no='DENIED')], None, c.chart, None, 1)
    # A custom report resolves to the same controller inside the native
    # framework. It never uses the compatibility wrapper's old post-filter.
    result = c.namespace['run']('SAVED REPORT', filters={'company': 'IGNORED'})
    c.execute.assert_called_once_with({'company': 'SAVED COMPANY'})
    assert result['columns'] == columns
    assert result['custom_filters'] == {'company': 'SAVED COMPANY'}
    assert result['result'] == [dict(voucher_no='VISIBLE', custom_link='SAVED LINK')]
    assert result['chart'] is c.chart and not result['add_total_row']
    assert len([item for item in c.calls if item[0] == 'filtered']) == 1


@pytest.mark.parametrize('major', [15, 16])
def test_native_timer_is_cancelled_when_the_qualified_executor_fails(monkeypatch, major):
    c = native_framework(major, monkeypatch)
    c.execute.side_effect = ValueError('FIXTURE EXECUTOR FAILURE')
    with pytest.raises(ValueError, match='FIXTURE EXECUTOR FAILURE'):
        c.run(c.report.name, filters={'company': 'SYNTHETIC'})
    c.execute.assert_called_once()
    c.timer.cancel.assert_called_once()
    c.prepared.assert_not_called()


def test_frappe16_client_filter_definitions_reach_native_permission_validation(monkeypatch):
    c = native_framework(16, monkeypatch)
    definitions = [{'fieldname': 'company', 'fieldtype': 'Link', 'options': 'Company'}]
    c.run(c.report.name, filters={'company': 'SYNTHETIC'}, js_filters=definitions)
    c.namespace['validate_filters_permissions'].assert_called_once_with(
        c.report.name, {'company': 'SYNTHETIC'}, 'SESSION-USER', definitions)


def test_frappe16_snapshot_routing_retains_the_native_unsupported_executor_result(monkeypatch):
    c = native_framework(16, monkeypatch, snapshot_report=1)
    c.runtime.get_attr.side_effect = AttributeError('No native AR snapshot executor')
    result = c.run(c.report.name, filters={'company': 'SYNTHETIC'})
    assert result['result'] == [] and result['columns'] == []
    c.execute.assert_not_called()
    c.runtime.get_attr.assert_called_once_with('native.report.execute_snapshot_report')


@pytest.mark.parametrize('major', [15, 16])
def test_native_framework_skips_the_invalid_mixed_currency_summary_total(monkeypatch, major):
    c = native_framework(major, monkeypatch, name='Accounts Receivable Summary')
    rows = [dict(party='CUSTOMER', currency='USD', outstanding=115.0),
        dict(party='CUSTOMER', currency='SAR', outstanding=359.19)]
    c.execute.return_value = ([dict(fieldname='outstanding', fieldtype='Currency')], rows, None, None, None, 1)
    result = c.run(c.report.name, filters={'company': 'SYNTHETIC'})
    assert result['result'] == rows and not result['add_total_row']


@pytest.mark.parametrize('language', ['en', 'ar'])
def test_one_translated_review_keeps_the_english_canonical_diagnostic(monkeypatch, language):
    from zatca_erpgulf.ksa_compliance.advance_ledger_budget import AdvanceLedgerBudgetError
    from zatca_erpgulf.zatca_erpgulf.template_vat_source import DeclaredVatError
    with (ROOT/'translations/ar.csv').open(newline='') as stream:
        arabic = next(row[1] for row in csv.reader(stream) if row and row[0] == service.REVIEW)
    messages = []
    def show(message, *, exc):
        messages.append(message)
        raise exc
    runtime = SimpleNamespace(log_error=Mock(), throw=show)
    monkeypatch.setattr(service, 'frappe', runtime)
    monkeypatch.setattr(service, '_', lambda key: arabic if language == 'ar' else key)
    monkeypatch.setattr(service, 'supports_advance_deduction_schema', lambda: True)
    monkeypatch.setattr(service, 'read_receivable_snapshot', Mock(
        side_effect=AdvanceLedgerBudgetError('receivable_roles_missing_ledger')))
    report = service.RecordedReceivableReportMixin()
    report.filters, report.ple_query, report.ple, report.company_currency = frappe._dict(), object(), object(), 'SAR'
    with pytest.raises(DeclaredVatError) as caught:
        report._recorded_receivable_entries()
    assert messages == [arabic if language == 'ar' else service.REVIEW]
    assert caught.value.canonical == service.REVIEW+' receivable_roles_missing_ledger'
    runtime.log_error.assert_called_once_with(title='ZATCA VAT source validation failed',
        message='receivable_report: '+caught.value.canonical)
