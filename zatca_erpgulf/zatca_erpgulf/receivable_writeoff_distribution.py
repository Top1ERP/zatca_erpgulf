"""Conserve source budgets through native dimension and CC distribution.

Native metadata and verified calculations identify every proposed slice. Stable
native fields stay intact; rounding residues use exact saved budgets. There is
no invoice/tax read, current rate or new account/dimension choice.
"""

from decimal import Decimal, InvalidOperation, localcontext

from zatca_erpgulf.ksa_compliance.advance_ledger_budget import AdvanceLedgerBudgetError
from zatca_erpgulf.ksa_compliance.money_apportionment import apportion_money, apportion_rows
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


def _native_slices(source, children, allocation, *, precision, round_field, round_off_account, unit):
    native = [vector(row)[:2] for row in children]
    base, account, transaction = vector(source)
    if not allocation or source.get('account') == round_off_account:
        return native
    if len(allocation) != len(children) or round_field is None:
        raise AdvanceLedgerBudgetError('receivable_writeoff_distribution_allocation')
    weights = []
    for row, item in zip(children, allocation):
        if (len(item) != 2 or type(item[0]) is not str or not item[0] or row.get('cost_center') != item[0]):
            raise AdvanceLedgerBudgetError('receivable_writeoff_distribution_allocation')
        percentage = number(item[1])
        if percentage < 0:
            raise AdvanceLedgerBudgetError('receivable_writeoff_distribution_allocation')
        weights.append(percentage)
        expected = tuple(number(round_field(round_field(source.get(field))*item[1]/100, precision))
            for field in MONEY[:4])
        if tuple(number(row.get(field)) for field in MONEY[:4]) != expected:
            raise AdvanceLedgerBudgetError('receivable_writeoff_distribution_native_amount')
    if sum(weights, Decimal(0)) != 100:
        raise AdvanceLedgerBudgetError('receivable_writeoff_distribution_allocation')
    # Preserve already-conserved native fields, including its rounding method.
    # Only a proved native rounding residue is apportioned from the source.
    result = [list(values) for values in native]
    for column, total in enumerate((base, account)):
        if sum((values[column] for values in native), Decimal(0)) != total:
            sign = 1 if total >= 0 else -1
            shares = _shares(abs(total), weights, unit)
            for values, share in zip(result, shares): values[column] = share*sign
    return result


def distribute(sources, slices, *, company_currency, precision, allocations=None, round_field=None, round_off_account=None):
    """Complete every source's proof before mutating any returned native row."""
    with localcontext() as context:
        context.prec = 160
        unit, changed = quantum(precision), []
        if len(sources) != len(slices):
            raise AdvanceLedgerBudgetError('receivable_writeoff_distribution_sources')
        if allocations is not None and len(allocations) != len(sources):
            raise AdvanceLedgerBudgetError('receivable_writeoff_distribution_allocation')
        for index, (source, children) in enumerate(zip(sources, slices)):
            base, account, transaction = vector(source)
            if not children:
                raise AdvanceLedgerBudgetError('receivable_writeoff_distribution_sources')
            if not base:
                if account or transaction or any(any(vector(row)) for row in children):
                    raise AdvanceLedgerBudgetError('receivable_writeoff_distribution_sources')
                continue
            sign = 1 if base > 0 else -1
            native = _native_slices(source, children, allocations[index] if allocations is not None else (),
                precision=precision, round_field=round_field, round_off_account=round_off_account, unit=unit)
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
            changed.extend((row, b, q, t) for row, (b, q), t in zip(children, native, shares))
        for row, base, account, transaction in changed:
            row.update(debit=float(max(base, 0)), credit=float(max(-base, 0)),
                debit_in_account_currency=float(max(account, 0)), credit_in_account_currency=float(max(-account, 0)))
            _set_transaction(row, transaction)


def _axis_matrix(sources, values, order, unit):
    """Both signed sides consume the same balanced aggregate axis targets."""
    negative = [index for index, value in enumerate(values) if value < 0]
    positive = [index for index, value in enumerate(values) if value > 0]
    total = sum((values[index] for index in positive), Decimal(0))
    if total != -sum((values[index] for index in negative), Decimal(0)):
        raise AdvanceLedgerBudgetError('receivable_writeoff_offset_sources')
    targets = _shares(total, [Decimal(1)]*len(order), unit)
    result = [[Decimal(0)]*len(order) for _ in sources]
    try:
        for indices, sign in ((negative, 1), (positive, -1)):
            rows = apportion_rows([abs(values[index]) for index in indices], targets, quantum=unit)
            for index, shares in zip(indices, rows):
                for axis, share in zip(order, shares):
                    result[index][axis] = share*sign
    except ValueError:
        raise AdvanceLedgerBudgetError('receivable_writeoff_offset_margins') from None
    return result


def _raw(value):
    """Read an observed native intermediate, not a stored-money budget."""
    try:
        if type(value) is bool:
            raise ValueError
        result = Decimal(str(value or 0))
        if (not result.is_finite() or len(result.as_tuple().digits) > 64 or
                abs(result.as_tuple().exponent) > 64):
            raise ValueError
        return result
    except (ValueError, InvalidOperation):
        raise AdvanceLedgerBudgetError('receivable_writeoff_offset_intermediate') from None


def offsets(sources, additions, *, company_currency, precision):
    """Conserve each native offset source and each axis at the field quantum.

    Original journal fields never change. Native equal-axis intermediates are
    admitted exactly, then their fractional residues are assigned through shared
    row/column budgets. Multiple debit and credit sources use the same margins.
    """
    if not any(additions):
        return
    with localcontext() as context:
        context.prec = 160
        unit = quantum(precision)
        counts = {len(rows) for rows in additions}
        vectors = [vector(row) for row in sources]
        if (len(sources) != len(additions) or len(counts) != 1 or 0 in counts or
                any(not b or b*q < 0 or b*t < 0 for b, q, t in vectors) or
                sum((b for b, q, t in vectors), Decimal(0)) or sum((t for b, q, t in vectors), Decimal(0))):
            raise AdvanceLedgerBudgetError('receivable_writeoff_offset_sources')
        axes = next(iter(counts))
        signatures = [(row.get('account'), row.get('remarks')) for row in additions[0]]
        if (len(set(signatures)) != axes or any(any(type(value) is not str or not value
                for value in signature) for signature in signatures)):
            raise AdvanceLedgerBudgetError('receivable_writeoff_offset_identity')
        order = sorted(range(axes), key=lambda axis: signatures[axis])
        for source, rows, (base, account, transaction) in zip(sources, additions, vectors):
            for value in (base, account, transaction): represent(value, unit)
            for axis, row in enumerate(rows):
                expected = Decimal(str(float(abs(base))/axes))
                debit = expected if base < 0 else Decimal(0)
                credit = expected if base > 0 else Decimal(0)
                if (row.get('account_currency') != company_currency or
                        (row.get('account'), row.get('remarks')) != signatures[axis] or
                        any(row.get(field) for field in ('party_type', 'party', 'against_voucher_type', 'against_voucher')) or
                        tuple(_raw(row.get(field)) for field in MONEY[:4]) != (debit, credit, debit, credit)):
                    raise AdvanceLedgerBudgetError('receivable_writeoff_offset_identity')
        base_rows = _axis_matrix(sources, [values[0] for values in vectors], order, unit)
        transaction_rows = _axis_matrix(sources, [values[2] for values in vectors], order, unit)
        for index, rows in enumerate(additions):
            for axis, row in enumerate(rows):
                base = base_rows[index][axis]
                row.update(debit=float(max(base, 0)), credit=float(max(-base, 0)),
                    debit_in_account_currency=float(max(base, 0)), credit_in_account_currency=float(max(-base, 0)))
                _set_transaction(row, transaction_rows[index][axis])
