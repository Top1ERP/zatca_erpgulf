"""Observe native before/after discount money without repairing ERP amounts.

Inclusive extraction uses the bound per-item/account rates and the pinned
native linear price basis. Original tax amounts are a retained before-window
only for an allocated Grand Total discount. No FX, master, framework, write or
transport belongs here. Callers must also reconcile both fiscal VAT frames.
"""

from dataclasses import dataclass
from decimal import Decimal, ROUND_HALF_EVEN, ROUND_HALF_UP
from types import MappingProxyType

from .tax_components import TaxComponent, TaxComponentTotals

ZERO, CENT = Decimal('0.00'), Decimal('.01')


class ComponentDiscountError(ValueError):
    def __init__(self, code):
        self.code = code
        super().__init__(code)


def native_money_images(value):
    """The two supported native rounding images, never a VAT tolerance."""
    return {value.quantize(CENT, rounding=method) for method in (ROUND_HALF_UP, ROUND_HALF_EVEN)}


def _inclusive_adjustment(doc, fiscal_gross, discount, *, original, money, flag, sign):
    """Explain the native inclusive grand-total branch, not an open tolerance.

    Both pinned controllers compare raw printed total plus excluded taxes to
    the fiscal total and apply their five-quantum cap. This reader still admits
    at most the separately qualified one-cent payable disposition below.
    """
    rows = doc.get('taxes') or []
    if not any(flag(row.get('included_in_print_rate')) for row in rows):
        return ZERO
    field = 'tax_amount' if original else 'tax_amount_after_discount_amount'
    excluded = sum((money(row.get(field))*sign for row in rows
        if not flag(row.get('included_in_print_rate'))), ZERO)
    difference = money(doc.get('total'))*sign+excluded-fiscal_gross-discount
    return difference if abs(difference) <= CENT*5 else ZERO


@dataclass(frozen=True, repr=False)
class InclusivePriceBasis:
    factor: Decimal
    per_quantity: Decimal
    included: bool


def observe_inclusive_basis(doc, item, native, *, number, flag):
    """Read the native15/16 inclusion model without using detail amounts.

    Native16 carries quantity intercepts through previous-row dependencies;
    native15 carries the percentage slope only. The strict physical detail
    reader identifies the native16 observation schema, including pending pairs.
    """
    taxes = doc.get('taxes') or []
    if not any(flag(row.get('included_in_print_rate')) for row in taxes):
        return InclusivePriceBasis(Decimal(1), ZERO, False)
    if len(taxes) > 64:
        raise ComponentDiscountError('financial_tax_component_inclusive_complexity')
    affine = native.source.startswith('v16-')
    slopes, intercepts, cumulative_slopes, cumulative_intercepts = [], [], [], []
    for index, row in enumerate(taxes):
        slope, intercept = ZERO, ZERO
        if flag(row.get('included_in_print_rate')):
            kind = row.get('charge_type')
            if kind not in ('On Net Total', 'On Item Quantity', 'On Previous Row Amount', 'On Previous Row Total'):
                raise ComponentDiscountError('financial_tax_component_inclusive_basis')
            account = row.get('account_head')
            if native.applicable(item, account):
                rate = number(native.rate(item, account))
                if kind == 'On Net Total':
                    slope = rate/100
                elif kind == 'On Item Quantity':
                    intercept = rate
                else:
                    reference = row.get('row_id')
                    if (isinstance(reference, bool) or not isinstance(reference, (str, int))
                            or not str(reference).isdecimal() or not 1 <= int(reference) <= index):
                        raise ComponentDiscountError('financial_tax_component_inclusive_reference')
                    offset = int(reference)-1
                    if kind == 'On Previous Row Amount':
                        slope = rate/100*slopes[offset]
                        intercept = rate/100*intercepts[offset] if affine else ZERO
                    else:
                        slope = rate/100*cumulative_slopes[offset]
                        intercept = rate/100*cumulative_intercepts[offset] if affine else ZERO
                if row.get('add_deduct_tax') == 'Deduct':
                    slope, intercept = -slope, -intercept
        slopes.append(slope)
        intercepts.append(intercept)
        cumulative_slopes.append((cumulative_slopes[-1] if index else Decimal(1))+slope)
        cumulative_intercepts.append((cumulative_intercepts[-1] if index else ZERO)+intercept)
    factor = cumulative_slopes[-1]
    if factor <= 0:
        raise ComponentDiscountError('financial_tax_component_inclusive_factor')
    return InclusivePriceBasis(factor, cumulative_intercepts[-1], True)


@dataclass(frozen=True, repr=False)
class OriginalComponentItem:
    amount: Decimal
    raw_rate: Decimal
    net_before: Decimal
    net_after: Decimal
    net_reduction: Decimal
    qty: Decimal
    basis: InclusivePriceBasis


@dataclass(frozen=True, repr=False)
class ComponentDiscountSource:
    items: object
    original_components: object
    payable_adjustment: Decimal


@dataclass(frozen=True, repr=False)
class _ItemInputs:
    amount: Decimal
    raw_rate: Decimal
    net_after: Decimal
    qty: Decimal
    basis: InclusivePriceBasis
    unrounded_before: Decimal


class BeforeDiscountTax:
    """A read-only original amount window; declarations/rates keep ownership."""
    def __init__(self, source):
        self.source = source

    def get(self, field, default=None):
        original = {'tax_amount_after_discount_amount': 'tax_amount',
            'base_tax_amount_after_discount_amount': 'base_tax_amount'}
        return self.source.get(original.get(field, field), default)


def observe_component_discount(doc, components, native, *, number, money, flag):
    """Prove final native nets and, for Grand Total, the original budget.

    The caller independently checks current and original VAT category/account
    frames. A proved one-cent native gross residual is payable rounding only;
    no source line, component, VAT or grand total is changed.

    Stored distributed_discount_amount is not the final net reduction: native15
    can retain a different share after cumulative rounding. Derive the reduction
    from the original price basis and final recorded net, then reconcile the
    complete document budget. Never repair or reapply that metadata field.
    """
    sign = -1 if flag(doc.get('is_return')) else 1
    discount = money(doc.get('discount_amount') or 0)*sign
    mode = doc.get('apply_discount_on')
    if discount < 0 or discount and mode not in ('Net Total', 'Grand Total'):
        raise ComponentDiscountError('financial_tax_component_discount_mode')
    raw_items, originals, nets = {}, ZERO, ZERO
    for item in doc.get('items') or []:
        name, qty = item.get('name'), number(item.get('qty'))*sign
        if not isinstance(name, str) or not name or name in raw_items or qty <= 0:
            raise ComponentDiscountError('financial_tax_component_discount_identity')
        amount = money(item.get('amount'))*sign
        raw_rate = number(item.get('rate'))
        net = money(item.get('net_amount'))*sign
        if (min(amount, raw_rate, net) < 0 or amount not in native_money_images(raw_rate*qty)):
            raise ComponentDiscountError('financial_tax_component_discount_item')
        basis = observe_inclusive_basis(doc, item, native, number=number, flag=flag)
        unrounded = (amount-basis.per_quantity*qty)/basis.factor
        raw_items[name] = _ItemInputs(amount, raw_rate, net, qty, basis, unrounded)
        originals, nets = originals+amount, nets+net
    if (not raw_items or originals != money(doc.get('total'))*sign
            or nets != money(doc.get('net_total'))*sign):
        raise ComponentDiscountError('financial_tax_component_discount_header')
    original = _original_components(doc, components, sign, money) if discount and mode == 'Grand Total' else None
    saved = money(doc.get('grand_total'))*sign
    candidates = []
    for rounding in (ROUND_HALF_UP, ROUND_HALF_EVEN):
        items = {}
        for name, row in raw_items.items():
            before = row.unrounded_before.quantize(CENT, rounding=rounding)
            items[name] = OriginalComponentItem(row.amount, row.raw_rate, before, row.net_after,
                before-row.net_after, row.qty, row.basis)
        if any(row.net_reduction < 0 for row in items.values()):
            continue
        reduction = sum((row.net_reduction for row in items.values()), ZERO)
        if original is None:
            if reduction != discount:
                continue
        else:
            before_gross = nets+reduction+original.taxes_and_charges
            before_adjustment = _inclusive_adjustment(doc, before_gross, ZERO,
                original=True, money=money, flag=flag, sign=sign)
            if reduction <= 0 or before_gross+before_adjustment-discount != saved:
                continue
        # A document has one original rounding window, not a free cent choice
        # on each item. Equivalent images are collapsed before admission.
        if not any(tuple(row.net_before for row in other.values()) == tuple(
                row.net_before for row in items.values()) for other in candidates):
            candidates.append(items)
    if len(candidates) != 1:
        raise ComponentDiscountError('financial_tax_component_discount_original_budget')
    fiscal_gross = nets+components.taxes_and_charges
    delta = saved-fiscal_gross
    if any(flag(row.get('included_in_print_rate')) for row in doc.get('taxes') or []):
        expected = _inclusive_adjustment(doc, fiscal_gross, discount,
            original=False, money=money, flag=flag, sign=sign)
        if delta != expected:
            raise ComponentDiscountError('financial_tax_component_discount_inclusive_budget')
    elif original is None and delta:
        raise ComponentDiscountError('financial_tax_component_discount_residual')
    if abs(delta) > CENT:
        raise ComponentDiscountError('financial_tax_component_discount_residual')
    return ComponentDiscountSource(MappingProxyType(candidates[0]), original, delta)


def _original_components(doc, components, sign, money):
    """The retained tax_amount window is used only for active Grand Total."""
    rows = {row.get('name'): row for row in doc.get('taxes') or []}
    original_rows, totals, accounting_vat = [], dict.fromkeys(('VAT', 'Charge', 'Allowance'), ZERO), ZERO
    for component in components.components:
        row = rows[component.identity]
        amount, base = money(row.get('tax_amount'))*sign, money(row.get('base_tax_amount'))*sign
        direction = -1 if component.role == 'Allowance' else 1
        if amount*direction < 0 or base*direction < 0:
            raise ComponentDiscountError('financial_tax_component_discount_original_direction')
        original_rows.append(TaxComponent(component.identity, component.account, component.role, abs(amount), abs(base)))
        totals[component.role] += abs(amount)
        if component.role == 'VAT':
            accounting_vat += base
    original_mixed = totals['VAT']+totals['Charge']-totals['Allowance']
    return TaxComponentTotals(tuple(original_rows), totals['VAT'], totals['Charge'],
        totals['Allowance'], original_mixed, accounting_vat)
