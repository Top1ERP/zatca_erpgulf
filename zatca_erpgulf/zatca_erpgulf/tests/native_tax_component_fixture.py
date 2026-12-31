"""Configure raw declared components before pinned native tax recomputation.

Roles and account masters are supplied fixture inputs. Native calculation owns
all original/current amounts, inclusive extraction, discount and FX conversion.
No input amount is repaired after calculation, and no field/site is installed.
"""

import copy
import ast
import hashlib
import json
from pathlib import Path
import textwrap
from frappe.utils import cint

from .test_native_financial_calculation import NativeRecord, calculate
from zatca_erpgulf.ksa_compliance.tax_components import ROLE_FIELD


def native_validators(major, runtime):
    root = Path(__file__).resolve().parents[5]/'apps/erpnext/erpnext' if major == 15 else Path(
        '/tmp/zatca-erpnext16-rounding-ade850bbd6a7/erpnext')
    pins = json.loads((Path(__file__).with_name('fixtures')/'native_tax_component_oracle.json').read_text())[str(major)]
    raw = (root/'controllers/accounts_controller.py').read_bytes()
    assert hashlib.sha256(raw).hexdigest() == pins['sha256']
    namespace = dict(frappe=runtime, throw=runtime.throw, _=str, cint=cint)
    for node in ast.parse(raw).body:
        if isinstance(node, ast.FunctionDef) and node.name in pins['functions']:
            source = textwrap.dedent(ast.get_source_segment(raw.decode(), node))
            assert hashlib.sha256(source.encode()).hexdigest() == pins['functions'][node.name]
            exec(compile(source, 'pinned-native-tax-structure/'+node.name, 'exec'), namespace)
    return dict(tax_validator=namespace['validate_taxes_and_charges'],
        inclusive_validator=namespace['validate_inclusive_tax'])


def prepare_components(*, major=16, role='Charge', kind='Actual', value=20, vat_rate=15):
    def prepare(doc, records, runtime, maps):
        prototype = doc.taxes[0]
        adjustment = copy.deepcopy(prototype)
        adjustment.name, adjustment.idx, adjustment.account_head = 'ADJUSTMENT-ROW', 1, 'ADJUSTMENT'
        adjustment.charge_type, adjustment.row_id = kind, ''
        direction = -1 if role == 'Allowance' else 1
        adjustment.rate = 0 if kind == 'Actual' else direction*value
        adjustment.tax_amount = (-1 if doc.is_return else 1)*direction*value if kind == 'Actual' else 0
        adjustment.add_deduct_tax = 'Add'
        setattr(adjustment, ROLE_FIELD, role)
        vat = copy.deepcopy(prototype)
        vat.name, vat.idx, vat.account_head = 'VAT-ROW', 2, 'TAX-ACCOUNT-0'
        vat.charge_type, vat.row_id, vat.rate = 'On Previous Row Total', '1', vat_rate
        vat.add_deduct_tax = 'Add'
        setattr(vat, ROLE_FIELD, 'VAT')
        doc.taxes = [adjustment, vat]
        rate_map = {'ADJUSTMENT': adjustment.rate, 'TAX-ACCOUNT-0': vat_rate}
        maps[None] = rate_map
        for item in doc.items:
            item.item_tax_rate = json.dumps(rate_map)
        records['Account', 'ADJUSTMENT'] = NativeRecord(company=doc.company,
            account_currency='SAR', account_type='Income Account', root_type='Income')
        records['Sales Taxes and Charges Template', doc.taxes_and_charges].taxes = doc.taxes
        return native_validators(major, runtime)
    return prepare


def component_case(major, flt, *, role='Charge', kind='Actual', value=20, vat_rate=15, **options):
    return calculate(major, flt, has_template=False, rates=(vat_rate, vat_rate),
        prepare_source=prepare_components(major=major, role=role, kind=kind, value=value, vat_rate=vat_rate), **options)
