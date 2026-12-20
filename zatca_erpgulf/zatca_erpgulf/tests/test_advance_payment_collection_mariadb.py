"""Join pinned native receipt monetary builders to actual private consumers.

This qualifies ordinary party-account receipt allocation, not an installed
PaymentEntry lifecycle or the separate-advance-account/reconciliation workflow.
Receipt master data, GL metadata and insertion are explicit fixture boundaries.
No live schema, receipt, site, connection or authority is used.
"""

from decimal import Decimal as D
from types import MethodType

import frappe
import pytest

from zatca_erpgulf.zatca_erpgulf import advance_deduction as advances
from zatca_erpgulf.zatca_erpgulf.tests.test_advance_financial_pipeline import allocate
from zatca_erpgulf.zatca_erpgulf.tests.test_advance_receivable_projection_mariadb import native_consumers
from zatca_erpgulf.zatca_erpgulf.tests.test_advance_ledger_release_mariadb import (
    pytestmark, isolated_server, connections, ledger_connection, setup_case, store_doc, store_gl,
)
from zatca_erpgulf.zatca_erpgulf.tests.test_calculation_precision import upstream16
from zatca_erpgulf.zatca_erpgulf.tests.test_native_financial_calculation import NativeRecord


def native_receipt(c, allocated, *, amount=230, reference_name=None, name='RECEIPT',
                   refund=False, extra_references=(), signed_refund=False):
    """Use native party/bank arithmetic; do not model an allocated cash header."""
    payment = NativeRecord(doctype='Payment Entry', name=name, docstatus=1, company=c.doc.company,
        customer=c.doc.customer, party=c.doc.customer, party_type='Customer', payment_type='Pay' if refund else 'Receive',
        posting_date=c.doc.posting_date, cost_center='COST', party_account='AR',
        party_account_currency=c.doc.party_account_currency, currency=c.doc.currency,
        paid_from='AR', paid_to='BANK', paid_from_account_currency=c.doc.party_account_currency,
        paid_to_account_currency='SAR', paid_amount=amount,
        received_amount=c.flt(amount*c.doc.conversion_rate, 2),
        base_paid_amount=c.flt(amount*c.doc.conversion_rate, 2),
        base_received_amount=c.flt(amount*c.doc.conversion_rate, 2),
        transaction_currency=c.doc.currency, transaction_exchange_rate=c.doc.conversion_rate,
        source_exchange_rate=c.doc.conversion_rate, target_exchange_rate=1,
        book_advance_payments_in_separate_party_account=0,
        unallocated_amount=amount-allocated-sum(value for _, value in extra_references), references=[],
        deductions=[], taxes=[], difference_amount=0)
    references = ([(reference_name or c.doc.name, allocated)] if allocated else []) + list(extra_references)
    if signed_refund:
        assert refund
        references = [(reference, -value) for reference, value in references]
    payment.references = [NativeRecord(name=name+'-REFERENCE-'+str(index), reference_doctype='Sales Invoice',
        reference_name=reference, allocated_amount=value, exchange_rate=c.doc.conversion_rate,
        advance_voucher_type=None, advance_voucher_no=None) for index, (reference, value) in enumerate(references)]
    payment.total_allocated_amount = allocated+sum(value for _, value in extra_references)
    payment.base_total_allocated_amount = abs(c.flt(sum(c.flt(value*c.doc.conversion_rate, 2) for _, value in references), 2))
    if refund:
        for field in ('paid_from', 'paid_from_account_currency', 'paid_amount', 'source_exchange_rate'):
            other = {'paid_from': 'paid_to', 'paid_from_account_currency': 'paid_to_account_currency',
                'paid_amount': 'received_amount', 'source_exchange_rate': 'target_exchange_rate'}[field]
            first, second = payment.get(field), payment.get(other)
            setattr(payment, field, second)
            setattr(payment, other, first)
    payment.precision = lambda field: 2
    return payment, receipt_rows(c, payment)


def receipt_rows(c, payment):
    """Native currency selection/party/bank/rounding with a metadata-only seam."""
    c.methods['get_advance_payment_doctypes'] = lambda: ['Sales Order', 'Purchase Order']
    def get_value(dt, name, field):
        assert (dt, name, field) == ('Party Type', 'Customer', 'account_type')
        return 'Receivable'
    c.runtime.db.get_value = get_value
    c.methods['set_transaction_currency_and_rate'](payment)
    # Native AccountsController skips default account conversion for Payment
    # Entry. This seam supplies only GL metadata and the builder's exact fields.
    def gl_dict(values, account_currency=None, item=None):
        return frappe._dict(dict(company=payment.company, voucher_type=payment.doctype, voucher_no=payment.name,
            account_currency=values.get('account_currency') or account_currency or 'SAR', debit=0, credit=0,
            debit_in_account_currency=0, credit_in_account_currency=0, debit_in_transaction_currency=0,
            credit_in_transaction_currency=0, party=None, party_type=None, cost_center=None, project=None,
            finance_book=None, due_date=None, voucher_detail_no=None, against_voucher=None,
            against_voucher_type=None, advance_voucher_no=None, remarks=None,
            posting_date=payment.posting_date, transaction_currency=payment.transaction_currency,
            transaction_exchange_rate=payment.transaction_exchange_rate) | values)
    payment.get_gl_dict = gl_dict
    for name in ('get_exchange_rate', 'calculate_base_allocated_amount_for_reference'):
        setattr(payment, name, MethodType(c.methods[name], payment))
    rows = []
    c.methods['add_party_gl_entries'](payment, rows)
    c.methods['add_bank_gl_entries'](payment, rows)
    rows = c.methods['toggle_debit_credit_if_negative'](rows)
    # Native save_entries owns this stage. In particular a partially allocated
    # foreign receipt can require a base-only Round Off cent; do not insert its
    # raw unallocated multiplication as though it were a completed posting.
    c.methods['process_debit_credit_difference'](rows)
    return rows


@pytest.mark.parametrize('major', [15, 16])
@pytest.mark.parametrize('currency', ['SAR', 'USD'])
@pytest.mark.parametrize('allocated', [0, 115, 230])
def test_native_receipt_allocation_is_distinct_from_the_fiscal_prepaid_amount(
        monkeypatch, upstream16, ledger_connection, major, currency, allocated):
    c = setup_case(monkeypatch, upstream16, ledger_connection, major, currency=currency, party=currency)
    c.advance.custom_zatca_payment_entry = 'RECEIPT'
    c.doc.custom_zatca_prepaid_amount = 0
    allocate(c, 115)
    store_doc(ledger_connection, c.doc)
    rows = []
    for name in ('make_customer_gl_entry', 'make_tax_gl_entries', 'make_item_gl_entries', 'make_precision_loss_gl_entry'):
        c.methods[name](c.doc, rows)
    c.methods['process_debit_credit_difference'](rows)
    c.doc.set_transaction_currency_and_rate_in_gl_map(rows)
    advances.append_advance_deduction_gl_entries(c.doc, rows)
    store_gl(ledger_connection, c.doc, rows)
    payment, cash = native_receipt(c, allocated)
    assert sum(D(str(row.debit))-D(str(row.credit)) for row in cash) == 0
    assert sum(D(str(row.debit_in_transaction_currency))-D(str(row.credit_in_transaction_currency)) for row in cash) == 0
    rounding = sum((D(str(row.debit))-D(str(row.credit)) for row in cash if row.account == 'ROUND'), D(0))
    assert rounding == (D('.01') if currency == 'USD' and allocated == 115 else D(0))
    # Actual native receipt mapping controls both its final reference and its
    # still-unallocated credit. Only the synthetic insertion boundary is ours.
    store_gl(ledger_connection, payment, cash)
    current = native_consumers(c, ledger_connection, major)()
    assert current == {'ADVANCE': D(115), 'FINAL': D(230-allocated)}
    mapped = c.methods['get_payment_ledger_entries'](cash)
    assert sum(D(str(row.amount_in_account_currency)) for row in mapped) == D(-230)
    assert sum((D(str(row.amount_in_account_currency)) for row in mapped
        if row.against_voucher_no == 'RECEIPT'), D(0)) == D(allocated-230)
    assert sum((D(str(row.amount_in_account_currency)) for row in mapped
        if row.against_voucher_no == c.doc.name), D(0)) == -D(allocated)
    assert c.doc.custom_zatca_prepaid_amount == 115
    # An unconditional transfer of another115 to the final would reduce its
    # receivable a second time even though this native receipt already owns its
    # actual cash allocation. These are source-mode facts, not adoption approval.
    assert current['FINAL']-D(115) == D(115-allocated)
    if allocated:
        assert payment.references[0].exchange_gain_loss == 0
    c.doc.save.assert_not_called()
    c.advance.save.assert_not_called()
