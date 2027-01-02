"""Exact monetary apportionment, independent of framework, VAT roles or posting."""

from decimal import Decimal, ROUND_DOWN, localcontext
from fractions import Fraction


CENT = Decimal('0.01')


def round_cent_shares(shares: list[Fraction]) -> list[int]:
    """Round exact nonnegative cent shares once, without rescaling their weights.

    Whole recorded shares stay exact. Allocate the total's half-up rounding cent
    by largest fractional remainder, with input order breaking ties. This differs
    from proportional apportionment of a separately prescribed money target.
    """
    if any(type(value) is not Fraction or value < 0 for value in shares):
        raise ValueError('money_cent_shares')
    total = sum(shares, Fraction(0))
    target = (2*total.numerator+total.denominator)//(2*total.denominator)
    result = [value.numerator//value.denominator for value in shares]
    order = sorted(range(len(shares)), key=lambda index: (-(shares[index]-result[index]), index))
    for index in order[:target-sum(result)]: result[index] += 1
    return result


def apportion_money(total: Decimal, weights: list[Decimal], *, quantum: Decimal = CENT) -> list[Decimal]:
    """Allocate saved nonnegative money by largest remainders in source order.

    Floors cannot overspend the total; distribute the remaining native units to the
    largest fractional shares, breaking ties by original input order. Rates and
    account/category choices belong to callers. Default units remain cents;
    an explicit field quantum must be a power of ten from one through1e-9.
    This never repairs the total.
    """
    if (type(quantum) is not Decimal or not quantum.is_finite() or quantum <= 0 or
            quantum.as_tuple().digits != (1,) or not -9 <= quantum.as_tuple().exponent <= 0):
        raise ValueError('money_apportionment_quantum')
    values = (total, *weights)
    if any(not isinstance(value, Decimal) or not value.is_finite() or value < 0
           or len(value.as_tuple().digits) > 64 or abs(value.as_tuple().exponent) > 64
           for value in values):
        raise ValueError('money_apportionment_input')
    with localcontext() as context:
        context.prec = 160
        if total != total.quantize(quantum):
            raise ValueError('money_apportionment_scale')
        source_total = sum(weights, Decimal(0))
        if not source_total:
            if total:
                raise ValueError('money_apportionment_weights')
            return [Decimal(0).quantize(quantum) for _ in weights]
        shares = [total * weight / source_total for weight in weights]
        result = [share.quantize(quantum, rounding=ROUND_DOWN) for share in shares]
        remaining_units = int((total - sum(result, Decimal(0))) / quantum)
        order = sorted(range(len(weights)), key=lambda index: (-(shares[index] - result[index]), index))
        for index in order[:remaining_units]:
            result[index] += quantum
        return result


def apportion_rows(totals: list[Decimal], targets: list[Decimal], *, quantum: Decimal = CENT) -> list[list[Decimal]]:
    """Conserve row budgets and prescribed column budgets in native units.

    Each row consumes only remaining column capacity. Equal column targets stay
    balanced across many small rows instead of sending every tie to column one.
    Row order and target order break ties; this never changes either margin.
    """
    # Reuse the scalar allocator's amount/quantum admission before arithmetic.
    apportion_money(Decimal(0), [*totals, *targets], quantum=quantum)
    with localcontext() as context:
        context.prec = 160
        if (any(value != value.quantize(quantum) for value in (*totals, *targets)) or
                sum(totals, Decimal(0)) != sum(targets, Decimal(0))):
            raise ValueError('money_apportionment_margins')
        remaining, result = list(targets), []
        for total in totals:
            shares = apportion_money(total, remaining, quantum=quantum)
            remaining = [capacity-share for capacity, share in zip(remaining, shares)]
            if any(value < 0 for value in remaining):
                raise ValueError('money_apportionment_capacity')
            result.append(shares)
        if any(remaining):
            raise ValueError('money_apportionment_capacity')
        return result


def apportion_signed_money(total: Decimal, weights: list[Decimal]) -> list[Decimal]:
    """Share a bounded positive net principal over signed saved cent budgets.

    Negative weights are explicit principal offsets, not VAT or new funds.
    Exact rational floors and largest remainders conserve the net target;
    source order resolves ties. Every share keeps its source sign/capacity.
    This does not classify, authenticate or authorize the supplied components.
    Existing positive apportionment remains the unchanged compatibility path.
    """
    values = (total, *weights)
    if any(type(value) is not Decimal or not value.is_finite()
            or len(value.as_tuple().digits) > 64 or abs(value.as_tuple().exponent) > 64 for value in values):
        raise ValueError('signed_money_input')
    with localcontext() as context:
        context.prec = 160
        if total < 0 or any(value != value.quantize(CENT) for value in values):
            raise ValueError('signed_money_scale')
        available = sum(weights, Decimal(0))
        if available <= 0:
            if not total and not any(weights):
                return [Decimal('0.00') for _ in weights]
            raise ValueError('signed_money_weights')
        if total > available:
            raise ValueError('signed_money_capacity')
        if all(value >= 0 for value in weights):
            return apportion_money(total, weights)
        units, source = int(total/CENT), [int(value/CENT) for value in weights]
        denominator = sum(source)
        shares = [Fraction(units*value, denominator) for value in source]
        floors = [value.numerator//value.denominator for value in shares]
        remaining = units-sum(floors)
        order = sorted(range(len(source)), key=lambda index: (-(shares[index]-floors[index]), index))
        for index in order[:remaining]: floors[index] += 1
        result = [Decimal(value)*CENT for value in floors]
        if (sum(result, Decimal(0)) != total or any(value*weight < 0 or abs(value) > abs(weight)
                for value, weight in zip(result, weights))):
            raise ValueError('signed_money_capacity')
        return result
