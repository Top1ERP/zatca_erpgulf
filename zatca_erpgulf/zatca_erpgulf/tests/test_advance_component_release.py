"""Declared charges join actual native principal and VAT without tax repair.

Calculation, GL/PLE bodies and recorded release run unchanged. These are local
owned-service accounting contracts, not initial issuance or installed posting.
"""

import copy
import ast
import csv
import hashlib
import json
from decimal import Decimal as D
from pathlib import Path
import pytest

from .test_calculation_precision import upstream16
from .test_field_rounding import framework
from .native_advance_component_fixture import component_environment
from .test_advance_financial_pipeline import allocate, bind_gl
from .test_native_financial_calculation import NativeRecord
from .test_native_rounding_accounting import amount, vector
from .test_baseline_tax_compatibility import input_snapshot
from zatca_erpgulf.zatca_erpgulf import advance_deduction as advances
from zatca_erpgulf.zatca_erpgulf import advance_ledger_release as release
from zatca_erpgulf.zatca_erpgulf.template_vat_source import DeclaredVatError
from zatca_erpgulf.ksa_compliance.advance_ledger_budget import AdvanceLedgerBudgetError

PROFILES = [('SAR', '1', 'SAR'), ('USD', '3.75', 'USD'), ('USD', '3.123456789', 'SAR')]
FEES = [('Actual', 20), ('On Net Total', 2), ('On Item Quantity', 3)]


@pytest.mark.parametrize('major', [15, 16])
@pytest.mark.parametrize('currency,rate,party', PROFILES)
@pytest.mark.parametrize('kind,value', FEES)
@pytest.mark.parametrize('vat_rate', [0, 15])
@pytest.mark.parametrize('fraction', [D('.5'), D(1)])
@pytest.mark.parametrize('role', ['Charge', 'Allowance'])
def test_fiscal_metadata_and_recorded_release_keep_charge_principal_separate_from_vat(
        monkeypatch, upstream16, major, currency, rate, party, kind, value, vat_rate, fraction, role):
    flt = framework(major, upstream16, monkeypatch, 'Commercial Rounding').flt
    c = component_environment(monkeypatch, major, flt, currency=currency, rate=rate, party=party,
        kind=kind, value=value, vat_rate=vat_rate, role=role)
    fee = amount(c.advance.taxes[0].tax_amount_after_discount_amount)
    vat = amount(c.advance.taxes[1].tax_amount_after_discount_amount)
    fiscal_net = amount(c.advance.net_total)+fee
    total = amount(c.advance.grand_total)*fraction
    assert advances._advance_taxable_amount(c.advance) == fiscal_net
    assert advances._advance_tax_amount(c.advance) == vat
    rows = allocate(c, total)
    assert rows[0]['allocated_taxable_amount'] == fiscal_net*fraction
    assert rows[0]['allocated_tax_amount'] == vat*fraction
    assert {row['account'] for row in rows[0]['income_breakdown']} == {'DEFERRED', 'ADJUSTMENT'}
    assert {row['account'] for row in rows[0]['tax_breakdown']} == ({'TAX-ACCOUNT-0'} if vat else set())
    assert sum((row['allocated_amount'] for row in rows[0]['income_breakdown']), D(0)) == fiscal_net*fraction
    c.record_original()
    posted = copy.deepcopy(c.posted)
    entries = advances.append_advance_deduction_gl_entries(c.doc, [])
    assert sum((amount(row.debit)-amount(row.credit) for row in entries), D(0)) == 0
    assert vector(entries, 'ADJUSTMENT', '_in_transaction_currency') == fee*fraction
    assert vector(entries, 'TAX-ACCOUNT-0', '_in_transaction_currency') == vat*fraction
    assert vector(entries, 'DEFERRED', '_in_transaction_currency') == amount(c.advance.net_total)*fraction
    if fraction == 1:
        for account in ('ADJUSTMENT', 'TAX-ACCOUNT-0', 'DEFERRED'):
            assert vector(entries, account) == -vector(posted, account)
    assert c.methods['get_payment_ledger_entries'](entries)
    assert c.posted == posted
    c.doc.save.assert_not_called(); c.advance.save.assert_not_called()


@pytest.mark.parametrize('major', [15, 16])
@pytest.mark.parametrize('currency,rate,party', PROFILES)
def test_zero_final_goods_net_is_not_replaced_by_its_original_undiscounted_amount(
        monkeypatch, upstream16, major, currency, rate, party):
    flt = framework(major, upstream16, monkeypatch, 'Commercial Rounding').flt
    c = component_environment(monkeypatch, major, flt, currency=currency, rate=rate, party=party, zero_goods=True)
    assert c.advance.net_total == 0 and all(item.amount > 0 and item.net_amount == 0 for item in c.advance.items)
    rows = allocate(c, D(23))
    assert advances._advance_taxable_amount(c.advance) == 20 and advances._advance_tax_amount(c.advance) == 3
    assert rows[0]['income_breakdown'] == [dict(account='ADJUSTMENT', cost_center='COST', project=None,
        source_amount=D(20), allocated_amount=D(20))]
    entries = advances.append_advance_deduction_gl_entries(c.doc, [])
    assert vector(entries, 'ADJUSTMENT', '_in_transaction_currency') == 20
    assert vector(entries, 'TAX-ACCOUNT-0', '_in_transaction_currency') == 3
    assert vector(entries, 'DEFERRED', '_in_transaction_currency') == 0


@pytest.mark.parametrize('major', [15, 16])
@pytest.mark.parametrize('currency,rate,party', PROFILES)
def test_partial_allowance_declaration_keeps_review_without_partial_row_mutation(
        monkeypatch, upstream16, major, currency, rate, party):
    flt = framework(major, upstream16, monkeypatch, 'Commercial Rounding').flt
    c = component_environment(monkeypatch, major, flt, currency=currency, rate=rate, party=party, role='Allowance')
    assert advances._advance_taxable_amount(c.advance) == 180 and advances._advance_tax_amount(c.advance) == 27
    c.advance.taxes[0].custom_zatca_component_role = None
    row = NativeRecord(name='ALLOCATION', idx=1, advance_invoice=c.advance.name, allocated_total_amount=D('103.50'))
    c.doc.custom_zatca_advance_deduction_details = [row]
    before = input_snapshot(row)
    with pytest.raises(DeclaredVatError): advances.validate_sales_invoice_advance_deductions(c.doc)
    assert input_snapshot(row) == before
    with pytest.raises(AdvanceLedgerBudgetError, match='advance_recorded_components:tax_components_role'):
        release.read_recorded_release(c.runtime, c.doc, {}, row.name, source=c.advance,
            account_currency=lambda account: c.currencies[account])


@pytest.mark.parametrize('major', [15, 16])
@pytest.mark.parametrize('currency,rate,party', PROFILES)
@pytest.mark.parametrize('role', ['Charge', 'Allowance'])
def test_two_partial_charge_releases_close_each_original_recorded_component(
        monkeypatch, upstream16, major, currency, rate, party, role):
    flt = framework(major, upstream16, monkeypatch, 'Commercial Rounding').flt
    c = component_environment(monkeypatch, major, flt, currency=currency, rate=rate, party=party, role=role)
    half = amount(c.advance.grand_total)/2
    allocate(c, half)
    first = advances.append_advance_deduction_gl_entries(c.doc, [])
    c.record_posted(c.doc, first)
    second = copy.deepcopy(c.doc)
    second.name, second.flags = 'FINAL-2', NativeRecord()
    bind_gl(second, c.methods)
    second.custom_zatca_advance_deduction_details = []
    c.documents[second.name] = second
    c.doc = second
    allocate(c, half)
    last = advances.append_advance_deduction_gl_entries(c.doc, [])
    original = [row for row in c.posted if row.voucher_no == c.advance.name]
    for account in ('ADJUSTMENT', 'TAX-ACCOUNT-0', 'DEFERRED'):
        for suffix in ('', '_in_transaction_currency'):
            assert vector(first, account, suffix)+vector(last, account, suffix) == -vector(original, account, suffix)


def prior_charge_callers():
    """Pinned prior caller bodies; shared positive ledger primitives are unchanged."""
    path = Path(__file__).with_name('fixtures')/'advance_charge_prior_6b1d674.py'
    raw = path.read_bytes()
    metadata = json.loads(path.with_suffix('.json').read_text())
    assert hashlib.sha256(raw).hexdigest() == metadata['fixture_sha256']
    nodes = {node.name: node for node in ast.parse(raw).body if isinstance(node, ast.FunctionDef)}
    for module in metadata['modules'].values():
        for name, digest in module['functions'].items():
            assert hashlib.sha256(ast.get_source_segment(raw.decode(), nodes[name]).encode()).hexdigest() == digest
    namespace = dict(vars(advances))
    namespace.update(vars(release))
    exec(compile(raw, str(path), 'exec'), namespace)
    return namespace, metadata


@pytest.mark.parametrize('total', [D('.03'), D('1.15'), D(20), D('126.50'), D(253)])
def test_prior_and_current_charge_metadata_and_recorded_vat_disposition_are_explicit(
        monkeypatch, upstream16, total):
    flt = framework(15, upstream16, monkeypatch, 'Commercial Rounding').flt
    c = component_environment(monkeypatch, 15, flt)
    c.record_original()
    before = input_snapshot(c.advance)
    old, metadata = prior_charge_callers()
    previous_row = NativeRecord(name='ALLOCATION', idx=1, advance_invoice=c.advance.name, allocated_total_amount=total)
    c.doc.custom_zatca_advance_deduction_details = [previous_row]
    previous = old['_validate_and_enrich_row'](c.doc, previous_row, lock=False)
    prior_plan = old['read_recorded_release'](c.runtime, c.doc, previous, previous_row.name,
        source=c.advance, account_currency=lambda account: c.currencies[account])
    current_row = NativeRecord(name='ALLOCATION', idx=1, advance_invoice=c.advance.name, allocated_total_amount=total)
    c.doc.custom_zatca_advance_deduction_details = [current_row]
    current = advances._validate_and_enrich_row(c.doc, current_row, lock=False)
    current_plan = release.read_recorded_release(c.runtime, c.doc, current, current_row.name,
        source=c.advance, account_currency=lambda account: c.currencies[account])
    def account_values(plan):
        return {account: sum((row.transaction for row in plan.movements if row.key.account == account), D(0))
            for account in ('DEFERRED', 'ADJUSTMENT', 'TAX-ACCOUNT-0')}
    a, b = account_values(prior_plan), account_values(current_plan)
    assert old['_advance_taxable_amount'](c.advance) == 200 and old['_advance_tax_amount'](c.advance) == 53
    assert advances._advance_taxable_amount(c.advance) == 220 and advances._advance_tax_amount(c.advance) == 33
    if total == D('.03'):
        assert (previous['allocated_taxable_amount'], previous['allocated_tax_amount']) == (D('.02'), D('.01'))
        assert (current['allocated_taxable_amount'], current['allocated_tax_amount']) == (D('.03'), D(0))
        assert a == {'DEFERRED': D('.02'), 'ADJUSTMENT': D(0), 'TAX-ACCOUNT-0': D('.01')}
        assert b == {'DEFERRED': D('.03'), 'ADJUSTMENT': D(0), 'TAX-ACCOUNT-0': D(0)}
    else:
        assert a == b
    assert input_snapshot(c.advance) == before
    directory = Path('/tmp/zatca-axis3-advance-charge-review')
    directory.mkdir(exist_ok=True)
    (directory/(str(total)+'.json')).write_text(json.dumps(dict(total=str(total),
        prior_revision=metadata['revision'], prior_allocated_net=str(previous['allocated_taxable_amount']),
        current_allocated_net=str(current['allocated_taxable_amount']),
        prior_allocated_vat=str(previous['allocated_tax_amount']), current_allocated_vat=str(current['allocated_tax_amount']),
        prior_components={key: str(value) for key, value in a.items()},
        current_components={key: str(value) for key, value in b.items()}, approved=False), indent=2)+'\n')


@pytest.mark.parametrize('language', ['en', 'ar'])
def test_advance_review_is_localized_once_but_diagnostics_stay_english(monkeypatch, upstream16, language):
    flt = framework(15, upstream16, monkeypatch, 'Commercial Rounding').flt
    c = component_environment(monkeypatch, 15, flt, role='Allowance')
    c.advance.taxes[0].custom_zatca_component_role = None
    path = Path(__file__).resolve().parents[2]/'translations/ar.csv'
    with path.open(newline='') as stream:
        translations = {row[0]: row[1] for row in csv.reader(stream) if len(row) >= 2}
    assert translations[release.REVIEW] != release.REVIEW
    translate = (lambda message: translations.get(message, message)) if language == 'ar' else str
    monkeypatch.setattr(advances, '_', translate)
    messages = []
    def throwing(message, *, exc=None, **options):
        messages.append(message)
        raise exc
    c.runtime.throw = throwing
    with pytest.raises(DeclaredVatError) as caught: allocate(c, D('103.50'))
    assert messages == [translate(release.REVIEW)]
    assert caught.value.diagnostic_logged
    assert c.runtime.log_error.call_count == 1
    diagnostic = c.runtime.log_error.call_args.kwargs['message']
    assert diagnostic == 'advance_components:tax_components_role: '+release.REVIEW
    assert translations[release.REVIEW] not in diagnostic


@pytest.mark.parametrize('major', [15, 16])
@pytest.mark.parametrize('currency,rate,party', PROFILES)
@pytest.mark.parametrize('separate_dimension', [False, True])
def test_native_merged_allowance_account_retains_only_its_actual_negative_dimension_key(
        monkeypatch, upstream16, major, currency, rate, party, separate_dimension):
    flt = framework(major, upstream16, monkeypatch, 'Commercial Rounding').flt
    c = component_environment(monkeypatch, major, flt, currency=currency, rate=rate,
        party=party, role='Allowance', principal_account='DEFERRED')
    if separate_dimension: c.advance.taxes[0].cost_center = 'REBATE'
    # Cost-centre values are raw GL metadata inputs, not recalculated amounts.
    c.record_original()
    merged = c.methods['merge_similar_entries'](copy.deepcopy(c.posted), precision=2)
    c.posted[:] = merged
    allocate(c, D('103.50'))
    entries = advances.append_advance_deduction_gl_entries(c.doc, [])
    principal = [row for row in entries if row.account == 'DEFERRED']
    assert vector(principal, 'DEFERRED', '_in_transaction_currency') == 90
    by_cost = {row.cost_center: amount(row.debit_in_transaction_currency)-amount(row.credit_in_transaction_currency)
        for row in principal}
    assert by_cost == ({'COST': D(100), 'REBATE': D(-10)} if separate_dimension else {'COST': D(90)})
    assert sum((amount(row.debit)-amount(row.credit) for row in entries), D(0)) == 0
