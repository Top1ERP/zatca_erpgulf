"""Native discount cash differences retain GL/PLE ownership, not VAT repair.

Pinned calculation and original monetary GL/PLE bodies execute. Masters,
metadata and insertion remain owned services; no installed posting or API.
"""

from decimal import Decimal as D
from lxml import etree
import pytest

from .test_calculation_precision import upstream16
from .test_field_rounding import framework
from .test_advance_financial_pipeline import environment
from .native_tax_component_fixture import prepare_components
from .test_native_rounding_accounting import amount, vector
from .test_financial_xml_validation import validate
from .test_baseline_tax_compatibility import input_snapshot
from zatca_erpgulf.ksa_compliance.component_financials import ComponentFinancialError, prepare_component_financials
from zatca_erpgulf.zatca_erpgulf import historical_financial_xml
from zatca_erpgulf.zatca_erpgulf.artifact_evidence import NS
from zatca_erpgulf.ksa_compliance.qr_amounts import phase2_xml_amounts


@pytest.mark.parametrize('major', [15, 16])
@pytest.mark.parametrize('currency,fx', [('SAR', '1'), ('USD', '3.75')])
@pytest.mark.parametrize('invoice_rate', [0, 15])
def test_native_fixed_charge_default_rate_gap_cannot_be_authorized_by_balancing_gl_alone(
        monkeypatch, upstream16, major, currency, fx, invoice_rate):
    flt = framework(major, upstream16, monkeypatch, 'Commercial Rounding').flt
    raw = prepare_components(major=major, classification=True)
    def prepare(doc, records, runtime, maps):
        bindings = raw(doc, records, runtime, maps)
        doc.taxes[1].rate = invoice_rate
        return bindings
    c = environment(monkeypatch, major, flt, currency=currency, rate=fx,
        party_currency=currency, template=True, calculation_options=dict(
            discount='grand', prepare_source=prepare))
    c.currencies['ADJUSTMENT'] = 'SAR'
    c.records['Company', c.doc.company].custom_submit_line_item_discount_to_zatca = 1
    for row in c.doc.taxes: row.cost_center = 'COST'
    snapshot = input_snapshot((c.doc, c.records))
    fiscal = amount(c.doc.net_total)+sum((amount(row.tax_amount_after_discount_amount) for row in c.doc.taxes), D(0))
    delta = amount(c.doc.grand_total)-fiscal
    assert delta == (D('-.25') if invoice_rate == 0 else D(0))
    gl = []
    for method in ('make_customer_gl_entry', 'make_tax_gl_entries', 'make_item_gl_entries', 'make_precision_loss_gl_entry'):
        c.methods[method](c.doc, gl)
    tax_before = vector(gl, 'TAX-ACCOUNT-0')
    if invoice_rate == 0 and currency == 'USD':
        # The native Company-unit difference exceeds its own Sales allowance.
        with pytest.raises(ValueError, match='Debit and Credit not equal'):
            c.methods['process_debit_credit_difference'](gl)
    else:
        c.methods['process_debit_credit_difference'](gl)
        c.doc.set_transaction_currency_and_rate_in_gl_map(gl)
        assert sum((amount(row.debit)-amount(row.credit) for row in gl), D(0)) == 0
        assert vector(gl, 'TAX-ACCOUNT-0') == tax_before
        assert vector(gl, 'AR', '_in_transaction_currency') == amount(c.doc.grand_total)
        ple = c.methods['get_payment_ledger_entries'](gl)
        assert len(ple) == 1 and amount(ple[0].amount_in_account_currency) == amount(c.doc.grand_total)
        if invoice_rate == 0:
            assert vector(gl, 'ROUND') == D('.25')
    if invoice_rate == 0:
        with pytest.raises(ComponentFinancialError, match='financial_tax_component_discount_residual'):
            prepare_component_financials(c.doc, read_doc=lambda dt, name: c.records[dt, name])
    else:
        content = historical_financial_xml.render_current_financial_xml(c.doc, runtime=c.runtime)
        validate(content, c.doc, c.records)
        root = etree.fromstring(content)
        assert D(root.find('cac:LegalMonetaryTotal/cbc:PayableAmount', NS).text) == amount(c.doc.grand_total)
        assert D(phase2_xml_amounts(root).vat_total) == amount(c.doc.taxes[1].tax_amount_after_discount_amount)
    assert input_snapshot((c.doc, c.records)) == snapshot
    c.doc.save.assert_not_called(); c.doc.db_set.assert_not_called()
