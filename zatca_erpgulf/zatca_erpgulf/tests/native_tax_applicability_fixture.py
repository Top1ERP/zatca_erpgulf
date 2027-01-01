"""Pinned native16 applicability map, tax computation and physical projection.

Registration, ORM naming/insertion, masters and metadata are explicit services.
The original map body and actual Frappe argument validator execute; no registered
HTTP endpoint, initialized site, actual database or authority call is involved.
"""

import ast
import copy
import hashlib
import json
from pathlib import Path
import textwrap

import frappe
from frappe.utils.typing_validations import validate_argument_types

from .test_native_financial_calculation import NativeRecord, calculate
from zatca_erpgulf.zatca_erpgulf.native_callables import NativeServices


ROOT = Path('/tmp/zatca-erpnext16-rounding-ade850bbd6a7/erpnext')
ORACLE = Path(__file__).with_name('fixtures')/'native_tax_applicability_oracle.json'


def bodies(relative):
    record = json.loads(ORACLE.read_text())['files'][relative]
    raw = (ROOT/relative).read_bytes()
    assert hashlib.sha256(raw).hexdigest() == record['sha256']
    result = []
    for node in ast.parse(raw).body:
        if isinstance(node, ast.FunctionDef) and node.name in record['closures']:
            start = min([node.lineno]+[part.lineno for part in node.decorator_list])
            source = textwrap.dedent('\n'.join(raw.decode().splitlines()[start-1:node.end_lineno]))
            assert hashlib.sha256(source.encode()).hexdigest() == record['closures'][node.name]
            result.append(node)
        elif isinstance(node, ast.Assign):
            for name in record.get('constants', {}):
                if any(isinstance(part, ast.Name) and part.id == name for part in node.targets):
                    source = ast.get_source_segment(raw.decode(), node)
                    assert hashlib.sha256(source.encode()).hexdigest() == record['constants'][name]
                    result.append(node)
    return result


def native_map(records):
    def cached_value(dt, name, field):
        assert dt == 'Account' and field == 'company'
        return records[dt, name].company
    # Native registration is not exercised. Its actual argument validator is
    # retained and always active, independently of request/test-local state.
    runtime = NativeServices(frappe, get_cached_doc=lambda dt, name: records[dt, name],
        get_cached_value=cached_value,
        whitelist=lambda: lambda function: validate_argument_types(function))
    namespace = dict(__name__='pinned_native_tax_map', frappe=runtime,
        Document=NativeRecord, parse_json=frappe.parse_json, json=json)
    exec(compile(ast.Module(body=bodies('stock/get_item_details.py'), type_ignores=[]),
        'stock/get_item_details.py/applicability', 'exec'), namespace)
    return namespace['get_item_tax_map'], namespace['NOT_APPLICABLE_TAX']


def project_details(doc, *, docstatus=0):
    """Run the original physical-name projection with owned ORM services."""
    doc.docstatus, doc.update_item_wise_tax_details = docstatus, True
    doc.item_wise_tax_details, submitted = [], []
    def append(table, values):
        assert table == 'item_wise_tax_details'
        row = NativeRecord(**values)
        row.set_new_name = lambda: setattr(row, 'name', 'NATIVE-DETAIL-'+str(len(doc.item_wise_tax_details)+1))
        doc.item_wise_tax_details.append(row)
        return row
    doc.append = append
    def bulk_insert(dt, rows):
        assert dt == 'Item Wise Tax Detail'
        submitted.extend(rows)
    namespace = dict(__name__='pinned_native_tax_detail_projection', bulk_insert=bulk_insert)
    exec(compile(ast.Module(body=bodies('controllers/taxes_and_totals.py'), type_ignores=[]),
        'controllers/taxes_and_totals.py/physical-projection', 'exec'), namespace)
    namespace['process_item_wise_tax_details'](doc)
    assert doc.update_item_wise_tax_details is False
    assert submitted == doc.item_wise_tax_details
    return tuple(submitted)


def applicability_case(flt, *, currency='SAR', family='sales', rates=(15, 15),
        discount='none', inclusive=False, returned=False, quantity=1, inactive=True,
        other_rate=None, invoice_rate=0, unused=False, row_round=False):
    """Configure raw source roles before the real tax/discount recomputation."""
    def prepare(doc, records, runtime, unused_maps):
        def throwing(message, *args, exc=None, **options):
            raise exc if isinstance(exc, Exception) else ValueError(message)
        runtime.throw = throwing
        prototype = doc.taxes[0]
        doc.taxes = []
        for index in range(3 if unused else 2):
            account = 'NATIVE-VAT-'+str(index)
            row = copy.deepcopy(prototype)
            row.name, row.idx, row.account_head, row.rate = 'NATIVE-TAX-'+str(index), index+1, account, invoice_rate
            row.set_by_item_tax_template = 0
            doc.taxes.append(row)
            records['Account', account] = NativeRecord(name=account, company=doc.company,
                account_type='Tax', root_type='Liability', account_currency='SAR')
        for index, item in enumerate(doc.items):
            template = records['Item Tax Template', item.item_tax_template]
            template.company, template.doctype = doc.company, 'Item Tax Template'
            template.custom_zatca_vat_account = doc.taxes[index].account_head
            template.taxes = [NativeRecord(tax_type=row.account_head,
                tax_rate=rates[index] if position == index else (
                    other_rate if other_rate is not None else rates[position % len(rates)]),
                not_applicable=int(position != index and (inactive or position == 2)))
                for position, row in enumerate(doc.taxes)]
        records['Sales Taxes and Charges Template', doc.taxes_and_charges].taxes = doc.taxes
        reader, sentinel = native_map(records)
        assert sentinel == 'N/A'
        return dict(tax_map_reader=reader, not_applicable=sentinel)
    doc, records, runtime = calculate(16, flt, currency=currency, family=family, rates=rates,
        discount=discount, inclusive=inclusive, returned=returned, quantity=quantity,
        row_round=row_round, prepare_source=prepare)
    project_details(doc)
    return doc, records, runtime
