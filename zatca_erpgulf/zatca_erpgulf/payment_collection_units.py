"""Recorded receipt units, independent of fee ownership and fiscal budgets.

Native bank/own-credit account quantities retain SQL scale9. Base/processed
transaction amounts and original fiscal resource vectors retain their existing
cent contract. These helpers check saved native arithmetic, never replace money
or fetch a rate/default. A nonfunding leg is not a LedgerMovement capability.
"""

from dataclasses import dataclass
from decimal import Decimal, DecimalException, ROUND_HALF_UP

from zatca_erpgulf.ksa_compliance.advance_ledger_budget import AdvanceLedgerBudgetError, ComponentKey, ZERO
from .calculation_rounding import METHODS
from .field_rounding import FieldRoundingError, round_field_value


QUANTUM = Decimal('0.000000001')


def _fail(suffix):
    raise AdvanceLedgerBudgetError('advance_payment_units_'+suffix)


def _cent(value):
    from .advance_payment_collection import _amount
    return _amount(value)


def quantity(value):
    try:
        if value is not None and type(value) not in (str, int, float, Decimal): raise ValueError()
        result = Decimal(str(value or 0))
        if (not result.is_finite() or len(result.as_tuple().digits) > 64
                or abs(result.as_tuple().exponent) > 64
                or result != result.quantize(QUANTUM, rounding=ROUND_HALF_UP)):
            raise ValueError()
        return result
    except (DecimalException, TypeError, ValueError):
        _fail('quantity')


def rate(value):
    result = quantity(value)
    if result <= 0: _fail('rate')
    return result


def native_value(value, expected):
    """Require a supported pinned native rule to reproduce a saved value.

    Historical global settings are not inferred. No observed amount is replaced;
    complete GL/PLE independently binds the checked value to its actual role.
    """
    for major in (15, 16):
        for method in METHODS:
            try: result = round_field_value(value, precision=2, method=method, erp_major=major)
            except FieldRoundingError: continue
            if _cent(result) == expected: return
    _fail('valuation')


def transaction_rate(payment, source_currency):
    field = 'source_exchange_rate' if payment.get('paid_from_account_currency') == source_currency else 'target_exchange_rate'
    return rate(payment.get(field))


@dataclass(frozen=True, repr=False)
class UnallocatedProof:
    quantity: Decimal
    party_rate: Decimal
    base: Decimal | None


@dataclass(frozen=True, repr=False)
class RetainedUnallocated:
    """Separately proved old credit units, not an invoice funding resource."""
    owner: tuple
    quantity: Decimal
    base: Decimal
    declaration: tuple


def bind_retained_unallocated(proof, retained, *, owner):
    """Keep the checked current native header and the actual retained GL units."""
    if (type(retained) is not RetainedUnallocated or retained.owner != owner
            or proof.base is None or proof.base != _cent(retained.base)):
        _fail('retained_identity')
    remaining = quantity(retained.quantity)
    if remaining < 0: _fail('retained_identity')
    return UnallocatedProof(remaining, proof.party_rate, proof.base)


def validate_header(payment, *, source, company_currency, party_currency, bank_currency,
        total_allocated, deduction_total=ZERO, require_native=False):
    source_rate, target_rate = (rate(payment.get(field)) for field in ('source_exchange_rate', 'target_exchange_rate'))
    for currency, conversion, field in zip((payment.get('paid_from_account_currency'), payment.get('paid_to_account_currency')),
            (source_rate, target_rate), ('paid', 'received')):
        if currency == company_currency and conversion != 1: _fail('rate')
        native_value(float(quantity(payment.get(field+'_amount')))*float(conversion),
            _cent(payment.get('base_'+field+'_amount')))
    if party_currency not in (source.currency, company_currency) or bank_currency not in (source.currency, company_currency):
        _fail('currency')
    mode = payment.get('payment_type')
    sign, field, conversion = (1, 'paid', source_rate) if mode == 'Receive' else (-1, 'received', target_rate)
    unallocated = quantity(payment.get('unallocated_amount'))
    if unallocated < 0: _fail('unallocated')
    # Preserve coherent recorded legacy quantity allocations too. Their actual
    # GL/PLE and native per-leg base/transaction checks remain mandatory; no old
    # receipt is rewritten to today's constructor or a guessed global setting.
    if not require_native and total_allocated+unallocated == quantity(payment.get(field+'_amount')):
        return UnallocatedProof(unallocated, conversion, None)
    remaining = _cent(payment.get('base_'+field+'_amount'))+sign*deduction_total-_cent(payment.get('base_total_allocated_amount'))
    expected = ZERO if remaining <= 0 else Decimal(str(float(remaining)/float(conversion))).quantize(QUANTUM, rounding=ROUND_HALF_UP)
    if unallocated != expected: _fail('unallocated')
    return UnallocatedProof(unallocated, conversion, max(remaining, ZERO))


@dataclass(frozen=True, repr=False)
class NonfundingLeg:
    key: ComponentKey
    base: Decimal
    account: Decimal
    transaction: Decimal


def nonfunding_leg(row, dimensions):
    key = ComponentKey('receivable', row.get('account'), row.get('account_currency'),
        tuple((field, row.get(field) or None) for field in dimensions))
    return NonfundingLeg(key, _cent(row.get('debit'))-_cent(row.get('credit')),
        quantity(row.get('debit_in_account_currency'))-quantity(row.get('credit_in_account_currency')),
        _cent(row.get('debit_in_transaction_currency'))-_cent(row.get('credit_in_transaction_currency')))


def combine_nonfunding(legs):
    """Retain raw own-credit quantities outside the fiscal movement type."""
    combined = {}
    for leg in legs:
        old = combined.get(leg.key, (ZERO, ZERO, ZERO))
        combined[leg.key] = tuple(a+b for a, b in zip(old, (leg.base, leg.account, leg.transaction)))
    return tuple(NonfundingLeg(key, *combined[key])
        for key in sorted(combined, key=lambda value: value.order()) if any(combined[key]))


def validate_counters(payment, proof, *, source, bank_currency, party_currency, own_base, own_transaction, bank_transaction):
    if proof.base is None:
        native_value(float(proof.quantity)*float(proof.party_rate), own_base)
    elif own_base != proof.base: _fail('unallocated_ledger')
    conversion = transaction_rate(payment, source.currency)
    field = 'received' if payment.get('payment_type') == 'Receive' else 'paid'
    raw_bank = (float(quantity(payment.get(field+'_amount'))) if bank_currency == source.currency else
        float(_cent(payment.get('base_'+field+'_amount')))/float(conversion))
    native_value(raw_bank, bank_transaction)
    raw_own = float(proof.quantity) if party_currency == source.currency else float(own_base)/float(conversion)
    native_value(raw_own, own_transaction)
