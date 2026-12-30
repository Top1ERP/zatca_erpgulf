"""Receipt-local native exchange deductions, separate from invoice FX journals.

The saved native flag and exact header base difference bind this counterleg.
It never becomes original-invoice cash or a tax/discount role. Account identity
is read under the caller's transaction; no rate lookup or posting is performed.
"""

from dataclasses import dataclass
from decimal import Decimal
from types import SimpleNamespace

from zatca_erpgulf.ksa_compliance.advance_ledger_budget import AdvanceLedgerBudgetError
from .account_master_custody import require_accounts
from .advance_payment_collection import _amount
from .payment_collection_units import native_value, quantity


FIELDS = ('name', 'account', 'cost_center', 'amount', 'is_exchange_gain_loss', 'dunning', 'custom_zatca_dunning')


def _fail(suffix):
    raise AdvanceLedgerBudgetError('advance_payment_exchange_'+suffix)


def flagged(row):
    """Accept stored Check values; truthy text is not native role evidence."""
    value = row.get('is_exchange_gain_loss')
    if value in (None, '', 0, False):
        return False
    if value in (1, True):
        return True
    _fail('flag')


@dataclass(frozen=True, repr=False)
class PaymentExchangeEvidence:
    identity: tuple
    declaration: tuple
    account: str
    amount: Decimal
    row: object


def _declared_row(payment):
    # Native validate_mandatory rejects absent paid/received amounts. An FX
    # counterleg alone cannot turn a zero-bank journal into a cash receipt.
    if any(quantity(payment.get(field)) <= 0 for field in ('paid_amount', 'received_amount')):
        _fail('cash_amount')
    rows = [row for row in payment.get('deductions') or () if flagged(row)]
    if len(rows) != 1:
        _fail('row_count')
    row, = rows
    amount = _amount(row.get('amount'))
    expected = _amount(payment.get('base_paid_amount'))-_amount(payment.get('base_received_amount'))
    if (not amount or amount != expected or row.get('dunning') or row.get('custom_zatca_dunning')
            or type(row.get('account')) is not str or not row.get('account')):
        _fail('declaration')
    native_value(float(_amount(payment.get('base_paid_amount')))-float(_amount(payment.get('base_received_amount'))), amount)
    return row, amount


def read_evidence(runtime, payment, *, source, company_currency):
    """Read one saved native deduction and its uncached account identity.

    Today's Company default is not the historical row's authority. The saved
    account must still belong to this Company and use its actual base currency.
    The caller owns the voucher lock and transaction; this reader only observes.
    """
    row, amount = _declared_row(payment)
    require_accounts(SimpleNamespace(company=source.company, company_currency=company_currency),
        [dict(company=source.company, account=row.get('account'), account_currency=company_currency)],
        runtime, lock=True, code_prefix='advance_payment_exchange')
    return PaymentExchangeEvidence((payment.name, source.company, source.customer),
        tuple(row.get(field) for field in FIELDS), row.get('account'), amount, row)


def validate_identity(payment, evidence, *, source):
    if (type(evidence) is not PaymentExchangeEvidence or evidence.identity !=
            (payment.name, source.company, source.customer)):
        _fail('identity')
    row, amount = _declared_row(payment)
    if (evidence.declaration != tuple(row.get(field) for field in FIELDS)
            or evidence.amount != amount or evidence.account != row.get('account')):
        _fail('declaration')


def validate_vectors(evidence, observed, transaction_rate):
    if set(observed) != {evidence.account} or observed[evidence.account][0] != evidence.amount:
        _fail('ledger')
    native_value(float(evidence.amount)/float(transaction_rate), observed[evidence.account][1])
