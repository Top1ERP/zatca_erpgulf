"""Native final prepayment representation, independently held from issuance.

Canonical financial sections and the independent final gate run locally.
Fixtures supply source/schema/ORM seams, not installed or accepted invoices.
"""

import copy
import csv
from contextlib import contextmanager
from decimal import Decimal as D
from types import SimpleNamespace
from pathlib import Path
import xml.etree.ElementTree as ET

from lxml import etree
import pytest

from .test_calculation_precision import upstream16
from .test_field_rounding import framework
from .native_advance_component_fixture import component_environment
from .test_advance_financial_pipeline import allocate
from .test_baseline_tax_compatibility import input_snapshot
from .test_native_rounding_accounting import amount
from zatca_erpgulf.zatca_erpgulf import historical_financial_xml
from zatca_erpgulf.zatca_erpgulf import financial_xml_validation as financial
from zatca_erpgulf.zatca_erpgulf.component_financial_xml import render_component_section
from zatca_erpgulf.zatca_erpgulf.component_financial_xml import append_component_section
from zatca_erpgulf.ksa_compliance.component_financials import prepare_component_financials
from zatca_erpgulf.zatca_erpgulf.template_vat_source import DeclaredVatError
from zatca_erpgulf.zatca_erpgulf.artifact_evidence import NS
from zatca_erpgulf.ksa_compliance.qr_amounts import phase2_xml_amounts
from zatca_erpgulf.zatca_erpgulf.advance_reference_source import resolve_reference_source
from zatca_erpgulf.zatca_erpgulf.issuing_attempt import ACTIVE


def final_case(monkeypatch, upstream16, *, major=16, currency='SAR', role='Charge',
               kind='Actual', value=20, total=D(115), has_template=True):
    flt = framework(major, upstream16, monkeypatch, 'Commercial Rounding').flt
    c = component_environment(monkeypatch, major, flt, currency=currency,
        rate='1' if currency == 'SAR' else '3.123456', party=currency,
        role=role, kind=kind, value=value, component_target='final', has_template=has_template)
    allocate(c, total)
    # The original has a complete saved single-VAT Phase1 declaration. Current
    # final templates deliberately include different fees, so they cannot
    # classify that original. Use the actual scoped Phase1 source resolver.
    from zatca_erpgulf.zatca_erpgulf import legacy_publication
    monkeypatch.setattr(legacy_publication, 'available', lambda runtime: False)
    c.runtime.session = SimpleNamespace(user='FIXTURE-READER')
    c.runtime.has_permission = lambda dt, operation, *, doc, user, raise_exception=True: True
    def require_runtime(runtime): assert runtime is c.runtime
    c.scope = SimpleNamespace(runtime=c.runtime, company=SimpleNamespace(name=c.doc.company),
        reference_sources={}, require_runtime=require_runtime, observe_record=lambda doc: None,
        observe_query=lambda method, args, kwargs, result: result, prepared_source=c.doc,
        confirm_current=lambda: None, translate=str)
    return c


@contextmanager
def scoped(c):
    token = ACTIVE.set(c.scope)
    try:
        yield
    finally:
        ACTIVE.reset(token)


def validate(content, c):
    return financial.validate_financial_xml(content, c.doc, company_currency='SAR',
        read_template=lambda dt, name: c.records[dt, name],
        read_advance=lambda name: c.documents[name],
        read_reference_source=lambda doc: resolve_reference_source(c.scope, doc))


def prototype(c, root=None):
    """Use actual pure preparation/emission, without public issuance admission.

    Like the original-reference observations, these are unsigned local financial
    fragments. No marker, status, reader or production guard is bypassed.
    """
    if root is None:
        root = ET.Element('Invoice', {'xmlns': NS['ubl'], 'xmlns:cac': NS['cac'], 'xmlns:cbc': NS['cbc']})
        ET.SubElement(root, 'cbc:DocumentCurrencyCode').text = c.doc.currency
        ET.SubElement(root, 'cbc:TaxCurrencyCode').text = 'SAR'
    prepared = prepare_component_financials(c.doc, read_doc=c.runtime.get_doc)
    append_component_section(root, c.doc, prepared, section='complete')
    return ET.tostring(root, encoding='utf-8')


@pytest.mark.parametrize('major', [15, 16])
@pytest.mark.parametrize('currency', ['SAR', 'USD'])
@pytest.mark.parametrize('role', ['Charge', 'Allowance'])
@pytest.mark.parametrize('kind,value', [('Actual', 20), ('On Net Total', 2), ('On Item Quantity', 3)])
@pytest.mark.parametrize('total', [D(115), D(230)])
@pytest.mark.parametrize('has_template', [False, True])
def test_native_adjustments_and_prepayment_have_one_payable_and_original_reference(
        monkeypatch, upstream16, major, currency, role, kind, value, total, has_template):
    c = final_case(monkeypatch, upstream16, major=major, currency=currency,
        role=role, kind=kind, value=value, total=total, has_template=has_template)
    before = input_snapshot((c.doc, c.advance))
    with scoped(c):
        content = prototype(c)
    validate(content, c)
    root = etree.fromstring(content)
    def field(name): return D(root.find('cac:LegalMonetaryTotal/cbc:'+name, NS).text)
    assert field('PrepaidAmount') == total
    assert field('TaxInclusiveAmount') == amount(c.doc.grand_total)
    assert field('PayableAmount') == amount(c.doc.grand_total)-total
    assert field('LineExtensionAmount') == amount(c.doc.net_total)
    ordinary = [node for node in root.findall('cac:InvoiceLine', NS) if node.find('cac:DocumentReference', NS) is None]
    references = [node for node in root.findall('cac:InvoiceLine', NS) if node.find('cac:DocumentReference', NS) is not None]
    assert len(ordinary) == len(c.doc.items) and len(references) == 1
    reference = references[0]
    assert reference.find('cac:DocumentReference/cbc:ID', NS).text == c.advance.name
    assert reference.find('cac:DocumentReference/cbc:UUID', NS).text == c.advance.custom_uuid
    assert reference.find('cac:DocumentReference/cbc:IssueDate', NS).text == c.advance.posting_date
    assert reference.find('cac:DocumentReference/cbc:IssueTime', NS).text == resolve_reference_source(c.scope, c.advance).issue_time
    assert D(reference.find('cac:TaxTotal/cac:TaxSubtotal/cbc:TaxableAmount', NS).text) == total/D('1.15')
    qr = phase2_xml_amounts(root)
    assert D(qr.invoice_total) == field('PayableAmount')
    assert D(qr.vat_total) == amount(c.doc.taxes[1].tax_amount_after_discount_amount)
    with scoped(c):
        assert content == prototype(c)
    assert input_snapshot((c.doc, c.advance)) == before
    c.doc.save.assert_not_called(); c.advance.save.assert_not_called()


@pytest.mark.parametrize('fault', ['identity', 'duplicate', 'sign', 'sum', 'excess', 'pos', 'legacy-copy'])
def test_incomplete_or_unsupported_prepayment_does_not_append_financial_xml(monkeypatch, upstream16, fault):
    c = final_case(monkeypatch, upstream16)
    row = c.doc.custom_zatca_advance_deduction_details[0]
    if fault == 'identity': row.advance_invoice = ''
    elif fault == 'duplicate': c.doc.custom_zatca_advance_deduction_details.append(copy.deepcopy(row))
    elif fault == 'sign':
        for field in ('allocated_total_amount', 'allocated_taxable_amount', 'allocated_tax_amount'):
            setattr(row, field, -getattr(row, field))
    elif fault == 'sum': row.allocated_tax_amount += .01
    elif fault == 'excess':
        row.allocated_total_amount, row.allocated_taxable_amount, row.allocated_tax_amount = 1000, 900, 100
    elif fault == 'pos': c.doc.doctype = 'POS Invoice'
    else: c.doc.custom_advances_copy = [dict(reference_name='LEGACY')]
    root = ET.Element('Invoice')
    with pytest.raises(DeclaredVatError):
        render_component_section(root, c.doc, section='complete', runtime=c.runtime, translate=str)
    assert len(root) == 0


@pytest.mark.parametrize('fault', ['denied', 'source-party', 'missing-original-clock'])
def test_original_read_boundaries_precede_financial_fragment_emission(monkeypatch, upstream16, fault):
    c = final_case(monkeypatch, upstream16)
    if fault == 'denied':
        c.runtime.has_permission = lambda dt, operation, *, doc, user, raise_exception=True: False
    elif fault == 'source-party': c.advance.customer = 'OTHER'
    else: c.advance.posting_time = None
    root = ET.Element('Invoice')
    with scoped(c), pytest.raises((DeclaredVatError, ValueError)):
        prototype(c, root)
    assert len(root) == 0
    c.doc.save.assert_not_called(); c.advance.save.assert_not_called()


@pytest.mark.parametrize('language', ['en', 'ar'])
def test_prepayment_review_displays_one_translation_and_logs_english(monkeypatch, upstream16, language):
    c = final_case(monkeypatch, upstream16)
    c.doc.custom_zatca_advance_deduction_details[0].allocated_tax_amount += .01
    path = Path(__file__).resolve().parents[2]/'translations/ar.csv'
    with path.open(newline='') as stream:
        translations = {row[0]: row[1] for row in csv.reader(stream) if len(row) >= 2}
    review = financial.ADVANCE_REFERENCE_REVIEW
    assert translations[review] != review
    translate = (lambda text: translations.get(text, text)) if language == 'ar' else str
    messages = []
    def throwing(message, *, exc=None, **options):
        messages.append(message)
        raise exc
    c.runtime.throw = throwing
    root = ET.Element('Invoice')
    with pytest.raises(DeclaredVatError):
        render_component_section(root, c.doc, section='complete', runtime=c.runtime, translate=translate)
    assert messages == [translate(review)] and len(root) == 0
    c.runtime.log_error.assert_called_once()
    assert c.runtime.log_error.call_args.kwargs['message'] == 'financial_tax_component_prepayment_amount: '+review


@pytest.mark.parametrize('major', [15, 16])
@pytest.mark.parametrize('role', ['Charge', 'Allowance'])
@pytest.mark.parametrize('kind,value', [('On Net Total', 2), ('On Item Quantity', 3)])
def test_current_final_masters_cannot_classify_an_unscoped_original(monkeypatch, upstream16, major, role, kind, value):
    c = final_case(monkeypatch, upstream16, major=major, role=role, kind=kind, value=value)
    root = ET.Element('Invoice')
    with pytest.raises(DeclaredVatError) as caught:
        prototype(c, root)
    assert caught.value.code == 'advance_reference_source'
    assert len(root) == 0


@pytest.mark.parametrize('entry', ['totals', 'lines', 'complete', 'canonical', 'final-gate'])
def test_public_generation_and_imported_overrides_keep_the_funding_contract_hold(monkeypatch, upstream16, entry):
    c = final_case(monkeypatch, upstream16)
    root = ET.Element('Invoice')
    with scoped(c):
        content = prototype(c)
        validate(content, c)
        with pytest.raises(DeclaredVatError):
            if entry == 'canonical':
                historical_financial_xml.render_current_financial_xml(c.doc, runtime=c.runtime)
            elif entry == 'final-gate':
                from zatca_erpgulf.zatca_erpgulf import financial_xml_gate
                financial_xml_gate._CANONICAL_REQUIRE_FINANCIAL_XML(content, c.scope)
            else:
                render_component_section(root, c.doc, section=entry, runtime=c.runtime, translate=str)
    assert len(root) == 0
    assert 'financial_tax_component_prepayment_contract' in c.runtime.log_error.call_args.kwargs['message']
