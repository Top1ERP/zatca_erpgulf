"""Current Dunning payment construction through the original native caller.

Only its source view/party-account/total services are privately bound. Native
bank, currency, reference, amount and draft construction remain native. Saved
Dunning money never changes; fee ownership persists in the native/custom alias.
"""

from collections import defaultdict
from decimal import localcontext

import frappe
from frappe import _
from erpnext.accounts.doctype.payment_entry import payment_entry as native

from zatca_erpgulf.ksa_compliance.advance_ledger_budget import AdvanceLedgerBudgetError, ZERO
from . import receivable_dunning_claim as claims, receivable_dunning_fee as fees
from .account_master_custody import require_accounts
from .receivable_dunning_fee import money as _amount
from .native_callables import NativeServices, bind_native_callable
from .template_vat_source import fail_declared_vat
from .zatca_runtime import supports_advance_deduction_schema


REVIEW = 'Review the current Dunning invoice balances and fee payments before creating or submitting a Payment Entry.'


class _CurrentClaim:
    """Transient native read view; original source methods retain their owner."""
    def __init__(self, source, claim, budget):
        self.source, self.claim, self.budget = source, claim, budget
        self.overdue_payments = [frappe._dict(row, outstanding=float(row['outstanding'])) for row in claim.rows]
        self.company_currency = budget.company_currency
        # Native15 reads this amount directly into Company-unit deductions.
        # The total service below independently uses remaining document units.
        self.dunning_amount = float(budget.remaining_base)
        self.base_dunning_amount = float(budget.remaining_base)

    def get(self, name, default=None):
        return self.__dict__[name] if name in self.__dict__ else self.source.get(name, default)

    def __getattr__(self, name):
        return getattr(self.source, name)

    def get_unpaid_overdue_payments(self):
        return [(row, row.outstanding) for row in self.overdue_payments]

    def get_unpaid_base_dunning_amount(self): return float(self.budget.remaining_base)
    def get_unpaid_dunning_amount(self): return float(self.budget.remaining_document)


def _source(name, *, lock=False):
    if type(name) is not str or not 0 < len(name) <= 140 or name.strip() != name:
        raise AdvanceLedgerBudgetError('receivable_dunning_payment_source')
    frappe.has_permission('Dunning', 'read', name, throw=True)
    document = frappe.get_doc('Dunning', name, **({'for_update': True} if lock else {}))
    if (document.get('doctype'), document.get('name'), document.get('docstatus')) != ('Dunning', name, 1):
        raise AdvanceLedgerBudgetError('receivable_dunning_payment_state')
    frappe.has_permission('Customer', 'read', document.customer, throw=True)
    return document


def _construct(dt, dn, options):
    state = {}
    def get_doc(*args, **kwargs):
        if args[:2] != ('Dunning', dn): return frappe.get_doc(*args, **kwargs)
        if state: raise AdvanceLedgerBudgetError('receivable_dunning_payment_source')
        source = _source(dn)
        claim = claims.principal(source)
        if source.get('status') == 'Resolved':
            raise AdvanceLedgerBudgetError('receivable_dunning_payment_resolved')
        budget = fees.read(frappe, source)
        total = claim.principal+budget.remaining_document
        if total <= 0 or options.get('party_type') not in (None, 'Customer') or options.get('payment_type') not in (None, 'Receive'):
            raise AdvanceLedgerBudgetError('receivable_dunning_payment_scope')
        if options.get('party_amount') is not None and _amount(options['party_amount']) != total:
            raise AdvanceLedgerBudgetError('receivable_dunning_payment_amount')
        view = _CurrentClaim(source, claim, budget)
        state.update(view=view, total=total)
        return view
    def account(dt, dn, doc, party_type):
        if doc is not state.get('view') or party_type != 'Customer':
            raise AdvanceLedgerBudgetError('receivable_dunning_payment_scope')
        require_accounts(doc, [dict(company=doc.company, account=doc.claim.account, account_currency=doc.currency)],
            frappe, code_prefix='receivable_dunning_payment')
        return doc.claim.account
    def total(party_amount, dt, party_account_currency, doc):
        if doc is not state.get('view') or party_account_currency != doc.currency:
            raise AdvanceLedgerBudgetError('receivable_dunning_payment_currency')
        return float(state['total']), float(state['total'])
    function = bind_native_callable(native.get_payment_entry, frappe=NativeServices(frappe, get_doc=get_doc),
        set_party_account=account, set_grand_total_and_outstanding_amount=total)
    result = function(dt, dn, **options)
    view = state.get('view')
    if view is None or (result.get('doctype'), result.get('docstatus')) != ('Payment Entry', 0):
        raise AdvanceLedgerBudgetError('receivable_dunning_payment_source')
    # Native/custom service changes may not retarget a proved source claim.
    # Bank amounts/rates remain native; the Customer side must retain its
    # original invoice account, document units and complete current claim.
    if ((result.get('company'), result.get('party_type'), result.get('party'),
            result.get('payment_type'), result.get('paid_from'), result.get('paid_from_account_currency')) !=
            (view.source.company, 'Customer', view.source.customer, 'Receive', view.claim.account, view.currency)
            or _amount(result.get('paid_amount')) != state['total']):
        raise AdvanceLedgerBudgetError('receivable_dunning_payment_scope')
    actual, expected = defaultdict(lambda: ZERO), defaultdict(lambda: ZERO)
    for row in view.claim.rows: expected[row['sales_invoice'], row['payment_term']] += row['outstanding']
    for row in result.get('references') or ():
        if row.get('reference_doctype') != 'Sales Invoice':
            raise AdvanceLedgerBudgetError('receivable_dunning_payment_reference')
        actual[row.get('reference_name'), row.get('payment_term')] += _amount(row.get('allocated_amount'))
    if dict(actual) != dict(expected):
        raise AdvanceLedgerBudgetError('receivable_dunning_payment_reference')
    candidates = [row for row in result.get('deductions') or () if
        (row.get('account'), row.get('cost_center'), _amount(row.get('amount'))) ==
        (view.source.get('income_account'), view.source.get('cost_center'), -view.budget.remaining_base)]
    if view.budget.remaining_base:
        if len(candidates) != 1:
            raise AdvanceLedgerBudgetError('receivable_dunning_payment_fee')
        candidates[0][view.budget.primary_field] = view.source.name
    elif candidates:
        # Native15 appends its zero fee row; it represents no accounting leg.
        result.set('deductions', [row for row in result.get('deductions') if row not in candidates])
    return result


@frappe.whitelist()
def get_payment_entry(dt, dn, **options):
    if dt != 'Dunning' or not supports_advance_deduction_schema():
        return native.get_payment_entry(dt, dn, **options)
    frappe.has_permission('Payment Entry', 'create', throw=True)
    try:
        with localcontext() as context:
            context.prec = 160
            return _construct(dt, dn, options)
    except AdvanceLedgerBudgetError as error:
        fail_declared_vat(frappe, _, 'receivable_dunning_payment', REVIEW, error.code)


def validate_fees(payment, *, lock=False):
    """Recheck attributed fee budgets; before_submit holds the source locks.

    Client aliases are references, never capabilities. Native permissions and
    submit/cancel/transaction handling remain with the Payment Entry lifecycle.
    """
    rows = payment.get('deductions') or ()
    if not any(row.get(field) not in (None, '') for row in rows for field in fees.ALIASES):
        return
    if not supports_advance_deduction_schema():
        return  # Keep the constructor's native fallback on partial schemas.
    selected = defaultdict(list)
    try:
        for row in rows:
            name = fees.reference(row)
            if name: selected[name].append(row)
        if not selected: return
        if any(_amount(row.get('amount')) for rows in selected.values() for row in rows):
            try:
                _amount(payment.get('unallocated_amount'))
            except AdvanceLedgerBudgetError:
                # Native base/FX division can create an unallocated Customer
                # fraction below the recorded cent contract even at zero
                # difference. A fee budget cannot authorize that extra leg.
                raise AdvanceLedgerBudgetError('receivable_dunning_payment_unallocated_precision') from None
        aliases = fees.fields(frappe)
        for name in sorted(selected):
            source = _source(name, lock=lock)
            if (payment.get('company'), payment.get('party_type'), payment.get('party')) != (
                    source.company, 'Customer', source.customer):
                raise AdvanceLedgerBudgetError('receivable_dunning_fee_scope')
            budget = fees.read(frappe, source, lock=lock, exclude_payment=payment.get('name'))
            amount = ZERO
            for row in selected[name]:
                if (row.get('account') != source.get('income_account') or
                        any(row.get(field) and field not in aliases for field in fees.ALIASES)):
                    raise AdvanceLedgerBudgetError('receivable_dunning_fee_scope')
                value = _amount(row.get('amount'))
                if (value < 0 and payment.get('payment_type') != 'Receive' or
                        value > 0 and payment.get('payment_type') != 'Pay'):
                    raise AdvanceLedgerBudgetError('receivable_dunning_fee_direction')
                amount -= value
            if amount > 0 and source.get('status') == 'Resolved':
                raise AdvanceLedgerBudgetError('receivable_dunning_payment_resolved')
            if not 0 <= budget.paid_base+amount <= budget.total_base:
                raise AdvanceLedgerBudgetError('receivable_dunning_fee_budget')
    except AdvanceLedgerBudgetError as error:
        fail_declared_vat(frappe, _, 'receivable_dunning_payment', REVIEW, error.code)


def restore_fee_links(payment):
    """Restore only a cancelled original's unchanged fee-row identity on amend.

    Native16 deliberately marks Dunning links no_copy. A generic copy grants no
    new fee claim. A native amendment can retain its original ownership after
    read permission, cancelled-parent/party and row-index/account checks. The
    later fee guard independently rechecks today's budget; no paid state copies.
    """
    name = payment.get('amended_from')
    if not name: return
    if not supports_advance_deduction_schema(): return
    try:
        if type(name) is not str or name == payment.get('name'):
            raise AdvanceLedgerBudgetError('receivable_dunning_fee_amendment')
        frappe.has_permission('Payment Entry', 'read', name, throw=True)
        original = frappe.get_doc('Payment Entry', name)
        indexed = {}
        for row in original.get('deductions') or ():
            owner = fees.reference(row)
            if not owner or not _amount(row.get('amount')): continue
            index = row.get('idx')
            if type(index) is not int or index <= 0 or index in indexed:
                raise AdvanceLedgerBudgetError('receivable_dunning_fee_amendment')
            indexed[index] = row
        if not indexed: return
        if ((original.get('doctype'), original.get('name'), original.get('docstatus')) != ('Payment Entry', name, 2)
                or any(original.get(field) != payment.get(field) for field in ('company', 'party_type', 'party'))):
            raise AdvanceLedgerBudgetError('receivable_dunning_fee_amendment')
        aliases, staged = fees.fields(frappe), []
        if not aliases:
            raise AdvanceLedgerBudgetError('receivable_dunning_fee_schema')
        owners = defaultdict(set)
        for prior in indexed.values(): owners[prior.get('account')].add(fees.reference(prior))
        for row in payment.get('deductions') or ():
            if not fees.reference(row) and len(owners[row.get('account')]) > 1:
                # no_copy erased the owner; row order cannot distinguish two
                # original Dunning sources sharing the same income account.
                raise AdvanceLedgerBudgetError('receivable_dunning_fee_amendment')
            prior = indexed.get(row.get('idx'))
            if prior is None:
                if not fees.reference(row) and any(row.get('account') == old.get('account') for old in indexed.values()):
                    raise AdvanceLedgerBudgetError('receivable_dunning_fee_amendment')
                continue
            owner = fees.reference(prior)
            if row.get('account') != prior.get('account') or fees.reference(row) not in (None, owner):
                raise AdvanceLedgerBudgetError('receivable_dunning_fee_amendment')
            staged.append((row, owner))
        for row, owner in staged: row[aliases[0]] = owner
    except AdvanceLedgerBudgetError as error:
        fail_declared_vat(frappe, _, 'receivable_dunning_payment', REVIEW, error.code)
