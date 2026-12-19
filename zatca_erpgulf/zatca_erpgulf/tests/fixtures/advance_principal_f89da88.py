def _principal(rows, source, income, taxes, rounding, dimensions, *, credit=False):
    """Select issuance principal; cash/stock/write-off movements must net to0.

    The ordinary positive receivable is issuance principal. Its opposite cash
    settlement side is excluded with the corresponding bank/cash/write-off rows.
    A direct advance credit note has the opposite principal direction. No entire
    paid receivable balance is mistaken for the original invoice's principal.
    """
    selected, other = [], []
    for row in rows:
        role = _role(row, source, income, taxes, rounding)
        amount = _money(row.get('debit')) - _money(row.get('credit'))
        if role == 'receivable' and amount * (-1 if credit else 1) <= 0:
            role = None
        (selected if role else other).append(_movement(row, role or 'rounding', dimensions))
    if any(sum((getattr(row, field) for row in other), ZERO) != 0 for field in ('base', 'transaction')):
        raise AdvanceLedgerBudgetError('advance_recorded_principal_ambiguous')
    return tuple(selected)
