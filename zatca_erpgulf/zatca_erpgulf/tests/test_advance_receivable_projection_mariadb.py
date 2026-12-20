"""Verify funded per-voucher assignment and expose the distinct final FX cent.

Only NEW fixture-owned Unix SQL is changed. Native monetary/cash builders,
payment-ledger mapping and outstanding updater bodies execute at their pins.
Unconditional retargeting remains test-local and demonstrably duplicates money.
"""

import ast
from decimal import Decimal as D
from unittest.mock import Mock

import pytest

from zatca_erpgulf.zatca_erpgulf import advance_deduction as advances
from zatca_erpgulf.ksa_compliance.advance_ledger_budget import (
    AdvanceLedgerBudgetError, ComponentKey, LedgerMovement, plan_collected_cash_transfer,
)
from zatca_erpgulf.zatca_erpgulf import advance_ledger_release as release
from zatca_erpgulf.zatca_erpgulf.advance_collection_evidence import fiscal_release_marker
from zatca_erpgulf.zatca_erpgulf.tests.test_advance_financial_pipeline import ROOTS, allocate
from zatca_erpgulf.zatca_erpgulf.tests.test_advance_ledger_release_mariadb import (
    pytestmark, isolated_server, connections, ledger_connection, setup_case, store_doc, store_gl, GL, MONEY,
)
from zatca_erpgulf.zatca_erpgulf.tests.test_calculation_precision import upstream16
from zatca_erpgulf.zatca_erpgulf.tests.test_native_financial_calculation import NativeRecord


def cash_rows(c, doc, amount):
    """Saved cash inputs only; use the pinned native POS GL builder unchanged."""
    if not amount: return []
    c.currencies['BANK'] = 'SAR'
    doc.is_pos, doc.account_for_change_amount, doc.change_amount = 1, None, 0
    doc.payments = [NativeRecord(account='BANK', amount=amount,
        base_amount=c.flt(amount * doc.conversion_rate, 2))]
    rows = []
    c.methods['make_pos_gl_entries'](doc, rows)
    doc.set_transaction_currency_and_rate_in_gl_map(rows)
    return rows


def save_extra_cash(connection, source, rows):
    for index, row in enumerate(rows):
        values = dict(row, name=source.name+'-EXTRA-CASH-'+str(index), voucher_no=source.name,
            is_cancelled=0, transaction_currency=source.currency)
        with connection.cursor() as cursor:
            cursor.execute('INSERT INTO `tabGL Entry` ('+','.join('`'+name+'`' for name in GL)+') VALUES ('+
                ','.join(['%s']*len(GL))+')', [values.get(field, 0 if field in MONEY else None) for field in GL])


def native_consumers(c, connection, major):
    """Native updater runs real SQL; status/ORM persistence remain explicit seams."""
    with connection.cursor() as cursor:
        cursor.execute('ALTER TABLE `tabSales Invoice` ADD COLUMN IF NOT EXISTS outstanding_amount DECIMAL(21,9)')
    c.runtime.db.escape = connection.escape
    def set_value(dt, name, field, value):
        assert dt == 'Sales Invoice' and field == 'outstanding_amount'
        with connection.cursor() as cursor:
            cursor.execute('UPDATE `tabSales Invoice` SET outstanding_amount=%s WHERE name=%s', (value, name))
    c.runtime.db.set_value = set_value
    cached = c.runtime.get_cached_value
    c.runtime.get_cached_value = lambda dt, name, field: (
        c.documents[name].debit_to if dt == 'Sales Invoice' and field == 'debit_to' else cached(dt, name, field))
    for doc in (c.advance, c.doc): doc.set_status = Mock()
    if major == 16:
        # The complete utils file is already hash-checked by native_functions.
        tree = ast.parse((ROOTS[major]/'accounts/utils.py').read_bytes())
        constant = next(node for node in tree.body if isinstance(node, ast.Assign)
            and any(isinstance(target, ast.Name) and target.id == 'OUTSTANDING_DOCTYPES' for target in node.targets))
        assert isinstance(constant.value, ast.Call) and constant.value.func.id == 'frozenset'
        c.methods['OUTSTANDING_DOCTYPES'] = frozenset(ast.literal_eval(constant.value.args[0]))
    def observe():
        for doc in (c.advance, c.doc):
            c.methods['update_outstanding_amt']('AR', 'Customer', doc.customer, 'Sales Invoice', doc.name)
            doc.set_status.assert_called_with(update=True)
        rows = c.runtime.db.sql('SELECT * FROM `tabGL Entry` ORDER BY name', (), as_dict=True)
        mapped = c.methods['get_payment_ledger_entries'](rows)
        balances = {doc.name: D(str(doc.outstanding_amount)).quantize(D('.01')) for doc in (c.advance, c.doc)}
        projected = {name: sum((D(str(row.amount_in_account_currency)) for row in mapped
            if row.against_voucher_type == 'Sales Invoice' and row.against_voucher_no == name), D(0)).quantize(D('.01'))
            for name in balances}
        assert projected == balances
        return balances
    return observe


@pytest.mark.parametrize('major', [15, 16])
@pytest.mark.parametrize('currency,party', [('SAR', 'SAR'), ('USD', 'USD'), ('USD', 'SAR')])
@pytest.mark.parametrize('advance_paid', [False, True])
@pytest.mark.parametrize('final_paid', [False, True])
def test_funded_assignment_and_why_unconditional_fiscal_retargeting_is_wrong(
        monkeypatch, upstream16, ledger_connection, major, currency, party, advance_paid, final_paid):
    c = setup_case(monkeypatch, upstream16, ledger_connection, major, currency=currency, party=party)
    source_cash = cash_rows(c, c.advance, 230 if advance_paid else 0)
    save_extra_cash(ledger_connection, c.advance, source_cash)
    allocate(c, 115)
    store_doc(ledger_connection, c.doc)
    rows = []
    for method in ('make_customer_gl_entry', 'make_tax_gl_entries', 'make_item_gl_entries', 'make_precision_loss_gl_entry'):
        c.methods[method](c.doc, rows)
    c.methods['process_debit_credit_difference'](rows)
    c.doc.set_transaction_currency_and_rate_in_gl_map(rows)
    rows = advances.append_advance_deduction_gl_entries(c.doc, rows)
    paid = cash_rows(c, c.doc, 115 if final_paid else 0)
    rows.extend(paid)
    store_gl(ledger_connection, c.doc, rows)
    observe = native_consumers(c, ledger_connection, major)
    principal = D('718.39') if currency == 'USD' and party == 'SAR' else D(230)
    share = D('359.20') if currency == 'USD' and party == 'SAR' else D(115)
    current = observe()
    transfer = share if advance_paid else D(0)
    assert current == {'ADVANCE': principal*(not advance_paid)-share+transfer,
        'FINAL': principal-transfer-share*final_paid}
    with ledger_connection.cursor() as cursor:
        cursor.execute('''UPDATE `tabGL Entry` SET against_voucher=%s
            WHERE voucher_no=%s AND account='AR' AND against_voucher=%s AND voucher_detail_no=%s''',
            (c.doc.name, c.doc.name, c.advance.name, fiscal_release_marker('FINAL-ADVANCE')))
        assert cursor.rowcount == 1
    candidate = observe()
    assert candidate == {'ADVANCE': current['ADVANCE']+share,
        'FINAL': current['FINAL']-share}
    assert sum(current.values()) == sum(candidate.values())
    if final_paid and advance_paid:
        # Funding assignment is fixed. Native final cash115USD is359.20SAR,
        # while its remaining recorded AR is359.19; this distinct cent remains.
        assert current['FINAL'] == (D('-.01') if currency == 'USD' and party == 'SAR' else D(0))
    c.doc.save.assert_not_called()
    c.advance.save.assert_not_called()


def transfer_pair(c, movements):
    """Test-local adapter only; posting/admission integration remains required."""
    rows = []
    for credit in movements:
        for against, movement in ((c.advance.name, credit.negate()), (c.doc.name, credit)):
            values = dict(account=movement.key.account, party_type='Customer', party=c.doc.customer,
                against_voucher_type='Sales Invoice', against_voucher=against,
                voucher_detail_no='TEST-CASH-TRANSFER', **dict(movement.key.dimensions))
            for value, debit, credit_field in ((movement.base, 'debit', 'credit'),
                    (movement.account, 'debit_in_account_currency', 'credit_in_account_currency'),
                    (movement.transaction, 'debit_in_transaction_currency', 'credit_in_transaction_currency')):
                values[debit], values[credit_field] = float(max(value, 0)), float(max(-value, 0))
            row = c.doc.get_gl_dict(values, movement.key.currency, item=c.doc)
            row.update(values)
            rows.append(row)
    c.doc.set_transaction_currency_and_rate_in_gl_map(rows)
    return rows


@pytest.mark.parametrize('major', [15, 16])
@pytest.mark.parametrize('currency,party', [('SAR', 'SAR'), ('USD', 'USD'), ('USD', 'SAR')])
@pytest.mark.parametrize('collected', [50, 230])
@pytest.mark.parametrize('final_paid', [False, True])
def test_recorded_cash_plan_moves_only_actual_collection_without_retargeting_fiscal_release(
        monkeypatch, upstream16, ledger_connection, major, currency, party, collected, final_paid):
    c = setup_case(monkeypatch, upstream16, ledger_connection, major, currency=currency, party=party)
    save_extra_cash(ledger_connection, c.advance, cash_rows(c, c.advance, collected))
    allocate(c, 115)
    store_doc(ledger_connection, c.doc)
    rows = []
    for method in ('make_customer_gl_entry', 'make_tax_gl_entries', 'make_item_gl_entries', 'make_precision_loss_gl_entry'):
        c.methods[method](c.doc, rows)
    c.methods['process_debit_credit_difference'](rows)
    c.doc.set_transaction_currency_and_rate_in_gl_map(rows)
    advances.append_advance_deduction_gl_entries(c.doc, rows)
    store_gl(ledger_connection, c.doc, rows)
    release.verify_posted_releases(c.runtime, c.doc)
    original_rows = c.runtime.db.sql('SELECT * FROM `tabGL Entry` WHERE voucher_no=%s AND account=%s AND credit>0',
        (c.advance.name, 'AR'), as_dict=True)
    cash_pool = tuple(LedgerMovement(ComponentKey('receivable', row.account, row.account_currency,
        tuple((field, row.get(field)) for field in ('cost_center', 'project', 'finance_book'))),
        row.debit-row.credit, row.debit_in_account_currency-row.credit_in_account_currency,
        row.debit_in_transaction_currency-row.credit_in_transaction_currency) for row in original_rows)
    planned = plan_collected_cash_transfer(cash_pool, (), gross=D(115),
        company_currency='SAR', transaction_currency=currency)
    assert -sum(row.transaction for row in planned) == min(collected, 115)
    assert c.doc.flags.zatca_advance_ledger_plan[0].settlements[0].movements == planned
    remaining = 230-min(collected, 115)
    rows.extend(cash_rows(c, c.doc, remaining if final_paid else 0))
    with ledger_connection.cursor() as cursor:
        cursor.execute('DELETE FROM `tabGL Entry` WHERE voucher_no=%s', (c.doc.name,))
    store_gl(ledger_connection, c.doc, rows)
    observed = native_consumers(c, ledger_connection, major)()
    if currency == 'USD' and party == 'SAR':
        principal, fiscal, cash = D('718.39'), D('359.20'), D('156.17') if collected == 50 else D('718.39')
        transfer = D('156.17') if collected == 50 else D('359.20')
        paid = (D('562.22') if collected == 50 else D('359.20')) if final_paid else D(0)
    else:
        principal, fiscal, cash, transfer = D(230), D(115), D(collected), D(min(collected, 115))
        paid = D(remaining) if final_paid else D(0)
    assert observed == {'ADVANCE': principal-cash-fiscal+transfer, 'FINAL': principal-transfer-paid}
    assert all(row.against_voucher == c.advance.name for row in rows
        if row.account == 'AR' and row.remarks and row.remarks.startswith('Advance payment applied'))
    release.verify_posted_releases(c.runtime, c.doc)
    # Independently verified real pairs are admitted; an arbitrary extra pair
    # with a test-local marker still must not disappear from fiscal validation.
    save_extra_cash(ledger_connection, c.doc, transfer_pair(c, planned))
    with pytest.raises(AdvanceLedgerBudgetError, match='advance_recorded_transaction_totals'):
        release.verify_posted_releases(c.runtime, c.doc)
