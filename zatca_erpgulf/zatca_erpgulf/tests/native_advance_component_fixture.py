"""Distinct raw final/advance inputs before unchanged pinned tax/GL bodies."""

from . import test_advance_financial_pipeline as pipeline
from .native_tax_component_fixture import prepare_components


def component_environment(monkeypatch, major, flt, *, role='Charge', kind='Actual', value=20,
        vat_rate=15, currency='SAR', rate='1', party='SAR', zero_goods=False):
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
                return {}
            bindings = fee(doc, records, runtime, maps)
            if zero_goods: doc.discount_amount = 200
            return bindings
        kwargs['prepare_source'] = prepare
        if index == 1 and zero_goods: kwargs['discount'] = 'net'
        return original(*args, **kwargs)
    with monkeypatch.context() as patch:
        patch.setattr(pipeline, 'calculate', calculate)
        c = pipeline.environment(monkeypatch, major, flt, currency=currency, rate=rate,
            party_currency=party, template=True)
    assert calls == [0, 1]
    c.currencies['ADJUSTMENT'] = 'SAR'
    return c
