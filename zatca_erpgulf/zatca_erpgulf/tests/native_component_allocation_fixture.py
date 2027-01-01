"""Raw mixed-rate source before full pinned native15/16 recomputation."""

import copy
import json

from .native_tax_component_fixture import prepare_components
from .test_native_financial_calculation import calculate, NativeRecord
from zatca_erpgulf.ksa_compliance.component_allocation import ALLOCATION_FIELD, BY_ITEM_VAT


def prepare_allocated_components(*, major, role='Charge', kind='Actual', value=20,
        rates=(5, 15), split_accounts=False, allocation=True, fee_rates=None):
    base = prepare_components(major=major, role=role, kind=kind, value=value, classification=True)
    def prepare(doc, records, runtime, maps):
        bindings = base(doc, records, runtime, maps)
        fee, original_vat = doc.taxes
        if allocation:
            setattr(fee, ALLOCATION_FIELD, BY_ITEM_VAT)
        vat_accounts = ['TAX-ACCOUNT-0', 'TAX-ACCOUNT-1'] if split_accounts else ['TAX-ACCOUNT-0']
        vats = [original_vat]
        if split_accounts:
            vats.append(copy.deepcopy(original_vat))
        templated = bool(doc.items[0].item_tax_template)
        for index, (account, vat) in enumerate(zip(vat_accounts, vats), 2):
            vat.name, vat.idx, vat.account_head = 'VAT-ROW-'+str(index), index, account
            vat.rate = 0 if templated or index > 2 else rates[0]
            records['Account', account] = NativeRecord(company=doc.company,
                account_currency='SAR', account_type='Tax', root_type='Liability')
        doc.taxes = [fee, *vats]
        records['Sales Taxes and Charges Template', doc.taxes_and_charges].taxes = doc.taxes
        for index, (item, rate) in enumerate(zip(doc.items, rates)):
            account = vat_accounts[index if templated and split_accounts else 0]
            item_rate = (0 if kind == 'Actual' else (-value if role == 'Allowance' else value)) if fee_rates is None else fee_rates[index]
            rate_map = {'ADJUSTMENT': item_rate, **dict.fromkeys(vat_accounts, 0)}
            rate_map[account] = rate
            item.item_tax_rate = json.dumps(rate_map)
            item.custom_zatca_vat_account = account
            item.custom_zatca_tax_category = 'Standard' if rate else 'Zero Rated'
            item.custom_exemption_reason_code = None if rate else 'VATEX-SA-32'
            if item.item_tax_template:
                maps[item.item_tax_template] = rate_map
                template = records['Item Tax Template', item.item_tax_template]
                template.custom_zatca_vat_account = account
                template.custom_zatca_tax_category = item.custom_zatca_tax_category
                template.custom_exemption_reason_code = item.custom_exemption_reason_code
                template.taxes = [NativeRecord(tax_type=key, tax_rate=amount) for key, amount in rate_map.items()]
        return bindings
    return prepare


def allocated_case(major, flt, *, rates=(5, 15), split_accounts=False, allocation=True,
        role='Charge', kind='Actual', value=20, fee_rates=None, **options):
    return calculate(major, flt, rates=rates, prepare_source=prepare_allocated_components(
        major=major, role=role, kind=kind, value=value, rates=rates,
        split_accounts=split_accounts, allocation=allocation, fee_rates=fee_rates), **options)
