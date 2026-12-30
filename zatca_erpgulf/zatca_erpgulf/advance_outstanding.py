"""Refresh verified advance targets from current, matching GL/payment ledgers.

Native POS defers PLE outstanding updates and refreshes only its own target.
An old REPEATABLE READ snapshot can also hide another committed allocation.
Use locked current rows for every affected target; never end the caller's
transaction or manufacture a payment, exchange journal or tolerance adjustment.
"""

from collections import defaultdict
from decimal import localcontext

from zatca_erpgulf.ksa_compliance.advance_ledger_budget import AdvanceLedgerBudgetError, ZERO
from .advance_collection_evidence import native_return_target
from .advance_ledger_release import _money
from .issuing_reads import read_issuing_doc


def _shape(rows, *, payment, company, account, currency):
    result = defaultdict(lambda: (ZERO, ZERO))
    for row in rows:
        if (row.get('company'), row.get('account'), row.get('account_currency')) != (company, account, currency):
            raise AdvanceLedgerBudgetError('advance_outstanding_identity')
        if payment:
            if row.get('account_type') != 'Receivable' or row.get('docstatus') != 1:
                raise AdvanceLedgerBudgetError('advance_outstanding_identity')
            values = _money(row.get('amount')), _money(row.get('amount_in_account_currency'))
        else:
            values = (_money(row.get('debit'))-_money(row.get('credit')),
                _money(row.get('debit_in_account_currency'))-_money(row.get('credit_in_account_currency')))
        key = tuple(row.get(field) or None for field in ('voucher_type', 'voucher_no', 'voucher_detail_no',
            'cost_center', 'project', 'finance_book'))
        if not key[0] or not key[1]:
            raise AdvanceLedgerBudgetError('advance_outstanding_identity')
        previous = result[key]
        result[key] = tuple(a+b for a, b in zip(previous, values))
    return {key: values for key, values in result.items() if any(values)}


def _current_outstanding(runtime, doc, reference, account, currency, *, source=None, account_currency=None):
    gl = runtime.db.sql('''
        select entry.* from `tabGL Entry` entry
         where entry.account=%s and entry.party_type='Customer' and entry.party=%s
           and entry.against_voucher_type='Sales Invoice' and entry.against_voucher=%s
           and entry.is_cancelled=0 order by entry.name for update
    ''', [account, doc.customer, reference], as_dict=True)
    ple = runtime.db.sql('''
        select entry.* from `tabPayment Ledger Entry` entry
         where entry.account=%s and entry.party_type='Customer' and entry.party=%s
           and entry.against_voucher_type='Sales Invoice' and entry.against_voucher_no=%s
           and entry.delinked=0 order by entry.name for update
    ''', [account, doc.customer, reference], as_dict=True)
    identities = dict(company=doc.company, account=account, currency=currency)
    actual = _shape(ple, payment=True, **identities)
    expected = _shape(gl, payment=False, **identities)
    if expected != actual and source is not None and account_currency is not None:
        from .reconciled_payment_collection import reconcile_outstanding_shape
        expected = reconcile_outstanding_shape(runtime, source, expected,
            company_currency=doc.company_currency, account_currency=account_currency)
    if expected != actual:
        raise AdvanceLedgerBudgetError('advance_outstanding_projection_changed')
    return sum((values[1] for values in actual.values()), ZERO)


def refresh_verified_outstanding(runtime, doc):
    """Internal finalizer: the caller must first verify every posted release.

    Finish all ledger/document checks before updating a header. Native dunning,
    status and notification services retain their normal responsibilities. An
    unchanged stored balance needs no duplicate update/notification. Any error
    leaves rollback ownership with the native caller, including earlier writes.
    """
    from erpnext.accounts.utils import get_account_currency
    from erpnext.accounts.doctype.dunning.dunning import update_linked_dunnings
    with localcontext() as context:
        context.prec = 160
        plans = doc.flags.zatca_advance_ledger_plan
        targets = {plan.advance_invoice for plan in plans} | {native_return_target(doc)}
        prepared = []
        for reference in sorted(targets):
            target = doc if reference == doc.name else read_issuing_doc(runtime, 'Sales Invoice', reference, for_update=True)
            if (target.get('docstatus'), target.get('company'), target.get('customer'), target.get('currency')) != (
                    1, doc.company, doc.customer, doc.currency):
                raise AdvanceLedgerBudgetError('advance_outstanding_identity')
            account, currency = target.debit_to, get_account_currency(target.debit_to)
            if (currency not in (doc.company_currency, doc.currency)
                    or runtime.get_cached_value('Account', account, 'account_type') != 'Receivable'):
                raise AdvanceLedgerBudgetError('advance_outstanding_account_scope')
            if reference == native_return_target(doc) and any(
                    plan.settlement_target is None
                    or (plan.settlement_target.name, plan.settlement_target.account, plan.settlement_target.currency)
                        != (reference, account, currency) for plan in plans):
                raise AdvanceLedgerBudgetError('advance_outstanding_account_scope')
            expected = _current_outstanding(runtime, doc, reference, account, currency,
                source=target, account_currency=get_account_currency)
            previous = target.get('outstanding_amount')
            if expected != _money(previous):
                prepared.append((target, previous, expected))
        for target, previous, expected in prepared:
            amount = float(expected)  # Native Currency API boundary; no FX recalculation.
            target.outstanding_amount = amount
            runtime.db.set_value('Sales Invoice', target.name, 'outstanding_amount', amount)
            update_linked_dunnings(target, previous)
            target.set_status(update=True)
            target.notify_update()
