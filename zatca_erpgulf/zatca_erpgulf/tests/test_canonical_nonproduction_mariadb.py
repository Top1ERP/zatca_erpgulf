"""Real nonproduction builders against fixture-owned native custody, offline.

Framework/File and certificate inputs are synthetic. No installed ERP lifecycle,
authority acceptance or official SDK validation is asserted.
"""

import inspect
import os
import base64
import json
from pathlib import Path
from types import SimpleNamespace
from datetime import datetime
from contextlib import contextmanager
from unittest.mock import Mock

from lxml import etree
import pytest

from zatca_erpgulf.zatca_erpgulf import debug_xml, pos_debug_xml, sign_invoice, sign_invoice_first
from zatca_erpgulf.zatca_erpgulf.native_dispatch import read_retained_invoice
from zatca_erpgulf.zatca_erpgulf import historical_financial_xml
from zatca_erpgulf.zatca_erpgulf import icv
from zatca_erpgulf.zatca_erpgulf.sign_invoice_first import (
    xml_base64_decode as canonical_payload_reader,
    get_compliance_api_url as canonical_compliance_url,
)
from zatca_erpgulf.zatca_erpgulf.tests.test_canonical_runtime_mariadb import (
    canonical, case, boundary, materials, connections, isolated_server, tables,
)
from zatca_erpgulf.zatca_erpgulf.tests.test_legacy_publication_mariadb import NativeRecord


pytestmark = pytest.mark.skipif(os.environ.get('ZATCA_RUN_ISOLATED_MARIADB') != '1',
    reason='Fixture-owned Unix SQL only')
NS = {'cac': 'urn:oasis:names:specification:ubl:schema:xsd:CommonAggregateComponents-2',
      'cbc': 'urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2'}


def debug_file(c, monkeypatch):
    """Keep the real Debug orchestration and the normal private File save seam."""
    files = []
    get_doc = c.runtime.get_doc
    def saved(dt, name=None, **options):
        if type(dt) is not dict:
            return get_doc(dt, name, **options)
        assert dt['doctype'] == 'File' and dt['is_private'] == 1
        assert dt['file_name'].startswith('DEBUG_INVOICE_')
        attachment = NativeRecord(**dt, flags={})
        files.append(attachment)
        def save():
            attachment.name = 'SYNTHETIC-DEBUG-' + str(len(files))
            attachment.file_url = '/private/files/' + attachment.file_name
        attachment.save = Mock(side_effect=save)
        return attachment
    monkeypatch.setattr(c.runtime, 'get_doc', saved)
    module = debug_xml if c.source.doctype == 'Sales Invoice' else pos_debug_xml
    monkeypatch.setattr(module, 'frappe', c.runtime)
    monkeypatch.setattr(module, '_', str)
    return module, files


def legacy_counter_reads(c, monkeypatch):
    """An empty legacy store is distinct from the fixture's native chain."""
    with c.connection.cursor() as cursor:
        cursor.execute('CREATE TABLE IF NOT EXISTS `tabZATCA ICV Counter` '
            '(name VARCHAR(140) PRIMARY KEY,counter_key VARCHAR(140),company VARCHAR(140),'
            'issuing_unit VARCHAR(140),environment VARCHAR(32),last_issued_icv BIGINT,active INT,'
            'last_invoice VARCHAR(140),last_invoice_doctype VARCHAR(140),last_issued_at DATETIME(6)) ENGINE=InnoDB')
    c.connection.commit()
    get_value = c.database.get_value
    def value(dt, filters, fieldname, **options):
        if dt != 'ZATCA ICV Counter':
            return get_value(dt, filters, fieldname, **options)
        assert fieldname == 'last_issued_icv' and type(filters) is str
        rows = c.database.sql('SELECT last_issued_icv FROM `tabZATCA ICV Counter` WHERE name=%s',
            (filters,), as_dict=True)
        return rows[0]['last_issued_icv'] if rows else None
    monkeypatch.setattr(c.database, 'get_value', value)


DEBUG_MATRIX = [((n, kind, 'Batches', True), (financial, currency, major))
    for n in (0, 1) for kind in ('company', 'device', 'linked')
    for financial in ('invoice-template-15', 'item-template-mixed-rates')
    for currency in ('SAR', 'USD') for major in (15, 16)]


@pytest.mark.parametrize(('case', 'canonical'), DEBUG_MATRIX, indirect=True)
def test_cold_debug_does_not_issue_or_consume_the_first_native_icv(canonical, monkeypatch):
    c = canonical
    legacy_counter_reads(c, monkeypatch)
    module, files = debug_file(c, monkeypatch)
    before = c.runtime.get_doc(c.source.doctype, c.source.name).as_dict()
    commits = c.database.commits
    result = inspect.unwrap(module.debug_call)(c.source.name)
    assert result['status'] == 'success', result
    root = etree.fromstring(files[0].content.encode())
    assert root.xpath("./cac:AdditionalDocumentReference[cbc:ID='ICV']/cbc:UUID/text()", namespaces=NS) == ['1']
    assert c.head() == '0' and not c.requests and c.database.commits == commits
    assert c.runtime.get_doc(c.source.doctype, c.source.name).as_dict() == before
    assert c.run()['status'] == 'PREPARED' and c.head() == '1' and not c.requests
    c.source.save.assert_not_called()
    c.source.db_set.assert_not_called()


def compliance_runtime(c, monkeypatch):
    """Keep the real API client, temporary payload and dedicated counter SQL.

    Model the existing counter ORM seam only; Production/native mutations are
    forbidden here. HTTP is intercepted after actual payload/issuer validation.
    """
    legacy_counter_reads(c, monkeypatch)
    monkeypatch.setattr(sign_invoice_first, 'xml_base64_decode', canonical_payload_reader)
    monkeypatch.setattr(sign_invoice_first, 'get_compliance_api_url', canonical_compliance_url)
    monkeypatch.setattr(icv, 'now_datetime', lambda: datetime(2026, 12, 13, 10))
    c.temporary_paths = []
    temporary = sign_invoice.temporary_compliance_xml
    @contextmanager
    def temporary_xml(xml):
        with temporary(xml) as path:
            assert Path(path).is_file()
            c.temporary_paths.append(Path(path))
            yield path
    monkeypatch.setattr(sign_invoice, 'temporary_compliance_xml', temporary_xml)
    c.company.custom_validation_type = 'Simplified Invoice'
    for doc in (c.company, c.source):
        def permission(operation, doc=doc):
            assert operation == 'read'
            assert c.runtime.has_permission(doc.doctype, operation, doc=doc, user=c.runtime.session.user)
        doc.check_permission = Mock(side_effect=permission)
    get_doc = c.runtime.get_doc
    def saved(dt, name=None, **options):
        if type(dt) is not dict:
            return get_doc(dt, name, **options)
        if dt['doctype'] == 'Company':
            assert set(dt) == {'doctype', 'name'}
            return get_doc('Company', dt['name'])
        assert dt['doctype'] == 'ZATCA ICV Counter' and dt['environment'] == 'Compliance'
        counter = NativeRecord(**dt)
        def insert(*, ignore_permissions):
            assert ignore_permissions is True
            fields = ('name', 'counter_key', 'company', 'issuing_unit', 'environment', 'last_issued_icv', 'active')
            c.database.sql('INSERT INTO `tabZATCA ICV Counter` (' + ','.join(fields)
                + ') VALUES (' + ','.join('%s' for _ in fields) + ')', tuple(dt[key] for key in fields))
            return counter
        counter.insert = Mock(side_effect=insert)
        return counter
    monkeypatch.setattr(c.runtime, 'get_doc', saved)
    get_value = c.database.get_value
    def value(dt, filters, fieldname, **options):
        if dt == 'Company' and filters == {'abbr': c.company.abbr} and fieldname == 'name':
            return c.company.name
        return get_value(dt, filters, fieldname, **options)
    monkeypatch.setattr(c.database, 'get_value', value)
    writes = []
    def set_value(dt, name, fields, *, update_modified):
        assert dt == 'ZATCA ICV Counter' and update_modified is False
        assert set(fields) == {'last_issued_icv', 'last_invoice', 'last_invoice_doctype', 'last_issued_at'}
        rows = c.database.sql('SELECT environment FROM `tabZATCA ICV Counter` WHERE name=%s', (name,), as_dict=True)
        assert rows == [{'environment': 'Compliance'}]
        writes.append((name, dict(fields)))
        c.database.sql('UPDATE `tabZATCA ICV Counter` SET ' + ','.join(key + '=%s' for key in fields)
            + ' WHERE name=%s', (*fields.values(), name))
    monkeypatch.setattr(c.database, 'set_value', Mock(side_effect=set_value), raising=False)
    c.compliance_requests = []
    production_head, production_requests = c.head(), tuple(c.requests)
    def exchange(method, *, url, headers, data, timeout):
        assert method == 'POST' and url.endswith('/compliance/invoices') and timeout == 300
        assert headers['Authorization'] == 'Basic ' + c.company.custom_basic_auth_from_csid
        payload = json.loads(data)
        root = etree.fromstring(base64.b64decode(payload['invoice']))
        assert root.xpath('./cbc:UUID/text()', namespaces=NS) == [payload['uuid']]
        assert c.head() == production_head and tuple(c.requests) == production_requests
        c.compliance_requests.append((url, payload, root))
        response = {'validationResults': {'status': 'PASS', 'errorMessages': [], 'warningMessages': [], 'infoMessages': []}}
        status = 200
        outcome = getattr(c, 'compliance_outcome', 'pass')
        if outcome == 'unauthorized':
            status, response = 401, {'message': 'Synthetic unauthorized'}
        elif outcome == 'unconfirmed':
            response = {}
        elif outcome == 'rejected':
            status = 400
            response['validationResults'].update(status='ERROR', errorMessages=[{
                'type': 'ERROR', 'code': 'QRCODE_INVALID', 'category': 'QRCODE_VALIDATION',
                'message': 'Synthetic QR rejection', 'status': 'ERROR'}])
        elif outcome == 'already-completed':
            status = 406
            node = root.xpath('./cbc:InvoiceTypeCode', namespaces=NS)[0]
            kind = 'SIMPLIFIED' if node.get('name').startswith('02') else 'STANDARD'
            kind += {'381': '_CREDIT_NOTE', '383': '_DEBIT_NOTE', '388': ''}[node.text]
            response['validationResults'].update(status='ERROR', errorMessages=[{
                'type': 'ERROR', 'code': 'Submitted before', 'category': 'Compliance-Check',
                'message': 'Compliance check already completed for ' + kind + '.', 'status': 'ERROR'}])
        return SimpleNamespace(status_code=status, json=lambda: response, text=json.dumps(response), headers={}, reason='Synthetic')
    monkeypatch.setattr(sign_invoice_first.requests, 'request', Mock(side_effect=exchange))
    # Unwrap only Frappe's typing decorator, retaining real public API bodies.
    monkeypatch.setattr(sign_invoice, 'zatca_call_compliance', inspect.unwrap(sign_invoice.zatca_call_compliance))
    return writes


def run_compliance_button(c, operation):
    method = {'single': sign_invoice.run_single_compliance_summary,
              'all': sign_invoice.run_all_compliance_summary,
              'automatic': sign_invoice.run_automatic_zatca_onboarding_checks}[operation]
    args = (c.company.name,) if operation == 'automatic' else (c.company.name, c.source.name)
    return inspect.unwrap(method)(*args)


@pytest.mark.parametrize('case', [(0, kind, 'Batches', True) for kind in ('company', 'device', 'linked')], indirect=True)
@pytest.mark.parametrize('environment', ['Production', 'Simulation', 'Sandbox'])
@pytest.mark.parametrize('operation', ['single', 'all', 'automatic'])
def test_real_compliance_buttons_use_only_compliance_route_and_custody(canonical, monkeypatch, environment, operation):
    c = canonical
    c.company.custom_select = environment
    writes = compliance_runtime(c, monkeypatch)
    before = c.runtime.get_doc(c.source.doctype, c.source.name).as_dict()
    commits = c.database.commits
    result = run_compliance_button(c, operation)
    if not all(row['status'] == 'PASS' for row in result['results']):
        codes = [call.kwargs.get('message', '') for call in c.runtime.log_error.call_args_list]
        details = [row.get('technical_details', '') for row in result['results'] if row['status'] != 'PASS']
        pytest.fail('Compliance fixture review: ' + ';'.join(codes + details), pytrace=False)
    count = 1 if operation == 'single' else 6
    assert len(result['results']) == len(c.compliance_requests) == count
    assert len(c.temporary_paths) == count and all(not path.exists() for path in c.temporary_paths)
    assert len(writes) == (0 if operation == 'automatic' else count)
    segment = {'Production': '/core/', 'Simulation': '/simulation/', 'Sandbox': '/developer-portal/'}[environment]
    assert all(segment in url for url, _payload, _root in c.compliance_requests)
    assert c.head() == '0' and not c.requests and c.database.commits == commits
    assert c.runtime.get_doc(c.source.doctype, c.source.name).as_dict() == before
    rows = c.database.sql('SELECT COUNT(*) AS total FROM `tabZATCA Issuance` WHERE chain=%s', (c.identifier,), as_dict=True)
    assert rows == [{'total': 0}]
    c.source.save.assert_not_called()
    c.source.db_set.assert_not_called()


@pytest.mark.parametrize('case', [(0, kind, 'Batches', True) for kind in ('company', 'device', 'linked')], indirect=True)
@pytest.mark.parametrize('operation', ['single', 'all', 'automatic'])
@pytest.mark.parametrize('outcome', ['unauthorized', 'unconfirmed', 'rejected', 'already-completed'])
def test_real_compliance_summary_requires_confirmed_results_and_cleans_temporary_xml(
        canonical, monkeypatch, operation, outcome):
    c = canonical
    compliance_runtime(c, monkeypatch)
    c.compliance_outcome = outcome
    commits = c.database.commits
    before = c.runtime.get_doc(c.source.doctype, c.source.name).as_dict()
    result = run_compliance_button(c, operation)
    count = 1 if operation == 'single' else 6
    assert len(result['results']) == len(c.compliance_requests) == count
    expected = 'PASS' if outcome == 'already-completed' else 'FAIL'
    assert all(row['status'] == expected for row in result['results'])
    if outcome == 'already-completed':
        assert all(row['compliance_status'] == 'ALREADY_COMPLETED' for row in result['results'])
    assert len(c.temporary_paths) == count and all(not path.exists() for path in c.temporary_paths)
    assert c.head() == '0' and not c.requests and c.database.commits == commits
    assert c.runtime.get_doc(c.source.doctype, c.source.name).as_dict() == before
    c.source.save.assert_not_called()
    c.source.db_set.assert_not_called()


@pytest.mark.parametrize('case', [(0, kind, 'Batches', True)
    for kind in ('company', 'device', 'linked')], indirect=True)
def test_local_automatic_samples_prepare_all_types_without_native_issuance(canonical):
    c = canonical
    before = c.runtime.get_doc(c.source.doctype, c.source.name).as_dict()
    commits = c.database.commits
    result = inspect.unwrap(sign_invoice.validate_automatic_zatca_onboarding_documents)(c.company.name)
    assert result['ready'] == 6 and result['failed'] == 0, result
    assert result['sent_to_zatca'] is False
    assert c.head() == '0' and not c.requests and c.database.commits == commits
    assert c.runtime.get_doc(c.source.doctype, c.source.name).as_dict() == before
    c.source.save.assert_not_called()
    c.source.db_set.assert_not_called()


def next_source(c, monkeypatch):
    """A second SQL-backed source, with no copied issuance output fields."""
    next_name = c.source.name + '-NEXT'
    source = c.runtime.get_doc(c.source.doctype, c.source.name).as_dict()
    source.update(name=next_name, custom_uuid=None, custom_zatca_icv=None,
        custom_zatca_issuing_unit=None, custom_zatca_status=None, custom_zatca_full_response=None)
    with c.connection.cursor() as cursor:
        cursor.execute('INSERT INTO `tab' + c.source.doctype + '` (name,docstatus,company) VALUES (%s,1,%s)',
            (next_name, c.company.name))
    c.connection.commit()
    get_doc = c.runtime.get_doc
    def saved(dt, name=None, **options):
        if dt == c.source.doctype and name == next_name:
            suffix = ' FOR UPDATE NOWAIT' if options.get('for_update') else ''
            rows = c.database.sql('SELECT * FROM `tab' + dt + '` WHERE name=%s' + suffix, (name,), as_dict=True)
            assert len(rows) == 1
            return NativeRecord(**(source | dict(rows[0])))
        return get_doc(dt, name, **options)
    monkeypatch.setattr(c.runtime, 'get_doc', saved)
    return next_name


@pytest.mark.parametrize(('case', 'canonical'), DEBUG_MATRIX, indirect=True)
def test_next_unissued_debug_uses_the_native_head_without_allocating(canonical, monkeypatch):
    c = canonical
    assert c.run()['status'] == 'PREPARED'
    original = read_retained_invoice(c.source.doctype, c.source.name, runtime=c.runtime)
    next_name = next_source(c, monkeypatch)
    legacy_counter_reads(c, monkeypatch)
    module, files = debug_file(c, monkeypatch)
    commits = c.database.commits
    result = inspect.unwrap(module.debug_call)(next_name)
    assert result['status'] == 'success', result
    root = etree.fromstring(files[0].content.encode())
    assert root.xpath("./cac:AdditionalDocumentReference[cbc:ID='ICV']/cbc:UUID/text()", namespaces=NS) == ['2']
    assert root.xpath("./cac:AdditionalDocumentReference[cbc:ID='PIH']/cac:Attachment/cbc:EmbeddedDocumentBinaryObject/text()",
        namespaces=NS) == [original.invoice_hash]
    assert historical_financial_xml.compare_financial_xml(original.original_xml, files[0].content.encode()).status in (
        'IDENTICAL', 'VALUE_EQUIVALENT')
    assert c.head() == '1' and not c.requests and c.database.commits == commits
    assert not c.runtime.get_doc(c.source.doctype, next_name).get('custom_zatca_icv')


@pytest.mark.parametrize('case', [(n, kind, 'Batches', True)
    for n in (0, 1) for kind in ('company', 'device', 'linked')], indirect=True)
@pytest.mark.parametrize('fault', ['missing-unit', 'wrong-marker', 'inactive-chain', 'paused-chain', 'owner-access'])
def test_unissued_native_debug_never_guesses_a_genesis_on_invalid_custody(canonical, monkeypatch, fault):
    c = canonical
    if fault == 'wrong-marker':
        c.selected.custom_zatca_native_chain = '30000000-0000-4000-8000-000000000002'
    elif fault == 'owner-access':
        permission = c.runtime.has_permission
        c.runtime.has_permission = lambda dt, operation, *, doc, user, raise_exception=True: (
            False if (dt, doc.name) == (c.selected.doctype, c.selected.name)
            else permission(dt, operation, doc=doc, user=user, raise_exception=raise_exception))
    else:
        with c.connection.cursor() as cursor:
            if fault == 'missing-unit':
                cursor.execute('DELETE FROM `tabZATCA EGS Unit` WHERE record_id=%s', (c.identifier,))
            elif fault == 'inactive-chain':
                cursor.execute('UPDATE `tabZATCA Issuing Chain` SET active=0,active_owner_key=NULL WHERE name=%s', (c.identifier,))
            else:
                cursor.execute('UPDATE `tabZATCA Issuing Chain` SET renewal_hold=%s WHERE name=%s', (c.identifier, c.identifier))
        c.connection.commit()
    module, files = debug_file(c, monkeypatch)
    commits = c.database.commits
    result = inspect.unwrap(module.debug_call)(c.source.name)
    assert result['status'] == 'error' and not files
    assert c.head() == '0' and not c.requests and c.database.commits == commits
    c.source.save.assert_not_called()
    c.source.db_set.assert_not_called()
