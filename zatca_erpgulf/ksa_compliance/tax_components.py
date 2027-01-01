"""Read explicitly declared native tax components without guessing VAT roles.

Native ``total_taxes_and_charges`` is an additive/deductive total, not always
VAT. These observations separate its saved amounts, not their VAT categories,
taxable bases, rates, accounting ownership or regulatory acceptance. No master,
field metadata, FX service, framework, document mutation or transport is used.
The optional declaration is not installed or populated by this module.
"""

from dataclasses import dataclass
from decimal import Decimal, localcontext


ROLE_FIELD = 'custom_zatca_component_role'
ROLES = frozenset(('VAT', 'Charge', 'Allowance'))
ZERO = Decimal('0.00')


class TaxComponentError(ValueError):
    """Static English code; never interpolate invoice/account/field values."""

    def __init__(self, code):
        self.code = code
        super().__init__(code)


def _get(row, field):
    getter = getattr(row, 'get', None)
    if not callable(getter):
        raise TaxComponentError('tax_components_shape')
    return getter(field)


def _identity(raw):
    if not isinstance(raw, str) or not raw or len(raw) > 140 or '\0' in raw:
        raise TaxComponentError('tax_components_identity')
    return raw


def _money(row, field, amount):
    raw = _get(row, field)
    if isinstance(raw, bool) or raw is None or not isinstance(raw, (str, int, float, Decimal)):
        raise TaxComponentError('tax_components_amount')
    if len(str(raw)) > 255:
        raise TaxComponentError('tax_components_amount')
    try:
        parsed = amount(raw)
        if (isinstance(parsed, Decimal) and parsed.is_finite()
                and len(parsed.as_tuple().digits) <= 64 and abs(parsed.as_tuple().exponent) <= 64
                and parsed == Decimal(str(raw)) and parsed == parsed.quantize(Decimal('.01'))):
            return parsed
    except (ValueError, TypeError, ArithmeticError):
        pass
    raise TaxComponentError('tax_components_amount')


@dataclass(frozen=True, repr=False)
class TaxComponent:
    identity: str
    account: str
    role: str
    amount: Decimal
    accounting_amount: Decimal | None


@dataclass(frozen=True, repr=False)
class TaxComponentTotals:
    """Saved declared totals, not a financial admission or ledger proof token."""

    components: tuple
    vat: Decimal
    charges: Decimal
    allowances: Decimal
    taxes_and_charges: Decimal
    accounting_vat: Decimal | None


@dataclass(frozen=True, repr=False)
class FiscalComponentTotals:
    """Saved DOC header interpretation, not VAT/accounting or issuance proof."""
    line_net: Decimal
    net: Decimal
    vat: Decimal
    components: TaxComponentTotals


def observe_fiscal_component_totals(doc, *, amount, sign):
    """Separate fiscal taxable net/VAT from a mixed ERP tax-and-charge header.

    Complete declared native rows own the split. No category/rate, template,
    historical classification, receivable rounding or GL role is inferred.
    Missing declarations preserve the caller's existing legacy source policy.
    """
    with localcontext() as context:
        context.prec = 160
        components = observe_tax_components(doc, amount=amount, sign=sign)
        if components is None:
            return None
        line_net = _money(doc, 'net_total', amount)*sign
        net = line_net+components.charges-components.allowances
        if min(line_net, net) < 0:
            raise TaxComponentError('tax_components_fiscal_net')
        return FiscalComponentTotals(line_net, net, components.vat, components)


def observe_tax_components(doc, *, amount, sign, include_accounting=False):
    """Return a complete explicit split, or None for the legacy source policy.

    Once one row declares a role, every native tax row must declare one. A
    duplicate physical identity, mismatched native cumulative effect/category, wrong
    direction or component/header disagreement holds instead of falling back.
    Shared ledger accounts remain distinct physical rows; their GL attribution
    is deliberately not inferred here. Accounting values are read only when
    requested; the whole converted tax/charge header is not a VAT base stream.
    """
    rows = _get(doc, 'taxes')
    if rows is None:
        return None
    if not isinstance(rows, (list, tuple)) or len(rows) > 4096:
        raise TaxComponentError('tax_components_shape')
    declarations = [_get(row, ROLE_FIELD) for row in rows]
    if all(value in (None, '') for value in declarations):
        return None
    if type(sign) is not int or sign not in (-1, 1) or type(include_accounting) is not bool:
        raise TaxComponentError('tax_components_direction')
    with localcontext() as context:
        context.prec = 160
        components, seen = [], set()
        totals = dict.fromkeys(ROLES, ZERO)
        accounting_vat = ZERO if include_accounting else None
        previous = _money(doc, 'net_total', amount)*sign
        for row, role in zip(rows, declarations):
            if not isinstance(role, str) or role not in ROLES:
                raise TaxComponentError('tax_components_role')
            identity, account = _identity(_get(row, 'name')), _identity(_get(row, 'account_head'))
            if identity in seen:
                raise TaxComponentError('tax_components_duplicate_row')
            seen.add(identity)
            if _get(row, 'category') not in (None, '', 'Total', 'Valuation and Total'):
                raise TaxComponentError('tax_components_native_role')
            current = _money(row, 'tax_amount_after_discount_amount', amount)*sign
            base = _money(row, 'base_tax_amount_after_discount_amount', amount)*sign if include_accounting else None
            if role != 'Allowance' and (current < 0 or base is not None and base < 0):
                raise TaxComponentError('tax_components_direction')
            if base is not None and current*base < 0:
                raise TaxComponentError('tax_components_direction')
            current, base = abs(current), abs(base) if base is not None else None
            cumulative = _money(row, 'total', amount)*sign
            effect = -current if role == 'Allowance' else current
            # Sales and Purchase controllers do not share Add/Deduct semantics.
            # The saved cumulative total proves what actually happened; a flag
            # alone cannot turn an added monetary row into an allowance.
            if cumulative-previous != effect:
                raise TaxComponentError('tax_components_native_role')
            previous = cumulative
            components.append(TaxComponent(identity, account, role, current, base))
            totals[role] += current
            if include_accounting and role == 'VAT':
                accounting_vat += base
        if not any(row.role == 'VAT' for row in components):
            raise TaxComponentError('tax_components_vat_missing')
        combined = totals['VAT']+totals['Charge']-totals['Allowance']
        if combined != _money(doc, 'total_taxes_and_charges', amount)*sign:
            raise TaxComponentError('tax_components_header')
        return TaxComponentTotals(tuple(components), totals['VAT'], totals['Charge'],
            totals['Allowance'], combined, accounting_vat)
