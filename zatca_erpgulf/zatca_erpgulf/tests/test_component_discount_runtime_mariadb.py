"""Native discount windows through real entries and private SQL custody.

HTTP is intercepted; no installed Company, authority request or source save.
Original/current account swaps and native larger cash differences must stop
before any retained original, Production ICV advance or transport.
"""

from decimal import Decimal as D
from functools import wraps
import traceback
from lxml import etree
import pytest

from .test_calculation_precision import upstream16
from .test_field_rounding import framework
from .test_component_discount_source import discount_case
from .native_financial_runtime_fixture import bind_financial
from .test_canonical_runtime_mariadb import (
    canonical, case, boundary, materials, connections, isolated_server, tables,
)
from .test_component_financial_runtime_mariadb import MATRIX, exercise_component_runtime
from .test_financial_runtime_admission_mariadb import pytestmark
from zatca_erpgulf.zatca_erpgulf.artifact_evidence import NS
from zatca_erpgulf.ksa_compliance.qr_amounts import phase2_xml_amounts
from zatca_erpgulf.zatca_erpgulf import submission_intent_worker


@pytest.mark.parametrize(('case', 'canonical', 'operation'), MATRIX, indirect=['case', 'canonical'])
@pytest.mark.parametrize('role', ['Charge', 'Allowance'])
@pytest.mark.parametrize('show_discount', [False, True])
@pytest.mark.parametrize('included,fault,has_template', [
    pytest.param(False, None, True, id='item_template-exclusive'),
    pytest.param(True, None, True, id='item_template-inclusive'),
    pytest.param(False, 'before-vat', True, id='item_template-before-vat'),
    pytest.param(True, 'before-vat', True, id='item_template-included-before-vat'),
    pytest.param(False, 'cash-gap', True, id='item_template-cash-gap'),
    pytest.param(False, None, False, id='invoice_default-exclusive'),
    pytest.param(True, None, False, id='invoice_default-inclusive'),
    pytest.param(False, 'before-vat', False, id='invoice_default-before-vat'),
    pytest.param(True, 'before-vat', False, id='invoice_default-included-before-vat')])
def test_native_original_and_current_money_reach_all_entries_without_crossing_failure_boundaries(
        canonical, monkeypatch, upstream16, request, operation, role, show_discount, included, fault, has_template):
    c = canonical
    major = request.node.callspec.params['canonical'][2]
    flt = framework(major, upstream16, monkeypatch, 'Commercial Rounding').flt
    kind, value = ('Actual', 20) if fault == 'cash-gap' else ('On Net Total', 2)
    doc, records, runtime, before = discount_case(monkeypatch, major, flt,
        currency=c.source.currency, family='pos' if c.source.doctype == 'POS Invoice' else 'sales',
        rates=(5, 15) if has_template else (15, 15), has_template=has_template,
        invoice_rate=None if has_template else 15, split_accounts=True, role=role, kind=kind, value=value,
        discount='grand', included=included, line_discount=0 if fault == 'cash-gap' else 10)
    c.company.custom_submit_line_item_discount_to_zatca = int(show_discount)
    if fault == 'before-vat':
        doc.taxes[1].tax_amount = str(D(str(doc.taxes[1].tax_amount))+D('.01'))
        doc.taxes[2].tax_amount = str(D(str(doc.taxes[2].tax_amount))-D('.01'))
    bind_financial(c, monkeypatch, doc, records)
    native_vat = sum((D(str(row.tax_amount_after_discount_amount)) for row in doc.taxes[1:]), D(0))
    net = D(str(doc.net_total))
    component = D(str(doc.taxes[0].tax_amount_after_discount_amount))
    due = D(str(doc.grand_total))
    def assert_content(content):
        root = etree.fromstring(content)
        qr = phase2_xml_amounts(root)
        assert (D(qr.invoice_total), D(qr.vat_total)) == (due, native_vat)
        legal = root.find('cac:LegalMonetaryTotal', NS)
        assert D(legal.find('cbc:LineExtensionAmount', NS).text) == net
        assert D(legal.find('cbc:TaxExclusiveAmount', NS).text) == net+component
        assert D(legal.find('cbc:TaxInclusiveAmount', NS).text) == net+component+native_vat
        adjustment = legal.find('cbc:PayableRoundingAmount', NS)
        assert (D(adjustment.text) if adjustment is not None else D(0)) == due-net-component-native_vat
        for node in root.findall('cac:InvoiceLine/cac:Price', NS):
            assert (node.find('cbc:BaseQuantity', NS) is not None) == show_discount
    failures = []
    if operation == 'worker':
        process = submission_intent_worker._process
        @wraps(process)
        def observed(*args, **kwargs):
            try:
                return process(*args, **kwargs)
            except Exception as error:
                failures.append((type(error).__name__, getattr(error, 'code', ''),
                    [(frame.name, frame.lineno) for frame in traceback.extract_tb(error.__traceback__)[-5:]]))
                raise
        monkeypatch.setattr(submission_intent_worker, '_process', observed)
    try:
        exercise_component_runtime(c, monkeypatch, operation=operation, fault=fault, assert_content=assert_content)
    except AssertionError:
        if failures:
            pytest.fail('Native worker source diagnostics: '+repr(failures))
        raise
