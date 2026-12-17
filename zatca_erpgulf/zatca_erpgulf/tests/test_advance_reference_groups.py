"""Declared original VAT groups in actual reference XML and independent admission.

Native raw prices are calculated by pinned15/16; master/schema boundaries are
explicit synthetic services. Nothing is posted, installed, signed or sent.
"""

import copy
from decimal import Decimal, localcontext

from lxml import etree
import pytest

from zatca_erpgulf.zatca_erpgulf import financial_xml_validation as financial, historical_financial_xml
from zatca_erpgulf.zatca_erpgulf.artifact_evidence import NS
from zatca_erpgulf.zatca_erpgulf.tests.test_advance_financial_pipeline import allocate, environment
from zatca_erpgulf.zatca_erpgulf.tests.test_calculation_precision import upstream16
from zatca_erpgulf.zatca_erpgulf.tests.test_field_rounding import framework
from zatca_erpgulf.zatca_erpgulf.tests.test_financial_xml_validation import validate
from zatca_erpgulf.zatca_erpgulf.tests.test_native_financial_calculation import calculate
from zatca_erpgulf.zatca_erpgulf.tests.test_baseline_tax_compatibility import input_snapshot


PATTERNS = ['uniform', 'mixed', 'zero', 'exempt', 'outside', 'four']


def case(monkeypatch, upstream16, major, currency, pattern):
    flt = framework(major, upstream16, monkeypatch, 'Commercial Rounding').flt
    c = environment(monkeypatch, major, flt, currency=currency, party_currency=currency,
        rate='1' if currency == 'SAR' else '3.123456')
    rates = {'uniform': (15, 15), 'mixed': (5, 15), 'zero': (0, 15),
        'exempt': (0, 15), 'outside': (0, 15), 'four': (5, 15, 0, 0)}[pattern]
    advance, records, _ = calculate(major, flt, currency=currency,
        conversion_rate=c.advance.conversion_rate, rates=rates, has_template=pattern != 'uniform')
    for field in ('name', 'customer', 'docstatus', 'is_advance_payment', 'custom_zatca_status',
            'posting_date', 'posting_time', 'custom_uuid', 'cost_center', 'project', 'meta',
            'due_date', 'debit_to', 'party_account_currency', 'against_income_account', 'update_stock',
            'is_internal_transfer', 'update_outstanding_for_self', 'use_company_roundoff_cost_center'):
        setattr(advance, field, getattr(c.advance, field))
    for item in advance.items:
        item.income_account, item.cost_center, item.project = 'DEFERRED', 'COST', None
        item.is_fixed_asset, item.enable_deferred_revenue = False, False
    for tax in advance.taxes: tax.cost_center = 'COST'
    if pattern in ('exempt', 'outside', 'four'):
        item = advance.items[3 if pattern == 'four' else 0]
        template = records['Item Tax Template', item.item_tax_template]
        template.custom_zatca_tax_category = 'Exempted' if pattern != 'outside' else 'Services outside scope of tax / Not subject to VAT'
        template.custom_exemption_reason_code = 'VATEX-SA-29' if pattern != 'outside' else 'VATEX-SA-OOS'
    advance.custom_exemption_reason = 'Synthetic contractual reason'
    c.advance = advance
    c.documents['ADVANCE'] = advance
    c.records.update(records)
    c.records['Sales Invoice', 'ADVANCE'] = advance
    from zatca_erpgulf.zatca_erpgulf.tests.test_advance_financial_pipeline import bind_gl
    bind_gl(advance, c.methods)
    if pattern == 'four':
        doc, _, _ = calculate(major, flt, currency=currency, conversion_rate=advance.conversion_rate,
            rates=(15, 15, 15, 15), has_template=False)
        for field in ('name', 'customer', 'docstatus', 'is_advance_payment', 'meta',
                'party_account_currency', 'debit_to', 'cost_center', 'project', 'posting_date',
                'posting_time', 'due_date', 'update_stock'):
            setattr(doc, field, getattr(c.doc, field))
        c.doc = doc; c.documents['FINAL'] = doc
        bind_gl(doc, c.methods)
    return c


@pytest.mark.parametrize('major', [15, 16])
@pytest.mark.parametrize('currency', ['SAR', 'USD'])
@pytest.mark.parametrize('pattern', PATTERNS)
@pytest.mark.parametrize('fraction', [Decimal('.5'), Decimal('1')])
def test_original_category_rate_reason_groups_keep_native_saved_amounts(
        monkeypatch, upstream16, major, currency, pattern, fraction):
    c = case(monkeypatch, upstream16, major, currency, pattern)
    total = Decimal(str(c.advance.grand_total)) * fraction
    allocate(c, total)
    before = input_snapshot((c.doc, c.advance, c.records))
    content = historical_financial_xml.render_current_financial_xml(c.doc, runtime=c.runtime)
    validate(content, c.doc, c.records)
    root = etree.fromstring(content)
    refs = [node for node in root.findall('cac:InvoiceLine', NS) if node.find('cac:DocumentReference', NS) is not None]
    observed = {(node.find('cac:TaxTotal/cac:TaxSubtotal/cac:TaxCategory/cbc:ID', NS).text,
        node.find('cac:TaxTotal/cac:TaxSubtotal/cac:TaxCategory/cbc:Percent', NS).text):
        (Decimal(node.find('cac:TaxTotal/cac:TaxSubtotal/cbc:TaxableAmount', NS).text),
         Decimal(node.find('cac:TaxTotal/cac:TaxSubtotal/cbc:TaxAmount', NS).text)) for node in refs}
    base = Decimal('100') * fraction
    expected = {'uniform': {('S', '15.00'): (2*base, Decimal('30')*fraction)},
        'mixed': {('S', '5.00'): (base, Decimal('5')*fraction), ('S', '15.00'): (base, Decimal('15')*fraction)},
        'zero': {('Z', '0.00'): (base, Decimal(0)), ('S', '15.00'): (base, Decimal('15')*fraction)},
        'exempt': {('E', '0.00'): (base, Decimal(0)), ('S', '15.00'): (base, Decimal('15')*fraction)},
        'outside': {('O', '0.00'): (base, Decimal(0)), ('S', '15.00'): (base, Decimal('15')*fraction)},
        'four': {('S', '5.00'): (base, Decimal('5')*fraction), ('S', '15.00'): (base, Decimal('15')*fraction),
            ('Z', '0.00'): (base, Decimal(0)), ('E', '0.00'): (base, Decimal(0))}}[pattern]
    assert observed == expected and len(refs) == len(expected)
    assert len({node.find('cbc:ID', NS).text for node in root.findall('cac:InvoiceLine', NS)}) == len(root.findall('cac:InvoiceLine', NS))
    assert {node.find('cac:DocumentReference/cbc:ID', NS).text for node in refs} == {'ADVANCE'}
    if pattern == 'outside':
        assert any(node.find('cac:TaxTotal/cac:TaxSubtotal/cac:TaxCategory/cbc:TaxExemptionReason', NS).text
            == 'Synthetic contractual reason' for node in refs
            if node.find('cac:TaxTotal/cac:TaxSubtotal/cac:TaxCategory/cbc:ID', NS).text == 'O')
    assert input_snapshot((c.doc, c.advance, c.records)) == before
    c.doc.save.assert_not_called(); c.advance.save.assert_not_called()


@pytest.mark.parametrize('major', [15, 16])
def test_tiny_four_group_split_has_no_negative_last_residual(monkeypatch, upstream16, major):
    c = case(monkeypatch, upstream16, major, 'SAR', 'four')
    allocate(c, '.02')
    content = historical_financial_xml.render_current_financial_xml(c.doc, runtime=c.runtime)
    with localcontext() as context:
        context.prec = 3
        financial.advance_reference_groups(c.doc, c.advance, c.doc.custom_zatca_advance_deduction_details[0],
            read_template=lambda dt, name: c.records[dt, name])
        validate(content, c.doc, c.records)
    root = etree.fromstring(content)
    refs = root.xpath('./cac:InvoiceLine[cac:DocumentReference]', namespaces=NS)
    assert [node.find('cac:TaxTotal/cac:TaxSubtotal/cbc:TaxableAmount', NS).text for node in refs] == ['0.01', '0.01']
    assert [node.find('cac:TaxTotal/cac:TaxSubtotal/cac:TaxCategory/cbc:Percent', NS).text for node in refs] == ['5.00', '15.00']


@pytest.mark.parametrize('fault', ['averaged', 'duplicate-group', 'omit-group', 'item-category', 'reason', 'unbound'])
def test_gate_rejects_mathematically_balanced_but_unbound_or_ambiguous_references(monkeypatch, upstream16, fault):
    c = case(monkeypatch, upstream16, 16, 'SAR', 'zero' if fault == 'reason' else 'mixed')
    allocate(c, Decimal(str(c.advance.grand_total))/2)
    root = etree.fromstring(historical_financial_xml.render_current_financial_xml(c.doc, runtime=c.runtime))
    refs = root.xpath('./cac:InvoiceLine[cac:DocumentReference]', namespaces=NS)
    if fault == 'averaged':
        first = refs[0]
        first.find('cac:TaxTotal/cac:TaxSubtotal/cbc:TaxableAmount', NS).text = '100.00'
        first.find('cac:TaxTotal/cac:TaxSubtotal/cbc:TaxAmount', NS).text = '10.00'
        first.find('cac:TaxTotal/cac:TaxSubtotal/cac:TaxCategory/cbc:Percent', NS).text = '10.00'
        first.find('cac:Item/cac:ClassifiedTaxCategory/cbc:Percent', NS).text = '10.00'
        root.remove(refs[1])
    elif fault == 'duplicate-group':
        duplicate = copy.deepcopy(refs[0]); duplicate.find('cbc:ID', NS).text = '1000'; root.append(duplicate)
    elif fault == 'omit-group': root.remove(refs[0])
    elif fault == 'item-category': refs[0].find('cac:Item/cac:ClassifiedTaxCategory/cbc:Percent', NS).text = '15'
    elif fault == 'reason': refs[0].find('cac:TaxTotal/cac:TaxSubtotal/cac:TaxCategory/cbc:TaxExemptionReasonCode', NS).text = 'OTHER'
    with pytest.raises(financial.FinancialXMLValidationError):
        financial.validate_financial_xml(etree.tostring(root), c.doc, company_currency='SAR',
            read_template=lambda dt, name: c.records[dt, name],
            read_advance=None if fault == 'unbound' else lambda name: c.documents[name])


@pytest.mark.parametrize('fault', ['company', 'customer', 'currency', 'draft', 'net-vat-disagreement'])
def test_invalid_original_or_allocation_is_held_without_rewriting_the_source(monkeypatch, upstream16, fault):
    from zatca_erpgulf.zatca_erpgulf.template_vat_source import DeclaredVatError
    c = case(monkeypatch, upstream16, 16, 'SAR', 'mixed')
    allocate(c, 110)
    if fault == 'net-vat-disagreement':
        c.doc.custom_zatca_advance_deduction_details[0].allocated_taxable_amount = 105
        c.doc.custom_zatca_advance_deduction_details[0].allocated_tax_amount = 5
    else:
        field, value = ('docstatus', 0) if fault == 'draft' else (fault, 'OTHER')
        setattr(c.advance, field, value)
    before = input_snapshot((c.doc, c.advance, c.records))
    from zatca_erpgulf.zatca_erpgulf import create_xml_final_part as lines
    import xml.etree.ElementTree as ET
    with pytest.raises(DeclaredVatError) as caught: lines._append_direct_advance_reference_lines(ET.Element('Invoice'), c.doc)
    assert caught.value.code == 'advance_reference_source'
    assert input_snapshot((c.doc, c.advance, c.records)) == before
    c.runtime.log_error.assert_called_once()


@pytest.mark.parametrize('major', [15, 16])
def test_small_component_release_uses_the_same_cent_apportionment_as_references(monkeypatch, upstream16, major):
    from zatca_erpgulf.zatca_erpgulf import advance_deduction
    c = case(monkeypatch, upstream16, major, 'SAR', 'four')
    rows = allocate(c, '.02')
    assert [row['allocated_amount'] for row in rows[0]['income_breakdown']] == [
        Decimal('.01'), Decimal('.01'), Decimal('0'), Decimal('0')]
    # The framework GL-default service remains the explicit fixture boundary.
    from zatca_erpgulf.zatca_erpgulf.tests.test_advance_financial_pipeline import bind_gl
    bind_gl(c.doc, c.methods)
    c.doc.party_account_currency, c.doc.debit_to = 'SAR', 'AR'
    entries = advance_deduction.append_advance_deduction_gl_entries(c.doc, [])
    assert sum(Decimal(str(row.debit_in_transaction_currency)) for row in entries if row.account == 'DEFERRED') == Decimal('.02')
    assert sum(Decimal(str(row.debit)) - Decimal(str(row.credit)) for row in entries) == 0
    assert not any(row.account == 'ROUND' for row in entries)


def test_equal_cent_ties_have_one_stable_source_order_in_xml_and_accounting():
    from zatca_erpgulf.ksa_compliance.money_apportionment import apportion_money
    with localcontext() as context:
        context.prec = 3
        assert apportion_money(Decimal('.01'), [Decimal(1)] * 3) == [Decimal('.01'), Decimal('0'), Decimal('0')]
        assert apportion_money(Decimal('.02'), [Decimal(1)] * 4) == [Decimal('.01'), Decimal('.01'), Decimal('0'), Decimal('0')]


@pytest.mark.parametrize('major', [15, 16])
def test_partial_return_cannot_round_each_original_component_up_independently(monkeypatch, upstream16, major):
    from zatca_erpgulf.zatca_erpgulf import advance_deduction
    from zatca_erpgulf.zatca_erpgulf.tests.test_advance_reversal_budget import return_document
    flt = framework(major, upstream16, monkeypatch, 'Commercial Rounding').flt
    c = case(monkeypatch, upstream16, major, 'USD', 'four')
    allocate(c, '.02')
    c.record_posted(c.doc, advance_deduction.append_advance_deduction_gl_entries(c.doc, []))
    doc = return_document(c, major, flt, total=-.01)
    advance_deduction.validate_sales_invoice_advance_deductions_on_submit(doc)
    components = doc.flags.zatca_direct_advance_rows[0]['income_breakdown']
    assert [row['allocated_amount'] for row in components] == [Decimal('-.01'), Decimal(0), Decimal(0), Decimal(0)]
    entries = advance_deduction.append_advance_deduction_gl_entries(doc, [])
    assert sum(Decimal(str(row.credit_in_transaction_currency)) for row in entries if row.account == 'DEFERRED') == Decimal('.01')
    assert sum(Decimal(str(row.debit)) - Decimal(str(row.credit)) for row in entries) == 0
