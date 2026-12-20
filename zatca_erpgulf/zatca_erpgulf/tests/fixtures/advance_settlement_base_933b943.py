def plan_recorded_receivable_transfer(pool, consumed, *, gross, company_currency,
                                      transaction_currency, direction=1):
    """Apportion one attributed resource; establish neither funding nor pairing."""
    with localcontext() as context:
        context.prec = 160
        if (type(direction) is not int or direction not in (-1, 1)
                or type(gross) is not Decimal or not gross.is_finite() or gross < 0
                or len(gross.as_tuple().digits) > 64 or abs(gross.as_tuple().exponent) > 64
                or gross != gross.quantize(CENT)):
            raise AdvanceLedgerBudgetError('advance_cash_target')
        pool, consumed = tuple(pool), tuple(consumed)
        remaining = remaining_settlement_vectors(pool, consumed, company_currency=company_currency,
            transaction_currency=transaction_currency, direction=direction)
        sign = -direction
        target = min(gross, sum((row.transaction * sign for row in remaining), ZERO))
        output = _apportion_recorded_rows(remaining, target, sign, company_currency)
        remaining_settlement_vectors(pool, (*consumed, *output), company_currency=company_currency,
            transaction_currency=transaction_currency, direction=direction)
        return output

def plan_settlement_resources(pools, consumed, *, gross, company_currency,
                               transaction_currency, direction=1):
    """Share one settlement target across cash and non-cash resources first.

    A fiscal amount is not proof of cash. Known write-off can settle receivables
    but must never become refundable cash. Largest remainders preserve the total
    target across kinds; each kind then retains its own recorded currency/dimension
    vectors. The caller must independently prove all resources and prior pairs.
    """
    with localcontext() as context:
        context.prec = 160
        if (type(direction) is not int or direction not in (-1, 1)
                or type(gross) is not Decimal or not gross.is_finite() or gross < 0
                or len(gross.as_tuple().digits) > 64 or abs(gross.as_tuple().exponent) > 64
                or gross != gross.quantize(CENT)):
            raise AdvanceLedgerBudgetError('advance_cash_target')
        original, used = _settlement_parts(pools), _settlement_parts(consumed)
        remaining = {kind: remaining_settlement_vectors(original.get(kind, ()), used.get(kind, ()),
            company_currency=company_currency, transaction_currency=transaction_currency, direction=direction)
            for kind in SETTLEMENT_KINDS}
        weights = [sum((-direction*row.transaction for row in remaining[kind]), ZERO)
            for kind in SETTLEMENT_KINDS]
        target = min(gross, sum(weights, ZERO))
        shares = apportion_money(target, weights) if target else [ZERO]*len(weights)
        result = []
        for kind, share in zip(SETTLEMENT_KINDS, shares):
            rows = plan_recorded_receivable_transfer(original.get(kind, ()), used.get(kind, ()),
                gross=share, company_currency=company_currency, transaction_currency=transaction_currency,
                direction=direction)
            if rows: result.append(SettlementPart(kind, rows))
        return tuple(result)
