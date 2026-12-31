"""Bind already calculated native money to owned canonical runtime services.

This copies fixture source/masters, not a financial amount calculator or an ORM
save. No source identity, posting clock, permission or transport is replaced.
"""

from .test_canonical_runtime_mariadb import native_record
from .test_native_financial_calculation import NativeRecord


HEADER = ('currency', 'conversion_rate', 'net_total', 'base_net_total', 'total', 'base_total',
    'grand_total', 'base_grand_total', 'total_taxes_and_charges', 'base_total_taxes_and_charges',
    'discount_amount', 'base_discount_amount', 'additional_discount_percentage', 'apply_discount_on',
    'rounded_total', 'base_rounded_total', 'rounding_adjustment', 'base_rounding_adjustment',
    'disable_rounded_total', 'taxes_and_charges', 'custom_zatca_tax_category',
    'custom_exemption_reason_code', 'is_return', 'is_debit_note', 'is_cash_or_non_trade_discount')


def bind_financial(c, monkeypatch, computed, records):
    for field in HEADER:
        if field in vars(computed):
            setattr(c.source, field, computed.get(field))
    for field, dt in (('items', c.source.doctype+' Item'), ('taxes', 'Sales Taxes and Charges'),
                      ('item_wise_tax_details', 'Item Wise Tax Detail')):
        rows = computed.get(field)
        if rows is None:
            setattr(c.source, field, None)
            continue
        if field == 'item_wise_tax_details':
            # The physical child owns these fields; transient item/tax Python
            # object pointers are not a persisted source or a substitute ID.
            rows = [NativeRecord(**{key: row.get(key) for key in (
                'name', 'item_row', 'tax_row', 'rate', 'amount', 'taxable_amount')}) for row in rows]
        setattr(c.source, field, [native_record(row, dt, parent=c.source, parentfield=field) for row in rows])
    c.source.outstanding_amount = c.source.grand_total
    masters = {}
    for (dt, name), record in records.items():
        if dt == 'Company':
            continue
        record = native_record(record, dt, name=name)
        if dt in ('Account', 'Item Tax Template'):
            record.company = c.company.name
        if record.get('taxes'):
            child = 'Item Tax Template Detail' if dt == 'Item Tax Template' else 'Sales Taxes and Charges'
            record.taxes = [native_record(row, child, parent=record, parentfield='taxes') for row in record.taxes]
        masters[dt, name] = record
    original = c.runtime.get_doc
    def read(dt, name=None, **options):
        if isinstance(dt, str) and isinstance(name, str) and (dt, name) in masters:
            return masters[dt, name]
        return original(dt, name, **options)
    monkeypatch.setattr(c.runtime, 'get_doc', read)
    return c
