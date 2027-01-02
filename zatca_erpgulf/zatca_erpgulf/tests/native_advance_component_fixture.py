"""Distinct raw final/advance inputs before unchanged pinned tax/GL bodies."""

import json
from . import test_advance_financial_pipeline as pipeline
from .native_tax_component_fixture import prepare_components


def component_environment(monkeypatch, major, flt, *, role='Charge', kind='Actual', value=20,
        vat_rate=15, currency='SAR', rate='1', party='SAR', zero_goods=False, principal_account=None,
        component_target='advance', has_template=True):
    assert component_target in ('advance', 'final', 'both')
    calls = []
    original = pipeline.calculate
    fee = prepare_components(major=major, role=role, kind=kind, value=value,
        vat_rate=vat_rate, classification=True)
    def calculate(*args, **kwargs):
        index = len(calls)
        calls.append(index)
        assert index in (0, 1)
        def prepare(doc, records, runtime, maps):
            if index == 0:
                # The ordinary final is large enough for a complete advance.
                for item in doc.items: item.rate = item.price_list_rate = 200
            if component_target != 'both' and index != (0 if component_target == 'final' else 1):
                return {}
            bindings = fee(doc, records, runtime, maps)
            if principal_account is not None:
                original_account = doc.taxes[0].account_head
                doc.taxes[0].account_head = principal_account
                for item in doc.items:
                    rates = json.loads(item.item_tax_rate)
                    rates[principal_account] = rates.pop(original_account)
                    item.item_tax_rate = json.dumps(rates)
                    maps[item.item_tax_template] = rates
                    for tax in records['Item Tax Template', item.item_tax_template].taxes:
                        if tax.tax_type == original_account: tax.tax_type = principal_account
            if zero_goods: doc.discount_amount = 200
            return bindings
        kwargs['prepare_source'] = prepare
        if index == 1 and zero_goods: kwargs['discount'] = 'net'
        return original(*args, **kwargs)
    with monkeypatch.context() as patch:
        patch.setattr(pipeline, 'calculate', calculate)
        c = pipeline.environment(monkeypatch, major, flt, currency=currency, rate=rate,
            party_currency=party, template=has_template)
    assert calls == [0, 1]
    c.currencies['ADJUSTMENT'] = 'SAR'
    return c
