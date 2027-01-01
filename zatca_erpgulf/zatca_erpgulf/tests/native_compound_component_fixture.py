"""Raw compound charge inputs before the pinned native monetary calculation."""

import copy
import json

from .native_component_allocation_fixture import prepare_allocated_components
from .test_native_financial_calculation import NativeRecord, calculate
from zatca_erpgulf.ksa_compliance.tax_components import ROLE_FIELD


def prepare_compound_components(*, major, kind='On Previous Row Amount', base_kind='On Net Total',
        role='Charge', split_accounts=True, compound_rate=50, configure=None, rates=(5, 15)):
    raw = prepare_allocated_components(major=major, kind=base_kind,
        value={'Actual': 20, 'On Net Total': 2, 'On Item Quantity': 3}[base_kind],
        split_accounts=split_accounts, rates=rates)
    def prepare(doc, records, runtime, maps):
        binding = raw(doc, records, runtime, maps)
        first, *vats = doc.taxes
        second = copy.deepcopy(first)
        second.name, second.idx, second.account_head = 'COMPOUND-ROW', 2, 'COMPOUND'
        second.charge_type, second.row_id = kind, '1'
        second.rate, second.tax_amount = compound_rate*(-1 if role == 'Allowance' else 1), 0
        second.description = 'Compound freight' if role == 'Charge' else 'Compound rebate'
        setattr(second, ROLE_FIELD, role)
        for index, row in enumerate(vats, 3):
            row.idx, row.row_id = index, '2'
        doc.taxes = [first, second, *vats]
        records['Sales Taxes and Charges Template', doc.taxes_and_charges].taxes = doc.taxes
        records['Account', 'COMPOUND'] = NativeRecord(company=doc.company,
            account_currency='SAR', account_type='Income Account', root_type='Income')
        for item in doc.items:
            rate_map = json.loads(item.item_tax_rate)
            rate_map['COMPOUND'] = second.rate
            item.item_tax_rate = json.dumps(rate_map)
            if item.item_tax_template:
                maps[item.item_tax_template] = rate_map
                records['Item Tax Template', item.item_tax_template].taxes.append(
                    NativeRecord(tax_type='COMPOUND', tax_rate=second.rate))
        if configure is not None:
            configure(doc, records, runtime, maps)
        return binding
    return prepare


def compound_case(major, flt, *, kind='On Previous Row Amount', base_kind='On Net Total',
        role='Charge', split_accounts=True, compound_rate=50, configure=None, **options):
    return calculate(major, flt, prepare_source=prepare_compound_components(major=major, kind=kind,
        base_kind=base_kind, role=role, split_accounts=split_accounts, compound_rate=compound_rate,
        configure=configure, rates=options.get('rates', (5, 15))), **options)
