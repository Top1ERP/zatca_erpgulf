"""Compare generated fiscal amounts with their source, without repairing either.

No framework, SQL, issuer, signature, file or transport operation belongs here.
The caller supplies the already authorized source/Company and observed templates.
This is financial admission, not XSD/SDK, signature or authority acceptance.
"""

from collections import defaultdict
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP, localcontext
from types import SimpleNamespace

from zatca_erpgulf.ksa_compliance.account_tax_rates import AccountTaxRateError, has_item_account_overrides, index_item_account_rates
from zatca_erpgulf.ksa_compliance.declared_vat_scope import VatScopeError, reconcile_vat_accounts
from zatca_erpgulf.ksa_compliance.item_vat_selection import VatSelectionError, select_declared_vat
from zatca_erpgulf.ksa_compliance.native_rounding import RoundingSourceError, rounding_disabled
from zatca_erpgulf.ksa_compliance.vat_math import vat_from_group
from zatca_erpgulf.ksa_compliance.discount_payable_rounding import discount_payable_adjustment
from zatca_erpgulf.ksa_compliance.tax_components import TaxComponentError, observe_tax_components, observe_fiscal_component_totals
from zatca_erpgulf.ksa_compliance.component_financials import ComponentFinancialError, prepare_component_financials, has_document_adjustments
from zatca_erpgulf.ksa_compliance.money_apportionment import apportion_money
from .artifact_evidence import ArtifactEvidenceError, NS, parse_diagnostic_xml


ZERO = Decimal('0.00')
CATEGORIES = {'Standard': 'S', 'Zero Rated': 'Z', 'Exempted': 'E',
    'Services outside scope of tax / Not subject to VAT': 'O'}
ADVANCE_REFERENCE_REVIEW = (
    'The advance payment reference does not match the saved advance invoice VAT groups. '
    'Review the advance allocation and tax sources.'
)


class FinancialXMLValidationError(ValueError):
    def __init__(self, issues):
        self.issues = tuple(dict.fromkeys(issues))
        super().__init__('; '.join(self.issues))


def number(value):
    if isinstance(value, bool) or value is None or not isinstance(value, (str, int, float, Decimal)):
        raise FinancialXMLValidationError(('financial_source_number',))
    try:
        result = Decimal(str(value))
        if result.is_finite() and len(result.as_tuple().digits) <= 64 and abs(result.as_tuple().exponent) <= 64:
            return result
    except InvalidOperation:
        pass
    raise FinancialXMLValidationError(('financial_source_number',))


def q2(value):
    return number(value).quantize(Decimal('.01'), rounding=ROUND_HALF_UP)


def flag(value):
    """Native checkbox semantics, separate from a monetary numeric reader."""
    if value in (None, ''):
        return False
    if type(value) is bool:
        return value
    parsed = number(value)
    if parsed not in (0, 1):
        raise FinancialXMLValidationError(('financial_source_flag',))
    return parsed == 1


def one(node, path, *, optional=False):
    found = node.findall(path, NS)
    if not found and optional:
        return None
    if len(found) != 1:
        raise FinancialXMLValidationError(('financial_xml_structure:' + path,))
    return found[0]


def text(node, path):
    value = one(node, path)
    if len(value) or not (value.text or '').strip():
        raise FinancialXMLValidationError(('financial_xml_text:' + path,))
    return value.text.strip()


def money(node, path, currency, *, optional=False, price=False):
    value = one(node, path, optional=optional)
    if value is None:
        return ZERO
    if len(value) or value.get('currencyID') != currency:
        raise FinancialXMLValidationError(('financial_xml_currency:' + path,))
    result = number(value.text)
    if result != (result.quantize(Decimal('.000000000001')) if price else q2(result)):
        raise FinancialXMLValidationError(('financial_xml_amount_scale:' + path,))
    return result


def _validate_price_discount(line, net_price, currency, *, identity, match):
    """Check unit-price presentation independently of line/document discounts.

    BG-29's discount is already reflected in BT-146. Subtracting it again from
    the line net would double-count the saved discount. Existing POS emitters
    use price precision here, not the two-decimal document allowance scale.
    Gross price is optional; when present it must explain the net unit price.
    Price-level charges need their own source/presentation contract and remain
    outside this discount-only admission profile.
    """
    adjustments = line.findall('cac:Price/cac:AllowanceCharge', NS)
    if len(adjustments) > 1:
        raise FinancialXMLValidationError(('financial_price_discount_cardinality',))
    if not adjustments:
        return
    adjustment = adjustments[0]
    if text(adjustment, 'cbc:ChargeIndicator') != 'false':
        raise FinancialXMLValidationError(('financial_price_discount_indicator',))
    discount = money(adjustment, 'cbc:Amount', currency, price=True)
    if discount < 0:
        raise FinancialXMLValidationError(('financial_price_discount_direction',))
    if one(adjustment, 'cbc:BaseAmount', optional=True) is not None:
        gross = money(adjustment, 'cbc:BaseAmount', currency, price=True)
        if gross < 0:
            raise FinancialXMLValidationError(('financial_price_discount_direction',))
        match('financial_price_discount_equation:' + identity, gross-discount, net_price)


def category(node, path):
    value = one(node, path)
    return text(value, 'cbc:ID'), number(text(value, 'cbc:Percent'))


def _source_lines(doc, read_template, issues, *, component_financials=None):
    """Use declared roles and exact native item/account pairs; never sum rates."""
    items, taxes = doc.get('items') or [], doc.get('taxes') or []
    if not items or not taxes:
        raise FinancialXMLValidationError(('financial_source_empty',))
    try:
        components = observe_tax_components(doc, amount=q2,
            sign=-1 if flag(doc.get('is_return')) else 1)
    except TaxComponentError as error:
        raise FinancialXMLValidationError(('financial_tax_components:'+error.code,)) from None
    if components is not None and any(row.role != 'VAT' for row in components.components):
        try:
            prepared = component_financials or prepare_component_financials(doc, read_doc=read_template)
        except ComponentFinancialError as error:
            raise FinancialXMLValidationError((error.code,)) from None
        if prepared is None:
            raise FinancialXMLValidationError(('financial_tax_component_source_view',))
        return prepared.lines
    accounts = {}
    for tax in taxes:
        account = tax.get('account_head')
        if (not isinstance(account, str) or not account or account in accounts
                or tax.get('charge_type') != 'On Net Total'
                or tax.get('add_deduct_tax') not in (None, '', 'Add')):
            raise FinancialXMLValidationError(('financial_vat_roles',))
        accounts[account] = tax
    has_template = [bool(item.get('item_tax_template')) for item in items]
    if any(has_template) != all(has_template) or len(accounts) > 1 and not all(has_template):
        raise FinancialXMLValidationError(('financial_vat_roles',))
    # The canonical v16 invoice-template fallback deliberately permits an empty
    # detail table for one account. Other complete/partial tables use the strict
    # physical-reference reader; a partial table cannot fall through to v15.
    empty_default = doc.get('item_wise_tax_details') == [] and len(accounts) == 1
    try:
        if empty_default:
            if any(has_item_account_overrides(item) for item in items):
                raise AccountTaxRateError('financial_empty_details_with_overrides')
            # A local read view represents only the existing empty-table/default
            # branch. No source table or stored item override is modified.
            default_view = SimpleNamespace(get=lambda key, default=None:
                None if key == 'item_wise_tax_details' else doc.get(key, default))
            native = index_item_account_rates(default_view)
        else:
            native = index_item_account_rates(doc)
    except AccountTaxRateError as error:
        raise FinancialXMLValidationError(('financial_native_rate:' + str(error),)) from None
    templates, rows, identifiers = {}, [], set()
    net_field = 'base_net_amount' if doc.currency == 'SAR' else 'net_amount'
    invoice_source = doc
    if not any(has_template):
        template_name = doc.get('taxes_and_charges')
        if not template_name and doc.get('doctype') == 'POS Invoice' and doc.get('pos_profile'):
            template_name = read_template('POS Profile', doc.pos_profile).get('taxes_and_charges')
        template = read_template('Sales Taxes and Charges Template', template_name) if template_name else None
        values = {field: doc.get(field) or (template.get(field) if template is not None else None)
            for field in ('custom_zatca_tax_category', 'custom_exemption_reason_code')}
        invoice_source = SimpleNamespace(get=lambda field: values.get(field))
    for item in items:
        identity = str(item.get('idx'))
        if not identity.isdecimal() or int(identity) <= 0 or identity in identifiers:
            raise FinancialXMLValidationError(('financial_source_line_identity',))
        identifiers.add(identity)
        if all(has_template):
            name = item.item_tax_template
            if name not in templates:
                templates[name] = read_template('Item Tax Template', name)
            source = templates[name]
            try:
                selection = select_declared_vat(source, company=doc.company)
            except VatSelectionError as error:
                raise FinancialXMLValidationError(('financial_vat_selection:' + str(error),)) from None
            selected = [selection.row] if selection is not None else source.get('taxes') or []
            if len(selected) != 1 or selected[0].get('tax_type') not in accounts:
                raise FinancialXMLValidationError(('financial_vat_roles',))
            account, rate = selected[0].tax_type, number(selected[0].tax_rate)
        else:
            source = invoice_source
            account, tax = next(iter(accounts.items()))
            try:
                rate = number(tax.get('rate')) if native is None else native.rate(item, account)
            except AccountTaxRateError as error:
                raise FinancialXMLValidationError(('financial_native_rate:' + str(error),)) from None
        code = CATEGORIES.get(source.get('custom_zatca_tax_category'))
        reason = source.get('custom_exemption_reason_code')
        if not code or rate < 0 or code == 'S' and rate <= 0 or code != 'S' and (rate != 0 or not reason):
            issues.append('financial_source_category:' + identity)
        if native is not None:
            for other in accounts:
                if not native.applicable(item, other):
                    if other == account:
                        issues.append('financial_native_not_applicable:' + identity)
                    continue
                expected = rate if other == account else ZERO
                if native.rate(item, other) != expected:
                    issues.append('financial_native_rate_mismatch:' + identity)
        net, qty = number(item.get(net_field)), number(item.get('qty'))
        sign = -1 if flag(doc.get('is_return')) else 1
        if net * sign < 0 or qty * sign <= 0:
            issues.append('financial_source_line_sign:' + identity)
        rows.append(SimpleNamespace(item=item, identity=identity, account=account, category=source.get('custom_zatca_tax_category'),
            code=code, reason=reason if code != 'S' else None, rate=rate, net=abs(q2(net)), qty=abs(qty)))
    try:
        reconcile_vat_accounts(doc, rows, accounts, Decimal(-1 if flag(doc.get('is_return')) else 1),
            quantize=q2, amount=lambda source, field: q2(source.get(field)), native_rates=native)
    except VatScopeError as error:
        issues.append('financial_account_reconciliation:' + error.code)
    return rows


@dataclass(frozen=True)
class AdvanceReferenceGroup:
    code: str
    rate: Decimal
    reason: str | None
    net: Decimal
    tax: Decimal
    reason_text: str | None = None


def advance_source_totals(advance):
    """Read saved fiscal headers without consulting today's historical masters."""
    try:
        declared = observe_fiscal_component_totals(advance, amount=q2, sign=1)
    except TaxComponentError as error:
        raise FinancialXMLValidationError(('financial_reference_components:'+error.code,)) from None
    if declared is not None:
        return declared.net, declared.vat
    return q2(advance.get('net_total')), q2(advance.get('total_taxes_and_charges'))


def advance_reference_groups(doc, advance, allocation, *, read_template, declared_source=None):
    """Use declared original groups, never rounded allocation tax/net as a rate.

    Split the saved allocation net by original group nets using largest
    remainders. VAT must then agree with both declared rates and the saved
    allocation tax. Disagreement requires review, not a new rate or amount.
    The framework caller checks the advance marker and owns saved-source reads.
    """
    with localcontext() as context:
        context.prec = 160
        if (advance.get('name') != allocation.get('advance_invoice')
                or number(advance.get('docstatus')) != 1 or flag(advance.get('is_return'))
                or any(not doc.get(field) or advance.get(field) != doc.get(field)
                       for field in ('company', 'customer', 'currency'))
                or advance.get('company_currency') not in (None, '', 'SAR')):
            raise FinancialXMLValidationError(('financial_reference_original',))
        issues = []
        groups, texts = {}, {}
        expected_net, expected_tax = advance_source_totals(advance)
        if declared_source is None:
            if has_document_adjustments(advance):
                # Final item nets omit document adjustments and current masters
                # cannot establish the historical groups of an issued advance.
                raise FinancialXMLValidationError(('financial_reference_components_original_required',))
            sources = _source_lines(advance, read_template, issues)
        else:
            from .advance_reference_source import AdvanceReferenceSource
            if (type(declared_source) is not AdvanceReferenceSource
                    or declared_source.invoice_id != advance.name or declared_source.currency != advance.currency
                    or declared_source.net != expected_net or declared_source.tax != expected_tax):
                raise FinancialXMLValidationError(('financial_reference_original_binding',))
            sources = declared_source.groups
        for source in sources:
            if source.rate != q2(source.rate):
                issues.append('financial_reference_rate_scale')
            key = source.code, source.rate, source.reason
            groups[key] = groups.get(key, ZERO) + source.net
            texts[key] = getattr(source, 'reason_text', None)
        source_net = sum(groups.values(), ZERO)
        source_tax = (sum((row.tax for row in declared_source.groups), ZERO) if declared_source is not None
                      else sum((vat_from_group(net, key[1]) for key, net in groups.items()), ZERO))
        if source_net <= 0 or source_net != expected_net or source_tax != expected_tax:
            issues.append('financial_reference_original_totals')
        net, tax, gross = (abs(q2(allocation.get(field))) for field in
            ('allocated_taxable_amount', 'allocated_tax_amount', 'allocated_total_amount'))
        if net > source_net or tax > source_tax or net + tax != gross:
            issues.append('financial_reference_allocation_totals')
        if issues:
            raise FinancialXMLValidationError(issues)
        keys = list(groups)
        nets = apportion_money(net, [groups[key] for key in keys])
        result = tuple(AdvanceReferenceGroup(*key, amount, vat_from_group(amount, key[1]), texts[key])
            for key, amount in zip(keys, nets) if amount or net == 0)
        if sum((group.tax for group in result), ZERO) != tax:
            raise FinancialXMLValidationError(('financial_reference_allocation_vat',))
        return result


def validate_financial_xml(content, doc, *, company_currency, read_template, read_advance=None, read_reference_source=None):
    """Validate complete source/line/group/document money, preserving exact bytes.

    Nominal documents use their saved fiscal valuation and ordinary totals;
    the transaction flag never supplies a discount or a missing valuation. Returns
    use the existing positive fiscal representation. Prepayment reference lines
    are separate zero-money lines, never added to source item/VAT amounts.
    """
    with localcontext() as context:
        context.prec = 160
        try:
            return _validate(content, doc, company_currency, read_template, read_advance, read_reference_source)
        except (AccountTaxRateError, RoundingSourceError, InvalidOperation) as error:
            raise FinancialXMLValidationError(('financial_source_context:' + type(error).__name__,)) from None


def _validate(content, doc, company_currency, read_template, read_advance, read_reference_source):
    try:
        root = parse_diagnostic_xml(content)
    except ArtifactEvidenceError as error:
        raise FinancialXMLValidationError(('financial_xml_parse:' + error.code,)) from None
    if company_currency != 'SAR' or doc.get('company_currency') not in (None, '', company_currency):
        raise FinancialXMLValidationError(('financial_company_currency',))
    currency = doc.get('currency')
    if text(root, 'cbc:DocumentCurrencyCode') != currency or text(root, 'cbc:TaxCurrencyCode') != 'SAR':
        raise FinancialXMLValidationError(('financial_document_currency',))
    issues = []
    def match(code, observed, expected):
        if observed != expected:
            issues.append(code + ': XML=' + str(observed) + '; source=' + str(expected))
    try:
        component_financials = prepare_component_financials(doc, read_doc=read_template)
    except ComponentFinancialError as error:
        raise FinancialXMLValidationError((error.code,)) from None
    sources = _source_lines(doc, read_template, issues, component_financials=component_financials)
    normal, references, seen = {}, [], set()
    for line in root.findall('cac:InvoiceLine', NS):
        identity = text(line, 'cbc:ID')
        if identity in seen:
            raise FinancialXMLValidationError(('financial_xml_duplicate_line',))
        seen.add(identity)
        reference = one(line, 'cac:DocumentReference', optional=True)
        if reference is not None:
            if text(reference, 'cbc:DocumentTypeCode') != '386':
                raise FinancialXMLValidationError(('financial_reference_type',))
            references.append(line)
        else:
            normal[identity] = line
    if set(normal) != {source.identity for source in sources}:
        raise FinancialXMLValidationError(('financial_xml_source_lines',))
    bases = defaultdict(lambda: ZERO)
    for source in sources:
        line = normal[source.identity]
        net = money(line, 'cbc:LineExtensionAmount', currency)
        match('financial_line_net:' + source.identity, net, source.net)
        match('financial_line_quantity:' + source.identity, number(text(line, 'cbc:InvoicedQuantity')), source.qty)
        match('financial_line_unit:' + source.identity,
            one(line, 'cbc:InvoicedQuantity').get('unitCode'), str(source.item.get('uom')))
        price = money(line, 'cac:Price/cbc:PriceAmount', currency, price=True)
        base_node = one(line, 'cac:Price/cbc:BaseQuantity', optional=True)
        base_quantity = number(base_node.text) if base_node is not None else Decimal(1)
        if base_quantity <= 0 or price < 0:
            raise FinancialXMLValidationError(('financial_line_price',))
        _validate_price_discount(line, price, currency, identity=source.identity, match=match)
        if component_financials is not None and source.gross_price is not None:
            match('financial_component_price:' + source.identity, price, source.price)
            if base_node is None:
                raise FinancialXMLValidationError(('financial_component_price_base_quantity',))
            match('financial_component_price_base_quantity:' + source.identity, base_quantity, Decimal(1))
            discount_node = one(line, 'cac:Price/cac:AllowanceCharge', optional=True)
            expected_discount = source.gross_price-source.price
            if expected_discount:
                if discount_node is None:
                    raise FinancialXMLValidationError(('financial_component_price_discount_missing',))
                match('financial_component_price_discount:' + source.identity,
                    money(discount_node, 'cbc:Amount', currency, price=True), expected_discount)
                match('financial_component_price_gross:' + source.identity,
                    money(discount_node, 'cbc:BaseAmount', currency, price=True), source.gross_price)
            elif discount_node is not None:
                raise FinancialXMLValidationError(('financial_component_price_discount_unexpected',))
        line_adjustment = ZERO
        for adjustment in line.findall('cac:AllowanceCharge', NS):
            indicator = text(adjustment, 'cbc:ChargeIndicator')
            if indicator not in ('true', 'false'):
                raise FinancialXMLValidationError(('financial_line_allowance_indicator',))
            value = money(adjustment, 'cbc:Amount', currency)
            line_adjustment += value if indicator == 'true' else -value
        match('financial_line_price_equation:' + source.identity,
            q2(price * source.qty / base_quantity + line_adjustment), net)
        code, rate = category(line, 'cac:Item/cac:ClassifiedTaxCategory')
        match('financial_line_category:' + source.identity, (code, rate), (source.code, source.rate))
        if code == 'S' and rate <= 0 or code != 'S' and (code not in ('Z', 'E', 'O') or rate != 0):
            issues.append('financial_xml_category:' + source.identity)
        expected_tax = vat_from_group(net, rate)
        match('financial_line_vat:' + source.identity, money(line, 'cac:TaxTotal/cbc:TaxAmount', currency), expected_tax)
        match('financial_line_gross:' + source.identity, money(line, 'cac:TaxTotal/cbc:RoundingAmount', currency), net + expected_tax)
        bases[code, rate, source.reason] += net
    allowance, charge, observed_adjustments = ZERO, ZERO, []
    for adjustment in root.findall('cac:AllowanceCharge', NS):
        indicator = text(adjustment, 'cbc:ChargeIndicator')
        if indicator not in ('true', 'false'):
            raise FinancialXMLValidationError(('financial_allowance_indicator',))
        value = money(adjustment, 'cbc:Amount', currency)
        code, rate = category(adjustment, 'cac:TaxCategory')
        reason_node = one(adjustment, 'cac:TaxCategory/cbc:TaxExemptionReasonCode', optional=True)
        reason = reason_node.text if reason_node is not None else None
        if component_financials is not None:
            observed_adjustments.append((indicator, value, code, rate, reason,
                text(adjustment, 'cbc:AllowanceChargeReason')))
        bases[code, rate, reason] += value if indicator == 'true' else -value
        if indicator == 'true': charge += value
        else: allowance += value
    if component_financials is not None:
        expected_adjustments = tuple(('true' if row.role == 'Charge' else 'false',
            row.amount, row.code, row.rate, row.reason, row.description.strip())
            for row in component_financials.adjustments)
        match('financial_tax_component_adjustments', tuple(observed_adjustments), expected_adjustments)
    tax_totals = root.findall('cac:TaxTotal', NS)
    detailed = [total for total in tax_totals if total.findall('cac:TaxSubtotal', NS)]
    summary = [total for total in tax_totals if not total.findall('cac:TaxSubtotal', NS)]
    if len(detailed) != 1 or len(summary) != 1:
        raise FinancialXMLValidationError(('financial_tax_streams',))
    tax = money(detailed[0], 'cbc:TaxAmount', currency)
    grouped, actual_groups = ZERO, {}
    for group in detailed[0].findall('cac:TaxSubtotal', NS):
        code, rate = category(group, 'cac:TaxCategory')
        reason_node = one(group, 'cac:TaxCategory/cbc:TaxExemptionReasonCode', optional=True)
        key = code, rate, reason_node.text if reason_node is not None else None
        if key in actual_groups:
            raise FinancialXMLValidationError(('financial_duplicate_group',))
        base, value = money(group, 'cbc:TaxableAmount', currency), money(group, 'cbc:TaxAmount', currency)
        actual_groups[key] = base
        match('financial_group_vat', value, vat_from_group(base, rate))
        grouped += value
    if dict(bases) != actual_groups:
        issues.append('financial_group_bases')
    match('financial_group_tax_sum', tax, grouped)
    match('financial_document_vat', tax, component_financials.vat if component_financials is not None
        else abs(q2(doc.get('total_taxes_and_charges'))))
    match('financial_accounting_vat', money(summary[0], 'cbc:TaxAmount', 'SAR'),
        component_financials.accounting_vat if component_financials is not None
        else abs(q2(doc.get('base_total_taxes_and_charges'))))
    totals = one(root, 'cac:LegalMonetaryTotal')
    amounts = {key: money(totals, 'cbc:' + key, currency, optional=key in (
        'AllowanceTotalAmount', 'ChargeTotalAmount', 'PrepaidAmount', 'PayableRoundingAmount'))
        for key in ('LineExtensionAmount', 'TaxExclusiveAmount', 'TaxInclusiveAmount', 'AllowanceTotalAmount',
                    'ChargeTotalAmount', 'PrepaidAmount', 'PayableRoundingAmount', 'PayableAmount')}
    net = sum((source.net for source in sources), ZERO)
    source_net = abs(q2(doc.get('base_net_total' if currency == 'SAR' else 'net_total')))
    match('financial_source_net', net, source_net)
    match('financial_line_sum', amounts['LineExtensionAmount'], net)
    match('financial_allowance_sum', amounts['AllowanceTotalAmount'], allowance)
    match('financial_charge_sum', amounts['ChargeTotalAmount'], charge)
    match('financial_net_equation', amounts['TaxExclusiveAmount'], net - allowance + charge)
    nominal = flag(doc.get('custom_zatca_nominal_invoice'))
    if nominal and source_net <= 0:
        issues.append('financial_nominal_valuation_missing')
    match('financial_document_net', amounts['TaxExclusiveAmount'],
        component_financials.net if component_financials is not None else source_net)
    match('financial_gross_equation', amounts['TaxInclusiveAmount'], amounts['TaxExclusiveAmount'] + tax)
    discount_rounding = (component_financials.source_payable_adjustment if component_financials is not None
        else discount_payable_adjustment(doc, source_net, tax, amount=q2))
    match('financial_document_gross', amounts['TaxInclusiveAmount'] + discount_rounding, abs(q2(doc.get('grand_total'))))
    disabled = rounding_disabled(doc, flag=flag, amount=number)
    rounding = (ZERO if disabled else q2(doc.get('rounding_adjustment')) * (-1 if flag(doc.get('is_return')) else 1)) + discount_rounding
    match('financial_rounding', amounts['PayableRoundingAmount'], rounding)
    if not disabled:
        match('financial_rounded_total', amounts['TaxInclusiveAmount'] + rounding, abs(q2(doc.get('rounded_total'))))
    allocations = {}
    for row in doc.get('custom_zatca_advance_deduction_details') or []:
        if row.get('advance_invoice') and number(row.get('allocated_total_amount') or 0) != 0:
            if row.advance_invoice in allocations:
                issues.append('financial_duplicate_source_allocation')
            direction = -1 if flag(doc.get('is_return')) else 1
            if any(number(row.get(field)) * direction < 0 for field in (
                    'allocated_total_amount', 'allocated_taxable_amount', 'allocated_tax_amount')):
                issues.append('financial_source_allocation_sign')
            if q2(row.get('allocated_taxable_amount')) + q2(row.get('allocated_tax_amount')) != q2(row.get('allocated_total_amount')):
                issues.append('financial_source_allocation_sum')
            allocations[row.advance_invoice] = row
    prepaid = sum((abs(q2(row.get('allocated_total_amount'))) for row in allocations.values()), ZERO)
    match('financial_prepaid_source', amounts['PrepaidAmount'], prepaid)
    match('financial_payable_equation', amounts['PayableAmount'], amounts['TaxInclusiveAmount'] - prepaid + rounding)
    if prepaid > amounts['TaxInclusiveAmount'] or min(amounts['TaxExclusiveAmount'], amounts['TaxInclusiveAmount'], amounts['PayableAmount']) < 0:
        issues.append('financial_negative_or_excess_prepaid')
    reference_ids, referenced_prepaid, observed_groups, reference_nodes = set(), ZERO, {}, {}
    for reference in references:
        match('financial_reference_quantity', number(text(reference, 'cbc:InvoicedQuantity')), ZERO)
        for path in ('cbc:LineExtensionAmount', 'cac:TaxTotal/cbc:TaxAmount', 'cac:TaxTotal/cbc:RoundingAmount'):
            match('financial_reference_zero', money(reference, path, currency), ZERO)
        match('financial_reference_price', money(reference, 'cac:Price/cbc:PriceAmount', currency, price=True), ZERO)
        reference_id = text(reference, 'cac:DocumentReference/cbc:ID')
        reference_ids.add(reference_id)
        subtotal = one(reference, 'cac:TaxTotal/cac:TaxSubtotal')
        base, value = money(subtotal, 'cbc:TaxableAmount', currency), money(subtotal, 'cbc:TaxAmount', currency)
        code, rate = category(subtotal, 'cac:TaxCategory')
        reason_node = one(subtotal, 'cac:TaxCategory/cbc:TaxExemptionReasonCode', optional=True)
        reason = None if reason_node is None else (reason_node.text or '').strip()
        if code == 'S' and rate <= 0 or code != 'S' and (code not in ('Z', 'E', 'O') or rate != 0):
            issues.append('financial_reference_category')
        match('financial_reference_group_vat', value, vat_from_group(base, rate))
        if category(reference, 'cac:Item/cac:ClassifiedTaxCategory') != (code, rate):
            issues.append('financial_reference_item_category')
        for node in (subtotal, reference.find('cac:Item', NS)):
            path = ('cac:TaxCategory' if node is subtotal else 'cac:ClassifiedTaxCategory') + '/cac:TaxScheme/cbc:ID'
            if text(node, path) != 'VAT':
                issues.append('financial_reference_tax_scheme')
        key = reference_id, code, rate, reason
        if key in observed_groups:
            issues.append('financial_duplicate_reference_group')
        observed_groups[key] = (base, value)
        reference_nodes[key] = reference
        referenced_prepaid += base + value
    if allocations or references:
        if set(allocations) != reference_ids:
            issues.append('financial_reference_source')
        if read_advance is None:
            issues.append('financial_reference_original_unbound')
        else:
            expected_groups = {}
            for reference_id, row in allocations.items():
                advance = read_advance(reference_id)
                declared = read_reference_source(advance) if read_reference_source else None
                for group in advance_reference_groups(doc, advance, row, read_template=read_template, declared_source=declared):
                    expected_groups[reference_id, group.code, group.rate, group.reason] = (group.net, group.tax)
                    key = reference_id, group.code, group.rate, group.reason
                    node = reference_nodes.get(key)
                    if declared is not None and node is not None:
                        if (text(node, 'cac:DocumentReference/cbc:IssueDate'), text(node, 'cac:DocumentReference/cbc:IssueTime')) != (
                                declared.issue_date, declared.issue_time):
                            issues.append('financial_reference_original_clock')
                        uuid_node = one(node, 'cac:DocumentReference/cbc:UUID', optional=True)
                        if (None if uuid_node is None else uuid_node.text) != declared.uuid:
                            issues.append('financial_reference_original_uuid')
                        reason_node = one(node, 'cac:TaxTotal/cac:TaxSubtotal/cac:TaxCategory/cbc:TaxExemptionReason', optional=True)
                        if (None if reason_node is None else reason_node.text) != group.reason_text:
                            issues.append('financial_reference_original_reason_text')
            if observed_groups != expected_groups:
                issues.append('financial_reference_original_groups')
        match('financial_reference_prepaid', referenced_prepaid, prepaid)
    if issues:
        raise FinancialXMLValidationError(issues)
