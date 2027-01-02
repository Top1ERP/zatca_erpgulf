"""Declared-charge release through actual SQL/native GL and posting hooks.

Every database is a fixture-owned TCP-disabled server. Raw inputs precede
pinned calculation; no installed site, authority API or initial issuance.
"""

import copy
from decimal import Decimal as D
import pytest

from .test_calculation_precision import upstream16
from .test_field_rounding import framework
from .native_advance_component_fixture import component_environment
from .native_tax_component_fixture import prepare_components
from .test_native_financial_calculation import calculate
from .test_advance_financial_pipeline import allocate, bind_gl
from . import test_advance_ledger_release_mariadb as ledger
from .test_advance_ledger_release_mariadb import (
    pytestmark, isolated_server, connections, ledger_connection, post_allocation,
    new_final, store_doc, store_gl,
)
from .test_advance_ledger_posting_mariadb import posting_doc
from .test_advance_reversal_budget import return_document
from .test_native_rounding_accounting import amount, vector
from zatca_erpgulf.zatca_erpgulf import advance_ledger_release as release

PROFILES = [('SAR', 'SAR'), ('USD', 'USD'), ('USD', 'SAR')]


def setup_component(monkeypatch, upstream16, connection, major, *, currency='SAR', party='SAR', kind='Actual', value=20, vat_rate=15, role='Charge', principal_account=None, separate_dimension=False):
    def environment(patch, version, flt, *, currency, party_currency, rate):
        c = component_environment(patch, version, flt, currency=currency, party=party_currency,
            rate=rate, kind=kind, value=value, vat_rate=vat_rate, role=role, principal_account=principal_account)
        if separate_dimension: c.advance.taxes[0].cost_center = 'REBATE'
        return c
    with monkeypatch.context() as patch:
        patch.setattr(ledger, 'environment', environment)
        return ledger.setup_case(monkeypatch, upstream16, connection, major, currency=currency, party=party)


@pytest.mark.parametrize('major', [15, 16])
@pytest.mark.parametrize('currency,party', PROFILES)
@pytest.mark.parametrize('kind,value', [('Actual', 20), ('On Net Total', 2), ('On Item Quantity', 3)])
@pytest.mark.parametrize('vat_rate', [0, 15])
@pytest.mark.parametrize('role', ['Charge', 'Allowance'])
def test_two_posted_partial_releases_close_recorded_charge_and_vat_in_all_units(
        monkeypatch, upstream16, ledger_connection, major, currency, party, kind, value, vat_rate, role):
    c = setup_component(monkeypatch, upstream16, ledger_connection, major,
        currency=currency, party=party, kind=kind, value=value, vat_rate=vat_rate, role=role)
    original = copy.deepcopy(c.posted)
    half = amount(c.advance.grand_total)/2
    first = post_allocation(c, ledger_connection, half)
    new_final(c, 'FINAL-2')
    last = post_allocation(c, ledger_connection, half)
    for account in ('ADJUSTMENT', 'DEFERRED', 'TAX-ACCOUNT-0'):
        for suffix in ('', '_in_account_currency', '_in_transaction_currency'):
            assert vector(first, account, suffix)+vector(last, account, suffix) == -vector(original, account, suffix)
    with ledger_connection.cursor() as cursor:
        cursor.execute('SELECT name,debit,credit FROM `tabGL Entry` WHERE voucher_no=%s ORDER BY name', [c.advance.name])
        rows = cursor.fetchall()
    assert len(rows) == len(original)
    release.verify_posted_releases(c.runtime, c.doc)
    ledger_connection.rollback()
    with ledger_connection.cursor() as cursor:
        cursor.execute('SELECT count(*) FROM `tabGL Entry`')
        assert cursor.fetchone()[0] == 0


@pytest.mark.parametrize('major', [15, 16])
@pytest.mark.parametrize('currency,party', PROFILES)
@pytest.mark.parametrize('repost', [False, True])
@pytest.mark.parametrize('role', ['Charge', 'Allowance'])
def test_original_charge_roles_survive_native_outer_posting_without_a_helper_commit(
        monkeypatch, upstream16, ledger_connection, major, currency, party, repost, role):
    c = setup_component(monkeypatch, upstream16, ledger_connection, major, currency=currency, party=party, role=role)
    allocate(c, amount(c.advance.grand_total)/2)
    store_doc(ledger_connection, c.doc)
    doc, core, reverse = posting_doc(c, ledger_connection, monkeypatch)
    doc.make_gl_entries(from_repost=repost)
    assert core == [dict(update_outstanding='Yes', merge_entries=False, from_repost=repost)]
    assert reverse == []
    release.verify_posted_releases(c.runtime, doc)
    ledger_connection.rollback()
    with ledger_connection.cursor() as cursor:
        cursor.execute('SELECT count(*) FROM `tabGL Entry`')
        assert cursor.fetchone()[0] == 0


@pytest.mark.parametrize('major', [15, 16])
@pytest.mark.parametrize('currency,party', PROFILES)
@pytest.mark.parametrize('role', ['Charge', 'Allowance'])
def test_original_charge_credit_note_consumes_its_actual_fiscal_and_ledger_components(
        monkeypatch, upstream16, ledger_connection, major, currency, party, role):
    c = setup_component(monkeypatch, upstream16, ledger_connection, major, currency=currency, party=party, role=role)
    raw = prepare_components(major=major, classification=True, role=role, value=10)
    def prepare(doc, records, runtime, maps):
        binding = raw(doc, records, runtime, maps)
        for item in doc.items: item.rate = item.price_list_rate = 50
        return binding
    flt = framework(major, upstream16, monkeypatch, 'Commercial Rounding').flt
    credit, _, _ = calculate(major, flt, returned=True, currency=currency,
        conversion_rate=c.advance.conversion_rate, has_template=True, prepare_source=prepare)
    credit.name, credit.return_against, credit.docstatus = 'ADV-CREDIT', c.advance.name, 1
    for name in ('company', 'customer', 'party_account_currency', 'debit_to', 'cost_center',
                 'project', 'posting_date', 'posting_time', 'due_date', 'company_currency'):
        setattr(credit, name, c.advance.get(name))
    credit.update_outstanding_for_self, credit.update_stock, credit.use_company_roundoff_cost_center = 0, 0, 0
    credit.is_internal_transfer = lambda: False
    credit.against_income_account = 'DEFERRED'
    for item in credit.items:
        item.income_account, item.cost_center, item.project, item.is_fixed_asset = 'DEFERRED', 'COST', None, False
        item.enable_deferred_revenue = False
    for tax in credit.taxes: tax.cost_center = 'COST'
    bind_gl(credit, c.methods)
    c.documents[credit.name] = credit
    ordinary = []
    for name in ('make_customer_gl_entry', 'make_tax_gl_entries', 'make_item_gl_entries', 'make_precision_loss_gl_entry'):
        c.methods[name](credit, ordinary)
    c.methods['toggle_debit_credit_if_negative'](ordinary)
    c.methods['process_debit_credit_difference'](ordinary)
    credit.set_transaction_currency_and_rate_in_gl_map(ordinary)
    c.record_posted(credit, ordinary)
    posted_credit = [row for row in c.posted if row.voucher_no == credit.name]
    store_doc(ledger_connection, credit); store_gl(ledger_connection, credit, posted_credit)
    expected = D('126.50') if role == 'Charge' else D('103.50')
    assert amount(credit.grand_total) == -expected
    remaining = post_allocation(c, ledger_connection, expected)
    original = [row for row in c.posted if row.voucher_no == c.advance.name]
    for account in ('ADJUSTMENT', 'DEFERRED', 'TAX-ACCOUNT-0'):
        for suffix in ('', '_in_transaction_currency'):
            assert vector(remaining, account, suffix)+vector(posted_credit, account, suffix) == -vector(original, account, suffix)


@pytest.mark.parametrize('major', [15, 16])
@pytest.mark.parametrize('currency,party', PROFILES)
@pytest.mark.parametrize('separate_dimension', [False, True])
def test_shared_allowance_account_preserves_recorded_dimension_keys_in_sql(
        monkeypatch, upstream16, ledger_connection, major, currency, party, separate_dimension):
    c = setup_component(monkeypatch, upstream16, ledger_connection, major, currency=currency, party=party,
        role='Allowance', principal_account='DEFERRED', separate_dimension=separate_dimension)
    first = post_allocation(c, ledger_connection, D('103.50'))
    new_final(c, 'FINAL-2')
    last = post_allocation(c, ledger_connection, D('103.50'))
    with ledger_connection.cursor() as cursor:
        cursor.execute('''SELECT cost_center,sum(debit-credit),sum(debit_in_account_currency-credit_in_account_currency),
            sum(debit_in_transaction_currency-credit_in_transaction_currency) FROM `tabGL Entry`
            WHERE account='DEFERRED' GROUP BY cost_center''')
        assert all(all(value == 0 for value in row[1:]) for row in cursor.fetchall())
    assert vector(first, 'DEFERRED', '_in_transaction_currency') == 90
    assert vector(last, 'DEFERRED', '_in_transaction_currency') == 90


@pytest.mark.parametrize('major', [15, 16])
@pytest.mark.parametrize('party', ['SAR', 'USD'])
def test_two_allocation_returns_restore_signed_principal_before_reuse(
        monkeypatch, upstream16, ledger_connection, major, party):
    c = setup_component(monkeypatch, upstream16, ledger_connection, major,
        currency='USD', party=party, role='Allowance')
    post_allocation(c, ledger_connection, D('103.50'))
    for name in ('RETURN1', 'RETURN2'):
        doc = return_document(c, major, c.flt, name=name, total=D('-51.75'), fraction=.5)
        from zatca_erpgulf.zatca_erpgulf import advance_deduction as advances
        advances.validate_sales_invoice_advance_deductions_on_submit(doc)
        store_doc(ledger_connection, doc)
        rows = advances.append_advance_deduction_gl_entries(doc, [])
        store_gl(ledger_connection, doc, rows)
    with ledger_connection.cursor() as cursor:
        cursor.execute('''SELECT account,sum(debit-credit),sum(debit_in_account_currency-credit_in_account_currency),
            sum(debit_in_transaction_currency-credit_in_transaction_currency) FROM `tabGL Entry`
            WHERE voucher_no<>'ADVANCE' GROUP BY account''')
        assert all(all(value == 0 for value in row[1:]) for row in cursor.fetchall())
    new_final(c, 'REUSE')
    post_allocation(c, ledger_connection, D(207))
    with ledger_connection.cursor() as cursor:
        cursor.execute('''SELECT account,sum(debit-credit),sum(debit_in_account_currency-credit_in_account_currency),
            sum(debit_in_transaction_currency-credit_in_transaction_currency) FROM `tabGL Entry`
            WHERE account IN ('DEFERRED','ADJUSTMENT','TAX-ACCOUNT-0') GROUP BY account''')
        assert all(all(value == 0 for value in row[1:]) for row in cursor.fetchall())
