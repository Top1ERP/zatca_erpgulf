"""Read a source-owned unit-price presentation without repairing tax or nets.

Final item money and the independently proved original price budget own money.
This module reads no masters, FX, pricing rules or framework metadata and never
modifies source values. Included prices use the bound native price basis;
stored share metadata never replaces or discounts a final item net again.
"""

from dataclasses import dataclass
from decimal import Decimal, ROUND_HALF_UP
from .component_discount_source import native_money_images


class ComponentPriceError(ValueError):
    """Static source diagnostic; never include private pricing payloads."""

    def __init__(self, code):
        self.code = code
        super().__init__(code)


@dataclass(frozen=True, repr=False)
class ComponentPrice:
    net: Decimal
    gross: Decimal


def prepare_component_price(item, *, net, qty, sign, number, money, original=None):
    """Present final net with its source-owned original price budget.

    Gross source precedence matches existing POS presentation. These are unit
    prices in DOC currency, not COMPANY money or percentages. Native margins
    may make rate_with_margin the active source ahead of price_list_rate.
    Exclusive prices retain the qualified native net rate. Included prices
    use final net/quantity and normalize only the original unit discount.
    """
    amount = money(item.get('amount'))*sign
    distributed = (original.net_reduction if original is not None
        else money(item.get('distributed_discount_amount') or 0)*sign)
    original_rate = number(item.get('rate'))
    price = number(item.get('net_rate'))
    included = original is not None and original.basis.included
    if (original_rate < 0 or price < 0 or amount < 0 or distributed < 0
            or price != price.quantize(Decimal('.000000000001'))):
        raise ComponentPriceError('financial_tax_component_price_source')
    if original is not None and (original.amount != amount or original.raw_rate != original_rate
            or original.net_after != net or original.qty != qty):
        raise ComponentPriceError('financial_tax_component_price_source')
    if included:
        if (amount not in native_money_images(original_rate*qty)
                or net not in native_money_images(price*qty)):
            raise ComponentPriceError('financial_tax_component_price_source')
        # Preserve final recorded net money. Only the original inclusive unit
        # discount is normalized; never divide a final net by VAT again.
        price = (net/qty).quantize(Decimal('.000000000001'), rounding=ROUND_HALF_UP)
    elif (amount-distributed != net
            or (original_rate*qty).quantize(Decimal('.01'), rounding=ROUND_HALF_UP) != amount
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
    if (gross < original_rate
            or gross != gross.quantize(Decimal('.000000000001'))):
        raise ComponentPriceError('financial_tax_component_gross_price_source')
    if included:
        gross = (original.net_before/qty+(gross-original_rate)/original.basis.factor).quantize(
            Decimal('.000000000001'), rounding=ROUND_HALF_UP)
    if gross < price:
        raise ComponentPriceError('financial_tax_component_gross_price_source')
    return ComponentPrice(price, gross)
