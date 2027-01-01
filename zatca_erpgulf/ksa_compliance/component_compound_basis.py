"""Bound native previous-row component bases in DOC currency.

This initial compound profile requires cent-exact per-item contributions for
the complete consumed dependency graph. Row/whole rounding therefore cannot
change a dependency's weights. COMPANY detail amounts, FX and guessed Account
roles never supply DOC shares. Wider rounding/inclusive/custom bases remain
explicit review; the final fiscal frame must still prove native VAT separately.
"""

from decimal import Decimal

ZERO, CENT = Decimal('0.00'), Decimal('.01')
COMPOUND_KINDS = frozenset(('On Previous Row Amount', 'On Previous Row Total'))
KNOWN_KINDS = COMPOUND_KINDS | {'Actual', 'On Net Total', 'On Item Quantity'}


class CompoundBasisError(ValueError):
    """Static source diagnostic; do not attach private monetary payloads."""
    def __init__(self, code):
        self.code = code
        super().__init__(code)


def _reference(row, index):
    value = row.get('row_id')
    if (isinstance(value, bool) or not isinstance(value, (str, int))
            or len(str(value)) > 64 or not str(value).isdecimal() or not 1 <= int(value) <= index):
        raise CompoundBasisError('financial_tax_component_compound_reference')
    return int(value)-1


def _dependencies(doc, target_names):
    rows = doc.get('taxes') or []
    if len(rows) > 64:
        raise CompoundBasisError('financial_tax_component_compound_complexity')
    positions = {row.get('name'): index for index, row in enumerate(rows)}
    if len(positions) != len(rows) or not set(target_names) <= positions.keys():
        raise CompoundBasisError('financial_tax_component_compound_identity')
    needed = set()
    def visit(index):
        if index in needed:
            return
        needed.add(index)
        row = rows[index]
        kind = row.get('charge_type')
        if kind not in KNOWN_KINDS:
            raise CompoundBasisError('financial_tax_component_compound_basis')
        if kind in COMPOUND_KINDS:
            previous = _reference(row, index)
            for dependency in ([previous] if kind == 'On Previous Row Amount' else range(previous+1)):
                visit(dependency)
    for name in target_names:
        visit(positions[name])
    return rows, tuple(sorted(needed))


def compound_rate_accounts(doc, target_names):
    """Project only consumed dependency rates before building the shared index."""
    if not target_names:
        return set()
    rows, needed = _dependencies(doc, target_names)
    return {rows[index].get('account_head') for index in needed
        if rows[index].get('charge_type') != 'Actual'}


def compound_item_weights(doc, target, lines, native, *, number, money, returned, tax_rows=None):
    """Explain every consumed original/current row before exposing weights.

    tax_rows can supply the retained Grand Total original amount views. Lines
    then carry their original nets, while rates/declarations keep the same
    physical ownership. No past XML is regenerated or source field changed.
    """
    rows, needed = _dependencies(doc, [target.get('name')])
    if any(row.get('included_in_print_rate') not in (None, '', 0, False, '0') for row in rows):
        raise CompoundBasisError('financial_tax_component_compound_inclusive')
    sign = -1 if returned else 1
    net_total = sum((line.net for line in lines), ZERO)
    amounts, cumulative = {}, {}
    for index in needed:
        physical = rows[index]
        row = tax_rows[physical.get('name')] if tax_rows is not None else physical
        if row.get('is_tax_withholding_account') or row.get('dont_recompute_tax') or doc.get('is_consolidated'):
            raise CompoundBasisError('financial_tax_component_compound_basis')
        kind, account = row.get('charge_type'), row.get('account_head')
        budget = money(row.get('tax_amount_after_discount_amount'))*sign
        values = []
        for position, line in enumerate(lines):
            if kind == 'Actual':
                if (doc.get('item_wise_tax_details') is not None
                        and not native.has_physical_pair(line.item, account)):
                    raise CompoundBasisError('financial_tax_component_actual_applicability')
                if money(row.get('tax_amount'))*sign != budget:
                    raise CompoundBasisError('financial_tax_component_compound_budget')
                value = line.net*budget/net_total if net_total else (budget if position == len(lines)-1 else ZERO)
            elif not native.applicable(line.item, account):
                value = ZERO
            else:
                rate = number(native.rate(line.item, account))
                if kind == 'On Net Total':
                    value = line.net*rate/100
                elif kind == 'On Item Quantity':
                    value = line.qty*rate
                else:
                    previous = _reference(row, index)
                    basis = amounts[previous] if kind == 'On Previous Row Amount' else cumulative[previous]
                    value = basis[position]*rate/100
            if value != value.quantize(CENT):
                raise CompoundBasisError('financial_tax_component_compound_precision')
            values.append(value)
        if sum(values, ZERO) != budget:
            raise CompoundBasisError('financial_tax_component_compound_budget')
        amounts[index] = tuple(values)
        # A previous total consumes the complete physical prefix, unlike a
        # previous amount. Only requested total prefixes are present here.
        if index == len(cumulative):
            cumulative[index] = tuple((cumulative[index-1][position] if index else line.net)+values[position]
                for position, line in enumerate(lines))
    target_index = next(index for index in needed if rows[index].get('name') == target.get('name'))
    return amounts[target_index]
