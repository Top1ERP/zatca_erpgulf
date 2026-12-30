"""Matched ordinary receipts retain their original attribution and precision."""

from decimal import Decimal as D
from types import SimpleNamespace

import frappe
import pytest

from zatca_erpgulf.zatca_erpgulf.reconciled_payment_collection import project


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
