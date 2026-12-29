"""Recorded Dunning fee budget, native/custom aliases and caller-owned locks.

Deductions are Company-currency movements. A negative deduction pays a fee;
its reversal restores the paid budget. A document label or current exchange
rate cannot attribute an older unlinked deduction to a particular Dunning.
"""

from dataclasses import dataclass
from decimal import Decimal, ROUND_HALF_UP, localcontext
from types import SimpleNamespace

from frappe.query_builder import Criterion

from zatca_erpgulf.ksa_compliance.advance_ledger_budget import AdvanceLedgerBudgetError, CENT, ZERO
from .advance_payment_collection import _amount, recorded_posting_date
from .account_master_custody import require_accounts


ALIASES = ('dunning', 'custom_zatca_dunning')


def money(value):
    try:
        return _amount(value)
    except AdvanceLedgerBudgetError:
        raise
    except (ArithmeticError, TypeError, ValueError):
        raise AdvanceLedgerBudgetError('receivable_dunning_fee_money') from None


def fields(runtime):
    meta = runtime.get_meta('Payment Entry Deduction')
    result = []
    for name in ALIASES:
        field = meta.get_field(name)
        if field is None: continue
        if (field.fieldtype, field.options) != ('Link', 'Dunning'):
            raise AdvanceLedgerBudgetError('receivable_dunning_fee_schema')
        result.append(name)
    return tuple(result)


def reference(row):
    raw = [row.get(name) for name in ALIASES if row.get(name) not in (None, '')]
    if any(type(value) is not str or not value.strip() for value in raw):
        raise AdvanceLedgerBudgetError('receivable_dunning_fee_alias')
    values = set(raw)
    if len(values) > 1:
        raise AdvanceLedgerBudgetError('receivable_dunning_fee_alias')
    return next(iter(values), None)


@dataclass(frozen=True, repr=False)
class FeeBudget:
    total_base: Decimal
    paid_base: Decimal
    remaining_base: Decimal
    remaining_document: Decimal
    rate: Decimal
    primary_field: str | None
    company_currency: str | None = None


def budget(document_amount, base_amount, rate, paid_amount, *, same_currency, field=None, company_currency=None):
    """Use saved valuation and actual paid base; never a new FX lookup."""
    try:
        return _budget(document_amount, base_amount, rate, paid_amount, same_currency=same_currency,
            field=field, company_currency=company_currency)
    except AdvanceLedgerBudgetError:
        raise
    except (ArithmeticError, TypeError, ValueError):
        raise AdvanceLedgerBudgetError('receivable_dunning_fee_money') from None


def _budget(document_amount, base_amount, rate, paid_amount, *, same_currency, field, company_currency):
    with localcontext() as context:
        context.prec = 160
        if isinstance(rate, bool) or not isinstance(rate, (str, int, float, Decimal)):
            raise AdvanceLedgerBudgetError('receivable_dunning_fee_rate')
        rate = Decimal(str(rate))
        if (not rate.is_finite() or rate <= 0 or len(rate.as_tuple().digits) > 64
                or abs(rate.as_tuple().exponent) > 64 or same_currency and rate != 1):
            raise AdvanceLedgerBudgetError('receivable_dunning_fee_rate')
        amount, base, paid = map(money, (document_amount, base_amount, paid_amount))
        if (min(amount, base, paid) < 0 or paid > base or
                (amount*rate).quantize(CENT, rounding=ROUND_HALF_UP) != base):
            raise AdvanceLedgerBudgetError('receivable_dunning_fee_budget')
        remaining = base-paid
        # Native16 quotes remaining Company-unit fees in the saved document
        # currency at its field precision. That quote is not a second paid
        # budget: preserve every base cent, including a nonrepresentable quote.
        # Native bank/FX/difference handling must still reconcile the new draft.
        current = (remaining/rate).quantize(CENT, rounding=ROUND_HALF_UP)
        return FeeBudget(base, paid, remaining, current, rate, field, company_currency)


def read(runtime, document, *, lock=False, exclude_payment=None):
    """Caller loads/locks the submitted Dunning before a destructive writer.

    Current reads under that lock include committed fee payments hidden by an
    older RR snapshot. The caller retains rollback/commit. Preview takes no
    locks; submit independently reloads and rechecks the budget.
    """
    company = runtime.qb.DocType('Company')
    owners = (runtime.qb.from_(company).select(company.default_currency)
        .where(company.name == document.company).run(as_dict=True))
    if len(owners) != 1 or not owners[0].default_currency:
        raise AdvanceLedgerBudgetError('receivable_dunning_fee_company')
    currency = owners[0].default_currency
    amount, base = money(document.get('dunning_amount')), money(document.get('base_dunning_amount'))
    if amount == base == 0:
        # No fee valuation/alias is consumed. Native banking still owns the
        # principal's currency/rate, including old fee-free Dunning controls.
        return FeeBudget(ZERO, ZERO, ZERO, ZERO, Decimal(1), None, currency)
    aliases = fields(runtime)
    initial = budget(amount, base, document.get('conversion_rate'), ZERO,
        same_currency=document.currency == currency, field=aliases[0] if aliases else None, company_currency=currency)
    if not base: return initial
    if not aliases:
        raise AdvanceLedgerBudgetError('receivable_dunning_fee_schema')
    require_accounts(SimpleNamespace(company=document.company, company_currency=currency),
        [dict(company=document.company, account=document.get('income_account'), account_currency=currency)],
        runtime, lock=lock, code_prefix='receivable_dunning_fee')
    deduction, payment, refs = (runtime.qb.DocType(name) for name in
        ('Payment Entry Deduction', 'Payment Entry', 'Payment Entry Reference'))
    linked = Criterion.any([deduction[name] == document.name for name in aliases])
    empty = Criterion.all([(deduction[name].isnull() | (deduction[name] == '')) for name in aliases])
    names = {row.get('sales_invoice') for row in document.get('overdue_payments') or ()}
    if any(type(name) is not str or not name for name in names):
        raise AdvanceLedgerBudgetError('receivable_dunning_fee_attribution')
    invoices = sorted(names)
    invoice_refs = runtime.qb.from_(refs).select(refs.parent).where(
        (refs.reference_doctype == 'Sales Invoice') & refs.reference_name.isin(invoices))
    all_refs = runtime.qb.from_(refs).select(refs.parent).where(refs.parent.isnotnull())
    # Unlinked historical income deductions with an eligible reference (or no
    # reference) are ambiguous resources, not assumed unpaid or already paid.
    unknown = (empty & (deduction.account == document.get('income_account')) &
        (payment.company == document.company) & (payment.party_type == 'Customer') &
        (payment.party == document.customer) &
        (payment.posting_date >= recorded_posting_date(document.posting_date)) &
        (payment.name.isin(invoice_refs) | payment.name.notin(all_refs)))
    query = (runtime.qb.from_(deduction).join(payment).on(payment.name == deduction.parent)
        .select(deduction.name, deduction.account, deduction.amount, payment.company,
            payment.party_type, payment.party, payment.payment_type, *(deduction[name] for name in aliases))
        .where((payment.docstatus == 1) & (linked | unknown)).orderby(deduction.name))
    if exclude_payment: query = query.where(payment.name != exclude_payment)
    if lock: query = query.for_update()
    rows = query.run(as_dict=True)
    paid, seen = ZERO, set()
    for row in rows:
        value = money(row.amount)
        if not value: continue
        if (not row.name or row.name in seen or reference(row) != document.name or
                (row.company, row.party_type, row.party, row.account) !=
                (document.company, 'Customer', document.customer, document.income_account) or
                (value < 0 and row.payment_type != 'Receive') or (value > 0 and row.payment_type != 'Pay')):
            raise AdvanceLedgerBudgetError('receivable_dunning_fee_attribution')
        seen.add(row.name)
        paid -= value
    return budget(amount, base, initial.rate, paid, same_currency=document.currency == currency,
        field=aliases[0], company_currency=currency)
