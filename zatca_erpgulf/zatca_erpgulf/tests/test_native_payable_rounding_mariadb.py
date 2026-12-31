"""Source-proved payable cents through real entries, with owned SQL and no egress."""

from decimal import Decimal as D
from functools import wraps
import inspect
import traceback

from lxml import etree
import pytest

from .test_calculation_precision import upstream16
from .test_field_rounding import framework
from .test_native_financial_calculation import calculate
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
from zatca_erpgulf.zatca_erpgulf.pos_financial_xml import PosFinancialError
from zatca_erpgulf.zatca_erpgulf.artifact_evidence import NS
from zatca_erpgulf.ksa_compliance.qr_amounts import phase2_xml_amounts


MATRIX = [((route, 'company', 'Live', True), ('invoice-template-15', currency, major), operation)
    for major in (15, 16) for currency in ('SAR', 'USD') for route in (0, 1)
    for operation in ('ordinary', 'worker', 'debug', 'single', 'all')
    if route == 0 or operation not in ('single', 'all')]


def assert_money(content):
    root = etree.fromstring(content)
    for field, expected in (('TaxExclusiveAmount', '181.82'), ('TaxInclusiveAmount', '200.01'),
                            ('PayableRoundingAmount', '-0.01'), ('PayableAmount', '200.00')):
        assert D(root.find('cac:LegalMonetaryTotal/cbc:'+field, NS).text) == D(expected)
    qr = phase2_xml_amounts(root)
    assert D(qr.invoice_total) == 200 and D(qr.vat_total) == D('18.19')


@pytest.mark.parametrize(('case', 'canonical', 'operation'), MATRIX, indirect=['case', 'canonical'])
@pytest.mark.parametrize('fault', [None, 'original-total', 'vat'])
def test_native_payable_bridge_is_shared_and_invalid_sources_never_acquire_production_custody(
        canonical, monkeypatch, upstream16, request, operation, fault):
    c = canonical
    major = request.node.callspec.params['canonical'][2]
    family = 'pos' if c.source.doctype == 'POS Invoice' else 'sales'
    flt = framework(major, upstream16, monkeypatch, 'Commercial Rounding').flt
    computed, records, _ = calculate(major, flt, currency=c.source.currency, family=family,
        rates=(5, 15), discount='grand', row_round=fault != 'vat', inclusive=True, quantity=3)
    bind_financial(c, monkeypatch, computed, records)
    if fault == 'original-total': c.source.total += .01
    before = c.runtime.get_doc(c.source.doctype, c.source.name).as_dict()
    assert D(str(before['grand_total'])) == 200
    content = None
    if operation == 'ordinary':
        if fault:
            with pytest.raises((DeclaredVatError, PosFinancialError)):
                c.run()
        else:
            assert c.run()['accepted']
    elif operation == 'worker':
        c.runtime.flags = {}
        c.no_build = lambda *args: pytest.fail('Unused synthetic worker builder')
        failures = []
        process = submission_intent_worker._process
        @wraps(process)
        def observed(*args, **options):
            try:
                return process(*args, **options)
            except Exception as error:
                failures.append((type(error).__name__, getattr(error, 'code', ''),
                    str(error), [(frame.name, frame.lineno) for frame in traceback.extract_tb(error.__traceback__)[-5:]]))
                raise
        monkeypatch.setattr(submission_intent_worker, '_process', observed)
        with collection_parent(c, monkeypatch):
            permission = c.runtime.has_permission
            c.runtime.has_permission = lambda dt, action, *, doc, user, raise_exception=True: (
                dt == 'Customer' and action == 'read'
                or permission(dt, action, doc=doc, user=user, raise_exception=raise_exception))
            command = collection_intent.register_native_collection(
                c.runtime.get_doc(c.source.doctype, c.source.name), runtime=c.runtime, translate=str, intent='manual')
            c.database.commit()
            result = submission_intent_worker.run_submission_intent(command['request_id'],
                runtime=c.runtime, translate=str, build=lambda source: c.module._process_submitted_invoice(
                    source, bypass_background_check=True))
            assert result['status'] == ('REVIEW' if fault else 'COMPLETE'), (result, failures)
    elif operation == 'debug':
        legacy_counter_reads(c, monkeypatch)
        module, files = debug_file(c, monkeypatch)
        commits = c.database.commits
        result = inspect.unwrap(module.debug_call)(c.source.name)
        assert result['status'] == ('error' if fault else 'success'), result
        assert len(files) == (0 if fault else 1)
        if not fault: content = files[0].content.encode('utf-8')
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
        for _, _, root in c.compliance_requests:
            assert_money(etree.tostring(root))
        assert c.database.commits == commits
    issuing = operation in ('ordinary', 'worker') and not fault
    assert c.head() == ('1' if issuing else '0')
    assert len(c.requests) == (1 if issuing else 0)
    if issuing:
        original = native_dispatch.read_retained_invoice(c.source.doctype, c.source.name, runtime=c.runtime)
        assert original.accepted and original.original_xml == c.requests[0][2]
        content = original.original_xml
    else:
        # Compliance retains its caller's test-counter transaction. A raw
        # read-only absence query must not start a separate worker transaction.
        assert c.database.sql('SELECT COUNT(*) AS total FROM `tabZATCA Issuance` WHERE chain=%s',
            (c.identifier,), as_dict=True) == [{'total': 0}]
    if content is not None: assert_money(content)
    current = c.runtime.get_doc(c.source.doctype, c.source.name)
    for field in ('net_total', 'total_taxes_and_charges', 'grand_total', 'discount_amount'):
        assert current.get(field) == before[field]
    c.b.request.assert_not_called()
    c.source.save.assert_not_called(); c.source.db_set.assert_not_called()
