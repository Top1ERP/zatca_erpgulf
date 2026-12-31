"""Native-calculated advances, actual enrichment/XML/GL and ledger projection.

Schema, master/account lookups, historical query rows and get_gl_dict are explicit
synthetic boundaries. No installed posting, SQL, file, CA or authority is used.
Pinned native monetary GL methods and payment-ledger mapping execute unchanged.
"""

import __future__
import ast
import copy
from decimal import Decimal
import hashlib
import json
from pathlib import Path
import textwrap
from types import MethodType, SimpleNamespace
from unittest.mock import Mock

import frappe
from frappe.utils import cint
from lxml import etree
import pytest

from zatca_erpgulf.zatca_erpgulf import advance_deduction as advances, historical_financial_xml
from zatca_erpgulf.zatca_erpgulf.artifact_evidence import NS
from zatca_erpgulf.zatca_erpgulf.tests.test_baseline_tax_compatibility import MODULES, input_snapshot
from zatca_erpgulf.zatca_erpgulf.tests.test_calculation_precision import upstream16
from zatca_erpgulf.zatca_erpgulf.tests.test_field_rounding import framework
from zatca_erpgulf.zatca_erpgulf.tests.test_financial_xml_validation import validate
from zatca_erpgulf.zatca_erpgulf.tests.test_native_financial_calculation import calculate, NativeRecord

FIXTURES = Path(__file__).with_name('fixtures')
PARENT_SHA = '338c93b86e7927ce2425859c547ad5fcc3b65fd8f59a30c883ac99f7f744359d'
ROOTS = {15: Path(__file__).resolve().parents[5] / 'apps/erpnext/erpnext',
    16: Path('/tmp/zatca-erpnext16-rounding-ade850bbd6a7/erpnext')}


def previous():
    content = (FIXTURES / 'advance_fx_f60c85c.py').read_bytes()
    assert hashlib.sha256(content).hexdigest() == PARENT_SHA
    namespace = dict(vars(advances))
    exec(compile(content, 'frozen-advance-fx/f60c85c', 'exec'), namespace)
    return namespace


def native_functions(major, runtime, flt, account_currency):
    namespace = dict(frappe=runtime, qb=runtime.qb, flt=flt, cint=cint, _=str, copy=copy,
        get_account_currency=account_currency, get_dimensions=lambda: [],
        get_accounting_dimensions=lambda: [], StockOverReturnError=ValueError,
        InvalidAccountCurrency=ValueError, validate_party_gle_currency=Mock(),
        erpnext=SimpleNamespace(get_company_currency=lambda company: 'SAR'),
        get_field_precision=lambda *args, **kw: 2, update_accounting_dimensions=Mock(),
        get_round_off_account_and_cost_center=lambda *args: ('ROUND', 'COST', None))
    pins = json.loads((FIXTURES / 'advance_native_ledger_sources.json').read_text())[str(major)]
    for relative, record in pins['files'].items():
        content = (ROOTS[major] / relative).read_bytes()
        assert hashlib.sha256(content).hexdigest() == record['sha256']
        tree = ast.parse(content)
        body = tree.body if record['class'] is None else next(node.body for node in tree.body
            if isinstance(node, ast.ClassDef) and node.name == record['class'])
        for node in body:
            if isinstance(node, ast.FunctionDef) and node.name in record['methods']:
                source = textwrap.dedent(ast.get_source_segment(content.decode(), node))
                assert hashlib.sha256(source.encode()).hexdigest() == record['methods'][node.name]
                previous = namespace.get(node.name)
                exec(compile(source, relative + '/' + node.name, 'exec',
                    flags=__future__.annotations.compiler_flag), namespace)
                exported = record.get('method_aliases', {}).get(node.name)
                if record.get('method_prefix') or exported:
                    namespace[exported or record['method_prefix']+node.name] = namespace.pop(node.name)
                    if previous is not None: namespace[node.name] = previous
        for node in tree.body:
            if isinstance(node, ast.FunctionDef) and node.name in record.get('functions', {}):
                source = textwrap.dedent(ast.get_source_segment(content.decode(), node))
                assert hashlib.sha256(source.encode()).hexdigest() == record['functions'][node.name]
                exec(compile(source, relative + '/' + node.name, 'exec',
                    flags=__future__.annotations.compiler_flag), namespace)
            elif isinstance(node, ast.ClassDef) and node.name in record.get('classes', {}):
                source = textwrap.dedent(ast.get_source_segment(content.decode(), node))
                assert hashlib.sha256(source.encode()).hexdigest() == record['classes'][node.name]
                exec(compile(source, relative + '/' + node.name, 'exec',
                    flags=__future__.annotations.compiler_flag), namespace)
            elif isinstance(node, ast.Assign):
                names = [target.id for target in node.targets if isinstance(target, ast.Name)]
                for name in set(names) & record.get('constants', {}).keys():
                    source = textwrap.dedent(ast.get_source_segment(content.decode(), node))
                    assert hashlib.sha256(source.encode()).hexdigest() == record['constants'][name]
                    exec(compile(source, relative + '/' + name, 'exec'), namespace)
    return namespace


class Query:
    """Only the native mapping's receivable-account metadata lookup."""
    def select(self, *args): return self
    def where(self, *args): return self
    def run(self, **kw): return [frappe._dict(name='AR', account_type='Receivable')]


def bind_gl(current, methods):
    """Explicit get_gl_dict metadata boundary, not a GL amount calculator."""
    def gl_dict(values, account_currency=None, item=None):
        values = dict(values)
        entry = frappe._dict(dict(company=current.company, voucher_type=current.doctype, voucher_no=current.name,
            account_currency=account_currency or 'SAR', debit=0, credit=0, debit_in_account_currency=0,
            credit_in_account_currency=0, debit_in_transaction_currency=0, credit_in_transaction_currency=0,
            posting_date=current.posting_date, party_type=None, party=None, cost_center=None, project=None,
            finance_book=None, due_date=None, voucher_detail_no=None, against_voucher=None,
            against_voucher_type=None, advance_voucher_no=None, remarks=None) | values)
        methods['set_balance_in_account_currency'](entry, account_currency or 'SAR', current.conversion_rate, 'SAR')
        return entry
    current.get_gl_dict = gl_dict
    for name in ('get_amount_and_base_amount', 'get_tax_amounts', 'set_transaction_currency_and_rate_in_gl_map'):
        setattr(current, name, MethodType(methods[name], current))


def environment(monkeypatch, major, flt, *, currency='USD', rate='3.123456', party_currency='USD', template=False,
                calculation_options=None):
    doc, records, runtime = calculate(major, flt, currency=currency, has_template=template,
        conversion_rate=float(rate), **(calculation_options or {}))
    advance, _, _ = calculate(major, flt, currency=currency, has_template=template,
        conversion_rate=float(rate))
    documents = {}
    for current, name, marker in ((doc, 'FINAL', 0), (advance, 'ADVANCE', 1)):
        current.name, current.customer, current.docstatus = name, 'SYNTHETIC-CUSTOMER', 1
        current.is_advance_payment, current.custom_zatca_status = marker, 'PHASE-1 QR GENERATED' if marker else ''
        current.posting_date, current.posting_time, current.due_date = '2026-10-01', '09:05:42', '2026-10-01'
        current.custom_uuid = '40000000-0000-4000-8000-000000000001'
        current.party_account_currency = party_currency
        current.debit_to, current.cost_center, current.project = 'AR', 'COST', None
        current.against_income_account, current.update_stock = 'DEFERRED' if marker else 'SALES', 0
        current.is_internal_transfer = lambda: False
        current.update_outstanding_for_self = 0
        current.use_company_roundoff_cost_center = 0
        field = current.meta.has_field
        current.meta.has_field = lambda name, field=field: name in ('is_advance_payment', advances.DETAIL_FIELD) or field(name)
        for item in current.items:
            item.income_account = 'DEFERRED' if marker else 'SALES'
            item.cost_center, item.project, item.is_fixed_asset = 'COST', None, False
            item.enable_deferred_revenue = False
        for tax in current.taxes: tax.cost_center = 'COST'
        documents[name] = current
    statements, posted = [], []
    def record_posted(current, entries):
        # Explicit GL insertion boundary: append_advance_deduction_gl_entries
        # itself never posts. Preserve exact prior output, not a reconstruction.
        for index, row in enumerate(entries):
            saved = copy.deepcopy(row)
            saved.update(name=current.name+'-GL-'+str(index), voucher_no=current.name,
                is_cancelled=0, transaction_currency=current.currency)
            methods['validate_currency'](saved)
            # Frappe's MariaDB Currency storage is DECIMAL(21,9). Simulate that
            # persistence boundary, retaining real sub-cent values while removing
            # binary float noise such as0.009999999999990905. No q2 repair.
            for field in ('debit', 'credit', 'debit_in_account_currency', 'credit_in_account_currency',
                    'debit_in_transaction_currency', 'credit_in_transaction_currency'):
                saved[field] = Decimal(str(saved.get(field) or 0)).quantize(Decimal('.000000001'), rounding='ROUND_HALF_UP')
            posted.append(saved)
    def record_original(current=None):
        current = current or documents['ADVANCE']
        if any(row.voucher_no == current.name for row in posted): return
        original = []
        for name in ('make_customer_gl_entry', 'make_tax_gl_entries', 'make_item_gl_entries', 'make_precision_loss_gl_entry'):
            methods[name](current, original)
        methods['process_debit_credit_difference'](original)
        current.set_transaction_currency_and_rate_in_gl_map(original)
        record_posted(current, original)
    records['Sales Invoice', 'ADVANCE'] = advance
    def sql(statement, values, **options):
        statements.append((statement, values))
        if statement.startswith('select name from `tabSales Invoice`'):
            assert values in documents
            return [(values,)]
        if 'select name, grand_total, rounded_total' in statement:
            assert options == {'as_dict': True}
            return []  # Explicit empty prior advance-credit fixture.
        if 'select detail.name, detail.parent' in statement:
            field, reference, company = values
            assert field == advances.DETAIL_FIELD
            return [frappe._dict(name=row.name, parent=current.name,
                is_return=int(current.get('is_return') or 0), return_against=current.get('return_against'),
                update_outstanding_for_self=current.get('update_outstanding_for_self'),
                parent_account=current.debit_to, parent_customer=current.customer, parent_currency=current.currency,
                allocated_total_amount=row.allocated_total_amount,
                allocated_taxable_amount=row.allocated_taxable_amount, allocated_tax_amount=row.allocated_tax_amount)
                for current in documents.values() if current.docstatus == 1 and current.company == company
                for row in current.get(advances.DETAIL_FIELD, []) if row.advance_invoice == reference]
        if 'select name, net_total, total_taxes_and_charges' in statement:
            return []  # Explicit empty native credit-note GL fixture.
        if 'select distinct voucher_no from `tabGL Entry`' in statement:
            company, account, customer, reference, _ = values
            return [frappe._dict(voucher_no=name) for name in sorted({row.voucher_no for row in posted
                if not row.is_cancelled and row.voucher_no != reference and row.account == account
                and row.party == customer and row.against_voucher == reference})]
        if "voucher_type!='Sales Invoice'" in statement:
            assert all(row.voucher_type == 'Sales Invoice' for row in posted)
            return []  # This bounded fixture has no external allocated receipt.
        if 'select entry.* from `tabGL Entry`' in statement:
            reference = values[2]
            record_original(documents[reference])
            return [row for row in posted if not row.is_cancelled and documents[row.voucher_no].docstatus == 1
                and (row.voucher_no == reference or documents[row.voucher_no].get('return_against') == reference
                    or any(child.advance_invoice == reference for child in documents[row.voucher_no].get(advances.DETAIL_FIELD, [])))]
        if 'parent_invoice.return_against =' in statement:
            field, advance_name, reference, excluded = values
            assert field == advances.DETAIL_FIELD
            return [(row.allocated_total_amount,) for current in documents.values()
                if current.docstatus == 1 and current.get('is_return') and current.name != excluded
                and current.get('return_against') == reference
                for row in current.custom_zatca_advance_deduction_details
                if row.advance_invoice == advance_name]
        if 'select detail.allocated_total_amount, parent_invoice.is_return' in statement:
            excluded = values[2] if len(values) > 2 else None
            return [(row.allocated_total_amount, int(current.get('is_return') or 0))
                for current in documents.values()
                if current.docstatus == 1 and current.name != excluded
                for row in current.custom_zatca_advance_deduction_details
                if row.advance_invoice == values[1]]
        assert 'coalesce(sum(' in statement and 'ZATCA Sales Invoice Advance Deduction' in statement
        excluded = values[2] if len(values) > 2 else None
        total = sum(row.allocated_total_amount for current in documents.values()
            if current.docstatus == 1 and current.name != excluded
            for row in current.custom_zatca_advance_deduction_details if row.advance_invoice == values[1])
        return [(total,)]
    runtime.db = SimpleNamespace(exists=lambda dt, name: dt == 'Sales Invoice' and name in documents,
        sql=sql, get_single_value=lambda dt, field: 0)
    runtime.get_single_value = runtime.db.get_single_value
    runtime.get_all = lambda dt, **kw: []  # Explicit empty prior credit-note fixture.
    runtime.get_list = lambda dt, **kw: [frappe._dict(name='ADVANCE')]
    runtime.get_meta = lambda dt: SimpleNamespace(has_field=lambda field: True, get_field=lambda field: object())
    runtime.get_cached_value = lambda dt, name, field: {'round_off_account': 'ROUND', 'round_off_cost_center': 'COST', 'default_currency': 'SAR'}[field]
    def saved_document(dt, name, **options):
        try:
            return documents[name] if dt == 'Sales Invoice' else records[dt, name]
        except KeyError:
            raise frappe.DoesNotExistError('Owned fixture saved document missing') from None
    runtime.get_doc = saved_document
    runtime.log_error = Mock()
    def throwing(message, *args, exc=None, **kw):
        raise exc if isinstance(exc, Exception) else ValueError(message)
    runtime.throw = throwing
    runtime.qb = SimpleNamespace(DocType=lambda name: frappe._dict(
        name=None, account_type=SimpleNamespace(isin=lambda values: True), company=SimpleNamespace(isin=lambda values: True)),
        from_=lambda table: Query())
    for module in (*MODULES, advances):
        monkeypatch.setattr(module, 'frappe', runtime)
        monkeypatch.setattr(module, '_', str)
    # Schema availability is an explicit seam, never a site or installed proof.
    monkeypatch.setattr(advances, 'supports_advance_deduction_schema', lambda doc=None: True)
    from zatca_erpgulf.zatca_erpgulf import create_xml_final_part as lines, zatca_runtime
    monkeypatch.setattr(lines, 'supports_advance_deduction_schema', lambda doc=None: True)
    monkeypatch.setattr(zatca_runtime, 'supports_advance_deduction_schema', lambda doc=None: True)
    import erpnext.accounts.utils as accounts
    currencies = {'AR': party_currency, 'ROUND': 'SAR', 'DEFERRED': 'SAR', 'SALES': 'SAR', 'TAX-ACCOUNT-0': 'SAR'}
    account_currency = lambda account: currencies[account]
    monkeypatch.setattr(accounts, 'get_account_currency', account_currency)
    methods = native_functions(major, runtime, flt, account_currency)
    for current in documents.values():
        bind_gl(current, methods)
    return SimpleNamespace(doc=doc, advance=advance, records=records, runtime=runtime,
        documents=documents, methods=methods, currencies=currencies, statements=statements,
        posted=posted, record_posted=record_posted, record_original=record_original)


def allocate(c, total):
    c.doc.custom_zatca_advance_deduction_details = [NativeRecord(name=c.doc.name+'-ADVANCE', idx=1, advance_invoice='ADVANCE', allocated_total_amount=total)]
    advances.validate_sales_invoice_advance_deductions(c.doc)
    return c.doc.flags.zatca_direct_advance_rows


@pytest.mark.parametrize('major', [15, 16])
@pytest.mark.parametrize('currency,rate,party', [('SAR', '1', 'SAR')] + [
    ('USD', rate, party) for rate in ('3.75', '3.123456', '3.123456789') for party in ('SAR', 'USD')])
@pytest.mark.parametrize('total', [115, 230])
@pytest.mark.parametrize('template', [False, True])
def test_native_calculated_enriched_advance_keeps_fiscal_vat_and_balances_base_gl(
        monkeypatch, upstream16, major, currency, rate, party, total, template):
    flt = framework(major, upstream16, monkeypatch, 'Commercial Rounding').flt
    c = environment(monkeypatch, major, flt, currency=currency, rate=rate, party_currency=party, template=template)
    rows = allocate(c, total)
    assert rows[0]['allocated_taxable_amount'] == Decimal(total) / Decimal('1.15')
    content = historical_financial_xml.render_current_financial_xml(c.doc, runtime=c.runtime)
    validate(content, c.doc, c.records)
    root = etree.fromstring(content)
    assert Decimal(root.find('cac:LegalMonetaryTotal/cbc:PrepaidAmount', NS).text) == total
    assert Decimal(root.find('cac:LegalMonetaryTotal/cbc:PayableAmount', NS).text) == 230 - total
    assert root.xpath('./cac:InvoiceLine/cac:DocumentReference/cbc:DocumentTypeCode/text()', namespaces=NS) == ['386']
    original = []
    for name in ('make_customer_gl_entry', 'make_tax_gl_entries', 'make_item_gl_entries', 'make_precision_loss_gl_entry'):
        c.methods[name](c.advance, original)
    # Finish native pre-posting balance handling, including removal/replacement
    # of a precision-loss entry; do not assume component methods alone balance.
    c.methods['process_debit_credit_difference'](original)
    assert sum(Decimal(str(entry.debit)) - Decimal(str(entry.credit)) for entry in original).quantize(Decimal('.01')) == 0
    # Posting now adds only a request-local expected-plan flag. Compare the
    # canonical saved business observation, not transient validation flags.
    from zatca_erpgulf.zatca_erpgulf.issuing_attempt import _source_observation
    before = _source_observation(c.doc)
    entries = advances.append_advance_deduction_gl_entries(c.doc, [])
    assert sum(Decimal(str(entry.debit)) - Decimal(str(entry.credit)) for entry in entries).quantize(Decimal('.01')) == 0
    tax = next(entry for entry in entries if entry.account == 'TAX-ACCOUNT-0')
    expected_tax = (Decimal(total) / Decimal('1.15') * Decimal('.15') * Decimal(rate)).quantize(Decimal('.01'), rounding='ROUND_HALF_UP')
    assert Decimal(str(tax.debit)) == expected_tax
    assert _source_observation(c.doc) == before
    mapped = c.methods['get_payment_ledger_entries'](entries)
    assert len(mapped) == 1 and mapped[0].against_voucher_no == 'ADVANCE'
    assert Decimal(str(mapped[0].amount_in_account_currency)) == -(
        (Decimal(total) * Decimal(rate)).quantize(Decimal('.01'), rounding='ROUND_HALF_UP') if party == 'SAR' else Decimal(total))
    c.doc.save.assert_not_called(); c.advance.save.assert_not_called()


@pytest.mark.parametrize('major', [15, 16])
@pytest.mark.parametrize('rate', ['3.75', '3.123456', '3.123456789'])
@pytest.mark.parametrize('party', ['SAR', 'USD'])
@pytest.mark.parametrize('total', [115, 230])
def test_actual_return_enrichment_reverses_the_same_ledger_currency_and_vat(monkeypatch, upstream16, major, rate, party, total):
    flt = framework(major, upstream16, monkeypatch, 'Commercial Rounding').flt
    c = environment(monkeypatch, major, flt, rate=rate, party_currency=party)
    allocate(c, total)
    released = advances.append_advance_deduction_gl_entries(c.doc, [])
    c.record_posted(c.doc, released)
    returned, _, _ = calculate(major, flt, currency='USD', conversion_rate=float(rate), returned=True)
    for field in ('customer', 'docstatus', 'is_advance_payment', 'party_account_currency', 'debit_to',
            'cost_center', 'project', 'posting_date', 'posting_time', 'due_date', 'meta'):
        setattr(returned, field, getattr(c.doc, field))
    returned.name, returned.return_against = 'RETURN', 'FINAL'
    returned.custom_zatca_advance_deduction_details = [NativeRecord(name='RETURN-ADVANCE', idx=1, advance_invoice='ADVANCE', allocated_total_amount=-total)]
    bind_gl(returned, c.methods)
    c.documents['RETURN'] = returned
    advances.validate_sales_invoice_advance_deductions(returned)
    reverse = advances.append_advance_deduction_gl_entries(returned, [])
    assert all(entry.debit_in_account_currency >= 0 and entry.credit_in_account_currency >= 0 for entry in reverse)
    def movement(rows, account, suffix=''):
        return sum(Decimal(str(row.get('debit' + suffix, 0))) - Decimal(str(row.get('credit' + suffix, 0)))
            for row in rows if row.account == account).quantize(Decimal('.01'))
    for account in set(row.account for row in released + reverse):
        assert movement(released, account) + movement(reverse, account) == 0
        assert movement(released, account, '_in_account_currency') + movement(reverse, account, '_in_account_currency') == 0
    mapped = c.methods['get_payment_ledger_entries'](reverse)
    assert mapped[0].against_voucher_no == 'ADVANCE' and mapped[0].amount_in_account_currency > 0
    assert c.methods['get_payment_ledger_entries'](reverse, cancel=1)[0].amount_in_account_currency == -mapped[0].amount_in_account_currency
    content = historical_financial_xml.render_current_financial_xml(returned, runtime=c.runtime)
    validate(content, returned, c.records)
    if party == 'USD':
        old = previous()['append_advance_deduction_gl_entries'](returned, [])
        assert next(row for row in old if row.account == 'AR').debit_in_account_currency == -total


def test_full_precision_changes_base_money_but_does_not_change_transaction_vat(monkeypatch, upstream16):
    flt = framework(16, upstream16, monkeypatch, 'Commercial Rounding').flt
    c = environment(monkeypatch, 16, flt)
    allocate(c, 115)
    old = previous()['append_advance_deduction_gl_entries'](c.doc, [])
    new = advances.append_advance_deduction_gl_entries(c.doc, [])
    assert next(row for row in old if row.account == 'AR').credit == 358.80
    assert next(row for row in new if row.account == 'AR').credit == 359.20
    assert next(row for row in old if row.account == 'TAX-ACCOUNT-0').debit_in_transaction_currency == 15
    assert next(row for row in new if row.account == 'TAX-ACCOUNT-0').debit_in_transaction_currency == 15


def test_base_rounding_is_not_assigned_to_the_last_vat_entry(monkeypatch, upstream16):
    flt = framework(16, upstream16, monkeypatch, 'Commercial Rounding').flt
    # This rate already had two decimals; the difference below isolates the
    # old last-debit residual algorithm rather than exchange-rate truncation.
    c = environment(monkeypatch, 16, flt, rate='3.75')
    rows = allocate(c, 1.15)
    assert rows[0]['allocated_taxable_amount'] == Decimal('1.00')
    assert rows[0]['allocated_tax_amount'] == Decimal('.15')
    # The frozen writer fails before returning any map: its residual branch
    # adds a Decimal to the float stored in the last (VAT) debit. Preserve that
    # actual failure rather than pretending it returned a changed VAT amount.
    with pytest.raises(TypeError, match='float.*decimal.Decimal'):
        previous()['append_advance_deduction_gl_entries'](c.doc, [])
    new = advances.append_advance_deduction_gl_entries(c.doc, [])
    assert next(row for row in new if row.account == 'TAX-ACCOUNT-0').debit == .56
    # The recorded income shares have the same accounting key. Their single
    # remaining pool releases3.75, rather than converting two0.50 shares to1.88
    # each and manufacturing a0.01 Round Off credit.
    assert sum(Decimal(str(row.debit)) for row in new if row.account == 'DEFERRED') == Decimal('3.75')
    assert not any(row.account == 'ROUND' for row in new)
    assert sum(Decimal(str(row.debit)) - Decimal(str(row.credit)) for row in new).quantize(Decimal('.01')) == 0
    assert not any(row.account == 'ROUND' and row.debit_in_transaction_currency for row in new)



def test_rate_comparison_and_automatic_choice_do_not_merge_distinct_rates(monkeypatch, upstream16):
    flt = framework(16, upstream16, monkeypatch, 'Commercial Rounding').flt
    c = environment(monkeypatch, 16, flt)
    near = copy.copy(c.advance)
    near.name, near.conversion_rate = 'NEAR', 3.123455
    c.documents['NEAR'] = near
    c.runtime.get_list = lambda dt, **kw: [frappe._dict(name='NEAR'), frappe._dict(name='ADVANCE')]
    def append(field, values):
        row = NativeRecord(idx=len(c.doc.get(field)) + 1, **values)
        c.doc.get(field).append(row)
        return row
    c.doc.append = append
    previous()['_validate_same_party_and_currency'](c.doc, near)
    with pytest.raises(ValueError, match='exchange rate'):
        advances._validate_same_party_and_currency(c.doc, near)
    assert previous()['populate_zatca_advance_deductions'](c.doc)[0].advance_invoice == 'NEAR'
    assert advances.populate_zatca_advance_deductions(c.doc)[0].advance_invoice == 'ADVANCE'


@pytest.mark.parametrize('bad', [None, '', 0, False, True, '-1', 'NaN', 'Infinity', 'PRIVATE', [], Decimal('1e1000')])
def test_invalid_foreign_rates_are_not_changed_to_one_or_a_two_decimal_rate(monkeypatch, bad):
    from zatca_erpgulf.zatca_erpgulf.template_vat_source import DeclaredVatError
    def throwing(message, *, exc): raise exc
    runtime = SimpleNamespace(throw=Mock(side_effect=throwing), log_error=Mock())
    monkeypatch.setattr(advances, 'frappe', runtime)
    monkeypatch.setattr(advances, '_', str)
    doc = NativeRecord(currency='USD', company_currency='SAR', conversion_rate=bad)
    with pytest.raises(DeclaredVatError) as caught: advances._conversion_rate(doc)
    assert caught.value.code == 'advance_exchange_rate' and str(caught.value) == advances.RATE_REVIEW
    runtime.log_error.assert_called_once()
    assert doc.conversion_rate is bad


@pytest.mark.parametrize('value', [None, '', 1, '1.000000000', Decimal('1.000000000')])
def test_local_unit_rate_compatibility_and_full_precision_scalar_values(monkeypatch, value):
    assert advances._conversion_rate(NativeRecord(currency='SAR', conversion_rate=value)) == 1
    assert advances._conversion_rate(NativeRecord(currency='USD', conversion_rate=Decimal('3.123456789'))) == Decimal('3.123456789')


@pytest.mark.parametrize('fault', ['missing-account', 'foreign-account'])
def test_base_rounding_cannot_pick_a_vat_account_or_append_half_a_gl_map(monkeypatch, upstream16, fault):
    flt = framework(16, upstream16, monkeypatch, 'Commercial Rounding').flt
    c = environment(monkeypatch, 16, flt)
    allocate(c, 230)
    c.record_original()
    if fault == 'missing-account':
        c.runtime.get_cached_value = lambda *args: None
    else:
        c.currencies['ROUND'] = 'USD'
    untouched = [frappe._dict(account='EXISTING', debit=1, credit=1)]
    before = copy.deepcopy(untouched)
    from zatca_erpgulf.zatca_erpgulf.template_vat_source import DeclaredVatError
    with pytest.raises(DeclaredVatError, match='recorded ledger'):
        advances.append_advance_deduction_gl_entries(c.doc, untouched)
    assert untouched == before


@pytest.mark.parametrize('major', [15, 16])
@pytest.mark.parametrize('party', ['SAR', 'USD'])
def test_repeated_partial_allocations_close_recorded_base_components(monkeypatch, upstream16, major, party):
    flt = framework(major, upstream16, monkeypatch, 'Commercial Rounding').flt
    c = environment(monkeypatch, major, flt, party_currency=party)
    allocate(c, 115)
    first = advances.append_advance_deduction_gl_entries(c.doc, [])
    c.record_posted(c.doc, first)
    next_doc = copy.copy(c.doc)
    next_doc.name = 'NEXT-FINAL'
    next_doc.flags = frappe._dict()
    bind_gl(next_doc, c.methods)
    c.documents[next_doc.name] = next_doc
    second_case = SimpleNamespace(**(vars(c) | {'doc': next_doc}))
    allocate(second_case, 115)
    second = advances.append_advance_deduction_gl_entries(next_doc, [])
    original = []
    for name in ('make_customer_gl_entry', 'make_tax_gl_entries', 'make_item_gl_entries', 'make_precision_loss_gl_entry'):
        c.methods[name](c.advance, original)
    c.methods['process_debit_credit_difference'](original)
    ledger = c.methods['get_payment_ledger_entries'](original + first + second)
    assert sum(Decimal(str(row.amount)) for row in ledger) == 0
    assert sum(Decimal(str(row.amount_in_account_currency)) for row in ledger) == 0
    assert advances.get_advance_available_amount(c.advance) == 0
    movements = {account: sum(Decimal(str(row.debit)) - Decimal(str(row.credit))
        for row in original + first + second if row.account == account).quantize(Decimal('.01'))
        for account in ('AR', 'DEFERRED', 'TAX-ACCOUNT-0', 'ROUND')}
    assert movements == dict.fromkeys(('AR', 'DEFERRED', 'TAX-ACCOUNT-0', 'ROUND'), Decimal('0'))
    assert sum(movements.values()) == 0
    # Prior literals were AR-.01, deferred-.02 and Round+.03. Actual recorded
    # components now close individually; this is still not installed posting.



@pytest.mark.parametrize('major', [15, 16])
@pytest.mark.parametrize('party', ['SAR', 'USD'])
@pytest.mark.parametrize('scenario', ['unpaid', 'pos-cash', 'payment-entry', 'write-off'])
def test_outer_native_calculation_keeps_cash_and_fiscal_advance_distinct(
        monkeypatch, upstream16, major, party, scenario):
    """The outer native chain owns cash/outstanding, not fiscal PrepaidAmount.

    This is native calculation plus actual financial generation, not cash
    reconciliation/posting or confirmation of a real Payment Entry.
    """
    from frappe.model.docstatus import DocStatus
    from zatca_erpgulf.zatca_erpgulf.tests.test_native_financial_calculation import controller_class
    from zatca_erpgulf.zatca_erpgulf.tests.test_nonproduction_isolation import Document
    flt = framework(major, upstream16, monkeypatch, 'Commercial Rounding').flt
    c = environment(monkeypatch, major, flt, party_currency=party)
    # Model the installed custom field as initially empty; the real allocation
    # validator, not a matching supplied header, must populate it.
    c.doc.custom_zatca_prepaid_amount = 0
    allocate(c, 115)
    doc = c.doc
    doc.docstatus, doc.is_pos = DocStatus(1), int(scenario == 'pos-cash')
    doc.advances = ([NativeRecord(reference_type='Payment Entry', reference_name='SEPARATE-CASH',
        allocated_amount=69)] if scenario == 'payment-entry' else [])
    doc.payments = [NativeRecord(amount=92, type='Cash')] if doc.is_pos else []
    doc.total_advance, doc.paid_amount, doc.base_paid_amount = 0, 0, 0
    doc.write_off_amount = 5 if scenario == 'write-off' else 0
    doc.write_off_outstanding_amount_automatically = 0
    doc.redeem_loyalty_points, doc.loyalty_amount = 0, 0
    doc.shipping_rule = None
    maps = {item.item_tax_template: {'TAX-ACCOUNT-0': 15} for item in doc.items}
    cls = controller_class(major, c.runtime, flt, maps)
    controller = cls.__new__(cls)
    controller.doc, controller._items = doc, doc.items
    controller.calculate(ignore_tax_template_validation=True)
    if major == 16:
        doc.item_wise_tax_details = [Document(item_row=row.item.name, tax_row=row.tax.name,
            rate=row.rate, amount=row.amount, taxable_amount=row.taxable_amount)
            for row in doc._item_wise_tax_details]
    expected = {
        'unpaid': {'USD': '230', 'SAR': '718.39'},
        'pos-cash': {'USD': '138', 'SAR': '431.03'},
        'payment-entry': {'USD': '161', 'SAR': '649.39'},
        'write-off': {'USD': '225', 'SAR': '702.77'},
    }
    assert Decimal(str(doc.outstanding_amount)) == Decimal(expected[scenario][party])
    assert doc.total_advance == (69 if scenario == 'payment-entry' else 0)
    assert doc.paid_amount == (92 if scenario == 'pos-cash' else 0)
    assert doc.grand_total == 230 and doc.total_taxes_and_charges == 30
    assert doc.custom_zatca_prepaid_amount == 115
    content = historical_financial_xml.render_current_financial_xml(doc, runtime=c.runtime)
    validate(content, doc, c.records)
    root = etree.fromstring(content)
    assert root.find('cac:LegalMonetaryTotal/cbc:PrepaidAmount', NS).text == '115.00'
    assert root.find('cac:LegalMonetaryTotal/cbc:PayableAmount', NS).text == '115.00'
    doc.save.assert_not_called(); c.advance.save.assert_not_called()


@pytest.mark.parametrize('major', [15, 16])
@pytest.mark.parametrize('template', [False, True])
def test_small_advance_reference_keeps_its_declared_original_rate(monkeypatch, upstream16, major, template):
    """The saved .04/.01 allocation retains its source15%, never derived25%."""
    flt = framework(major, upstream16, monkeypatch, 'Commercial Rounding').flt
    c = environment(monkeypatch, major, flt, template=template)
    rows = allocate(c, .05)
    assert rows[0]['allocated_taxable_amount'] == Decimal('.04')
    assert rows[0]['allocated_tax_amount'] == Decimal('.01')
    assert c.advance.taxes[0].rate == 15
    if template:
        assert all(c.records['Item Tax Template', item.item_tax_template].taxes[0].tax_rate == 15
            for item in c.advance.items)
    content = historical_financial_xml.render_current_financial_xml(c.doc, runtime=c.runtime)
    validate(content, c.doc, c.records)
    root = etree.fromstring(content)
    reference = next(line for line in root.findall('cac:InvoiceLine', NS)
        if line.find('cac:DocumentReference/cbc:DocumentTypeCode', NS) is not None)
    assert reference.find('cac:TaxTotal/cac:TaxSubtotal/cac:TaxCategory/cbc:Percent', NS).text == '15.00'
    reference.find('cac:TaxTotal/cac:TaxSubtotal/cac:TaxCategory/cbc:Percent', NS).text = '25.00'
    reference.find('cac:Item/cac:ClassifiedTaxCategory/cbc:Percent', NS).text = '25.00'
    from zatca_erpgulf.zatca_erpgulf.financial_xml_validation import FinancialXMLValidationError
    with pytest.raises(FinancialXMLValidationError, match='financial_reference_original_groups'):
        validate(etree.tostring(root), c.doc, c.records)
