"""Frozen complete pre-fix functions from f60c85c805e0ff895ed2590ab196de0186c954f1; test data only."""
from __future__ import annotations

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

    invoice_rate = q2(getattr(sales_invoice_doc, "conversion_rate", 1) or 1)
    advance_rate = q2(getattr(advance, "conversion_rate", 1) or 1)
    if invoice_rate != advance_rate:
        frappe.throw(
            _(
                "Advance payment Sales Invoice {0} exchange rate is {1}, but this "
                "Sales Invoice exchange rate is {2}."
            ).format(advance.name, advance_rate, invoice_rate)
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
    final_rate = q2(getattr(sales_invoice_doc, "conversion_rate", 1) or 1)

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
            or q2(getattr(advance, "conversion_rate", 1) or 1) != final_rate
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


def append_advance_deduction_gl_entries(sales_invoice_doc, gl_entries: list) -> list:
    """Append the accounting release for directly allocated advance invoices.

    The original advance invoice credited its selected advance-income account and
    its VAT account. The final invoice therefore debits those same accounts and
    credits the customer's receivable by the applied tax-inclusive amount.
    """
    if not supports_advance_deduction_schema(sales_invoice_doc):
        return gl_entries

    if is_advance_payment_invoice(sales_invoice_doc):
        return gl_entries

    rows = getattr(
        getattr(sales_invoice_doc, "flags", None),
        "zatca_direct_advance_rows",
        None,
    )
    if rows is None:
        rows = get_direct_advance_deduction_rows(sales_invoice_doc, strict=False)
    if not rows:
        return gl_entries

    from erpnext.accounts.utils import get_account_currency

    company_currency = str(getattr(sales_invoice_doc, "company_currency", "") or "")
    invoice_currency = str(getattr(sales_invoice_doc, "currency", "") or "")
    conversion_rate = q2(getattr(sales_invoice_doc, "conversion_rate", 1) or 1)
    party_account_currency = str(
        getattr(sales_invoice_doc, "party_account_currency", "") or company_currency
    )

    def account_amount(account: str, transaction_amount: Decimal) -> tuple[Decimal, Decimal]:
        base_amount = q2(transaction_amount * conversion_rate)
        currency = get_account_currency(account)
        if currency == company_currency:
            return base_amount, base_amount
        if currency == invoice_currency:
            return base_amount, transaction_amount
        frappe.throw(
            _(
                "Account {0} currency {1} must match either Company Currency {2} "
                "or Sales Invoice Currency {3} for an advance deduction."
            ).format(account, currency, company_currency, invoice_currency)
        )

    custom_entries = []
    for allocation in rows:
        allocation_start = len(custom_entries)
        debit_accounts: list[str] = []
        gross_amount = q2(allocation["allocated_total_amount"])
        reversal = gross_amount < 0

        for component in allocation["income_breakdown"]:
            amount = abs(q2(component["allocated_amount"]))
            if not amount:
                continue
            account = component["account"]
            base_amount, amount_in_account_currency = account_amount(account, amount)
            debit_accounts.append(account)
            values = {
                "account": account,
                "against": sales_invoice_doc.customer,
                "cost_center": component.get("cost_center"),
                "project": component.get("project"),
                "remarks": _("Advance allocation from {0}").format(allocation["advance_invoice"]),
            }
            side = "credit" if reversal else "debit"
            values.update({side: float(base_amount), f"{side}_in_account_currency": float(amount_in_account_currency), f"{side}_in_transaction_currency": float(amount)})
            custom_entries.append(
                sales_invoice_doc.get_gl_dict(
                    values,
                    get_account_currency(account),
                    item=sales_invoice_doc,
                )
            )

        for component in allocation["tax_breakdown"]:
            amount = abs(q2(component["allocated_amount"]))
            if not amount:
                continue
            account = component["account"]
            base_amount, amount_in_account_currency = account_amount(account, amount)
            debit_accounts.append(account)
            values = {
                "account": account,
                "against": sales_invoice_doc.customer,
                "cost_center": component.get("cost_center"),
                "remarks": _("Advance VAT allocation from {0}").format(allocation["advance_invoice"]),
            }
            side = "credit" if reversal else "debit"
            values.update({side: float(base_amount), f"{side}_in_account_currency": float(amount_in_account_currency), f"{side}_in_transaction_currency": float(amount)})
            custom_entries.append(
                sales_invoice_doc.get_gl_dict(
                    values,
                    get_account_currency(account),
                    item=sales_invoice_doc,
                )
            )

        for component in allocation.get("rounding_breakdown", []):
            signed_amount = q2(component["allocated_amount"])
            if not signed_amount:
                continue
            account = component["account"]
            amount = abs(signed_amount)
            base_amount, amount_in_account_currency = account_amount(account, amount)
            values = {
                "account": account,
                "against": sales_invoice_doc.customer,
                "cost_center": component.get("cost_center"),
                "remarks": _("Advance rounding allocation from {0}").format(
                    allocation["advance_invoice"]
                ),
            }
            if signed_amount > 0:
                debit_accounts.append(account)
                values.update(
                    {
                        "debit": float(base_amount),
                        "debit_in_account_currency": float(amount_in_account_currency),
                        "debit_in_transaction_currency": float(amount),
                    }
                )
            else:
                values.update(
                    {
                        "credit": float(base_amount),
                        "credit_in_account_currency": float(amount_in_account_currency),
                        "credit_in_transaction_currency": float(amount),
                    }
                )
            custom_entries.append(
                sales_invoice_doc.get_gl_dict(
                    values,
                    get_account_currency(account),
                    item=sales_invoice_doc,
                )
            )

        base_gross = q2(abs(gross_amount) * conversion_rate)
        allocation_entries = custom_entries[allocation_start:]
        base_net_debit = q2(
            sum(
                (
                    q2(entry.get("debit", 0)) - q2(entry.get("credit", 0))
                    for entry in allocation_entries
                ),
                Decimal("0.00"),
            )
        )
        expected_net = -base_gross if reversal else base_gross
        base_rounding_delta = q2(expected_net - base_net_debit)
        if base_rounding_delta and allocation_entries:
            last_debit = next(
                (
                    entry
                    for entry in reversed(allocation_entries)
                    if q2(entry.get("debit", 0)) > 0 or q2(entry.get("credit", 0)) > 0
                ),
                None,
            )
            if not last_debit:
                frappe.throw(_("Advance deduction could not balance its base-currency entries."))
            side = "credit" if reversal else "debit"
            last_debit[side] = float(q2(last_debit.get(side, 0) + base_rounding_delta))
            if last_debit.get("account_currency") == company_currency:
                last_debit[f"{side}_in_account_currency"] = last_debit[side]

        if party_account_currency == company_currency:
            credit_in_account_currency = base_gross
        elif party_account_currency == invoice_currency:
            credit_in_account_currency = gross_amount
        else:
            frappe.throw(
                _(
                    "Customer account currency {0} must match either Company Currency {1} "
                    "or Sales Invoice Currency {2} for an advance deduction."
                ).format(party_account_currency, company_currency, invoice_currency)
            )

        party_side = "debit" if reversal else "credit"
        custom_entries.append(
            sales_invoice_doc.get_gl_dict(
                {
                    "account": sales_invoice_doc.debit_to,
                    "party_type": "Customer",
                    "party": sales_invoice_doc.customer,
                    "against": ", ".join(sorted(set(debit_accounts))),
                    party_side: float(base_gross),
                    f"{party_side}_in_account_currency": float(credit_in_account_currency),
                    f"{party_side}_in_transaction_currency": float(abs(gross_amount)),
                    "against_voucher_type": "Sales Invoice",
                    "against_voucher": allocation["advance_invoice"],
                    "cost_center": getattr(sales_invoice_doc, "cost_center", None),
                    "project": getattr(sales_invoice_doc, "project", None),
                    "remarks": _("Advance payment applied from {0}").format(
                        allocation["advance_invoice"]
                    ),
                },
                party_account_currency,
                item=sales_invoice_doc,
            )
        )

    sales_invoice_doc.set_transaction_currency_and_rate_in_gl_map(custom_entries)
    gl_entries.extend(custom_entries)
    return gl_entries
