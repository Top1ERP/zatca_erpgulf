"""Exact cent apportionment, independent of framework, VAT roles or posting."""

from decimal import Decimal, ROUND_DOWN, localcontext


CENT = Decimal('0.01')


def apportion_money(total: Decimal, weights: list[Decimal]) -> list[Decimal]:
    """Allocate saved nonnegative money by largest remainders in source order.

    Floors cannot overspend the total; distribute the remaining cents to the
    largest fractional shares, breaking ties by original input order. Rates and
    account/category choices belong to callers. This never repairs the total.
    """
    values = (total, *weights)
    if any(not isinstance(value, Decimal) or not value.is_finite() or value < 0
           or len(value.as_tuple().digits) > 64 or abs(value.as_tuple().exponent) > 64
           for value in values):
        raise ValueError('money_apportionment_input')
    with localcontext() as context:
        context.prec = 160
        if total != total.quantize(CENT):
            raise ValueError('money_apportionment_scale')
        source_total = sum(weights, Decimal(0))
        if not source_total:
            if total:
                raise ValueError('money_apportionment_weights')
            return [Decimal('0.00') for _ in weights]
        shares = [total * weight / source_total for weight in weights]
        result = [share.quantize(CENT, rounding=ROUND_DOWN) for share in shares]
        cents = int((total - sum(result, Decimal(0))) * 100)
        order = sorted(range(len(weights)), key=lambda index: (-(shares[index] - result[index]), index))
        for index in order[:cents]:
            result[index] += CENT
        return result
