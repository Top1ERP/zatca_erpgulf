"""Declared saved component money through real native calculation and GL/PLE.

This qualifies source streams and Phase1 monetary selection. Phase2 charge XML,
VAT-category allocation, installed lifecycle/QR scanning and authority acceptance
remain separate requirements; no tax amount or invoice is repaired here.
"""

from decimal import Decimal as D

import pytest

from .test_calculation_precision import upstream16
from .test_field_rounding import framework
from .test_baseline_tax_compatibility import input_snapshot
from .test_advance_financial_pipeline import environment
from .native_tax_component_fixture import component_case, prepare_components
from .test_native_rounding_accounting import amount, vector
from .test_nonproduction_isolation import ValidationError
from .test_issue_timestamp_adapters import local_qr, tlv_values
from zatca_erpgulf.zatca_erpgulf import create_qr, advance_deduction
from zatca_erpgulf.ksa_compliance.tax_components import observe_tax_components
from zatca_erpgulf.ksa_compliance.qr_amounts import phase1_document_amounts


@pytest.mark.parametrize('major', [15, 16])
@pytest.mark.parametrize('currency,fx', [('SAR', 1), ('USD', 3.75)])
@pytest.mark.parametrize('family', ['sales', 'pos'])
@pytest.mark.parametrize('role', ['Charge', 'Allowance'])
@pytest.mark.parametrize('returned', [False, True])
@pytest.mark.parametrize('inclusive', [False, True])
@pytest.mark.parametrize('kind,value', [('Actual', 20), ('On Net Total', 2)])
def test_native_actual_component_is_not_misreported_as_vat_in_phase1(
        monkeypatch, upstream16, major, currency, fx, family, role, returned, inclusive, kind, value):
    flt = framework(major, upstream16, monkeypatch, 'Commercial Rounding').flt
    options = dict(currency=currency, conversion_rate=fx, family=family, role=role, kind=kind,
        value=value, returned=returned, inclusive=inclusive)
    if kind == 'Actual' and inclusive:
        with pytest.raises(ValidationError, match="Charge of type 'Actual'"):
            component_case(major, flt, **options)
        return
    doc, records, runtime = component_case(major, flt, **options)
    before = input_snapshot((doc, records))
    split = observe_tax_components(doc, amount=amount, sign=-1 if returned else 1, include_accounting=True)
    # Independent literals for the fixed raw line prices, actual20 and15% VAT.
    expected_vat = D('30' if inclusive else (
        '33' if role == 'Charge' else '27') if kind == 'Actual' else (
        '30.60' if role == 'Charge' else '29.40'))
    expected_gross = D('230' if inclusive else (
        '253' if role == 'Charge' else '207') if kind == 'Actual' else (
        '234.60' if role == 'Charge' else '225.40'))
    expected_adjustment = D(20 if kind == 'Actual' else (
        '3.92' if role == 'Charge' else '4.08') if inclusive else 4)
    assert split.vat == expected_vat
    assert split.charges == (expected_adjustment if role == 'Charge' else 0)
    assert split.allowances == (expected_adjustment if role == 'Allowance' else 0)
    assert split.accounting_vat == expected_vat*D(str(fx))
    qr = phase1_document_amounts(doc)
    assert D(qr.invoice_total) == expected_gross and D(qr.vat_total) == expected_vat
    assert abs(D(str(doc.total_taxes_and_charges))) != expected_vat
    assert input_snapshot((doc, records)) == before
    doc.save.assert_not_called(); doc.db_set.assert_not_called()


@pytest.mark.parametrize('major', [15, 16])
@pytest.mark.parametrize('currency,fx', [('SAR', '1'), ('USD', '3.123456')])
@pytest.mark.parametrize('role,kind,value', [('Charge', 'Actual', 20), ('Allowance', 'Actual', 20),
    ('Charge', 'On Net Total', 2), ('Allowance', 'On Net Total', 2), ('Charge', 'On Item Quantity', 3)])
@pytest.mark.parametrize('discount', ['none', 'net', 'grand'])
@pytest.mark.parametrize('returned', [False, True])
def test_native_after_discount_components_remain_distinct_in_tax_income_ar_and_payment_ledger(
        monkeypatch, upstream16, major, currency, fx, role, kind, value, discount, returned):
    flt = framework(major, upstream16, monkeypatch, 'Commercial Rounding').flt
    c = environment(monkeypatch, major, flt, currency=currency, rate=fx,
        party_currency=currency, calculation_options=dict(discount=discount, returned=returned,
            prepare_source=prepare_components(major=major, role=role, kind=kind, value=value)))
    c.currencies['ADJUSTMENT'] = 'SAR'  # Owned native account-currency metadata.
    for row in c.doc.taxes: row.cost_center = 'COST'
    before = input_snapshot((c.doc, c.records))
    sign = -1 if returned else 1
    split = observe_tax_components(c.doc, amount=amount, sign=sign, include_accounting=True)
    gl = []
    for method in ('make_customer_gl_entry', 'make_tax_gl_entries', 'make_item_gl_entries',
                   'make_precision_loss_gl_entry'):
        c.methods[method](c.doc, gl)
    c.methods['process_debit_credit_difference'](gl)
    c.doc.set_transaction_currency_and_rate_in_gl_map(gl)
    assert vector(gl, 'TAX-ACCOUNT-0')*sign == -split.accounting_vat
    assert vector(gl, 'TAX-ACCOUNT-0', '_in_transaction_currency')*sign == -split.vat
    base_adjustment = split.components[0].accounting_amount
    assert vector(gl, 'ADJUSTMENT')*sign == (base_adjustment if role == 'Allowance' else -base_adjustment)
    assert vector(gl, 'AR', '_in_transaction_currency') == amount(c.doc.grand_total)
    assert sum((amount(row.debit)-amount(row.credit) for row in gl), D(0)) == 0
    ple = c.methods['get_payment_ledger_entries'](gl)
    assert len(ple) == 1 and ple[0].against_voucher_no == c.doc.name
    assert amount(ple[0].amount_in_account_currency) == amount(c.doc.grand_total)
    qr = phase1_document_amounts(c.doc)
    assert D(qr.vat_total) == split.vat and D(qr.invoice_total) == amount(c.doc.grand_total)*sign
    assert input_snapshot((c.doc, c.records)) == before


@pytest.mark.parametrize('major', [15, 16])
@pytest.mark.parametrize('returned', [False, True])
def test_zero_vat_with_a_declared_allowance_is_not_a_negative_vat_source(
        monkeypatch, upstream16, major, returned):
    flt = framework(major, upstream16, monkeypatch, 'Commercial Rounding').flt
    doc, records, _ = component_case(major, flt, role='Allowance', vat_rate=0, returned=returned)
    assert D(str(doc.total_taxes_and_charges))*(-1 if returned else 1) == -20
    qr = phase1_document_amounts(doc)
    assert qr.invoice_total == '180.00' and qr.vat_total == '0.00'


@pytest.mark.parametrize('major', [15, 16])
@pytest.mark.parametrize('route', ['sales', 'pos', 'advance'])
@pytest.mark.parametrize('currency,fx', [('SAR', 1), ('USD', 3.75)])
@pytest.mark.parametrize('role', ['Charge', 'Allowance'])
@pytest.mark.parametrize('returned', [False, True])
def test_native_component_amounts_reach_all_phase1_tlv_adapters_without_source_rewrite(
        monkeypatch, upstream16, local_qr, major, route, currency, fx, role, returned):
    flt = framework(major, upstream16, monkeypatch, 'Commercial Rounding').flt
    native, records, _ = component_case(major, flt, currency=currency,
        conversion_rate=fx, role=role, returned=returned)
    original = input_snapshot((native, records))
    doc, runtime, payloads, saver = local_qr
    # Keep the adapter's independent identity/clock/eligibility fixture. Every
    # monetary field and physical component comes from native recomputation.
    for field in ('currency', 'is_return', 'total', 'net_total', 'grand_total',
            'total_taxes_and_charges', 'base_total', 'base_net_total',
            'base_grand_total', 'base_total_taxes_and_charges', 'conversion_rate', 'taxes'):
        setattr(doc, field, native.get(field))
    doc.doctype = 'POS Invoice' if route == 'pos' else 'Sales Invoice'
    before = input_snapshot(doc)
    if route == 'advance':
        advance_deduction.ensure_final_sales_invoice_qr_for_print(doc)
        saver.assert_called_once()
    else:
        create_qr.create_qr_code(doc)
        saver.assert_not_called()
    assert len(payloads) == 1
    tags = tlv_values(payloads[0])
    assert (tags[4], tags[5]) == (('253.00', '33.00') if role == 'Charge' else ('207.00', '27.00'))
    assert tags[1] == 'شركة اختبار' and tags[2] == '300000000000003'
    after = input_snapshot(doc)
    # Only existing QR/status metadata belongs to the adapter's transaction.
    for field in ('ksa_einv_qr', 'custom_zatca_status'):
        before.pop(field, None)
        after.pop(field, None)
    assert before == after and input_snapshot((native, records)) == original
    runtime.db.commit.assert_not_called()
    runtime.delete_doc.assert_not_called()
    doc.save.assert_not_called()
    doc.db_set.assert_not_called()
