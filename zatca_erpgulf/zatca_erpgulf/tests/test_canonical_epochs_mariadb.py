"""Canonical ordinary builders after actual local epoch transitions, offline.

CSR/activation/dispatch services are real. CA/HTTP/framework/master/File inputs
remain synthetic, with fixture-owned SQL. No installed ERP or authority trust
is asserted, and no fabricated activation envelope is seeded here.
"""

import inspect
import os
import base64
import json
import hashlib
from types import SimpleNamespace
from unittest.mock import Mock
from uuid import uuid4

import pytest
from cryptography import x509
from lxml import etree

from zatca_erpgulf.ksa_compliance import field_compat
from zatca_erpgulf.zatca_erpgulf import (
    api_settings, credential_settings, sign_invoice_first, submission_context,
    primary_qr_attachment, sign_invoice, pos_sign, native_delivery,
    native_renewal, renewal_pause, renewal_request, renewal_transport, renewal_activation,
    renewal_operations,
)
from zatca_erpgulf.zatca_erpgulf.native_dispatch import read_retained_invoice
from zatca_erpgulf.zatca_erpgulf.native_transport import NativeResponse
from zatca_erpgulf.zatca_erpgulf.invoice_xml_core import INITIAL_PREVIOUS_HASH
from zatca_erpgulf.zatca_erpgulf.worker_transaction import OWNED_WORKER
from zatca_erpgulf.zatca_erpgulf import historical_financial_xml, native_publication
from zatca_erpgulf.zatca_erpgulf.tests.test_canonical_runtime_mariadb import (
    canonical as canonical_fixture, materials, boundary, connections, isolated_server, tables, VAT,
    native_record,
)
from zatca_erpgulf.zatca_erpgulf.tests.test_native_onboarding_mariadb import target as onboarding_target
from zatca_erpgulf.zatca_erpgulf.tests.test_native_enrollment_mariadb import flow
from zatca_erpgulf.zatca_erpgulf.tests import test_native_enrollment_mariadb as enrollment_fixture
from zatca_erpgulf.zatca_erpgulf.tests.test_onboarding_response import issued_body
from zatca_erpgulf.zatca_erpgulf.tests.test_initial_epoch_activation_mariadb import ready
from zatca_erpgulf.zatca_erpgulf.tests.test_legacy_publication_mariadb import NativeRecord
from zatca_erpgulf.zatca_erpgulf.tests.test_credential_selection import Document
from zatca_erpgulf.zatca_erpgulf.tests.test_renewal_followup_mariadb import check_response


pytestmark = pytest.mark.skipif(os.environ.get('ZATCA_RUN_ISOLATED_MARIADB') != '1',
    reason='Fixture-owned Unix SQL only')
OWNERS = ('company', 'device', 'linked')


@pytest.fixture
def target(boundary, materials, monkeypatch, connections, tables, request):
    shared = getattr(request, 'param', 'company') == 'linked'
    t = onboarding_target.__wrapped__(boundary, materials, monkeypatch, connections, tables,
        SimpleNamespace(param='company') if shared else request)
    t.shared_source = shared
    # The actual CSR/certificate path, not a preseeded leaf, must carry the
    # numeric taxpayer required by the ordinary party builders.
    t.b.company.tax_id = VAT
    monkeypatch.setattr(enrollment_fixture, 'issued_body', lambda csr, **options:
        issued_body(csr, **({'taxpayer': VAT} | options)))
    t.configuration = t.configuration.replace('TEST-VAT', VAT)
    with t.connection.cursor() as cursor:
        # Other cases retain their ordinary schema. Populate this new row's
        # abbreviation before enrollment, rather than letting an added nullable
        # SQL column hide its framework prototype value on subsequent cases.
        cursor.execute('ALTER TABLE `tabCompany` ADD COLUMN IF NOT EXISTS abbr VARCHAR(140)')
        cursor.execute('UPDATE `tabCompany` SET abbr=%s WHERE name=%s', (t.b.company.abbr, t.b.company.name))
        cursor.execute('UPDATE `tab' + t.selected.doctype + '` SET custom_csr_config=%s WHERE name=%s',
            (t.configuration, t.selected.name))
    t.connection.commit()
    return t


@pytest.fixture
def issued_epoch(ready, monkeypatch, request):
    t = ready
    assert t.activate()['active']
    source_kind, simplified = getattr(request, 'param', ('Sales Invoice', True))
    t.registration_company = t.b.company
    t.company = t.b.company
    if t.shared_source:
        # Enroll/activate the owner through its own form first. A device writer
        # must never be made to write a linked Company's credentials. Billing
        # then uses the supported declared same-VAT delegation.
        billing = Document(**(vars(t.b.company) | dict(name='SYNTHETIC-BILLING-' + uuid4().hex,
            abbr='SRC', custom_production_url=getattr(t, 'invoice_base_url', 'https://billing.invalid/core/'))))
        with t.connection.cursor() as cursor:
            cursor.execute('SELECT COLUMN_NAME FROM information_schema.columns WHERE table_schema=DATABASE() '
                'AND table_name=%s AND column_name<>%s', ('tabCompany', 'name'))
            fields = tuple(row[0] for row in cursor.fetchall())
            cursor.execute('INSERT INTO `tabCompany` (name,' + ','.join('`' + field + '`' for field in fields)
                + ') VALUES (' + ','.join('%s' for _ in range(len(fields) + 1)) + ')',
                (billing.name, *(billing.get(field) for field in fields)))
            cursor.execute('UPDATE `tabZATCA Multiple Setting` SET custom__use_company_certificate__keys=1 WHERE name=%s',
                (t.b.device.name,))
        t.connection.commit()
        t.b.device.custom__use_company_certificate__keys = 1
        shared_loader = t.runtime.get_doc
        def shared_doc(dt, identity, **options):
            if dt == 'Company' and identity == {'abbr': 'SRC'}:
                identity = billing.name
            if dt == 'Company' and identity == billing.name:
                suffix = ' FOR UPDATE NOWAIT' if options.get('for_update') else ''
                row = t.runtime.db.sql('SELECT * FROM `tabCompany` WHERE name=%s' + suffix, (identity,), as_dict=True)[0]
                return Document(**(vars(billing) | dict(row)))
            return shared_loader(dt, identity, **options)
        monkeypatch.setattr(t.runtime, 'get_doc', shared_doc)
        t.company = billing
    t.company.custom_zatca_invoice_enabled = 1
    t.company.custom_phase_1_or_2 = 'Phase-2'
    t.company.custom_send_invoice_to_zatca = 'Live'
    t.company.custom_start_time = '09:00:00'
    t.company.custom_end_time = '11:00:00'
    name = 'SYNTHETIC-EPOCH-' + uuid4().hex
    customer_name = 'SYNTHETIC-BUYER-' + uuid4().hex
    t.source = Document(doctype=source_kind, name=name, company=t.company.name, docstatus=1,
        customer=customer_name, custom_zatca_pos_name=(t.b.device.name if t.shared_source or t.identity['doctype'] != 'Company' else None),
        save=Mock(), db_set=Mock())
    t.customer = Document(doctype='Customer', name=customer_name, custom_b2c=int(simplified))
    with t.connection.cursor() as cursor:
        for dt in ('Sales Invoice', 'POS Invoice'):
            for field, storage in (('docstatus', 'INT'), ('custom_zatca_status', 'VARCHAR(140)'),
                    ('custom_zatca_full_response', 'LONGTEXT')):
                cursor.execute('ALTER TABLE `tab' + dt + '` ADD COLUMN IF NOT EXISTS `' + field + '` ' + storage)
        cursor.execute('ALTER TABLE `tabCompany` ADD COLUMN IF NOT EXISTS abbr VARCHAR(140)')
        cursor.execute('ALTER TABLE `tabCompany` ADD COLUMN IF NOT EXISTS custom_send_invoice_to_zatca VARCHAR(140)')
        cursor.execute('ALTER TABLE `tabCompany` ADD COLUMN IF NOT EXISTS custom_zatca_invoice_enabled INT')
        cursor.execute('ALTER TABLE `tabCompany` ADD COLUMN IF NOT EXISTS custom_phase_1_or_2 VARCHAR(140)')
        cursor.execute('UPDATE `tabCompany` SET abbr=%s,custom_send_invoice_to_zatca=%s,'
            'custom_zatca_invoice_enabled=1,custom_phase_1_or_2=%s WHERE name=%s',
            (t.company.abbr, 'Live', 'Phase-2', t.company.name))
        cursor.execute('INSERT INTO `tab' + source_kind + '` (name,company,docstatus) VALUES (%s,%s,1)',
            (name, t.company.name))
        cursor.execute('CREATE TABLE IF NOT EXISTS `tabCustomer` (name VARCHAR(140) PRIMARY KEY,custom_b2c INT) ENGINE=InnoDB')
        cursor.execute('INSERT INTO `tabCustomer` VALUES (%s,%s)', (customer_name, int(simplified)))
        cursor.execute('CREATE TABLE IF NOT EXISTS `tabFile` (name VARCHAR(140) PRIMARY KEY,attached_to_doctype VARCHAR(140),'
            'attached_to_name VARCHAR(140),file_name VARCHAR(255)) ENGINE=InnoDB')
    t.connection.commit()
    get_doc = t.runtime.get_doc
    t.sources = {name: t.source}
    def saved(dt, identity=None, **options):
        if dt == 'Customer':
            assert identity == customer_name
            return t.customer
        if dt in ('Sales Invoice', 'POS Invoice') and identity in t.sources:
            suffix = ' FOR UPDATE NOWAIT' if options.get('for_update') else ''
            rows = t.runtime.db.sql('SELECT * FROM `tab' + dt + '` WHERE name=%s' + suffix, (identity,), as_dict=True)
            assert len(rows) == 1
            return NativeRecord(**(vars(t.sources[identity]) | dict(rows[0])))
        return get_doc(dt, identity, **options)
    monkeypatch.setattr(t.runtime, 'get_doc', saved)
    metadata = t.runtime.get_meta
    owner_columns = {dt: {row['field']: row['kind'] for row in t.database.sql(
        'SELECT COLUMN_NAME AS field,DATA_TYPE AS kind FROM information_schema.columns '
        'WHERE table_schema=DATABASE() AND table_name=%s', ('tab' + dt,), as_dict=True)}
        for dt in ('Company', 'ZATCA Multiple Setting')}
    def meta(dt):
        if dt not in ('Company', 'ZATCA Multiple Setting'):
            return metadata(dt)
        columns = owner_columns[dt]
        return SimpleNamespace(get_table_fields=lambda: [],
            get_field=lambda field: (SimpleNamespace(fieldtype={'longtext': 'Long Text', 'int': 'Int'}.get(
                columns[field], 'Data')) if field in columns else None), has_field=lambda field: field in columns)
    t.runtime.get_meta = meta
    t.database.exists = lambda dt, identity: bool(t.database.sql('SELECT name FROM `tab' + dt + '` WHERE name=%s',
        (identity,), as_dict=True))
    t.module = sign_invoice if source_kind == 'Sales Invoice' else pos_sign
    # POS shares existing helper functions with Sales. Their explicit framework
    # singleton must be the same fixture Runtime throughout the real scope.
    for module in (sign_invoice, pos_sign, api_settings, credential_settings, sign_invoice_first,
            submission_context, primary_qr_attachment):
        monkeypatch.setattr(module, 'frappe', t.runtime)
        if hasattr(module, '_'):
            monkeypatch.setattr(module, '_', str)
    monkeypatch.setattr(t.module, 'zatca_call', inspect.unwrap(t.module.zatca_call))
    monkeypatch.setattr(field_compat, 'frappe', t.runtime)
    monkeypatch.setattr(native_delivery, 'get_alias_value', lambda group, doc, default: doc.get('custom_b2c', default))
    t.identifier = t.chain_id
    t.head = lambda: t.database.sql('SELECT last_icv FROM `tabZATCA Issuing Chain` WHERE name=%s',
        (t.identifier,), as_dict=True)[0]['last_icv']
    t.built = []
    t.run = lambda: t.module.zatca_call(t.source.name)
    return t


@pytest.fixture
def canonical(issued_epoch, monkeypatch, request):
    return canonical_fixture.__wrapped__(issued_epoch, monkeypatch, request)


MATRIX = [(owner, (doctype, simplified), (financial, currency, major))
    for owner in OWNERS for doctype in ('Sales Invoice', 'POS Invoice')
    for simplified in (True, False)
    for financial in ('invoice-template-15', 'item-template-mixed-rates')
    for currency in ('SAR', 'USD') for major in (15, 16)]


@pytest.mark.parametrize(('target', 'issued_epoch', 'canonical'), MATRIX, indirect=True)
def test_actual_initial_activation_reaches_the_ordinary_canonical_first_invoice(canonical):
    c = canonical
    assert c.head() == '0' and len(c.flow.calls) == 2
    try:
        result = c.run()
    except Exception as error:
        pytest.fail('Canonical epoch review: ' + getattr(error, 'code', type(error).__name__), pytrace=False)
    assert result['accepted'] and c.head() == '1' and len(c.requests) == 1, result
    original = read_retained_invoice(c.source.doctype, c.source.name, runtime=c.runtime)
    assert original.accepted and original.icv == '1' and original.original_xml == c.requests[0][2]
    assert c.activate()['reused'] and c.head() == '1' and len(c.flow.calls) == 2
    c.b.request.assert_not_called()


def chain(c, identifier=None):
    return c.database.sql('SELECT * FROM `tabZATCA Issuing Chain` WHERE name=%s',
        (identifier or c.identifier,), as_dict=True)[0]


def renew(c, monkeypatch, *, root_status=200):
    """Use actual prepare/pause/PATCH/receipt/admission/activation services."""
    pending = native_renewal.prepare_renewal(c.identifier, 'Synthetic canonical epoch transition.', runtime=c.runtime)
    renewal_pause.transition_local_pause(pending.record_id, 'pause', runtime=c.runtime, translate=str)
    saved = c.runtime.get_doc(c.selected.doctype, c.selected.name)
    authorization = 'Basic ' + (saved.custom_basic_auth_from_production
        if saved.doctype == 'Company' else saved.custom_final_auth_csid)
    calls = []
    def exchange(url, body, headers, **options):
        assert OWNED_WORKER.get() is None and c.database.transaction_writes == 0
        assert options['method'] == 'PATCH' and url.endswith('/production/csids')
        assert url.startswith(c.registration_company.custom_production_url.rstrip('/'))
        assert headers['OTP'] == '123456' and headers['Authorization'] == authorization
        observer = c.connections()
        try:
            with observer.cursor() as cursor:
                cursor.execute('SELECT state,renewal_attempt FROM `tabZATCA CSID Renewal` WHERE name=%s FOR UPDATE NOWAIT',
                    (pending.record_id,))
                state, attempt = cursor.fetchone()
                assert state == 'RENEWAL_PENDING' and attempt
                cursor.execute('SELECT last_icv FROM `tabZATCA Issuing Chain` WHERE name=%s FOR UPDATE NOWAIT', (c.identifier,))
                assert cursor.fetchone() == ('1',)
        finally:
            observer.rollback()
            observer.close()
        csr = x509.load_pem_x509_csr(base64.b64decode(json.loads(body)['csr']))
        assert csr.is_signature_valid
        calls.append(body)
        response = json.loads(issued_body(csr, taxpayer=VAT, serial=c.serial, request_id=3003))
        if root_status == 428:
            response.update(dispositionMessage='NOT_COMPLIANT', tokenType=None)
        return NativeResponse(root_status, 'SYNTHETIC-RENEWAL', json.dumps(response).encode())
    monkeypatch.setattr(renewal_transport, '_exchange', exchange)
    result = renewal_request.request_native_renewal(pending.record_id, runtime=c.runtime, translate=str)
    followup = []
    if root_status == 428:
        assert result['state'] == 'RENEWAL_CCSID_READY'
        # A normal SQL-backed Company-linked Address for the actual pending
        # signer. Other ordinary master/Source observations stay unchanged.
        with c.connection.cursor() as cursor:
            cursor.execute('CREATE TABLE IF NOT EXISTS `tabAddress` (name VARCHAR(140) PRIMARY KEY,address_line1 VARCHAR(140),'
                'address_line2 VARCHAR(140),city VARCHAR(140),custom_building_number VARCHAR(140),pincode VARCHAR(140),'
                'state VARCHAR(140),country VARCHAR(140)) ENGINE=InnoDB')
            cursor.execute('INSERT IGNORE INTO `tabAddress` VALUES (%s,%s,%s,%s,%s,%s,%s,%s)',
                ('SYNTHETIC-ADDRESS', 'Test Street', 'District', 'Riyadh', '1234', '12345', '', 'Saudi Arabia'))
        c.connection.commit()
        get_doc, get_all = c.runtime.get_doc, c.runtime.get_all
        def saved(dt, identity=None, **options):
            if dt != 'Address':
                return get_doc(dt, identity, **options)
            suffix = ' FOR UPDATE NOWAIT' if options.get('for_update') else ''
            row = c.database.sql('SELECT * FROM `tabAddress` WHERE name=%s' + suffix, (identity,), as_dict=True)[0]
            links = [NativeRecord(doctype='Dynamic Link', name='SYNTHETIC-LINK-' + company.name,
                link_doctype='Company', link_name=company.name) for company in (c.company, c.registration_company)]
            return NativeRecord(doctype='Address', **dict(row), links=links)
        monkeypatch.setattr(c.runtime, 'get_doc', saved)
        monkeypatch.setattr(c.runtime, 'get_all', lambda dt, **options:
            ['SYNTHETIC-ADDRESS'] if dt == 'Dynamic Link' else get_all(dt, **options))
        def exchange_followup(url, body, headers, **options):
            assert OWNED_WORKER.get() is None and c.database.transaction_writes == 0
            assert options['method'] == 'POST'
            followup.append((url, body))
            if url.endswith('/compliance/invoices'):
                return NativeResponse(200, 'SYNTHETIC-CHECK', json.dumps(check_response()).encode())
            assert url.endswith('/production/csids')
            csr = x509.load_pem_x509_csr(base64.b64decode(pending.csr_data))
            return NativeResponse(200, 'SYNTHETIC-FINAL', issued_body(csr, taxpayer=VAT, serial=c.serial, request_id=4004))
        monkeypatch.setattr(renewal_transport, '_exchange', exchange_followup)
        checks = renewal_operations.run_renewal_checks(pending.record_id, runtime=c.runtime, translate=str)
        assert checks['passed'] == 6 and checks['failed'] == 0
        result = renewal_operations.request_renewal_final(pending.record_id, runtime=c.runtime, translate=str)
        assert len(followup) == 7
    assert result['state'] == 'RENEWAL_FINAL_READY' and len(calls) == 1
    result = renewal_activation.activate_renewal_epoch(pending.record_id, 'Synthetic canonical activation.',
        runtime=c.runtime, translate=str)
    assert result['active'] and not result['reused'] and result['last_icv'] == '0'
    return pending, result['chain_id'], calls


def next_source(c):
    """New source under the new epoch, retaining old source/child observations."""
    old = c.runtime.get_doc(c.source.doctype, c.source.name)
    values = old.as_dict()
    values.update(name='SYNTHETIC-EPOCH-' + uuid4().hex, custom_uuid=None, custom_zatca_icv=None,
        custom_zatca_issuing_unit=None, custom_zatca_status=None, custom_zatca_full_response=None)
    document = NativeRecord(**values, save=Mock(), db_set=Mock())
    renamed = {}
    for field in ('items', 'taxes', 'item_wise_tax_details'):
        if document.get(field) is not None:
            previous_rows = document.get(field)
            current_rows = [native_record(SimpleNamespace(**vars(row)), row.doctype,
                name='SYNTHETIC-' + uuid4().hex, parent=document, parentfield=field) for row in previous_rows]
            renamed[field] = {previous.name: current.name for previous, current in zip(previous_rows, current_rows)}
            setattr(document, field, current_rows)
    # These are fresh physical child rows, so v16 tax-detail references must
    # point to the cloned rows. Preserve unknown references for the real guard
    # to reject rather than weakening native financial admission.
    for detail in document.get('item_wise_tax_details') or []:
        detail.item_row = renamed['items'].get(detail.item_row, detail.item_row)
        detail.tax_row = renamed['taxes'].get(detail.tax_row, detail.tax_row)
    c.sources[document.name] = document
    with c.connection.cursor() as cursor:
        cursor.execute('INSERT INTO `tab' + document.doctype + '` (name,company,docstatus) VALUES (%s,%s,1)',
            (document.name, document.company))
    c.connection.commit()
    c.source = document


@pytest.mark.parametrize(('target', 'issued_epoch', 'canonical', 'root_status'),
    [(*values, 200) for values in MATRIX] + [
        (owner, (doctype, simplified), ('invoice-template-15', 'SAR', 16), 428)
        for owner in OWNERS for doctype in ('Sales Invoice', 'POS Invoice')
        for simplified in (True, False)], indirect=['target', 'issued_epoch', 'canonical'])
def test_actual_renewal_then_canonical_generation_starts_a_separate_icv1_and_preserves_old_original(canonical, monkeypatch, root_status):
    c = canonical
    assert c.run()['accepted']
    old_source = c.source
    old = chain(c)
    original = read_retained_invoice(old_source.doctype, old_source.name, runtime=c.runtime)
    try:
        pending, successor, calls = renew(c, monkeypatch, root_status=root_status)
    except Exception as error:
        pytest.fail('Canonical renewal review: ' + getattr(error, 'code', type(error).__name__), pytrace=False)
    previous = chain(c)
    assert previous['active'] == 0 and previous['active_owner_key'] is None
    assert all(previous[key] == old[key] for key in ('last_icv', 'previous_hash', 'tail_issuance', 'certificate_sha256'))
    c.identifier = successor
    assert c.head() == '0' and chain(c)['previous_hash'] == INITIAL_PREVIOUS_HASH
    assert chain(c)['native_unit_id'] == old['record_id'] and chain(c)['previous_epoch_chain'] == old['record_id']
    next_source(c)
    assert c.run()['accepted'] and c.head() == '1' and len(c.requests) == 2
    current = read_retained_invoice(c.source.doctype, c.source.name, runtime=c.runtime)
    assert current.icv == original.icv == '1' and current.chain_id != original.chain_id
    assert current.invoice_uuid != original.invoice_uuid
    ns = {'ds': 'http://www.w3.org/2000/09/xmldsig#',
          'cac': 'urn:oasis:names:specification:ubl:schema:xsd:CommonAggregateComponents-2',
          'cbc': 'urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2'}
    root = etree.fromstring(current.original_xml)
    certificate = base64.b64decode(root.find('.//ds:X509Certificate', ns).text)
    assert hashlib.sha256(certificate).hexdigest() == chain(c)['certificate_sha256'] != old['certificate_sha256']
    assert root.xpath("./cac:AdditionalDocumentReference[cbc:ID='PIH']/cac:Attachment/cbc:EmbeddedDocumentBinaryObject/text()",
        namespaces=ns) == [INITIAL_PREVIOUS_HASH]
    assert historical_financial_xml.compare_financial_xml(original.original_xml, current.original_xml).status in (
        'IDENTICAL', 'VALUE_EQUIVALENT')
    assert renewal_activation.activate_renewal_epoch(pending.record_id, 'Synthetic canonical activation.',
        runtime=c.runtime, translate=str)['reused'] and c.head() == '1'
    retained = read_retained_invoice(old_source.doctype, old_source.name, runtime=c.runtime)
    assert retained.accepted and retained.original_xml == original.original_xml
    artifact = native_publication.read_publication_artifact(old_source.doctype, old_source.name, runtime=c.runtime)
    assert artifact.accepted and artifact.xml_bytes == original.original_xml
    no_metadata = Mock(side_effect=AssertionError('Retired accepted original cannot be rebuilt'))
    no_signing = Mock(side_effect=AssertionError('Retired accepted original cannot be re-signed'))
    monkeypatch.setattr(c.module, 'prepare_invoice_generation', no_metadata)
    monkeypatch.setattr(c.module, 'sign_invoice_xml', no_signing)
    replay = c.module.zatca_call(old_source.name)
    assert replay['accepted'] and replay['reused'] and c.head() == '1' and len(c.requests) == 2
    no_metadata.assert_not_called()
    no_signing.assert_not_called()
    assert len(c.flow.calls) == 2 and len(calls) == 1
    c.b.request.assert_not_called()
