"""Recorded source/target AR identities through native posting and PLE queries.

Only owned temporary Unix SQL is used. Monetary/native ledger bodies execute;
source ORM, master validation, status/notification services remain explicit seams.
No installed posting, Company rehearsal or authority acceptance is claimed.
"""

from decimal import Decimal as D
import copy

import frappe
import pytest
from zatca_erpgulf.ksa_compliance.advance_ledger_budget import AdvanceLedgerBudgetError

from zatca_erpgulf.zatca_erpgulf import advance_deduction as advances, advance_ledger_release as release
from zatca_erpgulf.zatca_erpgulf.advance_collection_evidence import settlement_marker
from zatca_erpgulf.zatca_erpgulf.tests.test_advance_ledger_release_mariadb import (
    pytestmark, isolated_server, connections, ledger_connection, setup_case, merged_pos_original,
    store_doc, store_gl, new_final, return_document,
)
from zatca_erpgulf.zatca_erpgulf.tests.test_advance_ledger_posting_mariadb import posting_doc
from zatca_erpgulf.zatca_erpgulf.tests.test_advance_financial_pipeline import allocate, bind_gl
from zatca_erpgulf.zatca_erpgulf.tests.test_native_financial_calculation import NativeRecord
from zatca_erpgulf.zatca_erpgulf.tests.test_advance_receivable_projection_mariadb import cash_rows, save_extra_cash
from zatca_erpgulf.zatca_erpgulf.tests.test_advance_outstanding_refresh_mariadb import final_pos, stored, native_expected
from zatca_erpgulf.zatca_erpgulf.tests.test_calculation_precision import upstream16
from zatca_erpgulf.zatca_erpgulf.template_vat_source import DeclaredVatError


CURRENCIES = [('USD', source, target) for source in ('USD', 'SAR') for target in ('USD', 'SAR')]+[
    ('SAR', 'SAR', 'SAR')]


def funded_source(c, connection, cash, write_off):
    if write_off:
        assert cash == 225
        merged_pos_original(c, connection, write_off=True)
    else:
        save_extra_cash(connection, c.advance, cash_rows(c, c.advance, cash))


def destination(c, currency):
    c.currencies['AR2'] = currency
    c.doc.debit_to, c.doc.party_account_currency = 'AR2', currency


def ordinary_return(c, major, *, self_outstanding):
    returned = return_document(c, major, c.flt, name='RETURN', total=-57.5, fraction=.5)
    returned.update_outstanding_for_self = int(self_outstanding)
    returned.is_internal_transfer = lambda: False
    returned.against_income_account, returned.use_company_roundoff_cost_center = 'SALES', 0
    for item in returned.items:
        item.income_account, item.cost_center, item.project = 'SALES', 'COST', None
        item.is_fixed_asset, item.enable_deferred_revenue = False, False
    for tax in returned.taxes: tax.cost_center = 'COST'
    return returned


@pytest.mark.parametrize('major', [15, 16])
@pytest.mark.parametrize('invoice_currency,source_currency,target_currency', CURRENCIES)
@pytest.mark.parametrize('cash,write_off', [(50, False), (230, False), (225, True)])
@pytest.mark.parametrize('paid', [False, True])
def test_native_posting_preserves_recorded_money_and_updates_both_real_ar_accounts(
        monkeypatch, upstream16, ledger_connection, major, invoice_currency, source_currency, target_currency,
        cash, write_off, paid):
    c = setup_case(monkeypatch, upstream16, ledger_connection, major, currency=invoice_currency, party=source_currency)
    funded_source(c, ledger_connection, cash, write_off)
    destination(c, target_currency)
    allocate(c, 115)
    transfer = D(50 if cash == 50 else 115)
    if paid: final_pos(c, float(D(230)-transfer))
    store_doc(ledger_connection, c.doc)
    doc, _, _ = posting_doc(c, ledger_connection, monkeypatch)
    doc.make_gl_entries()
    plan = doc.flags.zatca_advance_ledger_plan[0]
    assert (plan.settlement_target.name, plan.settlement_target.account, plan.settlement_target.currency) == (
        doc.name, 'AR2', target_currency)
    rows = c.runtime.db.sql("SELECT * FROM `tabGL Entry` WHERE voucher_no='FINAL'", (), as_dict=True)
    pair = [row for row in rows if row.voucher_detail_no in (
        settlement_marker('FINAL-ADVANCE', 'cash'), settlement_marker('FINAL-ADVANCE', 'write_off'))]
    source_legs = [row for row in pair if row.against_voucher == 'ADVANCE']
    target_legs = [row for row in pair if row.against_voucher == 'FINAL']
    assert {row.account for row in source_legs} == {'AR'}
    assert {row.account for row in target_legs} == {'AR2'}
    transferred_base = transfer if invoice_currency == 'SAR' else D('156.17' if cash == 50 else '359.20')
    assert sum(row.debit for row in source_legs) == sum(row.credit for row in target_legs) == transferred_base
    assert sum(row.debit_in_transaction_currency for row in source_legs) == transfer
    assert sum(row.credit_in_transaction_currency for row in target_legs) == transfer
    assert sum(row.debit_in_account_currency for row in source_legs) == (
        transferred_base if source_currency == 'SAR' else transfer)
    assert sum(row.credit_in_account_currency for row in target_legs) == (
        transferred_base if target_currency == 'SAR' else transfer)
    if write_off:
        assert [(part.kind, -sum(row.transaction for row in part.movements)) for part in plan.settlements] == [
            ('cash', D('112.50')), ('write_off', D('2.50'))]
    principal = D(230) if invoice_currency == 'SAR' else D('718.39')
    original_cash = (D(cash+(5 if write_off else 0)) if invoice_currency == 'SAR' else
        D('156.17') if cash == 50 else D('718.40') if write_off else D('718.39'))
    original_outstanding = (principal-original_cash-(D(115) if invoice_currency == 'SAR' else D('359.20'))+transferred_base
        if source_currency == 'SAR' else D(230)-D(cash+(5 if write_off else 0))-D(115)+transfer)
    own_paid = D(230)-transfer if paid else D(0)
    final_outstanding = (principal-transferred_base-D(str(c.flt(float(own_paid)*doc.conversion_rate, 2)))
        if target_currency == 'SAR' else D(230)-transfer-own_paid)
    assert stored(ledger_connection, 'ADVANCE') == native_expected(c, 'ADVANCE') == original_outstanding
    assert stored(ledger_connection, 'FINAL') == native_expected(c, 'FINAL', account='AR2') == final_outstanding
    # Exact replay uses the same source budget and target descriptor, including
    # cases where two account-currency values deliberately use different units.
    replay = advances.append_advance_deduction_gl_entries(doc, [])
    assert doc.flags.zatca_advance_ledger_plan[0] == plan
    assert {row.account for row in replay if row.against_voucher == 'FINAL'} == {'AR2'}
    release.finalize_posted_releases(c.runtime, doc)


@pytest.mark.parametrize('major', [15, 16])
@pytest.mark.parametrize('source_currency,target_currency', [('USD', 'SAR'), ('SAR', 'USD')])
@pytest.mark.parametrize('cash,write_off', [(50, False), (230, False), (225, True)])
@pytest.mark.parametrize('self_outstanding', [False, True])
def test_partial_return_reverses_original_source_vectors_in_the_actual_target_account(
        monkeypatch, upstream16, ledger_connection, major, source_currency, target_currency,
        cash, write_off, self_outstanding):
    c = setup_case(monkeypatch, upstream16, ledger_connection, major, party=source_currency)
    funded_source(c, ledger_connection, cash, write_off)
    destination(c, target_currency)
    allocate(c, 115)
    final_pos(c, 180 if cash == 50 else 115)
    store_doc(ledger_connection, c.doc)
    doc, _, _ = posting_doc(c, ledger_connection, monkeypatch)
    doc.make_gl_entries()
    previous_final = stored(ledger_connection, 'FINAL')
    returned = ordinary_return(c, major, self_outstanding=self_outstanding)
    c.doc = returned
    final_pos(c, -90 if cash == 50 else -57.5)
    returned.outstanding_amount = -25 if cash == 50 else -57.5
    advances.validate_sales_invoice_advance_deductions_on_submit(returned)
    ret, _, _ = posting_doc(c, ledger_connection, monkeypatch, install_ledger=False)
    store_doc(ledger_connection, ret)
    ret.make_gl_entries()
    plan = ret.flags.zatca_advance_ledger_plan[0]
    assert sum(row.transaction for part in plan.settlements for row in part.movements) == D(
        25 if cash == 50 else '57.50')
    if write_off:
        assert [(part.kind, sum(row.transaction for row in part.movements)) for part in plan.settlements] == [
            ('cash', D('56.25')), ('write_off', D('1.25'))]
    target = 'RETURN' if self_outstanding else 'FINAL'
    assert (plan.settlement_target.name, plan.settlement_target.account) == (target, 'AR2')
    assert stored(ledger_connection, target) == native_expected(c, target, account='AR2')
    if self_outstanding: assert stored(ledger_connection, target) == D(0)
    else: assert stored(ledger_connection, target) == previous_final
    expected_source = (D('147.50') if source_currency == 'USD' and cash == 50 else
        D('460.70') if cash == 50 else D('-.01') if source_currency == 'SAR' and write_off else D(0))
    assert stored(ledger_connection, 'ADVANCE') == native_expected(c, 'ADVANCE') == expected_source


@pytest.mark.parametrize('fault', ['target-account', 'target-currency', 'target-account-amount', 'dimension',
    'reference', 'header-account', 'header-customer', 'header-currency', 'account-metadata'])
def test_posted_pair_stays_bound_to_both_actual_accounts_and_submitted_header(
        monkeypatch, upstream16, ledger_connection, fault):
    c = setup_case(monkeypatch, upstream16, ledger_connection, 16)
    funded_source(c, ledger_connection, 230, False)
    destination(c, 'SAR'); allocate(c, 115); store_doc(ledger_connection, c.doc)
    doc, _, _ = posting_doc(c, ledger_connection, monkeypatch)
    doc.make_gl_entries()
    marker = settlement_marker('FINAL-ADVANCE', 'cash')
    with ledger_connection.cursor() as cursor:
        if fault == 'target-account':
            cursor.execute("UPDATE `tabGL Entry` SET account='AR',account_currency='USD',credit_in_account_currency=115 WHERE voucher_no='FINAL' AND against_voucher='FINAL' AND voucher_detail_no=%s", (marker,))
        elif fault == 'target-currency':
            cursor.execute("UPDATE `tabGL Entry` SET account_currency='USD' WHERE voucher_no='FINAL' AND against_voucher='FINAL' AND voucher_detail_no=%s", (marker,))
        elif fault == 'target-account-amount':
            cursor.execute("UPDATE `tabGL Entry` SET credit_in_account_currency=115 WHERE voucher_no='FINAL' AND against_voucher='FINAL' AND voucher_detail_no=%s", (marker,))
        elif fault == 'dimension':
            cursor.execute("UPDATE `tabGL Entry` SET project='OTHER' WHERE voucher_no='FINAL' AND voucher_detail_no=%s", (marker,))
        elif fault == 'reference':
            cursor.execute("UPDATE `tabGL Entry` SET against_voucher='OTHER' WHERE voucher_no='FINAL' AND against_voucher='FINAL' AND voucher_detail_no=%s", (marker,))
        elif fault == 'header-account':
            c.currencies['AR3'] = 'SAR'
            cursor.execute("UPDATE `tabSales Invoice` SET debit_to='AR3' WHERE name='FINAL'")
        elif fault == 'header-customer': cursor.execute("UPDATE `tabSales Invoice` SET customer='OTHER' WHERE name='FINAL'")
        elif fault == 'header-currency': cursor.execute("UPDATE `tabSales Invoice` SET currency='EUR' WHERE name='FINAL'")
        else: c.currencies['AR2'] = 'USD'
    with pytest.raises(AdvanceLedgerBudgetError): release.verify_posted_releases(c.runtime, doc)


@pytest.mark.parametrize('major', [15, 16])
@pytest.mark.parametrize('first_currency', ['USD', 'SAR'])
def test_one_source_budget_reuses_history_with_different_final_accounts_and_currencies(
        monkeypatch, upstream16, ledger_connection, major, first_currency):
    c = setup_case(monkeypatch, upstream16, ledger_connection, major)
    funded_source(c, ledger_connection, 230, False)
    destination(c, first_currency); allocate(c, 115); store_doc(ledger_connection, c.doc)
    first, _, _ = posting_doc(c, ledger_connection, monkeypatch); first.make_gl_entries()
    new_final(c, 'SECOND')
    other_currency = 'SAR' if first_currency == 'USD' else 'USD'
    c.currencies['AR3'] = other_currency
    c.receivable_accounts.add('AR3')
    with ledger_connection.cursor() as cursor:
        cursor.execute("INSERT INTO `tabAccount` VALUES ('AR3','Receivable',%s)", (c.doc.company,))
    c.doc.debit_to, c.doc.party_account_currency = 'AR3', other_currency
    allocate(c, 115); store_doc(ledger_connection, c.doc)
    second, _, _ = posting_doc(c, ledger_connection, monkeypatch, install_ledger=False)
    second.make_gl_entries()
    assert second.flags.zatca_advance_ledger_plan[0].settlement_target.account == 'AR3'
    assert stored(ledger_connection, 'ADVANCE') == D(0)
    assert stored(ledger_connection, 'FINAL') == native_expected(c, 'FINAL', account='AR2') == (
        D('359.19') if first_currency == 'SAR' else D(115))
    assert stored(ledger_connection, 'SECOND') == native_expected(c, 'SECOND', account='AR3') == (
        D('359.20') if other_currency == 'SAR' else D(115))


@pytest.mark.parametrize('major', [15, 16])
@pytest.mark.parametrize('target_currency', ['SAR', 'USD'])
def test_multiple_original_ar_accounts_share_one_final_without_merging_their_budgets(
        monkeypatch, upstream16, ledger_connection, major, target_currency):
    c = setup_case(monkeypatch, upstream16, ledger_connection, major)
    funded_source(c, ledger_connection, 230, False)
    other = copy.copy(c.advance)
    other.name, other.flags, other.debit_to, other.party_account_currency = 'OTHER-ADVANCE', frappe._dict(), 'AR3', 'SAR'
    other.custom_uuid = '40000000-0000-4000-8000-000000000003'
    c.currencies['AR3'] = 'SAR'
    c.documents[other.name] = other
    bind_gl(other, c.methods)
    rows = []
    for method in ('make_customer_gl_entry', 'make_tax_gl_entries', 'make_item_gl_entries', 'make_precision_loss_gl_entry'):
        c.methods[method](other, rows)
    c.methods['process_debit_credit_difference'](rows)
    rows.extend(cash_rows(c, other, 230))
    other.set_transaction_currency_and_rate_in_gl_map(rows)
    store_doc(ledger_connection, other); store_gl(ledger_connection, other, rows)
    destination(c, target_currency)
    c.doc.custom_zatca_advance_deduction_details = [NativeRecord(name='FINAL-A', idx=1, advance_invoice='ADVANCE', allocated_total_amount=115),
        NativeRecord(name='FINAL-B', idx=2, advance_invoice=other.name, allocated_total_amount=115)]
    advances.validate_sales_invoice_advance_deductions(c.doc)
    store_doc(ledger_connection, c.doc)
    doc, _, _ = posting_doc(c, ledger_connection, monkeypatch)
    doc.make_gl_entries()
    assert len(doc.flags.zatca_advance_ledger_plan) == 2
    assert {row.key.account for plan in doc.flags.zatca_advance_ledger_plan for part in plan.settlements
        for row in part.movements} == {'AR', 'AR3'}
    assert {plan.settlement_target.account for plan in doc.flags.zatca_advance_ledger_plan} == {'AR2'}
    assert stored(ledger_connection, 'ADVANCE') == stored(ledger_connection, 'OTHER-ADVANCE') == D(0)
    assert stored(ledger_connection, 'FINAL') == native_expected(c, 'FINAL', account='AR2') == (
        D('-.01') if target_currency == 'SAR' else D(0))


@pytest.mark.parametrize('major', [15, 16])
@pytest.mark.parametrize('self_outstanding', [False, True])
def test_return_account_change_requires_its_own_native_target_instead_of_retargeting_the_original(
        monkeypatch, upstream16, ledger_connection, major, self_outstanding):
    c = setup_case(monkeypatch, upstream16, ledger_connection, major)
    funded_source(c, ledger_connection, 50, False)
    destination(c, 'SAR'); allocate(c, 115); final_pos(c, 180); store_doc(ledger_connection, c.doc)
    first, _, _ = posting_doc(c, ledger_connection, monkeypatch); first.make_gl_entries()
    returned = ordinary_return(c, major, self_outstanding=self_outstanding)
    c.currencies['AR3'] = 'USD'; c.receivable_accounts.add('AR3')
    with ledger_connection.cursor() as cursor:
        cursor.execute("INSERT INTO `tabAccount` VALUES ('AR3','Receivable',%s)", (c.doc.company,))
    returned.debit_to, returned.party_account_currency, returned.outstanding_amount = 'AR3', 'USD', -25
    c.doc = returned; final_pos(c, -90)
    advances.validate_sales_invoice_advance_deductions_on_submit(returned)
    ret, core, _ = posting_doc(c, ledger_connection, monkeypatch, install_ledger=False)
    store_doc(ledger_connection, ret)
    if not self_outstanding:
        with pytest.raises(DeclaredVatError, match='advance_settlement_return_account'): ret.make_gl_entries()
        assert core == []
    else:
        ret.make_gl_entries()
        assert ret.flags.zatca_advance_ledger_plan[0].settlement_target.account == 'AR3'
        assert stored(ledger_connection, 'RETURN') == native_expected(c, 'RETURN', account='AR3') == D(0)
        assert stored(ledger_connection, 'ADVANCE') == D('147.50')
