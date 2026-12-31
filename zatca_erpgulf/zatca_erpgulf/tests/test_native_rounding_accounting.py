"""Join native discount residuals to real monetary GL and payment-ledger bodies.

Source calculation, GL rounding and PLE mapping execute pinned native bodies.
Masters/ORM remain owned services; no installed posting, SQL or API is used.
Application admission now joins the proved payable representation. Financial
adoption, installed accounting and authority acceptance remain separate gates.
"""

from collections import defaultdict
from decimal import Decimal as D, ROUND_HALF_UP

import pytest

from .test_calculation_precision import upstream16
from .test_field_rounding import framework
from .test_advance_financial_pipeline import environment
from .test_baseline_tax_compatibility import input_snapshot
from .test_baseline_tax_compatibility import MODULES
from .test_native_financial_calculation import calculate
from .test_financial_xml_validation import validate
from zatca_erpgulf.zatca_erpgulf import historical_financial_xml
from zatca_erpgulf.zatca_erpgulf.financial_xml_validation import FinancialXMLValidationError
from zatca_erpgulf.ksa_compliance.qr_amounts import phase2_xml_amounts
from zatca_erpgulf.zatca_erpgulf.artifact_evidence import NS
from lxml import etree


SCENARIOS = [
    ((5, 15), True, 'Commercial Rounding', '18.19', '18.19', '200.00', 'payable'),
    ((0, 15), False, 'Commercial Rounding', '13.61', '13.61', '195.00', 'payable'),
    ((15, 15), True, 'Commercial Rounding', '27.40', '27.39', '210.00', 'vat'),
    ((0, 15), False, "Banker's Rounding", '13.60', '13.61', '195.00', 'vat'),
    ((15, 15), False, 'Commercial Rounding', '27.39', '27.39', '210.00', 'unchanged'),
]


def amount(value):
    return D(str(value or 0)).quantize(D('.01'), rounding=ROUND_HALF_UP)


def vector(rows, account, unit=''):
    return sum((amount(row.get('debit'+unit))-amount(row.get('credit'+unit))
        for row in rows if row.account == account), D(0))


@pytest.mark.parametrize('major', [15, 16])
@pytest.mark.parametrize('currency,rate', [('SAR', '1'), ('USD', '3.75')])
@pytest.mark.parametrize('inclusive', [False, True])
@pytest.mark.parametrize('returned', [False, True])
@pytest.mark.parametrize('rates,row_round,rounding,native_vat,group_vat,gross,decision', SCENARIOS)
def test_native_discount_residual_has_distinct_vat_payable_and_recorded_roundoff_ownership(
        monkeypatch, upstream16, major, currency, rate, inclusive, returned,
        rates, row_round, rounding, native_vat, group_vat, gross, decision):
    flt = framework(major, upstream16, monkeypatch, rounding).flt
    c = environment(monkeypatch, major, flt, currency=currency, rate=rate,
        party_currency=currency, template=True, calculation_options=dict(rates=rates,
            row_round=row_round, discount='grand', inclusive=inclusive, returned=returned))
    doc = c.doc
    sign = -1 if returned else 1
    before = input_snapshot((doc, c.records))
    assert amount(doc.total_taxes_and_charges)*sign == D(native_vat)
    assert amount(doc.grand_total)*sign == D(gross)
    groups = defaultdict(lambda: D(0))
    for item, tax_rate in zip(doc.items, rates):
        groups[tax_rate] += amount(item.net_amount)*sign
    computed_vat = sum((amount(net*tax_rate/100) for tax_rate, net in groups.items()), D(0))
    assert computed_vat == D(group_vat)
    # Native original tax_amount is before Grand Total discount. Its invoice
    # price total plus the excluded taxes proves the original payable basis.
    original_gross = amount(doc.total) + sum((amount(tax.tax_amount) for tax in doc.taxes
        if not tax.included_in_print_rate), D(0))
    assert original_gross-amount(doc.discount_amount) == amount(doc.grand_total)
    assert amount(doc.taxes[-1].total) == amount(doc.net_total)+amount(doc.total_taxes_and_charges)

    gl = []
    for method in ('make_customer_gl_entry', 'make_tax_gl_entries', 'make_item_gl_entries',
                   'make_precision_loss_gl_entry'):
        c.methods[method](doc, gl)
    # Preserve native tax/income/AR before and after the balancing method. The
    # actual Round Off account owns the residual; a VAT account must not absorb it.
    native_tax = vector(gl, 'TAX-ACCOUNT-0')
    native_income = vector(gl, 'SALES')
    c.methods['process_debit_credit_difference'](gl)
    doc.set_transaction_currency_and_rate_in_gl_map(gl)
    assert vector(gl, 'TAX-ACCOUNT-0') == native_tax == -amount(doc.base_total_taxes_and_charges)
    assert vector(gl, 'SALES') == native_income == -amount(doc.base_net_total)
    assert vector(gl, 'AR') == amount(doc.base_grand_total)
    assert vector(gl, 'AR', '_in_transaction_currency') == amount(doc.grand_total)
    assert sum((amount(row.debit)-amount(row.credit) for row in gl), D(0)) == 0
    assert vector(gl, 'ROUND') == -amount(doc.base_grand_total)+amount(doc.base_net_total)+amount(doc.base_total_taxes_and_charges)
    fiscal_gross = sum(groups.values())+computed_vat
    if decision == 'payable':
        assert D(native_vat) == computed_vat and fiscal_gross == D(gross)+D('.01')
        assert vector(gl, 'ROUND', '_in_transaction_currency')*sign == D('.01')
    elif decision == 'vat':
        assert D(native_vat) != computed_vat
    else:
        assert decision == 'unchanged' and fiscal_gross == D(gross)
    content = historical_financial_xml.render_current_financial_xml(doc, runtime=c.runtime)
    mapped = c.methods['get_payment_ledger_entries'](gl)
    assert len(mapped) == 1 and mapped[0].against_voucher_no == doc.name
    assert amount(mapped[0].amount_in_account_currency) == amount(doc.grand_total)
    if decision in ('unchanged', 'payable'):
        validate(content, doc, c.records)
        root = etree.fromstring(content)
        due = D(root.find('cac:LegalMonetaryTotal/cbc:PayableAmount', NS).text)
        assert due == D(gross)
        qr = phase2_xml_amounts(root)
        assert D(qr.invoice_total) == due and D(qr.vat_total) == D(native_vat)
        if decision == 'payable':
            assert D(root.find('cac:LegalMonetaryTotal/cbc:TaxInclusiveAmount', NS).text) == fiscal_gross
            assert root.find('cac:LegalMonetaryTotal/cbc:PayableRoundingAmount', NS).text == '-0.01'
    else:
        with pytest.raises(FinancialXMLValidationError) as caught:
            validate(content, doc, c.records)
        assert any(issue.startswith('financial_document_vat') for issue in caught.value.issues)
    assert input_snapshot((doc, c.records)) == before
    doc.save.assert_not_called(); doc.db_set.assert_not_called()


@pytest.mark.parametrize('major', [15, 16])
@pytest.mark.parametrize('family', ['sales', 'pos'])
@pytest.mark.parametrize('currency', ['SAR', 'USD'])
@pytest.mark.parametrize('returned', [False, True])
@pytest.mark.parametrize('saved_rounding', [D('-.02'), D('.02')])
def test_saved_consolidated_adjustment_composes_once_with_the_proved_discount_cent(
        monkeypatch, upstream16, major, family, currency, returned, saved_rounding):
    flt = framework(major, upstream16, monkeypatch, 'Commercial Rounding').flt
    doc, records, runtime = calculate(major, flt, currency=currency, family=family,
        rates=(5, 15), discount='grand', row_round=True, returned=returned)
    sign = -1 if returned else 1
    # Explicit saved rounding controls, not a claim that the calculation above
    # generated them. Native consolidated precedence is exercised by the real
    # rendering/gate decision without running a new rounding algorithm.
    doc.is_consolidated = 1
    doc.rounding_adjustment = saved_rounding*sign
    doc.rounded_total = (D(200)+saved_rounding)*sign
    for module in MODULES:
        monkeypatch.setattr(module, 'frappe', runtime)
        monkeypatch.setattr(module, '_', str)
    before = input_snapshot((doc, records))
    content = historical_financial_xml.render_current_financial_xml(doc, runtime=runtime)
    validate(content, doc, records)
    root = etree.fromstring(content)
    assert D(root.find('cac:LegalMonetaryTotal/cbc:PayableRoundingAmount', NS).text) == saved_rounding-D('.01')
    assert D(phase2_xml_amounts(root).invoice_total) == D(200)+saved_rounding
    assert input_snapshot((doc, records)) == before
