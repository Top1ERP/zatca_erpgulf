"""Read a complete declared component fiscal frame without repairing ERP money.

The caller supplies scoped master reads. No framework, SQL, write, transport,
tax calculation, FX conversion or role inference belongs here. Native item nets
already contain distributed invoice discounts. Document adjustments retain
their own saved amount, declared VAT account/category/rate and reason.
"""

from collections import defaultdict
from dataclasses import dataclass, replace
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP, localcontext

from .account_tax_rates import AccountTaxRateError, index_item_account_rates
from .invoice_currency import InvoiceCurrencyError, bind_invoice_currency
from .item_template_mode import ItemTemplateModeError, item_template_mode
from .item_vat_selection import VatSelectionError, select_declared_vat
from .native_rounding import RoundingSourceError, rounding_disabled
from .tax_components import ROLE_FIELD, TaxComponentError, observe_tax_components
from .vat_math import vat_from_group
from .vat_classification import CATEGORIES, REASON_CATEGORIES
from .component_price_presentation import ComponentPriceError, prepare_component_price
from .component_discount_source import (
    BeforeDiscountTax, ComponentDiscountError, observe_component_discount,
)
from .component_compound_basis import COMPOUND_KINDS, CompoundBasisError, compound_rate_accounts
from .component_allocation import (
    ALLOCATION_FIELD, BY_ITEM_VAT, ComponentAllocationError, allocation_mode, allocate_item_vat_groups,
    reconcile_allocation_ties,
)

ZERO, CENT = Decimal('0.00'), Decimal('.01')
VAT_RATE_FIELD = 'custom_zatca_vat_rate'
VAT_ACCOUNT_FIELD = 'custom_zatca_vat_account'
REVIEW = 'The declared VAT, charges and allowances do not have a reconciled financial XML representation. Review their amounts, tax categories and rates.'
DECLARATION_FIELDS = (ROLE_FIELD, 'custom_zatca_tax_category', VAT_RATE_FIELD,
    VAT_ACCOUNT_FIELD, 'custom_exemption_reason_code', ALLOCATION_FIELD, 'is_tax_withholding_account')


class ComponentFinancialError(ValueError):
    """Only a static English code, never invoice/account/master payloads."""

    def __init__(self, code):
        self.code = code
        super().__init__(code)


def number(raw):
    if isinstance(raw, bool) or not isinstance(raw, (str, int, float, Decimal)) or len(str(raw)) > 160:
        raise ComponentFinancialError('financial_tax_component_number')
    try:
        value = Decimal(str(raw))
        if value.is_finite() and len(value.as_tuple().digits) <= 64 and abs(value.as_tuple().exponent) <= 64:
            return value
    except InvalidOperation:
        pass
    raise ComponentFinancialError('financial_tax_component_number')


def money(raw):
    value = number(raw)
    if value != value.quantize(CENT):
        raise ComponentFinancialError('financial_tax_component_precision')
    return value


def flag(raw):
    if raw in (None, ''):
        return False
    if type(raw) is bool:
        return raw
    value = number(raw)
    if value not in (0, 1):
        raise ComponentFinancialError('financial_tax_component_flag')
    return value == 1


def _classification(source, rate, outside_scope_text):
    category, reason = source.get('custom_zatca_tax_category'), source.get('custom_exemption_reason_code')
    if (not isinstance(category, str) or category not in CATEGORIES or rate < 0 or rate > 100 or rate != rate.quantize(CENT)
            or category == 'Standard' and rate <= 0
            or category != 'Standard' and (rate != 0 or not isinstance(reason, str) or not reason.strip())):
        raise ComponentFinancialError('financial_tax_component_classification')
    code = CATEGORIES[category]
    if (code != 'S' and REASON_CATEGORIES.get(reason) != code
            or code == 'O' and (not isinstance(outside_scope_text, str) or not outside_scope_text.strip())):
        raise ComponentFinancialError('financial_tax_component_exemption')
    return category, CATEGORIES[category], None if category == 'Standard' else reason


@dataclass(frozen=True, repr=False)
class ComponentLine:
    item: object
    identity: str
    account: str
    category: str
    code: str
    reason: str | None
    rate: Decimal
    net: Decimal
    qty: Decimal
    price: Decimal
    gross_price: Decimal | None = None


@dataclass(frozen=True, repr=False)
class DocumentAdjustment:
    identity: str
    account: str
    role: str
    amount: Decimal
    category: str
    code: str
    rate: Decimal
    reason: str | None
    description: str


@dataclass(frozen=True, repr=False)
class ComponentFinancials:
    lines: tuple
    adjustments: tuple
    breakdown: tuple
    line_net: Decimal
    net: Decimal
    vat: Decimal
    accounting_vat: Decimal
    charges: Decimal
    allowances: Decimal
    rounding: Decimal
    source_payable_adjustment: Decimal = ZERO
    prepaid: Decimal = ZERO


def has_document_adjustments(doc):
    """Physical opt-in discovery without consuming legacy source getters."""
    values = doc if isinstance(doc, dict) else getattr(doc, '__dict__', {})
    taxes = values.get('taxes')
    return isinstance(taxes, (list, tuple)) and any(
        (row if isinstance(row, dict) else getattr(row, '__dict__', {})).get(ROLE_FIELD)
        in ('Charge', 'Allowance') for row in taxes)


def prepare_component_financials(doc, *, read_doc, allow_pending_details=False):
    """None keeps legacy/all-VAT builders; explicit adjustments require proof.

    Native row/account/cumulative observations and fiscal category/rate sums
    qualify independently. A matching grand total cannot hide a VAT difference.
    Source-owned before/after windows can explain a bounded payable adjustment;
    unproved residuals stay held and VAT is never repaired. Advance settlement/reference
    and nominal/nontrade modes retain their separate engineering boundaries.
    """
    # Opt-in discovery inspects physically supplied values, like the existing
    # Item Tax Template selector. No legacy getter/master/read-order changes
    # are introduced merely because this optional source contract exists.
    if not has_document_adjustments(doc):
        return None
    with localcontext() as context:
        context.prec = 160
        try:
            return _prepare(doc, read_doc, allow_pending_details=allow_pending_details)
        except TaxComponentError as error:
            raise ComponentFinancialError('financial_tax_components:'+error.code) from None
        except (ComponentAllocationError, ComponentPriceError, ComponentDiscountError, CompoundBasisError) as error:
            raise ComponentFinancialError(error.code) from None
        except (AccountTaxRateError, InvoiceCurrencyError,
                ItemTemplateModeError, VatSelectionError, RoundingSourceError) as error:
            raise ComponentFinancialError('financial_tax_component_source:'+str(error)) from None


def _prepare(doc, read_doc, *, allow_pending_details=False):
    sign = -1 if flag(doc.get('is_return')) else 1
    components = observe_tax_components(doc, amount=money, sign=sign, include_accounting=True)
    nontrade = (doc.get('apply_discount_on') == 'Grand Total'
        and money(doc.get('discount_amount') or 0) != 0 and flag(doc.get('is_cash_or_non_trade_discount')))
    if flag(doc.get('custom_zatca_nominal_invoice')) or nontrade or doc.get('custom_advances_copy'):
        raise ComponentFinancialError('financial_tax_component_special_transaction')
    prepaid = _direct_prepayment(doc, sign)
    company = read_doc('Company', doc.company)
    bind_invoice_currency(doc.currency, company.get('default_currency'), invoice_override=doc.get('company_currency'))
    show_discount = flag(company.get('custom_submit_line_item_discount_to_zatca'))
    needs_original = show_discount or (doc.get('apply_discount_on') == 'Grand Total'
        and money(doc.get('discount_amount') or 0) != 0) or any(
            flag(row.get('included_in_print_rate')) for row in doc.taxes)
    tax_by_id = {row.get('name'): row for row in doc.taxes}
    component_modes = {row.identity: allocation_mode(tax_by_id[row.identity])
        for row in components.components if row.role != 'VAT'}
    uses_item_allocation = BY_ITEM_VAT in component_modes.values()
    vat_rows = {row.account: tax_by_id[row.identity] for row in components.components if row.role == 'VAT'}
    if len(vat_rows) != sum(row.role == 'VAT' for row in components.components) or any(
            row.account in vat_rows for row in components.components if row.role != 'VAT'):
        raise ComponentFinancialError('financial_tax_component_account_collision')
    component_rate_accounts = {row.account for row in components.components
        if row.role != 'VAT' and component_modes[row.identity] == BY_ITEM_VAT
        and tax_by_id[row.identity].get('charge_type') in ('On Net Total', 'On Item Quantity')}
    included_accounts = {row.get('account_head') for row in doc.taxes
        if needs_original and flag(row.get('included_in_print_rate')) and row.get('charge_type') != 'Actual'}
    compound_accounts = compound_rate_accounts(doc, [row.identity for row in components.components
        if row.role != 'VAT' and component_modes[row.identity] == BY_ITEM_VAT
        and tax_by_id[row.identity].get('charge_type') in COMPOUND_KINDS])
    signed_accounts = component_rate_accounts | ((included_accounts|compound_accounts)-set(vat_rows))
    # One physical identity/rate index serves all consumed VAT and component
    # rates; do not rebuild the complete item/tax graph for each fee row.
    native = index_item_account_rates(doc, rate_accounts=set(vat_rows)|component_rate_accounts|included_accounts|compound_accounts,
        signed_accounts=signed_accounts, allow_pending_details=allow_pending_details)
    original = observe_component_discount(doc, components, native, number=number, money=money, flag=flag) if needs_original else None
    has_template = item_template_mode(doc.get('items'))
    masters = {}
    def read(dt, name):
        key = dt, name
        if key not in masters:
            masters[key] = read_doc(dt, name)
        return masters[key]
    component_accounts = frozenset(component.account for component in components.components)
    for account in dict.fromkeys(component.account for component in components.components):
        if read('Account', account).get('company') != doc.company:
            raise ComponentFinancialError('financial_tax_component_account_company')
    source = doc
    if not has_template:
        name = doc.get('taxes_and_charges')
        if not name and doc.get('doctype') == 'POS Invoice' and doc.get('pos_profile'):
            name = read('POS Profile', doc.pos_profile).get('taxes_and_charges')
        template = read('Sales Taxes and Charges Template', name) if name else None
        source = {field: doc.get(field) or (template.get(field) if template is not None else None)
            for field in ('custom_zatca_tax_category', 'custom_exemption_reason_code')}
    invoice_source = source
    lines, identities = [], set()
    for item in doc.items:
        identity = str(item.get('idx'))
        if not identity.isdecimal() or int(identity) <= 0 or identity in identities:
            raise ComponentFinancialError('financial_tax_component_line_identity')
        identities.add(identity)
        if has_template:
            source = read('Item Tax Template', item.item_tax_template)
            if source.get('company') != doc.company:
                raise ComponentFinancialError('financial_tax_component_template_company')
            rows = source.get('taxes') or []
            if any(row.get('tax_type') not in component_accounts for row in rows):
                raise ComponentFinancialError('financial_tax_component_template_account')
            # Explicit invoice roles explain active non-VAT template companions.
            # The existing VAT selector still owns the remaining VAT-only view.
            selected_view = dict(company=source.get('company'), custom_zatca_vat_account=source.get(VAT_ACCOUNT_FIELD),
                taxes=[row for row in rows if row.get('tax_type') in vat_rows])
            selection = select_declared_vat(selected_view, company=doc.company)
            selected = [selection.row] if selection is not None else selected_view['taxes']
            if len(selected) != 1:
                raise ComponentFinancialError('financial_tax_component_line_account')
            account, rate = selected[0].get('tax_type'), number(selected[0].get('tax_rate'))
        else:
            account = item.get(VAT_ACCOUNT_FIELD) if uses_item_allocation else None
            if account in (None, ''):
                if len(vat_rows) != 1:
                    raise ComponentFinancialError('financial_tax_component_line_account')
                account = next(iter(vat_rows))
            if not isinstance(account, str) or account not in vat_rows:
                raise ComponentFinancialError('financial_tax_component_line_account')
            rate = native.rate(item, account)
            # A row category explicitly selects that row's complete source;
            # otherwise the invoice/template source keeps its own reason.
            source = item if uses_item_allocation and item.get('custom_zatca_tax_category') not in (None, '') else invoice_source
        for other in vat_rows:
            if not native.applicable(item, other):
                if other == account:
                    raise ComponentFinancialError('financial_tax_component_not_applicable')
            elif native.rate(item, other) != (rate if other == account else ZERO):
                raise ComponentFinancialError('financial_tax_component_line_rate')
        category, code, reason = _classification(source, rate, doc.get('custom_exemption_reason'))
        net, qty = money(item.get('net_amount'))*sign, number(item.get('qty'))*sign
        if net < 0 or qty <= 0 or doc.currency == 'SAR' and money(item.get('base_net_amount'))*sign != net:
            raise ComponentFinancialError('financial_tax_component_line_direction')
        price = (net/qty).quantize(Decimal('.000000000001'), rounding=ROUND_HALF_UP)
        if (price*qty).quantize(CENT, rounding=ROUND_HALF_UP) != net:
            raise ComponentFinancialError('financial_tax_component_unit_price')
        gross = None
        if show_discount:
            presentation = prepare_component_price(item, net=net, qty=qty, sign=sign, number=number, money=money,
                original=original.items[item.get('name')])
            price, gross = presentation.net, presentation.gross
        lines.append(ComponentLine(item, identity, account, category, code, reason, rate, net, qty, price, gross))
    adjustments, breakdown = _prepare_vat_frame(doc, components, tax_by_id,
        component_modes, vat_rows, native, lines, sign)
    if original is not None and original.original_components is not None:
        # Grand Total retains original tax_amount. Its original account/group
        # VAT must qualify through the same proof as the current fiscal frame.
        before_lines = [replace(line, net=original.items[line.item.get('name')].net_before) for line in lines]
        before_rows = {name: BeforeDiscountTax(row) for name, row in tax_by_id.items()}
        before_vat = {account: before_rows[row.get('name')] for account, row in vat_rows.items()}
        _prepare_vat_frame(doc, original.original_components, before_rows,
            component_modes, before_vat, native, before_lines, sign)
    line_net = sum((line.net for line in lines), ZERO)
    net = line_net+components.charges-components.allowances
    source_adjustment = original.payable_adjustment if original is not None else ZERO
    if (line_net != money(doc.get('net_total'))*sign or net < 0
            or net+components.vat+source_adjustment != money(doc.get('grand_total'))*sign):
        raise ComponentFinancialError('financial_tax_component_document_totals')
    disabled = rounding_disabled(doc, flag=flag, amount=number)
    rounding = source_adjustment + (ZERO if disabled else money(doc.get('rounding_adjustment'))*sign)
    if not disabled and net+components.vat+rounding != money(doc.get('rounded_total'))*sign:
        raise ComponentFinancialError('financial_tax_component_rounded_total')
    if prepaid > net+components.vat or net+components.vat-prepaid+rounding < 0:
        raise ComponentFinancialError('financial_tax_component_prepayment_total')
    return ComponentFinancials(tuple(lines), tuple(adjustments), breakdown, line_net, net,
        components.vat, components.accounting_vat, components.charges, components.allowances, rounding,
        source_adjustment, prepaid=prepaid)


def _direct_prepayment(doc, sign):
    """Observe complete saved allocation money, not collection or acceptance.

    This representation cannot establish source schema, custody or collection.
    Public generation retains a contract hold until those proofs compose.
    No item or VAT amount is reduced here. POS/copied advances keep their hold.
    """
    prepaid, seen = ZERO, set()
    for row in doc.get('custom_zatca_advance_deduction_details') or []:
        total = money(row.get('allocated_total_amount') or 0)*sign
        if not total:
            continue
        if doc.get('doctype') != 'Sales Invoice':
            raise ComponentFinancialError('financial_tax_component_special_transaction')
        identity = row.get('advance_invoice')
        if not isinstance(identity, str) or not identity.strip() or identity in seen:
            raise ComponentFinancialError('financial_tax_component_prepayment_identity')
        seen.add(identity)
        net, vat = (money(row.get(field) or 0)*sign for field in
            ('allocated_taxable_amount', 'allocated_tax_amount'))
        if min(total, net, vat) < 0 or net+vat != total:
            raise ComponentFinancialError('financial_tax_component_prepayment_amount')
        prepaid += total
    return prepaid


def _prepare_vat_frame(doc, components, tax_by_id, component_modes, vat_rows, native, lines, sign):
    """Reconcile a source-owned current or retained-before fiscal VAT frame.

    Category/account ownership is already bound on lines. Both windows use
    this same allocation and account/group proof, without rerendering a past
    invoice, rereading masters or replacing stored ERP amounts.
    """
    account_bases, fiscal_bases, fiscal_reasons = defaultdict(lambda: ZERO), defaultdict(lambda: ZERO), {}
    def add(account, category, code, rate, reason, net):
        key = code, rate, reason
        if (code, rate) in fiscal_reasons and fiscal_reasons[code, rate] != reason:
            raise ComponentFinancialError('financial_tax_component_exemption_conflict')
        fiscal_reasons[code, rate] = reason
        fiscal_bases[key] += net
        account_bases[account, category, rate, reason] += net
    for line in lines:
        add(line.account, line.category, line.code, line.rate, line.reason, line.net)
    adjustments, allocation_plans = [], []
    for component in components.components:
        if component.role == 'VAT':
            continue
        row = tax_by_id[component.identity]
        if component_modes[component.identity] == BY_ITEM_VAT:
            description = row.get('description')
            if not isinstance(description, str) or not description.strip() or len(description) > 1024:
                raise ComponentFinancialError('financial_tax_component_adjustment_identity')
            if doc.currency == 'SAR' and component.accounting_amount != component.amount:
                raise ComponentFinancialError('financial_tax_component_accounting_amount')
            plan = allocate_item_vat_groups(doc, row, component, lines,
                number=number, money=money, returned=sign == -1, native_rates=native, tax_rows=tax_by_id)
            allocation_plans.append((len(adjustments), plan))
            for line, allocated in zip(plan.groups, plan.amounts):
                adjustments.append(DocumentAdjustment(component.identity, line.account, component.role,
                    allocated, line.category, line.code, line.rate, line.reason, description))
                add(line.account, line.category, line.code, line.rate, line.reason,
                    allocated*(-1 if component.role == 'Allowance' else 1))
            continue
        rate = number(row.get(VAT_RATE_FIELD))
        category, code, reason = _classification(row, rate, doc.get('custom_exemption_reason'))
        account, description = row.get(VAT_ACCOUNT_FIELD), row.get('description')
        if (not isinstance(account, str) or account not in vat_rows or not isinstance(description, str)
                or not description.strip() or len(description) > 1024):
            raise ComponentFinancialError('financial_tax_component_adjustment_identity')
        if doc.currency == 'SAR' and component.accounting_amount != component.amount:
            raise ComponentFinancialError('financial_tax_component_accounting_amount')
        adjustments.append(DocumentAdjustment(component.identity, account, component.role,
            component.amount, category, code, rate, reason, description))
        add(account, category, code, rate, reason, component.amount*(-1 if component.role == 'Allowance' else 1))
    if allocation_plans:
        preferred = tuple(adjustments)
        source_accounts = {account: money(row.get('tax_amount_after_discount_amount'))*sign
            for account, row in vat_rows.items()}
        def candidate_frame(candidate):
            account_frame, fiscal_frame = dict(account_bases), dict(fiscal_bases)
            for before, after in zip(preferred, candidate):
                delta = (after.amount-before.amount)*(-1 if after.role == 'Allowance' else 1)
                account_frame[after.account, after.category, after.rate, after.reason] += delta
                fiscal_frame[after.code, after.rate, after.reason] += delta
            return account_frame, fiscal_frame
        def matches_vat(candidate):
            account_frame, fiscal_frame = candidate_frame(candidate)
            expected = dict.fromkeys(vat_rows, ZERO)
            for (account, _category, rate, _reason), base in account_frame.items():
                if base < 0:
                    return False
                expected[account] += vat_from_group(base, rate)
            return (expected == source_accounts and all(base >= 0 for base in fiscal_frame.values())
                and sum((vat_from_group(base, key[1]) for key, base in fiscal_frame.items()), ZERO) == components.vat)
        selected = reconcile_allocation_ties(allocation_plans, preferred, matches_vat)
        if selected is None:
            raise ComponentFinancialError('financial_tax_component_allocation_reconciliation')
        adjustments = list(selected)
        account_bases, fiscal_bases = candidate_frame(selected)
    # KSA XML v1.2 BR-O-13 is a document-allowance rule. Do not replace it
    # with a blanket ban on every mixed outside-scope charge or line.
    if any(key[0] == 'O' for key in fiscal_bases) and any(
            row.role == 'Allowance' and row.code != 'O' for row in adjustments):
        raise ComponentFinancialError('financial_tax_component_outside_scope_allowance')
    expected_accounts = dict.fromkeys(vat_rows, ZERO)
    for (account, _category, rate, _reason), base in account_bases.items():
        if base < 0:
            raise ComponentFinancialError('financial_tax_component_negative_base')
        expected_accounts[account] += vat_from_group(base, rate)
    for account, row in vat_rows.items():
        if money(row.get('tax_amount_after_discount_amount'))*sign != expected_accounts[account]:
            raise ComponentFinancialError('financial_tax_component_account_vat')
    breakdown = tuple((code, rate, reason, base, vat_from_group(base, rate))
        for (code, rate, reason), base in fiscal_bases.items())
    if any(row[3] < 0 for row in breakdown) or sum((row[4] for row in breakdown), ZERO) != components.vat:
        raise ComponentFinancialError('financial_tax_component_group_vat')
    if doc.currency == 'SAR' and components.accounting_vat != components.vat:
        raise ComponentFinancialError('financial_tax_component_accounting_vat')
    return tuple(adjustments), breakdown
