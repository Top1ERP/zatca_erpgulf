"""Frozen prior caller bodies for explicit charge/VAT monetary review.

Source revision6b1d674; original repository licensing applies. Not imported by
production. Read with the accompanying manifest and controlled fixture services.
"""

def _advance_taxable_amount(advance) -> Decimal:
    net_total = getattr(advance, "net_total", None)
    return q2(net_total if net_total is not None else getattr(advance, "total", 0))


def _advance_tax_amount(advance) -> Decimal:
    tax_rows = [
        tax
        for tax in advance.get("taxes", []) or []
        if str(getattr(tax, "account_head", "") or "").strip()
    ]
    if tax_rows:
        return q2(sum((_tax_amount_after_discount(tax) for tax in tax_rows), Decimal("0.00")))
    return q2(getattr(advance, "total_taxes_and_charges", 0))


def _source_income_breakdown(advance, allocated_taxable: Decimal) -> list[dict]:
    source_rows = []
    for item in advance.get("items", []) or []:
        amount = q2(getattr(item, "net_amount", 0) or getattr(item, "amount", 0))
        if amount <= 0:
            continue
        account = str(getattr(item, "income_account", "") or "").strip()
        if not account:
            frappe.throw(
                _("Advance payment Sales Invoice {0} has an item without an Income Account.").format(
                    advance.name
                )
            )
        source_rows.append(
            {
                "account": account,
                "cost_center": getattr(item, "cost_center", None),
                "project": getattr(item, "project", None),
                "source_amount": amount,
            }
        )

    accounts = {row["account"] for row in source_rows}
    if not source_rows or len(accounts) != 1:
        frappe.throw(
            _(
                "Advance payment Sales Invoice {0} must contain one Income Account "
                "across all positive item rows."
            ).format(advance.name)
        )

    amounts = _allocate_proportionally(
        allocated_taxable,
        [row["source_amount"] for row in source_rows],
    )
    for row, amount in zip(source_rows, amounts):
        row["allocated_amount"] = amount
    return source_rows


def _source_tax_breakdown(advance, allocated_tax: Decimal) -> list[dict]:
    if allocated_tax <= 0:
        return []

    grouped: dict[tuple[str, str | None], Decimal] = defaultdict(Decimal)
    for tax in advance.get("taxes", []) or []:
        amount = _tax_amount_after_discount(tax)
        account = str(getattr(tax, "account_head", "") or "").strip()
        if amount > 0 and account:
            grouped[(account, getattr(tax, "cost_center", None))] += amount

    source_total = q2(sum(grouped.values(), Decimal("0.00")))
    expected_tax = _advance_tax_amount(advance)
    if not grouped or abs(source_total - expected_tax) > AMOUNT_TOLERANCE:
        frappe.throw(
            _(
                "Advance payment Sales Invoice {0} VAT amount cannot be mapped "
                "completely to its tax accounts."
            ).format(advance.name)
        )

    keys = list(grouped)
    amounts = _allocate_proportionally(
        allocated_tax,
        [q2(grouped[key]) for key in keys],
    )
    return [
        {
            "account": account,
            "cost_center": cost_center,
            "allocated_amount": amount,
        }
        for (account, cost_center), amount in zip(keys, amounts)
    ]


def _validate_and_enrich_row(
    sales_invoice_doc,
    row,
    *,
    lock: bool,
    current: bool = False,
) -> dict:
    advance_invoice = str(_row_value(row, "advance_invoice", "") or "").strip()
    if not advance_invoice:
        frappe.throw(
            _("Row {0}: Advance Payment Invoice is required.").format(
                _row_value(row, "idx", "?")
            )
        )

    if advance_invoice == getattr(sales_invoice_doc, "name", None):
        frappe.throw(_("A Sales Invoice cannot allocate itself as an advance payment invoice."))

    if lock:
        _lock_advance_invoice(advance_invoice)

    if not frappe.db.exists("Sales Invoice", advance_invoice):
        frappe.throw(_("Sales Invoice not found: {0}").format(advance_invoice))

    advance = read_issuing_doc(frappe, "Sales Invoice", advance_invoice)
    if not is_accepted_advance_sales_invoice(advance):
        frappe.throw(
            _(
                "Advance payment Sales Invoice {0} must be submitted, marked as an "
                "advance payment invoice, and have REPORTED, CLEARED, or Phase-1 "
                "QR Generated status."
            ).format(advance_invoice)
        )

    _validate_same_party_and_currency(sales_invoice_doc, advance)

    requested_total = q2(_row_value(row, "allocated_total_amount", 0))
    if requested_total <= 0:
        frappe.throw(
            _("Row {0}: Applied Total Incl. VAT must be greater than zero.").format(
                _row_value(row, "idx", "?")
            )
        )

    available = get_advance_available_amount(
        advance,
        exclude_sales_invoice=getattr(sales_invoice_doc, "name", None),
        current=lock or current,
    )
    if requested_total > available:
        frappe.throw(
            _(
                "Row {0}: Applied amount {1} exceeds the available balance {2} "
                "of advance payment Sales Invoice {3}."
            ).format(
                _row_value(row, "idx", "?"),
                requested_total,
                available,
                advance_invoice,
            )
        )

    advance_total = _advance_total_amount(advance)
    advance_taxable = _advance_taxable_amount(advance)
    advance_tax = _advance_tax_amount(advance)
    if advance_total <= 0 or advance_taxable <= 0:
        frappe.throw(
            _("Advance payment Sales Invoice {0} total must be greater than zero.").format(
                advance_invoice
            )
        )

    ratio = requested_total / advance_total
    allocated_taxable = q2(advance_taxable * ratio)
    allocated_tax = q2(advance_tax * ratio)
    allocated_rounding = q2(requested_total - allocated_taxable - allocated_tax)

    payment_entry = str(advance.get("custom_zatca_payment_entry") or "").strip()
    values = {
        "payment_entry": payment_entry or None,
        "advance_invoice_date": advance.get("posting_date"),
        "advance_status": advance.get("custom_zatca_status"),
        "currency": advance.get("currency"),
        "available_advance_remaining_amount": float(available),
        "advance_total_amount": float(advance_total),
        "advance_taxable_amount": float(advance_taxable),
        "advance_tax_amount": float(advance_tax),
        "allocated_total_amount": float(requested_total),
        "allocated_taxable_amount": float(allocated_taxable),
        "allocated_tax_amount": float(allocated_tax),
        "remarks": _("Available after this allocation: {0}").format(
            q2(available - requested_total)
        ),
    }
    for fieldname, value in values.items():
        _set_row_value(row, fieldname, value)

    return {
        "advance": advance,
        "advance_invoice": advance_invoice,
        "allocated_total_amount": requested_total,
        "allocated_taxable_amount": allocated_taxable,
        "allocated_tax_amount": allocated_tax,
        "income_breakdown": _source_income_breakdown(advance, allocated_taxable),
        "tax_breakdown": _source_tax_breakdown(advance, allocated_tax),
        "rounding_breakdown": _source_rounding_breakdown(advance, allocated_rounding),
    }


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
    _assert_totals(pool, net=_money(source.net_total), vat=_money(source.total_taxes_and_charges), gross=_total(source))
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
        _assert_totals(observed, net=abs(_money(credit['net_total'])),
            vat=abs(_money(credit['total_taxes_and_charges'])), gross=abs(_total(credit)))
        used.extend(observed)
    direction = -1 if doc.get('is_return') else 1
    # A return cannot legitimize unrelated overdrawn historical fiscal releases.
    # Validate the whole original pool before narrowing to the returned final.
    global_remaining = remaining_components(pool, (*used, *(current or ())), company_currency=doc.company_currency,
        transaction_currency=doc.currency)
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
    currencies = dict(company_currency=doc.company_currency, transaction_currency=doc.currency, direction=direction)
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
