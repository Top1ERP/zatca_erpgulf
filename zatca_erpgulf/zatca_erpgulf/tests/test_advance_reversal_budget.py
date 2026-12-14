"""Actual return enrichment and pinned native quantity/GL-merge contracts.

No site, posting or transport. Framework/master boundaries remain the explicit
ones in test_advance_financial_pipeline; source money is natively calculated.
"""

import copy
from decimal import Decimal

import frappe
import pytest

from zatca_erpgulf.zatca_erpgulf import advance_deduction as advances
from zatca_erpgulf.zatca_erpgulf.template_vat_source import DeclaredVatError
from zatca_erpgulf.zatca_erpgulf.tests.test_advance_financial_pipeline import (
    allocate, bind_gl, environment,
)
from zatca_erpgulf.zatca_erpgulf.tests.test_calculation_precision import upstream16
from zatca_erpgulf.zatca_erpgulf.tests.test_field_rounding import framework
from zatca_erpgulf.zatca_erpgulf.tests.test_native_financial_calculation import (
    calculate, controller_class, NativeRecord,
)
from zatca_erpgulf.zatca_erpgulf.tests.test_nonproduction_isolation import Document


def return_document(c, major, flt, *, name='RETURN', total=-115, fraction=1):
    doc, _, _ = calculate(major, flt, currency='USD', conversion_rate=c.doc.conversion_rate, returned=True)
    for field in ('customer', 'docstatus', 'is_advance_payment', 'party_account_currency', 'debit_to',
            'cost_center', 'project', 'posting_date', 'posting_time', 'due_date', 'update_stock', 'meta'):
        setattr(doc, field, getattr(c.doc, field))
    doc.name, doc.return_against = name, c.doc.name
    if fraction != 1:
        for item in doc.items: item.qty *= fraction
        cls = controller_class(major, c.runtime, flt,
            {item.item_tax_template: {'TAX-ACCOUNT-0': 15} for item in doc.items})
        controller = cls.__new__(cls)
        controller.doc, controller._items = doc, doc.items
        controller.discount_amount_applied, controller.ignore_tax_template_validation = False, True
        controller._calculate()
        if major == 16:
            doc.item_wise_tax_details = [Document(item_row=row.item.name, tax_row=row.tax.name,
                rate=row.rate, amount=row.amount, taxable_amount=row.taxable_amount)
                for row in doc._item_wise_tax_details]
    doc.custom_zatca_advance_deduction_details = [NativeRecord(name=name+'-ADVANCE', idx=1, advance_invoice='ADVANCE', allocated_total_amount=total)]
    doc.custom_zatca_prepaid_amount = 0
    bind_gl(doc, c.methods)
    c.documents[name] = doc
    return doc


@pytest.mark.parametrize('major', [15, 16])
@pytest.mark.parametrize('party', ['SAR', 'USD'])
@pytest.mark.parametrize('legacy_positive', [False, True])
def test_two_valid_native_half_returns_cannot_reverse_one_allocation_twice(
        monkeypatch, upstream16, major, party, legacy_positive):
    flt = framework(major, upstream16, monkeypatch, 'Commercial Rounding').flt
    c = environment(monkeypatch, major, flt, party_currency=party)
    allocate(c, 115)
    first = return_document(c, major, flt, name='FIRST', fraction=.5)
    assert first.grand_total == -115
    advances.validate_sales_invoice_advance_deductions_on_submit(first)
    if legacy_positive: first.custom_zatca_advance_deduction_details[0].allocated_total_amount = 115
    second = return_document(c, major, flt, name='SECOND', fraction=.5)
    # The original native quantity kernel permits the remaining half. It has no
    # knowledge of the application's custom prepaid table; that budget is ours.
    for item in second.items:
        c.methods['validate_quantity'](second, item.item_code, item,
            frappe._dict(qty=1), {}, {item.item_code: {'qty': .5}})
    with pytest.raises(DeclaredVatError) as caught:
        advances.validate_sales_invoice_advance_deductions_on_submit(second)
    assert caught.value.code == 'advance_reversal_balance'
    assert str(caught.value) == advances.REVERSAL_REVIEW
    assert c.statements[-1][0].strip().endswith('for update')
    c.doc.save.assert_not_called(); first.save.assert_not_called(); second.save.assert_not_called()


@pytest.mark.parametrize('major', [15, 16])
@pytest.mark.parametrize('prior_state', [0, 2])
def test_draft_and_cancelled_returns_do_not_spend_the_budget(monkeypatch, upstream16, major, prior_state):
    flt = framework(major, upstream16, monkeypatch, 'Commercial Rounding').flt
    c = environment(monkeypatch, major, flt)
    allocate(c, 115)
    first = return_document(c, major, flt, name='FIRST', fraction=.5)
    advances.validate_sales_invoice_advance_deductions(first)
    first.docstatus = prior_state
    second = return_document(c, major, flt, name='SECOND', fraction=.5)
    advances.validate_sales_invoice_advance_deductions(second)
    assert second.custom_zatca_prepaid_amount == -115
    assert not c.statements[-2][0].strip().endswith('for update')


@pytest.mark.parametrize('major', [15, 16])
@pytest.mark.parametrize('multiple', [False, True])
def test_credit_note_total_bounds_the_sum_of_its_reversal_rows(monkeypatch, upstream16, major, multiple):
    flt = framework(major, upstream16, monkeypatch, 'Commercial Rounding').flt
    c = environment(monkeypatch, major, flt)
    allocate(c, 115)
    doc = return_document(c, major, flt, total=-24 if not multiple else -20, fraction=.1)
    assert doc.grand_total == -23
    if multiple:
        another = copy.copy(c.advance); another.name = 'OTHER-ADVANCE'
        c.documents[another.name] = another
        c.doc.custom_zatca_advance_deduction_details.append(NativeRecord(idx=2,
            advance_invoice=another.name, allocated_total_amount=115))
        advances.validate_sales_invoice_advance_deductions(c.doc)
        doc.custom_zatca_advance_deduction_details.append(NativeRecord(idx=2,
            advance_invoice=another.name, allocated_total_amount=-20))
    with pytest.raises(DeclaredVatError) as caught:
        advances.validate_sales_invoice_advance_deductions_on_submit(doc)
    assert caught.value.code == 'advance_reversal_balance'


@pytest.mark.parametrize('major', [15, 16])
def test_current_return_is_excluded_and_remaining_budget_is_exact(monkeypatch, upstream16, major):
    flt = framework(major, upstream16, monkeypatch, 'Commercial Rounding').flt
    c = environment(monkeypatch, major, flt); allocate(c, 115)
    first = return_document(c, major, flt, name='FIRST', total=-57.50, fraction=.5)
    advances.validate_sales_invoice_advance_deductions_on_submit(first)
    # Rechecking its saved row cannot count itself a second time.
    advances.validate_sales_invoice_advance_deductions_on_submit(first)
    second = return_document(c, major, flt, name='SECOND', total=-57.51, fraction=.5)
    with pytest.raises(DeclaredVatError): advances.validate_sales_invoice_advance_deductions_on_submit(second)
    second.custom_zatca_advance_deduction_details[0].allocated_total_amount = -57.50
    advances.validate_sales_invoice_advance_deductions_on_submit(second)
    assert second.custom_zatca_prepaid_amount == -57.50


@pytest.mark.parametrize('major', [15, 16])
def test_all_advance_locks_precede_the_budget_reads_in_stable_order(monkeypatch, upstream16, major):
    flt = framework(major, upstream16, monkeypatch, 'Commercial Rounding').flt
    c = environment(monkeypatch, major, flt); allocate(c, 115)
    other = copy.copy(c.advance); other.name = 'A-FIRST'
    c.documents[other.name] = other
    c.doc.custom_zatca_advance_deduction_details.append(NativeRecord(idx=2,
        advance_invoice=other.name, allocated_total_amount=115))
    advances.validate_sales_invoice_advance_deductions(c.doc)
    doc = return_document(c, major, flt, total=-20)
    doc.custom_zatca_advance_deduction_details.append(NativeRecord(idx=2,
        advance_invoice=other.name, allocated_total_amount=-20))
    c.statements.clear()
    advances.validate_sales_invoice_advance_deductions_on_submit(doc)
    assert [values for sql, values in c.statements[:2]] == ['A-FIRST', 'ADVANCE']
    assert all(sql.startswith('select name') for sql, values in c.statements[:2])
    assert all(sql.strip().endswith('for update') for sql, values in c.statements
        if 'parent_invoice.return_against =' in sql)


@pytest.mark.parametrize('major', [15, 16])
def test_native_merge_keeps_each_advance_and_the_original_final_vat_distinct(monkeypatch, upstream16, major):
    flt = framework(major, upstream16, monkeypatch, 'Commercial Rounding').flt
    c = environment(monkeypatch, major, flt); allocate(c, 115)
    release = advances.append_advance_deduction_gl_entries(c.doc, [])
    assert all(row.voucher_detail_no == 'FINAL-ADVANCE' for row in release if row.account != 'AR')
    other = copy.copy(c.advance); other.name = 'OTHER-ADVANCE'; c.documents[other.name] = other
    c.doc.custom_zatca_advance_deduction_details[0].advance_invoice = other.name
    c.doc.custom_zatca_advance_deduction_details[0].name = 'FINAL-OTHER-ADVANCE'
    advances.validate_sales_invoice_advance_deductions(c.doc)
    other_release = advances.append_advance_deduction_gl_entries(c.doc, [])
    original_tax = []; c.methods['make_tax_gl_entries'](c.doc, original_tax)
    # Native tax has no voucher detail; custom rows refer to their actual saved
    # allocation child. No settlement against-voucher is added to non-party GL.
    merged = c.methods['merge_similar_entries'](original_tax + release + other_release, precision=2)
    tax = [row for row in merged if row.account == 'TAX-ACCOUNT-0']
    assert len(tax) == 3
    assert {(row.voucher_detail_no, Decimal(str(row.debit)), Decimal(str(row.credit))) for row in tax} == {
        (None, Decimal(0), Decimal('93.70')),
        ('FINAL-ADVANCE', Decimal('46.85'), Decimal(0)),
        ('FINAL-OTHER-ADVANCE', Decimal('46.85'), Decimal(0))}
    mapped = c.methods['get_payment_ledger_entries'](merged)
    assert {row.against_voucher_no for row in mapped} == {'ADVANCE', 'OTHER-ADVANCE'}


@pytest.mark.parametrize('major', [15, 16])
@pytest.mark.parametrize('reference', ['FINAL', None])
def test_removing_return_rows_clears_the_cached_gl_release(monkeypatch, upstream16, major, reference):
    flt = framework(major, upstream16, monkeypatch, 'Commercial Rounding').flt
    c = environment(monkeypatch, major, flt); allocate(c, 115)
    doc = return_document(c, major, flt)
    advances.validate_sales_invoice_advance_deductions(doc)
    assert doc.flags.zatca_direct_advance_rows and doc.custom_zatca_prepaid_amount == -115
    doc.custom_zatca_advance_deduction_details, doc.return_against = [], reference
    advances.validate_sales_invoice_advance_deductions(doc)
    assert doc.flags.zatca_direct_advance_rows == [] and doc.custom_zatca_prepaid_amount == 0
    original = [frappe._dict(account='EXISTING', debit=1, credit=1)]
    assert advances.append_advance_deduction_gl_entries(doc, original) is original
    assert len(original) == 1


@pytest.mark.parametrize('major', [15, 16])
@pytest.mark.parametrize('changed', ['draft', 'cancelled', 'return', 'company', 'customer', 'currency', 'rate'])
def test_reversal_requires_the_submitted_original_party_currency_and_rate(monkeypatch, upstream16, major, changed):
    flt = framework(major, upstream16, monkeypatch, 'Commercial Rounding').flt
    c = environment(monkeypatch, major, flt); allocate(c, 115)
    doc = return_document(c, major, flt)
    field, value = {'draft': ('docstatus', 0), 'cancelled': ('docstatus', 2),
        'return': ('is_return', 1), 'company': ('company', 'OTHER'),
        'customer': ('customer', 'OTHER'), 'currency': ('currency', 'OTHER'),
        'rate': ('conversion_rate', 3.123455)}[changed]
    setattr(c.doc, field, value)
    with pytest.raises(ValueError): advances.validate_sales_invoice_advance_deductions_on_submit(doc)
    assert not doc.get('custom_zatca_prepaid_amount')


@pytest.mark.parametrize('major', [15, 16])
def test_component_attribution_never_invokes_the_native_nonparty_outstanding_updater(monkeypatch, upstream16, major):
    from unittest.mock import Mock
    flt = framework(major, upstream16, monkeypatch, 'Commercial Rounding').flt
    c = environment(monkeypatch, major, flt); allocate(c, 115)
    entries = advances.append_advance_deduction_gl_entries(c.doc, [])
    native = c.methods['on_update']
    update = Mock()
    native.__globals__.update(validate_balance_type=Mock(), validate_frozen_account=Mock(),
        update_outstanding_amt=update)
    c.runtime.get_cached_value = lambda dt, name, field: 'Receivable' if name == 'AR' else None
    for row in entries:
        row.flags = frappe._dict(adv_adj=False, from_repost=False, update_outstanding='Yes')
        row.validate_account_details, row.validate_dimensions_for_pl_and_bs = Mock(), Mock()
        native(row)
    update.assert_not_called()
    # Positive control: using a settlement against-voucher on a VAT component
    # really does enter the legacy outstanding writer in both native versions.
    tax = next(row for row in entries if row.account == 'TAX-ACCOUNT-0')
    tax.against_voucher_type, tax.against_voucher = 'Sales Invoice', 'ADVANCE'
    native(tax)
    update.assert_called_once()


@pytest.mark.parametrize('bad_name', [None, '', 'x' * 141])
def test_posting_requires_a_real_allocation_row_identity(monkeypatch, upstream16, bad_name):
    flt = framework(16, upstream16, monkeypatch, 'Commercial Rounding').flt
    c = environment(monkeypatch, 16, flt); allocate(c, 115)
    c.doc.custom_zatca_advance_deduction_details[0].name = bad_name
    original = [frappe._dict(account='EXISTING', debit=1, credit=1)]
    with pytest.raises(DeclaredVatError) as caught: advances.append_advance_deduction_gl_entries(c.doc, original)
    assert caught.value.code == 'advance_allocation_reference' and len(original) == 1
