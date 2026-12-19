"""Recorded POS resource/counterpart observation over owned private SQL only.

Native builders/merge and actual reader helpers execute. Source/account ORM and
insertion remain explicit seams. Pair shape alone is not funding authorization.
"""

from decimal import Decimal as D

import pytest

from zatca_erpgulf.zatca_erpgulf.advance_collection_evidence import (
    observe_own_voucher_collection, observe_settlement_pair, settlement_marker,
)
from zatca_erpgulf.ksa_compliance.advance_ledger_budget import AdvanceLedgerBudgetError
from zatca_erpgulf.zatca_erpgulf.tests.test_advance_ledger_release_mariadb import (
    pytestmark, isolated_server, connections, ledger_connection, setup_case, merged_pos_original, store_doc, store_gl,
)
from zatca_erpgulf.zatca_erpgulf.tests.test_advance_receivable_projection_mariadb import transfer_pair
from zatca_erpgulf.zatca_erpgulf.tests.test_calculation_precision import upstream16
from zatca_erpgulf.zatca_erpgulf.tests.test_baseline_tax_compatibility import input_snapshot
from zatca_erpgulf.zatca_erpgulf import advance_ledger_release as release, advance_deduction as advances
from zatca_erpgulf.zatca_erpgulf.tests.test_advance_financial_pipeline import allocate


DIMENSIONS = ('cost_center', 'project', 'finance_book', 'region')


def observe(c, rows=None):
    if rows is None:
        rows = c.runtime.db.sql('SELECT * FROM `tabGL Entry` WHERE voucher_no=%s', (c.advance.name,), as_dict=True)
    return observe_own_voucher_collection(c.advance, rows, company_currency='SAR', dimensions=DIMENSIONS,
        account_currency=lambda account: c.currencies[account], forbidden_accounts={'DEFERRED', 'TAX-ACCOUNT-0', 'ROUND'})


@pytest.mark.parametrize('major', [15, 16])
@pytest.mark.parametrize('currency,party', [('SAR', 'SAR'), ('USD', 'USD'), ('USD', 'SAR')])
@pytest.mark.parametrize('write_off', [False, True])
def test_recorded_counterlegs_distinguish_cash_and_write_off_after_native_merging(
        monkeypatch, upstream16, ledger_connection, major, currency, party, write_off):
    c = setup_case(monkeypatch, upstream16, ledger_connection, major, currency=currency, party=party)
    merged_pos_original(c, ledger_connection, write_off=write_off)
    before = input_snapshot(c.advance)
    snapshot = observe(c)
    parts = {part.kind: part.movements for part in snapshot.parts}
    assert snapshot.pos and snapshot.unattributed == ()
    assert sum(row.transaction for row in parts['cash']) == D(-225 if write_off else -230)
    assert sum(row.base for row in parts['cash']) == -sum(D(str(row.base_amount)) for row in c.advance.payments)
    assert sum((row.transaction for row in parts.get('write_off', ())), D(0)) == D(-5 if write_off else 0)
    assert {row.key.account for rows in parts.values() for row in rows} == {'AR'}
    assert input_snapshot(c.advance) == before
    assert observe(c) == snapshot


@pytest.mark.parametrize('fault', ['company', 'missing-bank', 'payment-amount', 'bank-currency',
    'bank-party', 'write-off-role', 'write-off-amount', 'subcent'])
def test_inconsistent_pos_counterlegs_cannot_supply_a_collection_observation(
        monkeypatch, upstream16, ledger_connection, fault):
    c = setup_case(monkeypatch, upstream16, ledger_connection, 16)
    merged_pos_original(c, ledger_connection, write_off=True)
    rows = c.runtime.db.sql('SELECT * FROM `tabGL Entry` WHERE voucher_no=%s', (c.advance.name,), as_dict=True)
    bank = next(row for row in rows if row.account == 'BANK')
    if fault == 'company': bank.company = 'OTHER'
    elif fault == 'missing-bank': rows.remove(bank)
    elif fault == 'payment-amount': c.advance.payments[0].amount += 1
    elif fault == 'bank-currency': c.currencies['BANK'] = 'USD'
    elif fault == 'bank-party': bank.party_type, bank.party = 'Customer', c.advance.customer
    elif fault == 'write-off-role': c.advance.write_off_account = 'BANK'
    elif fault == 'write-off-amount': c.advance.write_off_amount += 1
    else: bank.debit += D('.001')
    with pytest.raises(AdvanceLedgerBudgetError): observe(c, rows)


def test_unknown_noncash_settlement_is_never_reclassified_as_received_cash(
        monkeypatch, upstream16, ledger_connection):
    c = setup_case(monkeypatch, upstream16, ledger_connection, 15, currency='SAR', party='SAR')
    merged_pos_original(c, ledger_connection, write_off=True)
    rows = c.runtime.db.sql('SELECT * FROM `tabGL Entry` WHERE voucher_no=%s', (c.advance.name,), as_dict=True)
    ar = next(row for row in rows if row.account == 'AR')
    ar.credit += D(5); ar.credit_in_account_currency += D(5); ar.credit_in_transaction_currency += D(5)
    result = observe(c, rows)
    assert sum(row.transaction for part in result.parts if part.kind == 'cash' for row in part.movements) == D(-225)
    assert sum(row.transaction for row in result.unattributed) == D(-10)
    assert not any(part.kind == 'write_off' for part in result.parts)


@pytest.mark.parametrize('major', [15, 16])
def test_pair_binds_kind_source_target_currency_and_every_dimension(monkeypatch, upstream16, ledger_connection, major):
    c = setup_case(monkeypatch, upstream16, ledger_connection, major)
    merged_pos_original(c, ledger_connection, write_off=True)
    snapshot = observe(c)
    store_doc(ledger_connection, c.doc)
    rows = []
    for part in snapshot.parts:
        pair = transfer_pair(c, part.movements)
        for row in pair: row.voucher_detail_no = settlement_marker('FINAL-ADVANCE', part.kind)
        rows.extend(pair)
    store_gl(ledger_connection, c.doc, rows)
    saved = c.runtime.db.sql('SELECT * FROM `tabGL Entry` WHERE voucher_no=%s', (c.doc.name,), as_dict=True)
    result = observe_settlement_pair(saved, detail_name='FINAL-ADVANCE', voucher_name=c.doc.name,
        source=c.advance, target_name=c.doc.name, dimensions=DIMENSIONS, account_currency=lambda account: c.currencies[account])
    assert result == snapshot.parts
    assert observe_settlement_pair(saved, detail_name='OTHER-ADVANCE', voucher_name=c.doc.name,
        source=c.advance, target_name=c.doc.name, dimensions=DIMENSIONS, account_currency=lambda account: c.currencies[account]) == ()


@pytest.mark.parametrize('fault', ['missing-leg', 'amount', 'dimension', 'reference', 'currency', 'company', 'voucher'])
def test_unbound_or_unbalanced_pairs_are_not_admitted(monkeypatch, upstream16, ledger_connection, fault):
    c = setup_case(monkeypatch, upstream16, ledger_connection, 16)
    merged_pos_original(c, ledger_connection)
    pair = transfer_pair(c, observe(c).parts[0].movements)
    for row in pair: row.voucher_detail_no = settlement_marker('FINAL-ADVANCE', 'cash')
    store_doc(ledger_connection, c.doc); store_gl(ledger_connection, c.doc, pair)
    rows = c.runtime.db.sql('SELECT * FROM `tabGL Entry` WHERE voucher_no=%s', (c.doc.name,), as_dict=True)
    final = next(row for row in rows if row.against_voucher == c.doc.name)
    if fault == 'missing-leg': rows.remove(final)
    elif fault == 'amount': final.credit += D(1)
    elif fault == 'dimension': final.cost_center = 'OTHER'
    elif fault == 'reference': final.against_voucher = 'OTHER'
    elif fault == 'currency': final.account_currency = 'OTHER'
    elif fault == 'company': final.company = 'OTHER'
    else: final.voucher_no = 'OTHER'
    with pytest.raises(AdvanceLedgerBudgetError):
        observe_settlement_pair(rows, detail_name='FINAL-ADVANCE', voucher_name=c.doc.name,
            source=c.advance, target_name=c.doc.name, dimensions=DIMENSIONS, account_currency=lambda account: c.currencies[account])


@pytest.mark.parametrize('major', [15, 16])
def test_posted_guard_rechecks_collection_even_when_the_fiscal_components_are_unchanged(
        monkeypatch, upstream16, ledger_connection, major):
    c = setup_case(monkeypatch, upstream16, ledger_connection, major, currency='SAR', party='SAR')
    merged_pos_original(c, ledger_connection)
    allocate(c, 115); store_doc(ledger_connection, c.doc)
    rows = advances.append_advance_deduction_gl_entries(c.doc, [])
    plan = c.doc.flags.zatca_advance_ledger_plan[0]
    assert sum(row.transaction for part in plan.collections[0].parts if part.kind == 'cash'
        for row in part.movements) == D(-230)
    store_gl(ledger_connection, c.doc, rows)
    release.verify_posted_releases(c.runtime, c.doc)
    # Keep both the new receipt facts and its counterleg internally consistent.
    # Original principal debit, income, VAT and final release are unchanged.
    c.advance.payments[1].amount += 1
    c.advance.payments[1].base_amount += 1
    with ledger_connection.cursor() as cursor:
        cursor.execute("UPDATE `tabGL Entry` SET credit=credit+1,credit_in_account_currency=credit_in_account_currency+1,credit_in_transaction_currency=credit_in_transaction_currency+1 WHERE voucher_no='ADVANCE' AND account='AR'")
        cursor.execute("UPDATE `tabGL Entry` SET debit=debit+1,debit_in_account_currency=debit_in_account_currency+1,debit_in_transaction_currency=debit_in_transaction_currency+1 WHERE voucher_no='ADVANCE' AND account='BANK2'")
    with pytest.raises(AdvanceLedgerBudgetError, match='advance_recorded_collection_changed'):
        release.verify_posted_releases(c.runtime, c.doc)
