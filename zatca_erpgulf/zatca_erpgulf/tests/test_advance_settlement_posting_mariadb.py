"""Adopted paired settlement, actual fiscal reader and native private consumers.

Source/master ORM and insertion are explicit seams. Only NEW owned Unix SQL is
used. Native15/16 monetary, merging, PLE and outstanding bodies execute; this is
not installed posting or acceptance of the separately exposed final FX cent.
"""

from decimal import Decimal as D

import frappe
import pytest

from zatca_erpgulf.zatca_erpgulf import advance_deduction as advances, advance_ledger_release as release
from zatca_erpgulf.zatca_erpgulf.advance_collection_evidence import settlement_marker
from zatca_erpgulf.zatca_erpgulf.tests.test_advance_financial_pipeline import allocate
from zatca_erpgulf.zatca_erpgulf.tests.test_advance_ledger_release_mariadb import (
    pytestmark, isolated_server, connections, ledger_connection, setup_case, merged_pos_original,
    post_allocation, new_final, store_doc, store_gl, return_document,
)
from zatca_erpgulf.zatca_erpgulf.tests.test_advance_ledger_posting_mariadb import posting_doc
from zatca_erpgulf.zatca_erpgulf.tests.test_advance_receivable_projection_mariadb import (
    cash_rows, save_extra_cash,
)
from zatca_erpgulf.zatca_erpgulf.tests.test_calculation_precision import upstream16
from zatca_erpgulf.zatca_erpgulf.template_vat_source import DeclaredVatError


@pytest.mark.parametrize('major', [15, 16])
@pytest.mark.parametrize('currency,party', [('SAR', 'SAR'), ('USD', 'USD'), ('USD', 'SAR')])
@pytest.mark.parametrize('write_off', [False, True])
def test_actual_writer_moves_cash_and_write_off_without_changing_fiscal_components(
        monkeypatch, upstream16, ledger_connection, major, currency, party, write_off):
    c = setup_case(monkeypatch, upstream16, ledger_connection, major, currency=currency, party=party)
    merged_pos_original(c, ledger_connection, write_off=write_off)
    first = post_allocation(c, ledger_connection, 115)
    parts = c.doc.flags.zatca_advance_ledger_plan[0].settlements
    assert [(part.kind, -sum(row.transaction for row in part.movements)) for part in parts] == (
        [('cash', D('112.50')), ('write_off', D('2.50'))] if write_off else [('cash', D(115))])
    for kind in ('cash', 'write_off'):
        pair = [row for row in first if row.get('voucher_detail_no') == settlement_marker('FINAL-ADVANCE', kind)]
        assert sum(D(str(row.debit))-D(str(row.credit)) for row in pair) == 0
        assert sum(D(str(row.debit_in_transaction_currency))-D(str(row.credit_in_transaction_currency)) for row in pair) == 0
    new_final(c, 'SECOND'); second = post_allocation(c, ledger_connection, 115)
    with ledger_connection.cursor() as cursor:
        cursor.execute("SELECT sum(debit-credit),sum(debit_in_account_currency-credit_in_account_currency),sum(debit_in_transaction_currency-credit_in_transaction_currency) FROM `tabGL Entry` WHERE account='AR' AND against_voucher='ADVANCE'")
        assert cursor.fetchone() == (D(0), D(0), D(0))
    # No cash/expense/stock/income/VAT amount is added by the transfer itself.
    assert not any(row.account in ('BANK', 'BANK2', 'WRITE') for row in first+second)


@pytest.mark.parametrize('major', [15, 16])
@pytest.mark.parametrize('funded', [50, 230])
@pytest.mark.parametrize('self_outstanding', [False, True])
def test_partial_returns_reverse_the_funded_share_and_bind_the_native_return_target(
        monkeypatch, upstream16, ledger_connection, major, funded, self_outstanding):
    c = setup_case(monkeypatch, upstream16, ledger_connection, major)
    save_extra_cash(ledger_connection, c.advance, cash_rows(c, c.advance, funded))
    post_allocation(c, ledger_connection, 115)
    for name in ('RETURN1', 'RETURN2'):
        doc = return_document(c, major, c.flt, name=name, total=-57.5, fraction=.5)
        doc.update_outstanding_for_self = int(self_outstanding)
        advances.validate_sales_invoice_advance_deductions_on_submit(doc)
        store_doc(ledger_connection, doc)
        rows = advances.append_advance_deduction_gl_entries(doc, [])
        part = doc.flags.zatca_advance_ledger_plan[0].settlements[0]
        assert sum(row.transaction for row in part.movements) == D(25 if funded == 50 else '57.50')
        target = doc.name if self_outstanding else 'FINAL'
        assert {row.against_voucher for row in rows if row.get('voucher_detail_no') == settlement_marker(name+'-ADVANCE', 'cash')} == {
            'ADVANCE', target}
        store_gl(ledger_connection, doc, rows)
        release.verify_posted_releases(c.runtime, doc)
    new_final(c, 'REUSE'); post_allocation(c, ledger_connection, 230)
    assert -sum(row.transaction for part in c.doc.flags.zatca_advance_ledger_plan[0].settlements
        for row in part.movements) == D(funded)


@pytest.mark.parametrize('fault', ['missing-leg', 'balanced-overdrawn', 'dimension', 'return-target',
    'legacy-untagged', 'deleted-child', 'cancelled-parent', 'external-receipt'])
def test_funding_and_orphan_guards_hold_before_extending_the_callers_map(
        monkeypatch, upstream16, ledger_connection, fault):
    c = setup_case(monkeypatch, upstream16, ledger_connection, 16)
    save_extra_cash(ledger_connection, c.advance, cash_rows(c, c.advance, 50))
    post_allocation(c, ledger_connection, 115)
    marker = settlement_marker('FINAL-ADVANCE', 'cash')
    with ledger_connection.cursor() as cursor:
        if fault == 'missing-leg':
            cursor.execute("DELETE FROM `tabGL Entry` WHERE voucher_no='FINAL' AND voucher_detail_no=%s AND against_voucher='FINAL'", (marker,))
        elif fault == 'balanced-overdrawn':
            # Keep BOTH legs equal, correctly referenced and below fiscal115;
            # only the independently proved actual50 collection rejects60.
            cursor.execute("UPDATE `tabGL Entry` SET debit=debit*1.2,credit=credit*1.2,debit_in_account_currency=debit_in_account_currency*1.2,credit_in_account_currency=credit_in_account_currency*1.2,debit_in_transaction_currency=debit_in_transaction_currency*1.2,credit_in_transaction_currency=credit_in_transaction_currency*1.2 WHERE voucher_no='FINAL' AND voucher_detail_no=%s", (marker,))
        elif fault == 'dimension':
            cursor.execute("UPDATE `tabGL Entry` SET project='OTHER' WHERE voucher_no='FINAL' AND voucher_detail_no=%s", (marker,))
        elif fault == 'return-target':
            cursor.execute("UPDATE `tabGL Entry` SET against_voucher='OTHER' WHERE voucher_no='FINAL' AND voucher_detail_no=%s AND against_voucher='FINAL'", (marker,))
        elif fault == 'legacy-untagged':
            cursor.execute("DELETE FROM `tabGL Entry` WHERE voucher_no='FINAL' AND voucher_detail_no=%s", (marker,))
            cursor.execute("UPDATE `tabGL Entry` SET voucher_detail_no=NULL WHERE voucher_no='FINAL' AND account='AR'")
        elif fault == 'deleted-child':
            # Leave only the paired source leg as an against-original reference;
            # fiscal-only orphan checking would miss this active money movement.
            cursor.execute("DELETE FROM `tabZATCA Sales Invoice Advance Deduction` WHERE parent='FINAL'")
            cursor.execute("DELETE FROM `tabGL Entry` WHERE voucher_no='FINAL' AND voucher_detail_no!=%s", (marker,))
        elif fault == 'cancelled-parent': cursor.execute("UPDATE `tabSales Invoice` SET docstatus=2 WHERE name='FINAL'")
        else:
            cursor.execute("INSERT INTO `tabGL Entry` (name,company,voucher_type,voucher_no,account,account_currency,transaction_currency,party_type,party,against_voucher_type,against_voucher,is_cancelled,credit,credit_in_account_currency,credit_in_transaction_currency) VALUES ('EXTERNAL',%s,'Payment Entry','RECEIPT','AR','USD','USD','Customer',%s,'Sales Invoice','ADVANCE',0,1,1,1)",
                (c.advance.company, c.advance.customer))
    if fault == 'external-receipt':
        # The new reader opens the saved receipt instead of rejecting every
        # external GL reference. Model Frappe's missing-document exception, not
        # the generic fixture dictionary's unrelated KeyError. Active orphan GL
        # must still hold before the caller's map changes.
        get_doc = c.runtime.get_doc
        def absent_receipt(dt, name, **options):
            if (dt, name) == ('Payment Entry', 'RECEIPT'):
                assert options == {'for_update': True}
                raise frappe.DoesNotExistError('Owned fixture receipt missing')
            return get_doc(dt, name, **options)
        c.runtime.get_doc = absent_receipt
    new_final(c, 'NEXT'); allocate(c, 115); store_doc(ledger_connection, c.doc)
    before = [frappe._dict(account='EXISTING', debit=1, credit=1)]
    with pytest.raises(DeclaredVatError, match='recorded ledger'):
        advances.append_advance_deduction_gl_entries(c.doc, before)
    assert len(before) == 1 and c.runtime.log_error.call_count == 1


@pytest.mark.parametrize('major', [15, 16])
@pytest.mark.parametrize('repost', [False, True])
def test_paired_writer_survives_native_outer_posting_without_ending_the_transaction(
        monkeypatch, upstream16, ledger_connection, major, repost):
    c = setup_case(monkeypatch, upstream16, ledger_connection, major)
    merged_pos_original(c, ledger_connection, write_off=True)
    allocate(c, 115); store_doc(ledger_connection, c.doc)
    doc, core, _ = posting_doc(c, ledger_connection, monkeypatch)
    doc.make_gl_entries(from_repost=repost)
    assert len(core) == 1
    assert {part.kind for part in doc.flags.zatca_advance_ledger_plan[0].settlements} == {'cash', 'write_off'}
    release.verify_posted_releases(c.runtime, doc)
    ledger_connection.rollback()
    with ledger_connection.cursor() as cursor:
        cursor.execute('SELECT count(*) FROM `tabGL Entry`')
        assert cursor.fetchone()[0] == 0


@pytest.mark.parametrize('major', [15, 16])
def test_return_cannot_hide_an_unrelated_overdrawn_original_fiscal_pool(
        monkeypatch, upstream16, ledger_connection, major):
    c = setup_case(monkeypatch, upstream16, ledger_connection, major)
    post_allocation(c, ledger_connection, 115)
    new_final(c, 'SECOND'); post_allocation(c, ledger_connection, 115)
    # Keep the second recorded allocation internally balanced and matching its
    # child. It now consumes230 after the first115 from an original230 pool.
    with ledger_connection.cursor() as cursor:
        cursor.execute("UPDATE `tabZATCA Sales Invoice Advance Deduction` SET allocated_total_amount=allocated_total_amount*2,allocated_taxable_amount=allocated_taxable_amount*2,allocated_tax_amount=allocated_tax_amount*2 WHERE parent='SECOND'")
        cursor.execute("UPDATE `tabGL Entry` SET debit=debit*2,credit=credit*2,debit_in_account_currency=debit_in_account_currency*2,credit_in_account_currency=credit_in_account_currency*2,debit_in_transaction_currency=debit_in_transaction_currency*2,credit_in_transaction_currency=credit_in_transaction_currency*2 WHERE voucher_no='SECOND'")
    doc = return_document(c, major, c.flt, name='RETURN', total=-57.5, fraction=.5)
    doc.return_against = 'FINAL'  # Its own original115 budget is still valid.
    advances.validate_sales_invoice_advance_deductions_on_submit(doc)
    store_doc(ledger_connection, doc)
    before = [frappe._dict(account='EXISTING', debit=1, credit=1)]
    with pytest.raises(DeclaredVatError, match='advance_component_overdrawn'):
        advances.append_advance_deduction_gl_entries(doc, before)
    assert len(before) == 1 and c.runtime.log_error.call_count == 1


@pytest.mark.parametrize('major', [15, 16])
@pytest.mark.parametrize('new_collection', [50, 230])
def test_later_collection_must_fit_the_still_unallocated_original_principal(
        monkeypatch, upstream16, ledger_connection, major, new_collection):
    c = setup_case(monkeypatch, upstream16, ledger_connection, major)
    post_allocation(c, ledger_connection, 115)  # No original collection yet.
    save_extra_cash(ledger_connection, c.advance, cash_rows(c, c.advance, new_collection))
    new_final(c, 'NEXT'); allocate(c, 115); store_doc(ledger_connection, c.doc)
    before = [frappe._dict(account='EXISTING', debit=1, credit=1)]
    if new_collection == 230:
        # Only115 fiscal principal remains. Moving115 now would leave another
        # collected115 stranded on the source despite complete fiscal use.
        with pytest.raises(DeclaredVatError, match='advance_settlement_unassigned_funding'):
            advances.append_advance_deduction_gl_entries(c.doc, before)
        assert len(before) == 1 and c.runtime.log_error.call_count == 1
    else:
        rows = advances.append_advance_deduction_gl_entries(c.doc, [])
        store_gl(ledger_connection, c.doc, rows)
        release.verify_posted_releases(c.runtime, c.doc)
        assert -sum(row.transaction for part in c.doc.flags.zatca_advance_ledger_plan[0].settlements
            for row in part.movements) == D(50)
