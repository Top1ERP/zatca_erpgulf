"""Observe a recorded native Grand Total discount residual without repair.

VAT ownership/group calculation and accounting currency stay with callers.
Only a coherent native before/after discount frame can supply this additional
BT-114 component. Unproved inputs return zero, preserving the existing strict
gross reconciliation. This is neither a tolerance nor authority to change VAT,
saved grand/rounded totals, historical originals or posted accounting.
"""

from decimal import Decimal, InvalidOperation, localcontext


ZERO = Decimal('0.00')


class _Unproved(ValueError):
    pass


def _money(row, field, amount):
    raw = row.get(field)
    if isinstance(raw, bool) or raw is None or not isinstance(raw, (str, int, float, Decimal)):
        raise _Unproved
    try:
        exact = Decimal(str(raw))
        if (not exact.is_finite() or len(exact.as_tuple().digits) > 64
                or abs(exact.as_tuple().exponent) > 64):
            raise _Unproved
        parsed = amount(raw)
        if not isinstance(parsed, Decimal) or parsed != exact or parsed != parsed.quantize(Decimal('.01')):
            raise _Unproved
        return parsed
    except (InvalidOperation, ValueError, TypeError):
        raise _Unproved from None


def _flag(row, field):
    value = row.get(field)
    if value in (None, ''):
        return False
    if type(value) is bool:
        return value
    if not isinstance(value, (str, int, Decimal)):
        raise _Unproved
    try:
        parsed = Decimal(str(value))
        if parsed not in (0, 1):
            raise _Unproved
        return parsed == 1
    except InvalidOperation:
        raise _Unproved from None


def discount_payable_adjustment(doc, net, vat, *, amount):
    """Return only a source-proved additional payable adjustment, or zero.

The caller supplies complete fiscal net/group VAT magnitudes and its numeric
reader. Zero is lazy and preserves old partial formatting contracts. A nonzero
result requires current native totals, each original/after-discount tax row,
the recorded cumulative total and a genuinely allocated Grand Total discount.
No arbitrary difference is assigned to BT-114 merely to balance an invoice.
"""
    with localcontext() as context:
        context.prec = 160
        try:
            sign = Decimal(-1 if _flag(doc, 'is_return') else 1)
            saved_gross = _money(doc, 'grand_total', amount)*sign
            if not all(isinstance(value, Decimal) and value.is_finite() and value >= 0
                       and value == value.quantize(Decimal('.01')) for value in (net, vat)):
                raise _Unproved
            delta = saved_gross-net-vat
            if delta == 0:
                return ZERO
            # The qualified native cases prove one cent, not an arbitrary
            # correction budget. Larger differences retain their gross hold.
            if abs(delta) != Decimal('.01'):
                raise _Unproved
            if (doc.get('apply_discount_on') != 'Grand Total'
                    or _flag(doc, 'is_cash_or_non_trade_discount')
                    or _flag(doc, 'custom_zatca_nominal_invoice')):
                raise _Unproved
            if _money(doc, 'net_total', amount)*sign != net or _money(doc, 'total_taxes_and_charges', amount)*sign != vat:
                raise _Unproved
            discount = _money(doc, 'discount_amount', amount)*sign
            if discount <= 0 or saved_gross < 0:
                raise _Unproved
            taxes, items = doc.get('taxes'), doc.get('items')
            if not isinstance(taxes, (list, tuple)) or not taxes or not isinstance(items, (list, tuple)) or not items:
                raise _Unproved
            observed_net, observed_original, distributed = ZERO, ZERO, ZERO
            for item in items:
                item_net = _money(item, 'net_amount', amount)*sign
                item_discount = _money(item, 'distributed_discount_amount', amount)*sign
                if item_net < 0 or item_discount < 0:
                    raise _Unproved
                observed_net += item_net
                observed_original += _money(item, 'amount', amount)*sign
                distributed += item_discount
            if observed_net != net or distributed <= 0:
                raise _Unproved
            original_gross = _money(doc, 'total', amount)*sign
            if observed_original != original_gross:
                raise _Unproved
            observed_vat = ZERO
            for tax in taxes:
                if (tax.get('charge_type') != 'On Net Total'
                        or tax.get('add_deduct_tax') not in (None, '', 'Add')
                        or tax.get('category') not in (None, '', 'Total', 'Valuation and Total')):
                    raise _Unproved
                original_tax = _money(tax, 'tax_amount', amount)*sign
                current_tax = _money(tax, 'tax_amount_after_discount_amount', amount)*sign
                if original_tax < 0 or current_tax < 0:
                    raise _Unproved
                if not _flag(tax, 'included_in_print_rate'):
                    original_gross += original_tax
                observed_vat += current_tax
            if (observed_vat != vat or original_gross-discount != saved_gross
                    or _money(taxes[-1], 'total', amount)*sign != net+vat):
                raise _Unproved
            return delta
        except _Unproved:
            return ZERO
