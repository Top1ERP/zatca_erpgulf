"""Native-calculated advance fixtures with actual application submit checks."""

import copy
from decimal import Decimal
from types import SimpleNamespace

import pytest

from zatca_erpgulf.zatca_erpgulf import advance_deduction as advances
from zatca_erpgulf.zatca_erpgulf import advance_credit_note as credits
from zatca_erpgulf.zatca_erpgulf.tests.test_advance_financial_pipeline import (
    allocate, environment,
)
from zatca_erpgulf.zatca_erpgulf.tests.test_calculation_precision import upstream16
from zatca_erpgulf.zatca_erpgulf.tests.test_field_rounding import framework


@pytest.mark.parametrize('major', [15, 16])
@pytest.mark.parametrize('submit', [False, True])
def test_positive_rows_read_balances_after_all_sorted_locks(monkeypatch, upstream16, major, submit):
    flt = framework(major, upstream16, monkeypatch, 'Commercial Rounding').flt
    c = environment(monkeypatch, major, flt)
    c.doc.custom_zatca_prepaid_amount = 0  # Explicit installed-field boundary.
    allocate(c, 115)
    other = copy.copy(c.advance); other.name = 'A-FIRST'
    c.documents[other.name] = other
    row = copy.copy(c.doc.custom_zatca_advance_deduction_details[0])
    row.advance_invoice, row.idx = other.name, 2
    c.doc.custom_zatca_advance_deduction_details.append(row)
    c.statements.clear()
    (advances.validate_sales_invoice_advance_deductions_on_submit if submit
        else advances.validate_sales_invoice_advance_deductions)(c.doc)
    if submit:
        assert [values for _, values in c.statements[:2]] == ['A-FIRST', 'ADVANCE']
        assert all(sql.startswith('select name') for sql, _ in c.statements[:2])
        assert len(c.statements) == 6
        assert all(sql.strip().endswith('for update') for sql, _ in c.statements[2:])
        assert [values for sql, values in c.statements if 'parent_invoice.is_return' in sql] == [
            [advances.DETAIL_FIELD, 'ADVANCE', 'FINAL'],
            [advances.DETAIL_FIELD, 'A-FIRST', 'FINAL']]
    else:
        assert all('for update' not in sql for sql, _ in c.statements)
    assert c.doc.custom_zatca_prepaid_amount == 230


@pytest.mark.parametrize('major', [15, 16])
@pytest.mark.parametrize('submit', [False, True])
def test_positive_allocation_cannot_consume_one_cent_above_original(monkeypatch, upstream16, major, submit):
    flt = framework(major, upstream16, monkeypatch, 'Commercial Rounding').flt
    c = environment(monkeypatch, major, flt)
    allocate(c, 230)
    c.doc.custom_zatca_advance_deduction_details[0].allocated_total_amount = Decimal('230.01')
    with pytest.raises(ValueError, match='exceeds the available balance'):
        (advances.validate_sales_invoice_advance_deductions_on_submit if submit
            else advances.validate_sales_invoice_advance_deductions)(c.doc)


@pytest.mark.parametrize('submitted', [False, True])
@pytest.mark.parametrize('event', [None, 'before_submit'])
@pytest.mark.parametrize('extra_cent', [False, True])
def test_credit_budget_has_exact_decimal_cents_and_locks_before_both_reads(
        monkeypatch, submitted, event, extra_cent):
    trace = []
    source = SimpleNamespace(name='ADVANCE', company='COMPANY', customer='CUSTOMER', currency='SAR',
        grand_total=Decimal('.30'), rounded_total=0)
    doc = SimpleNamespace(name='CURRENT', company='COMPANY', customer='CUSTOMER', currency='SAR',
        grand_total=Decimal('-.11' if extra_cent else '-.10'), rounded_total=0, docstatus=int(submitted))
    monkeypatch.setattr(credits, 'get_advance_sales_invoice_from_return', lambda *args, **kw: source)
    monkeypatch.setattr(credits, 'supports_advance_deduction_schema', lambda doc: True)
    def previous(*args, current=False, **kw):
        trace.append(('credit', current))
        return [SimpleNamespace(grand_total=Decimal('-.10'), rounded_total=0)]
    def allocations(*args, current=False, **kw):
        trace.append(('allocation', current))
        return Decimal('.10')
    monkeypatch.setattr(credits, '_get_submitted_credit_notes', previous)
    monkeypatch.setattr(advances, '_submitted_final_allocation_total', allocations)
    monkeypatch.setattr(advances, '_lock_advance_invoice', lambda name: trace.append(('lock', name)))
    def reject(message): raise ValueError(message)
    monkeypatch.setattr(credits, 'frappe', SimpleNamespace(throw=reject,
        format_value=lambda value, *args: str(value)))
    monkeypatch.setattr(credits, '_', str)
    if extra_cent:
        with pytest.raises(ValueError, match='Remaining amount: 0.10'):
            credits.validate_advance_credit_note_against_original(doc, event)
    else:
        credits.validate_advance_credit_note_against_original(doc, event)
    current = submitted or event == 'before_submit'
    assert trace == ([('lock', 'ADVANCE')] if current else []) + [
        ('credit', current), ('allocation', current)]


@pytest.mark.parametrize('value', ['0.1', Decimal('0.100000000'), 0.1])
def test_credit_total_returns_decimal_money_without_float_arithmetic(value):
    amount = credits._get_invoice_total(SimpleNamespace(grand_total=value, rounded_total=0))
    assert isinstance(amount, Decimal) and amount == Decimal('0.10')
