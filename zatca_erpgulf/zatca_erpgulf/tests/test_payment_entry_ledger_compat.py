"""Native15/16 characterization before scoped receipt GL compatibility changes."""

from decimal import Decimal as D

import frappe
import pytest

from .test_advance_financial_pipeline import environment
from .test_calculation_precision import upstream16
from .test_field_rounding import framework
from .payment_entry_native_fixture import native_payment, native_payment_rows, qualified_payment
from zatca_erpgulf.zatca_erpgulf.payment_ledger_currency import bind_native_payment_currency, clear_copied_advance_transaction_side
from zatca_erpgulf.ksa_compliance.advance_ledger_budget import AdvanceLedgerBudgetError
from zatca_erpgulf.zatca_erpgulf.template_vat_source import DeclaredVatError


def setup_native(monkeypatch, upstream16, major, currency):
    flt = framework(major, upstream16, monkeypatch, 'Commercial Rounding').flt
    c = environment(monkeypatch, major, flt, currency=currency, party_currency=currency,
        rate='1' if currency == 'SAR' else '3.123456')
    c.flt = flt
    return c


@pytest.mark.parametrize('major', [15, 16])
@pytest.mark.parametrize('currency', ['SAR', 'USD'])
def test_native_full_build_has_version_specific_transaction_headers(
        monkeypatch, upstream16, major, currency):
    c = setup_native(monkeypatch, upstream16, major, currency)
    payment = native_payment(c)
    rows = native_payment_rows(c, payment)
    assert payment.transaction_currency == currency
    assert all(row.get('transaction_currency') == (currency if major == 16 and row.account != 'ROUND' else None) for row in rows)
    assert sum(D(str(row.get('debit_in_transaction_currency') or 0))-
        D(str(row.get('credit_in_transaction_currency') or 0)) for row in rows) == 0


@pytest.mark.parametrize('major', [15, 16])
@pytest.mark.parametrize('currency', ['SAR', 'USD'])
@pytest.mark.parametrize('allocated', [50, 115])
def test_native_advance_clearing_reuses_the_opposite_transaction_field(
        monkeypatch, upstream16, major, currency, allocated):
    c = setup_native(monkeypatch, upstream16, major, currency)
    payment = native_payment(c, allocated, separate=True)
    rows = native_payment_rows(c, payment)
    assert sum(D(str(row.debit))-D(str(row.credit)) for row in rows) == 0
    clearing = next(row for row in rows if row.account == 'ADVANCE-ACCOUNT' and row.voucher_detail_no)
    assert clearing.debit > 0 and clearing.credit == 0
    assert clearing.debit_in_transaction_currency == clearing.credit_in_transaction_currency == allocated
    assert sum(D(str(row.get('debit_in_transaction_currency') or 0))-
        D(str(row.get('credit_in_transaction_currency') or 0)) for row in rows) == -D(allocated)


@pytest.mark.parametrize('major', [15, 16])
@pytest.mark.parametrize('currency', ['SAR', 'USD'])
@pytest.mark.parametrize('allocated', [50, 115, 230])
@pytest.mark.parametrize('separate', [False, True])
def test_actual_override_preserves_every_native_base_account_and_bank_amount(
        monkeypatch, upstream16, major, currency, allocated, separate):
    c = setup_native(monkeypatch, upstream16, major, currency)
    original = native_payment(c, allocated, separate=separate)
    before = native_payment_rows(c, original)
    fixed = qualified_payment(c, original)
    after = native_payment_rows(c, fixed)
    fields = ('account', 'account_currency', 'debit', 'credit', 'debit_in_account_currency',
        'credit_in_account_currency', 'against_voucher_type', 'against_voucher', 'voucher_detail_no')
    assert [tuple(row.get(field) for field in fields) for row in after] == [tuple(row.get(field) for field in fields) for row in before]
    assert sum(D(str(row.get('debit_in_transaction_currency') or 0))-
        D(str(row.get('credit_in_transaction_currency') or 0)) for row in after) == 0
    assert all(row.transaction_currency == currency and D(str(row.transaction_exchange_rate)) > 0
        for row in after if row.account != 'ROUND')
    assert all(row.account_currency == 'SAR' and not row.get('transaction_currency')
        and not row.debit_in_transaction_currency and not row.credit_in_transaction_currency
        for row in after if row.account == 'ROUND')
    for old, new in zip(before, after):
        if old.get('transaction_exchange_rate'):
            assert new.transaction_exchange_rate == old.transaction_exchange_rate
        if separate and old.account == 'ADVANCE-ACCOUNT' and old.voucher_detail_no:
            assert new.credit_in_transaction_currency == 0
        else:
            assert tuple(old.get(field) for field in ('debit_in_transaction_currency', 'credit_in_transaction_currency')) == tuple(new.get(field) for field in ('debit_in_transaction_currency', 'credit_in_transaction_currency'))


@pytest.mark.parametrize('fault', ['currency', 'rate-zero', 'rate-nan', 'runtime-rate', 'boolean'])
def test_currency_binding_cannot_hide_conflicting_or_invalid_explicit_metadata(fault):
    payment = frappe._dict(transaction_currency='USD', transaction_exchange_rate=3.123456)
    entry = frappe._dict()
    if fault == 'currency': entry.transaction_currency = 'SAR'
    elif fault == 'rate-zero': entry.transaction_exchange_rate = 0
    elif fault == 'rate-nan': entry.transaction_exchange_rate = 'NaN'
    elif fault == 'runtime-rate': payment.transaction_exchange_rate = 0
    else: entry.transaction_exchange_rate = True
    before = dict(entry)
    with pytest.raises(AdvanceLedgerBudgetError): bind_native_payment_currency(payment, entry)
    assert entry == before


def test_explicit_native_rate_is_preserved_and_unprepared_metadata_delegates():
    payment = frappe._dict(transaction_currency='USD', transaction_exchange_rate=3.123456)
    entry = frappe._dict(transaction_currency='USD', transaction_exchange_rate=1, credit=359.2)
    before = dict(entry)
    assert bind_native_payment_currency(payment, entry) is entry and entry == before
    payment.transaction_currency = None
    assert bind_native_payment_currency(payment, entry) is entry and entry == before


@pytest.mark.parametrize('fault', ['reference', 'amount', 'debit-side', 'account'])
def test_unknown_clearing_shape_is_not_repaired_by_borrowing_an_amount(monkeypatch, upstream16, fault):
    c = setup_native(monkeypatch, upstream16, 15, 'USD')
    payment = native_payment(c, separate=True)
    rows = native_payment_rows(c, payment)
    pair = [row for row in rows if row.get('voucher_detail_no')]
    if fault == 'reference': pair[1].against_voucher = 'OTHER'
    elif fault == 'amount': pair[1].debit += 1
    elif fault == 'debit-side': pair[0].debit_in_transaction_currency = 1
    else: pair[1].account = 'OTHER'
    before = [dict(row) for row in pair]
    with pytest.raises(AdvanceLedgerBudgetError): clear_copied_advance_transaction_side(payment, payment.references[0], pair)
    assert pair == before


@pytest.mark.parametrize('major', [15, 16])
def test_already_fixed_native_clearing_is_unchanged(monkeypatch, upstream16, major):
    c = setup_native(monkeypatch, upstream16, major, 'USD')
    payment = qualified_payment(c, native_payment(c, separate=True))
    pair = [row for row in native_payment_rows(c, payment) if row.get('voucher_detail_no')]
    before = [dict(row) for row in pair]
    clear_copied_advance_transaction_side(payment, payment.references[0], pair)
    assert pair == before


@pytest.mark.parametrize('major', [15, 16])
def test_second_native_metadata_error_removes_the_half_built_pair(monkeypatch, upstream16, major):
    c = setup_native(monkeypatch, upstream16, major, 'USD')
    payment = qualified_payment(c, native_payment(c, separate=True))
    calls = []
    def app_fields(doc, entry):
        calls.append(True)
        if len(calls) == 2: entry.transaction_currency = 'OTHER'
    c.methods['update_gl_dict_with_app_based_fields'] = app_fields
    existing = [frappe._dict(account='EXISTING')]
    with pytest.raises(DeclaredVatError, match='payment_ledger_currency_conflict'):
        payment.add_advance_gl_for_reference(existing, payment.references[0])
    assert existing == [frappe._dict(account='EXISTING')]
    assert c.runtime.log_error.call_count == 1


def test_pinned_payment_mapper_does_not_replace_the_sales_invoice_mapper(monkeypatch, upstream16):
    c = setup_native(monkeypatch, upstream16, 16, 'USD')
    row = frappe._dict(transaction_currency='SAR', transaction_exchange_rate=1)
    c.methods['set_transaction_currency_and_rate_in_gl_map'](c.doc, [row])
    assert row.transaction_currency == 'USD' and row.transaction_exchange_rate == c.doc.conversion_rate
    payment = native_payment(c)
    row = frappe._dict(transaction_currency='SAR', transaction_exchange_rate=1)
    c.methods['payment_set_transaction_currency_and_rate_in_gl_map'](payment, [row])
    assert row.transaction_currency == 'SAR' and row.transaction_exchange_rate == 1


@pytest.mark.parametrize('major', [15, 16])
@pytest.mark.parametrize('currency', ['SAR', 'USD'])
@pytest.mark.parametrize('allocated', [50, 115, 230])
def test_native_negative_pay_clearing_keeps_base_and_account_and_balances_transaction_units(
        monkeypatch, upstream16, major, currency, allocated):
    c = setup_native(monkeypatch, upstream16, major, currency)
    payment = native_payment(c, allocated, amount=allocated, separate=True, refund=True)
    before = native_payment_rows(c, payment)
    fixed = qualified_payment(c, payment)
    after = native_payment_rows(c, fixed)
    fields = ('account', 'account_currency', 'debit', 'credit', 'debit_in_account_currency',
        'credit_in_account_currency', 'against_voucher_type', 'against_voucher', 'voucher_detail_no')
    assert [tuple(row.get(field) for field in fields) for row in before] == [tuple(row.get(field) for field in fields) for row in after]
    assert payment.references[0].allocated_amount == -allocated
    assert sum(D(str(row.get('debit_in_transaction_currency') or 0))-
        D(str(row.get('credit_in_transaction_currency') or 0)) for row in before) == D(allocated)
    assert sum(D(str(row.get('debit_in_transaction_currency') or 0))-
        D(str(row.get('credit_in_transaction_currency') or 0)) for row in after) == 0
    invoice = next(row for row in after if row.account == 'AR')
    assert invoice.debit_in_account_currency == invoice.debit_in_transaction_currency == allocated
    assert invoice.credit == invoice.credit_in_account_currency == invoice.credit_in_transaction_currency == 0
