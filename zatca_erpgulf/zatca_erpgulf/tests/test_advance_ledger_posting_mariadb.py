"""Actual application posting hook + pinned native outer posting on private SQL.

ORM insertion, master/account validation, expense budget and exchange-journal
services are explicit fixture boundaries. Native monetary generation, cost-center
distribution, merge/toggle and outer SalesInvoice posting execute unchanged.
No installed posting, site, authority or third-party message is used.
"""

import ast
from pathlib import Path
from unittest.mock import Mock

import frappe
import pytest

from zatca_erpgulf.zatca_erpgulf import advance_deduction as advances
from zatca_erpgulf.zatca_erpgulf import advance_ledger_release as release
from zatca_erpgulf.zatca_erpgulf.template_vat_source import DeclaredVatError
from zatca_erpgulf.zatca_erpgulf.tests.test_advance_ledger_release_mariadb import (
    pytestmark, isolated_server, connections, ledger_connection, setup_case, store_doc, store_gl,
)
from zatca_erpgulf.zatca_erpgulf.tests.test_advance_financial_pipeline import allocate
from zatca_erpgulf.zatca_erpgulf.tests.test_native_financial_calculation import NativeRecord
from zatca_erpgulf.zatca_erpgulf.tests.test_calculation_precision import upstream16


def posting_doc(c, connection, monkeypatch, *, redistribute=False):
    source = Path(__file__).resolve().parents[2] / 'overrides/sales_invoice.py'
    tree = ast.parse(source.read_bytes())
    cls = next(node for node in tree.body if isinstance(node, ast.ClassDef) and node.name == 'ZatcaSalesInvoice')
    method = next(node for node in cls.body if isinstance(node, ast.FunctionDef) and node.name == 'make_gl_entries')
    parent = type('PinnedSalesInvoice', (NativeRecord,), {'make_gl_entries': c.methods['make_gl_entries']})
    namespace = dict(__name__='qualified_advance_posting', PinnedSalesInvoice=parent, frappe=c.runtime,
        advance_deduction=advances, cint=c.methods['cint'], _=str)
    adapter = ast.ClassDef(name='ZatcaSalesInvoice', bases=[ast.Name(id='PinnedSalesInvoice', ctx=ast.Load())],
        keywords=[], body=[method], decorator_list=[])
    exec(compile(ast.fix_missing_locations(ast.Module(body=[adapter], type_ignores=[])), str(source), 'exec'), namespace)
    doc = namespace['ZatcaSalesInvoice'].__new__(namespace['ZatcaSalesInvoice'])
    doc.__dict__.update(vars(c.doc))
    doc.is_pos, doc.write_off_account, doc.redeem_loyalty_points = 0, None, 0
    doc.make_exchange_gain_loss_journal = Mock()
    c.methods['erpnext'].is_perpetual_inventory_enabled = lambda company: False
    c.methods['validate_expense_against_budget'] = Mock()
    c.methods['get_cost_center_allocation_data'] = lambda company, date, cost: (
        [('REDISTRIBUTED', 100)] if redistribute and cost == 'COST' else [])
    cached = c.runtime.get_cached_value
    c.runtime.get_cached_value = lambda dt, name, field: (
        [cached(dt, name, item) for item in field] if isinstance(field, list) else cached(dt, name, field))
    def get_gl_entries():
        ordinary = []
        for name in ('make_customer_gl_entry', 'make_tax_gl_entries', 'make_item_gl_entries', 'make_precision_loss_gl_entry'):
            c.methods[name](c.doc, ordinary)
        c.methods['process_debit_credit_difference'](ordinary)
        return advances.append_advance_deduction_gl_entries(doc, ordinary)
    doc.get_gl_entries = get_gl_entries
    core_calls, reverse_calls = [], []
    def native_core(rows, **kwargs):
        core_calls.append(kwargs)
        # This is native pre-insertion distribution/merge/toggle. The following
        # SQL insert is the explicit ORM/posting boundary, not a second solver.
        rows = c.methods['process_gl_map'](rows, merge_entries=kwargs['merge_entries'], precision=2,
            from_repost=kwargs['from_repost'])
        for row in rows:
            row.is_cancelled = 0
            c.methods['validate_currency'](row)
        store_gl(connection, doc, rows)
    import erpnext.accounts.general_ledger as core
    monkeypatch.setattr(core, 'make_gl_entries', native_core)
    monkeypatch.setattr(core, 'make_reverse_gl_entries', lambda **kwargs: reverse_calls.append(kwargs))
    return doc, core_calls, reverse_calls


@pytest.mark.parametrize('major', [15, 16])
@pytest.mark.parametrize('repost', [False, True])
def test_native_outer_posting_preserves_the_verified_release_and_caller_transaction(
        monkeypatch, upstream16, ledger_connection, major, repost):
    c = setup_case(monkeypatch, upstream16, ledger_connection, major)
    allocate(c, 115); store_doc(ledger_connection, c.doc)
    doc, core, reverse = posting_doc(c, ledger_connection, monkeypatch)
    doc.make_gl_entries(from_repost=repost)
    assert core == [dict(update_outstanding='Yes', merge_entries=False, from_repost=repost)]
    assert reverse == []
    release.verify_posted_releases(c.runtime, doc)
    # No helper or outer hook committed: the caller rolls back all new posting.
    ledger_connection.rollback()
    with ledger_connection.cursor() as cursor:
        cursor.execute('SELECT count(*) FROM `tabGL Entry`')
        assert cursor.fetchone()[0] == 0


@pytest.mark.parametrize('major', [15, 16])
@pytest.mark.parametrize('repost', [False, True])
def test_native_cost_redistribution_is_rejected_before_caller_commit(
        monkeypatch, upstream16, ledger_connection, major, repost):
    c = setup_case(monkeypatch, upstream16, ledger_connection, major)
    ledger_connection.commit()  # Fixture-owned prior advance posting only.
    allocate(c, 115); store_doc(ledger_connection, c.doc)
    doc, core, _ = posting_doc(c, ledger_connection, monkeypatch, redistribute=True)
    with pytest.raises(DeclaredVatError, match='recorded ledger'):
        doc.make_gl_entries(from_repost=repost)
    assert len(core) == 1
    assert c.runtime.log_error.call_count == 1
    ledger_connection.rollback()
    with ledger_connection.cursor() as cursor:
        cursor.execute("SELECT count(*) FROM `tabGL Entry` WHERE voucher_no<>'ADVANCE'")
        assert cursor.fetchone()[0] == 0


@pytest.mark.parametrize('major', [15, 16])
def test_auto_commit_many_writes_is_held_before_native_posting(monkeypatch, upstream16, ledger_connection, major):
    c = setup_case(monkeypatch, upstream16, ledger_connection, major)
    allocate(c, 115); store_doc(ledger_connection, c.doc)
    doc, core, _ = posting_doc(c, ledger_connection, monkeypatch)
    c.runtime.db.auto_commit_on_many_writes = True
    with pytest.raises(DeclaredVatError) as caught: doc.make_gl_entries()
    assert caught.value.code == 'advance_ledger_transaction' and core == []


@pytest.mark.parametrize('major', [15, 16])
def test_cancel_delegates_to_native_reversal_without_planning_a_new_release(
        monkeypatch, upstream16, ledger_connection, major):
    c = setup_case(monkeypatch, upstream16, ledger_connection, major)
    allocate(c, 115)
    c.doc.docstatus = 2
    doc, core, reverse = posting_doc(c, ledger_connection, monkeypatch)
    doc.make_gl_entries()
    assert core == [] and reverse == [dict(voucher_type='Sales Invoice', voucher_no='FINAL')]
    assert 'zatca_advance_ledger_plan' not in doc.flags


@pytest.mark.parametrize('major', [15, 16])
def test_missing_optional_capability_keeps_normal_native_posting(monkeypatch, upstream16, ledger_connection, major):
    c = setup_case(monkeypatch, upstream16, ledger_connection, major)
    allocate(c, 115); store_doc(ledger_connection, c.doc)
    doc, core, _ = posting_doc(c, ledger_connection, monkeypatch)
    monkeypatch.setattr(advances, 'supports_advance_deduction_schema', lambda doc=None: False)
    doc.make_gl_entries()
    assert len(core) == 1 and 'zatca_advance_ledger_plan' not in doc.flags
    with ledger_connection.cursor() as cursor:
        cursor.execute("SELECT count(*) FROM `tabGL Entry` WHERE voucher_no='FINAL' AND voucher_detail_no='FINAL-ADVANCE'")
        assert cursor.fetchone()[0] == 0
