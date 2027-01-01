"""Declared fiscal allocation using saved native DOC nets/rates/quantities.

Native legacy JSON and v16 item/tax amounts are COMPANY currency. They are not
DOC shares, and no division by FX is used here. The whole recorded DOC component
is apportioned once by its declared native calculation basis. This is a fiscal
representation policy, not a reconstruction of native per-item DOC cent amounts.
Per-account/group VAT and complete document/source checks remain mandatory.
"""

from collections import OrderedDict
from dataclasses import dataclass
from decimal import Decimal, ROUND_HALF_EVEN, ROUND_HALF_UP
from fractions import Fraction
from itertools import combinations

from .account_tax_rates import index_item_account_rates
from .money_apportionment import apportion_money
from .component_compound_basis import COMPOUND_KINDS, compound_item_weights

ALLOCATION_FIELD = 'custom_zatca_vat_allocation'
BY_ITEM_VAT = 'Item VAT Groups'
SINGLE = 'Single VAT Group'
ZERO, CENT = Decimal('0.00'), Decimal('.01')


class ComponentAllocationError(ValueError):
    def __init__(self, code):
        self.code = code
        super().__init__(code)


@dataclass(frozen=True, repr=False)
class ComponentAllocation:
    groups: tuple
    weights: tuple
    amounts: tuple
    total: Decimal

    def options(self, *, limit=64):
        """Only equal largest-remainder ties may differ from source order.

        Callers must still prove native account/group VAT. This never borrows a
        cent from a worse remainder, changes a source budget or changes VAT.
        Enumeration is bounded; no unbounded search belongs in generation.
        """
        yield self.amounts
        weights = tuple(Fraction(value) for value in self.weights)
        denominator = sum(weights, Fraction(0))
        if not denominator:
            return
        units = int(self.total/CENT)
        shares = [units*weight/denominator for weight in weights]
        floors = [value.numerator//value.denominator for value in shares]
        remaining = units-sum(floors)
        if not remaining:
            return
        remainders = [value-floor for value, floor in zip(shares, floors)]
        cutoff = sorted(remainders, reverse=True)[remaining-1]
        fixed = {index for index, value in enumerate(remainders) if value > cutoff}
        ties = [index for index, value in enumerate(remainders) if value == cutoff]
        emitted = 1
        for selected in combinations(ties, remaining-len(fixed)):
            winners = fixed|set(selected)
            candidate = tuple(Decimal(value+int(index in winners))*CENT for index, value in enumerate(floors))
            if candidate == self.amounts:
                continue
            if emitted >= limit:
                return
            yield candidate
            emitted += 1


def reconcile_allocation_ties(plans, adjustments, accepts, *, limit=256):
    """Choose only proportional cent ties that also retain observed native VAT.

    Preferred source order always wins if valid. At most16 allocated rows and
    256 complete candidates are inspected on a conflict. An unresolved frame
    stays held; there is no fallback tax/total repair or source mutation.
    """
    from dataclasses import replace
    if accepts(adjustments):
        return adjustments
    if not plans or len(plans) > 16:
        return None
    explored = 1  # Includes the preferred frame already inspected above.
    def visit(index, current):
        nonlocal explored
        if explored >= limit:
            return None
        if index == len(plans):
            if current == tuple(adjustments):
                return None
            explored += 1
            return current if accepts(current) else None
        offset, plan = plans[index]
        for option in plan.options():
            updated = list(current)
            for position, amount in enumerate(option, offset):
                updated[position] = replace(updated[position], amount=amount)
            chosen = visit(index+1, tuple(updated))
            if chosen is not None:
                return chosen
            if explored >= limit:
                break
        return None
    return visit(0, tuple(adjustments))


def allocation_mode(row):
    value = row.get(ALLOCATION_FIELD)
    if value in (None, '', SINGLE):
        return SINGLE
    if value != BY_ITEM_VAT:
        raise ComponentAllocationError('financial_tax_component_allocation_mode')
    return BY_ITEM_VAT


def allocate_item_vat_groups(doc, row, component, lines, *, number, money, returned, native_rates=None,
        tax_rows=None):
    """Return ordered (representative VAT line, DOC amount) groups.

    This explicit mode owns classification through the bound item VAT sources;
    retained single-group fields are inactive and are not consumed.
    Native Actual uses final net weights; On Net Total and On Item Quantity
    use the exact consumed item/account rate. The saved row budget stays exact.
    Cent distribution uses largest remainders only after weights are grouped
    by fiscal VAT ownership, so repeated item codes never acquire identity.
    """
    kind = row.get('charge_type')
    if kind not in {'Actual', 'On Net Total', 'On Item Quantity'} | COMPOUND_KINDS or row.get('is_tax_withholding_account'):
        raise ComponentAllocationError('financial_tax_component_allocation_basis')
    direction = -1 if money(row.get('tax_amount_after_discount_amount'))*(-1 if returned else 1) < 0 else 1
    if kind in COMPOUND_KINDS:
        if native_rates is None:
            # A compound dependency needs the complete scoped rate index from
            # its caller; never silently rebuild it as a VAT-only projection.
            raise ComponentAllocationError('financial_tax_component_compound_source')
        weights = [value*direction for value in compound_item_weights(doc, row, lines, native_rates,
            number=number, money=money, returned=returned, tax_rows=tax_rows)]
        if any(weight < 0 for weight in weights):
            raise ComponentAllocationError('financial_tax_component_allocation_direction')
    elif kind == 'Actual':
        if abs(money(row.get('tax_amount'))) != component.amount:
            raise ComponentAllocationError('financial_tax_component_allocation_budget')
        details = doc.get('item_wise_tax_details')
        if details is not None:
            native = native_rates if native_rates is not None else index_item_account_rates(
                doc, rate_accounts={line.account for line in lines})
            if not all(native.has_physical_pair(line.item, component.account) for line in lines):
                # Actual/N/A interactions are not explained by a net share;
                # never invent a missing physical allocation from stale maps.
                raise ComponentAllocationError('financial_tax_component_actual_applicability')
        weights = [line.net for line in lines]
    else:
        native = native_rates if native_rates is not None else index_item_account_rates(
            doc, rate_accounts={component.account}, signed_accounts={component.account})
        weights = []
        for line in lines:
            if not native.applicable(line.item, component.account):
                weights.append(ZERO)
                continue
            rate = number(native.rate(line.item, component.account))
            weight = rate*(line.net/100 if kind == 'On Net Total' else line.qty)*direction
            if weight < 0:
                raise ComponentAllocationError('financial_tax_component_allocation_direction')
            weights.append(weight)
        # Native supported row/whole rounding methods can own different cents.
        # The saved budget must be explained by at least one of those methods;
        # the explicit fiscal group policy below never changes that budget.
        expected = set()
        for rounding in (ROUND_HALF_UP, ROUND_HALF_EVEN):
            expected.add(sum(weights, ZERO).quantize(CENT, rounding=rounding))
            expected.add(sum((weight.quantize(CENT, rounding=rounding) for weight in weights), ZERO))
        if component.amount not in expected:
            raise ComponentAllocationError('financial_tax_component_allocation_budget')
    grouped = OrderedDict()
    for line, weight in zip(lines, weights):
        key = line.account, line.category, line.code, line.rate, line.reason
        if key not in grouped:
            grouped[key] = [line, ZERO]
        grouped[key][1] += weight
    if kind == 'Actual' and component.amount and not sum(weights, ZERO):
        # Native Actual has no proportional base at net_total0. Its residual
        # is carried to the last physical item during calculate_taxes, after
        # the item-wise COMPANY detail was recorded. Preserve that known rule
        # instead of reading those zero/stale details as DOC money.
        last = lines[-1]
        key = last.account, last.category, last.code, last.rate, last.reason
        amounts = tuple(component.amount if current == key else ZERO for current in grouped)
        return ComponentAllocation(tuple(value[0] for value in grouped.values()),
            tuple(value[1] for value in grouped.values()), amounts, component.amount)
    try:
        amounts = apportion_money(component.amount, [value[1] for value in grouped.values()])
    except ValueError:
        raise ComponentAllocationError('financial_tax_component_allocation_weights') from None
    return ComponentAllocation(tuple(value[0] for value in grouped.values()),
        tuple(value[1] for value in grouped.values()), tuple(amounts), component.amount)
