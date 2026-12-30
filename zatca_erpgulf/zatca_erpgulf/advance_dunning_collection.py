"""Recorded Dunning fee roles beside an invoice-allocated cash receipt.

Company-unit fee counterlegs and the receipt's own credit are not original
advance funding. Read saved ownership under caller locks; never create a fee,
change a receipt or divide a local vector to invent missing original currency.
"""

from collections import defaultdict
from dataclasses import dataclass

from frappe.exceptions import DoesNotExistError

from zatca_erpgulf.ksa_compliance.advance_ledger_budget import AdvanceLedgerBudgetError, ZERO
from . import receivable_dunning_fee as fees
from .advance_payment_collection import _amount
from .payment_collection_units import native_value as _native_value
from .issuing_reads import read_issuing_doc


FEE_FIELDS = ('name', 'account', 'cost_center', 'amount', 'dunning', 'custom_zatca_dunning', 'is_exchange_gain_loss')
SOURCE_FIELDS = ('name', 'docstatus', 'company', 'customer', 'currency', 'income_account',
    'dunning_amount', 'base_dunning_amount', 'conversion_rate', 'posting_date')


def _fail(suffix):
    raise AdvanceLedgerBudgetError('advance_dunning_collection_'+suffix)


@dataclass(frozen=True, repr=False)
class FeeEvidence:
    identity: tuple
    declaration: tuple
    accounts: tuple


def read_fee_evidence(runtime, payment, *, source, company_currency, excluded_rows=()):
    """Caller holds the receipt; lock fee sources and read current capacity.

    Only declared native/custom Dunning roles qualify. Ordinary bank charges,
    discounts, tax deductions and PE exchange rows still need their own reader.
    Mutable global paid totals validate capacity but are not part of this
    receipt's immutable declaration: another valid fee payment can coexist.
    """
    aliases = fees.fields(runtime)
    grouped, amounts, declaration, sources = defaultdict(list), defaultdict(lambda: ZERO), [], []
    for row in payment.get('deductions') or ():
        if any(row is excluded for excluded in excluded_rows): continue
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


def validate_evidence(payment, evidence, *, source):
    if (type(evidence) is not FeeEvidence or evidence.identity !=
            (payment.name, source.company, source.customer, payment.get('payment_type'))):
        _fail('evidence_identity')


def validate_fee_vectors(evidence, observed, transaction_rate):
    if set(observed) != {account for account, unused in evidence.accounts}:
        _fail('fee_ledger')
    for account, expected in evidence.accounts:
        base, transaction = observed[account]
        if base != expected: _fail('fee_ledger')
        _native_value(float(base)/float(transaction_rate), transaction)
