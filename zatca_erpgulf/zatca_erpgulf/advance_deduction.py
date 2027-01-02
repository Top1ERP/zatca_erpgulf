from __future__ import annotations
from .issuing_reads import read_issuing_all, read_issuing_cached_doc, read_issuing_doc

from collections import defaultdict
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP

import frappe
from frappe import _

from zatca_erpgulf.ksa_compliance.money_apportionment import apportion_money, apportion_signed_money
from zatca_erpgulf.ksa_compliance.tax_components import TaxComponentError, observe_fiscal_component_totals
from .advance_balance_reads import locked_submitted_advance_credit_notes
from zatca_erpgulf.zatca_erpgulf.advance_lifecycle import (
    ACCEPTED_ZATCA_ADVANCE_STATUSES,
    is_accepted_advance_sales_invoice,
)
from zatca_erpgulf.zatca_erpgulf.create_qr import (
    _existing_qr_reference, checked_phase1_amounts, phase1_seller_identity,
)
from zatca_erpgulf.zatca_erpgulf.qr_timestamp import format_zatca_qr_timestamp
from zatca_erpgulf.zatca_erpgulf.qr_encoding import (
    PHASE1_QR_VALUE_ERROR, Phase1QREncodingError, encode_phase1_qr,
)
from zatca_erpgulf.zatca_erpgulf.zatca_runtime import (
    PHASE_2_VALUE,
    is_advance_payment_invoice,
    # Compatibility import for callers; artifact phase protection is independent.
    is_zatca_invoice_enabled,
    resolve_zatca_phase,
    supports_advance_deduction_schema,
)

ZATCA_ADVANCE_VAT_DEDUCTION_MARKER = "[ZATCA Advance VAT Deduction]"
DETAIL_FIELD = "custom_zatca_advance_deduction_details"
DETAIL_DOCTYPE = "ZATCA Sales Invoice Advance Deduction"
AMOUNT_TOLERANCE = Decimal("0.01")
RATE_REVIEW = (
    "The advance allocation exchange rate is missing or invalid. "
    "Recalculate both invoices and review their currency settings."
)
REVERSAL_REVIEW = (
    "Advance reversal exceeds the remaining allocation of the original final invoice "
    "or the credit note total. Review the submitted returns and the reversal amounts."
)
ALLOCATION_REFERENCE_REVIEW = (
    "The advance allocation row could not be matched to its saved source. "
    "Recalculate and save the invoice before posting."
)


def _conversion_rate(doc) -> Decimal:
    """Keep the stored rate precision; only converted monetary amounts use q2.

    Older local-SAR helper inputs can omit the native unit rate. Foreign rates,
    zero, Boolean or nonfinite values cannot silently become 1 or a rounded rate.
    No lookup, cross-rate inference or source mutation belongs to this reader.
    """
    value = getattr(doc, "conversion_rate", None)
    if (
        value in (None, "")
        and getattr(doc, "currency", None) == "SAR"
        and getattr(doc, "company_currency", "SAR") in (None, "", "SAR")
    ):
        value = 1
    if not isinstance(value, bool) and isinstance(value, (str, int, float, Decimal)):
        try:
            rate = Decimal(str(value))
            if (
                rate.is_finite()
                and rate > 0
                and len(rate.as_tuple().digits) <= 64
                and abs(rate.as_tuple().exponent) <= 64
            ):
                return rate
        except InvalidOperation:
            pass
    from .template_vat_source import fail_declared_vat

    fail_declared_vat(frappe, _, "advance_exchange_rate", RATE_REVIEW)


def q2(value) -> Decimal:
    return Decimal(str(value or 0)).quantize(
        Decimal("0.01"),
        rounding=ROUND_HALF_UP,
    )


def _is_return_invoice(doc) -> bool:
    return int(getattr(doc, "is_return", 0) or 0) == 1


def _row_value(row, fieldname, default=None):
    getter = getattr(row, "get", None)
    if callable(getter):
        return getter(fieldname, default)
    return getattr(row, fieldname, default)


def _detail_rows(doc) -> list:
    getter = getattr(doc, "get", None)
    if callable(getter):
        return list(getter(DETAIL_FIELD, []) or [])
    return list(getattr(doc, DETAIL_FIELD, []) or [])


def _set_row_value(row, fieldname, value) -> None:
    setter = getattr(row, "set", None)
    if callable(setter):
        setter(fieldname, value)
    else:
        setattr(row, fieldname, value)


def _is_zatca_advance_vat_deduction_tax(row) -> bool:
    return ZATCA_ADVANCE_VAT_DEDUCTION_MARKER in str(getattr(row, "description", "") or "")


def _remove_existing_zatca_advance_vat_deduction_rows(doc) -> None:
    taxes = []
    for row in doc.get("taxes", []) or []:
        if not _is_zatca_advance_vat_deduction_tax(row):
            taxes.append(row)

    doc.set("taxes", taxes)


def _validate_same_party_and_currency(sales_invoice_doc, advance) -> None:
    if advance.company and advance.company != sales_invoice_doc.company:
        frappe.throw(
            _(
                "Advance payment Sales Invoice {0} belongs to company {1}, but this Sales Invoice belongs to {2}."
            ).format(advance.name, advance.company, sales_invoice_doc.company)
        )

    if advance.customer and advance.customer != sales_invoice_doc.customer:
        frappe.throw(
            _(
                "Advance payment Sales Invoice {0} belongs to customer {1}, but this Sales Invoice belongs to {2}."
            ).format(advance.name, advance.customer, sales_invoice_doc.customer)
        )

    invoice_currency = getattr(sales_invoice_doc, "currency", None)
    advance_currency = getattr(advance, "currency", None)
    if invoice_currency and advance_currency and invoice_currency != advance_currency:
        frappe.throw(
            _(
                "Advance payment Sales Invoice {0} currency is {1}, but this Sales Invoice currency is {2}."
            ).format(advance.name, advance_currency, invoice_currency)
        )

    invoice_rate = _conversion_rate(sales_invoice_doc)
    advance_rate = _conversion_rate(advance)
    if invoice_rate != advance_rate:
        frappe.throw(
            _(
                "Advance payment Sales Invoice {0} exchange rate is {1}, but this "
                "Sales Invoice exchange rate is {2}."
            ).format(advance.name, advance_rate, invoice_rate)
        )


def _declared_advance_fiscal(advance):
    """Interpret saved declared headers; never infer VAT from a mixed total."""
    try:
        return observe_fiscal_component_totals(advance, amount=q2, sign=1)
    except TaxComponentError as error:
        _component_source_review('advance_components:'+error.code)


def _component_source_review(code):
    from .advance_ledger_release import REVIEW
    from .template_vat_source import fail_declared_vat
    fail_declared_vat(frappe, _, code, REVIEW)


def _advance_taxable_amount(advance) -> Decimal:
    declared = _declared_advance_fiscal(advance)
    if declared is not None:
        return declared.net
    net_total = getattr(advance, "net_total", None)
    return q2(net_total if net_total is not None else getattr(advance, "total", 0))


def _tax_amount_after_discount(tax) -> Decimal:
    amount = getattr(tax, "tax_amount_after_discount_amount", None)
    return q2(amount if amount is not None else getattr(tax, "tax_amount", 0))


def _advance_tax_amount(advance) -> Decimal:
    declared = _declared_advance_fiscal(advance)
    if declared is not None:
        return declared.vat
    tax_rows = [
        tax
        for tax in advance.get("taxes", []) or []
        if str(getattr(tax, "account_head", "") or "").strip()
    ]
    if tax_rows:
        return q2(sum((_tax_amount_after_discount(tax) for tax in tax_rows), Decimal("0.00")))
    return q2(getattr(advance, "total_taxes_and_charges", 0))


def _advance_total_amount(advance) -> Decimal:
    """Return the actual receivable total after ERPNext currency rounding."""
    if not int(getattr(advance, "disable_rounded_total", 0) or 0):
        rounded_total = q2(getattr(advance, "rounded_total", 0))
        if rounded_total:
            return rounded_total
    return q2(getattr(advance, "grand_total", 0))


def _submitted_credit_note_total(advance_invoice: str, *, current: bool = False) -> Decimal:
    if current:
        # Share the credit-note current read with its own submit validator.
        rows = locked_submitted_advance_credit_notes(frappe, advance_invoice)
        return q2(sum((abs(q2(_row_value(row, "grand_total", 0))) for row in rows), Decimal("0.00")))
    rows = read_issuing_all(frappe,
        "Sales Invoice",
        filters={
            "docstatus": 1,
            "is_return": 1,
            "return_against": advance_invoice,
        },
        fields=["grand_total"],
    )
    return q2(sum((abs(q2(_row_value(row, "grand_total", 0))) for row in rows), Decimal("0.00")))


def _submitted_final_allocation_total(
    advance_invoice: str,
    *,
    exclude_sales_invoice: str | None = None,
    current: bool = False,
) -> Decimal:
    """Read net submitted allocations, under the advance lock at submission.

    A plain aggregate SELECT retains the draft snapshot behavior. The submit
    read locks the actual ordered rows: acquiring the advance lock alone does
    not refresh an existing REPEATABLE READ snapshot. Never end the transaction.
    """
    if not supports_advance_deduction_schema():
        return Decimal("0.00")

    exclude_sql = ""
    if exclude_sales_invoice:
        exclude_sql = " and parent_invoice.name != %s"

    if current:
        rows = frappe.db.sql(
            f"""
            select detail.allocated_total_amount, parent_invoice.is_return
              from `tab{DETAIL_DOCTYPE}` detail
              inner join `tabSales Invoice` parent_invoice
                      on parent_invoice.name = detail.parent
                     and detail.parenttype = 'Sales Invoice'
                     and detail.parentfield = %s
             where detail.advance_invoice = %s
               and parent_invoice.docstatus = 1
               {exclude_sql}
             order by parent_invoice.name, detail.idx
             for update
            """,
            [DETAIL_FIELD, advance_invoice]
            + ([exclude_sales_invoice] if exclude_sales_invoice else []),
        )
        return q2(sum((
            -abs(Decimal(str(amount or 0))) if is_return == 1 else Decimal(str(amount or 0))
            for amount, is_return in rows
        ), Decimal("0.00")))

    result = frappe.db.sql(
        f"""
        select coalesce(sum(
            case when parent_invoice.is_return = 1
                 then -abs(detail.allocated_total_amount)
                 else detail.allocated_total_amount end
        ), 0)
          from `tab{DETAIL_DOCTYPE}` detail
          inner join `tabSales Invoice` parent_invoice
                  on parent_invoice.name = detail.parent
                 and detail.parenttype = 'Sales Invoice'
                 and detail.parentfield = %s
         where detail.advance_invoice = %s
           and parent_invoice.docstatus = 1
           {exclude_sql}
        """,
        [DETAIL_FIELD, advance_invoice]
        + ([exclude_sales_invoice] if exclude_sales_invoice else []),
    )
    return q2(result[0][0] if result else 0)


def _submitted_return_allocation_total(
    reference: str, advance_invoice: str, *, exclude_sales_invoice: str | None, current: bool,
) -> Decimal:
    """Count only submitted reversals of this final invoice/advance pair.

    A locking read is required after acquiring the advance lock at submission:
    an earlier REPEATABLE READ snapshot must not hide a just-committed return.
    Draft inspection does not acquire transaction locks. No transaction ends here.
    """
    result = frappe.db.sql(
        f"""
        select detail.allocated_total_amount
          from `tab{DETAIL_DOCTYPE}` detail
          inner join `tabSales Invoice` parent_invoice
                  on parent_invoice.name = detail.parent
                 and detail.parenttype = 'Sales Invoice'
                 and detail.parentfield = %s
         where detail.advance_invoice = %s
           and parent_invoice.return_against = %s
           and parent_invoice.is_return = 1
           and parent_invoice.docstatus = 1
           and parent_invoice.name != %s
         order by parent_invoice.name, detail.idx
         {"for update" if current else ""}
        """,
        [DETAIL_FIELD, advance_invoice, reference, exclude_sales_invoice or ""],
    )
    # Earlier releases stored copied positive return rows too. Parent return
    # identity determines reversal direction, as in the availability query.
    return q2(sum((abs(q2(row[0])) for row in result), Decimal("0.00")))


def get_advance_available_amount(
    advance,
    *,
    exclude_sales_invoice: str | None = None,
    current: bool = False,
) -> Decimal:
    if not supports_advance_deduction_schema():
        return Decimal("0.00")

    available = (
        _advance_total_amount(advance)
        - _submitted_credit_note_total(advance.name, current=current)
        - _submitted_final_allocation_total(
            advance.name,
            exclude_sales_invoice=exclude_sales_invoice,
            current=current,
        )
    )
    return max(q2(available), Decimal("0.00"))


def _advance_marker_field() -> str:
    meta = frappe.get_meta("Sales Invoice")
    return (
        "is_advance_payment"
        if meta.has_field("is_advance_payment")
        else "custom_is_advance_payment"
    )


def populate_zatca_advance_deductions(sales_invoice_doc) -> list:
    """Rebuild ZATCA deductions independently of standard cash advances.

    ERPNext calls ``set_advances`` only when Allocate Advances Automatically is
    enabled. The Sales Invoice override calls this function after ERPNext has
    completed its standard allocation. Eligibility here depends on accepted
    ZATCA advance Sales Invoices and their unused tax-inclusive balance; it does
    not depend on Payment Entry allocation state.
    """
    if not supports_advance_deduction_schema(sales_invoice_doc):
        return []

    if (
        _is_return_invoice(sales_invoice_doc)
        or is_advance_payment_invoice(sales_invoice_doc)
        or not getattr(sales_invoice_doc, "meta", None)
        or not sales_invoice_doc.meta.has_field(DETAIL_FIELD)
    ):
        return []

    sales_invoice_doc.set(DETAIL_FIELD, [])

    remaining_final_total = q2(getattr(sales_invoice_doc, "grand_total", 0))
    if remaining_final_total <= 0:
        return []

    company = str(getattr(sales_invoice_doc, "company", "") or "").strip()
    customer = str(getattr(sales_invoice_doc, "customer", "") or "").strip()
    currency = str(getattr(sales_invoice_doc, "currency", "") or "").strip()
    if not company or not customer or not currency:
        return []

    candidates = frappe.get_list(
        "Sales Invoice",
        filters={
            "docstatus": 1,
            "is_return": 0,
            _advance_marker_field(): 1,
            "custom_zatca_status": [
                "in",
                sorted(ACCEPTED_ZATCA_ADVANCE_STATUSES),
            ],
            "company": company,
            "customer": customer,
            "currency": currency,
        },
        fields=["name"],
        order_by="posting_date asc, posting_time asc, name asc",
        limit_page_length=0,
    )

    populated_rows = []
    current_invoice = str(getattr(sales_invoice_doc, "name", "") or "").strip()
    final_rate = _conversion_rate(sales_invoice_doc)

    for candidate in candidates:
        if remaining_final_total <= 0:
            break

        advance_invoice = str(_row_value(candidate, "name", "") or "").strip()
        if not advance_invoice or advance_invoice == current_invoice:
            continue

        advance = read_issuing_doc(frappe, "Sales Invoice", advance_invoice)
        if not is_accepted_advance_sales_invoice(advance):
            continue

        if (
            getattr(advance, "company", None) != company
            or getattr(advance, "customer", None) != customer
            or getattr(advance, "currency", None) != currency
            or _conversion_rate(advance) != final_rate
        ):
            continue

        available = get_advance_available_amount(
            advance,
            exclude_sales_invoice=current_invoice or None,
        )
        allocated_total = min(available, remaining_final_total)
        if allocated_total <= 0:
            continue

        row = sales_invoice_doc.append(
            DETAIL_FIELD,
            {
                "payment_entry": str(advance.get("custom_zatca_payment_entry") or "").strip() or None,
                "advance_invoice": advance_invoice,
                "advance_invoice_date": advance.get("posting_date"),
                "advance_status": advance.get("custom_zatca_status"),
                "currency": advance.get("currency"),
                "available_advance_remaining_amount": float(available),
                "advance_total_amount": float(_advance_total_amount(advance)),
                "advance_taxable_amount": float(_advance_taxable_amount(advance)),
                "advance_tax_amount": float(_advance_tax_amount(advance)),
                "allocated_total_amount": float(allocated_total),
            },
        )
        populated_rows.append(row)
        remaining_final_total = q2(remaining_final_total - allocated_total)

    return populated_rows


def _lock_advance_invoice(advance_invoice: str) -> None:
    frappe.db.sql(
        "select name from `tabSales Invoice` where name = %s for update",
        advance_invoice,
    )


def _allocate_proportionally(total: Decimal, components: list[Decimal]) -> list[Decimal]:
    total = q2(total)
    source_total = sum(components, Decimal("0.00"))
    if total <= 0 or source_total <= 0:
        return [Decimal("0.00") for _ in components]

    return apportion_money(total, components)


def _source_income_breakdown(advance, allocated_taxable: Decimal) -> list[dict]:
    declared = _declared_advance_fiscal(advance)
    if declared is not None and (declared.net+declared.vat != q2(advance.get('grand_total'))
            or declared.net+declared.vat != _advance_total_amount(advance)):
        # A signed principal budget still cannot invent a cash disposition.
        _component_source_review('advance_components_signed_or_rounding')
    source_rows = []
    for item in advance.get("items", []) or []:
        raw = item.get('net_amount') if declared is not None else (
            getattr(item, "net_amount", 0) or getattr(item, "amount", 0))
        if declared is not None and raw is None:
            _component_source_review('advance_components_item_net')
        amount = q2(raw)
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

    if declared is not None:
        taxes = {tax.get('name'): tax for tax in advance.get('taxes') or []}
        for component in declared.components.components:
            if component.role in ('Charge', 'Allowance') and component.amount:
                tax = taxes[component.identity]
                source_rows.append(dict(account=component.account,
                    cost_center=tax.get('cost_center'), project=advance.get('project'),
                    source_amount=component.amount*(-1 if component.role == 'Allowance' else 1)))
        if sum((row['source_amount'] for row in source_rows), Decimal('0.00')) != declared.net:
            _component_source_review('advance_components_principal_budget')
    accounts = {row["account"] for row in source_rows}
    if not source_rows or declared is None and len(accounts) != 1:
        frappe.throw(
            _(
                "Advance payment Sales Invoice {0} must contain one Income Account "
                "across all positive item rows."
            ).format(advance.name)
        )

    if declared is not None and declared.components.allowances:
        try:
            amounts = apportion_signed_money(allocated_taxable, [row['source_amount'] for row in source_rows])
        except ValueError:
            _component_source_review('advance_components_signed_budget')
    else:
        amounts = _allocate_proportionally(allocated_taxable, [row['source_amount'] for row in source_rows])
    for row, amount in zip(source_rows, amounts):
        row["allocated_amount"] = amount
    return source_rows


def _source_tax_breakdown(advance, allocated_tax: Decimal) -> list[dict]:
    if allocated_tax <= 0:
        return []

    declared = _declared_advance_fiscal(advance)
    vat_rows = ({component.identity for component in declared.components.components if component.role == 'VAT'}
        if declared is not None else None)
    grouped: dict[tuple[str, str | None], Decimal] = defaultdict(Decimal)
    for tax in advance.get("taxes", []) or []:
        if vat_rows is not None and tax.get('name') not in vat_rows:
            continue
        amount = _tax_amount_after_discount(tax)
        account = str(getattr(tax, "account_head", "") or "").strip()
        if amount > 0 and account:
            grouped[(account, getattr(tax, "cost_center", None))] += amount

    source_total = q2(sum(grouped.values(), Decimal("0.00")))
    expected_tax = declared.vat if declared is not None else _advance_tax_amount(advance)
    if not grouped or (source_total != expected_tax if declared is not None
            else abs(source_total - expected_tax) > AMOUNT_TOLERANCE):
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


def _round_off_account(company: str, advance_invoice: str) -> tuple[str, str | None]:
    """Use the configured Company account; never choose a VAT/income residual."""
    account = frappe.get_cached_value("Company", company, "round_off_account")
    if not account:
        frappe.throw(
            _(
                "Company {0} requires a Round Off Account to allocate advance payment invoice {1}."
            ).format(company, advance_invoice)
        )

    return account, frappe.get_cached_value("Company", company, "round_off_cost_center")


def _source_rounding_breakdown(advance, allocated_rounding: Decimal) -> list[dict]:
    allocated_rounding = q2(allocated_rounding)
    if not allocated_rounding:
        return []
    account, cost_center = _round_off_account(advance.company, advance.name)

    return [
        {
            "account": account,
            "cost_center": cost_center,
            "allocated_amount": allocated_rounding,
        }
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
    # Finish both source budgets before mutating the caller's in-memory row.
    income_breakdown = _source_income_breakdown(advance, allocated_taxable)
    tax_breakdown = _source_tax_breakdown(advance, allocated_tax)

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
        "income_breakdown": income_breakdown,
        "tax_breakdown": tax_breakdown,
        "rounding_breakdown": _source_rounding_breakdown(advance, allocated_rounding),
    }


def _clear_advance_deduction_derived_fields(doc) -> None:
    field_defaults = {
        "custom_zatca_prepaid_amount": 0.0,
        "custom_zatca_advance_deducted_taxable_amount": 0.0,
        "custom_zatca_advance_deducted_vat_amount": 0.0,
        "custom_zatca_advance_deduction_count": 0,
    }

    for fieldname, value in field_defaults.items():
        if hasattr(doc, fieldname):
            setattr(doc, fieldname, value)
    flags = getattr(doc, "flags", None)
    if flags is not None:
        # A user can remove copied rows after an earlier validation. GL must
        # not reuse the previous in-memory reversal after the table is empty.
        flags.zatca_direct_advance_rows = []
        flags.zatca_advance_ledger_plan = ()


def _validate_return_advance_reversals(doc, rows, *, current: bool = False) -> list[dict]:
    """Validate signed advance rows on a return without consuming the advance again.

    ERPNext copies custom child tables when a return is created.  A copied row is
    therefore a reversal of the allocation on ``return_against``; it is not a new
    positive allocation.  The child row keeps the source amount for XML
    traceability, while the balance query and GL flags apply the reversal sign.
    """
    reference = str(getattr(doc, "return_against", "") or "").strip()
    if not reference and rows:
        frappe.throw(
            _(
                "ZATCA advance reversal rows require Return Against to identify "
                "the original final invoice."
            )
        )
    if not reference or not rows:
        _clear_advance_deduction_derived_fields(doc)
        return []

    if not frappe.db.exists("Sales Invoice", reference):
        frappe.throw(_("Sales Invoice not found: {0}").format(reference))
    source = read_issuing_doc(frappe, "Sales Invoice", reference)
    if int(getattr(source, "docstatus", 0) or 0) != 1 or _is_return_invoice(source):
        frappe.throw(_("The original final invoice must be submitted and must not be a return."))
    _validate_same_party_and_currency(doc, source)
    source_rows = {
        str(_row_value(row, "advance_invoice", "") or "").strip(): row
        for row in _detail_rows(source)
        if str(_row_value(row, "advance_invoice", "") or "").strip()
    }
    if not source_rows:
        frappe.throw(
            _(
                "This return cannot contain ZATCA advance reversal rows because the "
                "original invoice has no ZATCA Advance Deduction Table rows."
            )
        )

    active_rows = []
    seen = set()
    for row in rows:
        advance_invoice = str(_row_value(row, "advance_invoice", "") or "").strip()
        if not advance_invoice or advance_invoice in seen:
            frappe.throw(
                _(
                    "Each ZATCA advance invoice may appear only once in the return "
                    "reversal table."
                )
            )
        seen.add(advance_invoice)
        source_row = source_rows.get(advance_invoice)
        if not source_row:
            frappe.throw(
                _(
                    "Advance invoice {0} is not allocated by the original invoice "
                    "{1}."
                ).format(advance_invoice, reference)
            )
        amount = q2(_row_value(row, "allocated_total_amount", 0))
        if amount > 0:
            frappe.throw(
                _(
                    "Return ZATCA advance reversal amount must be negative. "
                    "Enter the reversal as a negative value."
                )
            )
        source_amount = abs(q2(_row_value(source_row, "allocated_total_amount", 0)))
        if not amount:
            continue
        returned = _submitted_return_allocation_total(
            reference, advance_invoice, exclude_sales_invoice=getattr(doc, "name", None),
            current=current,
        )
        if abs(amount) > source_amount - returned:
            from .template_vat_source import fail_declared_vat
            fail_declared_vat(frappe, _, "advance_reversal_balance", REVERSAL_REVIEW)
        _set_row_value(row, "allocated_total_amount", float(amount))
        _set_row_value(
            row,
            "available_advance_remaining_amount",
            float(
                get_advance_available_amount(
                    read_issuing_doc(frappe, "Sales Invoice", advance_invoice),
                    exclude_sales_invoice=getattr(doc, "name", None),
                )
            ),
        )
        source_taxable = q2(_row_value(source_row, "allocated_taxable_amount", 0))
        source_tax = q2(_row_value(source_row, "allocated_tax_amount", 0))
        ratio = abs(amount) / source_amount if source_amount else Decimal("0.00")
        _set_row_value(row, "allocated_taxable_amount", float(-q2(source_taxable * ratio)))
        _set_row_value(row, "allocated_tax_amount", float(-q2(source_tax * ratio)))
        for fieldname in ("payment_entry", "advance_invoice_date", "advance_status", "currency", "available_advance_remaining_amount", "advance_total_amount", "advance_taxable_amount", "advance_tax_amount"):
            value = _row_value(source_row, fieldname, None)
            if value is not None:
                _set_row_value(row, fieldname, value)
        active_rows.append({
            "advance": read_issuing_doc(frappe, "Sales Invoice", advance_invoice),
            "advance_invoice": advance_invoice,
            "allocated_total_amount": amount,
            "allocated_taxable_amount": -q2(source_taxable * ratio),
            "allocated_tax_amount": -q2(source_tax * ratio),
        })
        for field, original, target in (
            ("income_breakdown", _source_income_breakdown(active_rows[-1]["advance"], source_taxable),
             abs(active_rows[-1]["allocated_taxable_amount"])),
            ("tax_breakdown", _source_tax_breakdown(active_rows[-1]["advance"], source_tax),
             abs(active_rows[-1]["allocated_tax_amount"])),
        ):
            weights = [item["allocated_amount"] for item in original]
            # Only the declared source-income projection may contain offsets.
            # Preserve those signs on reversal; VAT keeps its positive budget.
            if field == "income_breakdown" and any(value < 0 for value in weights):
                try:
                    amounts = apportion_signed_money(target, weights)
                except ValueError:
                    _component_source_review('advance_components_signed_budget')
            else:
                amounts = _allocate_proportionally(target, weights)
            active_rows[-1][field] = [
                {**item, "allocated_amount": -value} for item, value in zip(original, amounts)
            ]

    total = q2(sum((abs(row["allocated_total_amount"]) for row in active_rows), Decimal("0.00")))
    if total > abs(q2(getattr(doc, "grand_total", 0))):
        from .template_vat_source import fail_declared_vat
        fail_declared_vat(frappe, _, "advance_reversal_balance", REVERSAL_REVIEW)
    if hasattr(doc, "custom_zatca_prepaid_amount"):
        doc.custom_zatca_prepaid_amount = float(-total)
    if hasattr(doc, "custom_zatca_advance_deducted_taxable_amount"):
        doc.custom_zatca_advance_deducted_taxable_amount = float(
            q2(sum((row["allocated_taxable_amount"] or 0 for row in active_rows), Decimal("0.00")))
        )
    if hasattr(doc, "custom_zatca_advance_deducted_vat_amount"):
        doc.custom_zatca_advance_deducted_vat_amount = float(
            q2(sum((row["allocated_tax_amount"] or 0 for row in active_rows), Decimal("0.00")))
        )
    if hasattr(doc, "custom_zatca_advance_deduction_count"):
        doc.custom_zatca_advance_deduction_count = len(active_rows)
    if not getattr(doc, "flags", None):
        doc.flags = frappe._dict()
    doc.flags.zatca_direct_advance_rows = active_rows
    return active_rows


def _validate_sales_invoice_advance_deductions(doc, *, lock: bool) -> list[dict]:
    if not supports_advance_deduction_schema(doc):
        if getattr(doc, "flags", None):
            doc.flags.zatca_direct_advance_rows = []
        return []

    if int(getattr(doc, "docstatus", 0) or 0) == 2:
        return []

    rows = _detail_rows(doc)

    # Remove draft residue created by the superseded Payment Entry implementation.
    tax_count_before = len(doc.get("taxes", []) or [])
    _remove_existing_zatca_advance_vat_deduction_rows(doc)
    if len(doc.get("taxes", []) or []) != tax_count_before and hasattr(doc, "calculate_taxes_and_totals"):
        doc.calculate_taxes_and_totals()

    if _is_return_invoice(doc):
        if lock:
            for reference in sorted({str(_row_value(row, "advance_invoice", "") or "").strip()
                                     for row in rows} - {""}):
                _lock_advance_invoice(reference)
        return _validate_return_advance_reversals(doc, rows, current=lock)

    if is_advance_payment_invoice(doc) and rows:
        frappe.throw(
            _(
                "A Sales Invoice cannot be both an advance payment invoice and a "
                "final invoice that deducts an earlier ZATCA advance. Clear the "
                "advance-payment marker or remove the ZATCA advance deduction rows."
            )
        )

    seen: set[str] = set()
    active_rows: list[dict] = []
    references = [
        str(_row_value(row, "advance_invoice", "") or "").strip()
        for row in rows
    ]
    if lock:
        for reference in sorted({value for value in references if value}):
            _lock_advance_invoice(reference)

    for row in rows:
        reference = str(_row_value(row, "advance_invoice", "") or "").strip()
        if reference and reference in seen:
            frappe.throw(
                _("Advance payment Sales Invoice {0} may appear only once in the deduction table.").format(
                    reference
                )
            )
        if reference:
            seen.add(reference)
        active_rows.append(_validate_and_enrich_row(doc, row, lock=False, current=lock))

    total_taxable = q2(sum((row["allocated_taxable_amount"] for row in active_rows), Decimal("0.00")))
    total_tax = q2(sum((row["allocated_tax_amount"] for row in active_rows), Decimal("0.00")))
    total_inclusive = q2(sum((row["allocated_total_amount"] for row in active_rows), Decimal("0.00")))

    final_tax_inclusive = q2(getattr(doc, "grand_total", 0))
    if active_rows and total_inclusive > final_tax_inclusive + AMOUNT_TOLERANCE:
        frappe.throw(
            _(
                "ZATCA advance deduction cannot exceed the Sales Invoice total including VAT. "
                "Advance total {0}, Sales Invoice total {1}."
            ).format(total_inclusive, final_tax_inclusive)
        )

    if hasattr(doc, "custom_zatca_prepaid_amount"):
        doc.custom_zatca_prepaid_amount = float(total_inclusive)

    if hasattr(doc, "custom_zatca_advance_deducted_taxable_amount"):
        doc.custom_zatca_advance_deducted_taxable_amount = float(total_taxable)

    if hasattr(doc, "custom_zatca_advance_deducted_vat_amount"):
        doc.custom_zatca_advance_deducted_vat_amount = float(total_tax)

    if hasattr(doc, "custom_zatca_advance_deduction_count"):
        doc.custom_zatca_advance_deduction_count = len(active_rows)

    if not getattr(doc, "flags", None):
        doc.flags = frappe._dict()
    doc.flags.zatca_direct_advance_rows = active_rows
    return active_rows


def validate_sales_invoice_advance_deductions(doc, event=None) -> None:
    _validate_sales_invoice_advance_deductions(doc, lock=False)


def validate_sales_invoice_advance_deductions_on_submit(doc, event=None) -> None:
    """Recheck available balances under row locks immediately before submission."""
    _validate_sales_invoice_advance_deductions(doc, lock=True)


def get_direct_advance_deduction_rows(sales_invoice_doc, strict: bool = False) -> list[dict]:
    if not supports_advance_deduction_schema(sales_invoice_doc):
        return []

    if not _detail_rows(sales_invoice_doc):
        return []
    return _validate_sales_invoice_advance_deductions(
        sales_invoice_doc,
        lock=False,
    )


def get_direct_advance_prepaid_amount(sales_invoice_doc, strict: bool = False) -> Decimal:
    rows = get_direct_advance_deduction_rows(sales_invoice_doc, strict=strict)
    amount = q2(sum((row["allocated_total_amount"] for row in rows), Decimal("0.00")))
    return abs(amount) if _is_return_invoice(sales_invoice_doc) else amount


def append_advance_deduction_gl_entries(sales_invoice_doc, gl_entries: list) -> list:
    """Release recorded advance components, retaining every currency/dimension.

    Sorted original locks protect the posted consumption read. No historical GL
    is regenerated or converted again at the current exchange rate. The native
    caller owns insertion/rollback; extend its map only after every row succeeds.
    """
    if (not supports_advance_deduction_schema(sales_invoice_doc) or is_advance_payment_invoice(sales_invoice_doc)
            or int(getattr(sales_invoice_doc, "docstatus", 0) or 0) == 2):
        return gl_entries
    rows = getattr(getattr(sales_invoice_doc, "flags", None), "zatca_direct_advance_rows", None)
    if rows is None:
        rows = get_direct_advance_deduction_rows(sales_invoice_doc, strict=False)
    current_rows = [row for row in _detail_rows(sales_invoice_doc)
                    if q2(_row_value(row, "allocated_total_amount"))]
    if not rows and not current_rows:
        # A previous map built on the same in-memory document is no longer a
        # posting plan after its deductions have been removed.
        if getattr(sales_invoice_doc, "flags", None) is not None:
            sales_invoice_doc.flags.zatca_advance_ledger_plan = ()
        return gl_entries

    from erpnext.accounts.utils import get_account_currency
    from .advance_ledger_release import REVIEW, read_recorded_release, _money as recorded_money
    from .advance_collection_evidence import fiscal_release_marker, settlement_marker
    from zatca_erpgulf.ksa_compliance.advance_ledger_budget import AdvanceLedgerBudgetError, bridge_receivable
    from .template_vat_source import fail_declared_vat

    if getattr(frappe.db, "auto_commit_on_many_writes", False):
        fail_declared_vat(frappe, _, "advance_ledger_transaction", REVIEW)
    if (not isinstance(rows, (list, tuple)) or len(rows) != len(current_rows)
            or any(not isinstance(row, dict) for row in rows)):
        fail_declared_vat(frappe, _, "advance_allocation_changed", REVIEW)
    _conversion_rate(sales_invoice_doc)
    for reference in sorted({row["advance_invoice"] for row in rows}):
        _lock_advance_invoice(reference)
    custom_entries, plans = [], []

    def append_movement(movement, **attribution):
        # A recorded disabled dimension must survive the native merger too.
        values = dict(account=movement.key.account, against=sales_invoice_doc.customer, _skip_merge=True,
            **dict(movement.key.dimensions), **attribution)
        for amount, debit, credit in (
            (movement.base, "debit", "credit"),
            (movement.account, "debit_in_account_currency", "credit_in_account_currency"),
            (movement.transaction, "debit_in_transaction_currency", "credit_in_transaction_currency"),
        ):
            values[debit], values[credit] = float(max(amount, 0)), float(max(-amount, 0))
        entry = sales_invoice_doc.get_gl_dict(values, movement.key.currency, item=sales_invoice_doc)
        # Native default conversion fills a zero account amount from base.
        # Exact recorded zero/base-only tails must retain all planned values.
        entry.update(values)
        custom_entries.append(entry)

    for allocation in rows:
        source_rows = [row for row in _detail_rows(sales_invoice_doc)
                       if _row_value(row, "advance_invoice") == allocation["advance_invoice"]]
        row_name = _row_value(source_rows[0], "name") if len(source_rows) == 1 else None
        if not isinstance(row_name, str) or not row_name.strip() or len(row_name) > 140:
            fail_declared_vat(frappe, _, "advance_allocation_reference", ALLOCATION_REFERENCE_REVIEW)
        try:
            for field in ("allocated_total_amount", "allocated_taxable_amount", "allocated_tax_amount"):
                declared, prepared = recorded_money(_row_value(source_rows[0], field)), recorded_money(allocation.get(field))
                if (abs(declared) != abs(prepared) or not int(sales_invoice_doc.get("is_return") or 0)
                        and (declared < 0 or prepared < 0)):
                    raise AdvanceLedgerBudgetError("advance_allocation_changed")
        except AdvanceLedgerBudgetError as error:
            fail_declared_vat(frappe, _, "advance_allocation_changed", REVIEW, error.code)
        # Load the original and its children with a current read after all locks;
        # an earlier snapshot must not supply cancelled/reassigned eligibility.
        source = read_issuing_doc(frappe, "Sales Invoice", allocation["advance_invoice"], for_update=True)
        if not is_accepted_advance_sales_invoice(source):
            fail_declared_vat(frappe, _, "advance_ledger_source", REVIEW)
        _validate_same_party_and_currency(sales_invoice_doc, source)
        try:
            plan = read_recorded_release(frappe, sales_invoice_doc, allocation, row_name,
                source=source, account_currency=get_account_currency)
        except AdvanceLedgerBudgetError as error:
            fail_declared_vat(frappe, _, "advance_ledger_components", REVIEW, error.code)
        plans.append(plan)
        for movement in plan.movements:
            if movement.key.role == "receivable":
                append_movement(movement, party_type="Customer", party=sales_invoice_doc.customer,
                    against_voucher_type="Sales Invoice", against_voucher=source.name,
                    voucher_detail_no=fiscal_release_marker(row_name),
                    remarks="Advance payment applied from {0}".format(source.name))
            else:
                # Data attribution separates native merging without causing a
                # non-party against-voucher outstanding update.
                append_movement(movement, voucher_detail_no=row_name,
                    remarks="Advance {0} allocation from {1}".format(movement.key.role, source.name))
        for part in plan.settlements:
            for movement in part.movements:
                target = plan.settlement_target
                destination = bridge_receivable(movement, account=target.account, currency=target.currency,
                    company_currency=sales_invoice_doc.company_currency, transaction_currency=sales_invoice_doc.currency)
                for reference, leg in ((source.name, movement.negate()),
                        (target.name, destination)):
                    append_movement(leg, party_type="Customer", party=sales_invoice_doc.customer,
                        against_voucher_type="Sales Invoice", against_voucher=reference,
                        voucher_detail_no=settlement_marker(row_name, part.kind),
                        remarks="Advance {0} settlement from {1}".format(part.kind, source.name))
    sales_invoice_doc.set_transaction_currency_and_rate_in_gl_map(custom_entries)
    sales_invoice_doc.flags.zatca_advance_ledger_plan = tuple(plans)
    gl_entries.extend(custom_entries)
    return gl_entries


def validate_advance_payment_invoice_cancellation(doc, event=None) -> None:
    """Do not cancel an advance while a submitted final invoice consumes it."""
    if not supports_advance_deduction_schema(doc) or not is_advance_payment_invoice(doc):
        return

    allocated = _submitted_final_allocation_total(str(getattr(doc, "name", "") or ""))
    if allocated > Decimal("0.00"):
        frappe.throw(
            _(
                "Advance payment Sales Invoice {0} is used by submitted final invoices "
                "for {1}. Cancel those final invoices first."
            ).format(doc.name, allocated)
        )


@frappe.whitelist()
def get_advance_allocation_details(advance_invoice: str, final_invoice: str | None = None):
    if not supports_advance_deduction_schema():
        return {}

    advance_invoice = str(advance_invoice or "").strip()
    if not advance_invoice or not frappe.db.exists("Sales Invoice", advance_invoice):
        frappe.throw(_("Sales Invoice not found: {0}").format(advance_invoice))

    advance = read_issuing_doc(frappe, "Sales Invoice", advance_invoice)
    if not frappe.has_permission("Sales Invoice", "read", doc=advance):
        frappe.throw(_("Not permitted to read Sales Invoice {0}.").format(advance_invoice), frappe.PermissionError)
    if not is_accepted_advance_sales_invoice(advance):
        frappe.throw(_("Sales Invoice {0} is not an accepted advance payment invoice.").format(advance_invoice))

    return {
        "payment_entry": advance.get("custom_zatca_payment_entry"),
        "advance_invoice_date": advance.get("posting_date"),
        "advance_status": advance.get("custom_zatca_status"),
        "currency": advance.get("currency"),
        "available_advance_remaining_amount": float(
            get_advance_available_amount(
                advance,
                exclude_sales_invoice=str(final_invoice or "").strip() or None,
            )
        ),
        "advance_total_amount": float(_advance_total_amount(advance)),
        "advance_taxable_amount": float(_advance_taxable_amount(advance)),
        "advance_tax_amount": float(_advance_tax_amount(advance)),
        "available_amount": float(
            get_advance_available_amount(
                advance,
                exclude_sales_invoice=str(final_invoice or "").strip() or None,
            )
        ),
    }


@frappe.whitelist()
@frappe.validate_and_sanitize_search_inputs
def get_available_advance_invoice_query(
    doctype,
    txt,
    searchfield,
    start,
    page_len,
    filters,
):
    """Link query for accepted advance invoices with a remaining direct balance."""
    if not supports_advance_deduction_schema():
        return []

    filters = frappe._dict(filters or {})
    # Never broaden an incomplete parent form into an all-customer query.
    if not str(filters.get("company") or "").strip() or not str(filters.get("customer") or "").strip():
        return []
    marker_field = _advance_marker_field()

    query_filters = {
        "docstatus": 1,
        "is_return": 0,
        marker_field: 1,
        "custom_zatca_status": [
            "in",
            sorted(ACCEPTED_ZATCA_ADVANCE_STATUSES),
        ],
        "name": ["like", f"%{txt}%"],
    }
    for fieldname in ("company", "customer", "currency"):
        if filters.get(fieldname):
            query_filters[fieldname] = filters[fieldname]

    start = max(int(start or 0), 0)
    page_len = max(int(page_len or 20), 1)
    candidates = frappe.get_list(
        "Sales Invoice",
        filters=query_filters,
        fields=["name", "posting_date", "grand_total", "currency"],
        order_by="posting_date desc, name desc",
        start=0,
        page_length=max((start + page_len) * 5, 20),
    )

    result = []
    for candidate in candidates:
        advance = read_issuing_doc(frappe, "Sales Invoice", candidate.name)
        available = get_advance_available_amount(
            advance,
            exclude_sales_invoice=filters.get("final_invoice") or None,
        )
        if available <= Decimal("0.00"):
            continue
        result.append(
            (
                candidate.name,
                candidate.posting_date,
                float(available),
                candidate.currency,
            )
        )
        if len(result) >= start + page_len:
            break

    return result[start : start + page_len]


def ensure_final_sales_invoice_qr_for_print(doc, event=None, force=False):
    """Stage a first advance-aware QR, never repair or replace stored artifacts.

    This keeps existing print formats stable because they continue using doc.ksa_einv_qr.
    ``force`` is retained for call compatibility, not as a preservation bypass.
    A print hook is not an artifact-repair or historical-data migration boundary.

    Applies only when:
    - DocType is Sales Invoice.
    - Document is submitted.
    - Sales Invoice has custom_zatca_advance_deducted_taxable_amount > 0.
    - ksa_einv_qr field exists.

    The initial advance uses its native saved gross and VAT in document
    currency. This print hook does not calculate a later invoice's settlement.
    """
    from frappe.utils import flt

    if getattr(doc, "doctype", None) != "Sales Invoice":
        return

    company_doc = read_issuing_cached_doc(frappe, "Company", doc.company)
    if resolve_zatca_phase(company_doc) == PHASE_2_VALUE:
        # Phase-2 QR must come from the returned ZATCA XML artifact.
        return

    if not supports_advance_deduction_schema(doc):
        return

    if int(getattr(doc, "docstatus", 0) or 0) != 1:
        return

    if not doc.meta.has_field("ksa_einv_qr"):
        return

    # This hook owns initial advances only. Never delete/relink a final invoice's
    # historical attachments based on filename hints, even if force was supplied.
    if not is_advance_payment_invoice(doc):
        return

    advance_taxable = flt(doc.get("custom_zatca_advance_deducted_taxable_amount") or 0)
    if advance_taxable <= 0:
        return

    # Reuse the bounded same-invoice policy, including missing/orphan review.
    # Preserving a link is not proof of valid contents or remote acceptance.
    if _existing_qr_reference(doc):
        return

    import io

    import pyqrcode
    from frappe.utils.file_manager import save_file

    company = read_issuing_doc(frappe, "Company", doc.company)
    if resolve_zatca_phase(company) == PHASE_2_VALUE:
        # Cached eligibility is not enough if the freshly loaded phase changed.
        return

    seller_name, vat_number = phase1_seller_identity(
        company, runtime=frappe, translate=_, allow_english=True)

    # Same explicit conversion as ordinary Phase-1 and XML-derived Phase-2.
    # Do not invent midnight for a missing field. The Phase-2 guard above still
    # preserves the authoritative stored QR and all amount calculations below.
    timestamp = format_zatca_qr_timestamp(doc.posting_date, doc.get("posting_time"))

    amounts = checked_phase1_amounts(doc, runtime=frappe, translate=_)

    try:
        payload = encode_phase1_qr(
            seller_name=str(seller_name or ""), vat_number=str(vat_number or ""),
            timestamp=timestamp, invoice_total=amounts.invoice_total,
            vat_total=amounts.vat_total,
        )
    except Phase1QREncodingError as error:
        invalid_tag = error.tag
    else:
        invalid_tag = None
    if invalid_tag is not None:
        frappe.throw(_(PHASE1_QR_VALUE_ERROR).format(invalid_tag))

    png = io.BytesIO()
    pyqrcode.create(payload, error="L").png(png, scale=4, quiet_zone=4)

    file_name = f"QR-ZATCA-Advance-Aware-{doc.name}.png"

    file_doc = save_file(
        file_name,
        png.getvalue(),
        "Sales Invoice",
        doc.name,
        is_private=0,
    )

    file_doc.attached_to_field = "ksa_einv_qr"
    file_doc.save(ignore_permissions=True)

    frappe.db.set_value(
        "Sales Invoice",
        doc.name,
        "ksa_einv_qr",
        file_doc.file_url,
        update_modified=False,
    )

    doc.ksa_einv_qr = file_doc.file_url
