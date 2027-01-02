"""
This module contains utilities for ZATCA 2024 e-invoicing.
Includes functions for XML parsing, API interactions, and custom handling.
"""

from .issuing_reads import read_issuing_doc
from decimal import Decimal, ROUND_DOWN, ROUND_HALF_UP
import re
from html import unescape
from math import isfinite
from zatca_erpgulf.ksa_compliance.vat_math import vat_from_group
import xml.etree.ElementTree as ET
from xml.dom import minidom
from datetime import datetime
from frappe.utils.data import get_time
# Keep the full-detail import available as an integration compatibility alias.
from zatca_erpgulf.ksa_compliance.tax_details import (
    get_item_tax_detail,
    get_item_tax_rate,
    resolve_non_template_tax_rate,
)
import frappe
from zatca_erpgulf.zatca_erpgulf.template_vat_source import DeclaredVatContext
import json
from frappe import _
from zatca_erpgulf.zatca_erpgulf.xml_tax_data import (
    get_exemption_reason_map,
    _new_tax_rate_bucket,
    resolve_exemption_reason_text,
)
from zatca_erpgulf.zatca_erpgulf.zatca_runtime import (
    is_advance_payment_invoice,
    supports_advance_deduction_schema,
)


ITEM_TAX_TEMPLATE = "Item Tax Template"
CAC_TAX_TOTAL = "cac:TaxTotal"
CBC_TAX_AMOUNT = "cbc:TaxAmount"
CAC_TAX_SUBTOTAL = "cac:TaxSubtotal"
CBC_TAXABLE_AMOUNT = "cbc:TaxableAmount"
ZERO_RATED = "Zero Rated"
OUTSIDE_SCOPE = "Services outside scope of tax / Not subject to VAT"
UBL_NAMESPACES = {
    "cac": "urn:oasis:names:specification:ubl:schema:xsd:CommonAggregateComponents-2",
    "cbc": "urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2",
}


def _xml_local_name(tag):
    return str(tag or "").split("}", 1)[-1].split(":", 1)[-1]


def _invoice_line_nodes(invoice):
    """Find InvoiceLine nodes in both literal-prefix and namespace XML trees."""
    return [node for node in list(invoice) if _xml_local_name(node.tag) == "InvoiceLine"]


def _child_local(node, name):
    return next((child for child in list(node) if _xml_local_name(child.tag) == name), None)


def _nested_child_text(node, *names):
    current = node
    for name in names:
        current = _child_local(current, name)
        if current is None:
            return None
    return current.text


def _direct_advance_rows(sales_invoice_doc):
    if not supports_advance_deduction_schema(sales_invoice_doc):
        return []

    return [
        row
        for row in sales_invoice_doc.get(
            "custom_zatca_advance_deduction_details", []
        ) or []
        if row.get("advance_invoice")
        and _nominal_q2(row.get("allocated_total_amount")) != Decimal("0.00")
    ]


def _append_direct_advance_reference_lines(invoice, sales_invoice_doc):
    """Add one ZATCA 386 reference line for each directly allocated advance invoice."""
    rows = _direct_advance_rows(sales_invoice_doc)
    existing_ids = {
        str(_child_local(node, "ID").text)
        for node in _invoice_line_nodes(invoice)
        if _child_local(node, "ID") is not None
    }
    numeric_ids = [int(value) for value in existing_ids if value.isdigit()]
    next_line_id = max(numeric_ids, default=0) + 1
    existing_references = {
        str(_nested_child_text(node, "DocumentReference", "ID"))
        for node in _invoice_line_nodes(invoice)
        if _nested_child_text(node, "DocumentReference", "ID") is not None
    }

    for row in rows:
        if str(row.advance_invoice) in existing_references:
            continue
        while str(next_line_id) in existing_ids:
            next_line_id += 1
        line_id = str(next_line_id)
        advance = read_issuing_doc(frappe, "Sales Invoice", row.advance_invoice)
        # ZATCA requires document/prepayment amounts to be positive.  The
        # return child row is intentionally stored as a negative reversal;
        # only the XML representation uses its absolute amount.
        issue_date = advance.get("posting_date") or row.get("advance_invoice_date")
        issue_time = advance.get("posting_time")
        if not is_advance_payment_invoice(advance):
            frappe.throw(
                _("Sales Invoice {0} is not marked as an advance payment invoice.").format(
                    advance.name
                )
            )

        from .financial_xml_validation import (
            ADVANCE_REFERENCE_REVIEW, FinancialXMLValidationError, advance_reference_groups,
        )
        from .template_vat_source import fail_declared_vat
        try:
            from .issuing_attempt import ACTIVE
            from .advance_reference_source import resolve_reference_source
            scope = ACTIVE.get()
            declared = resolve_reference_source(scope, advance) if scope is not None else None
            groups = advance_reference_groups(sales_invoice_doc, advance, row,
                read_template=lambda dt, name: read_issuing_doc(frappe, dt, name), declared_source=declared)
        except FinancialXMLValidationError as error:
            fail_declared_vat(frappe, _, "advance_reference_source", ADVANCE_REFERENCE_REVIEW, str(error))
        if declared is not None:
            issue_date, issue_time = declared.issue_date, declared.issue_time
            reference_uuid = declared.uuid
        else:
            if not issue_date or not issue_time:
                frappe.throw(
                    _("Advance payment Sales Invoice {0} is missing its authoritative issue date/time.").format(advance.name)
                )
            reference_uuid = advance.get("custom_uuid")
            issue_time = get_time_string(issue_time)
        for group in groups:
            line = ET.SubElement(invoice, "cac:InvoiceLine")
            ET.SubElement(line, "cbc:ID").text = line_id
            existing_ids.add(line_id)
            next_line_id += 1
            line_id = str(next_line_id)
            ET.SubElement(line, "cbc:InvoicedQuantity", unitCode="PCE").text = "0.000000"
            ET.SubElement(
                line,
                "cbc:LineExtensionAmount",
                currencyID=sales_invoice_doc.currency,
            ).text = "0.00"

            docref = ET.SubElement(line, "cac:DocumentReference")
            ET.SubElement(docref, "cbc:ID").text = str(advance.name)
            existing_references.add(str(advance.name))
            if reference_uuid:
                ET.SubElement(docref, "cbc:UUID").text = str(reference_uuid)
            ET.SubElement(docref, "cbc:IssueDate").text = str(issue_date)
            ET.SubElement(docref, "cbc:IssueTime").text = issue_time
            ET.SubElement(docref, "cbc:DocumentTypeCode").text = "386"

            tax_total = ET.SubElement(line, "cac:TaxTotal")
            ET.SubElement(
                tax_total,
                "cbc:TaxAmount",
                currencyID=sales_invoice_doc.currency,
            ).text = "0.00"
            ET.SubElement(
                tax_total,
                "cbc:RoundingAmount",
                currencyID=sales_invoice_doc.currency,
            ).text = "0.00"

            subtotal = ET.SubElement(tax_total, "cac:TaxSubtotal")
            ET.SubElement(
                subtotal,
                "cbc:TaxableAmount",
                currencyID=sales_invoice_doc.currency,
            ).text = str(group.net)
            ET.SubElement(
                subtotal,
                "cbc:TaxAmount",
                currencyID=sales_invoice_doc.currency,
            ).text = str(group.tax)

            tax_category = ET.SubElement(subtotal, "cac:TaxCategory")
            ET.SubElement(tax_category, "cbc:ID").text = group.code
            ET.SubElement(tax_category, "cbc:Percent").text = f"{group.rate:.2f}"
            if group.reason:
                ET.SubElement(tax_category, "cbc:TaxExemptionReasonCode").text = group.reason
                reason_text = group.reason_text if declared is not None else resolve_exemption_reason_text(group.reason, advance.get("custom_exemption_reason"))
                if reason_text:
                    ET.SubElement(tax_category, "cbc:TaxExemptionReason").text = reason_text
            ET.SubElement(
                ET.SubElement(tax_category, "cac:TaxScheme"),
                "cbc:ID",
            ).text = "VAT"

            item = ET.SubElement(line, "cac:Item")
            ET.SubElement(item, "cbc:Name").text = "Advance Payment"
            classified_tax = ET.SubElement(item, "cac:ClassifiedTaxCategory")
            ET.SubElement(classified_tax, "cbc:ID").text = group.code
            ET.SubElement(classified_tax, "cbc:Percent").text = f"{group.rate:.2f}"
            ET.SubElement(
                ET.SubElement(classified_tax, "cac:TaxScheme"),
                "cbc:ID",
            ).text = "VAT"

            price = ET.SubElement(line, "cac:Price")
            ET.SubElement(
                price,
                "cbc:PriceAmount",
                currencyID=sales_invoice_doc.currency,
            ).text = "0.00"

    return invoice


def _nominal_q2(value):
    """Round to 2 decimals using HALF_UP."""
    return Decimal(str(value or 0)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def _nominal_abs_q2(value):
    return _nominal_q2(abs(value or 0))


def _nominal_tax_category_code(category):
    # Legacy component helpers below remain for historical/integration review.
    # Current nominal adapters use ordinary financial builders, never OOS offsets.
    if category == "Standard":
        return "S"
    if category == ZERO_RATED:
        return "Z"
    if category == "Exempted":
        return "E"
    if category == OUTSIDE_SCOPE:
        return "O"
    return "S"


def _nominal_add_tax_category(parent, zatca_tax_category, tax_rate, exemption_reason_code=None, exemption_reason_text=None):
    """Append cac:TaxCategory/cac:TaxScheme under a subtotal."""
    cac_taxcategory = ET.SubElement(parent, "cac:TaxCategory")

    cbc_id = ET.SubElement(cac_taxcategory, "cbc:ID")
    cbc_id.text = _nominal_tax_category_code(zatca_tax_category)

    cbc_percent = ET.SubElement(cac_taxcategory, "cbc:Percent")
    cbc_percent.text = f"{Decimal(str(tax_rate or 0)):.2f}"

    if zatca_tax_category != "Standard" and exemption_reason_code:
        reason_map = get_exemption_reason_map()

        cbc_reason_code = ET.SubElement(cac_taxcategory, "cbc:TaxExemptionReasonCode")
        cbc_reason_code.text = exemption_reason_code

        cbc_reason = ET.SubElement(cac_taxcategory, "cbc:TaxExemptionReason")
        reason_text = resolve_exemption_reason_text(
            exemption_reason_code, exemption_reason_text
        )
        if reason_text:
            cbc_reason.text = reason_text

    cac_taxscheme = ET.SubElement(cac_taxcategory, "cac:TaxScheme")
    ET.SubElement(cac_taxscheme, "cbc:ID").text = "VAT"


def _nominal_item_net_amount(single_item, sales_invoice_doc):
    """Use line net amount as the source of truth for nominal XML too."""
    if sales_invoice_doc.currency == getattr(sales_invoice_doc, "company_currency", sales_invoice_doc.currency):
        value = single_item.get("base_net_amount")
        if value is None:
            value = single_item.get("net_amount")
        if value is None:
            value = single_item.get("base_amount")
        if value is None:
            value = single_item.get("amount")
    else:
        value = single_item.get("net_amount")
        if value is None:
            value = single_item.get("amount")
    return _nominal_abs_q2(value)


def _nominal_item_base_net_amount(single_item):
    value = single_item.get("base_net_amount")
    if value is None:
        value = single_item.get("base_amount")
    if value is None:
        value = single_item.get("net_amount")
    if value is None:
        value = single_item.get("amount")
    return _nominal_abs_q2(value)


def _nominal_tax_rate_without_template(sales_invoice_doc, single_item):
    """Use shared selection while retaining this route's rounding and empty zero."""
    found, rate = resolve_non_template_tax_rate(
        sales_invoice_doc, single_item, read_rate=get_item_tax_rate, quantize=_nominal_q2,
    )
    return rate if found else _nominal_q2(0)


def _nominal_breakdown_without_template(sales_invoice_doc):
    """Group nominal values by selected rate without inferring tax categories."""
    tax_category = sales_invoice_doc.get("custom_zatca_tax_category") or "Standard"
    exemption_reason_code = sales_invoice_doc.get("custom_exemption_reason_code")
    groups = {}
    currency_context = DeclaredVatContext(sales_invoice_doc, frappe, _)
    amount_document = currency_context.document_for_amounts()
    sar_bases = {}

    for item in sales_invoice_doc.items:
        item_tax_rate = _nominal_tax_rate_without_template(sales_invoice_doc, item)
        # Keep line net/base reads and their existing currency quantization.
        line_net = _nominal_item_net_amount(item, amount_document)
        line_base_net = _nominal_item_base_net_amount(item)
        # NaN does not equal itself; use a stable diagnostic key.
        rate_key = item_tax_rate if item_tax_rate.is_finite() else None
        if rate_key not in groups:
            groups[rate_key] = _new_tax_rate_bucket(
                tax_category, item_tax_rate, exemption_reason_code, include_sar=True
            )
        row = groups[rate_key]
        row["taxable_amount"] += line_net
        sar_bases[rate_key] = sar_bases.get(rate_key, Decimal("0.00")) + line_base_net

    if not groups:
        # Keep the prior empty-table row rather than dropping required subtotals.
        groups[Decimal("0.00")] = _new_tax_rate_bucket(
            tax_category, Decimal("0.00"), exemption_reason_code, include_sar=True
        )
    for rate_key, row in groups.items():
        row["taxable_amount"] = _nominal_q2(row["taxable_amount"])
        row["tax_amount"] = vat_from_group(row["taxable_amount"], row["tax_rate"])
        row["sar_tax_amount"] = vat_from_group(sar_bases.get(rate_key, Decimal("0.00")), row["tax_rate"])
        row["tax_rate"] = _nominal_q2(row["tax_rate"])
    return list(groups.values())


def _nominal_breakdown_with_template(sales_invoice_doc):
    tax_category_totals = {}
    sar_bases = {}

    vat_context = DeclaredVatContext(sales_invoice_doc, frappe, _)
    amount_document = vat_context.document_for_amounts()
    for item in sales_invoice_doc.items:
        item_tax_template = vat_context.get_template(item.item_tax_template)
        zatca_tax_category = item_tax_template.custom_zatca_tax_category
        selected_vat_row = vat_context.row(item_tax_template)
        if selected_vat_row is not None:
            tax_rate = Decimal(str(selected_vat_row.tax_rate))
        else:
            tax_rate = (
                Decimal(str(item_tax_template.taxes[0].tax_rate))
                if item_tax_template.taxes else Decimal("15.00")
            )
        exemption_reason_code = item_tax_template.custom_exemption_reason_code

        line_net = _nominal_item_net_amount(item, amount_document)
        line_base_net = _nominal_item_base_net_amount(item)

        key = (zatca_tax_category, _nominal_q2(tax_rate), exemption_reason_code)
        if key not in tax_category_totals:
            tax_category_totals[key] = {
                "zatca_tax_category": zatca_tax_category,
                "taxable_amount": Decimal("0.00"),
                "tax_amount": Decimal("0.00"),
                "sar_tax_amount": Decimal("0.00"),
                "tax_rate": _nominal_q2(tax_rate),
                "exemption_reason_code": exemption_reason_code,
            }

        tax_category_totals[key]["taxable_amount"] += line_net
        sar_bases[key] = sar_bases.get(key, Decimal("0.00")) + line_base_net

    result = []
    for key, totals in tax_category_totals.items():
        totals["taxable_amount"] = _nominal_q2(totals["taxable_amount"])
        totals["tax_amount"] = vat_from_group(totals["taxable_amount"], totals["tax_rate"])
        totals["sar_tax_amount"] = vat_from_group(sar_bases[key], totals["tax_rate"])
        result.append(totals)

    return result


def _append_nominal_tax_totals(invoice, sales_invoice_doc, tax_breakdown):
    """
    Build nominal invoice tax totals.

    Nominal invoice behavior kept intentionally:
    - one summary-only TaxTotal in SAR
    - one detailed TaxTotal in document currency with actual taxable subtotals
      plus one negative OOS subtotal to offset the nominal value
    """
    currency = sales_invoice_doc.currency
    total_tax = _nominal_q2(sum(row["tax_amount"] for row in tax_breakdown))
    total_sar_tax = _nominal_q2(sum(row["sar_tax_amount"] for row in tax_breakdown))
    total_taxable = _nominal_q2(sum(row["taxable_amount"] for row in tax_breakdown))

    cac_taxtotal_summary = ET.SubElement(invoice, CAC_TAX_TOTAL)
    cbc_taxamount_summary = ET.SubElement(cac_taxtotal_summary, CBC_TAX_AMOUNT)
    cbc_taxamount_summary.set("currencyID", "SAR")
    cbc_taxamount_summary.text = str(total_sar_tax if currency != "SAR" else total_tax)

    cac_taxtotal_detailed = ET.SubElement(invoice, CAC_TAX_TOTAL)
    cbc_taxamount = ET.SubElement(cac_taxtotal_detailed, CBC_TAX_AMOUNT)
    cbc_taxamount.set("currencyID", currency)
    cbc_taxamount.text = str(total_tax)

    for row in tax_breakdown:
        cac_taxsubtotal = ET.SubElement(cac_taxtotal_detailed, CAC_TAX_SUBTOTAL)

        cbc_taxableamount = ET.SubElement(cac_taxsubtotal, CBC_TAXABLE_AMOUNT)
        cbc_taxableamount.set("currencyID", currency)
        cbc_taxableamount.text = str(_nominal_q2(row["taxable_amount"]))

        cbc_taxamount_2 = ET.SubElement(cac_taxsubtotal, CBC_TAX_AMOUNT)
        cbc_taxamount_2.set("currencyID", currency)
        cbc_taxamount_2.text = str(_nominal_q2(row["tax_amount"]))

        _nominal_add_tax_category(
            cac_taxsubtotal,
            row["zatca_tax_category"],
            row["tax_rate"],
            row["exemption_reason_code"] if row["zatca_tax_category"] != "Standard" else None,
            sales_invoice_doc.get("custom_exemption_reason"),
        )

    cac_taxsubtotal_2 = ET.SubElement(cac_taxtotal_detailed, CAC_TAX_SUBTOTAL)
    cbc_taxableamount_2 = ET.SubElement(cac_taxsubtotal_2, CBC_TAXABLE_AMOUNT)
    cbc_taxableamount_2.set("currencyID", currency)
    cbc_taxableamount_2.text = str(_nominal_q2(-total_taxable))

    cbc_taxamount_3 = ET.SubElement(cac_taxsubtotal_2, CBC_TAX_AMOUNT)
    cbc_taxamount_3.set("currencyID", currency)
    cbc_taxamount_3.text = "0.00"

    _nominal_add_tax_category(
        cac_taxsubtotal_2,
        OUTSIDE_SCOPE,
        Decimal("0.00"),
        "VATEX-SA-OOS",
        sales_invoice_doc.get("custom_exemption_reason"),
    )
    for child in list(cac_taxsubtotal_2):
        if child.tag == "cac:TaxCategory":
            for sub in list(child):
                if sub.tag == "cbc:TaxExemptionReason":
                    sub.text = "Nominal Invoice"

    return total_taxable, total_tax


def _build_nominal_legal_monetary_total(invoice, sales_invoice_doc, total_taxable, total_tax):
    """
    Preserve nominal invoice monetary semantics:
    - TaxExclusiveAmount = 0
    - TaxInclusiveAmount = tax only
    - AllowanceTotalAmount = taxable amount
    - PayableAmount = tax only
    """
    currency = sales_invoice_doc.currency
    total_taxable = _nominal_q2(total_taxable)
    total_tax = _nominal_q2(total_tax)

    cac_legalmonetarytotal = ET.SubElement(invoice, "cac:LegalMonetaryTotal")

    cbc_lineextensionamount = ET.SubElement(cac_legalmonetarytotal, "cbc:LineExtensionAmount")
    cbc_lineextensionamount.set("currencyID", currency)
    cbc_lineextensionamount.text = str(total_taxable)

    cbc_taxexclusiveamount = ET.SubElement(cac_legalmonetarytotal, "cbc:TaxExclusiveAmount")
    cbc_taxexclusiveamount.set("currencyID", currency)
    cbc_taxexclusiveamount.text = "0.00"

    cbc_taxinclusiveamount = ET.SubElement(cac_legalmonetarytotal, "cbc:TaxInclusiveAmount")
    cbc_taxinclusiveamount.set("currencyID", currency)
    cbc_taxinclusiveamount.text = str(total_tax)

    cbc_allowancetotalamount = ET.SubElement(cac_legalmonetarytotal, "cbc:AllowanceTotalAmount")
    cbc_allowancetotalamount.set("currencyID", currency)
    cbc_allowancetotalamount.text = str(total_taxable)

    cbc_payableamount = ET.SubElement(cac_legalmonetarytotal, "cbc:PayableAmount")
    cbc_payableamount.set("currencyID", currency)
    cbc_payableamount.text = str(total_tax)

    return cac_legalmonetarytotal


def tax_data_with_template_nominal(invoice, sales_invoice_doc):
    """Keep the integration name while sharing ordinary declared-VAT arithmetic."""
    from .xml_tax_data import tax_data_with_template
    return tax_data_with_template(invoice, sales_invoice_doc)

def tax_data_nominal(invoice, sales_invoice_doc):
    """Nominal fiscal money follows the same saved-source rules as ordinary Sales."""
    from .xml_tax_data import tax_data
    return tax_data(invoice, sales_invoice_doc)

def add_line_item_discount(cac_price, single_item, sales_invoice_doc):
    """
    Adds a line item discount and related details to the XML structure.

    In the net-based XML approach, document discounts are already reflected in
    line net rate / line net amount. To avoid double-discounting in ZATCA XML,
    this helper intentionally returns without adding XML nodes.
    """
    return cac_price


def get_tax_wise_detail(sales_invoice_doc,single_item):
    """Return legacy JSON for integrations that still call this public helper.

    Item builders consume the native tax tuple directly, once per item. Keep
    this serialization API available without making XML depend on unused JSON.
    """
    tax_amount, tax_rate = get_item_tax_detail(sales_invoice_doc, single_item)
    return json.dumps({str(single_item.item_code): [tax_rate, tax_amount]})


def _quantize_2(value):
    """Return a Decimal rounded to 2 decimal places using HALF_UP."""
    return Decimal(str(value or 0)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def _is_company_currency_document(sales_invoice_doc):
    return sales_invoice_doc.currency == getattr(sales_invoice_doc, "company_currency", sales_invoice_doc.currency)


def _line_net_amount(single_item, sales_invoice_doc):
    """Use line net amount as the source of truth for ZATCA XML."""
    if _is_company_currency_document(sales_invoice_doc):
        value = single_item.get("base_net_amount")
        if value is None:
            value = single_item.get("net_amount")
        if value is None:
            value = single_item.get("base_amount")
        if value is None:
            value = single_item.get("amount")
    else:
        value = single_item.get("net_amount")
        if value is None:
            value = single_item.get("amount")
    return _quantize_2(abs(value or 0))


PRICE_AMOUNT_QUANTIZER = Decimal("0.000000000001")


def _quantize_price_amount(value):
    """
    Return BT-146 / PriceAmount with controlled high precision.

    ZATCA decimal limits apply to Amount business terms such as BT-131,
    not to the unit price amount BT-146. Keeping more precision here avoids
    BR-KSA-EN16931-11 differences when document-level discounts are already
    distributed into ERPNext line net amounts.
    """
    return Decimal(str(value or 0)).quantize(
        PRICE_AMOUNT_QUANTIZER,
        rounding=ROUND_HALF_UP,
    )


def _format_price_amount(value):
    """
    Format BT-146 / PriceAmount.

    Trailing zeros are removed to keep the XML readable, but at least two
    decimal places are retained for normal prices such as 3400.00.
    """
    value = _quantize_price_amount(value)
    text = format(value, "f")

    if "." not in text:
        return f"{text}.00"

    integer_part, decimal_part = text.split(".", 1)
    decimal_part = decimal_part.rstrip("0")

    if len(decimal_part) < 2:
        decimal_part = decimal_part.ljust(2, "0")

    return f"{integer_part}.{decimal_part}"


def _line_quantity(single_item):
    """Return absolute invoice line quantity as Decimal."""
    return Decimal(str(abs(single_item.get("qty") or 0)))


def _line_net_rate(single_item, sales_invoice_doc):
    """
    Derive BT-146 / PriceAmount from BT-131 / BT-129.

    Do not depend on base_net_rate/net_rate because ERPNext may round those
    rates to two decimals after distributing invoice-level discounts. ZATCA
    validates BT-131 against quantity multiplied by BT-146, so BT-146 must be
    precise enough to reproduce the already rounded BT-131.

    If quantity is zero, return zero defensively as requested.
    """
    qty = _line_quantity(single_item)
    if qty == Decimal("0"):
        return _quantize_price_amount(0)

    line_net_amount = _line_net_amount(single_item, sales_invoice_doc)
    return _quantize_price_amount(line_net_amount / qty)


def _clean_text_value(value):
    """Strip HTML tags and normalize whitespace for ZATCA text nodes."""
    value = unescape(str(value or ""))
    value = re.sub(r"<[^>]+>", " ", value)
    value = re.sub(r"\s+", " ", value).strip()
    return value


def _line_name(single_item):
    description = _clean_text_value(single_item.get("description"))
    if description:
        return description
    item_name = _clean_text_value(single_item.get("item_name"))
    if item_name:
        return item_name
    return _clean_text_value(single_item.get("item_code"))


def _line_tax_amount_from_net(net_amount, tax_rate):
    return (Decimal(str(net_amount)) * Decimal(str(tax_rate or 0)) / Decimal("100")).quantize(
        Decimal("0.01"), rounding=ROUND_HALF_UP
    )

def _append_sales_line_amount(parent, tag, source, text_reader, *, constructor_attributes):
    """Retain Python's original RHS, currency-read and node-creation order.

    Advance layouts assign to a SubElement(...).text target: Python formats the
    RHS first. Ordinary layouts create/set the node in earlier statements.
    Evaluate the supplied formatter at that original point, including on errors.
    """
    if constructor_attributes:
        text = text_reader()
        node = ET.SubElement(parent, tag, currencyID=source.currency)
    else:
        node = ET.SubElement(parent, tag)
        node.set("currencyID", source.currency)
        text = text_reader()
    node.text = text
    return node


def _append_sales_invoice_line(
    invoice, sales_invoice_doc, single_item, line_net_amount, line_net_rate,
    line_tax_amount, item_tax_percentage, *, has_template=False,
    item_tax_template=None, layout="ordinary",
):
    """Emit one regular line with the original ordinary/advance layout policy.

    Callers retain rate/template acquisition and arithmetic. Legacy advance
    tails still consume their last-loop values. The three internal layouts
    preserve unit coercion and attribute-read timing, including partial failures;
    they do not choose monetary rules, issuer, allocation or reference source.
    """
    if layout not in ("ordinary", "advance_plain", "advance_template"):
        raise ValueError("sales_item_layout")
    constructor_attributes = layout != "ordinary"
    line = ET.SubElement(invoice, "cac:InvoiceLine")
    ET.SubElement(line, "cbc:ID").text = str(single_item.idx)
    if layout == "advance_plain":
        quantity_text = str(abs(single_item.qty))
        quantity = ET.SubElement(line, "cbc:InvoicedQuantity", unitCode=single_item.uom)
        quantity.text = quantity_text
    else:
        quantity = ET.SubElement(line, "cbc:InvoicedQuantity")
        quantity.set("unitCode", str(single_item.uom))
        quantity.text = str(abs(single_item.qty))
    _append_sales_line_amount(
        line, "cbc:LineExtensionAmount", sales_invoice_doc,
        lambda: f"{line_net_amount:.2f}",
        constructor_attributes=constructor_attributes,
    )
    tax_total = ET.SubElement(line, CAC_TAX_TOTAL)
    _append_sales_line_amount(
        tax_total, CBC_TAX_AMOUNT, sales_invoice_doc,
        lambda: f"{line_tax_amount:.2f}",
        constructor_attributes=constructor_attributes,
    )
    _append_sales_line_amount(
        tax_total, "cbc:RoundingAmount", sales_invoice_doc,
        lambda: f"{(line_net_amount + line_tax_amount):.2f}",
        constructor_attributes=constructor_attributes,
    )
    item = ET.SubElement(line, "cac:Item")
    if constructor_attributes:
        ET.SubElement(item, "cbc:Name").text = _line_name(single_item)
    else:
        name = ET.SubElement(item, "cbc:Name")
        name.text = _line_name(single_item)
    category = ET.SubElement(item, "cac:ClassifiedTaxCategory")
    category_id = ET.SubElement(category, "cbc:ID")
    if has_template:
        value = item_tax_template.custom_zatca_tax_category
        if value == "Standard":
            category_id.text = "S"
        elif value == ZERO_RATED:
            category_id.text = "Z"
        elif value == "Exempted":
            category_id.text = "E"
        elif value == OUTSIDE_SCOPE:
            category_id.text = "O"
    elif sales_invoice_doc.custom_zatca_tax_category == "Standard":
        category_id.text = "S"
    elif sales_invoice_doc.custom_zatca_tax_category == ZERO_RATED:
        category_id.text = "Z"
    elif sales_invoice_doc.custom_zatca_tax_category == "Exempted":
        category_id.text = "E"
    elif sales_invoice_doc.custom_zatca_tax_category == OUTSIDE_SCOPE:
        category_id.text = "O"
    if constructor_attributes:
        ET.SubElement(category, "cbc:Percent").text = f"{float(item_tax_percentage):.2f}"
    else:
        percent = ET.SubElement(category, "cbc:Percent")
        percent.text = f"{float(item_tax_percentage):.2f}"
    scheme = ET.SubElement(category, "cac:TaxScheme")
    ET.SubElement(scheme, "cbc:ID").text = "VAT"
    price = ET.SubElement(line, "cac:Price")
    _append_sales_line_amount(
        price, "cbc:PriceAmount", sales_invoice_doc,
        lambda: _format_price_amount(line_net_rate),
        constructor_attributes=constructor_attributes,
    )
    return line


def _append_unit_price_discount(price, document, item, net_price, gross_price):
    """Share checked price presentation without changing line/document money.

    Callers own source eligibility and prices. Preserve the existing POS unit,
    currency and formatter evaluation order, including a zero-discount price.
    """
    ET.SubElement(price, 'cbc:BaseQuantity', unitCode=str(item.uom)).text = '1'
    if gross_price > net_price:
        allowance = ET.SubElement(price, 'cac:AllowanceCharge')
        ET.SubElement(allowance, 'cbc:ChargeIndicator').text = 'false'
        for tag, value in (('cbc:Amount', gross_price-net_price), ('cbc:BaseAmount', gross_price)):
            ET.SubElement(allowance, tag, currencyID=document.currency).text = _format_price_amount(value)


def _declared_component_item_lines(invoice, sales_invoice_doc):
    """Use one component/reference renderer across ordinary and advance routes."""
    from .component_financial_xml import render_component_section
    return render_component_section(invoice, sales_invoice_doc,
        section='lines', runtime=frappe, translate=_)


def _append_sales_invoice_item_lines(invoice, sales_invoice_doc, *, has_template):
    """Append regular Sales item lines, then existing direct-advance references.

    Resolve plain tax details once per item; unused legacy JSON is not built.
    Keep template acquisition, Decimal/price helpers, the remaining field reads
    and XML child/attribute order from the legacy builders.
    The plain category path rereads its source; the template path reads once.
    Advance wrappers retain their own rate acquisition and reference tails.
    """
    result = _declared_component_item_lines(invoice, sales_invoice_doc)
    if result is not None:
        return result
    vat_context = DeclaredVatContext(sales_invoice_doc, frappe, _)
    amount_document = vat_context.document_for_amounts()
    for single_item in sales_invoice_doc.items:
        if has_template:
            item_tax_template = vat_context.get_template(single_item.item_tax_template)
            selected_vat_row = vat_context.row(item_tax_template)
            item_tax_percentage = (
                selected_vat_row.tax_rate if selected_vat_row is not None else
                item_tax_template.taxes[0].tax_rate if item_tax_template.taxes else 15
            )
        else:
            item_tax_percentage = get_item_tax_rate(
                sales_invoice_doc, single_item
            )
        line_net_amount = _line_net_amount(single_item, amount_document)
        line_net_rate = _line_net_rate(single_item, amount_document)
        line_tax_amount = _line_tax_amount_from_net(line_net_amount, item_tax_percentage)
        _append_sales_invoice_line(
            invoice, sales_invoice_doc, single_item, line_net_amount, line_net_rate,
            line_tax_amount, item_tax_percentage,
            has_template=has_template, item_tax_template=item_tax_template if has_template else None,
            layout="ordinary",
        )
    _append_direct_advance_reference_lines(invoice, sales_invoice_doc)
    return invoice


def item_data(invoice, sales_invoice_doc):
    """
    Create item XML without Item Tax Template using line net values as source of truth.
    """
    try:
        return _append_sales_invoice_item_lines(
            invoice, sales_invoice_doc, has_template=False
        )
    except (ValueError, KeyError, TypeError) as e:
        frappe.throw(_(f"Error occurred in item data processing: {str(e)}"))
        return None


def _legacy_advance_tax_amount(amount, tax_rate):
    """Retain legacy rounding while bridging finite native Decimal/float pairs.

    Existing compatible operands keep their original arithmetic/result type.
    For a mixed pair, convert only the float's decimal text; never project the
    Decimal operand through float. Non-finite and custom operands retain their
    original failure behavior. This does not select a tax rate or change the
    inherited last-row policy, Decimal context, XML formatting or fiscal rules.
    """
    if type(amount) is Decimal and type(tax_rate) is float:
        if amount.is_finite() and isfinite(tax_rate):
            tax_rate = Decimal(str(tax_rate))
    elif type(amount) is float and type(tax_rate) is Decimal:
        if isfinite(amount) and tax_rate.is_finite():
            amount = Decimal(str(amount))
    return abs(round(amount * tax_rate / 100, 2))


def _append_legacy_advance_tax_subtotal(line, sales_invoice_doc, single_item):
    """Create a zero-total legacy reference and return its taxable subtotal.

    The caller retains the tax-amount assignment: its last regular-row rate
    must be resolved only after this subtotal exists, even on an empty table.
    This helper neither selects an advance nor changes its monetary policy.
    """
    tax_total = ET.SubElement(line, "cac:TaxTotal")
    ET.SubElement(
        tax_total, "cbc:TaxAmount", currencyID=sales_invoice_doc.currency
    ).text = "0"
    ET.SubElement(
        tax_total,
        "cbc:RoundingAmount",
        currencyID=sales_invoice_doc.currency,
    ).text = "0"

    subtotal = ET.SubElement(tax_total, "cac:TaxSubtotal")
    ET.SubElement(
        subtotal, "cbc:TaxableAmount", currencyID=sales_invoice_doc.currency
    ).text = str(abs(single_item.amount))
    return subtotal


def _append_legacy_advance_line_details(
    line, subtotal, sales_invoice_doc, single_item, item_tax_percentage, *,
    has_template=False, item_tax_template=None,
):
    """Append legacy tax categories, item and zero price in their original order.

    Plain categories are read twice; template categories are read/cached once.
    Reference identity/time and inherited last-row tax policy stay in callers.
    """
    tax_cat = ET.SubElement(subtotal, "cac:TaxCategory")
    if has_template:
        # Cache exactly once at the original template-category read boundary.
        zatca_tax_category = item_tax_template.custom_zatca_tax_category
        tax_category_code = get_tax_code(zatca_tax_category)
        ET.SubElement(tax_cat, "cbc:ID").text = tax_category_code
    else:
        ET.SubElement(tax_cat, "cbc:ID").text = get_tax_code(
            sales_invoice_doc.custom_zatca_tax_category
        )
    ET.SubElement(tax_cat, "cbc:Percent").text = (
        f"{float(item_tax_percentage):.2f}"
    )
    ET.SubElement(
        ET.SubElement(tax_cat, "cac:TaxScheme"), "cbc:ID"
    ).text = "VAT"

    item_tag = ET.SubElement(line, "cac:Item")
    ET.SubElement(item_tag, "cbc:Name").text = (
        f"{single_item.item_code}:{single_item.item_name}"
    )

    tax_cat_item = ET.SubElement(item_tag, "cac:ClassifiedTaxCategory")
    if has_template:
        ET.SubElement(tax_cat_item, "cbc:ID").text = tax_category_code
    else:
        ET.SubElement(tax_cat_item, "cbc:ID").text = get_tax_code(
            sales_invoice_doc.custom_zatca_tax_category
        )
    ET.SubElement(tax_cat_item, "cbc:Percent").text = (
        f"{float(item_tax_percentage):.2f}"
    )
    ET.SubElement(
        ET.SubElement(tax_cat_item, "cac:TaxScheme"), "cbc:ID"
    ).text = "VAT"

    ET.SubElement(
        ET.SubElement(line, "cac:Price"),
        "cbc:PriceAmount",
        currencyID=sales_invoice_doc.currency,
    ).text = "0.00"


def item_data_advance_invoice(invoice, sales_invoice_doc):
    """
    Generate <cac:InvoiceLine> XML nodes for standard and advance invoice items.
    Uses line net values as the source of truth for the regular invoice lines.
    """
    result = _declared_component_item_lines(invoice, sales_invoice_doc)
    if result is not None:
        return result
    try:
        currency_context = DeclaredVatContext(sales_invoice_doc, frappe, _)
        amount_document = currency_context.document_for_amounts()
        # Add regular item lines
        for single_item in sales_invoice_doc.items:
            item_tax_percentage = get_item_tax_rate(sales_invoice_doc, single_item)

            line_net_amount = _line_net_amount(single_item, amount_document)
            line_net_rate = _line_net_rate(single_item, amount_document)
            line_tax_amount = _line_tax_amount_from_net(
                line_net_amount, item_tax_percentage
            )

            _append_sales_invoice_line(
                invoice, sales_invoice_doc, single_item, line_net_amount, line_net_rate,
                line_tax_amount, item_tax_percentage,
                has_template=False, item_tax_template=None,
                layout="advance_plain",
            )

        _append_direct_advance_reference_lines(invoice, sales_invoice_doc)

        if (
            not _direct_advance_rows(sales_invoice_doc)
            and
            "claudion4saudi" in frappe.get_installed_apps()
            and hasattr(sales_invoice_doc, "custom_advances_copy")
            and sales_invoice_doc.custom_advances_copy
            and sales_invoice_doc.custom_advances_copy[0].reference_name
        ):
            reference_name = sales_invoice_doc.custom_advances_copy[0].reference_name
            advance_invoice = read_issuing_doc(frappe, "Advance Sales Invoice", reference_name)

            for i, single_item in enumerate(advance_invoice.custom_item):
                line = ET.SubElement(invoice, "cac:InvoiceLine")
                ET.SubElement(line, "cbc:ID").text = str(
                    len(sales_invoice_doc.items) + i + 1
                )
                ET.SubElement(
                    line, "cbc:InvoicedQuantity", unitCode=single_item.uom
                ).text = "0.000000"
                ET.SubElement(
                    line,
                    "cbc:LineExtensionAmount",
                    currencyID=sales_invoice_doc.currency,
                ).text = "0.00"

                docref = ET.SubElement(line, "cac:DocumentReference")
                ET.SubElement(docref, "cbc:ID").text = reference_name
                ET.SubElement(docref, "cbc:UUID").text = (
                    sales_invoice_doc.custom_advances_copy[0].uuid
                )
                ET.SubElement(docref, "cbc:IssueDate").text = str(
                    sales_invoice_doc.custom_advances_copy[0].difference_posting_date
                )
                ET.SubElement(docref, "cbc:IssueTime").text = get_time_string(
                    sales_invoice_doc.custom_advances_copy[0].posting_time
                )
                ET.SubElement(docref, "cbc:DocumentTypeCode").text = "386"

                subtotal = _append_legacy_advance_tax_subtotal(
                    line, sales_invoice_doc, single_item
                )
                ET.SubElement(
                    subtotal, "cbc:TaxAmount", currencyID=sales_invoice_doc.currency
                ).text = str(
                    _legacy_advance_tax_amount(single_item.amount, item_tax_percentage)
                )
                _append_legacy_advance_line_details(
                    line, subtotal, sales_invoice_doc, single_item, item_tax_percentage
                )

        # Final Debug
        total_lines = len(_invoice_line_nodes(invoice))

        return invoice

    except (ValueError, KeyError, TypeError) as e:
        frappe.throw(_(f"❌ Error in item_data_advance_invoice: {str(e)}"))
        return None


# --- Helper Function ---
def get_tax_code(category):
    """get tax code"""
    return {"Standard": "S", "Exempted": "E", ZERO_RATED: "Z", OUTSIDE_SCOPE: "O"}.get(
        category, "S"
    )


def get_time_string(posting_time):
    """get time string"""
    try:
        return get_time(posting_time).strftime("%H:%M:%S")
    except:
        return "00:00:00"


def custom_round(value):
    """Rounding CCording to our need"""
    # Convert the value to a Decimal for accurate handling
    decimal_value = Decimal(str(value))

    # Check if the number has less than 3 decimal places
    if decimal_value.as_tuple().exponent >= -2:
        # If there are less than 3 decimal places, return the original value as float
        return float(decimal_value)

    # Extract the third decimal digit accurately
    third_digit = int((decimal_value * 1000) % 10)

    # Check if the third digit is strictly greater than 5
    if third_digit > 5:
        # Increment the rounded result by 0.01 to ensure rounding up
        return float(decimal_value.quantize(Decimal("0.01")))
    elif third_digit == 5:
        # If the third digit is exactly 5, ensure we round down as desired
        return float(decimal_value.quantize(Decimal("0.01"), rounding=ROUND_DOWN))
    else:
        # Otherwise, round normally to 2 decimal places using ROUND_DOWN
        return float(decimal_value.quantize(Decimal("0.01"), rounding=ROUND_DOWN))


def item_data_with_template(invoice, sales_invoice_doc):
    """Create item XML with Item Tax Template using line net values as source of truth."""
    try:
        return _append_sales_invoice_item_lines(
            invoice, sales_invoice_doc, has_template=True
        )
    except (ValueError, KeyError, TypeError) as e:
        frappe.throw(_(f"Error occurred in item template data processing: {str(e)}"))
        return None


def item_data_with_template_advance_invoice(invoice, sales_invoice_doc):
    """Create item XML with Item Tax Template for advance invoices using line net values."""
    result = _declared_component_item_lines(invoice, sales_invoice_doc)
    if result is not None:
        return result
    try:
        vat_context = DeclaredVatContext(sales_invoice_doc, frappe, _)
        amount_document = vat_context.document_for_amounts()
        for single_item in sales_invoice_doc.items:
            item_tax_template = vat_context.get_template(single_item.item_tax_template)
            selected_vat_row = vat_context.row(item_tax_template)
            item_tax_percentage = (
                selected_vat_row.tax_rate if selected_vat_row is not None else
                item_tax_template.taxes[0].tax_rate if item_tax_template.taxes else 15
            )

            line_net_amount = _line_net_amount(single_item, amount_document)
            line_net_rate = _line_net_rate(single_item, amount_document)
            line_tax_amount = _line_tax_amount_from_net(
                line_net_amount, item_tax_percentage
            )

            _append_sales_invoice_line(
                invoice, sales_invoice_doc, single_item, line_net_amount, line_net_rate,
                line_tax_amount, item_tax_percentage,
                has_template=True, item_tax_template=item_tax_template,
                layout="advance_template",
            )

        _append_direct_advance_reference_lines(invoice, sales_invoice_doc)

        if (
            not _direct_advance_rows(sales_invoice_doc)
            and
            "claudion4saudi" in frappe.get_installed_apps()
            and hasattr(sales_invoice_doc, "custom_advances_copy")
            and sales_invoice_doc.custom_advances_copy
        ):
            if sales_invoice_doc.custom_advances_copy[0].reference_name:
                advance_line_id = len(sales_invoice_doc.items) + 1
                reference_name = sales_invoice_doc.custom_advances_copy[
                    0
                ].reference_name
                advance_invoice = read_issuing_doc(frappe,
                    "Advance Sales Invoice", reference_name
                )
                for i, single_item in enumerate(advance_invoice.custom_item):
                    adv_line = ET.SubElement(invoice, "cac:InvoiceLine")
                    ET.SubElement(adv_line, "cbc:ID").text = str(advance_line_id + i)
                    ET.SubElement(
                        adv_line, "cbc:InvoicedQuantity", unitCode=str(single_item.uom)
                    ).text = "0.000000"
                    ET.SubElement(
                        adv_line,
                        "cbc:LineExtensionAmount",
                        currencyID=sales_invoice_doc.currency,
                    ).text = "0.00"

                    docref = ET.SubElement(adv_line, "cac:DocumentReference")
                    ET.SubElement(docref, "cbc:ID").text = str(
                        sales_invoice_doc.custom_advances_copy[0].reference_name
                    )

                    ET.SubElement(docref, "cbc:UUID").text = str(
                        sales_invoice_doc.custom_advances_copy[0].uuid
                    )
                    ET.SubElement(docref, "cbc:IssueDate").text = str(
                        sales_invoice_doc.custom_advances_copy[
                            0
                        ].difference_posting_date
                    )
                    if (
                        sales_invoice_doc.custom_advances_copy
                        and sales_invoice_doc.custom_advances_copy[0].posting_time
                    ):
                        # Extract the first advance posting time
                        posting_time = sales_invoice_doc.custom_advances_copy[
                            0
                        ].posting_time

                        time = get_time(posting_time)
                        issue_time = time.strftime("%H:%M:%S")
                        # Format time as HH:MM:SS

                        # Create the XML element for IssueTime
                        ET.SubElement(docref, "cbc:IssueTime").text = str(issue_time)
                    else:
                        # Handle the case where posting_time is not available
                        ET.SubElement(docref, "cbc:IssueTime").text = "00:00:00"
                    ET.SubElement(docref, "cbc:DocumentTypeCode").text = "386"

                    subtotal = _append_legacy_advance_tax_subtotal(
                        adv_line, sales_invoice_doc, single_item
                    )
                    ET.SubElement(
                        subtotal, "cbc:TaxAmount", currencyID=sales_invoice_doc.currency
                    ).text = str(
                        _legacy_advance_tax_amount(single_item.amount, item_tax_percentage)
                    )
                    _append_legacy_advance_line_details(
                        adv_line, subtotal, sales_invoice_doc, single_item, item_tax_percentage,
                        has_template=True, item_tax_template=item_tax_template,
                    )

        return invoice
    except (ValueError, KeyError, TypeError) as e:
        frappe.throw(
            _(f"Error occurred in item template advance data processing: {str(e)}")
        )
        return None


def xml_structuring(invoice):
    """
    Xml structuring and final saving of the xml into private files
    """
    try:
        empty_elements = [
            element.tag
            for element in invoice.iter()
            if len(element) == 0
            and not (element.text or "").strip()
            # The ds/xades signature skeleton is populated by the signing
            # step after XML structuring; do not validate it as invoice data.
            and not str(element.tag).startswith(("ds:", "xades:"))
        ]
        if empty_elements:
            frappe.throw(
                _(
                    "ZATCA XML contains empty elements: {0}. "
                    "Populate mandatory values or omit optional fields before signing."
                ).format(", ".join(empty_elements))
            )

        tree = ET.ElementTree(invoice)
        # xml_file_path = frappe.local.site + "/private/files/xml_files_{invoice_number}.xml"
        # # Save the XML tree to a file
        # with open(xml_file_path, "wb") as file:
        #     tree.write(file, encoding="utf-8", xml_declaration=True)

        # # Read the XML file and format it
        # with open(xml_file_path, "r", encoding="utf-8") as file:
            # xml_string = file.read()
        xml_string = ET.tostring(invoice, encoding="utf-8", method="xml")
        from .financial_xml_gate import require_scoped_financial_xml
        require_scoped_financial_xml(xml_string, runtime=frappe)

        # Format the XML string to make it pretty
        xml_dom = minidom.parseString(xml_string)
        pretty_xml_string = xml_dom.toprettyxml(indent="  ")

        # Write the formatted XML to the final file
        # final_xml_path = f"{frappe.local.site}/private/files/finalzatcaxml_{invoice_number}.xml"

        # with open(final_xml_path, "w", encoding="utf-8") as file:
        #     file.write(pretty_xml_string)
        return pretty_xml_string
    except (FileNotFoundError, IOError):
        frappe.throw(
            _(
                "File operation error occurred while structuring the XML. "
                "Please contact your system administrator."
            )
        )

    except ET.ParseError:
        frappe.throw(
            _(
                "Error occurred in XML parsing or formatting. "
                "Please check the XML structure for errors. "
                "If the problem persists, contact your system administrator."
            )
        )
    except UnicodeDecodeError:
        frappe.throw(
            _(
                "Encoding error occurred while processing the XML file. "
                "Please contact your system administrator."
            )
        )
