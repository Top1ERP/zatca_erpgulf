"""Captured financial replay with actual cipher/SQL/builders; synthetic ERP only."""

from dataclasses import replace
from functools import partial
import hashlib
import os
from types import SimpleNamespace
from unittest.mock import Mock

from lxml import etree
import pytest

from zatca_erpgulf.zatca_erpgulf import legacy_financial_review as service
from zatca_erpgulf.zatca_erpgulf import historical_financial_xml as financial
from zatca_erpgulf.zatca_erpgulf import sign_invoice, sign_invoice_first
from zatca_erpgulf.zatca_erpgulf.issuing_attempt import issuing_attempt
from zatca_erpgulf.zatca_erpgulf.signed_xml_pipeline import SigningTools
from zatca_erpgulf.zatca_erpgulf.tests.test_baseline_tax_compatibility import fixture_data, MODULES, input_snapshot
from zatca_erpgulf.zatca_erpgulf.tests.test_native_registration_mariadb import (
    legacy, boundary, materials, connections, isolated_server, tables,
)


pytestmark = pytest.mark.skipif(os.environ.get('ZATCA_RUN_ISOLATED_MARIADB') != '1', reason='Owned Unix SQL only')


@pytest.fixture
def replay(boundary, materials, monkeypatch, connections, tables, tmp_path, request):
    options = getattr(request, 'param', ('company', 0, 'sales', 'invoice-template-15', 'SAR'))
    kind, index, source_kind, case, currency = options[:5]
    validation_type = 'Standard Invoice' if len(options)>5 and options[5] else 'Simplified Invoice'
    parameters = (kind, index, '1', source_kind, validation_type)
    if len(options)>6: parameters += (options[6],)
    advance_original = len(options) > 7 and options[7]
    if advance_original: parameters += ('300000000000003',)
    t = legacy.__wrapped__(boundary, materials, monkeypatch, connections, tables, tmp_path,
        SimpleNamespace(param=parameters))
    doc, records, _mode = fixture_data(case, 16, currency, False)
    preserve = {key: t.source.get(key) for key in ('doctype', 'name', 'company', 'custom_uuid',
        'custom_zatca_icv', 'custom_zatca_issuing_unit', 'custom_zatca_pos_name', 'docstatus')}
    vars(t.source).update(vars(doc)); vars(t.source).update(preserve)
    if advance_original:
        t.source.is_advance_payment, t.source.is_return = 1, 0
    t.b.company.default_currency = 'SAR'; t.b.company.custom_submit_line_item_discount_to_zatca = 0
    records.pop(('Company', doc.company))
    original = t.runtime.get_doc
    def get_doc(dt, name, **kwargs):
        if type(name) is str and (dt, name) in records: return records[dt, name]
        return original(dt, name, **kwargs)
    t.runtime.get_doc = get_doc
    t.runtime.get_meta = lambda dt: SimpleNamespace(get_table_fields=lambda: [])
    t.runtime.get_installed_apps = lambda: []
    for module in MODULES:
        monkeypatch.setattr(module, 'frappe', t.runtime); monkeypatch.setattr(module, '_', lambda text, *args: text)
    current = financial.render_current_financial_xml(t.source, runtime=t.runtime)
    root = etree.fromstring(t.xml)
    if advance_original:
        root.find('cbc:InvoiceTypeCode', financial.NS).text = '386'
    for node in list(root):
        if etree.QName(node).localname in financial.FINANCIAL: root.remove(node)
    for node in etree.fromstring(current): root.append(node)
    # Sign this synthetic pre-capture original with the fixture's original
    # Production snapshot. No production signer or retained audit is weakened.
    with issuing_attempt('TC', t.source, purpose='production', runtime=t.runtime, translate=str) as scope:
        material = scope.signing_material()
        tools = SigningTools.from_namespace(vars(sign_invoice_first))
        tools = replace(tools, **{name: partial(getattr(sign_invoice_first, name), _snapshot=material) for name in (
            'digital_signature', 'extract_certificate_details', 'certificate_hash', 'signxml_modify',
            'populate_the_ubl_extensions_output', 'generate_tlv_xml')})
        signed = sign_invoice._sign_onboarding_xml(etree.tostring(root).decode(), t.b.company, tools=tools)
    t.xml = signed.xml.encode(); t.path.write_bytes(t.xml); t.change(t.selected, 'custom_pih', signed.encoded_hash)
    t.checksum = hashlib.sha256(t.xml).hexdigest()
    root_review = t.review(expected_xml_sha256=t.checksum); t.review_id = root_review.record_id
    t.review(expected_xml_sha256=t.checksum, history_review_id=t.review_id, history_page_after='0', history_capture=True)
    t.inspect = lambda: service.inspect_captured_financials(t.review_id, t.source.doctype, t.source.name, t.file_doc.name, runtime=t.runtime)
    t.records = records
    return t


@pytest.mark.parametrize('replay', [(kind, index, source, case, currency)
    for kind, index in [('company', 0), ('device', 2), ('linked', 1)] for source in ('sales', 'pos')
    for case in ('invoice-template-15', 'item-template-mixed-rates') for currency in ('SAR', 'USD')], indirect=True)
def test_exact_captured_money_replays_without_any_identity_signing_or_persistence(replay):
    t = replay
    before = input_snapshot((t.source, t.records)); commits = t.database.commits
    result = t.inspect()
    assert result['status'] == 'IDENTICAL' and result['accepted'] is result['print_ready'] is False
    assert result['retained_section_sha256'] == result['current_section_sha256']
    assert input_snapshot((t.source, t.records)) == before and t.database.commits == commits
    t.source.save.assert_not_called(); t.source.db_set.assert_not_called(); t.b.request.assert_not_called()


def test_changed_line_content_is_reported_without_replacing_the_captured_original(replay):
    t = replay; t.source.items[0].description = 'Changed current item'; t.source.items[0].item_name = 'Changed current item'
    result = t.inspect()
    assert result['status'] == 'DIFFERENT' and 'InvoiceLine' in result['changed_sections']
    assert result['retained_value_sha256'] != result['current_value_sha256'] and t.path.read_bytes() == t.xml


def test_phase_switch_invalid_current_key_and_missing_disk_file_do_not_regenerate_history(replay):
    t = replay; t.change(t.selected, 'custom_private_key', 'NOT A KEY')
    t.change(t.b.company, 'custom_phase_1_or_2', 'Phase-1'); t.runtime.conf['zatca_native_dispatch'] = 0
    t.path.unlink(); t.runtime.get_site_path = Mock(side_effect=AssertionError('No current disk'))
    assert t.inspect()['status'] == 'IDENTICAL'
    t.runtime.get_site_path.assert_not_called(); t.b.request.assert_not_called()


@pytest.mark.parametrize('operation', ['write', 'source-mutation'])
def test_read_only_replay_refuses_builder_writes_or_mutated_source_without_saving(replay, monkeypatch, operation):
    t = replay; render = service.render_current_financial_xml; commits = t.database.commits
    def invalid(doc, *, runtime):
        result = render(doc, runtime=runtime)
        if operation == 'write': runtime.db.set_value(doc.doctype, doc.name, 'docstatus', 2)
        else: doc.grand_total = 0
        return result
    monkeypatch.setattr(service, 'render_current_financial_xml', invalid)
    with pytest.raises(Exception): t.inspect()
    assert t.database.commits == commits and t.runtime.get_doc(t.source.doctype, t.source.name).docstatus == 1


@pytest.mark.parametrize('denial', ['source', 'file', 'page', 'role'])
def test_saved_permissions_precede_financial_replay(replay, monkeypatch, denial):
    t = replay
    builder = Mock(side_effect=AssertionError('No builder before saved ACL'))
    monkeypatch.setattr(service, 'render_current_financial_xml', builder)
    if denial == 'role': t.runtime.get_roles = lambda actor: []
    else:
        dt = {'source': t.source.doctype, 'file': 'File', 'page': 'ZATCA Legacy History Page'}[denial]
        t.runtime.has_permission = lambda doctype, op, *, doc, user, raise_exception=True: doctype != dt
    with pytest.raises(Exception): t.inspect()
    builder.assert_not_called()


def test_source_write_permission_is_not_required_for_this_read_only_comparison(replay):
    t = replay
    t.runtime.has_permission = lambda dt, operation, *, doc, user, raise_exception=True: operation == 'read'
    assert t.inspect()['status'] == 'IDENTICAL'
