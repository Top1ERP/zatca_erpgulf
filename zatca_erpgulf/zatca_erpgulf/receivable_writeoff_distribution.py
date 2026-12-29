"""Conserve transaction units through native four-field GL distribution.

Native Company/account amounts and allocation settings remain authoritative.
Only transaction shares are derived from those actual native slices and their
recorded source total. There is no invoice/tax read, current rate or new GL leg.
"""

from decimal import Decimal, localcontext

from zatca_erpgulf.ksa_compliance.advance_ledger_budget import AdvanceLedgerBudgetError
from zatca_erpgulf.ksa_compliance.money_apportionment import apportion_money
from .receivable_writeoff_vectors import PAIRS, number


MONEY = tuple(field for pair in PAIRS for field in pair)


def quantum(precision):
    if type(precision) is not int or not 0 <= precision <= 9:
        raise AdvanceLedgerBudgetError('receivable_writeoff_distribution_precision')
    return Decimal(1).scaleb(-precision)


def vector(row):
    values = []
    for debit, credit in PAIRS:
        left, right = number(row.get(debit)), number(row.get(credit))
        if left < 0 or right < 0 or (left and right):
            raise AdvanceLedgerBudgetError('receivable_writeoff_distribution_sides')
        values.append(left-right)
    return tuple(values)


def represent(value, unit):
    if value != value.quantize(unit):
        raise AdvanceLedgerBudgetError('receivable_writeoff_distribution_scale')
    return value


def _shares(total, weights, unit):
    try:
        return apportion_money(total, weights, quantum=unit)
    except ValueError:
        raise AdvanceLedgerBudgetError('receivable_writeoff_distribution_shares') from None


def _set_transaction(row, amount):
    row.update(debit_in_transaction_currency=float(max(amount, 0)),
        credit_in_transaction_currency=float(max(-amount, 0)))


def distribute(sources, slices, *, company_currency, precision):
    """Complete every source's proof before mutating any returned native row."""
    with localcontext() as context:
        context.prec = 160
        unit, changed = quantum(precision), []
        if len(sources) != len(slices):
            raise AdvanceLedgerBudgetError('receivable_writeoff_distribution_sources')
        for source, children in zip(sources, slices):
            base, account, transaction = vector(source)
            if not children or not base:
                raise AdvanceLedgerBudgetError('receivable_writeoff_distribution_sources')
            sign = 1 if base > 0 else -1
            native = [vector(row)[:2] for row in children]
            if (any(b*sign < 0 or q*sign < 0 for b, q in native) or
                    sum((b for b, q in native), Decimal(0)) != base or
                    sum((q for b, q in native), Decimal(0)) != account or
                    account*sign < 0 or transaction*sign < 0):
                raise AdvanceLedgerBudgetError('receivable_writeoff_distribution_native_amount')
            for value in (base, account, transaction, *(value for pair in native for value in pair)):
                represent(value, unit)
            if source.get('transaction_currency') == company_currency:
                if number(source.get('transaction_exchange_rate')) != 1 or transaction != base:
                    raise AdvanceLedgerBudgetError('receivable_writeoff_distribution_unit')
                shares = [b for b, q in native]
            elif source.get('transaction_currency') == source.get('account_currency'):
                if transaction != account:
                    raise AdvanceLedgerBudgetError('receivable_writeoff_distribution_unit')
                shares = [q for b, q in native]
            else:
                shares = [value*sign for value in _shares(transaction*sign,
                    [b*sign for b, q in native], unit)]
            if sum(shares, Decimal(0)) != transaction:
                raise AdvanceLedgerBudgetError('receivable_writeoff_distribution_transaction')
            changed.extend(zip(children, shares))
        for row, value in changed:
            _set_transaction(row, value)


def offsets(sources, additions, *, company_currency, precision):
    """Bind native Company offset legs to their actual one-counterleg source.

    Each axis receives opposite transaction entries. Credit-source shares use
    native base weights; the single native debit counterleg supplies their exact
    opposite per axis. This conserves both each source and each offset account.
    Native nonrepresentable Company/account slices are held, never repaired.
    """
    if not any(additions):
        return
    with localcontext() as context:
        context.prec = 160
        unit = quantum(precision)
        counts = {len(rows) for rows in additions}
        vectors = [vector(row) for row in sources]
        counters = [index for index, (b, q, t) in enumerate(vectors) if b > 0]
        if (len(sources) != len(additions) or len(counts) != 1 or 0 in counts or
                len(counters) != 1 or any(b >= 0 for index, (b, q, t) in enumerate(vectors) if index not in counters) or
                sum((b for b, q, t in vectors), Decimal(0)) or sum((t for b, q, t in vectors), Decimal(0))):
            raise AdvanceLedgerBudgetError('receivable_writeoff_offset_sources')
        axes, counter = next(iter(counts)), counters[0]
        changed, axis_totals = [], [Decimal(0)]*axes
        for index, (source, rows, (base, account, transaction)) in enumerate(zip(sources, additions, vectors)):
            weights = []
            for axis, row in enumerate(rows):
                b, q, ignored = vector({**row, 'debit_in_transaction_currency': 0, 'credit_in_transaction_currency': 0})
                reference = additions[counter][axis]
                if (row.get('account_currency') != company_currency or b != q or b*base >= 0 or
                        any(row.get(field) != reference.get(field) for field in ('account', 'account_currency', 'remarks')) or
                        any(row.get(field) for field in ('party_type', 'party', 'against_voucher_type', 'against_voucher'))):
                    raise AdvanceLedgerBudgetError('receivable_writeoff_offset_identity')
                represent(b, unit); represent(q, unit)
                weights.append(abs(b))
            if sum(weights, Decimal(0)) != abs(base):
                raise AdvanceLedgerBudgetError('receivable_writeoff_offset_base')
            if index != counter:
                shares = _shares(-transaction, weights, unit)
                for axis, (row, share) in enumerate(zip(rows, shares)):
                    changed.append((row, share))
                    axis_totals[axis] += share
        for axis in range(axes):
            if sum((vector({**rows[axis], 'debit_in_transaction_currency': 0,
                    'credit_in_transaction_currency': 0})[0] for rows in additions), Decimal(0)):
                raise AdvanceLedgerBudgetError('receivable_writeoff_offset_axis')
            changed.append((additions[counter][axis], -axis_totals[axis]))
        if sum(axis_totals, Decimal(0)) != vectors[counter][2]:
            raise AdvanceLedgerBudgetError('receivable_writeoff_offset_transaction')
        for row, value in changed:
            _set_transaction(row, value)
