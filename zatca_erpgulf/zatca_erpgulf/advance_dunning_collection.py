"""Recorded Dunning fee roles beside an invoice-allocated cash receipt.

Company-unit fee counterlegs and the receipt's own credit are not original
advance funding. Read saved ownership under caller locks; never create a fee,
change a receipt or divide a local vector to invent missing original currency.
"""

from collections import defaultdict
from dataclasses import dataclass
from decimal import Decimal, DecimalException, ROUND_HALF_UP

from frappe.exceptions import DoesNotExistError

from zatca_erpgulf.ksa_compliance.advance_ledger_budget import AdvanceLedgerBudgetError, ComponentKey, ZERO
from . import receivable_dunning_fee as fees
from .advance_payment_collection import _amount
from .calculation_rounding import METHODS
from .field_rounding import FieldRoundingError, round_field_value
from .issuing_reads import read_issuing_doc


QUANTUM = Decimal('0.000000001')
FEE_FIELDS = ('name', 'account', 'cost_center', 'amount', 'dunning', 'custom_zatca_dunning', 'is_exchange_gain_loss')
SOURCE_FIELDS = ('name', 'docstatus', 'company', 'customer', 'currency', 'income_account',
    'dunning_amount', 'base_dunning_amount', 'conversion_rate', 'posting_date')


def _fail(suffix):
    raise AdvanceLedgerBudgetError('advance_dunning_collection_'+suffix)


def quantity(value):
    """Stored account quantity only; fiscal/resource vectors remain cents."""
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


@dataclass(frozen=True, repr=False)
class FeeEvidence:
    identity: tuple
    declaration: tuple
    accounts: tuple


def read_fee_evidence(runtime, payment, *, source, company_currency):
    """Caller holds the receipt; lock fee sources and read current capacity.

    Only declared native/custom Dunning roles qualify. Ordinary bank charges,
    discounts, tax deductions and PE exchange rows still need their own reader.
    Mutable global paid totals validate capacity but are not part of this
    receipt's immutable declaration: another valid fee payment can coexist.
    """
    aliases = fees.fields(runtime)
    grouped, amounts, declaration, sources = defaultdict(list), defaultdict(lambda: ZERO), [], []
    for row in payment.get('deductions') or ():
        value = _amount(row.get('amount'))
        declaration.append(tuple(row.get(field) for field in FEE_FIELDS))
        if not value: continue
        owner = fees.reference(row)
        if (not owner or row.get('is_exchange_gain_loss') or
                any(row.get(field) and field not in aliases for field in fees.ALIASES)):
            _fail('deduction_role')
        if len(owner) > 140 or owner.strip() != owner:
            _fail('source_identity')
        grouped[owner].append(row)
    if not grouped: _fail('deduction_role')
    mode = payment.get('payment_type')
    for name in sorted(grouped):
        try:
            document = read_issuing_doc(runtime, 'Dunning', name, for_update=True)
        except DoesNotExistError:
            _fail('source_missing')
        if ((document.get('doctype'), document.get('name'), document.get('docstatus'),
                document.get('company'), document.get('customer')) !=
                ('Dunning', name, 1, source.company, source.customer)):
            _fail('source_identity')
        budget = fees.read(runtime, document, lock=True)
        if budget.company_currency != company_currency:
            _fail('source_currency')
        for row in grouped[name]:
            value = _amount(row.get('amount'))
            if (row.get('account') != document.get('income_account') or
                    value < 0 and mode != 'Receive' or value > 0 and mode != 'Pay'):
                _fail('deduction_role')
            amounts[row.get('account')] += value
        # These references/date bound the unknown historical-fee lookup too.
        # A later edit must not change that capacity scope invisibly.
        invoices = tuple(sorted({row.get('sales_invoice') for row in document.get('overdue_payments') or ()}))
        sources.append((tuple(document.get(field) for field in SOURCE_FIELDS), invoices))
    return FeeEvidence((payment.name, source.company, source.customer, mode),
        (tuple(declaration), tuple(sources)), tuple(sorted(amounts.items())))


def _rate(value):
    result = quantity(value)
    if result <= 0: _fail('rate')
    return result


def _native_value(value, expected):
    """Check saved valuation against supported exact native kernels.

    Historical global rounding settings are not inferred. No observed amount
    is replaced: at least one pinned native rule must reproduce its saved
    Company value, and complete GL/PLE independently binds that value.
    """
    for major in (15, 16):
        for method in METHODS:
            try:
                result = round_field_value(value, precision=2, method=method, erp_major=major)
            except FieldRoundingError:
                continue
            if _amount(result) == expected: return
    _fail('valuation')


def validate_header(payment, evidence, *, source, company_currency, party_currency, bank_currency):
    if (type(evidence) is not FeeEvidence or evidence.identity !=
            (payment.name, source.company, source.customer, payment.get('payment_type'))):
        _fail('evidence_identity')
    source_rate, target_rate = (_rate(payment.get(field)) for field in ('source_exchange_rate', 'target_exchange_rate'))
    currencies = (payment.get('paid_from_account_currency'), payment.get('paid_to_account_currency'))
    for currency, rate, field in zip(currencies, (source_rate, target_rate), ('paid', 'received')):
        if currency == company_currency and rate != 1: _fail('rate')
        _native_value(float(quantity(payment.get(field+'_amount')))*float(rate),
            _amount(payment.get('base_'+field+'_amount')))
    if party_currency != source.currency or bank_currency not in (source.currency, company_currency):
        _fail('currency')
    mode = payment.get('payment_type')
    sign, field, rate = (1, 'paid', source_rate) if mode == 'Receive' else (-1, 'received', target_rate)
    remaining = (_amount(payment.get('base_'+field+'_amount'))+
        sign*sum((value for unused, value in evidence.accounts), ZERO)-
        _amount(payment.get('base_total_allocated_amount')))
    expected = ZERO if remaining <= 0 else Decimal(str(float(remaining)/float(rate))).quantize(QUANTUM, rounding=ROUND_HALF_UP)
    if quantity(payment.get('unallocated_amount')) != expected:
        _fail('unallocated')
    return max(remaining, ZERO)


@dataclass(frozen=True, repr=False)
class NonfundingLeg:
    """Observed bank/own-credit leg; never a LedgerMovement resource budget."""
    key: ComponentKey
    base: Decimal
    account: Decimal
    transaction: Decimal


def nonfunding_leg(row, dimensions):
    key = ComponentKey('receivable', row.get('account'), row.get('account_currency'),
        tuple((field, row.get(field) or None) for field in dimensions))
    return NonfundingLeg(key, _amount(row.get('debit'))-_amount(row.get('credit')),
        quantity(row.get('debit_in_account_currency'))-quantity(row.get('credit_in_account_currency')),
        _amount(row.get('debit_in_transaction_currency'))-_amount(row.get('credit_in_transaction_currency')))


def validate_fee_vectors(evidence, observed, transaction_rate):
    if set(observed) != {account for account, unused in evidence.accounts}:
        _fail('fee_ledger')
    for account, expected in evidence.accounts:
        base, transaction = observed[account]
        if base != expected: _fail('fee_ledger')
        _native_value(float(base)/float(transaction_rate), transaction)


def validate_counter_transactions(payment, *, source, bank_currency, own_transaction, bank_transaction):
    """Bind independently recorded native transaction sides, including own credit."""
    rate = _rate(payment.get('source_exchange_rate' if payment.get('paid_from_account_currency') == source.currency
        else 'target_exchange_rate'))
    field = 'received' if payment.get('payment_type') == 'Receive' else 'paid'
    raw_bank = (float(quantity(payment.get(field+'_amount'))) if bank_currency == source.currency else
        float(_amount(payment.get('base_'+field+'_amount')))/float(rate))
    _native_value(raw_bank, bank_transaction)
    _native_value(float(quantity(payment.get('unallocated_amount'))), own_transaction)
