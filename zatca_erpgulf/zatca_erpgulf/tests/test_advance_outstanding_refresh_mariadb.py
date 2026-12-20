"""Current stored balances after actual native PLE creation and native outer POS.

No installed posting or authority use. ORM insertion, account validation,
status/dunning/notifications are explicit seams; native monetary, PLE creation,
on_update, full QueryPaymentLedger CTE and updater bodies execute at their pins.
"""

from decimal import Decimal as D

import frappe
import pytest

from zatca_erpgulf.zatca_erpgulf import advance_ledger_release as release, historical_financial_xml
from zatca_erpgulf.zatca_erpgulf.tests.test_advance_ledger_release_mariadb import (
    pytestmark, isolated_server, connections, ledger_connection, setup_case, store_doc, new_final,
    return_document,
)
from zatca_erpgulf.zatca_erpgulf.tests.test_advance_ledger_posting_mariadb import posting_doc
from zatca_erpgulf.zatca_erpgulf.tests.test_advance_receivable_projection_mariadb import cash_rows, save_extra_cash
from zatca_erpgulf.zatca_erpgulf.tests.test_advance_financial_pipeline import allocate
from zatca_erpgulf.zatca_erpgulf.tests.test_calculation_precision import upstream16
from zatca_erpgulf.zatca_erpgulf.tests.test_native_financial_calculation import NativeRecord
from zatca_erpgulf.zatca_erpgulf.template_vat_source import DeclaredVatError


def final_pos(c, amount):
    c.currencies['BANK'] = 'SAR'
    c.doc.is_pos, c.doc.account_for_change_amount, c.doc.change_amount = 1, None, 0
    c.doc.payments = [NativeRecord(account='BANK', amount=amount,
        base_amount=c.flt(amount*c.doc.conversion_rate, 2))]


def stored(connection, reference):
    with connection.cursor() as cursor:
        cursor.execute('SELECT outstanding_amount FROM `tabSales Invoice` WHERE name=%s', (reference,))
        return cursor.fetchone()[0].quantize(D('.01'))


def native_expected(c, reference):
    ple = c.runtime.qb.DocType('Payment Ledger Entry')
    rows = c.methods['QueryPaymentLedger']().get_voucher_outstandings(
        [frappe._dict(voucher_type='Sales Invoice', voucher_no=reference)],
        common_filter=[ple.account == 'AR', ple.party_type == 'Customer', ple.party == c.doc.customer])
    assert len(rows) == 1
    return D(str(rows[0].outstanding_in_account_currency)).quantize(D('.01'))


@pytest.mark.parametrize('major', [15, 16])
@pytest.mark.parametrize('collected', [0, 50])
def test_previous_hook_leaves_original_stale_while_current_hook_keeps_identical_ledgers_and_xml(
        monkeypatch, upstream16, ledger_connection, major, collected):
    results = []
    for previous in (True, False):
        c = setup_case(monkeypatch, upstream16, ledger_connection, major, currency='SAR', party='SAR')
        save_extra_cash(ledger_connection, c.advance, cash_rows(c, c.advance, collected))
        allocate(c, 115); final_pos(c, 230-min(115, collected)); store_doc(ledger_connection, c.doc)
        before_xml = historical_financial_xml.render_current_financial_xml(c.doc, runtime=c.runtime)
        doc, core, _ = posting_doc(c, ledger_connection, monkeypatch, previous_hook=previous)
        doc.make_gl_entries()
        assert core[0]['update_outstanding'] == 'No'
        expected = native_expected(c, c.advance.name)
        assert expected == D(115)
        assert stored(ledger_connection, c.advance.name) == (D(230-collected) if previous else expected)
        assert stored(ledger_connection, doc.name) == D(0)
        after_xml = historical_financial_xml.render_current_financial_xml(doc, runtime=c.runtime)
        assert before_xml == after_xml
        with ledger_connection.cursor() as cursor:
            cursor.execute('SELECT * FROM `tabGL Entry` ORDER BY name'); gl = cursor.fetchall()
            cursor.execute('SELECT * FROM `tabPayment Ledger Entry` ORDER BY name'); ple = cursor.fetchall()
        results.append((gl, ple, after_xml))
        ledger_connection.rollback()
    assert results[0] == results[1]


@pytest.mark.parametrize('major', [15, 16])
@pytest.mark.parametrize('currency,party', [('SAR', 'SAR'), ('USD', 'USD'), ('USD', 'SAR')])
@pytest.mark.parametrize('collected', [0, 50, 230])
@pytest.mark.parametrize('repost', [False, True])
def test_native_pos_persists_both_current_targets_in_each_currency_without_hiding_the_known_fx_cent(
        monkeypatch, upstream16, ledger_connection, major, currency, party, collected, repost):
    c = setup_case(monkeypatch, upstream16, ledger_connection, major, currency=currency, party=party)
    save_extra_cash(ledger_connection, c.advance, cash_rows(c, c.advance, collected))
    allocate(c, 115); final_pos(c, 230-min(115, collected)); store_doc(ledger_connection, c.doc)
    doc, core, _ = posting_doc(c, ledger_connection, monkeypatch)
    previous_source = c.advance.outstanding_amount
    doc.make_gl_entries(from_repost=repost)
    assert core[0]['update_outstanding'] == 'No'
    assert stored(ledger_connection, 'ADVANCE') == native_expected(c, 'ADVANCE')
    assert stored(ledger_connection, 'FINAL') == native_expected(c, 'FINAL')
    assert stored(ledger_connection, 'ADVANCE') == (
        D('359.19') if currency == 'USD' and party == 'SAR' and collected < 115 else
        D(115) if collected < 115 else D(0))
    assert stored(ledger_connection, 'FINAL') == (
        D('-.01') if currency == 'USD' and party == 'SAR' and collected == 230 else D(0))
    if collected < 115:
        callbacks = [call.args for call in c.dunning.call_args_list if call.args[0].name == 'ADVANCE']
        assert len(callbacks) == 1
        assert type(callbacks[0][1]) is type(previous_source) and callbacks[0][1] == previous_source
    # Idempotent finalization does not duplicate native status/notifications.
    before = [(item.set_status.call_count, item.notify_update.call_count) for item in (c.advance, doc)]
    release.finalize_posted_releases(c.runtime, doc)
    assert [(item.set_status.call_count, item.notify_update.call_count) for item in (c.advance, doc)] == before


@pytest.mark.parametrize('major', [15, 16])
@pytest.mark.parametrize('mode', ['configured-write-off', 'loyalty-zero'])
def test_other_native_deferral_flags_refresh_original_with_zero_noncash_amounts(
        monkeypatch, upstream16, ledger_connection, major, mode):
    c = setup_case(monkeypatch, upstream16, ledger_connection, major, currency='SAR', party='SAR')
    save_extra_cash(ledger_connection, c.advance, cash_rows(c, c.advance, 50))
    allocate(c, 115); store_doc(ledger_connection, c.doc)
    if mode == 'configured-write-off': c.doc.write_off_account = 'WRITE'
    else: c.doc.redeem_loyalty_points = 1
    doc, core, _ = posting_doc(c, ledger_connection, monkeypatch)
    doc.make_gl_entries()
    assert core[0]['update_outstanding'] == 'No'
    assert stored(ledger_connection, 'ADVANCE') == D(115)
    assert stored(ledger_connection, 'FINAL') == D(180)


@pytest.mark.parametrize('fault', ['missing-ple', 'amount', 'dimension', 'company', 'currency',
    'draft', 'subcent', 'balanced-extra', 'dunning'])
def test_projection_or_native_service_failure_leaves_rollback_with_the_caller(
        monkeypatch, upstream16, ledger_connection, fault):
    c = setup_case(monkeypatch, upstream16, ledger_connection, 16)
    save_extra_cash(ledger_connection, c.advance, cash_rows(c, c.advance, 50))
    allocate(c, 115); final_pos(c, 180)
    def corrupt(doc, rows):
        with ledger_connection.cursor() as cursor:
            if fault == 'missing-ple': cursor.execute("DELETE FROM `tabPayment Ledger Entry` WHERE voucher_no='FINAL' AND against_voucher_no='ADVANCE'")
            elif fault == 'amount': cursor.execute("UPDATE `tabPayment Ledger Entry` SET amount=amount+1 WHERE voucher_no='FINAL' AND against_voucher_no='ADVANCE'")
            elif fault == 'dimension': cursor.execute("UPDATE `tabPayment Ledger Entry` SET project='OTHER' WHERE voucher_no='FINAL' AND against_voucher_no='ADVANCE'")
            elif fault == 'company': cursor.execute("UPDATE `tabPayment Ledger Entry` SET company='OTHER' WHERE voucher_no='FINAL' AND against_voucher_no='ADVANCE'")
            elif fault == 'currency': cursor.execute("UPDATE `tabPayment Ledger Entry` SET account_currency='SAR' WHERE voucher_no='FINAL' AND against_voucher_no='ADVANCE'")
            elif fault == 'draft': cursor.execute("UPDATE `tabPayment Ledger Entry` SET docstatus=0 WHERE voucher_no='FINAL' AND against_voucher_no='ADVANCE'")
            elif fault == 'subcent': cursor.execute("UPDATE `tabPayment Ledger Entry` SET amount=amount+.001 WHERE voucher_no='FINAL' AND against_voucher_no='ADVANCE'")
            elif fault == 'balanced-extra':
                cursor.execute("INSERT INTO `tabPayment Ledger Entry` SELECT CONCAT(name,'-EXTRA'),docstatus,company,account_type,account,account_currency,party_type,party,'Journal Entry','EXTRA',voucher_detail_no,against_voucher_type,against_voucher_no,-amount,-amount_in_account_currency,delinked,cost_center,project,finance_book,posting_date,due_date,remarks FROM `tabPayment Ledger Entry` WHERE voucher_no='FINAL' AND against_voucher_no='ADVANCE'")
                cursor.execute("INSERT INTO `tabPayment Ledger Entry` SELECT CONCAT(name,'-EXTRA2'),docstatus,company,account_type,account,account_currency,party_type,party,'Journal Entry','EXTRA2',voucher_detail_no,against_voucher_type,against_voucher_no,amount,amount_in_account_currency,delinked,cost_center,project,finance_book,posting_date,due_date,remarks FROM `tabPayment Ledger Entry` WHERE voucher_no='FINAL' AND against_voucher_no='ADVANCE'")
    doc, _, _ = posting_doc(c, ledger_connection, monkeypatch, after_post=corrupt)
    ledger_connection.commit()  # Owned prior source only; final is not stored yet.
    store_doc(ledger_connection, doc)
    if fault == 'dunning':
        def fail_only_source(target, previous):
            if target.name == 'ADVANCE': raise RuntimeError('fixture dunning failure')
        c.dunning.side_effect = fail_only_source
    expected_error = RuntimeError if fault == 'dunning' else DeclaredVatError
    with pytest.raises(expected_error): doc.make_gl_entries()
    ledger_connection.rollback()
    assert stored(ledger_connection, 'ADVANCE') == D(180)
    with ledger_connection.cursor() as cursor:
        cursor.execute("SELECT count(*) FROM `tabGL Entry` WHERE voucher_no='FINAL'")
        assert cursor.fetchone()[0] == 0
        cursor.execute("SELECT count(*) FROM `tabSales Invoice` WHERE name='FINAL'")
        assert cursor.fetchone()[0] == 0


@pytest.mark.parametrize('major', [15, 16])
@pytest.mark.parametrize('isolation', ['REPEATABLE READ', 'READ COMMITTED'])
def test_current_ple_refresh_survives_an_older_snapshot_without_ending_it(
        monkeypatch, upstream16, ledger_connection, connections, major, isolation):
    c = setup_case(monkeypatch, upstream16, ledger_connection, major, currency='SAR', party='SAR')
    first, second = ledger_connection, connections(isolation)
    active = [first]
    def sql(statement, values, *, as_dict=False):
        with active[0].cursor() as cursor:
            cursor.execute(statement, values)
            rows = cursor.fetchall()
            return [frappe._dict(zip([field[0] for field in cursor.description], row)) for row in rows] if as_dict else rows
    c.runtime.db.sql = sql
    save_extra_cash(first, c.advance, cash_rows(c, c.advance, 50))
    allocate(c, 115); final_pos(c, 180)
    doc, _, _ = posting_doc(c, first, monkeypatch, connection_provider=lambda: active[0])
    first.commit()  # Prior source/PLE only.
    with second.cursor() as cursor:
        cursor.execute("SELECT count(*) FROM `tabPayment Ledger Entry` WHERE voucher_no='FINAL'")
        assert cursor.fetchone()[0] == 0
    store_doc(first, doc); doc.make_gl_entries(); first.commit()
    active[0] = second
    new_final(c, 'SECOND'); allocate(c, 115); final_pos(c, 230)
    doc2, _, _ = posting_doc(c, second, monkeypatch, install_ledger=False)
    store_doc(second, doc2); doc2.make_gl_entries()
    assert stored(second, 'ADVANCE') == D(0)
    # The unmodified native CTE still uses the caller's original read view.
    assert native_expected(c, 'ADVANCE') == (D(65) if isolation == 'REPEATABLE READ' else D(0))
    with second.cursor() as cursor:
        cursor.execute("SELECT count(*) FROM `tabPayment Ledger Entry` WHERE voucher_no='FINAL'")
        assert bool(cursor.fetchone()[0]) == (isolation == 'READ COMMITTED')
    second.commit()


@pytest.mark.parametrize('major', [15, 16])
@pytest.mark.parametrize('self_outstanding', [False, True])
def test_native_pos_return_refreshes_the_actual_self_or_original_final_target(
        monkeypatch, upstream16, ledger_connection, major, self_outstanding):
    c = setup_case(monkeypatch, upstream16, ledger_connection, major)
    save_extra_cash(ledger_connection, c.advance, cash_rows(c, c.advance, 50))
    allocate(c, 115); final_pos(c, 180); store_doc(ledger_connection, c.doc)
    doc, _, _ = posting_doc(c, ledger_connection, monkeypatch)
    doc.make_gl_entries()
    returned = return_document(c, major, c.flt, name='RETURN', total=-57.5, fraction=.5)
    returned.update_outstanding_for_self = int(self_outstanding)
    returned.is_internal_transfer = lambda: False
    returned.against_income_account, returned.use_company_roundoff_cost_center = 'SALES', 0
    for item in returned.items:
        item.income_account, item.cost_center, item.project = 'SALES', 'COST', None
        item.is_fixed_asset, item.enable_deferred_revenue = False, False
    for tax in returned.taxes: tax.cost_center = 'COST'
    # Saved native cash/refund inputs: half the final's own180 cash is90.
    # The other25 reverses the actually funded prepaid portion, not bank cash.
    c.doc = returned
    final_pos(c, -90)
    returned.outstanding_amount = -25
    from zatca_erpgulf.zatca_erpgulf import advance_deduction as advances
    advances.validate_sales_invoice_advance_deductions_on_submit(returned)
    ret, _, _ = posting_doc(c, ledger_connection, monkeypatch, install_ledger=False)
    store_doc(ledger_connection, ret)
    if self_outstanding:
        with ledger_connection.cursor() as cursor:
            cursor.execute("UPDATE `tabSales Invoice` SET outstanding_amount=-25 WHERE name='RETURN'")
    ret.make_gl_entries()
    target = 'RETURN' if self_outstanding else 'FINAL'
    assert stored(ledger_connection, target) == native_expected(c, target) == D(0)
    assert stored(ledger_connection, 'ADVANCE') == native_expected(c, 'ADVANCE') == D('147.50')
    if self_outstanding:
        ret.set_status.assert_called_with(update=True)
        ret.notify_update.assert_called()


def test_different_final_receivable_account_requires_an_account_bridge_instead_of_a_false_balance(
        monkeypatch, upstream16, ledger_connection):
    c = setup_case(monkeypatch, upstream16, ledger_connection, 16)
    save_extra_cash(ledger_connection, c.advance, cash_rows(c, c.advance, 50))
    c.currencies['AR2'] = 'SAR'
    c.doc.debit_to, c.doc.party_account_currency = 'AR2', 'SAR'
    allocate(c, 115); final_pos(c, 180)
    doc, _, _ = posting_doc(c, ledger_connection, monkeypatch)
    with ledger_connection.cursor() as cursor:
        cursor.execute("INSERT INTO `tabAccount` VALUES ('AR2','Receivable',%s)", (doc.company,))
    cached = c.runtime.get_cached_value
    c.runtime.get_cached_value = lambda dt, name, field: (
        'Receivable' if (dt, name, field) == ('Account', 'AR2', 'account_type') else cached(dt, name, field))
    ledger_connection.commit()  # Owned prior source only.
    store_doc(ledger_connection, doc)
    with pytest.raises(DeclaredVatError, match='advance_outstanding_account_scope'):
        doc.make_gl_entries()
    ledger_connection.rollback()
    assert stored(ledger_connection, 'ADVANCE') == D(180)


@pytest.mark.parametrize('fault', ['zero', 'empty-cache', 'net', 'vat', 'negative', 'removed', 'extra', 'subcent'])
def test_stale_prepared_deductions_cannot_post_when_the_actual_children_changed(
        monkeypatch, upstream16, ledger_connection, fault):
    c = setup_case(monkeypatch, upstream16, ledger_connection, 16)
    allocate(c, 115)
    row = c.doc.custom_zatca_advance_deduction_details[0]
    if fault == 'zero': row.allocated_total_amount = 0
    elif fault == 'empty-cache': c.doc.flags.zatca_direct_advance_rows = []
    elif fault == 'net': row.allocated_taxable_amount += 1
    elif fault == 'vat': row.allocated_tax_amount += 1
    elif fault == 'negative': row.allocated_total_amount = -115
    elif fault == 'removed': c.doc.custom_zatca_advance_deduction_details = []
    elif fault == 'extra': c.doc.custom_zatca_advance_deduction_details.append(NativeRecord(
        name='EXTRA', idx=2, advance_invoice='ADVANCE', allocated_total_amount=1))
    else: row.allocated_total_amount = D('115.001')
    doc, core, _ = posting_doc(c, ledger_connection, monkeypatch)
    store_doc(ledger_connection, doc)
    with pytest.raises(DeclaredVatError, match='recorded ledger'):
        doc.make_gl_entries()
    assert core == [] and c.runtime.log_error.call_count == 1


def test_removing_previewed_deductions_clears_the_old_map_plan_and_keeps_native_posting(
        monkeypatch, upstream16, ledger_connection):
    from zatca_erpgulf.zatca_erpgulf import advance_deduction as advances
    c = setup_case(monkeypatch, upstream16, ledger_connection, 16)
    allocate(c, 115)
    doc, core, _ = posting_doc(c, ledger_connection, monkeypatch)
    doc.get_gl_entries()
    assert doc.flags.zatca_advance_ledger_plan
    doc.custom_zatca_advance_deduction_details = []
    advances.validate_sales_invoice_advance_deductions(doc)
    store_doc(ledger_connection, doc)
    doc.make_gl_entries()
    assert len(core) == 1 and doc.flags.zatca_advance_ledger_plan == ()
    assert stored(ledger_connection, 'ADVANCE') == D(230)
    assert stored(ledger_connection, 'FINAL') == D(230)


@pytest.mark.parametrize('auto_commit', [False, True])
def test_deductions_added_by_a_late_native_hook_still_require_the_finalizer_and_transaction_guard(
        monkeypatch, upstream16, ledger_connection, auto_commit):
    from zatca_erpgulf.zatca_erpgulf import advance_deduction as advances
    c = setup_case(monkeypatch, upstream16, ledger_connection, 16, currency='SAR', party='SAR')
    save_extra_cash(ledger_connection, c.advance, cash_rows(c, c.advance, 50))
    allocate(c, 115)
    saved = c.doc.custom_zatca_advance_deduction_details
    c.doc.custom_zatca_advance_deduction_details = []
    advances.validate_sales_invoice_advance_deductions(c.doc)
    final_pos(c, 180)
    doc, core, _ = posting_doc(c, ledger_connection, monkeypatch)
    build = doc.get_gl_entries
    def late_hook():
        doc.custom_zatca_advance_deduction_details = saved
        advances.validate_sales_invoice_advance_deductions(doc)
        store_doc(ledger_connection, doc)
        return build()
    doc.get_gl_entries = late_hook
    store_doc(ledger_connection, doc)
    c.runtime.db.auto_commit_on_many_writes = auto_commit
    if auto_commit:
        with pytest.raises(DeclaredVatError, match='recorded ledger'): doc.make_gl_entries()
        assert core == []
    else:
        doc.make_gl_entries()
        assert len(core) == 1
        assert stored(ledger_connection, 'ADVANCE') == D(115)
        assert stored(ledger_connection, 'FINAL') == D(0)
