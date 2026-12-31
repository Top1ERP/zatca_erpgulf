"""Matched ordinary receipts retain their original attribution and precision."""

from decimal import Decimal as D
from types import SimpleNamespace

import frappe
import pytest

from zatca_erpgulf.zatca_erpgulf.reconciled_payment_collection import project, reference_indices, payment_receivable
from zatca_erpgulf.zatca_erpgulf.advance_collection_evidence import CollectionObservation
from zatca_erpgulf.zatca_erpgulf.advance_exchange_collection import ExchangeObservation
from zatca_erpgulf.ksa_compliance.advance_ledger_budget import (
    AdvanceLedgerBudgetError, ComponentKey, LedgerMovement, SettlementPart,
)


@pytest.mark.parametrize('quantity', [D(10), D('10.000000001')])
def test_matching_recorded_own_credit_does_not_need_a_reconciliation_view(quantity):
    payment = frappe._dict(doctype='Payment Entry', name='RECEIPT', company='COMPANY', party_type='Customer',
        party='CUSTOMER', payment_type='Receive', paid_from='AR', paid_to='BANK',
        paid_from_account_currency='SAR', paid_to_account_currency='SAR')
    source = SimpleNamespace(company=payment.company, customer=payment.party, currency='SAR', debit_to='AR')
    row = dict(company=payment.company, voucher_type=payment.doctype, voucher_no=payment.name,
        account='AR', account_currency='SAR', party_type='Customer', party=payment.party,
        against_voucher_type='Payment Entry', against_voucher=payment.name, voucher_detail_no=None,
        cost_center='COST', project=None, finance_book=None)
    gl = dict(row, debit=0, credit=10, debit_in_account_currency=0, credit_in_account_currency=quantity)
    ple = dict(row, docstatus=1, delinked=0, account_type='Receivable', against_voucher_no=payment.name,
        amount=-D(10), amount_in_account_currency=-quantity)
    assert project(payment, [gl], [ple], source=source, company_currency='SAR',
        dimensions=('cost_center', 'project', 'finance_book'),
        payment_dimensions=('cost_center', 'project', 'finance_book')) is None


@pytest.mark.parametrize('indices', [[], [1], [3], [1, 3], [1, 3, 9999999999]])
def test_native_reference_identity_preserves_ordered_gaps(indices):
    assert reference_indices([dict(idx=value) for value in indices]) == tuple(indices)


@pytest.mark.parametrize('indices', [[0], [-1], [True], ['1'], [D(1)], [1, 1], [3, 1], [10**10]])
def test_ambiguous_or_reversed_reference_identity_is_not_repaired(indices):
    with pytest.raises(AdvanceLedgerBudgetError, match='advance_reconciliation_reference'):
        reference_indices([dict(idx=value) for value in indices])


@pytest.mark.parametrize('raw,correction', [('12.50', '-3.12'), ('20.00', '4.38')])
@pytest.mark.parametrize('split', [False, True])
def test_outstanding_retains_physical_payment_key_without_counting_its_fx_journal_twice(raw, correction, split):
    key = ComponentKey('receivable', 'AR', 'USD', (('cost_center', 'COST'),))
    journal = ExchangeObservation('JOURNAL', 'RECEIPT', '3', 'ADVANCE',
        LedgerMovement(key, D(correction), D(0), D(0)), ())
    movements = (LedgerMovement(key, -D('15.62'), -D(5), -D(5)),)
    if split:
        movements = (LedgerMovement(key, -D('10.00'), -D(3), -D(3)),
            LedgerMovement(key, -D('5.62'), -D(2), -D(2)))
    observation = CollectionObservation(('Payment Entry', 'RECEIPT'), False,
        ((), (), ('exchange', (journal,))), (SettlementPart('cash', movements),), ())
    assert payment_receivable(observation, SimpleNamespace(name='ADVANCE')) == {key: (-D(raw), -D(5))}
    assert observation.parts[0].movements == movements
    assert payment_receivable(observation, SimpleNamespace(name='OTHER')) == {key: (-D('15.62'), -D(5))}


def test_fx_with_an_unowned_dimension_cannot_be_subtracted_from_payment_outstanding():
    key = ComponentKey('receivable', 'AR', 'USD', (('cost_center', 'COST'),))
    other = ComponentKey('receivable', 'AR', 'USD', (('cost_center', 'OTHER'),))
    journal = ExchangeObservation('JOURNAL', 'RECEIPT', '3', 'ADVANCE',
        LedgerMovement(other, D('4.38'), D(0), D(0)), ())
    observation = CollectionObservation(('Payment Entry', 'RECEIPT'), False,
        ((), (), ('exchange', (journal,))),
        (SettlementPart('cash', (LedgerMovement(key, -D('15.62'), -D(5), -D(5)),)),), ())
    with pytest.raises(AdvanceLedgerBudgetError, match='advance_reconciliation_outstanding_scope'):
        payment_receivable(observation, SimpleNamespace(name='ADVANCE'))
