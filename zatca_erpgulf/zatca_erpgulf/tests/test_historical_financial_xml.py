"""Exact decimal/structure comparison plus the unchanged 240-case baseline."""

from collections import Counter
import copy
from decimal import Decimal, localcontext
import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock
import xml.etree.ElementTree as ET

from lxml import etree
import pytest

from zatca_erpgulf.zatca_erpgulf import historical_financial_xml as core
from zatca_erpgulf.zatca_erpgulf.artifact_evidence import NS
from zatca_erpgulf.zatca_erpgulf.pos_financial_xml import PosFinancialError
from zatca_erpgulf.zatca_erpgulf import createxml, create_xml_final_part, xml_tax_data, posxml, pos_final
from zatca_erpgulf.zatca_erpgulf.tests.test_baseline_tax_compatibility import (
    CASES, MODULES, fixture_data, original_namespaces, render, input_snapshot,
)
from zatca_erpgulf.zatca_erpgulf.tests.test_nonproduction_isolation import fail
from zatca_erpgulf.zatca_erpgulf.tests.test_nonproduction_isolation import Document
from zatca_erpgulf.zatca_erpgulf.tests.test_distributed_invoice_discount import XML_CASES, allocate
from zatca_erpgulf.zatca_erpgulf.tests.test_field_rounding import framework
from zatca_erpgulf.zatca_erpgulf.tests.test_calculation_precision import upstream16


def minimal():
    return ('<Invoice xmlns="'+NS['ubl']+'" xmlns:cac="'+NS['cac']+'" xmlns:cbc="'+NS['cbc']+'">'
        '<cbc:DocumentCurrencyCode>SAR</cbc:DocumentCurrencyCode><cbc:TaxCurrencyCode>SAR</cbc:TaxCurrencyCode>'
        '<cac:TaxTotal><cbc:TaxAmount currencyID="SAR">15.00</cbc:TaxAmount></cac:TaxTotal>'
        '<cac:LegalMonetaryTotal><cbc:TaxInclusiveAmount currencyID="SAR">115.00</cbc:TaxInclusiveAmount></cac:LegalMonetaryTotal>'
        '<cac:InvoiceLine><cbc:ID>1</cbc:ID><cbc:InvoicedQuantity unitCode="PCE">1.000</cbc:InvoicedQuantity>'
        '<cbc:LineExtensionAmount currencyID="SAR">100.00</cbc:LineExtensionAmount>'
        '<cac:TaxTotal><cbc:TaxAmount currencyID="SAR">15.00</cbc:TaxAmount></cac:TaxTotal>'
        '<cac:Item><cbc:Name>عربي &amp; text</cbc:Name></cac:Item>'
        '<cac:Price><cbc:PriceAmount currencyID="SAR">100.00</cbc:PriceAmount></cac:Price>'
        '</cac:InvoiceLine></Invoice>').encode()


def changed(xpath, *, text=None, attribute=None):
    root = etree.fromstring(minimal())
    node = root.xpath(xpath, namespaces=NS)[0]
    if text is not None: node.text = text
    if attribute: node.set(*attribute)
    return etree.tostring(root)


def test_namespace_prefixes_indentation_and_nonfinancial_party_metadata_do_not_change_the_section():
    before = minimal()
    root = etree.fromstring(before)
    etree.SubElement(root, '{'+NS['cbc']+'}Note').text = 'Changed current note'
    current = etree.tostring(root, pretty_print=True).replace(b'cbc:', b'bas:').replace(b'xmlns:cbc=', b'xmlns:bas=')
    result = core.compare_financial_xml(before, current)
    assert result.status == 'IDENTICAL' and not result.changed_sections
    assert result.retained_section_sha256 == result.current_section_sha256


@pytest.mark.parametrize('value', ['100', '+000100.00000', ' 100.0\n'])
def test_only_exact_decimal_equivalence_is_a_formatting_difference(value):
    result = core.compare_financial_xml(minimal(), changed('./cac:InvoiceLine/cbc:LineExtensionAmount', text=value))
    assert result.status == 'VALUE_EQUIVALENT' and not result.changed_sections
    assert result.retained_value_sha256 == result.current_value_sha256
    assert result.retained_section_sha256 != result.current_section_sha256


@pytest.mark.parametrize('xpath,text,attribute,section', [
    ('./cac:TaxTotal/cbc:TaxAmount', '14.99', None, 'TaxTotal'),
    ('./cac:InvoiceLine/cac:TaxTotal/cbc:TaxAmount', '14.99', None, 'InvoiceLine'),
    ('./cac:LegalMonetaryTotal/cbc:TaxInclusiveAmount', '115.01', None, 'LegalMonetaryTotal'),
    ('./cac:InvoiceLine/cbc:InvoicedQuantity', None, ('unitCode', 'KG'), 'InvoiceLine'),
    ('./cac:TaxTotal/cbc:TaxAmount', None, ('currencyID', 'USD'), 'TaxTotal'),
    ('./cbc:DocumentCurrencyCode', 'USD', None, 'DocumentCurrencyCode'),
    ('./cac:InvoiceLine/cac:Item/cbc:Name', 'Different description', None, 'InvoiceLine'),
])
def test_changed_line_tax_currency_quantity_description_or_total_is_not_hidden(xpath, text, attribute, section):
    result = core.compare_financial_xml(minimal(), changed(xpath, text=text, attribute=attribute))
    assert result.status == 'DIFFERENT' and section in result.changed_sections


@pytest.mark.parametrize('value', ['NaN', 'Infinity', '1e2', '1.00000000000000000000000000000000000000000000000000000000000000001', '9'*65])
def test_invalid_or_over_budget_decimal_cannot_be_forgiven_by_the_other_xml(value):
    with pytest.raises(core.HistoricalFinancialError):
        core.compare_financial_xml(minimal(), changed('./cac:TaxTotal/cbc:TaxAmount', text=value))


def test_small_decimal_difference_is_preserved_even_under_a_low_process_precision():
    a = changed('./cac:TaxTotal/cbc:TaxAmount', text='0.123456789012345678901234567890123456789')
    b = changed('./cac:TaxTotal/cbc:TaxAmount', text='0.123456789012345678901234567890123456788')
    with localcontext() as context:
        context.prec = 3
        assert core.compare_financial_xml(a, b).status == 'DIFFERENT'


@pytest.mark.parametrize('fault', ['missing-total', 'missing-currency', 'wrong-namespace', 'unknown-section', 'mixed-text', 'doctype'])
def test_incomplete_or_unrecognized_financial_structure_is_unresolved(fault):
    root = etree.fromstring(minimal())
    if fault == 'missing-total': root.remove(root.find('cac:LegalMonetaryTotal', NS))
    elif fault == 'missing-currency': root.remove(root.find('cbc:DocumentCurrencyCode', NS))
    elif fault == 'wrong-namespace': root[2].tag = '{urn:foreign}TaxTotal'
    elif fault == 'unknown-section': etree.SubElement(root, '{'+NS['cac']+'}OtherMoney')
    elif fault == 'mixed-text': root.find('cac:TaxTotal', NS).text = 'HIDDEN VALUE'
    content = etree.tostring(root)
    if fault == 'doctype': content = b'<!DOCTYPE Invoice [<!ENTITY x "100">]>' + content
    with pytest.raises(Exception): core.compare_financial_xml(minimal(), content)


def test_advance_reference_and_group_order_are_part_of_the_financial_section():
    root = etree.fromstring(minimal())
    reference = etree.SubElement(root.find('cac:InvoiceLine', NS), '{'+NS['cac']+'}DocumentReference')
    etree.SubElement(reference, '{'+NS['cbc']+'}ID').text = 'ADV-1'
    etree.SubElement(reference, '{'+NS['cbc']+'}UUID').text = 'ORIGINAL-ADVANCE-UUID'
    before = etree.tostring(root)
    reference[-1].text = 'OTHER-UUID'
    assert core.compare_financial_xml(before, etree.tostring(root)).changed_sections == ('InvoiceLine',)
    root = etree.fromstring(minimal()); root.append(root[2])
    assert core.compare_financial_xml(minimal(), etree.tostring(root)).changed_sections == ('SectionOrder',)


def test_comment_tail_cannot_hide_a_second_part_of_a_numeric_value():
    current = minimal().replace(b'>15.00<', b'>15.00<!--comment-->1<', 1)
    with pytest.raises(core.HistoricalFinancialError, match='mixed_text'):
        core.compare_financial_xml(minimal(), current)


def complete_fragment(root, currency):
    root = copy.deepcopy(root)
    root.set('xmlns', NS['ubl'])
    for position, (name, value) in enumerate((('DocumentCurrencyCode', currency), ('TaxCurrencyCode', 'SAR'))):
        node = ET.Element('cbc:'+name); node.text = value; root.insert(position, node)
    return ET.tostring(root)


@pytest.fixture(scope='session')
def comparison_report():
    results = []
    yield results
    directory = Path('/tmp/zatca-historical-financial-comparison')
    directory.mkdir(exist_ok=True)
    (directory/'results.json').write_text(json.dumps(dict(
        scope='Simulated financial sections only; no tenant, authority, SDK or print admission.',
        status_counts=dict(Counter(row['status'] for row in results)), cases=results), indent=2)+'\n')


@pytest.mark.parametrize('case', CASES)
@pytest.mark.parametrize('family', ['sales', 'nominal', 'pos'])
@pytest.mark.parametrize('major', [15, 16])
@pytest.mark.parametrize('currency', ['SAR', 'USD'])
@pytest.mark.parametrize('distributed', [False, True])
def test_240_original_financial_sections_against_the_current_canonical_replay(
        monkeypatch, comparison_report, case, family, major, currency, distributed):
    doc, records, has_template = fixture_data(case, major, currency, distributed)
    doc.doctype = 'POS Invoice' if family == 'pos' else 'Sales Invoice'
    doc.custom_zatca_nominal_invoice = int(family == 'nominal')
    def throwing(message, *args, **kwargs):
        if kwargs.get('exc') is not None: raise kwargs['exc']
        fail(message, *args, **kwargs)
    runtime = SimpleNamespace(get_doc=Mock(side_effect=lambda dt, name: records[dt, name]), throw=throwing,
        get_installed_apps=lambda: [], db=SimpleNamespace(commit=Mock(), set_value=Mock()),
        log_error=Mock(), msgprint=Mock())
    for module in MODULES:
        monkeypatch.setattr(module, 'frappe', runtime); monkeypatch.setattr(module, '_', lambda text, *args: text)
    original = original_namespaces(runtime)
    old = dict(discount=original['posxml.py' if family == 'pos' else 'createxml.py'],
        tax=original['pos_final.py' if family == 'pos' and has_template else 'posxml.py' if family == 'pos'
            else 'create_xml_final_part.py' if family == 'nominal' else 'xml_tax_data.py'],
        items=original['pos_final.py' if family == 'pos' else 'create_xml_final_part.py'])
    before = input_snapshot((doc, records))
    retained = complete_fragment(render(doc, has_template, family, old), currency)
    row = dict(case=case, family=family, major=major, currency=currency, distributed=distributed)
    blocked = {'invoice-template-two-taxes', 'item-template-two-taxes', 'zero-then-fifteen', 'fifteen-then-zero'}
    if family == 'pos' and case in blocked:
        with pytest.raises(PosFinancialError): core.render_current_financial_xml(doc, runtime=runtime)
        comparison_report.append(dict(row, status='BLOCKED'))
    else:
        current = core.render_current_financial_xml(doc, runtime=runtime)
        expected = dict(discount=vars(posxml if family == 'pos' else createxml),
            tax=vars(pos_final if family == 'pos' and has_template else posxml if family == 'pos'
                else create_xml_final_part if family == 'nominal' else xml_tax_data),
            items=vars(pos_final if family == 'pos' else create_xml_final_part))
        expected_xml = complete_fragment(render(doc, has_template, family, expected), currency)
        assert core.compare_financial_xml(expected_xml, current).status == 'IDENTICAL'
        result = core.compare_financial_xml(retained, current)
        comparison_report.append(dict(row, status=result.status, changed_sections=result.changed_sections))
        assert result.status in ('IDENTICAL', 'VALUE_EQUIVALENT', 'DIFFERENT')
    assert input_snapshot((doc, records)) == before
    runtime.db.commit.assert_not_called(); runtime.db.set_value.assert_not_called()
    doc.save.assert_not_called(); doc.db_set.assert_not_called()


@pytest.mark.parametrize('major', [15, 16])
@pytest.mark.parametrize('case,has_template', XML_CASES)
@pytest.mark.parametrize('currency', ['SAR', 'USD'])
@pytest.mark.parametrize('doctype', ['Sales Invoice', 'POS Invoice'])
def test_native_net_and_grand_discount_allocations_keep_every_final_cent(
        monkeypatch, upstream16, major, case, has_template, currency, doctype):
    probe = framework(major, upstream16, monkeypatch, setting='Commercial Rounding')
    doc, records = allocate(major, probe.flt, case, currency=currency)
    doc.doctype = doctype
    if not has_template:
        for item in doc.items: item.item_tax_template = ''
    runtime = SimpleNamespace(get_doc=lambda dt, name: records[dt, name], get_installed_apps=lambda: [],
        log_error=Mock(), throw=fail)
    for module in MODULES:
        monkeypatch.setattr(module, 'frappe', runtime); monkeypatch.setattr(module, '_', lambda text, *args: text)
    before = input_snapshot((doc, records))
    content = core.render_current_financial_xml(doc, runtime=runtime)
    root = etree.fromstring(content)
    totals = root.find('cac:LegalMonetaryTotal', NS)
    assert Decimal(totals.find('cbc:TaxExclusiveAmount', NS).text) == Decimal(str(doc.net_total))
    assert Decimal(totals.find('cbc:PayableAmount', NS).text) == Decimal(case[6])
    assert not root.findall('cac:AllowanceCharge', NS)
    assert core.compare_financial_xml(content, content).status == 'IDENTICAL'
    line = root.find('cac:InvoiceLine/cbc:LineExtensionAmount', NS)
    line.text = str(Decimal(line.text) + Decimal('0.01'))
    result = core.compare_financial_xml(content, etree.tostring(root))
    assert result.status == 'DIFFERENT' and result.changed_sections == ('InvoiceLine',)
    assert input_snapshot((doc, records)) == before


@pytest.mark.parametrize('is_return', [False, True])
def test_real_386_reference_lines_keep_both_originals_and_positive_reversal_amounts(monkeypatch, is_return):
    advances = {}
    for name in ('ADV-A', 'ADV-B'):
        # Reference admission now consumes original identity and VAT groups.
        # Supply complete sources; the earlier marker-only fixture cannot prove
        # either. Each 230 original owns the same 115 partial reference as before.
        advance, records, unused = fixture_data('invoice-template-15', 15, 'SAR', False)
        advance.name, advance.docstatus, advance.customer = name, 1, 'CUSTOMER'
        advance.custom_uuid, advance.posting_date, advance.posting_time = 'UUID-'+name, '2026-08-01', '09:05:42'
        advance.is_advance_payment = 1
        advance.meta = SimpleNamespace(has_field=lambda field: field == 'is_advance_payment')
        advances[name] = advance
    sign = -1 if is_return else 1
    doc = Document(company=advance.company, customer='CUSTOMER', currency='SAR', custom_zatca_advance_deduction_details=[
        Document(advance_invoice=name, allocated_total_amount=115*sign,
            allocated_taxable_amount=100*sign, allocated_tax_amount=15*sign) for name in advances])
    runtime = SimpleNamespace(get_doc=lambda dt, name: advances[name] if dt == 'Sales Invoice' else records[dt, name],
        throw=fail, log_error=Mock())
    monkeypatch.setattr(create_xml_final_part, 'frappe', runtime)
    monkeypatch.setattr(create_xml_final_part, 'supports_advance_deduction_schema', lambda source: True)
    def render_references():
        root = ET.fromstring(minimal()); root.set('xmlns:cac', NS['cac']); root.set('xmlns:cbc', NS['cbc'])
        create_xml_final_part._append_direct_advance_reference_lines(root, doc)
        return ET.tostring(root)
    retained = render_references()
    root = etree.fromstring(retained)
    lines = root.findall('cac:InvoiceLine', NS)[1:]
    assert len(lines) == 2
    for line, name in zip(lines, advances):
        reference = line.find('cac:DocumentReference', NS)
        assert reference.find('cbc:ID', NS).text == name and reference.find('cbc:DocumentTypeCode', NS).text == '386'
        assert Decimal(line.find('cac:TaxTotal/cac:TaxSubtotal/cbc:TaxAmount', NS).text) == Decimal('15')
    advances['ADV-B'].custom_uuid = 'CHANGED-ORIGINAL'
    result = core.compare_financial_xml(retained, render_references())
    assert result.status == 'DIFFERENT' and result.changed_sections == ('InvoiceLine',)
    runtime.log_error.assert_not_called()
