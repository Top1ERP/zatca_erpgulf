"""Exclusive native pricing through shared component XML and final source gate.

Raw rate/list/discount inputs precede the pinned full native recomputation.
No installed posting, pricing-rule discovery, SDK or authority acceptance.
"""

from decimal import Decimal as D
from lxml import etree
import pytest

from .test_calculation_precision import upstream16
from .test_field_rounding import framework
from .test_baseline_tax_compatibility import MODULES, input_snapshot
from .native_component_allocation_fixture import prepare_allocated_components
from .test_native_financial_calculation import calculate
from .test_financial_xml_validation import validate
from zatca_erpgulf.ksa_compliance.component_financials import ComponentFinancialError, prepare_component_financials
from zatca_erpgulf.zatca_erpgulf import historical_financial_xml
from zatca_erpgulf.zatca_erpgulf.financial_xml_validation import FinancialXMLValidationError
from zatca_erpgulf.zatca_erpgulf.artifact_evidence import NS
from zatca_erpgulf.ksa_compliance.qr_amounts import phase2_xml_amounts


def priced_case(major, flt, *, allocation=True, has_template=True, line_discount=0,
        kind='Actual', value=20, **options):
    rates = (5, 15) if allocation and has_template else (15, 15)
    source = prepare_allocated_components(major=major, allocation=allocation,
        split_accounts=allocation, rates=rates, role=options.pop('role', 'Charge'), kind=kind, value=value)
    def prepare(doc, records, runtime, maps):
        bindings = source(doc, records, runtime, maps)
        for item in doc.items:
            item.rate_with_margin = item.price_list_rate
            item.rate = flt(item.price_list_rate*(1-line_discount/100), item.precision('rate'))
            item.discount_percentage = line_discount
            item.discount_amount = flt(item.price_list_rate-item.rate, item.precision('discount_amount'))
        return bindings
    return calculate(major, flt, rates=rates, has_template=has_template, prepare_source=prepare, **options)


def bind(monkeypatch, runtime):
    for module in MODULES:
        monkeypatch.setattr(module, 'frappe', runtime)
        monkeypatch.setattr(module, '_', str)


@pytest.mark.parametrize('major', [15, 16])
@pytest.mark.parametrize('family', ['sales', 'pos'])
@pytest.mark.parametrize('currency', ['SAR', 'USD'])
@pytest.mark.parametrize('role', ['Charge', 'Allowance'])
@pytest.mark.parametrize('allocation', [False, True])
@pytest.mark.parametrize('has_template', [False, True])
@pytest.mark.parametrize('quantity', [1, 3])
@pytest.mark.parametrize('line_discount', [0, 10])
@pytest.mark.parametrize('discount', ['none', 'net'])
@pytest.mark.parametrize('returned', [False, True])
def test_exclusive_native_gross_presentation_preserves_every_monetary_total(
        monkeypatch, upstream16, major, family, currency, role, allocation, has_template,
        quantity, line_discount, discount, returned):
    flt = framework(major, upstream16, monkeypatch, 'Commercial Rounding').flt
    doc, records, runtime = priced_case(major, flt, family=family, currency=currency, role=role,
        allocation=allocation, has_template=has_template, quantity=quantity,
        line_discount=line_discount, discount=discount, returned=returned)
    bind(monkeypatch, runtime)
    company = records['Company', doc.company]
    company.custom_submit_line_item_discount_to_zatca = 0
    previous = historical_financial_xml.render_current_financial_xml(doc, runtime=runtime)
    validate(previous, doc, records)
    company.custom_submit_line_item_discount_to_zatca = 1
    before = input_snapshot((doc, records))
    content = historical_financial_xml.render_current_financial_xml(doc, runtime=runtime)
    validate(content, doc, records)
    left, right = etree.fromstring(previous), etree.fromstring(content)
    for path in ('cac:LegalMonetaryTotal', 'cac:TaxTotal', 'cac:AllowanceCharge'):
        assert [etree.tostring(node) for node in left.findall(path, NS)] == [
            etree.tostring(node) for node in right.findall(path, NS)]
    assert phase2_xml_amounts(left) == phase2_xml_amounts(right)
    for item, node, old in zip(doc.items, right.findall('cac:InvoiceLine', NS), left.findall('cac:InvoiceLine', NS)):
        for path in ('cbc:LineExtensionAmount', 'cac:TaxTotal'):
            assert etree.tostring(node.find(path, NS)) == etree.tostring(old.find(path, NS))
        price = node.find('cac:Price', NS)
        net = D(price.find('cbc:PriceAmount', NS).text)
        assert net == abs(D(str(item.net_rate)))
        assert price.find('cbc:BaseQuantity', NS).text == '1'
        gross = abs(D(str(item.rate_with_margin or item.price_list_rate or item.rate)))
        allowance = price.find('cac:AllowanceCharge', NS)
        assert (allowance is not None) == (gross > net)
        if allowance is not None:
            assert D(allowance.find('cbc:BaseAmount', NS).text) == gross
            assert D(allowance.find('cbc:Amount', NS).text) == gross-net
    assert input_snapshot((doc, records)) == before
    doc.save.assert_not_called(); doc.db_set.assert_not_called()


@pytest.mark.parametrize('fault', ['amount', 'rate', 'net-rate', 'header-discount',
    'header-total', 'gross', 'inclusive', 'grand', 'negative-rate', 'negative-net-rate', 'negative-gross'])
def test_unproved_price_source_is_not_repaired(monkeypatch, upstream16, fault):
    flt = framework(16, upstream16, monkeypatch, 'Commercial Rounding').flt
    doc, records, runtime = priced_case(16, flt)
    records['Company', doc.company].custom_submit_line_item_discount_to_zatca = 1
    item = doc.items[0]
    if fault == 'amount': item.amount += .01
    elif fault == 'rate': item.rate += 1
    elif fault == 'net-rate': item.net_rate += .01
    elif fault == 'header-discount': doc.discount_amount = 1
    elif fault == 'header-total': doc.total += 1
    elif fault == 'gross': item.rate_with_margin = 1
    elif fault == 'inclusive': doc.taxes[1].included_in_print_rate = 1
    elif fault == 'grand': doc.discount_amount, doc.apply_discount_on = 1, 'Grand Total'
    elif fault == 'negative-rate': item.rate = -100
    elif fault == 'negative-net-rate': item.net_rate = -100
    elif fault == 'negative-gross': item.rate_with_margin = -100
    before = input_snapshot((doc, records))
    with pytest.raises(ComponentFinancialError):
        prepare_component_financials(doc, read_doc=lambda dt, name: records[dt, name])
    assert input_snapshot((doc, records)) == before


@pytest.mark.parametrize('fault', ['gross-and-discount', 'drop', 'price-and-quantity', 'zero-discount'])
def test_final_gate_binds_price_presentation_to_source_beyond_self_consistent_arithmetic(
        monkeypatch, upstream16, fault):
    flt = framework(16, upstream16, monkeypatch, 'Commercial Rounding').flt
    doc, records, runtime = priced_case(16, flt, line_discount=10)
    records['Company', doc.company].custom_submit_line_item_discount_to_zatca = 1
    bind(monkeypatch, runtime)
    content = historical_financial_xml.render_current_financial_xml(doc, runtime=runtime)
    root = etree.fromstring(content)
    price = root.find('cac:InvoiceLine/cac:Price', NS)
    allowance = price.find('cac:AllowanceCharge', NS)
    if fault == 'gross-and-discount':
        for tag in ('cbc:Amount', 'cbc:BaseAmount'):
            child = allowance.find(tag, NS)
            child.text = str(D(child.text)+1)
    elif fault == 'drop': price.remove(allowance)
    elif fault == 'price-and-quantity':
        price.find('cbc:PriceAmount', NS).text = '180'
        price.find('cbc:BaseQuantity', NS).text = '2'
        allowance.find('cbc:BaseAmount', NS).text = '190'
    else:
        allowance.find('cbc:Amount', NS).text = '0'
        allowance.find('cbc:BaseAmount', NS).text = '90'
    before = input_snapshot((doc, records))
    with pytest.raises(FinancialXMLValidationError): validate(etree.tostring(root), doc, records)
    assert input_snapshot((doc, records)) == before


def test_disabled_presentation_keeps_raw_margin_inactive_and_active_margin_owns_precedence(monkeypatch, upstream16):
    flt = framework(16, upstream16, monkeypatch, 'Commercial Rounding').flt
    doc, records, runtime = priced_case(16, flt)
    bind(monkeypatch, runtime)
    company = records['Company', doc.company]
    company.custom_submit_line_item_discount_to_zatca = 0
    expected = historical_financial_xml.render_current_financial_xml(doc, runtime=runtime)
    doc.items[0].rate_with_margin = 'NaN'
    assert historical_financial_xml.render_current_financial_xml(doc, runtime=runtime) == expected
    doc.items[0].rate_with_margin = 100
    doc.items[0].price_list_rate = 'INACTIVE'
    company.custom_submit_line_item_discount_to_zatca = 1
    validate(historical_financial_xml.render_current_financial_xml(doc, runtime=runtime), doc, records)


@pytest.mark.parametrize('major', [15, 16])
@pytest.mark.parametrize('role', ['Charge', 'Allowance'])
@pytest.mark.parametrize('kind,value', [('On Net Total', 2), ('On Item Quantity', 3)])
def test_source_unit_presentation_does_not_depend_on_the_exclusive_fee_basis(
        monkeypatch, upstream16, major, role, kind, value):
    flt = framework(major, upstream16, monkeypatch, 'Commercial Rounding').flt
    doc, records, runtime = priced_case(major, flt, currency='USD', quantity=3,
        line_discount=10, discount='net', role=role, kind=kind, value=value)
    records['Company', doc.company].custom_submit_line_item_discount_to_zatca = 1
    bind(monkeypatch, runtime)
    before = input_snapshot((doc, records))
    content = historical_financial_xml.render_current_financial_xml(doc, runtime=runtime)
    validate(content, doc, records)
    assert input_snapshot((doc, records)) == before


@pytest.mark.parametrize('stored_share', [0, 1, -1, 999])
def test_stored_share_metadata_does_not_replace_or_discount_the_final_net_again(
        monkeypatch, upstream16, stored_share):
    flt = framework(16, upstream16, monkeypatch, 'Commercial Rounding').flt
    doc, records, runtime = priced_case(16, flt, line_discount=10, discount='net')
    records['Company', doc.company].custom_submit_line_item_discount_to_zatca = 1
    bind(monkeypatch, runtime)
    expected = historical_financial_xml.render_current_financial_xml(doc, runtime=runtime)
    for item in doc.items:
        item.distributed_discount_amount = stored_share
    snapshot = input_snapshot((doc, records))
    content = historical_financial_xml.render_current_financial_xml(doc, runtime=runtime)
    assert content == expected
    validate(content, doc, records)
    assert input_snapshot((doc, records)) == snapshot
