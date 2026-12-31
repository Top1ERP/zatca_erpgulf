"""Run pinned native tax calculation, including its real discount recomputation.

No initialized site, ORM, GL or authority is executed.
The complete pinned class is compiled with explicit framework/master boundaries;
its calculation methods are not replaced with manufactured matching VAT totals.
"""

import ast
import copy
from decimal import Decimal
import hashlib
import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import frappe
from frappe.utils import cint
import pytest

from zatca_erpgulf.zatca_erpgulf import historical_financial_xml
from zatca_erpgulf.zatca_erpgulf.financial_xml_validation import FinancialXMLValidationError
from zatca_erpgulf.zatca_erpgulf.pos_financial_xml import PosFinancialError
from zatca_erpgulf.zatca_erpgulf.tests.test_baseline_tax_compatibility import MODULES, fixture_data, input_snapshot
from zatca_erpgulf.zatca_erpgulf.tests.test_calculation_precision import upstream16
from zatca_erpgulf.zatca_erpgulf.tests.test_distributed_invoice_discount import SOURCES, SOURCE_HASHES
from zatca_erpgulf.zatca_erpgulf.tests.test_field_rounding import framework
from zatca_erpgulf.zatca_erpgulf.tests.test_financial_xml_validation import validate
from zatca_erpgulf.zatca_erpgulf.tests.test_nonproduction_isolation import Document, fail


class NativeRecord(Document):
    NUMERIC_FIELDS = {'rate', 'net_rate', 'price_list_rate', 'qty', 'amount', 'net_amount',
        'rate_with_margin', 'discount_amount', 'discount_percentage', 'distributed_discount_amount',
        'tax_amount', 'tax_amount_after_discount_amount', 'total', 'net_total', 'grand_total',
        'total_taxes_and_charges', 'rounding_adjustment', 'rounded_total'}

    def precision(self, field, *args):
        return 6 if field.removeprefix('base_') in ('rate', 'net_rate', 'price_list_rate', 'qty') else 2

    def set(self, field, value):
        setattr(self, field, value)


def controller_class(major, runtime, flt, tax_maps, *, tax_map_reader=None, not_applicable='N/A',
                     tax_validator=None, inclusive_validator=None):
    """Keep every method body and decorator; bind only external dependencies."""
    path = SOURCES[major]
    assert path.is_file(), 'Pinned native tax source is required, never a skipped qualification'
    content = path.read_bytes()
    assert hashlib.sha256(content).hexdigest() == json.loads(SOURCE_HASHES.read_text())[str(major)]['file_sha256']
    names = {'calculate_taxes_and_totals', 'remove_discount', 'remove_margin', 'get_rate_with_margin',
        'ignore_item_wise_tax_details'}
    nodes = [node for node in ast.parse(content).body
        if isinstance(node, (ast.ClassDef, ast.FunctionDef)) and node.name in names]
    def deprecated(*args):
        # Version15 uses a bare decorator;16 supplies deprecation metadata.
        return args[0] if len(args) == 1 and callable(args[0]) else lambda method: method
    namespace = dict(__name__='pinned_native_tax_probe', Document=NativeRecord,
        frappe=runtime, erpnext=SimpleNamespace(get_company_currency=lambda name: 'SAR'),
        flt=flt, cint=cint, json=json, _=str, deprecated=deprecated,
        scrub=lambda value: value.lower().replace(' ', '_'), NOT_APPLICABLE_TAX=not_applicable,
        get_item_tax_map=tax_map_reader or (lambda **kw: json.dumps(tax_maps.get(
            kw['tax_template'] if major == 16 else kw['item_tax_template'], {}))),
        validate_conversion_rate=Mock(), validate_taxes_and_charges=tax_validator or Mock(),
        validate_inclusive_tax=inclusive_validator or Mock(),
        get_qty_in_stock_uom=lambda item: item.qty,
        round_based_on_smallest_currency_fraction=lambda value, currency, precision: flt(value, precision))
    exec(compile(ast.Module(body=nodes, type_ignores=[]), str(path), 'exec'), namespace)
    return namespace['calculate_taxes_and_totals']


def calculate(major, flt, *, inclusive=False, discount='none', rates=(15, 15), currency='SAR',
        row_round=False, returned=False, small=False, has_template=True, quantity=1, family='sales', nominal=False,
        conversion_rate=None, prepare_source=None):
    """Calculate raw item prices, tax rows and native allocated discount twice.

    Explicit boundaries: master tax-map service, source precision, tax-row
    structural validation, Company currency and currency-fraction lookup.
    Item values, inclusive extraction, tax/base conversion, native v16 detail
    error diffusion and post-discount recalculation execute the pinned bodies.
    """
    base, records, _ = fixture_data('invoice-template-15', major, currency, False)
    doc = NativeRecord(**vars(base))
    if conversion_rate is not None:
        doc.conversion_rate = conversion_rate
    doc.doctype = 'Sales Invoice' if family == 'sales' else 'POS Invoice'
    doc.meta = SimpleNamespace(get_field=lambda field: field in ('discount_amount', 'rounded_total')
        or major == 16 and field == 'item_wise_tax_details', get_label=str)
    doc.meta.has_field = doc.meta.get_field
    doc.flags = frappe._dict(ignore_validate=False)
    doc.is_rounded_total_disabled = lambda: True
    doc.custom_zatca_nominal_invoice = int(nominal)
    doc.additional_discount_percentage = 100 if discount == 'full-net' else 0
    doc.discount_amount = 0 if discount == 'none' else 20
    doc.apply_discount_on = 'Grand Total' if discount == 'grand' else 'Net Total'
    doc.is_cash_or_non_trade_discount = 0
    doc.is_return, doc.is_debit_note = int(returned), 0
    doc.return_against = None
    doc.ignore_pricing_rule = 1
    doc.items = []
    tax_maps = {}
    sign = -1 if returned else 1
    doc.discount_amount *= sign
    for index, rate in enumerate(rates, 1):
        price = flt((0.03 if small else 100) * (1 + rate / 100 if inclusive else 1), 2)
        template = 'NATIVE-TEMPLATE-' + str(index)
        item = NativeRecord(**vars(copy.deepcopy(base.items[0])))
        item.name, item.idx, item.item_code = 'ROW-' + str(index), index, 'ITEM-' + str(index)
        item.item_tax_template = template if has_template else ''
        item.doctype, item.qty = doc.doctype + ' Item', sign * quantity
        item.rate = item.price_list_rate = flt(price / quantity, item.precision('rate'))
        item.pricing_rules, item.margin_type, item.margin_rate_or_amount = None, None, 0
        doc.items.append(item)
        tax_maps[template] = {'TAX-ACCOUNT-0': rate}
        records['Item Tax Template', template] = Document(name=template,
            custom_zatca_tax_category='Standard' if rate else 'Zero Rated',
            custom_exemption_reason_code=None if rate else 'VATEX-SA-32',
            taxes=[Document(tax_type='TAX-ACCOUNT-0', tax_rate=rate)])
    tax = NativeRecord(**vars(copy.deepcopy(base.taxes[0])))
    tax.doctype, tax.included_in_print_rate = 'Sales Taxes and Charges', int(inclusive)
    tax.category, tax.row_id = 'Total', ''
    tax.dont_recompute_tax = False
    doc.taxes = [tax]
    records['Sales Taxes and Charges Template', doc.taxes_and_charges].taxes = [tax]
    doc.round_floats_in = lambda owner, fields=None, **kw: [owner.set(field, flt(owner.get(field), owner.precision(field)))
        for field in (fields if fields is not None else tuple(vars(owner)))
        if field.removeprefix('base_') in NativeRecord.NUMERIC_FIELDS
        if field not in kw.get('do_not_round_fields', ()) and isinstance(owner.get(field), (int, float, Decimal))
        and not isinstance(owner.get(field), bool)]
    runtime = SimpleNamespace(_dict=frappe._dict, flags=frappe._dict(
        round_row_wise_tax=row_round, round_off_applicable_accounts=[]), throw=fail,
        get_doc=lambda dt, name: records[dt, name], get_installed_apps=lambda: [], log_error=Mock())
    binding = {} if prepare_source is None else prepare_source(doc, records, runtime, tax_maps)
    cls = controller_class(major, runtime, flt, tax_maps, **binding)
    controller = cls.__new__(cls)
    controller.doc, controller._items = doc, doc.items
    controller.discount_amount_applied = False
    controller.ignore_tax_template_validation = True
    controller._calculate()
    controller.set_discount_amount()
    controller.apply_discount_amount()
    # This is the saved physical-row projection only. Native16 generated every
    # rate/amount above; no VAT amount is supplied by the test after calculation.
    if major == 16:
        doc.item_wise_tax_details = [Document(item_row=row.item.name, tax_row=row.tax.name,
            rate=row.rate, amount=row.amount, taxable_amount=row.taxable_amount)
            for row in doc._item_wise_tax_details]
    return doc, records, runtime


@pytest.fixture(scope='session')
def native_report():
    rows = []
    yield rows
    Path('/tmp/zatca-axis3-native-financial-payable.json').write_text(json.dumps(rows, indent=2) + '\n')


@pytest.mark.parametrize('major', [15, 16])
@pytest.mark.parametrize('inclusive', [False, True])
@pytest.mark.parametrize('discount', ['none', 'net', 'grand'])
@pytest.mark.parametrize('currency', ['SAR', 'USD'])
@pytest.mark.parametrize('row_round', [False, True])
@pytest.mark.parametrize('returned', [False, True])
@pytest.mark.parametrize('rates,has_template', [((15, 15), False), ((15, 15), True), ((5, 15), True), ((0, 15), True)])
@pytest.mark.parametrize('quantity', [1, 3])
@pytest.mark.parametrize('family', ['sales', 'pos'])
@pytest.mark.parametrize('rounding', ['Commercial Rounding', "Banker's Rounding"])
def test_native_tax_recomputation_drives_actual_source_admission(monkeypatch, upstream16, native_report, major,
        inclusive, discount, currency, row_round, returned, rates, has_template, quantity, family, rounding):
    flt = framework(major, upstream16, monkeypatch, rounding).flt
    doc, records, runtime = calculate(major, flt, inclusive=inclusive, discount=discount,
        rates=rates, currency=currency, row_round=row_round, returned=returned,
        has_template=has_template, quantity=quantity, family=family)
    for module in MODULES:
        monkeypatch.setattr(module, 'frappe', runtime)
        monkeypatch.setattr(module, '_', str)
    before = input_snapshot((doc, records))
    # Independent reviewed literals for the fixed raw prices/discount. Neither
    # the current fiscal builder nor its validator establishes these expected
    # native values. Grand Total error diffusion can preserve a grand total
    # that differs from the sum of already rounded final nets and VAT.
    grand = {
        (15, 15): (('91.30', '91.31'), '27.40' if row_round else '27.39', '210.00'),
        (5, 15): (('90.91', '90.91'), '18.19' if row_round else '18.18', '200.00'),
        (0, 15): (('90.70', '90.70'), '13.60' if rounding == "Banker's Rounding" else '13.61', '195.00'),
    }
    if discount == 'grand':
        nets, vat, gross = grand[rates]
    else:
        net = Decimal('90.00' if discount == 'net' else '100.00')
        vat = net * sum(rates) / 100
        nets, gross = (net, net), net * 2 + vat
    assert tuple(abs(Decimal(str(item.net_amount))) for item in doc.items) == tuple(map(Decimal, nets))
    assert abs(Decimal(str(doc.total_taxes_and_charges))) == Decimal(vat)
    assert abs(Decimal(str(doc.grand_total))) == Decimal(gross)
    try:
        content = historical_financial_xml.render_current_financial_xml(doc, runtime=runtime)
        validate(content, doc, records)
        issues = ()
    except FinancialXMLValidationError as error:
        issues = error.issues
    except PosFinancialError as error:
        assert family == 'pos' and error.code == 'reconciliation'
        issues = ('pos_' + error.code,)
    expected_hold = discount == 'grand' and (
        rates == (15, 15) and row_round or rates == (5, 15) and not row_round
        or rates == (0, 15) and rounding == "Banker's Rounding")
    assert bool(issues) is expected_hold
    if expected_hold and family == 'sales':
        expected = set()
        if (rates == (15, 15) or rates == (5, 15) and not row_round
                or rates == (0, 15) and rounding == "Banker's Rounding"):
            expected.update(('financial_account_reconciliation', 'financial_document_vat'))
            if currency == 'SAR': expected.add('financial_accounting_vat')
        if rates != (15, 15): expected.add('financial_document_gross')
        assert {issue.split(':')[0] for issue in issues} == expected
    native_report.append(dict(major=major, inclusive=inclusive, discount=discount, currency=currency,
        row_round=row_round, returned=returned, rates=rates, has_template=has_template, quantity=quantity,
        family=family, rounding=rounding, issues=issues,
        nets=[str(item.net_amount) for item in doc.items], vat=str(doc.total_taxes_and_charges),
        sar_vat=str(doc.base_total_taxes_and_charges), gross=str(doc.grand_total)))
    assert input_snapshot((doc, records)) == before
    doc.save.assert_not_called(); doc.db_set.assert_not_called()


@pytest.mark.parametrize('major', [15, 16])
@pytest.mark.parametrize('currency', ['SAR', 'USD'])
@pytest.mark.parametrize('row_round', [False, True])
@pytest.mark.parametrize('family', ['sales', 'pos'])
def test_native_small_line_rounding_is_not_replaced_with_a_manufactured_matching_header(
        monkeypatch, upstream16, major, currency, row_round, family):
    flt = framework(major, upstream16, monkeypatch, 'Commercial Rounding').flt
    doc, records, runtime = calculate(major, flt, small=True, rates=(15, 15, 15),
        currency=currency, row_round=row_round, family=family)
    assert Decimal(str(doc.net_total)) == Decimal('.09')
    assert Decimal(str(doc.total_taxes_and_charges)) == Decimal('0' if row_round else '.01')
    assert Decimal(str(doc.grand_total)) == Decimal('.09' if row_round else '.10')
    for module in MODULES:
        monkeypatch.setattr(module, 'frappe', runtime)
        monkeypatch.setattr(module, '_', str)
    before = input_snapshot((doc, records))
    if row_round:
        expected = FinancialXMLValidationError if family == 'sales' else PosFinancialError
        with pytest.raises(expected):
            validate(historical_financial_xml.render_current_financial_xml(doc, runtime=runtime), doc, records)
    else:
        validate(historical_financial_xml.render_current_financial_xml(doc, runtime=runtime), doc, records)
    assert input_snapshot((doc, records)) == before


@pytest.mark.parametrize('major', [15, 16])
@pytest.mark.parametrize('currency', ['SAR', 'USD'])
@pytest.mark.parametrize('inclusive', [False, True])
@pytest.mark.parametrize('has_template', [False, True])
@pytest.mark.parametrize('returned', [False, True])
def test_native_nominal_flag_does_not_make_a_hundred_percent_discount_a_taxable_valuation(
        monkeypatch, upstream16, major, currency, inclusive, has_template, returned):
    flt = framework(major, upstream16, monkeypatch, 'Commercial Rounding').flt
    ordinary, _, _ = calculate(major, flt, currency=currency, inclusive=inclusive, has_template=has_template, returned=returned)
    nominal, records, runtime = calculate(major, flt, currency=currency, inclusive=inclusive, has_template=has_template, nominal=True, returned=returned)
    free, free_records, free_runtime = calculate(major, flt, currency=currency, inclusive=inclusive,
        has_template=has_template, nominal=True, discount='full-net', returned=returned)
    amounts = lambda doc: tuple(Decimal(str(doc.get(field))) for field in
        ('net_total', 'total_taxes_and_charges', 'grand_total'))
    sign = -1 if returned else 1
    assert amounts(ordinary) == amounts(nominal) == tuple(Decimal(value) * sign for value in ('200', '30', '230'))
    assert amounts(free) == (Decimal('0'), Decimal('0'), Decimal('0'))
    assert free.additional_discount_percentage == 100
    for module in MODULES:
        monkeypatch.setattr(module, 'frappe', runtime)
        monkeypatch.setattr(module, '_', str)
    before = input_snapshot((nominal, records))
    content = historical_financial_xml.render_current_financial_xml(nominal, runtime=runtime)
    validate(content, nominal, records)
    assert content == historical_financial_xml.render_current_financial_xml(ordinary, runtime=runtime)
    assert input_snapshot((nominal, records)) == before
    for module in MODULES:
        monkeypatch.setattr(module, 'frappe', free_runtime)
    before = input_snapshot((free, free_records))
    with pytest.raises(FinancialXMLValidationError, match='financial_nominal_valuation_missing'):
        validate(historical_financial_xml.render_current_financial_xml(free, runtime=free_runtime), free, free_records)
    assert input_snapshot((free, free_records)) == before

