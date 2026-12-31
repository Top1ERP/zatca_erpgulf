"""
This module contains utilities for ZATCA 2024 e-invoicing.
Includes functions for XML parsing, API interactions, and custom handling.

Modified to build invoice totals and tax breakdowns from line-level net amounts,
so distributed invoice discounts are reflected in item net values and are not
sent again as document-level allowance amounts.
"""

from .issuing_reads import read_issuing_doc
import json
import xml.etree.ElementTree as ET
from decimal import Decimal, ROUND_HALF_UP

import frappe
from zatca_erpgulf.zatca_erpgulf.template_vat_source import DeclaredVatContext, DeclaredVatError, fail_declared_vat
from frappe import _
from zatca_erpgulf.ksa_compliance.vat_math import vat_from_group
from zatca_erpgulf.ksa_compliance.native_rounding import RoundingSourceError, rounding_disabled
# Keep the full-detail import available as an integration compatibility alias.
from zatca_erpgulf.ksa_compliance.tax_details import (
    get_item_tax_detail,
    get_item_tax_rate,
    resolve_non_template_tax_rate,
)

TAX_CALCULATION_ERROR = "Tax Calculation Error"
CAC_TAX_TOTAL = "cac:TaxTotal"
TWOPLACES = Decimal("0.01")


def q2(value):
    """Quantize to 2 decimal places using ROUND_HALF_UP."""
    return Decimal(str(value)).quantize(TWOPLACES, rounding=ROUND_HALF_UP)


def abs_q2(value):
    """Absolute quantized decimal."""
    return q2(abs(value))


def get_exemption_reason_map():
    """Mapping of the exception reason code according to the reason code."""
    return {
        "VATEX-SA-29": (
            "Financial services mentioned in Article 29 of the VAT Regulations"
        ),
        "VATEX-SA-29-7": (
            "Life insurance services mentioned in Article 29 of the VAT Regulations"
        ),
        "VATEX-SA-30": (
            "Real estate transactions mentioned in Article 30 of the VAT Regulations"
        ),
        "VATEX-SA-32": "Export of goods",
        "VATEX-SA-33": "Export of services",
        "VATEX-SA-34-1": "The international transport of Goods",
        "VATEX-SA-34-2": "International transport of passengers",
        "VATEX-SA-34-3": (
            "Services directly connected and incidental to a Supply of "
            "international passenger transport"
        ),
        "VATEX-SA-34-4": "Supply of a qualifying means of transport",
        "VATEX-SA-34-5": (
            "Any services relating to Goods or passenger transportation, as defined "
            "in article twenty five of these Regulations"
        ),
        "VATEX-SA-35": "Medicines and medical equipment",
        "VATEX-SA-36": "Qualifying metals",
        "VATEX-SA-EDU": "Private education to citizen",
        "VATEX-SA-HEA": "Private healthcare to citizen",
        "VATEX-SA-MLTRY": "Supply of qualified military goods",
        "VATEX-SA-OOS": "",
    }


def resolve_exemption_reason_text(code, transaction_reason=None):
    """Return official text, or taxpayer-supplied text for OOS."""
    if code == "VATEX-SA-OOS":
        return str(transaction_reason or "").strip()
    return get_exemption_reason_map().get(code, "")


def get_tax_for_item(full_string, item):
    """
    Extracts the tax amount and tax percentage for a specific item
    from a JSON-encoded string.
    """
    try:
        data = json.loads(full_string)
        tax_percentage = data.get(item, [0, 0])[0]
        tax_amount = data.get(item, [0, 0])[1]
        return tax_amount, tax_percentage
    except json.JSONDecodeError as e:
        frappe.throw(_("JSON decoding error occurred in tax for item: " + str(e)))
    except KeyError as e:
        frappe.throw(_(f"Key error occurred while accessing item '{item}': " + str(e)))
    except TypeError as e:
        frappe.throw(_("Type error occurred in tax for item: " + str(e)))
    return None, None


def get_tax_total_from_items(sales_invoice_doc):
    """Get tax total for items using line-level net amounts and line-level rounding."""
    try:
        total_tax = Decimal("0.00")
        for single_item in sales_invoice_doc.items:
            tax_percent = get_item_tax_rate(sales_invoice_doc, single_item)
            net_amount = _get_item_net_amount(single_item, sales_invoice_doc.currency)
            tax_percent = Decimal(str(tax_percent or 0))
            line_tax = q2(net_amount * tax_percent / Decimal("100"))
            total_tax += line_tax
        return q2(total_tax)
    except AttributeError as e:
        frappe.throw(
            _(
                f"AttributeError in get_tax_total_from_items: {str(e)}",
                TAX_CALCULATION_ERROR,
            )
        )
    except KeyError as e:
        frappe.throw(
            _(f"KeyError in get_tax_total_from_items: {str(e)}", TAX_CALCULATION_ERROR)
        )
    except TypeError as e:
        frappe.throw(
            _(f"TypeError in get_tax_total_from_items: {str(e)}", TAX_CALCULATION_ERROR)
        )
    return Decimal("0.00")


def _get_zatca_category_code(category):
    """Map ZATCA category label to XML code."""
    if category == "Standard":
        return "S"
    if category == "Zero Rated":
        return "Z"
    if category == "Exempted":
        return "E"
    if category == "Services outside scope of tax / Not subject to VAT":
        return "O"
    return "S"


def _add_tax_category(parent, zatca_tax_category, tax_rate, exemption_reason_code=None, transaction_reason=None):
    """Append cac:TaxCategory and cac:TaxScheme."""
    cac_taxcategory = ET.SubElement(parent, "cac:TaxCategory")

    cbc_id = ET.SubElement(cac_taxcategory, "cbc:ID")
    cbc_id.text = _get_zatca_category_code(zatca_tax_category)

    cbc_percent = ET.SubElement(cac_taxcategory, "cbc:Percent")
    cbc_percent.text = f"{Decimal(str(tax_rate)):.2f}"

    if zatca_tax_category != "Standard" and exemption_reason_code:
        exemption_reason_map = get_exemption_reason_map()

        cbc_reason_code = ET.SubElement(
            cac_taxcategory, "cbc:TaxExemptionReasonCode"
        )
        cbc_reason_code.text = exemption_reason_code

        cbc_reason = ET.SubElement(cac_taxcategory, "cbc:TaxExemptionReason")
        reason_text = resolve_exemption_reason_text(
            exemption_reason_code, transaction_reason
        )
        if reason_text:
            cbc_reason.text = reason_text

    cac_taxscheme = ET.SubElement(cac_taxcategory, "cac:TaxScheme")
    cbc_scheme_id = ET.SubElement(cac_taxscheme, "cbc:ID")
    cbc_scheme_id.text = "VAT"


# ---------------------------------------------------------------------------
# Line-based helpers (new source of truth)
# ---------------------------------------------------------------------------

def _get_item_net_amount(item, currency):
    """Get line net amount using invoice currency/company currency consistently."""
    if currency == "SAR":
        value = (
            item.get("base_net_amount")
            if item.get("base_net_amount") is not None
            else item.get("base_amount", 0)
        )
    else:
        value = (
            item.get("net_amount")
            if item.get("net_amount") is not None
            else item.get("amount", 0)
        )
    return q2(abs(value or 0))


def _get_item_tax_rate_without_template(sales_invoice_doc, item):
    """Use shared selection while retaining this route's rounding and empty zero."""
    found, rate = resolve_non_template_tax_rate(
        sales_invoice_doc, item, read_rate=get_item_tax_rate, quantize=q2,
    )
    return rate if found else Decimal("0.00")


def _sum_line_net_amounts(sales_invoice_doc):
    """Sum all line net amounts; distributed discount is already reflected here."""
    total = Decimal("0.00")
    for item in sales_invoice_doc.items:
        total += _get_item_net_amount(item, sales_invoice_doc.currency)
    return q2(total)



def _get_invoice_level_zatca_tax_source(sales_invoice_doc):
    """Resolve invoice-level ZATCA fields, preferring Sales Invoice values."""
    template_category = None
    template_exemption_reason = None
    taxes_and_charges = sales_invoice_doc.get("taxes_and_charges")
    if taxes_and_charges:
        try:
            template_doc = read_issuing_doc(frappe, "Sales Taxes and Charges Template", taxes_and_charges)
            template_category = template_doc.get("custom_zatca_tax_category")
            template_exemption_reason = template_doc.get("custom_exemption_reason_code")
        except Exception:
            pass

    invoice_category = sales_invoice_doc.get("custom_zatca_tax_category")
    invoice_reason = sales_invoice_doc.get("custom_exemption_reason_code")
    tax_category = invoice_category or template_category or "Standard"
    exemption_reason_code = invoice_reason or template_exemption_reason
    return tax_category, exemption_reason_code


def _new_tax_rate_bucket(category, rate, exemption_reason_code, *, include_sar=False):
    """Create zeroed accumulators; callers own source selection and rounding."""
    row = {
        "zatca_tax_category": category,
        "taxable_amount": Decimal("0.00"),
        "tax_amount": Decimal("0.00"),
    }
    if include_sar:
        row["sar_tax_amount"] = Decimal("0.00")
    row["tax_rate"] = rate
    row["exemption_reason_code"] = exemption_reason_code if category != "Standard" else None
    return row


def _get_tax_breakdown_without_template(sales_invoice_doc):
    """Build separate net/tax subtotals for each selected non-template rate."""
    tax_category, exemption_reason_code = _get_invoice_level_zatca_tax_source(sales_invoice_doc)
    # Retain the original whole-document net read/validation before rate reads.
    taxable_amount = _sum_line_net_amounts(sales_invoice_doc)
    groups = {}
    for item in sales_invoice_doc.items:
        item_tax_rate = _get_item_tax_rate_without_template(sales_invoice_doc, item)
        item_net_amount = _get_item_net_amount(item, sales_invoice_doc.currency)
        # NaN does not equal itself; use a stable diagnostic key.
        rate_key = item_tax_rate if item_tax_rate.is_finite() else None
        if rate_key not in groups:
            groups[rate_key] = _new_tax_rate_bucket(
                tax_category, item_tax_rate, exemption_reason_code
            )
        row = groups[rate_key]
        row["taxable_amount"] += item_net_amount

    if not groups:
        groups[Decimal("0.00")] = _new_tax_rate_bucket(
            tax_category, Decimal("0.00"), exemption_reason_code
        )
        groups[Decimal("0.00")]["taxable_amount"] = taxable_amount
    elif len(groups) == 1:
        # Keep the original aggregate source for homogeneous invoices.
        next(iter(groups.values()))["taxable_amount"] = taxable_amount
    for row in groups.values():
        row["taxable_amount"] = q2(row["taxable_amount"])
        row["tax_amount"] = vat_from_group(row["taxable_amount"], row["tax_rate"])
        row["tax_rate"] = q2(row["tax_rate"])
    return list(groups.values())


def _get_tax_breakdown_with_template(sales_invoice_doc):
    """Build VAT breakdown from line net amounts grouped by item tax template category."""
    tax_category_totals = {}
    currency = sales_invoice_doc.currency

    vat_context = DeclaredVatContext(sales_invoice_doc, frappe, _)
    for item in sales_invoice_doc.items:
        item_tax_template = vat_context.get_template(item.item_tax_template)
        zatca_tax_category = item_tax_template.custom_zatca_tax_category
        selected_vat_row = vat_context.row(item_tax_template)
        tax_rate = (
            Decimal(str(selected_vat_row.tax_rate))
            if selected_vat_row is not None else (
                Decimal(str(item_tax_template.taxes[0].tax_rate))
                if item_tax_template.taxes else Decimal("15.00")
            )
        )
        exemption_reason_code = item_tax_template.custom_exemption_reason_code
        item_net_amount = _get_item_net_amount(item, currency)

        key = (zatca_tax_category, q2(tax_rate), exemption_reason_code)
        if key not in tax_category_totals:
            tax_category_totals[key] = {
                "zatca_tax_category": zatca_tax_category,
                "taxable_amount": Decimal("0.00"),
                "tax_amount": Decimal("0.00"),
                "tax_rate": q2(tax_rate),
                "exemption_reason_code": exemption_reason_code,
            }

        tax_category_totals[key]["taxable_amount"] += item_net_amount

    result = []
    for _group_key, totals in tax_category_totals.items():
        totals["taxable_amount"] = q2(totals["taxable_amount"])
        totals["tax_amount"] = vat_from_group(totals["taxable_amount"], totals["tax_rate"])
        result.append(totals)

    return result


def _append_tax_totals(invoice, currency, tax_breakdown, sales_invoice_doc):
    """
    Append the required invoice-level cac:TaxTotal blocks and return
    (document_currency_tax_total, subtotal_tax_sum).

    ZATCA requires:
    1) exactly one TaxTotal WITH TaxSubtotal(s), and
    2) exactly one TaxTotal WITHOUT TaxSubtotal(s) when TaxCurrencyCode exists.

    TaxCurrencyCode is always SAR in KSA invoices, so we always generate:
    - one detailed TaxTotal in the document currency (with TaxSubtotal blocks)
    - one summary-only TaxTotal in SAR (without TaxSubtotal)
    """
    total_tax = q2(sum(row["tax_amount"] for row in tax_breakdown))
    subtotal_tax_sum = Decimal("0.00")

    # 1) Detailed TaxTotal (with TaxSubtotal) in document currency
    cac_taxtotal_detailed = ET.SubElement(invoice, CAC_TAX_TOTAL)
    cbc_taxamount_detailed = ET.SubElement(cac_taxtotal_detailed, "cbc:TaxAmount")
    cbc_taxamount_detailed.set("currencyID", currency)
    cbc_taxamount_detailed.text = str(total_tax)

    for row in tax_breakdown:
        cac_taxsubtotal = ET.SubElement(cac_taxtotal_detailed, "cac:TaxSubtotal")

        cbc_taxableamount = ET.SubElement(cac_taxsubtotal, "cbc:TaxableAmount")
        cbc_taxableamount.set("currencyID", currency)
        cbc_taxableamount.text = str(q2(row["taxable_amount"]))

        cbc_taxamount_2 = ET.SubElement(cac_taxsubtotal, "cbc:TaxAmount")
        cbc_taxamount_2.set("currencyID", currency)
        cbc_taxamount_2.text = str(q2(row["tax_amount"]))

        subtotal_tax_sum += q2(row["tax_amount"])

        _add_tax_category(
            cac_taxsubtotal,
            row["zatca_tax_category"],
            row["tax_rate"],
            row["exemption_reason_code"]
            if row["zatca_tax_category"] != "Standard"
            else None,
            sales_invoice_doc.get("custom_exemption_reason"),
        )

    # 2) Summary-only TaxTotal (without TaxSubtotal) in SAR
    if currency == "SAR":
        accounting_tax_total = total_tax
    else:
        accounting_tax_total = q2(sales_invoice_doc.base_total_taxes_and_charges or 0)
        if int(getattr(sales_invoice_doc, "is_return", 0) or 0) == 1:
            accounting_tax_total = abs(accounting_tax_total)

    cac_taxtotal_summary = ET.SubElement(invoice, CAC_TAX_TOTAL)
    cbc_taxamount_summary = ET.SubElement(cac_taxtotal_summary, "cbc:TaxAmount")
    cbc_taxamount_summary.set("currencyID", "SAR")
    cbc_taxamount_summary.text = str(accounting_tax_total)

    return total_tax, q2(subtotal_tax_sum)


def _get_prepaid_amount_from_direct_allocations(sales_invoice_doc):
    from zatca_erpgulf.zatca_erpgulf.advance_deduction import (
        get_direct_advance_prepaid_amount,
    )

    prepaid_amount = q2(
        get_direct_advance_prepaid_amount(sales_invoice_doc, strict=True)
    )
    # Returns keep the reversal negative in ERPNext/accounting, but ZATCA
    # monetary amounts in the credit-note XML are emitted as positive values.
    if int(getattr(sales_invoice_doc, "is_return", 0) or 0) == 1:
        prepaid_amount = abs(prepaid_amount)
    return prepaid_amount


def _get_prepaid_amount(sales_invoice_doc):
    # The independent child table is the sole source of final-invoice allocation.
    # Payment Entry, Sales Invoice.advances, and legacy custom tables are excluded.
    return _get_prepaid_amount_from_direct_allocations(sales_invoice_doc)


ROUNDING_REVIEW = "The invoice rounding controls could not be verified. Recalculate the invoice and review its rounding settings."


def _get_payable_rounding_amount(sales_invoice_doc):
    """Render native saved BT-114 in the same direction as credit-note totals.

    Native controllers own schema/Global Defaults. Consolidated saved nonzero
    adjustments precede later disable settings. Old partial Sales helper inputs
    without either controller or disable field retain their enabled fallback.
    No total, fraction, FX conversion or ERP rounding is recalculated here.
    """
    try:
        disabled = rounding_disabled(sales_invoice_doc, flag=int, amount=q2,
                                      missing_disabled=False)
        if disabled:
            return Decimal("0.00")
        adjustment = q2(getattr(sales_invoice_doc, "rounding_adjustment", 0) or 0)
        if not adjustment.is_finite():
            raise ValueError("rounding_adjustment_nonfinite")
        if int(getattr(sales_invoice_doc, "is_return", 0) or 0) == 1:
            adjustment = -adjustment
        return adjustment
    except (RoundingSourceError, ValueError, TypeError, ArithmeticError) as error:
        fail_declared_vat(frappe, _, "invoice_rounding_source", ROUNDING_REVIEW,
                         type(error).__name__)


def _validate_tax_equations(
    currency,
    tax_exclusive_amount,
    tax_amount,
    tax_inclusive_amount,
    payable_amount,
    prepaid_amount=Decimal("0.00"),
    payable_rounding_amount=Decimal("0.00"),
    tax_subtotal_amount=None,
    context="",
):
    """
    Validate internal XML equations before sending to ZATCA.
    Raises frappe.throw on mismatch.
    """
    tax_exclusive_amount = q2(tax_exclusive_amount)
    tax_amount = q2(tax_amount)
    tax_inclusive_amount = q2(tax_inclusive_amount)
    payable_amount = q2(payable_amount)
    prepaid_amount = q2(prepaid_amount)
    payable_rounding_amount = q2(payable_rounding_amount)

    expected_tax_inclusive = q2(tax_exclusive_amount + tax_amount)
    if tax_inclusive_amount != expected_tax_inclusive:
        frappe.throw(
            _(
                f"ZATCA pre-validation failed {context}: "
                f"TaxInclusiveAmount mismatch in {currency}. "
                f"Expected {expected_tax_inclusive} = TaxExclusiveAmount "
                f"{tax_exclusive_amount} + TaxAmount {tax_amount}, "
                f"but found {tax_inclusive_amount}."
            )
        )

    expected_payable = q2(
        tax_inclusive_amount - prepaid_amount + payable_rounding_amount
    )
    if payable_amount != expected_payable:
        frappe.throw(
            _(
                f"ZATCA pre-validation failed {context}: "
                f"PayableAmount mismatch in {currency}. "
                f"Expected {expected_payable} = TaxInclusiveAmount "
                f"{tax_inclusive_amount} - PrepaidAmount {prepaid_amount}, "
                f"but found {payable_amount}."
            )
        )

    if tax_subtotal_amount is not None:
        tax_subtotal_amount = q2(tax_subtotal_amount)
        if tax_subtotal_amount != tax_amount:
            frappe.throw(
                _(
                    f"ZATCA pre-validation failed {context}: "
                    f"TaxSubtotal TaxAmount mismatch in {currency}. "
                    f"TaxTotal is {tax_amount}, but TaxSubtotal is {tax_subtotal_amount}."
                )
            )


def _build_legal_monetary_total(
    invoice,
    currency,
    line_extension_amount,
    tax_exclusive_amount,
    tax_amount,
    discount_amount,
    prepaid_amount=Decimal("0.00"),
    payable_rounding_amount=Decimal("0.00"),
):
    """Create cac:LegalMonetaryTotal block."""
    totals = ET.SubElement(invoice, "cac:LegalMonetaryTotal")

    line_extension_amount = q2(line_extension_amount)
    tax_exclusive_amount = q2(tax_exclusive_amount)
    tax_amount = q2(tax_amount)
    discount_amount = q2(discount_amount)
    prepaid_amount = q2(prepaid_amount)
    payable_rounding_amount = q2(payable_rounding_amount)

    cbc_lineextensionamount = ET.SubElement(totals, "cbc:LineExtensionAmount")
    cbc_lineextensionamount.set("currencyID", currency)
    cbc_lineextensionamount.text = str(line_extension_amount)

    cbc_taxexclusiveamount = ET.SubElement(totals, "cbc:TaxExclusiveAmount")
    cbc_taxexclusiveamount.set("currencyID", currency)
    cbc_taxexclusiveamount.text = str(tax_exclusive_amount)

    tax_inclusive_amount = q2(tax_exclusive_amount + tax_amount)

    cbc_taxinclusiveamount = ET.SubElement(totals, "cbc:TaxInclusiveAmount")
    cbc_taxinclusiveamount.set("currencyID", currency)
    cbc_taxinclusiveamount.text = str(tax_inclusive_amount)

    cbc_allowancetotalamount = ET.SubElement(totals, "cbc:AllowanceTotalAmount")
    cbc_allowancetotalamount.set("currencyID", currency)
    cbc_allowancetotalamount.text = str(discount_amount)

    if prepaid_amount != Decimal("0.00"):
        cbc_prepaidamount = ET.SubElement(totals, "cbc:PrepaidAmount")
        cbc_prepaidamount.set("currencyID", currency)
        cbc_prepaidamount.text = str(prepaid_amount)

    if prepaid_amount > tax_inclusive_amount:
        frappe.throw(
            _(
                f"ZATCA PrepaidAmount cannot exceed TaxInclusiveAmount in {currency}. "
                f"PrepaidAmount is {prepaid_amount}, TaxInclusiveAmount is {tax_inclusive_amount}."
            )
        )

    if payable_rounding_amount:
        cbc_payable_rounding = ET.SubElement(
            totals, "cbc:PayableRoundingAmount"
        )
        cbc_payable_rounding.set("currencyID", currency)
        cbc_payable_rounding.text = str(payable_rounding_amount)

    payable_amount = q2(
        tax_inclusive_amount - prepaid_amount + payable_rounding_amount
    )

    cbc_payableamount = ET.SubElement(totals, "cbc:PayableAmount")
    cbc_payableamount.set("currencyID", currency)
    cbc_payableamount.text = str(payable_amount)

    _validate_tax_equations(
        currency=currency,
        tax_exclusive_amount=tax_exclusive_amount,
        tax_amount=tax_amount,
        tax_inclusive_amount=tax_inclusive_amount,
        payable_amount=payable_amount,
        prepaid_amount=prepaid_amount,
        payable_rounding_amount=payable_rounding_amount,
        context="[LegalMonetaryTotal]",
    )

    return totals


def tax_data(invoice, sales_invoice_doc):
    """Extract tax data without item tax template, using line-level net amounts."""
    try:
        currency = sales_invoice_doc.currency
        prepaid_amount = _get_prepaid_amount(sales_invoice_doc)
        payable_rounding_amount = _get_payable_rounding_amount(sales_invoice_doc)

        tax_breakdown = _get_tax_breakdown_without_template(sales_invoice_doc)
        taxable_amount = q2(sum(row["taxable_amount"] for row in tax_breakdown))
        line_extension_amount = taxable_amount
        total_tax, subtotal_tax_sum = _append_tax_totals(
            invoice, currency, tax_breakdown, sales_invoice_doc
        )

        from zatca_erpgulf.ksa_compliance.discount_payable_rounding import discount_payable_adjustment
        payable_rounding_amount += discount_payable_adjustment(sales_invoice_doc,
            taxable_amount, total_tax, amount=q2)

        # Discount already distributed to item net amounts.
        discount_amount = Decimal("0.00")

        _validate_tax_equations(
            currency=currency,
            tax_exclusive_amount=taxable_amount,
            tax_amount=total_tax,
            tax_inclusive_amount=q2(taxable_amount + total_tax),
            payable_amount=q2(
                q2(taxable_amount + total_tax)
                - prepaid_amount
                + payable_rounding_amount
            ),
            prepaid_amount=prepaid_amount,
            payable_rounding_amount=payable_rounding_amount,
            tax_subtotal_amount=subtotal_tax_sum,
            context="[tax_data]",
        )

        _build_legal_monetary_total(
            invoice=invoice,
            currency=currency,
            line_extension_amount=line_extension_amount,
            tax_exclusive_amount=taxable_amount,
            tax_amount=total_tax,
            discount_amount=discount_amount,
            prepaid_amount=prepaid_amount,
            payable_rounding_amount=payable_rounding_amount,
        )

        return invoice

    except DeclaredVatError:
        raise
    except Exception as e:
        frappe.throw(_(f"Data processing error in tax data: {str(e)}"))
        return None


def tax_data_with_template(invoice, sales_invoice_doc):
    """Add tax data with item tax template to the XML using line-level net amounts."""
    try:
        currency = sales_invoice_doc.currency
        prepaid_amount = _get_prepaid_amount(sales_invoice_doc)
        payable_rounding_amount = _get_payable_rounding_amount(sales_invoice_doc)

        tax_breakdown = _get_tax_breakdown_with_template(sales_invoice_doc)
        tax_exclusive_amount = q2(sum(row["taxable_amount"] for row in tax_breakdown))
        line_extension_amount = tax_exclusive_amount

        total_tax, subtotal_tax_sum = _append_tax_totals(
            invoice, currency, tax_breakdown, sales_invoice_doc
        )

        from zatca_erpgulf.ksa_compliance.discount_payable_rounding import discount_payable_adjustment
        payable_rounding_amount += discount_payable_adjustment(sales_invoice_doc,
            tax_exclusive_amount, total_tax, amount=q2)

        # Discount already distributed to item net amounts.
        discount_amount = Decimal("0.00")

        _validate_tax_equations(
            currency=currency,
            tax_exclusive_amount=tax_exclusive_amount,
            tax_amount=total_tax,
            tax_inclusive_amount=q2(tax_exclusive_amount + total_tax),
            payable_amount=q2(
                q2(tax_exclusive_amount + total_tax)
                - prepaid_amount
                + payable_rounding_amount
            ),
            prepaid_amount=prepaid_amount,
            payable_rounding_amount=payable_rounding_amount,
            tax_subtotal_amount=subtotal_tax_sum,
            context="[tax_data_with_template]",
        )

        _build_legal_monetary_total(
            invoice=invoice,
            currency=currency,
            line_extension_amount=line_extension_amount,
            tax_exclusive_amount=tax_exclusive_amount,
            tax_amount=total_tax,
            discount_amount=discount_amount,
            prepaid_amount=prepaid_amount,
            payable_rounding_amount=payable_rounding_amount,
        )

        return invoice

    except DeclaredVatError:
        raise
    except Exception as e:
        frappe.throw(_(f"Data processing error in tax data template: {str(e)}"))
        return None
