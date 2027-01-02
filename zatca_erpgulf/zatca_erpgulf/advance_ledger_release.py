"""Read attributed, posted GL before planning an advance accounting release.

No original is recalculated, no ledger is written, and no transaction ends here.
The caller holds the original advance locks. Old merged/untagged allocations
need explicit review; remarks or a fresh exchange-rate conversion are not proof.
"""

from collections import defaultdict
from dataclasses import dataclass
from decimal import Decimal, ROUND_HALF_UP
import re

from zatca_erpgulf.ksa_compliance.advance_ledger_budget import (
    AdvanceLedgerBudgetError, ComponentKey, LedgerMovement,
    plan_component_release, remaining_components, require_same_recorded_release, SettlementTarget,
    principal_offset_keys,
)
from zatca_erpgulf.ksa_compliance.advance_settlement_budget import (
    AllocationSettlement, join_settlement_parts, plan_funded_settlement,
)
from zatca_erpgulf.ksa_compliance.tax_components import TaxComponentError, observe_fiscal_component_totals
from .zatca_runtime import ADVANCE_DEDUCTION_CHILD_DOCTYPE, ADVANCE_DEDUCTION_TABLE_FIELD


REVIEW = (
    'The advance accounting components could not be reconciled with their recorded ledger. '
    'Review the original advance, allocations, returns and currency balances before posting.'
)
CENT = Decimal('0.01')
ZERO = Decimal('0.00')
STANDARD_DIMENSIONS = ('cost_center', 'project', 'finance_book')
RESERVED_DIMENSIONS = frozenset((
    'account', 'account_currency', 'company', 'voucher_no', 'voucher_type', 'voucher_detail_no',
    'party', 'party_type', 'against_voucher', 'against_voucher_type', 'transaction_currency',
    'debit', 'credit', 'debit_in_account_currency', 'credit_in_account_currency',
    'debit_in_transaction_currency', 'credit_in_transaction_currency', 'remarks',
))


def _money(value):
    amount = Decimal(str(value or 0))
    if (not amount.is_finite() or len(amount.as_tuple().digits) > 64
            or abs(amount.as_tuple().exponent) > 64
            or amount != amount.quantize(CENT, rounding=ROUND_HALF_UP)):
        raise AdvanceLedgerBudgetError('advance_recorded_money')
    return amount


def _total(doc):
    rounded = _money(doc.get('rounded_total'))
    return rounded if not int(doc.get('disable_rounded_total') or 0) and rounded else _money(doc.get('grand_total'))


def _declared_fiscal(source, *, sign=1):
    """Recorded principal uses explicit row roles, never Account-type guesses."""
    try:
        declared = observe_fiscal_component_totals(source, amount=_money, sign=sign)
    except TaxComponentError as error:
        raise AdvanceLedgerBudgetError('advance_recorded_components:'+error.code) from None
    return declared


def _dimensions(runtime):
    # Include disabled dimensions too: their recorded amounts are still owned.
    rows = runtime.get_all('Accounting Dimension', fields=['fieldname'], order_by='fieldname asc')
    names = [row.get('fieldname') for row in rows]
    if any(type(name) is not str for name in names):
        raise AdvanceLedgerBudgetError('advance_recorded_dimensions')
    fields = (*STANDARD_DIMENSIONS, *sorted(set(names) - set(STANDARD_DIMENSIONS)))
    meta = runtime.get_meta('GL Entry')
    if any(type(name) is not str or re.fullmatch('[a-z][a-z0-9_]*', name) is None
           or name in RESERVED_DIMENSIONS or not meta.has_field(name) for name in fields):
        raise AdvanceLedgerBudgetError('advance_recorded_dimensions')
    return fields


def _movement(row, role, dimensions):
    key = ComponentKey(role, row.get('account'), row.get('account_currency'),
        tuple((field, row.get(field) or None) for field in dimensions))
    return LedgerMovement(key, *(_money(row.get(debit)) - _money(row.get(credit)) for debit, credit in (
        ('debit', 'credit'), ('debit_in_account_currency', 'credit_in_account_currency'),
        ('debit_in_transaction_currency', 'credit_in_transaction_currency'))))


def _assert_totals(rows, *, net, vat, gross, direction=1):
    values = {role: sum((row.transaction for row in rows if row.key.role == role), ZERO)
        for role in ('income', 'vat', 'receivable')}
    if values != dict(income=net*direction, vat=vat*direction, receivable=-gross*direction):
        raise AdvanceLedgerBudgetError('advance_recorded_transaction_totals')
    if any(sum((getattr(row, field) for row in rows), ZERO) != 0 for field in ('base', 'transaction')):
        raise AdvanceLedgerBudgetError('advance_recorded_unbalanced')


def _role(row, source, income, taxes, rounding):
    if row.get('party_type') == 'Customer' and row.get('party') == source.customer and row.get('account') == source.debit_to:
        return 'receivable'
    if row.get('party') or row.get('party_type'):
        return None
    account = row.get('account')
    if account in income: return 'income'
    if account in taxes: return 'vat'
    if account in rounding: return 'rounding'
    return None


def _receivable_side(row, key, *, credit):
    """Preserve one recorded side, without an amount/rate reconstruction."""
    fields = ('credit', 'credit_in_account_currency', 'credit_in_transaction_currency') if credit else (
        'debit', 'debit_in_account_currency', 'debit_in_transaction_currency')
    values = tuple(_money(row.get(field)) for field in fields)
    if any(value < 0 for value in values):
        raise AdvanceLedgerBudgetError('advance_recorded_principal_ambiguous')
    sign = -1 if credit else 1
    return LedgerMovement(key, *(value*sign for value in values))


def _principal(rows, source, income, taxes, rounding, dimensions, *, credit=False):
    """Select issuance principal; cash/stock/write-off movements must net to0.

    Native merging can put principal debit and POS settlement credit in the
    SAME row. Preserve each recorded side instead of interpreting its net as
    principal. Its opposite settlement side remains with bank/cash/write-off rows.
    A direct advance credit note has the opposite principal direction. No entire
    paid receivable balance is mistaken for the original invoice's principal.
    """
    selected, other = [], []
    for row in rows:
        role = _role(row, source, income, taxes, rounding)
        if role == 'receivable':
            key = _movement(row, role, dimensions).key
            principal = _receivable_side(row, key, credit=credit)
            settlement = _receivable_side(row, key, credit=not credit)
            if principal.base or principal.account or principal.transaction:
                if (row.get('against_voucher_type'), row.get('against_voucher')) != ('Sales Invoice', source.name):
                    raise AdvanceLedgerBudgetError('advance_recorded_principal_reference')
                selected.append(principal)
            if settlement.base or settlement.account or settlement.transaction:
                other.append(settlement)
        else:
            (selected if role else other).append(_movement(row, role or 'rounding', dimensions))
    if any(sum((getattr(row, field) for row in other), ZERO) != 0 for field in ('base', 'transaction')):
        raise AdvanceLedgerBudgetError('advance_recorded_principal_ambiguous')
    return tuple(selected)


def _allocation(rows, detail, source, income, taxes, rounding, dimensions, *, verified_markers=()):
    selected = []
    for row in rows:
        # The caller independently checked both sides and later checks their
        # funding budget. Unrecognized or unpaired AR rows remain fiscal errors.
        if row.get('voucher_detail_no') in verified_markers:
            continue
        role = _role(row, source, income, taxes, rounding)
        if role == 'receivable':
            if (row.get('against_voucher_type'), row.get('against_voucher')) != ('Sales Invoice', source.name):
                continue
        elif row.get('voucher_detail_no') != detail['name']:
            continue
        if role is None:
            raise AdvanceLedgerBudgetError('advance_recorded_component_role')
        selected.append(_movement(row, role, dimensions))
    sign = -1 if detail['is_return'] else 1
    _assert_totals(selected, net=abs(_money(detail['allocated_taxable_amount'])),
        vat=abs(_money(detail['allocated_tax_amount'])), gross=abs(_money(detail['allocated_total_amount'])), direction=sign)
    return tuple(selected)


def read_component_release(runtime, doc, allocation, row_name, *, source, account_currency, require_posted=False):
    """Compatibility view of the same plan; this is not posting authorization."""
    return read_recorded_release(runtime, doc, allocation, row_name, source=source,
        account_currency=account_currency, require_posted=require_posted).movements


def _target_signature(info):
    return (info.get('parent_customer'), info.get('parent_currency'), info.get('parent_account'),
        bool(info.get('is_return')), info.get('return_against') or None, bool(info.get('update_outstanding_for_self')))


def _settlement_target(info, parents, *, account_currency, company_currency, transaction_currency):
    """Use actual submitted target headers, never the advance's AR as fallback."""
    target = info
    if info.get('is_return') and info.get('return_against') and not info.get('update_outstanding_for_self'):
        target = parents.get(info['return_against'])
        if target is None or target.get('is_return'):
            raise AdvanceLedgerBudgetError('advance_recorded_reversal_original')
        if info.get('parent_account') != target.get('parent_account'):
            # Native principal/refund also use the credit's account. Moving only
            # this pair cannot repair an unrelated change of return AR account.
            raise AdvanceLedgerBudgetError('advance_settlement_return_account')
    account = target.get('parent_account')
    if type(account) is not str or not account:
        raise AdvanceLedgerBudgetError('advance_settlement_target')
    currency = account_currency(account)
    if currency not in (company_currency, transaction_currency):
        raise AdvanceLedgerBudgetError('advance_settlement_account_bridge')
    return SettlementTarget(target['parent'], account, currency)


def read_recorded_release(runtime, doc, allocation, row_name, *, source, account_currency, require_posted=False):
    """Plan from current posted rows within the caller's advance-locked scope.

    Exact existing attributed postings are reused for a recheck/repost. New
    returns reverse the recorded original allocation, not a reconstruction from
    the advance's current item rows. The kernel conserves base/account/transaction
    components. Current Account currency must still agree with recorded currency.
    """
    dimensions = _dimensions(runtime)
    round_account = runtime.get_cached_value('Company', source.company, 'round_off_account')
    round_cost = runtime.get_cached_value('Company', source.company, 'round_off_cost_center')
    income = {item.get('income_account') for item in (source.get('items') or []) if _money(item.get('net_amount')) > 0}
    taxes = {tax.get('account_head') for tax in (source.get('taxes') or [])
        if _money(tax.get('tax_amount_after_discount_amount') if tax.get('tax_amount_after_discount_amount') is not None
            else tax.get('tax_amount')) > 0}
    declared = _declared_fiscal(source)
    if declared is not None:
        income.update(component.account for component in declared.components.components
            if component.role in ('Charge', 'Allowance') and component.amount)
        taxes = {component.account for component in declared.components.components
            if component.role == 'VAT' and component.amount}
    rounding = {round_account} - {None, ''}
    if not income or None in income or '' in income or income & taxes or (income | taxes) & rounding:
        raise AdvanceLedgerBudgetError('advance_recorded_component_role')
    if source.debit_to in income | taxes | rounding:
        raise AdvanceLedgerBudgetError('advance_recorded_component_role')
    details = runtime.db.sql(f'''
        select detail.name, detail.parent, parent_invoice.is_return, parent_invoice.return_against,
               parent_invoice.update_outstanding_for_self,
               parent_invoice.debit_to as parent_account, parent_invoice.customer as parent_customer,
               parent_invoice.currency as parent_currency,
               detail.allocated_total_amount, detail.allocated_taxable_amount, detail.allocated_tax_amount
          from `tab{ADVANCE_DEDUCTION_CHILD_DOCTYPE}` detail
          inner join `tabSales Invoice` parent_invoice on parent_invoice.name=detail.parent
         where detail.parenttype='Sales Invoice' and detail.parentfield=%s
           and detail.advance_invoice=%s and parent_invoice.company=%s and parent_invoice.docstatus=1
         order by detail.parent, detail.idx for update
    ''', [ADVANCE_DEDUCTION_TABLE_FIELD, source.name, source.company], as_dict=True)
    parents = {}
    for detail in details:
        if detail['parent'] in parents:
            raise AdvanceLedgerBudgetError('advance_recorded_allocation_ambiguous')
        if (detail.get('parent_customer'), detail.get('parent_currency')) != (source.customer, source.currency):
            raise AdvanceLedgerBudgetError('advance_settlement_target_identity')
        parents[detail['parent']] = detail
    requested = dict(parent=doc.name, parent_account=doc.debit_to, parent_customer=doc.customer,
        parent_currency=doc.currency, is_return=doc.get('is_return'), return_against=doc.get('return_against'),
        update_outstanding_for_self=doc.get('update_outstanding_for_self'))
    if doc.name in parents and _target_signature(parents[doc.name]) != _target_signature(requested):
        raise AdvanceLedgerBudgetError('advance_settlement_target_changed')
    target = _settlement_target(requested, parents, account_currency=account_currency,
        company_currency=doc.company_currency, transaction_currency=doc.currency)
    credits = runtime.db.sql('''
        select name, net_total, total_taxes_and_charges, grand_total, rounded_total, disable_rounded_total
          from `tabSales Invoice` where company=%s and docstatus=1 and is_return=1 and return_against=%s
         order by name for update
    ''', [source.company, source.name], as_dict=True)
    # Resolve exact submitted vouchers first. Avoid an OR/EXISTS ledger scan
    # that can lock unrelated advances and defeat independent submission.
    vouchers = [source.name, *sorted(({row['parent'] for row in details} |
        {row['name'] for row in credits}) - {source.name})]
    references = runtime.db.sql('''
        select distinct voucher_no from `tabGL Entry`
         where company=%s and voucher_type='Sales Invoice' and is_cancelled=0
           and account=%s and party_type='Customer' and party=%s
           and against_voucher_type='Sales Invoice' and against_voucher=%s and voucher_no!=%s
         order by voucher_no for update
    ''', [source.company, source.debit_to, source.customer, source.name, source.name], as_dict=True)
    if any(row['voucher_no'] not in vouchers for row in references):
        # A cancelled/draft/deleted parent or missing child cannot make a still
        # active receivable release disappear from the actual ledger budget.
        raise AdvanceLedgerBudgetError('advance_recorded_untracked_posting')
    from .advance_payment_collection import read_external_collections
    external = read_external_collections(runtime, source, company_currency=doc.company_currency,
        dimensions=dimensions, account_currency=account_currency, round_account=round_account)
    entries = runtime.db.sql(f'''
        select entry.* from `tabGL Entry` entry
          inner join `tabSales Invoice` parent_invoice on parent_invoice.name=entry.voucher_no
         where entry.voucher_type='Sales Invoice' and entry.company=%s and entry.is_cancelled=0
           and parent_invoice.company=%s and parent_invoice.docstatus=1
           and entry.voucher_no in ({','.join(['%s'] * len(vouchers))})
         order by entry.voucher_no, entry.name for update
    ''', [source.company, source.company, *vouchers], as_dict=True)
    by_voucher = defaultdict(list)
    for row in entries:
        if row.get('transaction_currency') != source.currency:
            raise AdvanceLedgerBudgetError('advance_recorded_transaction_currency')
        by_voucher[row['voucher_no']].append(row)
    original = _principal(by_voucher[source.name], source, income, taxes, rounding, dimensions)
    pool = tuple(row.negate() for row in original)
    offsets = principal_offset_keys(pool, {component.account for component in declared.components.components
        if component.role == 'Allowance' and component.amount}) if declared is not None else frozenset()
    _assert_totals(pool, net=declared.net if declared is not None else _money(source.net_total),
        vat=declared.vat if declared is not None else _money(source.total_taxes_and_charges), gross=_total(source))
    from .advance_collection_evidence import (
        observe_own_voucher_collection, observe_settlement_pair, settlement_marker,
        fiscal_release_marker,
    )
    from .issuing_reads import read_issuing_doc
    collection_sources = [source]
    for credit in credits:
        saved = read_issuing_doc(runtime, 'Sales Invoice', credit['name'], for_update=True)
        if (saved.name, saved.get('docstatus'), saved.get('company'), saved.get('customer'),
                saved.get('currency'), saved.get('is_return'), saved.get('return_against')) != (
                credit['name'], 1, source.company, source.customer, source.currency, 1, source.name):
            raise AdvanceLedgerBudgetError('advance_settlement_source')
        collection_sources.append(saved)
    collections = tuple(observe_own_voucher_collection(item, by_voucher[item.name],
        company_currency=doc.company_currency, dimensions=dimensions, account_currency=account_currency,
        forbidden_accounts=income | taxes | rounding) for item in collection_sources) + external
    if any(item.unattributed or item.declaration == ('native_change',) for item in collections):
        raise AdvanceLedgerBudgetError('advance_settlement_unattributed_collection')
    resources = join_settlement_parts(*(item.parts for item in collections))
    used, current = [], None
    allocations, settlement_history = {}, []
    for detail in details:
        if detail['parent'] in allocations:
            raise AdvanceLedgerBudgetError('advance_recorded_allocation_ambiguous')
        if detail['parent'] == doc.name and not by_voucher[doc.name]:
            if detail['name'] != row_name:
                raise AdvanceLedgerBudgetError('advance_recorded_allocation_identity')
            # The native on-submit caller has saved this child but has not yet
            # inserted any GL. Its new release is planned from other postings.
            continue
        posted = by_voucher[detail['parent']]
        # Bind the return's native target using the submitted parent flags, not
        # the current invoice's flags or an operational Paid display status.
        saved_target = _settlement_target(detail, parents, account_currency=account_currency,
            company_currency=doc.company_currency, transaction_currency=doc.currency)
        parts = observe_settlement_pair(posted, detail_name=detail['name'], voucher_name=detail['parent'],
            source=source, target_name=saved_target.name, target_account=saved_target.account,
            company_currency=doc.company_currency, dimensions=dimensions, account_currency=account_currency)
        markers = tuple(settlement_marker(detail['name'], kind) for kind in ('cash', 'write_off'))
        observed = _allocation(posted, detail, source, income, taxes, rounding, dimensions,
            verified_markers=markers)
        fiscal_ar = [row for row in posted if _role(row, source, income, taxes, rounding) == 'receivable'
            and (row.get('against_voucher_type'), row.get('against_voucher')) == ('Sales Invoice', source.name)
            and row.get('voucher_detail_no') not in markers]
        attributed = bool(fiscal_ar) and all(row.get('voucher_detail_no') == fiscal_release_marker(detail['name'])
            for row in fiscal_ar)
        settlement_history.append(AllocationSettlement(detail['name'], detail['parent'], bool(detail['is_return']),
            detail['return_against'] or None, abs(_money(detail['allocated_total_amount'])), parts, attributed))
        allocations[detail['parent']] = (detail, observed)
        if detail['parent'] == doc.name:
            if detail['name'] != row_name:
                raise AdvanceLedgerBudgetError('advance_recorded_allocation_identity')
            current = observed
        else:
            used.extend(observed)
    for credit in credits:
        if credit['name'] in allocations:
            raise AdvanceLedgerBudgetError('advance_recorded_allocation_ambiguous')
        observed = _principal(by_voucher[credit['name']], source, income, taxes, rounding, dimensions, credit=True)
        saved = next(item for item in collection_sources if item.name == credit['name'])
        credit_fiscal = _declared_fiscal(saved, sign=-1)
        _assert_totals(observed, net=credit_fiscal.net if credit_fiscal is not None else abs(_money(credit['net_total'])),
            vat=credit_fiscal.vat if credit_fiscal is not None else abs(_money(credit['total_taxes_and_charges'])),
            gross=abs(_total(saved if credit_fiscal is not None else credit)))
        used.extend(observed)
    direction = -1 if doc.get('is_return') else 1
    # A return cannot legitimize unrelated overdrawn historical fiscal releases.
    # Validate the whole original pool before narrowing to the returned final.
    global_remaining = remaining_components(pool, (*used, *(current or ())), company_currency=doc.company_currency,
        transaction_currency=doc.currency, principal_offsets=offsets)
    if direction == -1:
        original_allocation = allocations.get(doc.get('return_against'))
        if original_allocation is None or original_allocation[0]['is_return']:
            raise AdvanceLedgerBudgetError('advance_recorded_reversal_original')
        pool = tuple(row.negate() for row in original_allocation[1])
        used = [row for detail, rows in allocations.values()
            if detail['is_return'] and detail['return_against'] == doc.return_against and detail['parent'] != doc.name
            for row in rows]
    for row in (*pool, *used, *(current or ())):
        if account_currency(row.key.account) != row.key.currency:
            raise AdvanceLedgerBudgetError('advance_recorded_account_currency_changed')
    currencies = dict(company_currency=doc.company_currency, transaction_currency=doc.currency,
        direction=direction, principal_offsets=offsets)
    amounts = dict(net=abs(_money(allocation['allocated_taxable_amount'])),
        vat=abs(_money(allocation['allocated_tax_amount'])), gross=abs(_money(allocation['allocated_total_amount'])))
    if current is not None:
        _assert_totals(current, **amounts, direction=direction)
        remaining_components(pool, (*used, *current), **currencies)
        movements = current
    else:
        if require_posted:
            raise AdvanceLedgerBudgetError('advance_recorded_current_missing')
        rounding_key = (ComponentKey('rounding', round_account, doc.company_currency,
            tuple((field, round_cost if field == 'cost_center' else doc.get(field) or None) for field in dimensions))
            if round_account and account_currency(round_account) == doc.company_currency else None)
        movements = plan_component_release(pool, used, **amounts, **currencies, rounding_key=rounding_key)
    settlements = plan_funded_settlement(resources, tuple(settlement_history), detail_name=row_name,
        voucher_name=doc.name, gross=amounts['gross'], is_return=direction == -1,
        return_against=doc.get('return_against') or None,
        company_currency=doc.company_currency, transaction_currency=doc.currency,
        fiscal_capacity=_total(source)-sum((abs(_total(credit)) for credit in credits), ZERO),
        fiscal_remaining=-sum((row.transaction for row in global_remaining if row.key.role == 'receivable'), ZERO))
    return RecordedReleasePlan(source.name, row_name, movements, collections, settlements, target)


@dataclass(frozen=True, repr=False)
class RecordedReleasePlan:
    """Request-local expected posting, not persisted metadata or an API token."""
    advance_invoice: str
    row_name: str
    movements: tuple[LedgerMovement, ...]
    collections: tuple = ()
    settlements: tuple = ()
    settlement_target: SettlementTarget | None = None


def verify_posted_releases(runtime, doc):
    """Reject native redistribution or a bypass before the caller can commit.

    In particular native cost-center distribution must not redistribute already
    recorded historical leaf components. The caller retains rollback ownership.
    No source amount/GL/counter is repaired, and no transaction is ended here.
    """
    from erpnext.accounts.utils import get_account_currency
    from .issuing_reads import read_issuing_doc
    rows = [row for row in (doc.get(ADVANCE_DEDUCTION_TABLE_FIELD) or []) if _money(row.get('allocated_total_amount'))]
    plans = getattr(getattr(doc, 'flags', None), 'zatca_advance_ledger_plan', None)
    if type(plans) is not tuple or len(plans) != len(rows):
        raise AdvanceLedgerBudgetError('advance_recorded_plan_missing')
    by_name = {row.name: row for row in rows}
    if len(by_name) != len(rows):
        raise AdvanceLedgerBudgetError('advance_recorded_allocation_identity')
    for plan in plans:
        if type(plan) is not RecordedReleasePlan or plan.row_name not in by_name:
            raise AdvanceLedgerBudgetError('advance_recorded_plan_missing')
        row = by_name[plan.row_name]
        if row.get('advance_invoice') != plan.advance_invoice:
            raise AdvanceLedgerBudgetError('advance_recorded_allocation_identity')
        allocation = {field: row.get(field) for field in
            ('allocated_taxable_amount', 'allocated_tax_amount', 'allocated_total_amount')}
        source = read_issuing_doc(runtime, 'Sales Invoice', plan.advance_invoice, for_update=True)
        actual = read_recorded_release(runtime, doc, allocation, plan.row_name, source=source,
            account_currency=get_account_currency, require_posted=True)
        require_same_recorded_release(plan.movements, actual.movements)
        if plan.collections != actual.collections:
            raise AdvanceLedgerBudgetError('advance_recorded_collection_changed')
        if plan.settlement_target != actual.settlement_target:
            raise AdvanceLedgerBudgetError('advance_settlement_target_changed')
        for kind in ('cash', 'write_off'):
            require_same_recorded_release(
                tuple(row for part in plan.settlements if part.kind == kind for row in part.movements),
                tuple(row for part in actual.settlements if part.kind == kind for row in part.movements))


def finalize_posted_releases(runtime, doc):
    """Verify all actual releases before refreshing their stored native balances."""
    verify_posted_releases(runtime, doc)
    from .advance_outstanding import refresh_verified_outstanding
    refresh_verified_outstanding(runtime, doc)
