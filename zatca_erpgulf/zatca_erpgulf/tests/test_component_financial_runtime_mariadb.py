"""Declared charges/allowances through real entries and private SQL custody.

HTTP is intercepted; no authority, installed Company or real-site operation.
"""

from decimal import Decimal as D
import inspect
from lxml import etree
import pytest

from .test_calculation_precision import upstream16
from .test_field_rounding import framework
from .native_tax_component_fixture import component_case
from .native_financial_runtime_fixture import bind_financial
from .test_canonical_runtime_mariadb import (
    canonical, case, boundary, materials, connections, isolated_server, tables,
)
from .test_canonical_nonproduction_mariadb import (
    debug_file, legacy_counter_reads, compliance_runtime, run_compliance_button,
)
from .test_legacy_runtime_reuse_mariadb import collection_parent
from .test_financial_runtime_admission_mariadb import pytestmark
from zatca_erpgulf.zatca_erpgulf import native_dispatch, collection_intent, submission_intent_worker
from zatca_erpgulf.zatca_erpgulf.template_vat_source import DeclaredVatError
from zatca_erpgulf.zatca_erpgulf.artifact_evidence import NS
from zatca_erpgulf.ksa_compliance.qr_amounts import phase2_xml_amounts


MATRIX = [((route, 'company', 'Live', True), ('invoice-template-15', currency, major), operation)
    for major in (15, 16) for currency in ('SAR', 'USD') for route in (0, 1)
    for operation in ('ordinary', 'worker', 'debug', 'single', 'all')
    if route == 0 or operation not in ('single', 'all')]


def assert_money(content, role):
    root = etree.fromstring(content)
    net, vat, due = (D(220), D(33), D(253)) if role == 'Charge' else (D(180), D(27), D(207))
    for field, expected in (('LineExtensionAmount', 200), ('TaxExclusiveAmount', net),
            ('TaxInclusiveAmount', due), ('PayableAmount', due)):
        assert D(root.find('cac:LegalMonetaryTotal/cbc:'+field, NS).text) == expected
    assert D(root.find('cac:AllowanceCharge/cbc:Amount', NS).text) == 20
    qr = phase2_xml_amounts(root)
    assert D(qr.invoice_total) == due and D(qr.vat_total) == vat


@pytest.mark.parametrize(('case', 'canonical', 'operation'), MATRIX, indirect=['case', 'canonical'])
@pytest.mark.parametrize('role', ['Charge', 'Allowance'])
@pytest.mark.parametrize('fault', [None, 'classification'])
def test_complete_components_compose_with_ordinary_worker_debug_and_compliance_without_rewriting_source(
        canonical, monkeypatch, upstream16, request, operation, role, fault):
    c = canonical
    major = request.node.callspec.params['canonical'][2]
    flt = framework(major, upstream16, monkeypatch, 'Commercial Rounding').flt
    computed, records, _ = component_case(major, flt, classification=True, role=role,
        currency=c.source.currency, family='pos' if c.source.doctype == 'POS Invoice' else 'sales')
    if fault: computed.taxes[0].custom_zatca_vat_rate = None
    bind_financial(c, monkeypatch, computed, records)
    exercise_component_runtime(c, monkeypatch, operation=operation, fault=fault,
        assert_content=lambda content: assert_money(content, role))


def exercise_component_runtime(c, monkeypatch, *, operation, fault, assert_content):
    """Shared real runtime/custody assertions; only source and XML expectations vary."""
    before = c.runtime.get_doc(c.source.doctype, c.source.name).as_dict()
    content = None
    if operation == 'ordinary':
        if fault:
            with pytest.raises(DeclaredVatError, match='declared VAT'): c.run()
        else: assert c.run()['accepted']
    elif operation == 'worker':
        c.runtime.flags = {}
        c.no_build = lambda *args: pytest.fail('Unused synthetic worker builder')
        with collection_parent(c, monkeypatch):
            permission = c.runtime.has_permission
            c.runtime.has_permission = lambda dt, action, *, doc, user, raise_exception=True: (
                dt == 'Customer' and action == 'read'
                or permission(dt, action, doc=doc, user=user, raise_exception=raise_exception))
            command = collection_intent.register_native_collection(
                c.runtime.get_doc(c.source.doctype, c.source.name), runtime=c.runtime, translate=str, intent='manual')
            c.database.commit()
            result = submission_intent_worker.run_submission_intent(command['request_id'],
                runtime=c.runtime, translate=str, build=lambda source: c.module._process_submitted_invoice(source, bypass_background_check=True))
            assert result['status'] == ('REVIEW' if fault else 'COMPLETE'), result
    elif operation == 'debug':
        legacy_counter_reads(c, monkeypatch)
        module, files = debug_file(c, monkeypatch)
        commits = c.database.commits
        result = inspect.unwrap(module.debug_call)(c.source.name)
        assert result['status'] == ('error' if fault else 'success'), result
        assert len(files) == (0 if fault else 1)
        if not fault: content = files[0].content.encode()
        assert c.database.commits == commits
    else:
        writes = compliance_runtime(c, monkeypatch)
        commits = c.database.commits
        result = run_compliance_button(c, operation)
        count = 1 if operation == 'single' else 6
        assert all(row['status'] == ('FAIL' if fault else 'PASS') for row in result['results']), result
        assert len(result['results']) == len(writes) == count
        assert len(c.compliance_requests) == (0 if fault else count)
        assert all(not path.exists() for path in c.temporary_paths)
        for _, _, root in c.compliance_requests: assert_content(etree.tostring(root))
        assert c.database.commits == commits
    issuing = operation in ('ordinary', 'worker') and not fault
    assert c.head() == ('1' if issuing else '0') and len(c.requests) == int(issuing)
    if issuing:
        original = native_dispatch.read_retained_invoice(c.source.doctype, c.source.name, runtime=c.runtime)
        assert original.accepted and original.original_xml == c.requests[0][2]
        content = original.original_xml
    else:
        assert c.database.sql('SELECT COUNT(*) AS total FROM `tabZATCA Issuance` WHERE chain=%s',
            (c.identifier,), as_dict=True) == [{'total': 0}]
    if content is not None: assert_content(content)
    after = c.runtime.get_doc(c.source.doctype, c.source.name).as_dict()
    for field in ('net_total', 'total_taxes_and_charges', 'grand_total', 'discount_amount'):
        assert after[field] == before[field]
    c.b.request.assert_not_called()
    c.source.save.assert_not_called(); c.source.db_set.assert_not_called()
