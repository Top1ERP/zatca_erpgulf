"""Declared principal with actual native collection and receivable consumers.

Only fixture-owned Unix SQL is used. Pinned native calculation, merging,
cash/write-off GL, PLE and outstanding bodies execute; no installed issuance.
"""

from decimal import Decimal as D

import pytest

from .test_calculation_precision import upstream16
from .test_advance_component_release_mariadb import setup_component, PROFILES
from .test_advance_ledger_release_mariadb import (
    pytestmark, isolated_server, connections, ledger_connection,
    store_doc, store_gl, new_final, merged_pos_original,
)
from .test_advance_receivable_projection_mariadb import native_consumers
from .test_native_rounding_accounting import amount, vector
from .test_advance_financial_pipeline import allocate
from .test_advance_reversal_budget import return_document
from zatca_erpgulf.zatca_erpgulf import advance_deduction as advances
from zatca_erpgulf.zatca_erpgulf import advance_ledger_release as release


def post_complete_final(c, connection, total):
    """Native ordinary final GL plus the application's actual deduction rows."""
    allocate(c, total)
    advances.validate_sales_invoice_advance_deductions_on_submit(c.doc)
    store_doc(connection, c.doc)
    rows = []
    for name in ('make_customer_gl_entry', 'make_tax_gl_entries',
                 'make_item_gl_entries', 'make_precision_loss_gl_entry'):
        c.methods[name](c.doc, rows)
    c.methods['process_debit_credit_difference'](rows)
    c.doc.set_transaction_currency_and_rate_in_gl_map(rows)
    ordinary = len(rows)
    advances.append_advance_deduction_gl_entries(c.doc, rows)
    added = rows[ordinary:]
    store_gl(connection, c.doc, rows)
    release.verify_posted_releases(c.runtime, c.doc)
    return added


def recorded_outstanding(connection, name):
    with connection.cursor() as cursor:
        cursor.execute('''SELECT coalesce(sum(debit_in_account_currency-credit_in_account_currency),0)
            FROM `tabGL Entry` WHERE account='AR' AND against_voucher=%s''', [name])
        return cursor.fetchone()[0].quantize(D('.01'))


@pytest.mark.parametrize('major', [15, 16])
@pytest.mark.parametrize('currency,party', PROFILES)
@pytest.mark.parametrize('role', ['Charge', 'Allowance'])
@pytest.mark.parametrize('funding', ['partial', 'full', 'write-off'])
def test_native_collection_and_signed_principal_keep_receivables_and_vat_distinct(
        monkeypatch, upstream16, ledger_connection, major, currency, party, role, funding):
    c = setup_component(monkeypatch, upstream16, ledger_connection, major,
        currency=currency, party=party, role=role)
    gross = amount(c.advance.grand_total)
    merged_pos_original(c, ledger_connection, write_off=funding == 'write-off',
        collected=50 if funding == 'partial' else None)
    half, collected = gross/2, D(50) if funding == 'partial' else gross
    native_final_total = amount(c.doc.grand_total)
    native_final_account = amount(c.doc.base_grand_total if party == 'SAR' else c.doc.grand_total)
    with ledger_connection.cursor() as cursor:
        cursor.execute('''SELECT sum(credit_in_account_currency) FROM `tabGL Entry`
            WHERE voucher_no='ADVANCE' AND account='AR' ''')
        collected_account = cursor.fetchone()[0]
    first = post_complete_final(c, ledger_connection, half)
    parts = c.doc.flags.zatca_advance_ledger_plan[0].settlements
    assert -sum((row.transaction for part in parts for row in part.movements), D(0)) == min(half, collected)
    assert {part.kind for part in parts} == ({'cash', 'write_off'} if funding == 'write-off' else {'cash'})
    observe = native_consumers(c, ledger_connection, major)
    balances = observe()
    assert balances == {name: recorded_outstanding(ledger_connection, name) for name in ('ADVANCE', 'FINAL')}
    if party == currency:
        assert balances == {'ADVANCE': gross-collected-half+min(half, collected),
            'FINAL': native_final_total-min(half, collected)}
    new_final(c, 'SECOND')
    second = post_complete_final(c, ledger_connection, half)
    assert not any(row.account in ('BANK', 'BANK2', 'WRITE') for row in first+second)
    assert recorded_outstanding(ledger_connection, 'ADVANCE') == 0
    assert observe() == {'ADVANCE': D(0), 'SECOND': recorded_outstanding(ledger_connection, 'SECOND')}
    # Independently recorded collection, not gross converted at today's FX,
    # supplies the complete reduction of both native final receivables.
    assert (recorded_outstanding(ledger_connection, 'FINAL')
        + recorded_outstanding(ledger_connection, 'SECOND')) == 2*native_final_account-collected_account
    with ledger_connection.cursor() as cursor:
        cursor.execute('''SELECT account,sum(debit-credit),sum(debit_in_account_currency-credit_in_account_currency),
            sum(debit_in_transaction_currency-credit_in_transaction_currency) FROM `tabGL Entry`
            WHERE account IN ('DEFERRED','ADJUSTMENT') GROUP BY account''')
        assert all(all(value == 0 for value in row[1:]) for row in cursor.fetchall())
    # Ordinary final VAT remains payable; only original advance VAT is released.
    tax = vector(first+second, 'TAX-ACCOUNT-0', '_in_transaction_currency')
    assert tax == amount(c.advance.taxes[1].tax_amount_after_discount_amount)
    with ledger_connection.cursor() as cursor:
        cursor.execute('''SELECT sum(debit_in_transaction_currency-credit_in_transaction_currency)
            FROM `tabGL Entry` WHERE account='TAX-ACCOUNT-0' ''')
        assert cursor.fetchone()[0] == -2*amount(c.doc.total_taxes_and_charges)


@pytest.mark.parametrize('major', [15, 16])
@pytest.mark.parametrize('party', ['SAR', 'USD'])
@pytest.mark.parametrize('funding', ['partial', 'write-off'])
def test_signed_allocation_returns_restore_actual_collection_for_reuse(
        monkeypatch, upstream16, ledger_connection, major, party, funding):
    c = setup_component(monkeypatch, upstream16, ledger_connection, major,
        currency='USD', party=party, role='Allowance')
    merged_pos_original(c, ledger_connection, write_off=funding == 'write-off',
        collected=50 if funding == 'partial' else None)
    original_balance = recorded_outstanding(ledger_connection, 'ADVANCE')
    first = post_complete_final(c, ledger_connection, D('103.50'))
    expected = D(50) if funding == 'partial' else D('103.50')
    for name in ('RETURN1', 'RETURN2'):
        doc = return_document(c, major, c.flt, name=name, total=D('-51.75'), fraction=.5)
        advances.validate_sales_invoice_advance_deductions_on_submit(doc)
        store_doc(ledger_connection, doc)
        rows = advances.append_advance_deduction_gl_entries(doc, [])
        assert sum((row.transaction for part in doc.flags.zatca_advance_ledger_plan[0].settlements
            for row in part.movements), D(0)) == expected/2
        store_gl(ledger_connection, doc, rows)
        release.verify_posted_releases(c.runtime, doc)
    assert recorded_outstanding(ledger_connection, 'ADVANCE') == original_balance
    new_final(c, 'REUSE')
    post_complete_final(c, ledger_connection, D(207))
    parts = c.doc.flags.zatca_advance_ledger_plan[0].settlements
    assert -sum((row.transaction for part in parts for row in part.movements), D(0)) == (
        D(50) if funding == 'partial' else D(207))
    assert vector(first, 'ADJUSTMENT', '_in_transaction_currency') == -10
    assert recorded_outstanding(ledger_connection, 'ADVANCE') == 0
