"""Real native16 N/A producer and tax omission through current fiscal paths."""

from collections import defaultdict
from decimal import Decimal as D, ROUND_HALF_UP
import json

import pytest

from .test_field_rounding import framework
from .test_calculation_precision import upstream16
from .native_tax_applicability_fixture import applicability_case
from .test_baseline_tax_compatibility import MODULES, input_snapshot
from .test_financial_xml_validation import validate
from zatca_erpgulf.ksa_compliance.account_tax_rates import AccountTaxRateError, index_item_account_rates
from zatca_erpgulf.zatca_erpgulf.financial_xml_validation import FinancialXMLValidationError
from zatca_erpgulf.zatca_erpgulf.pos_financial_xml import PosFinancialError
from zatca_erpgulf.zatca_erpgulf.template_vat_source import DeclaredVatError
from zatca_erpgulf.zatca_erpgulf import historical_financial_xml


def admission(monkeypatch, doc, records, runtime):
    for module in MODULES:
        monkeypatch.setattr(module, 'frappe', runtime)
        monkeypatch.setattr(module, '_', str)
    before = input_snapshot((doc, records))
    try:
        xml = historical_financial_xml.render_current_financial_xml(doc, runtime=runtime)
        validate(xml, doc, records)
        return xml, ()
    except FinancialXMLValidationError as error:
        return None, error.issues
    except PosFinancialError as error:
        assert error.code in ('reconciliation', 'account_amount_mismatch')
        return None, ('pos_'+error.code, error.details)
    except DeclaredVatError as error:
        assert error.code in ('declared_vat_header_reconciliation', 'account_amount_mismatch')
        return None, ('declared_'+error.code, str(error))
    finally:
        assert input_snapshot((doc, records)) == before
        doc.save.assert_not_called()
        doc.db_set.assert_not_called()


@pytest.mark.parametrize('currency', ['SAR', 'USD'])
@pytest.mark.parametrize('family', ['sales', 'pos'])
@pytest.mark.parametrize('inclusive', [False, True])
@pytest.mark.parametrize('discount', ['none', 'net', 'grand'])
@pytest.mark.parametrize('returned', [False, True])
@pytest.mark.parametrize('quantity,rounding', [(1, 'Commercial Rounding'), (3, "Banker's Rounding")])
@pytest.mark.parametrize('rates', [(15, 15), (5, 15), (0, 15), (0, 0)])
@pytest.mark.parametrize('row_round', [False, True])
def test_native_omission_preserves_equivalent_numeric_zero_money_xml_and_holds(
        monkeypatch, upstream16, currency, family, inclusive, discount, returned,
        quantity, rounding, rates, row_round):
    flt = framework(16, upstream16, monkeypatch, rounding).flt
    options = dict(currency=currency, family=family, inclusive=inclusive, discount=discount,
        returned=returned, quantity=quantity, rates=rates, row_round=row_round, invoice_rate=15)
    omitted = applicability_case(flt, **options)
    numeric = applicability_case(flt, **options, inactive=False, other_rate=0)
    assert len(omitted[0].item_wise_tax_details) == 2
    assert len(numeric[0].item_wise_tax_details) == 4
    money = lambda doc: tuple(D(str(doc.get(field))) for field in (
        'net_total', 'grand_total', 'total_taxes_and_charges', 'base_total_taxes_and_charges'))
    assert money(omitted[0]) == money(numeric[0])
    assert tuple(D(str(item.net_amount)) for item in omitted[0].items) == tuple(
        D(str(item.net_amount)) for item in numeric[0].items)
    if discount != 'grand':
        net = D(90 if discount == 'net' else 100)
        sign = -1 if returned else 1
        assert money(omitted[0])[:3] == (
            sign*net*2, sign*(net*2+net*sum(rates)/100), sign*net*sum(rates)/100)
    for doc, _, _ in (omitted, numeric):
        index = index_item_account_rates(doc)
        for i, item in enumerate(doc.items):
            own, other = 'NATIVE-VAT-'+str(i), 'NATIVE-VAT-'+str(1-i)
            assert index.applicable(item, own) and index.rate(item, own) == rates[i]
            assert index.applicable(item, other) is (doc is numeric[0])
            if doc is omitted[0]:
                with pytest.raises(AccountTaxRateError, match='^account_rate_not_applicable$'):
                    index.rate(item, other)
            else:
                assert index.rate(item, other) == 0
    # Exact output and exact hold diagnostics agree; no tolerance, fabricated
    # amount or new acceptance is introduced for native rounding conflicts.
    actual = admission(monkeypatch, *omitted)
    assert actual == admission(monkeypatch, *numeric)
    # Independent cent equations pin the expected holds as well as equality.
    # Two equally permissive renderers must not certify a contradictory source.
    doc = omitted[0]
    cent = lambda value: value.quantize(D('.01'), rounding=ROUND_HALF_UP)
    bases = defaultdict(lambda: D(0))
    account_conflict = False
    for item, rate, tax in zip(doc.items, rates, doc.taxes):
        net = abs(D(str(item.net_amount)))
        bases[rate] += net
        account_conflict |= abs(D(str(tax.tax_amount_after_discount_amount))) != cent(net*rate/100)
    vat = sum((cent(net*rate/100) for rate, net in bases.items()), D(0))
    expected_hold = account_conflict or vat != abs(D(str(doc.total_taxes_and_charges)))
    if not expected_hold and sum(bases.values())+vat != abs(D(str(doc.grand_total))):
        assert discount == 'grand'
        assert sum(bases.values())+vat-abs(D(str(doc.grand_total))) == D('.01')
        original = D(str(doc.total))+sum((D(str(tax.tax_amount)) for tax in doc.taxes
            if not tax.included_in_print_rate), D(0))
        assert original-D(str(doc.discount_amount)) == D(str(doc.grand_total))
    assert bool(actual[1]) is expected_hold


@pytest.mark.parametrize('currency', ['SAR', 'USD'])
@pytest.mark.parametrize('family', ['sales', 'pos'])
@pytest.mark.parametrize('returned', [False, True])
def test_fully_unused_account_is_explicitly_inactive_everywhere_and_monetarily_zero(
        monkeypatch, upstream16, currency, family, returned):
    flt = framework(16, upstream16, monkeypatch, 'Commercial Rounding').flt
    ordinary = applicability_case(flt, currency=currency, family=family, returned=returned)
    unused = applicability_case(flt, currency=currency, family=family, returned=returned, unused=True)
    assert len(unused[0].taxes) == 3 and len(unused[0].item_wise_tax_details) == 2
    for field in ('tax_amount', 'base_tax_amount', 'tax_amount_after_discount_amount',
                  'base_tax_amount_after_discount_amount'):
        assert unused[0].taxes[2].get(field) == 0
    assert admission(monkeypatch, *ordinary) == admission(monkeypatch, *unused)


@pytest.mark.parametrize('family', ['sales', 'pos'])
@pytest.mark.parametrize('fault', [
    'unmarked-missing', 'wrong-sentinel', 'selected-missing', 'empty-table',
    'stale-numeric-map', 'duplicate-detail', 'dangling-detail', 'selected-inactive',
    'malformed-flag', 'foreign-company', 'inactive-money', 'active-component',
])
def test_explained_omission_does_not_weaken_ownership_identity_or_money_guards(
        monkeypatch, upstream16, family, fault):
    flt = framework(16, upstream16, monkeypatch, 'Commercial Rounding').flt
    doc, records, runtime = applicability_case(flt, family=family, inactive=fault != 'active-component')
    first = doc.items[0]
    template = records['Item Tax Template', first.item_tax_template]
    if fault == 'unmarked-missing': first.item_tax_rate = '{}'
    elif fault == 'wrong-sentinel': first.item_tax_rate = '{"NATIVE-VAT-0":15,"NATIVE-VAT-1":"Not Applicable"}'
    elif fault == 'selected-missing':
        doc.item_wise_tax_details.pop(0)
        first.item_tax_rate = '{"NATIVE-VAT-0":"N/A","NATIVE-VAT-1":"N/A"}'
    elif fault == 'empty-table': doc.item_wise_tax_details = []
    elif fault == 'stale-numeric-map': first.item_tax_rate = '{"NATIVE-VAT-0":15,"NATIVE-VAT-1":0}'
    elif fault == 'duplicate-detail': doc.item_wise_tax_details.append(doc.item_wise_tax_details[0])
    elif fault == 'dangling-detail': doc.item_wise_tax_details[0].tax_row = 'FOREIGN-TAX'
    elif fault == 'selected-inactive':
        template.taxes[0].not_applicable = 1
        template.taxes[0].tax_rate = 0
    elif fault == 'malformed-flag': template.taxes[1].not_applicable = 'yes'
    elif fault == 'foreign-company': template.company = 'OTHER-COMPANY'
    elif fault == 'inactive-money':
        # An actually unused account may not conceal a charged monetary row.
        doc, records, runtime = applicability_case(flt, family=family, unused=True)
        doc.taxes[2].tax_amount_after_discount_amount = .01
    else:
        assert fault == 'active-component'
        assert len(doc.item_wise_tax_details) == 4
        assert D(str(doc.total_taxes_and_charges)) == 60
    for module in MODULES:
        monkeypatch.setattr(module, 'frappe', runtime)
        monkeypatch.setattr(module, '_', str)
    before = input_snapshot((doc, records))
    with pytest.raises((FinancialXMLValidationError, PosFinancialError, DeclaredVatError)):
        validate(historical_financial_xml.render_current_financial_xml(doc, runtime=runtime), doc, records)
    assert input_snapshot((doc, records)) == before
    doc.save.assert_not_called(); doc.db_set.assert_not_called()


@pytest.mark.parametrize('currency', ['SAR', 'USD'])
@pytest.mark.parametrize('family', ['sales', 'pos'])
def test_native_unused_account_omits_its_detail_without_becoming_a_zero_vat_source(
        monkeypatch, upstream16, currency, family):
    flt = framework(16, upstream16, monkeypatch, 'Commercial Rounding').flt
    doc, records, runtime = applicability_case(flt, currency=currency, family=family)
    assert abs(D(str(doc.total_taxes_and_charges))) == 30
    assert abs(D(str(doc.grand_total))) == 230
    assert len(doc.item_wise_tax_details) == 2
    assert {(row.item_row, row.tax_row) for row in doc.item_wise_tax_details} == {
        ('ROW-1', 'NATIVE-TAX-0'), ('ROW-2', 'NATIVE-TAX-1')}
    for index, item in enumerate(doc.items):
        observed = json.loads(item.item_tax_rate)
        assert observed['NATIVE-VAT-'+str(index)] == 15
        assert observed['NATIVE-VAT-'+str(1-index)] == 'N/A'
    for module in MODULES:
        monkeypatch.setattr(module, 'frappe', runtime)
        monkeypatch.setattr(module, '_', str)
    before = input_snapshot((doc, records))
    xml = historical_financial_xml.render_current_financial_xml(doc, runtime=runtime)
    validate(xml, doc, records)
    assert input_snapshot((doc, records)) == before
