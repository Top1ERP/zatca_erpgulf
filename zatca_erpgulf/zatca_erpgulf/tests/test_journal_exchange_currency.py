"""Native15/16 base-only exchange-journal currency evidence, entirely offline."""

from decimal import Decimal as D
import copy
import csv
from pathlib import Path

import frappe
import pytest

from .test_payment_entry_ledger_compat import setup_native
from .test_calculation_precision import upstream16
from .journal_exchange_native_fixture import create_native_exchange
from zatca_erpgulf.zatca_erpgulf import journal_exchange_currency as currency
from zatca_erpgulf.ksa_compliance.advance_ledger_budget import AdvanceLedgerBudgetError


@pytest.mark.parametrize('major', [15, 16])
@pytest.mark.parametrize('difference', [D('100.80'), D('-71.70')])
def test_native_base_only_fx_preserves_foreign_quantity_but_has_other_currency_gaps(
        monkeypatch, upstream16, major, difference):
    c = setup_native(monkeypatch, upstream16, major, 'USD')
    journal, rows = create_native_exchange(c, major, float(difference))
    assert journal.docstatus == 1 and journal.voucher_type == 'Exchange Gain Or Loss'
    assert sum(D(str(row.debit))-D(str(row.credit)) for row in rows) == 0
    party, expense = rows
    assert party.account_currency == 'USD' and party.debit_in_account_currency == party.credit_in_account_currency == 0
    assert expense.account_currency == 'SAR' and expense.debit_in_account_currency == expense.credit_in_account_currency == 0
    assert all(row.transaction_currency == 'USD' for row in rows)
    assert sum(D(str(row.debit_in_transaction_currency))-D(str(row.credit_in_transaction_currency)) for row in rows) != 0
    assert journal.accounts[0].reference_type == 'Sales Invoice'
    assert journal.accounts[1].reference_type == 'Payment Entry'


@pytest.mark.parametrize('major', [15, 16])
@pytest.mark.parametrize('difference', [D('100.80'), D('-71.70'), D('.01'), D('-.01')])
def test_actual_override_preserves_native_base_and_foreign_quantity_while_balancing_units(
        monkeypatch, upstream16, major, difference):
    c = setup_native(monkeypatch, upstream16, major, 'USD')
    old, before = create_native_exchange(c, major, float(difference))
    new, after = create_native_exchange(c, major, float(difference), qualified=True)
    fields = ('account', 'account_currency', 'debit', 'credit', 'party', 'party_type',
        'against_voucher_type', 'against_voucher', 'voucher_detail_no')
    assert [tuple(row.get(field) for field in fields) for row in before] == [tuple(row.get(field) for field in fields) for row in after]
    assert sum(D(str(row.debit_in_transaction_currency))-D(str(row.credit_in_transaction_currency)) for row in after) == 0
    assert all(row.transaction_currency == 'SAR' and row.transaction_exchange_rate == 1 for row in after)
    assert after[0].debit_in_account_currency == after[0].credit_in_account_currency == 0
    assert after[1].debit_in_account_currency == after[1].debit
    assert after[1].credit_in_account_currency == after[1].credit
    assert new.accounts[1].debit_in_account_currency == new.accounts[1].debit
    assert new.accounts[1].credit_in_account_currency == new.accounts[1].credit
    assert [row.reference_detail_no for row in old.accounts] == [row.reference_detail_no for row in new.accounts] == [1, 1]


def sample():
    return frappe._dict(voucher_type='Exchange Gain Or Loss', multi_currency=1, is_system_generated=1,
        accounts=[frappe._dict(account='AR', account_currency='USD', debit=100.8, credit=0,
            debit_in_account_currency=0, credit_in_account_currency=0),
            frappe._dict(account='FX', account_currency='SAR', debit=0, credit=100.8,
            debit_in_account_currency=0, credit_in_account_currency=0)])


@pytest.mark.parametrize('fault', ['foreign-quantity', 'local-quantity', 'base-total', 'negative', 'mixed-side'])
def test_unknown_exchange_shape_holds_without_a_partial_local_amount_change(fault):
    journal = sample()
    if fault == 'foreign-quantity': journal.accounts[0].debit_in_account_currency = 1
    elif fault == 'local-quantity': journal.accounts[1].credit_in_account_currency = 1
    elif fault == 'base-total': journal.accounts[0].debit = 100.79
    elif fault == 'negative': journal.accounts[0].credit = -1
    else: journal.accounts[0].credit = 1
    before = copy.deepcopy(journal)
    with pytest.raises(AdvanceLedgerBudgetError): currency.prepare_exchange_accounts(journal, 'SAR')
    assert journal == before


@pytest.mark.parametrize('field,value', [('is_system_generated', 0), ('multi_currency', 0), ('voucher_type', 'Journal Entry')])
def test_ordinary_or_manual_journal_is_delegated(field, value):
    journal = sample(); journal[field] = value
    rows = [frappe._dict(transaction_currency='USD', debit_in_transaction_currency=0)]
    before = copy.deepcopy((journal, rows))
    currency.prepare_exchange_accounts(journal, 'SAR')
    assert currency.bind_exchange_gl(journal, rows, 'SAR') is rows
    assert (journal, rows) == before


def test_gl_handoff_cannot_diverge_from_unprepared_company_currency_accounts():
    journal = sample()
    rows = copy.deepcopy(journal.accounts)
    before = copy.deepcopy(rows)
    with pytest.raises(AdvanceLedgerBudgetError, match='exchange_journal_unprepared_account'):
        currency.bind_exchange_gl(journal, rows, 'SAR')
    assert rows == before


@pytest.mark.parametrize('major', [15, 16])
def test_native_binary_difference_uses_native_field_precision_before_currency_identity(monkeypatch, upstream16, major):
    c = setup_native(monkeypatch, upstream16, major, 'USD')
    difference = 460.0-359.2
    assert str(difference) == '100.80000000000001'
    journal, rows = create_native_exchange(c, major, difference, qualified=True)
    assert journal.accounts[1].credit == difference  # Recorded native base input is retained.
    assert journal.accounts[1].credit_in_account_currency == 100.8
    assert rows[0].debit == rows[1].credit == 100.8
    assert rows[0].debit_in_transaction_currency == rows[1].credit_in_transaction_currency == 100.8


def test_new_review_has_an_arabic_display_translation():
    path = Path(__file__).resolve().parents[2]/'translations/ar.csv'
    with path.open(newline='') as stream:
        matches = [row for row in csv.reader(stream) if row and row[0] == currency.REVIEW]
    assert len(matches) == 1 and len(matches[0]) == 2
    assert 'فروق العملة' in matches[0][1]


@pytest.mark.parametrize('company_currency', [None, '', True])
def test_unknown_company_currency_is_not_inferred(company_currency):
    with pytest.raises(AdvanceLedgerBudgetError, match='exchange_journal_company_currency'):
        currency.prepare_exchange_accounts(sample(), company_currency)
