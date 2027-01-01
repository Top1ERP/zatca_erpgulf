"""Read an exclusive native unit-price presentation without recalculating tax.

Final item money and the native distributed discount remain authoritative.
This module reads no masters, FX, pricing rules or framework metadata and never
modifies source values. Callers must qualify the complete component/discount
scope first; included prices need their separate extraction contract.
"""

from dataclasses import dataclass
from decimal import Decimal, ROUND_HALF_UP


class ComponentPriceError(ValueError):
    """Static source diagnostic; never include private pricing payloads."""

    def __init__(self, code):
        self.code = code
        super().__init__(code)


@dataclass(frozen=True, repr=False)
class ComponentPrice:
    net: Decimal
    gross: Decimal


def prepare_component_price(item, *, net, qty, sign, number, money):
    """Use the final native net rate, with its source amount/share proof.

    Gross source precedence matches existing POS presentation. These are unit
    prices in DOC currency, not COMPANY money or percentages. Native margins
    may make rate_with_margin the active source ahead of price_list_rate.
    """
    original = money(item.get('amount'))*sign
    distributed = money(item.get('distributed_discount_amount') or 0)*sign
    original_rate = number(item.get('rate'))
    price = number(item.get('net_rate'))
    if (original_rate < 0 or price < 0 or original < 0 or distributed < 0 or original-distributed != net
            or (original_rate*qty).quantize(Decimal('.01'), rounding=ROUND_HALF_UP) != original
            or price != price.quantize(Decimal('.000000000001'))
            or (price*qty).quantize(Decimal('.01'), rounding=ROUND_HALF_UP) != net):
        raise ComponentPriceError('financial_tax_component_price_source')
    gross = Decimal(0)
    for field in ('rate_with_margin', 'price_list_rate', 'rate'):
        raw = item.get(field)
        if raw in (None, ''):
            continue
        candidate = number(raw)
        if candidate < 0:
            raise ComponentPriceError('financial_tax_component_gross_price_source')
        if candidate:
            gross = candidate
            break
    if (gross < original_rate or gross < price
            or gross != gross.quantize(Decimal('.000000000001'))):
        raise ComponentPriceError('financial_tax_component_gross_price_source')
    return ComponentPrice(price, gross)
