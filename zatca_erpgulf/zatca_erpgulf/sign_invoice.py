"""
ZATCA E-Invoicing Integration for ERPNext
This module facilitates the generation, validation, and submission of
 ZATCA-compliant e-invoices for companies
using ERPNext. It supports compliance with the ZATCA requirements for Phase 2,
including the creation of UBL XML
invoices, signing, and submission to ZATCA servers for clearance and reporting.
"""

from .issuing_reads import read_issuing_doc, read_issuing_cached_doc
from .deferred_submission import invoice_submit_hook, maybe_defer_invoice_submission
from .issuing_attempt import (
    collect_issuing_compliance, confirm_issuing_transport, issuing_attempt, invoice_issuing_attempt,
)
from .existing_xml_submission import ExistingXmlSubmissionError
from .invoice_payload import read_invoice_payload
from .native_preparation import capture_before_legacy_side_effects
from .invoice_generation_data import prepare_invoice_generation
from .template_vat_source import resolve_invoice_template_mode
import os
import io
import base64
import json
import hashlib
import uuid
from functools import partial
import xml.etree.ElementTree as XML_ET
from datetime import datetime, timezone
from lxml import etree
from frappe import _
import frappe
from .invoice_type_xml import populate_invoice_type
from .sales_item_xml import populate_sales_items
from zatca_erpgulf.zatca_erpgulf.template_vat_source import item_vat_rows, DeclaredVatError, verified_declared_templates
from zatca_erpgulf.zatca_erpgulf.document_tax_xml import (
    DocumentTaxTools, populate_document_tax,
)
from zatca_erpgulf.zatca_erpgulf.invoice_party_xml import (
    PartyXmlTools, populate_invoice_parties,
)
from zatca_erpgulf.zatca_erpgulf.signed_xml_pipeline import (
    SigningTools, SignedInvoiceXml, sign_invoice_xml, encode_qr_payload,
)
from zatca_erpgulf.zatca_erpgulf.compliance_dispatch import (
    dispatch_generator_compliance, normalize_generator_compliance_type,
)
from zatca_erpgulf.ksa_compliance.field_compat import get_alias_value
from zatca_erpgulf.zatca_erpgulf.api_settings import get_company_api_route
from zatca_erpgulf.zatca_erpgulf.compliance_messages import collect_compliance_results
from zatca_erpgulf.zatca_erpgulf.compliance_types import (
    COMPLIANCE_TYPES, compliance_document_type, resolve_compliance_type,
)
from zatca_erpgulf.zatca_erpgulf.nonproduction import temporary_compliance_xml
from zatca_erpgulf.zatca_erpgulf.issue_timestamp import issue_timestamp_from_datetime
from zatca_erpgulf.zatca_erpgulf.invoice_identity import has_legacy_uuid_value as _is_valid_zatca_uuid_value
from zatca_erpgulf.zatca_erpgulf.invoice_xml_core import INITIAL_PREVIOUS_HASH
from zatca_erpgulf.zatca_erpgulf.country import is_saudi_country, normalize_country_code
from zatca_erpgulf.zatca_erpgulf.customer_address import resolve_customer_address
import requests
from zatca_erpgulf.zatca_erpgulf.event_log import log_zatca_event
from zatca_erpgulf.zatca_erpgulf.zatca_response import (
    format_zatca_response,
    set_zatca_full_response,
)
from zatca_erpgulf.zatca_erpgulf.submission_context import (
    get_submission_context, record_submission_owner_success,
)
from zatca_erpgulf.zatca_erpgulf.zatca_runtime import (
    PHASE_1_VALUE,
    PHASE_2_VALUE,
    get_b2c_submission_method,
    is_clearance_enabled,
    is_zatca_invoice_enabled,
    resolve_zatca_phase,
    supports_advance_deduction_schema,
    is_advance_payment_invoice,
)


def _get_customer_country_code(sales_invoice_doc, customer_doc):
    address, _source = resolve_customer_address(sales_invoice_doc, customer_doc)
    if not address:
        return "SA"
    country = (address.country or "").strip()
    if not country:
        return "SA"
    return normalize_country_code(country) or "SA"
from pyqrcode import create as qr_create
from zatca_erpgulf.zatca_erpgulf.createxml import (
    xml_tags,
    salesinvoice_data,
    _use_line_net_amounts_discount_model,
    _has_erp_distributed_discount,
    add_document_level_discount_with_tax_template,
    add_document_level_discount_with_tax,
    company_data,
    customer_data,
    get_address,
    invoice_typecode_compliance,
    add_nominal_discount_tax,
    doc_reference_compliance,
    doc_reference,
    additional_reference,
    delivery_and_payment_means,
    delivery_and_payment_means_for_compliance,
    invoice_typecode_simplified,
    invoice_typecode_standard,
    invoice_typecode_advance_payment,
)
from zatca_erpgulf.zatca_erpgulf.xml_tax_data import tax_data, tax_data_with_template
from zatca_erpgulf.zatca_erpgulf.create_xml_final_part import (
    tax_data_nominal,
    tax_data_with_template_nominal,
    item_data,
    item_data_advance_invoice,
    item_data_with_template_advance_invoice,
    item_data_with_template,
    xml_structuring,
)
from zatca_erpgulf.zatca_erpgulf.create_qr import MISSING_QR_FIELD, create_qr_code
from zatca_erpgulf.zatca_erpgulf.primary_qr_attachment import require_primary_qr_attachment
from zatca_erpgulf.zatca_erpgulf.response_processing import (
    raise_local_response_review, run_received_response_step, received_response_message,
)
from zatca_erpgulf.zatca_erpgulf.sign_invoice_first import (
    removetags,
    canonicalize_xml,
    getinvoicehash,
    digital_signature,
    extract_certificate_details,
    certificate_hash,
    signxml_modify,
    generate_signed_properties_hash,
    signed_properties_hash_from_xml,
    format_zatca_signed_xml,
    populate_the_ubl_extensions_output,
    generate_tlv_xml,
    structuring_signedxml,
    get_tlv_for_value,
    update_qr_toxml,
    compliance_api_call,
)
from zatca_erpgulf.zatca_erpgulf.sales_invoice_with_xmlqr import (
    submit_sales_invoice_withxmlqr,
)
from zatca_erpgulf.zatca_erpgulf.sales_invoice_withoutxml import (
    zatca_call_withoutxml,
)

from zatca_erpgulf.zatca_erpgulf.submit_xml_qr_notmultiple import (
    submit_sales_invoice_simplifeid,
)
from zatca_erpgulf.zatca_erpgulf.zatca_background_sched import (
    zatca_call_scheduler_background,
)
from zatca_erpgulf.zatca_erpgulf.phase2_artifacts import (
    _extract_qr_payload_from_xml,
)

REPORTED_XML = "%Reported xml file%"
SAUDI_ARABIA = "Saudi Arabia"


def xml_base64_decode(signed_xmlfile_name):
    """xml base64 decode"""
    try:
        with open(signed_xmlfile_name, "r", encoding="utf-8") as file:
            xml = file.read().lstrip()
            base64_encoded = base64.b64encode(xml.encode("utf-8"))
            base64_decoded = base64_encoded.decode("utf-8")
            return base64_decoded
    except (ValueError, TypeError, KeyError) as e:
        frappe.throw(_(("xml decode base64" f"error: {str(e)}")))
        return None


def get_api_url(company_abbr, base_url):
    """Compatibility entry point; all URL decisions use the shared resolver."""
    return get_company_api_route(company_abbr, base_url).url


def get_reporting_status(result):
    """defining the reporting status"""
    try:
        reporting_status = result.text.strip()  # Strip any leading/trailing whitespace
        print("reportingStatus: " + reporting_status)
        return reporting_status
    except (ValueError, TypeError, KeyError, frappe.ValidationError) as e:
        frappe.throw(_(("error in reporting statu" f"error: {str(e)}")))
        return None


def success_log(response, uuid1, invoice_number):
    """defining the success log"""
    try:
        current_time = frappe.utils.now()
        read_issuing_doc(frappe,
            {
                "doctype": "ZATCA ERPGulf Success Log",
                "title": "ZATCA invoice call done successfully",
                "message": "This message by ZATCA Compliance",
                "uuid": uuid1,
                "invoice_number": invoice_number,
                "time": current_time,
                "zatca_response": response,
            }
        ).insert(ignore_permissions=True)
    except (ValueError, TypeError, KeyError, frappe.ValidationError) as e:
        frappe.throw(_(("error in success log" f"error: {str(e)}")))
        return None


def error_log():
    """defining the error log"""
    try:
        frappe.log_error(
            title="ZATCA invoice call failed in clearance status",
            message=frappe.get_traceback(),
        )
    except (ValueError, TypeError, KeyError, frappe.ValidationError) as e:
        frappe.throw(_(("error in error log" f"error: {str(e)}")))
        return None


def _persist_attached_qr_metadata(doc, file_url):
    """Stage only the QR link; the caller owns transaction and submission status.

    Avoid Document.db_set/save: their invoice hooks can perform unrelated work.
    Never update accounting data, modified time, UUID or acceptance status here.
    File persistence is still framework-owned; SQL rollback is not proof of
    physical-file rollback. The parent must discard/reload the document on error.
    """
    frappe.db.set_value(doc.doctype, doc.name, {"ksa_einv_qr": file_url}, update_modified=False)
    doc.ksa_einv_qr = file_url
    doc.notify_update()


def attach_qr_image(
    qrcodeb64, sales_invoice_doc, allow_phase2=False, phase2_status="REPORTED"
):
    """Attach a caller-supplied payload without owning schema or transaction.

    This compatibility adapter serves Sales and POS. The Phase-2 flag is an
    existing dispatch guard, NOT authenticated evidence of authority acceptance.
    Scoped link preservation is not source validation; caller commits remain
    separate work. Ambiguous references are never silently replaced.
    """
    company_doc = read_issuing_cached_doc(frappe, "Company", sales_invoice_doc.company)
    if (
        is_zatca_invoice_enabled(company_doc)
        and resolve_zatca_phase(company_doc) == PHASE_2_VALUE
        and not allow_phase2
    ):
        return
    decision = require_primary_qr_attachment(sales_invoice_doc)
    if decision.action == "PRESERVE":
        return
    try:
        qr_image = io.BytesIO()
        qr = qr_create(qrcodeb64, error="L")
        qr.png(qr_image, scale=4, quiet_zone=4)

        file_doc = read_issuing_doc(frappe,
            {
                "doctype": "File",
                "file_name": f"QR-Phase2-{phase2_status.upper()}-{sales_invoice_doc.name}.png".replace(
                    os.path.sep, "__"
                ),
                "attached_to_doctype": sales_invoice_doc.doctype,
                "attached_to_name": sales_invoice_doc.name,
                "is_private": 1,
                "content": qr_image.getvalue(),
                "attached_to_field": "ksa_einv_qr",
            }
        )
        file_doc.save(ignore_permissions=True)
        _persist_attached_qr_metadata(sales_invoice_doc, file_doc.file_url)

    except (ValueError, TypeError, KeyError, frappe.ValidationError) as e:
        frappe.throw(_(("attach qr images" f"error: {str(e)}")))


def _attach_reported_xml(signed_xmlfile_name, sales_invoice_doc, *, _xml_content=None):
    """Attach the submitted XML only after Reporting accepted it."""
    if _xml_content is None:
        xml_base64 = xml_base64_decode(signed_xmlfile_name)
        _xml_content = base64.b64decode(xml_base64).decode("utf-8")
    file = read_issuing_doc(frappe,
        {
            "doctype": "File",
            "file_name": "Reported xml file " + sales_invoice_doc.name + ".xml",
            "attached_to_doctype": sales_invoice_doc.doctype,
            "is_private": 1,
            "attached_to_name": sales_invoice_doc.name,
            "content": _xml_content,
        }
    )
    file.save(ignore_permissions=True)
    sales_invoice_doc.db_set("custom_ksa_einvoicing_xml", file.file_url)


def _extract_qr_payload(signed_xmlfile_name, *, _xml_content=None):
    """Read the exact QR TLV payload embedded in the XML submitted to ZATCA."""
    source = (
        signed_xmlfile_name
        if _xml_content is None
        else io.BytesIO(_xml_content.encode("utf-8"))
    )
    root = etree.parse(source)
    nodes = root.xpath(
        "//*[local-name()='AdditionalDocumentReference'][*[local-name()='ID' and normalize-space(.)='QR']]"
        "//*[local-name()='EmbeddedDocumentBinaryObject']"
    )
    return nodes[0].text.strip() if nodes and nodes[0].text else None


# Retain the original positional contracts for installed helper replacements.
_CANONICAL_REPORTED_XML_ATTACHMENT = _attach_reported_xml
_CANONICAL_REPORTED_QR_READER = _extract_qr_payload


def _attach_submitted_xml(submitted_invoice, path, invoice):
    """Archive the observed request content when using the canonical helper."""
    if _attach_reported_xml is _CANONICAL_REPORTED_XML_ATTACHMENT:
        return _attach_reported_xml(
            path, invoice, _xml_content=submitted_invoice.xml_text()
        )
    return _attach_reported_xml(path, invoice)


def _submitted_qr_payload(submitted_invoice, path):
    """Read QR from that same observation; keep replacement helper arguments."""
    if _extract_qr_payload is _CANONICAL_REPORTED_QR_READER:
        return _extract_qr_payload(path, _xml_content=submitted_invoice.xml_text())
    return _extract_qr_payload(path)


def _persist_reporting_rejection(invoice_number, response):
    """Preserve legacy rejection writes; execute inside the received-step guard.

    This is NOT an atomic receipt repository. A save hook or commit may already
    have effects when it fails; the guard prevents additional generic error
    writes, not those prior effects. Do not put the deliberate rejection throw
    here: a normal remote rejection must retain its existing exception family.
    """
    invoice_doc = read_issuing_doc(frappe, "Sales Invoice", invoice_number)
    if not _is_valid_zatca_uuid_value(getattr(invoice_doc, "custom_uuid", None)):
        invoice_doc.custom_uuid = "Not Submitted"
    invoice_doc.custom_zatca_status = "Not Submitted"
    invoice_doc.custom_zatca_full_response = response.text
    invoice_doc.save(ignore_permissions=True)
    frappe.db.commit()


def _persist_clearance_rejection(invoice_number, response):
    """Keep legacy Sales Clearance ordering without swallowing local failures.

    Existing per-field commits remain; neither rollback nor durable custody is
    promised. The response text read is part of the guarded persistence step.
    """
    invoice_doc = read_issuing_doc(frappe, "Sales Invoice", invoice_number)
    if not _is_valid_zatca_uuid_value(getattr(invoice_doc, "custom_uuid", None)):
        invoice_doc.db_set(
            "custom_uuid", "Not Submitted", commit=True, update_modified=True
        )
    invoice_doc.db_set(
        "custom_zatca_status", "Not Submitted", commit=True, update_modified=True
    )
    set_zatca_full_response(invoice_doc, response.text)


def reporting_api(
    uuid1, encoded_hash, signed_xmlfile_name, invoice_number, sales_invoice_doc
):
    """reporting api based on the api data and payload"""
    # Reject stored-link/schema problems before HTTP AND legacy error writes.
    require_primary_qr_attachment(sales_invoice_doc, expected_doctype="Sales Invoice")
    processing_response = local_response_failure = False
    try:
        company_abbr = frappe.db.get_value(
            "Company", {"name": sales_invoice_doc.company}, "abbr"
        )

        if not company_abbr:
            frappe.throw(
                _(f"Company with abbreviation {sales_invoice_doc.company} not found.")
            )
        company_doc = read_issuing_doc(frappe, "Company", {"abbr": company_abbr})
        submission = get_submission_context(
            company_abbr, sales_invoice_doc, invoice_number, "invoices/reporting/single",
            expected_doctype="Sales Invoice",
        )
        # Reporting accepts the invoice hash and signed invoice payload.
        submitted_invoice = read_invoice_payload(
            uuid1, encoded_hash, signed_xmlfile_name, read_xml=xml_base64_decode
        )
        capture_before_legacy_side_effects(company_abbr, sales_invoice_doc, runtime=frappe)
        payload = submitted_invoice.as_payload()
        headers = {
            "accept": "application/json",
            "accept-language": "en",
            "Clearance-Status": "0",
            "Accept-Version": "V2",
            "Authorization": submission.authorization.header,
            "Content-Type": "application/json",
        }
        if get_b2c_submission_method(company_doc) != "Batches":
            try:
                frappe.publish_realtime(
                    "show_gif",
                    {"gif_url": "/assets/zatca_erpgulf/js/loading.gif"},
                    user=frappe.session.user,
                )
                confirm_issuing_transport(company_abbr, sales_invoice_doc, runtime=frappe)
                response = requests.post(
                    url=submission.route.url,
                    headers=headers,
                    json=payload,
                    timeout=300,
                )
                # Guard selected local processing for EVERY received status,
                # not deliberate rejection throws or the transport call itself.
                response_step = partial(
                    run_received_response_step, validation_error_type=frappe.ValidationError
                )
                render_response = partial(response_step, received_response_message, format_zatca_response)
                # Error boundary only: HTTP status is NOT acceptance evidence.
                processing_response = response.status_code in (200, 202, 409)
                response_step(frappe.publish_realtime, "hide_gif", user=frappe.session.user)
                # Classify and log ZATCA API responses
                if response.status_code in (200, 202, 409):
                    if response.status_code == 200:
                        status_label = "Success"
                        title = f"ZATCA Success - {invoice_number}"
                    elif response.status_code == 202:
                        status_label = "Warning"
                        title = f"ZATCA Invoice with Warnings - {invoice_number}"
                    elif response.status_code == 409:
                        status_label = "Success (Duplicate Invoice)"
                        title = f"ZATCA Duplicate Success - {invoice_number}"

                    msg = (
                        f"{_('Status Code')}: {response.status_code}<br>"
                        f"{_('ZATCA Response')}: {render_response(response)}"
                    )

                    response_step(
                        log_zatca_event,
                        invoice_number=invoice_number,
                        response_text=msg,
                        status=status_label,
                        uuid=uuid1,
                        title=title
                    )

                else:
                    # All other codes are failures
                    status_label = f"Failed (HTTP {response.status_code})"
                    title = f"ZATCA API Failed - {invoice_number}"
                    msg = (
                        f"{_('Status Code')}: {response.status_code}<br>"
                        f"{_('ZATCA Response')}: {render_response(response)}"
                    )

                    response_step(
                        log_zatca_event,
                        invoice_number=invoice_number,
                        response_text=msg,
                        status=status_label,
                        uuid=uuid1,
                        title=title
                    )

                if response.status_code in (400, 405, 406):
                    response_step(_persist_reporting_rejection, invoice_number, response)
                    frappe.throw(
                        _(
                            (
                                "Error: The request you are sending to ZATCA is in incorrect format. "
                                "Please report to system administrator. "
                                f"Status code: {response.status_code}<br><br>"
                                f"{render_response(response)}"
                            )
                        )
                    )

                if response.status_code in (401, 403, 407, 451):
                    response_step(_persist_reporting_rejection, invoice_number, response)
                    frappe.throw(
                        _(
                            (
                                "Error: ZATCA Authentication failed. "
                                "Your access token may be expired or not valid. "
                                "Please contact your system administrator. "
                                f"Status code: {response.status_code}<br><br>"
                                f"{render_response(response)}"
                            )
                        )
                    )
                if response.status_code == 409:
                    msg = _("Submission successful:") + "<br><br>"
                    msg += (
                        f"{_('Status Code')}: {response.status_code}<br><br> "
                        f"{_('ZATCA Response')}: {render_response(response)}<br><br>"
                    )

                    # Update PIH
                    record_submission_owner_success(
                        submission, encoded_hash, sales_invoice_doc, msg
                    )

                    _attach_submitted_xml(
                        submitted_invoice, signed_xmlfile_name, sales_invoice_doc
                    )
                    # Persist the exact QR that was submitted after Reporting accepts it.
                    qr_payload = _submitted_qr_payload(submitted_invoice, signed_xmlfile_name)
                    if qr_payload:
                        attach_qr_image(qr_payload, sales_invoice_doc, allow_phase2=True)
                    invoice_doc = read_issuing_doc(frappe, "Sales Invoice", invoice_number)
                    invoice_doc.custom_zatca_full_response = response.text
                    invoice_doc.custom_uuid = uuid1
                    invoice_doc.custom_zatca_status = "REPORTED"
                    invoice_doc.save(ignore_permissions=True)
                    frappe.db.commit()
                    

                    success_log(response.text, uuid1, invoice_number)
                
                if response.status_code not in (200, 202, 409):
                    response_step(_persist_reporting_rejection, invoice_number, response)
                    frappe.throw(
                        _(
                            (
                                "Error: ZATCA server busy or not responding."
                                " Try after sometime or contact your system administrator. "
                                f"Status code: {response.status_code}<br><br>"
                                f"{render_response(response)}"
                            )
                        )
                    )

                if response.status_code in (200, 202):
                    msg = (
                        _("Submission successful:") + "<br><br>"
                        if response.status_code == 200
                        else (
                            "REPORTED WITH WARNINGS: <br><br> "
                            "Please copy the below message and send it to your system administrator "
                            "to fix this warnings before next submission <br><br>"
                        )
                    )
                    msg += (
                        f"{_('Status Code')}: {response.status_code}<br><br> "
                        f"{_('ZATCA Response')}: {render_response(response)}<br><br>"
                    )
                    record_submission_owner_success(
                        submission, encoded_hash, sales_invoice_doc, msg
                    )

                    _attach_submitted_xml(
                        submitted_invoice, signed_xmlfile_name, sales_invoice_doc
                    )
                    # Persist the exact QR that was submitted after Reporting accepts it.
                    qr_payload = _submitted_qr_payload(submitted_invoice, signed_xmlfile_name)
                    if qr_payload:
                        attach_qr_image(qr_payload, sales_invoice_doc, allow_phase2=True)
                    invoice_doc = read_issuing_doc(frappe, "Sales Invoice", invoice_number)
                    # invoice_doc.db_set(
                    #     "custom_zatca_full_response",
                    #     msg,
                    #     commit=True,
                    #     update_modified=True,
                    # )
                    # invoice_doc.db_set(
                    #     "custom_uuid", uuid1, commit=True, update_modified=True
                    # )
                    # invoice_doc.db_set(
                    #     "custom_zatca_status",
                    #     "REPORTED",
                    #     commit=True,
                    #     update_modified=True,
                    # )
                    invoice_doc.custom_zatca_full_response = response.text
                    invoice_doc.custom_uuid = uuid1
                    invoice_doc.custom_zatca_status = "REPORTED"
                    invoice_doc.save(ignore_permissions=True)
                    frappe.db.commit()
                    success_log(response.text, uuid1, invoice_number)
                else:

                    error_log()
                
            except (ValueError, TypeError, KeyError, frappe.ValidationError) as e:
                if processing_response:
                    raise  # Outer boundary suppresses legacy error persistence.
                frappe.throw(_(f"Error in reporting API-2 original reporting: {str(e)}"))

    except (ValueError, TypeError, KeyError, frappe.ValidationError) as e:
        if processing_response:
            local_response_failure = True
        else:
            invoice_doc = read_issuing_doc(frappe, "Sales Invoice", invoice_number)
            invoice_doc.custom_zatca_full_response = f"Error: {str(e)}"
            invoice_doc.save(ignore_permissions=True)  # or with permissions if needed
            frappe.db.commit()
            frappe.throw(_(f"Error in reporting API-1: {str(e)}"))
    if local_response_failure:
        raise_local_response_review()


def clearance_api(
    uuid1, encoded_hash, signed_xmlfile_name, invoice_number, sales_invoice_doc
):
    """The clearance api with payload and headeders aand signed xml data"""
    require_primary_qr_attachment(sales_invoice_doc, expected_doctype="Sales Invoice")
    processing_response = local_response_failure = False
    try:
        company_abbr = frappe.db.get_value(
            "Company", {"name": sales_invoice_doc.company}, "abbr"
        )
        if not company_abbr:
            frappe.throw(
                _(
                    f" problem with company name in {sales_invoice_doc.company} not found."
                )
            )
        submission = get_submission_context(
            company_abbr, sales_invoice_doc, invoice_number, "invoices/clearance/single",
            expected_doctype="Sales Invoice",
        )
        submitted_invoice = read_invoice_payload(
            uuid1, encoded_hash, signed_xmlfile_name, read_xml=xml_base64_decode
        )
        capture_before_legacy_side_effects(company_abbr, sales_invoice_doc, runtime=frappe)
        payload = submitted_invoice.as_payload()

        headers = {
            "accept": "application/json",
            "accept-language": "en",
            "Clearance-Status": "1",
            "Accept-Version": "V2",
            "Authorization": submission.authorization.header,
            "Content-Type": "application/json",
        }
        frappe.publish_realtime(
            "show_gif",
            {"gif_url": "/assets/zatca_erpgulf/js/loading.gif"},
            user=frappe.session.user,
        )

        confirm_issuing_transport(company_abbr, sales_invoice_doc, runtime=frappe)
        response = requests.post(
            url=submission.route.url,
            headers=headers,
            json=payload,
            timeout=300,
        )
        # Presentation failures cannot replace a received rejection/error with
        # generic local failure writes. Normal rejection handling stays below.
        response_step = partial(
            run_received_response_step, validation_error_type=frappe.ValidationError
        )
        render_response = partial(response_step, received_response_message, format_zatca_response)
        # Preserve the legacy branch set without treating status as proof.
        processing_response = response.status_code in (200, 202, 409)
        
        if response.status_code in (200, 202, 409):
            if response.status_code == 200:
                status_label = "Success"
                title = f"ZATCA Success - {invoice_number}"
            elif response.status_code == 202:
                status_label = "Warning"
                title = f"ZATCA Invoice with Warnings - {invoice_number}"
            elif response.status_code == 409:
                status_label = "Success (Duplicate Invoice)"
                title = f"ZATCA Duplicate Success - {invoice_number}"

            msg = (
                f"{_('Status Code')}: {response.status_code}<br>"
                f"{_('ZATCA Response')}: {render_response(response)}"
            )

            response_step(
                log_zatca_event,
                invoice_number=invoice_number,
                response_text=msg,
                status=status_label,
                uuid=uuid1,
                title=title
            )

        else:
                    # All other codes are failures
            status_label = f"Failed (HTTP {response.status_code})"
            title = f"ZATCA API Failed - {invoice_number}"
            msg = (
                f"{_('Status Code')}: {response.status_code}<br>"
                f"{_('ZATCA Response')}: {render_response(response)}"
            )

            response_step(
                log_zatca_event,
                invoice_number=invoice_number,
                response_text=msg,
                status=status_label,
                uuid=uuid1,
                title=title
            )
        response_step(frappe.publish_realtime, "hide_gif", user=frappe.session.user)
        if response.status_code == 303:
            invoice_doc = read_issuing_doc(frappe, "Sales Invoice", invoice_number)
            invoice_doc.db_set(
                "custom_zatca_status", "Not Submitted", commit=True, update_modified=True
            )
            invoice_doc.db_set(
                "custom_zatca_full_response",
                "ZATCA Clearance is disabled; submit through the Reporting API.",
                commit=True,
                update_modified=True,
            )
            return "CLEARANCE_DISABLED"
        if response.status_code in (400, 405, 406):
            response_step(_persist_clearance_rejection, invoice_number, response)
            frappe.throw(
                _(
                    (
                        "Error: The request you are sending to ZATCA is in incorrect format. "
                        f"Status code: {response.status_code}<br><br>"
                        f"{render_response(response)}"
                    )
                )
            )
        if response.status_code in (401, 403, 407, 451):
            response_step(_persist_clearance_rejection, invoice_number, response)
            frappe.throw(
                _(
                    (
                        "Error: ZATCA Authentication failed. "
                        f"Status code: {response.status_code}<br><br>"
                        f"{render_response(response)}"
                    )
                )
            )

        if response.status_code == 409:
            msg = _("Submission successful:") + "<br><br>"
            msg += (
                f"{_('Status Code')}: {response.status_code}<br><br> "
                f"{_('ZATCA Response')}: {render_response(response)}<br><br>"
            )

            # Update PIH
            record_submission_owner_success(
                submission, encoded_hash, sales_invoice_doc, msg
            )

            invoice_doc = read_issuing_doc(frappe, "Sales Invoice", invoice_number)
            invoice_doc.custom_zatca_full_response = response.text
            invoice_doc.custom_uuid = uuid1
            invoice_doc.custom_zatca_status = "CLEARED"
            invoice_doc.save(ignore_permissions=True)
            frappe.db.commit()
            

            success_log(response.text, uuid1, invoice_number)
        # else:

        #     error_log()
        if response.status_code not in (200, 202, 409):
            response_step(_persist_clearance_rejection, invoice_number, response)
            frappe.throw(
                _(
                    f"Error: ZATCA server busy or not responding. Status code: {response.status_code}"
                )
            )

        if response.status_code in (200, 202):
            msg = (
                "CLEARED WITH WARNINGS: <br><br>"
                if response.status_code == 202
                else _("Submission successful:") + "<br><br>"
            )
            msg += (
                f"{_('Status Code')}: {response.status_code}<br><br>"
                f"{_('ZATCA Response')}: {render_response(response)}<br><br>"
            )

            record_submission_owner_success(
                submission, encoded_hash, sales_invoice_doc, msg
            )

            invoice_doc = read_issuing_doc(frappe, "Sales Invoice", invoice_number)
            set_zatca_full_response(
                invoice_doc, response.text, commit=True, update_modified=True
            )
            invoice_doc.db_set("custom_uuid", uuid1, commit=True, update_modified=True)
            invoice_doc.db_set(
                "custom_zatca_status", "CLEARED", commit=True, update_modified=True
            )

            data = response.json()
            base64_xml = data.get("clearedInvoice")
            xml_cleared = base64.b64decode(base64_xml).decode("utf-8")
            file = read_issuing_doc(frappe,
                {
                    "doctype": "File",
                    "file_name": "Cleared xml file " + sales_invoice_doc.name + ".xml",
                    "attached_to_doctype": sales_invoice_doc.doctype,
                    "is_private": 1,
                    "attached_to_name": sales_invoice_doc.name,
                    "content": xml_cleared,
                }
            )
            file.save(ignore_permissions=True)
            sales_invoice_doc.db_set("custom_ksa_einvoicing_xml", file.file_url)

            # ZATCA returns the authoritative QR inside clearedInvoice. The
            # phase-2 on_submit hook runs before this response is stored, and
            # db_set does not fire on_update_after_submit, so create the image
            # here while the response XML is available. This is local only;
            # it never submits the invoice again.
            qr_payload = _extract_qr_payload_from_xml(xml_cleared.encode("utf-8"))
            if qr_payload:
                attach_qr_image(
                    qr_payload,
                    invoice_doc,
                    allow_phase2=True,
                    phase2_status="CLEARED",
                )
            success_log(response.text, uuid1, invoice_number)
            return xml_cleared
        else:
            error_log()

    except (ValueError, TypeError, KeyError, frappe.ValidationError) as e:
        if processing_response:
            local_response_failure = True
        else:
            invoice_doc = read_issuing_doc(frappe, "Sales Invoice", invoice_number)
            invoice_doc.db_set(
                "custom_zatca_full_response",
                f"Error: {str(e)}",
                commit=True,
                update_modified=True,
            )
            invoice_doc.db_set(
                "custom_zatca_status",
                "503 Service Unavailable",
                commit=True,
                update_modified=True,
            )
            frappe.throw(_(f"Error in clearance API: {str(e)}"))
    if local_response_failure:
        raise_local_response_review()


def is_file_attached(file_url):
    """Check if a file is attached by verifying its existence in the database."""
    return file_url and frappe.db.exists("File", {"file_url": file_url})


def is_qr_and_xml_attached(sales_invoice_doc):
    """Check if both QR code and XML file are already"""

    # Get the QR Code field value
    qr_code = sales_invoice_doc.get("ksa_einv_qr")

    # Get the XML file if attached
    xml_file = frappe.db.get_value(
        "File",
        {
            "attached_to_doctype": sales_invoice_doc.doctype,
            "attached_to_name": sales_invoice_doc.name,
            "file_name": ["like", REPORTED_XML],
        },
        "file_url",
    )

    # Ensure both files exist before confirming attachment
    return is_file_attached(qr_code) and is_file_attached(xml_file)


@frappe.whitelist(allow_guest=False)
def zatca_call(
    invoice_number,
    compliance_type="0",
    any_item_has_tax_template=False,
    company_abbr=None,
    source_doc=None,
):
    """zatca call which includes the function calling and validation reguarding the api and
    based on this the zATCA output and message is getting"""
    compliance_type = normalize_generator_compliance_type(compliance_type)
    if compliance_type != "0":
        return dispatch_generator_compliance(
            "Sales Invoice", invoice_number, compliance_type, company_abbr
        )
    if maybe_defer_invoice_submission('Sales Invoice', invoice_number, runtime=frappe, translate=_):
        return
    from .native_provider import maybe_process_native_invoice
    native = maybe_process_native_invoice('Sales Invoice', invoice_number, runtime=frappe, translate=_,
        build=lambda locked: zatca_call(locked.name))
    if native is not None:
        return native
    try:
        if not frappe.db.exists("Sales Invoice", invoice_number):
            frappe.throw(_("Invoice Number is NOT Valid: " + str(invoice_number)))
        with invoice_issuing_attempt('Sales Invoice', invoice_number, runtime=frappe,
                                     translate=_, namespace=globals()) as issuing_context:
            invoice = xml_tags()
            invoice, uuid1, sales_invoice_doc, any_item_has_tax_template = prepare_invoice_generation(
                invoice, invoice_number, namespace=globals(), doctype='Sales Invoice',
            )
            # Signing and HTTP must follow the same saved invoice issuer.
            source_doc = sales_invoice_doc
            issuing_context.bind_prepared_invoice(source_doc)
            issuing_context.confirm_current()
            # Get the company abbreviation
            company_abbr = issuing_context.company_abbr

            customer_doc = read_issuing_doc(frappe, "Customer", sales_invoice_doc.customer)

            # Export validation
            if getattr(sales_invoice_doc, "custom_zatca_export_invoice", 0) == 1:
                customer_country = _get_customer_country_code(sales_invoice_doc, customer_doc)
                if customer_country == "SA":
                    frappe.throw(_("Export Invoice cannot be enabled for a customer in Saudi Arabia."))

            invoice = populate_invoice_type(
                invoice, sales_invoice_doc, customer_doc,
                namespace=globals(), doctype="Sales Invoice",
            )
            invoice = populate_invoice_parties(
                invoice, sales_invoice_doc, invoice_number, company_abbr,
                tools=PartyXmlTools.from_namespace(
                    globals(), doctype="Sales Invoice", purpose="invoice",
                ),
            )

            invoice = populate_document_tax(
                invoice, sales_invoice_doc,
                tools=DocumentTaxTools.from_namespace(
                    globals(), has_template=any_item_has_tax_template, include_nominal=True,
                ),
                is_nominal=lambda: sales_invoice_doc.custom_zatca_nominal_invoice == 1,
            )
            invoice = populate_sales_items(
                invoice, sales_invoice_doc, namespace=globals(),
                has_template=any_item_has_tax_template,
            )

            file_content=xml_structuring(invoice)

            issuing_context.confirm_current()
            signed_xml = sign_invoice_xml(
                file_content, company_abbr, source_doc,
                tools=SigningTools.from_namespace(globals()),
            )
            encoded_hash = signed_xml.encoded_hash
            qrcodeb64 = signed_xml.qr_payload
            updated_xml_string = signed_xml.xml
            issuing_context.confirm_current()
            issuing_context.expect_prepared_payload(uuid1, encoded_hash)
            signed_xmlfile_name = structuring_signedxml(invoice_number,updated_xml_string)
            if get_alias_value("customer_b2c", customer_doc, 0) == 1:
                attach_qr_image(qrcodeb64, sales_invoice_doc)
                reporting_api(
                    uuid1,
                    encoded_hash,
                    signed_xmlfile_name,
                    invoice_number,
                    sales_invoice_doc,
                )

            else:
                company_doc = read_issuing_doc(frappe, "Company", sales_invoice_doc.company)
                if is_clearance_enabled(company_doc):
                    clearance_api(
                        uuid1,
                        encoded_hash,
                        signed_xmlfile_name,
                        invoice_number,
                        sales_invoice_doc,
                    )
                else:
                    reporting_api(
                        uuid1,
                        encoded_hash,
                        signed_xmlfile_name,
                        invoice_number,
                        sales_invoice_doc,
                    )
                attach_qr_image(qrcodeb64, sales_invoice_doc)

    except DeclaredVatError:
        raise
    except (ValueError, TypeError, KeyError, frappe.ValidationError) as e:
        frappe.log_error(
            title="ZATCA invoice call failed",
            message=f"{frappe.get_traceback()}\nError: {str(e)}",
        )


@frappe.whitelist(allow_guest=False)
def zatca_call_compliance(
    invoice_number,
    company_abbr=None,
    source_doc=None,
    compliance_type="0",
    any_item_has_tax_template=False,
    company_name=None,
    validation_type=None,
):
    """Test an invoice snapshot; an explicit type never changes Company settings."""

    try:
        if source_doc:
            source_doc = read_issuing_doc(frappe, json.loads(source_doc))

        if company_name:
            if not frappe.db.exists("Company", company_name):
                frappe.throw(_(f"Company {company_name} not found."))
        elif company_abbr:
            company_name = frappe.db.get_value("Company", {"abbr": company_abbr}, "name")
            if not company_name:
                frappe.throw(_(f"Company with abbreviation {company_abbr} not found."))
        else:
            frappe.throw(_("Company is required for ZATCA compliance check."))

        company_doc = read_issuing_doc(frappe, "Company", company_name)

        try:
            # Existing single-check callers select the Company label (some UI
            # callers also send a hard-coded numeric value). Batch callers pass
            # an explicit label, avoiding shared mutable Company state.
            compliance_type = resolve_compliance_type(
                company_doc.custom_validation_type if validation_type is None else validation_type,
                fallback=compliance_type if validation_type is None else "0",
            )
        except ValueError:
            frappe.throw(_("Select a valid ZATCA compliance document type."))
        if not frappe.db.exists("Sales Invoice", invoice_number):
            frappe.throw(_("Invoice Number is NOT Valid: " + str(invoice_number)))
        invoice = xml_tags()
        invoice, uuid1, sales_invoice_doc = salesinvoice_data(
            invoice, invoice_number, purpose="compliance"
        )
        if source_doc is None:
            source_doc = sales_invoice_doc

        if getattr(sales_invoice_doc, "company", None) and sales_invoice_doc.company != company_doc.name:
            frappe.throw(
                _(
                    "Sample Invoice {0} belongs to Company {1}, not selected Company {2}."
                ).format(invoice_number, sales_invoice_doc.company, company_doc.name)
            )

        with issuing_attempt(company_abbr, source_doc, purpose='compliance',
                             runtime=frappe, translate=_, invoice_doc=sales_invoice_doc) as issuing_context:
            any_item_has_tax_template = resolve_invoice_template_mode(
                sales_invoice_doc, runtime=frappe, translate=_)
            invoice = invoice_typecode_compliance(invoice, compliance_type)
            invoice = populate_invoice_parties(
                invoice, sales_invoice_doc, invoice_number, company_abbr,
                tools=PartyXmlTools.from_namespace(
                    globals(), doctype="Sales Invoice", purpose="compliance",
                ),
                compliance_type=compliance_type,
            )

            invoice = populate_document_tax(
                invoice, sales_invoice_doc,
                tools=DocumentTaxTools.from_namespace(
                    globals(), has_template=any_item_has_tax_template, include_nominal=True,
                ),
                is_nominal=lambda: sales_invoice_doc.custom_zatca_nominal_invoice == 1,
            )

            if not any_item_has_tax_template:
                invoice = item_data(invoice, sales_invoice_doc)

            else:
                item_data_with_template(invoice, sales_invoice_doc)
            # Generate and process the XML data
            file_content=xml_structuring(invoice)

            issuing_context.confirm_current()
            signed_xml = sign_invoice_xml(
                file_content, company_abbr, source_doc,
                tools=SigningTools.from_namespace(globals()),
            )
            encoded_hash = signed_xml.encoded_hash
            qrcodeb64 = signed_xml.qr_payload
            updated_xml_string = signed_xml.xml
            # Use the established formatter, but never write the live invoice's
            # submission filename. The sample disappears even when the API raises.
            issuing_context.confirm_current()
            formatted_xml = format_zatca_signed_xml(updated_xml_string)
            with temporary_compliance_xml(formatted_xml) as sample_path:
                issuing_context.seal_xml(sample_path, formatted_xml, identity=(uuid1, encoded_hash))
                return compliance_api_call(
                    uuid1, encoded_hash, sample_path, company_abbr, source_doc
                )

    except DeclaredVatError:
        raise
    except (ValueError, TypeError, KeyError, frappe.ValidationError) as e:
        frappe.log_error(
            title="ZATCA invoice call failed", message=frappe.get_traceback()
        )
        frappe.throw(_("Error in ZATCA invoice call: " + str(e)))
        return None


@frappe.whitelist(allow_guest=False)
def zatca_background(invoice_number, source_doc, bypass_background_check=False):
    """defines the zatca bacground"""
    try:
        # frappe.throw("DEBUG: Country found in address: ")
        if source_doc:
            source_doc = read_issuing_doc(frappe, json.loads(source_doc))
        sales_invoice_doc = read_issuing_doc(frappe, "Sales Invoice", invoice_number)
        company_name = sales_invoice_doc.company
        settings = read_issuing_doc(frappe, "Company", company_name)
        company_abbr = settings.abbr
        company_doc = read_issuing_doc(frappe, "Company", {"abbr": company_abbr})
        # if company_doc.custom_zatca_invoice_enabled != 1 or (
        #     company_doc.custom_zatca_invoice_enabled == 1
        #     and company_doc.custom_phase_1_or_2 == "Phase-1"
        # ):
        #     # frappe.msgprint("Zatca Invoice is not enabled or Phase is not Phase-1. Submitting the document.")
        #     return
        # customer_doc = read_issuing_doc(frappe, "Customer", sales_invoice_doc.customer)
        # if company_doc.tax_id and customer_doc.tax_id:
        #     if company_doc.tax_id.strip() == customer_doc.tax_id.strip():
        #         sales_invoice_doc.custom_zatca_status = "Intra-company transfer"
        #         sales_invoice_doc.custom_zatca_full_response = "Intra-company transfer"
        #         sales_invoice_doc.save(ignore_permissions=True)
        #         frappe.db.commit()
        #         return

        if (
            sales_invoice_doc.taxes
            and sales_invoice_doc.taxes[0].included_in_print_rate == 1
        ):
            if (any(item.item_tax_template for item in sales_invoice_doc.items)
                    and not verified_declared_templates(sales_invoice_doc, runtime=frappe, translate=_, sales=True)):
                frappe.throw(
                    _(
                        "As per ZATCA regulation,Item Tax Template cannot be used when taxes "
                        "are included in the print rate. Please remove Item Tax Templates."
                    )
                )
        any_item_has_tax_template = any(
            item.item_tax_template for item in sales_invoice_doc.items
        )
        if any_item_has_tax_template and not all(
            item.item_tax_template for item in sales_invoice_doc.items
        ):
            frappe.throw(
                _(
                    "As per ZATCA regulation,If any one item has an Item Tax Template,"
                    " all items must have an Item Tax Template."
                )
            )
        tax_categories = set()
        for item in sales_invoice_doc.items:
            if item.item_tax_template:
                item_tax_template = read_issuing_doc(frappe,
                    "Item Tax Template", item.item_tax_template
                )
                zatca_tax_category = item_tax_template.custom_zatca_tax_category
                tax_categories.add(zatca_tax_category)
                for tax in item_vat_rows(item_tax_template, runtime=frappe, translate=_):
                    tax_rate = float(tax.tax_rate)

                    if f"{tax_rate:.2f}" not in [
                        "5.00",
                        "15.00",
                    ] and zatca_tax_category not in [
                        "Zero Rated",
                        "Exempted",
                        "Services outside scope of tax / Not subject to VAT",
                    ]:
                        frappe.throw(
                            _(
                                (
                                    "As per ZATCA regulation,ZATCA tax category should be"
                                    " 'Zero Rated','Exempted' or 'Services outside scope of tax / Not subject to VAT' "
                                    "for items with tax rate not equal to 5.00 or 15.00."
                                )
                            )
                        )

                    if (
                        f"{tax_rate:.2f}" == "15.00"
                        and zatca_tax_category != "Standard"
                    ):
                        frappe.throw(
                            _(
                                "Check the ZATCA category code and enable it as standard."
                            )
                        )
        if not company_doc.tax_id:
            frappe.throw(_("As per ZATCA regulations, Company Tax ID is mandatory"))
        if company_doc.tax_id:
            if not (company_doc.tax_id.isdigit() and len(company_doc.tax_id) == 15):
                frappe.throw(
                    _(
                        "As per ZATCA regulations, Company Tax ID must be a 15-digit number"
                    )
                )
            elif not (
                company_doc.tax_id.startswith("3") and company_doc.tax_id.endswith("3")
            ):
                frappe.throw(
                    _(
                        "As per ZATCA regulations, Company Tax ID must start with 3 and end with 3"
                    )
                )
        address = get_address(sales_invoice_doc, company_doc)
        if not address.address_line1:
            frappe.throw(
                _(
                    "As per ZATCA regulations, Address Line 1 is required in the company address."
                )
            )

        if not address.address_line2:
            frappe.throw(
                _(
                    "As per ZATCA regulations, Address Line 2 is required in the company address."
                )
            )

        if (
            not address.custom_building_number
            or not address.custom_building_number.isdigit()
            or len(address.custom_building_number) != 4
        ):
            frappe.throw(
                _(
                    "As per ZATCA regulations, Building Number must be exactly 4 digitsin company address."
                )
            )

        if (
            not address.pincode
            or not address.pincode.isdigit()
            or len(address.pincode) != 5
        ):
            frappe.throw(
                _(
                    "As per ZATCA regulations, Pincode must be exactly 5 digits in company address."
                )
            )
        base_discount_amount = sales_invoice_doc.get("base_discount_amount", 0.0)
        if (
            sales_invoice_doc.custom_zatca_nominal_invoice == 1
            and sales_invoice_doc.get("base_discount_amount", 0.0) < 0
        ):
            frappe.throw(
                _(
                    (
                        "As per ZATCA regulations, Only the document level discount is possible for  "
                        "ZATCA nominal invoices.Please ensure the discount is applied correctly."
                    )
                )
            )
        customer_doc = read_issuing_doc(frappe, "Customer", sales_invoice_doc.customer)
        if get_alias_value("customer_b2c", customer_doc, 0) == 0:
            if not get_alias_value("customer_buyer_id", customer_doc, ""):
                frappe.throw(
                    "As per ZATCA regulations - For B2B Customers, customer CR number has to be provided"
                )
        if get_alias_value("customer_b2c", customer_doc, 0) != 1:
            address, _source = resolve_customer_address(sales_invoice_doc, customer_doc)
            # frappe.throw(f"DEBUG: Country found in address: '{address.country}'")
            if not address:
                frappe.throw(
                    _(
                        "As per ZATCA regulations, Customer address is mandatory for non-B2C customers."
                    )
                )

            # ZATCA-required field validation
            if not address.address_line1:
                frappe.throw(
                    _(
                        "As per ZATCA regulations, Address Line 1 is required in customer address."
                    )
                )
            if not address.address_line2:
                frappe.throw(
                    _(
                        "As per ZATCA regulations,Address Line 2 is required in customer address."
                    )
                )

            if address and is_saudi_country(address.country):
                if (
                    not address.custom_building_number
                    or not address.custom_building_number.isdigit()
                    or len(address.custom_building_number) != 4
                ):

                    frappe.throw(
                        _(
                            "As per ZATCA regulations,Building Number must be exactly 4 digits in customer address."
                        )
                    )
                if (
                    not address.pincode
                    or not address.pincode.isdigit()
                    or len(address.pincode) != 5
                ):
                    frappe.throw(
                        _(
                            "As per ZATCA regulations, Pincode must be exactly 5 digits in customer address."
                        )
                    )
            # if get_alias_value("customer_b2c", customer_doc, 0) != 1:
            if address and is_saudi_country(address.country) and not get_alias_value("customer_buyer_id", customer_doc, ""):
            # if address and is_saudi_country(address.country):
                if not customer_doc.tax_id:
                    frappe.throw(
                        _(
                            "As per ZATCA regulations,Tax ID is required for customers in Saudi Arabia."
                        )
                    )
                elif (
                    not customer_doc.tax_id.isdigit() or len(customer_doc.tax_id) != 15
                ):
                    frappe.throw(
                        _(
                            "As per ZATCA regulations,Customer Tax ID must be exactly 15 digits."
                        )
                    )
                elif not (
                    customer_doc.tax_id.startswith("3")
                    and customer_doc.tax_id.endswith("3")
                ):
                    frappe.throw(
                        _(
                            "As per ZATCA regulations, Customer Tax ID must start with 3 and end with 3."
                        )
                    )
        if not get_alias_value("customer_buyer_id_type", customer_doc, "") and get_alias_value("customer_buyer_id", customer_doc, ""):
            frappe.throw(_("Buyer ID must be blank if Buyer ID Type is not set."))
        if "claudion4saudi" in frappe.get_installed_apps():
            if (
                hasattr(sales_invoice_doc, "custom_advances_copy")
                and sales_invoice_doc.custom_advances_copy
            ):
                if (
                    sales_invoice_doc.custom_advances_copy[0].reference_name
                    and get_alias_value("customer_b2c", customer_doc, 0) == 1
                ):
                    frappe.throw(
                        _(
                            "As per ZATCA regulations, Advance allocation is supported for "
                            "non B2C customers. Please change the Customer type to B2B."
                        )
                    )
        if (
            sales_invoice_doc.custom_zatca_nominal_invoice == 1
            and sales_invoice_doc.get("additional_discount_percentage", 0.0) != 100
        ):
            frappe.throw(
                _(
                    "As per ZATCA regulations,Only a 100% discount is allowed for ZATCA"
                    " nominal invoices.Please ensure the additional discount percentage is set to 100."
                )
            )

        if (
            sales_invoice_doc.custom_zatca_nominal_invoice == 1
            and sales_invoice_doc.get("custom_submit_line_item_discount_to_zatca")
        ):
            frappe.throw(
                _(
                    "As per ZATCA regulations, For nominal invoices, please disable line item"
                    "discounts by unchecking 'Submit Line Item Discount to ZATCA'."
                )
            )

        if (
            len(tax_categories) > 1
            and base_discount_amount > 0
            and (
                sales_invoice_doc.custom_zatca_nominal_invoice == 1
                or not _has_erp_distributed_discount(sales_invoice_doc)
            )
        ):
            frappe.throw(
                _(
                    "As per ZATCA regulations, ZATCA does not respond for multiple items with multiple tax categories"
                    " with doc-level discount. Please ensure all items have the same tax category."
                )
            )
        # ERPNext can distribute a Grand Total discount across the item net
        # amounts and the tax after discount.  The XML builder then uses those
        # net line amounts as the source of truth and does not add a second
        # document-level allowance.  Reject only cases where that normalized
        # line-net model is not actually present.
        if (
            base_discount_amount > 0
            and sales_invoice_doc.apply_discount_on != "Net Total"
            and not _use_line_net_amounts_discount_model(sales_invoice_doc)
        ):
            frappe.throw(
                _(
                    "As per ZATCA regulations,You cannot put discount on Grand total as the tax is already calculated."
                    " Please make sure your discount is in Net total field."
                )
            )

        if base_discount_amount < 0 and sales_invoice_doc.is_return == 0:
            frappe.throw(
                _(
                    "As per ZATCA regulations,Additional discount cannot be negative. Please enter a positive value."
                )
            )

        if not frappe.db.exists("Sales Invoice", invoice_number):
            frappe.throw(
                _(
                    "Please save and submit the invoice before sending to ZATCA: "
                    + str(invoice_number)
                )
            )

        if sales_invoice_doc.docstatus in [0, 2]:
            frappe.throw(
                _(
                    "Please submit the invoice before sending to ZATCA: "
                    + str(invoice_number)
                )
            )

        if sales_invoice_doc.custom_zatca_status in ["REPORTED", "CLEARED"]:
            frappe.throw(_("Already submitted to Zakat and Tax Authority"))

        if not is_zatca_invoice_enabled(settings):
            frappe.throw(
                _(
                    "ZATCA Invoice is not enabled in Company Settings,"
                    " Please contact your system administrator"
                )
            )
        # if settings.custom_phase_1_or_2 == "Phase-2":
        is_gpos_installed = "gpos" in frappe.get_installed_apps()

        # Check if the field exists
        field_exists = frappe.get_meta("Sales Invoice").has_field("custom_unique_id")
        if is_gpos_installed:
            if sales_invoice_doc.custom_xml and not sales_invoice_doc.custom_qr_code:
                frappe.throw(
                    _(
                        "Please provide the 'qr_code' data when 'xml' is filled for invoice: "
                        + str(invoice_number)
                    )
                )
        if resolve_zatca_phase(settings) == PHASE_2_VALUE:
            if field_exists and sales_invoice_doc.custom_unique_id:
                
                if is_gpos_installed and sales_invoice_doc.custom_xml:
                    # Set the custom XML field
                    custom_xml_field = sales_invoice_doc.custom_xml
                    submit_sales_invoice_withxmlqr(
                        sales_invoice_doc, custom_xml_field, invoice_number
                    )
                    
                else:
                    zatca_call_withoutxml(
                        invoice_number,
                        "0",
                        any_item_has_tax_template,
                        company_abbr,
                        source_doc,
                    )
            else:
                if is_qr_and_xml_attached(sales_invoice_doc):
                    custom_xml_field = frappe.db.get_value(
                        "File",
                        {
                            "attached_to_doctype": sales_invoice_doc.doctype,
                            "attached_to_name": sales_invoice_doc.name,
                            "file_name": ["like", REPORTED_XML],
                        },
                        "file_url",
                    )
                    submit_sales_invoice_simplifeid(
                        sales_invoice_doc, custom_xml_field, invoice_number
                    )
                elif (
                    get_b2c_submission_method(settings) == "Background"
                    and not bypass_background_check and get_alias_value("customer_b2c", customer_doc, 0) == 1
                ):
                    zatca_call_scheduler_background(
                        invoice_number,
                        "0",
                        any_item_has_tax_template,
                        company_abbr,
                        source_doc,
                    )
                else:

                    zatca_call(
                        invoice_number,
                        "0",
                        any_item_has_tax_template,
                        company_abbr,
                        source_doc,
                    )

        else:
            create_qr_code(sales_invoice_doc, method=None)
        return "Success"
    except (DeclaredVatError, ExistingXmlSubmissionError):
        raise
    except (ValueError, TypeError, KeyError, frappe.ValidationError) as e:
        frappe.throw(_("Error in background call : " + str(e)))


@frappe.whitelist(allow_guest=False)
def zatca_background_on_submit(doc, _method=None, bypass_background_check=False):
    """Validate normally; defer Phase2 transport until the ERP commit succeeds."""
    with invoice_submit_hook('Sales Invoice', doc, runtime=frappe, translate=_):
        return _process_submitted_invoice(doc, _method, bypass_background_check)


def _process_submitted_invoice(doc, _method=None, bypass_background_check=False):
    """referes according to the ZATC based sytem with the submitbutton of the sales invoice"""
    try:
        source_doc = doc
        sales_invoice_doc = doc
        invoice_number = sales_invoice_doc.name
        sales_invoice_doc = read_issuing_doc(frappe, "Sales Invoice", invoice_number)
        company_abbr = frappe.db.get_value(
            "Company", {"name": sales_invoice_doc.company}, "abbr"
        )
        if not company_abbr:
            frappe.throw(
                _(f"Company abbreviation for {sales_invoice_doc.company} not found.")
            )
        company_doc = read_issuing_doc(frappe, "Company", {"abbr": company_abbr})
        customer_doc = read_issuing_doc(frappe, "Customer", sales_invoice_doc.customer)
        if not is_zatca_invoice_enabled(company_doc):
            # frappe.msgprint("Zatca Invoice is not enabled. Submitting the document.")
            return  # Exit the function without further checks

        # ? Skip ZATCA logic if Company Tax ID = Customer Tax ID
        if company_doc.tax_id and customer_doc.tax_id:
            if company_doc.tax_id.strip() == customer_doc.tax_id.strip():
                sales_invoice_doc.custom_zatca_status = "Intra-company transfer"
                sales_invoice_doc.custom_zatca_full_response = "Intra-company transfer"
                # These output fields belong to the enclosing ERP transaction.
                # Avoid save hooks and an early commit of its accounting writes.
                frappe.db.set_value(sales_invoice_doc.doctype, sales_invoice_doc.name, {
                    'custom_zatca_status': 'Intra-company transfer',
                    'custom_zatca_full_response': 'Intra-company transfer',
                }, update_modified=False)
                doc.custom_zatca_status = 'Intra-company transfer'
                doc.custom_zatca_full_response = 'Intra-company transfer'
                return

        
        is_gpos_installed = "gpos" in frappe.get_installed_apps()
        field_exists = frappe.get_meta("Sales Invoice").has_field("custom_offline_invoice_number")

        # If GPOS is installed and field exists, check its value
        if is_gpos_installed and field_exists:
            offline_invoice_number = sales_invoice_doc.get("custom_offline_invoice_number")
            
            # If the field has data and Phase-1 is enabled, skip QR creation
            if (
                offline_invoice_number
                and is_zatca_invoice_enabled(company_doc)
                and resolve_zatca_phase(company_doc) == PHASE_1_VALUE
            ):
                return
            
    # If offline invoice number is blank ? only create QR when Phase-1
            if resolve_zatca_phase(company_doc) == PHASE_1_VALUE:
                create_qr_code(sales_invoice_doc, method=_method)
                return
            if resolve_zatca_phase(company_doc) == PHASE_2_VALUE:
        
                pass 
            

        # Separate check for ZATCA Phase-1 condition (when GPOS is not applicable)
        if (
            is_zatca_invoice_enabled(company_doc)
            and resolve_zatca_phase(company_doc) == PHASE_1_VALUE
        ):
            create_qr_code(sales_invoice_doc, method=_method)
            return

        # if (
        #     company_doc.custom_zatca_invoice_enabled == 1
        #     and company_doc.custom_phase_1_or_2 == "Phase-1"
        # ):
        #     # frappe.msgprint(
        #     #     "Zatca Invoice is not enabled or Phase is not Phase-1. Submitting the document."
        #     # )
        #     create_qr_code(sales_invoice_doc, method=_method)
        #     return

        if (
            sales_invoice_doc.taxes
            and sales_invoice_doc.taxes[0].included_in_print_rate == 1
        ):
            if (any(item.item_tax_template for item in sales_invoice_doc.items)
                    and not verified_declared_templates(sales_invoice_doc, runtime=frappe, translate=_, sales=True)):
                frappe.throw(
                    "As per ZATCA regulations, Item Tax Template cannot be used when taxes are included"
                    " in the print rate. Please remove Item Tax Templates."
                )
        any_item_has_tax_template = False
        for item in sales_invoice_doc.items:
            if item.item_tax_template:
                any_item_has_tax_template = True
                break
        if any_item_has_tax_template:
            for item in sales_invoice_doc.items:
                if not item.item_tax_template:
                    frappe.throw(
                        _(
                            "As per ZATCA regulations, If any one item has an Item Tax Template,"
                            " all items must have an Item Tax Template."
                        )
                    )
        tax_categories = set()
        for item in sales_invoice_doc.items:
            if item.item_tax_template:
                item_tax_template = read_issuing_doc(frappe,
                    "Item Tax Template", item.item_tax_template
                )
                zatca_tax_category = item_tax_template.custom_zatca_tax_category
                tax_categories.add(zatca_tax_category)
                for tax in item_vat_rows(item_tax_template, runtime=frappe, translate=_):
                    tax_rate = float(tax.tax_rate)

                    if f"{tax_rate:.2f}" not in [
                        "5.00",
                        "15.00",
                    ] and zatca_tax_category not in [
                        "Zero Rated",
                        "Exempted",
                        "Services outside scope of tax / Not subject to VAT",
                    ]:
                        frappe.throw(
                            _(
                                "As per ZATCA regulations, ZATCA tax category should be "
                                "'Zero Rated', 'Exempted', or 'Services outside scope of tax / Not subject to VAT' "
                                "for items with tax rate not equal to 5.00 or 15.00."
                            )
                        )

                    if (
                        f"{tax_rate:.2f}" == "15.00"
                        and zatca_tax_category != "Standard"
                    ):
                        frappe.throw(
                            _(
                                "Check the ZATCA category code and enable it as Standard."
                            )
                        )

        base_discount_amount = sales_invoice_doc.get("base_discount_amount", 0.0)
        if (
            sales_invoice_doc.custom_zatca_nominal_invoice == 1
            and sales_invoice_doc.get("base_discount_amount", 0.0) < 0
        ):
            frappe.throw(
                _(
                    "As per ZATCA regulation, only the document level discount is possible for ZATCA nominal invoices."
                    " Please ensure the discount is applied correctly."
                )
            )
        if not company_doc.tax_id:
            frappe.throw(_("As per ZATCA regulations, Company Tax ID is mandatory"))
        if company_doc.tax_id:
            if not (company_doc.tax_id.isdigit() and len(company_doc.tax_id) == 15):
                frappe.throw(
                    _(
                        "As per ZATCA regulations, Company Tax ID must be a 15-digit number"
                    )
                )
            elif not (
                company_doc.tax_id.startswith("3") and company_doc.tax_id.endswith("3")
            ):
                frappe.throw(
                    _(
                        "As per ZATCA regulations, Company Tax ID must start with 3 and end with 3"
                    )
                )
        address = get_address(sales_invoice_doc, company_doc)
        if not address.address_line1:
            frappe.throw(
                _(
                    "As per ZATCA regulations, Address Line 1 is required in the company address."
                )
            )

        if not address.address_line2:
            frappe.throw(
                _(
                    "As per ZATCA regulations, Address Line 2 is required in the company address."
                )
            )

        if (
            not address.custom_building_number
            or not address.custom_building_number.isdigit()
            or len(address.custom_building_number) != 4
        ):
            frappe.throw(
                _(
                    "As per ZATCA regulations, Building Number must be exactly 4 digitsin company address."
                )
            )

        if (
            not address.pincode
            or not address.pincode.isdigit()
            or len(address.pincode) != 5
        ):
            frappe.throw(
                _(
                    "As per ZATCA regulations, Pincode must be exactly 5 digits in company address."
                )
            )

        customer_doc = read_issuing_doc(frappe, "Customer", sales_invoice_doc.customer)
        if get_alias_value("customer_b2c", customer_doc, 0) == 0:
            if not get_alias_value("customer_buyer_id", customer_doc, ""):
                frappe.throw(
                    "As per ZATCA regulations- For B2B Customers, customer CR number has to be provided"
                )
        if get_alias_value("customer_b2c", customer_doc, 0) != 1:
            address, _source = resolve_customer_address(sales_invoice_doc, customer_doc)

            if not address:
                frappe.throw(
                    _(
                        "As per ZATCA regulations, Customer address is mandatory for non-B2C customers."
                    )
                )

            # ZATCA-required field validation
            if not address.address_line1:
                frappe.throw(
                    _(
                        "As per ZATCA regulations, Address Line 1 is required in customer address."
                    )
                )
            if not address.address_line2:
                frappe.throw(
                    _(
                        "As per ZATCA regulations, Address Line 2 is required in customer address."
                    )
                )
            if address and is_saudi_country(address.country):
                if (
                    not address.custom_building_number
                    or not address.custom_building_number.isdigit()
                    or len(address.custom_building_number) != 4
                ):
                    frappe.throw(
                        _(
                            "As per ZATCA regulations, Building Number must be exactly 4 digits in customer address."
                        )
                    )
                if (
                    not address.pincode
                    or not address.pincode.isdigit()
                    or len(address.pincode) != 5
                ):
                    frappe.throw(
                        _(
                            "As per ZATCA regulations, Pincode must be exactly 5 digits in customer address."
                        )
                    )
            if address and is_saudi_country(address.country) and not get_alias_value("customer_buyer_id", customer_doc, ""):
            # if address and is_saudi_country(address.country):
                if not customer_doc.tax_id:
                    frappe.throw(
                        _(
                            "As per ZATCA regulations, Tax ID is required for customers in Saudi Arabia."
                        )
                    )
                elif (
                    not customer_doc.tax_id.isdigit() or len(customer_doc.tax_id) != 15
                ):
                    frappe.throw(
                        _(
                            "As per ZATCA regulations, Customer Tax ID must be exactly 15 digits."
                        )
                    )
                elif not (
                    customer_doc.tax_id.startswith("3")
                    and customer_doc.tax_id.endswith("3")
                ):
                    frappe.throw(
                        _(
                            "As per ZATCA regulations, Customer Tax ID must start with 3 and end with 3."
                        )
                    )
        if not get_alias_value("customer_buyer_id_type", customer_doc, "") and get_alias_value("customer_buyer_id", customer_doc, ""):
            frappe.throw(_("Buyer ID must be blank if Buyer ID Type is not set."))
        if "claudion4saudi" in frappe.get_installed_apps():
            if (
                hasattr(sales_invoice_doc, "custom_advances_copy")
                and sales_invoice_doc.custom_advances_copy
            ):
                if (
                    sales_invoice_doc.custom_advances_copy[0].reference_name
                    and get_alias_value("customer_b2c", customer_doc, 0) == 1
                ):
                    frappe.throw(
                        _(
                            "As per ZATCA regulations, Advance allocation is supported for non B2C customers. Please change the Customer type to B2B."
                        )
                    )

        if (
            sales_invoice_doc.custom_zatca_nominal_invoice == 1
            and sales_invoice_doc.get("additional_discount_percentage", 0.0) != 100
        ):
            frappe.throw(
                _(
                    "As per ZATCA regulations,Only a 100% discount is allowed for ZATCA nominal invoices."
                    " Please ensure the additional discount percentage is set to 100."
                )
            )
        if (
            sales_invoice_doc.custom_zatca_nominal_invoice == 1
            and sales_invoice_doc.get("custom_submit_line_item_discount_to_zatca")
        ):
            frappe.throw(
                _(
                    "As per ZATCA regulations, For nominal invoices, please disable line item discounts"
                    " by unchecking 'Submit Line Item Discount to ZATCA'."
                )
            )
        if (
            len(tax_categories) > 1
            and base_discount_amount > 0
            and (
                sales_invoice_doc.custom_zatca_nominal_invoice == 1
                or not _has_erp_distributed_discount(sales_invoice_doc)
            )
        ):
            frappe.throw(
                _(
                    "As per ZATCA regulations, ZATCA does not respond for multiple items with multiple tax categories "
                    "and a document-level discount. Please ensure all items have the same tax category."
                )
            )
        if (
            base_discount_amount > 0
            and sales_invoice_doc.apply_discount_on != "Net Total"
            and not _use_line_net_amounts_discount_model(sales_invoice_doc)
        ):
            frappe.throw(
                _(
                    "As per ZATCA regulations,You cannot apply a discount on the Grand Total as the tax is already calculated. "
                    "Please apply your discount on the Net Total."
                )
            )
        if not frappe.db.exists("Sales Invoice", invoice_number):
            frappe.throw(
                _(
                    f"Please save and submit the invoice before sending to ZATCA: {invoice_number}"
                )
            )
        if base_discount_amount < 0 and not sales_invoice_doc.is_return:
            frappe.throw(
                _(
                    "Additional discount cannot be negative. Please enter a positive value."
                )
            )
        if sales_invoice_doc.docstatus in [0, 2]:
            frappe.throw(
                _(
                    f"Please submit the invoice before sending to ZATCA: {invoice_number}"
                )
            )
        if sales_invoice_doc.custom_zatca_status in ["REPORTED", "CLEARED"]:
            frappe.throw(
                _("This invoice has already been submitted to Zakat and Tax Authority.")
            )
        company_name = sales_invoice_doc.company
        settings = read_issuing_doc(frappe, "Company", company_name)
        # if settings.custom_phase_1_or_2 == "Phase-2":
        is_gpos_installed = "gpos" in frappe.get_installed_apps()
        field_exists = frappe.get_meta("Sales Invoice").has_field("custom_unique_id")
        if is_gpos_installed:
            if sales_invoice_doc.custom_xml and not sales_invoice_doc.custom_qr_code:
                frappe.throw(
                    _(
                        "Please provide the 'qr_code' field data when have'xml' for invoice: "
                        + str(invoice_number)
                    )
                )
        if resolve_zatca_phase(settings) == PHASE_2_VALUE:

            if field_exists and sales_invoice_doc.custom_unique_id:
                if (
                    get_b2c_submission_method(settings) == "Background"
                    and get_alias_value("customer_b2c", customer_doc, 0) == 1
                    and not bypass_background_check
                ):
                    from .deferred_submission import maybe_defer_native_invoice_submission
                    maybe_defer_native_invoice_submission(
                        'Sales Invoice',invoice_number,runtime=frappe,translate=_)
                    return
                if is_gpos_installed and sales_invoice_doc.custom_xml:
                    # Set the custom XML field
                    custom_xml_field = sales_invoice_doc.custom_xml
                    submit_sales_invoice_withxmlqr(
                        sales_invoice_doc, custom_xml_field, invoice_number
                    )
                else:
                    zatca_call_withoutxml(
                        invoice_number,
                        "0",
                        any_item_has_tax_template,
                        company_abbr,
                        source_doc,
                    )
            else:
                if is_qr_and_xml_attached(sales_invoice_doc):
                    custom_xml_field = frappe.db.get_value(
                        "File",
                        {
                            "attached_to_doctype": sales_invoice_doc.doctype,
                            "attached_to_name": sales_invoice_doc.name,
                            "file_name": ["like", REPORTED_XML],
                        },
                        "file_url",
                    )
                    submit_sales_invoice_simplifeid(
                        sales_invoice_doc, custom_xml_field, invoice_number
                    )
                elif (
                    get_b2c_submission_method(settings) == "Background"
                    and not bypass_background_check and get_alias_value("customer_b2c", customer_doc, 0) == 1
                ):
                    zatca_call_scheduler_background(
                        invoice_number,
                        "0",
                        any_item_has_tax_template,
                        company_abbr,
                        source_doc,
                    )
                else:

                    zatca_call(
                        invoice_number,
                        "0",
                        any_item_has_tax_template,
                        company_abbr,
                        source_doc,
                    )

        else:
            create_qr_code(sales_invoice_doc, method=None)
        doc.reload()
    except (DeclaredVatError, ExistingXmlSubmissionError):
        raise
    except (ValueError, TypeError, KeyError, frappe.ValidationError) as e:
        frappe.throw(_(f"Error in background call on submit: {str(e)}"))





@frappe.whitelist(allow_guest=False)
def run_single_compliance_summary(company_name: str, invoice_number: str):
    """Present one saved Company-selected check without nested message dialogs.

Require normal source READ access before preparing a sample. Keep the existing
single-button numeric fallback, never accept a client-supplied credential or
validation selector, and do not mutate the saved Company or invoice settings.
The legacy API remains available unchanged for existing non-UI callers.
"""
    company_doc = read_issuing_doc(frappe, "Company", company_name)
    company_doc.check_permission("read")
    invoice_doc = read_issuing_doc(frappe, "Sales Invoice", invoice_number)
    invoice_doc.check_permission("read")
    code = resolve_compliance_type(company_doc.custom_validation_type, fallback="1")
    selected_type = next(label for label, value in COMPLIANCE_TYPES.items() if value == code)
    def submit(validation_type):
        return zatca_call_compliance(invoice_number=invoice_number, company_name=company_doc.name, company_abbr=company_doc.abbr, source_doc=json.dumps({'doctype': company_doc.doctype, 'name': company_doc.name}), validation_type=validation_type, compliance_type='1')

    results = collect_issuing_compliance(
        frappe, (selected_type,), submit, company_abbr=company_doc.abbr,
        source_doc=company_doc, translate=_,
    )
    return {"results": results, "single_check": True}


@frappe.whitelist()
def run_all_compliance_summary(company_name: str, invoice_number: str):
    """Return one English summary, without child popups or Company mutations."""
    company_doc = read_issuing_doc(frappe, "Company", company_name)
    def submit(validation_type):
        return zatca_call_compliance(invoice_number=invoice_number, company_abbr=company_doc.abbr, source_doc=json.dumps({'doctype': company_doc.doctype, 'name': company_doc.name}), validation_type=validation_type)

    results = collect_issuing_compliance(
        frappe, COMPLIANCE_TYPES, submit, company_abbr=company_doc.abbr,
        source_doc=company_doc, translate=_,
    )
    return {"results": results}


_ONBOARDING_UBL = {
    "ubl": "urn:oasis:names:specification:ubl:schema:xsd:Invoice-2",
    "cac": "urn:oasis:names:specification:ubl:schema:xsd:CommonAggregateComponents-2",
    "cbc": "urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2",
}


def _onboarding_qname(prefix: str, name: str) -> str:
    return "{%s}%s" % (_ONBOARDING_UBL[prefix], name)


def _onboarding_element(parent, prefix: str, local_name: str, text=None, **attrs):
    element = etree.SubElement(parent, _onboarding_qname(prefix, local_name), **attrs)
    if text is not None:
        element.text = str(text)
    return element


def _onboarding_address(company_name):
    """Return the first address linked to the company for the synthetic XML."""
    address_names = frappe.get_all(
        "Dynamic Link",
        filters={
            "link_doctype": "Company",
            "link_name": company_name,
            "parenttype": "Address",
        },
        pluck="parent",
        limit=1,
    )
    if not address_names:
        frappe.throw(
            _(
                "A company address is required before running the automatic ZATCA onboarding test."
            )
        )
    return read_issuing_cached_doc(frappe, "Address", address_names[0])


def _onboarding_party_address(parent, address):
    postal = _onboarding_element(parent, "cac", "PostalAddress")
    _onboarding_element(postal, "cbc", "StreetName", address.address_line1 or "Company address")
    _onboarding_element(postal, "cbc", "BuildingNumber", address.custom_building_number or "0000")
    _onboarding_element(postal, "cbc", "PlotIdentification", address.address_line1 or "Company address")
    _onboarding_element(postal, "cbc", "CitySubdivisionName", address.address_line2 or address.city or "Riyadh")
    _onboarding_element(postal, "cbc", "CityName", address.city or "Riyadh")
    _onboarding_element(postal, "cbc", "PostalZone", address.pincode or "00000")
    if address.state:
        _onboarding_element(postal, "cbc", "CountrySubentity", address.state)
    country = _onboarding_element(postal, "cac", "Country")
    _onboarding_element(country, "cbc", "IdentificationCode", "SA")


def _onboarding_party_tax_scheme(parent, vat_number=None):
    tax_scheme = _onboarding_element(parent, "cac", "PartyTaxScheme")
    if vat_number:
        _onboarding_element(tax_scheme, "cbc", "CompanyID", vat_number)
    scheme = _onboarding_element(tax_scheme, "cac", "TaxScheme")
    _onboarding_element(scheme, "cbc", "ID", "VAT")


def _build_onboarding_invoice_xml(company_doc, validation_type, *, issue_instant=None, address=None):
    """Build one signed-input UBL document without creating ERPNext documents."""
    if isinstance(company_doc, (dict, str)):
        company_doc = read_issuing_doc(frappe, "Company", company_doc.get("name") if isinstance(company_doc, dict) else company_doc)
    spec = compliance_document_type(resolve_compliance_type(validation_type))
    type_name, document_code = spec.type_name, spec.document_code
    simplified, is_note = spec.simplified, spec.is_note
    address = _onboarding_address(company_doc.name) if address is None else address
    # Explicit aware UTC: never let QR interpret a naive UTC clock as site time.
    # The optional instant is an internal deterministic preview/test input only.
    now = datetime.now(timezone.utc) if issue_instant is None else issue_instant
    issued = issue_timestamp_from_datetime(now)
    now = issued.utc_instant
    document_uuid = str(uuid.uuid4())
    document_id = "ZATCA-ONBOARDING-%s" % uuid.uuid4().hex[:12].upper()
    supplier_name = (
        company_doc.get("custom_company_name_in_arabic")
        or company_doc.get("company_name")
        or company_doc.name
    )
    supplier_vat = str(company_doc.get("tax_id") or "").strip()
    if not supplier_vat:
        frappe.throw(_("Company Tax ID is required for the automatic ZATCA onboarding test."))

    root = etree.fromstring(XML_ET.tostring(xml_tags(), encoding="utf-8"))
    _onboarding_element(root, "cbc", "ProfileID", "reporting:1.0")
    _onboarding_element(root, "cbc", "ID", document_id)
    _onboarding_element(root, "cbc", "UUID", document_uuid)
    _onboarding_element(root, "cbc", "IssueDate", issued.xml_date)
    _onboarding_element(root, "cbc", "IssueTime", issued.xml_time)
    _onboarding_element(root, "cbc", "InvoiceTypeCode", document_code, name=type_name)
    _onboarding_element(root, "cbc", "DocumentCurrencyCode", "SAR")
    # TaxCurrencyCode is unnecessary when invoice and tax currency are both SAR.
    # Including it requires a separate tax total under EN 16931.
    if is_note:
        billing = _onboarding_element(root, "cac", "BillingReference")
        reference = _onboarding_element(billing, "cac", "InvoiceDocumentReference")
        _onboarding_element(reference, "cbc", "ID", "ZATCA-ONBOARDING-BASE")

    icv = _onboarding_element(root, "cac", "AdditionalDocumentReference")
    _onboarding_element(icv, "cbc", "ID", "ICV")
    _onboarding_element(icv, "cbc", "UUID", str(int(now.timestamp())))

    pih = str(company_doc.get("custom_pih") or "").strip()
    if not pih:
        # A disposable sample may use the published initial value; never write
        # it back to Company or treat a blank live PIH as a new registration.
        pih = INITIAL_PREVIOUS_HASH
    pih_ref = _onboarding_element(root, "cac", "AdditionalDocumentReference")
    _onboarding_element(pih_ref, "cbc", "ID", "PIH")
    attachment = _onboarding_element(pih_ref, "cac", "Attachment")
    _onboarding_element(
        attachment,
        "cbc",
        "EmbeddedDocumentBinaryObject",
        pih,
        mimeCode="text/plain",
    )

    qr_ref = _onboarding_element(root, "cac", "AdditionalDocumentReference")
    _onboarding_element(qr_ref, "cbc", "ID", "QR")
    qr_attachment = _onboarding_element(qr_ref, "cac", "Attachment")
    _onboarding_element(
        qr_attachment,
        "cbc",
        "EmbeddedDocumentBinaryObject",
        "AA==",
        mimeCode="text/plain",
    )

    signature = _onboarding_element(root, "cac", "Signature")
    _onboarding_element(signature, "cbc", "ID", "urn:oasis:names:specification:ubl:signature:Invoice")
    _onboarding_element(signature, "cbc", "SignatureMethod", "urn:oasis:names:specification:ubl:dsig:enveloped:xades")

    supplier_party = _onboarding_element(root, "cac", "AccountingSupplierParty")
    supplier = _onboarding_element(supplier_party, "cac", "Party")
    _onboarding_party_address(supplier, address)
    _onboarding_party_tax_scheme(supplier, supplier_vat)
    legal = _onboarding_element(supplier, "cac", "PartyLegalEntity")
    _onboarding_element(legal, "cbc", "RegistrationName", supplier_name)

    customer_party = _onboarding_element(root, "cac", "AccountingCustomerParty")
    customer = _onboarding_element(customer_party, "cac", "Party")
    if not simplified:
        _onboarding_party_address(customer, address)
    _onboarding_party_tax_scheme(
        customer,
        None if simplified else "300000000000003",
    )
    buyer_legal = _onboarding_element(customer, "cac", "PartyLegalEntity")
    _onboarding_element(buyer_legal, "cbc", "RegistrationName", "ZATCA Onboarding Test Customer")

    delivery = _onboarding_element(root, "cac", "Delivery")
    _onboarding_element(delivery, "cbc", "ActualDeliveryDate", now.strftime("%Y-%m-%d"))
    payment = _onboarding_element(root, "cac", "PaymentMeans")
    _onboarding_element(payment, "cbc", "PaymentMeansCode", "30")
    if is_note:
        _onboarding_element(
            payment,
            "cbc",
            "InstructionNote",
            "Automatic ZATCA onboarding compliance test",
        )

    tax_total = _onboarding_element(root, "cac", "TaxTotal")
    _onboarding_element(tax_total, "cbc", "TaxAmount", "15.00", currencyID="SAR")
    subtotal = _onboarding_element(tax_total, "cac", "TaxSubtotal")
    _onboarding_element(subtotal, "cbc", "TaxableAmount", "100.00", currencyID="SAR")
    _onboarding_element(subtotal, "cbc", "TaxAmount", "15.00", currencyID="SAR")
    category = _onboarding_element(subtotal, "cac", "TaxCategory")
    _onboarding_element(category, "cbc", "ID", "S")
    _onboarding_element(category, "cbc", "Percent", "15.00")
    tax_scheme = _onboarding_element(category, "cac", "TaxScheme")
    _onboarding_element(tax_scheme, "cbc", "ID", "VAT")

    totals = _onboarding_element(root, "cac", "LegalMonetaryTotal")
    _onboarding_element(totals, "cbc", "LineExtensionAmount", "100.00", currencyID="SAR")
    _onboarding_element(totals, "cbc", "TaxExclusiveAmount", "100.00", currencyID="SAR")
    _onboarding_element(totals, "cbc", "TaxInclusiveAmount", "115.00", currencyID="SAR")
    _onboarding_element(totals, "cbc", "PayableAmount", "115.00", currencyID="SAR")

    line = _onboarding_element(root, "cac", "InvoiceLine")
    _onboarding_element(line, "cbc", "ID", "1")
    _onboarding_element(line, "cbc", "InvoicedQuantity", "1.00", unitCode="PCE")
    _onboarding_element(line, "cbc", "LineExtensionAmount", "100.00", currencyID="SAR")
    line_tax_total = _onboarding_element(line, "cac", "TaxTotal")
    _onboarding_element(line_tax_total, "cbc", "TaxAmount", "15.00", currencyID="SAR")
    _onboarding_element(line_tax_total, "cbc", "RoundingAmount", "115.00", currencyID="SAR")
    item = _onboarding_element(line, "cac", "Item")
    _onboarding_element(item, "cbc", "Name", "ZATCA automatic onboarding test item")
    item_tax = _onboarding_element(item, "cac", "ClassifiedTaxCategory")
    _onboarding_element(item_tax, "cbc", "ID", "S")
    _onboarding_element(item_tax, "cbc", "Percent", "15.00")
    item_scheme = _onboarding_element(item_tax, "cac", "TaxScheme")
    _onboarding_element(item_scheme, "cbc", "ID", "VAT")
    price = _onboarding_element(line, "cac", "Price")
    _onboarding_element(price, "cbc", "PriceAmount", "100.00", currencyID="SAR")
    _onboarding_element(price, "cbc", "BaseQuantity", "1")

    return document_uuid, etree.tostring(root, encoding="utf-8", xml_declaration=True).decode()


def _onboarding_invoice_hash(xml_string):
    """Hash the exact final XML after applying ZATCA's invoice exclusions."""
    return getinvoicehash(canonicalize_xml(removetags(xml_string)))


def _onboarding_signed_properties_hash(
    modified_xml_string,
    signing_time,
    issuer_name,
    serial_number,
    encoded_certificate_hash,
):
    """Return DigestValue for the actual SignedProperties XML in the document."""
    root = etree.fromstring(modified_xml_string.encode("utf-8"))
    namespaces = {
        "ext": "urn:oasis:names:specification:ubl:schema:xsd:CommonExtensionComponents-2",
        "sig": "urn:oasis:names:specification:ubl:schema:xsd:CommonSignatureComponents-2",
        "sac": "urn:oasis:names:specification:ubl:schema:xsd:SignatureAggregateComponents-2",
        "ds": "http://www.w3.org/2000/09/xmldsig#",
        "xades": "http://uri.etsi.org/01903/v1.3.2#",
    }
    path = (
        "ext:UBLExtensions/ext:UBLExtension/ext:ExtensionContent/"
        "sig:UBLDocumentSignatures/sac:SignatureInformation/ds:Signature/"
        "ds:Object/xades:QualifyingProperties/xades:SignedProperties"
    )
    signed_properties = root.find(path, namespaces)
    if signed_properties is None:
        frappe.throw(_("SignedProperties was not found in the onboarding XML."))
    return generate_signed_properties_hash(
        signing_time,
        issuer_name,
        serial_number,
        encoded_certificate_hash,
    )


def _sign_onboarding_xml(file_content, company_doc, *, tools=None):
    """Share automatic-test hash stabilization, signing, QR and formatting.

    Explicit tools may bind separately retained pending material. The caller
    owns source/credential access and lifecycle; this function performs no file,
    database or authority operation.
    """
    if tools is None:
        tools = SigningTools.from_namespace(globals())
    source_doc = company_doc
    hash1, encoded_hash = _onboarding_invoice_hash(file_content)
    encoded_signature = tools.digital_signature(hash1, company_doc.abbr, source_doc)
    issuer_name, serial_number = tools.extract_certificate_details(company_doc.abbr, source_doc)
    encoded_certificate_hash = tools.certificate_hash(company_doc.abbr, source_doc)
    modified_xml_string, namespaces, signing_time = tools.signxml_modify(
        company_doc.abbr, file_content, source_doc
    )
    signed_properties_base64 = _onboarding_signed_properties_hash(
        modified_xml_string,
        signing_time,
        issuer_name,
        serial_number,
        encoded_certificate_hash,
    )
    final_xml_string = tools.populate_the_ubl_extensions_output(
        modified_xml_string,
        encoded_signature,
        namespaces,
        signed_properties_base64,
        encoded_hash,
        company_doc.abbr,
        source_doc,
    )

    # The hash must be calculated from the same final XML that is submitted.
    # Namespace declarations can change when the signature extension is
    # populated, so recalculate once and regenerate the invoice signature if
    # needed before creating the QR payload.
    final_hash1, final_encoded_hash = _onboarding_invoice_hash(final_xml_string)
    if final_encoded_hash != encoded_hash:
        encoded_hash = final_encoded_hash
        encoded_signature = tools.digital_signature(final_hash1, company_doc.abbr, source_doc)
        final_xml_string = tools.populate_the_ubl_extensions_output(
            modified_xml_string,
            encoded_signature,
            namespaces,
            signed_properties_base64,
            encoded_hash,
            company_doc.abbr,
            source_doc,
        )
        verified_hash1, verified_encoded_hash = _onboarding_invoice_hash(final_xml_string)
        if verified_encoded_hash != encoded_hash:
            frappe.throw(_("Unable to stabilize the ZATCA invoice hash for the onboarding document."))
    tlv_data = tools.generate_tlv_xml(final_xml_string, company_doc.abbr, source_doc)
    qr_payload = encode_qr_payload(tlv_data, tools.get_tlv_for_value)
    final_xml_string = tools.update_qr_toxml(final_xml_string, qr_payload, company_doc.abbr)
    # Keep the onboarding output identical to the formatting used by the
    # production submission path; SignedProperties hashing includes it.
    final_xml_string = format_zatca_signed_xml(final_xml_string)
    return SignedInvoiceXml(encoded_hash, qr_payload, final_xml_string)


def _prepare_signed_onboarding_document(company_doc, validation_type):
    with issuing_attempt(company_doc.abbr, company_doc, purpose='compliance',
                         runtime=frappe, translate=_) as issuing_context:
        uuid1, file_content = _build_onboarding_invoice_xml(company_doc, validation_type)
        signed = _sign_onboarding_xml(file_content, company_doc)
        issuing_context.confirm_current()
        return uuid1, signed.encoded_hash, signed.xml


def _submit_onboarding_document(company_doc, validation_type):
    with issuing_attempt(company_doc.abbr, company_doc, purpose='compliance',
                         runtime=frappe, translate=_) as issuing_context:
        uuid1, encoded_hash, final_xml_string = _prepare_signed_onboarding_document(
            company_doc, validation_type
        )
        issuing_context.confirm_current()
        with temporary_compliance_xml(final_xml_string) as temporary_file:
            issuing_context.seal_xml(temporary_file, final_xml_string, identity=(uuid1, encoded_hash))
            return compliance_api_call(
                # Synthetic onboarding documents have no POS or Multiple Setting
                # context; always authenticate with this Company's Compliance CSID.
                uuid1, encoded_hash, temporary_file, company_doc.abbr, None
            )


@frappe.whitelist()
def validate_automatic_zatca_onboarding_documents(company_name: str):
    """Validate all synthetic onboarding documents locally without calling ZATCA."""
    validation_types = COMPLIANCE_TYPES
    company_doc = read_issuing_doc(frappe, "Company", company_name)
    results = []
    for validation_type in validation_types:
        try:
            uuid1, encoded_hash, final_xml_string = _prepare_signed_onboarding_document(
                company_doc, validation_type
            )
            results.append(
                {
                    "type": validation_type,
                    "status": "READY",
                    "message": _(
                        "Local XML, signature, and QR preparation completed. No request was sent to ZATCA."
                    ),
                    "uuid": uuid1,
                    "hash_length": len(encoded_hash),
                    "xml_length": len(final_xml_string),
                }
            )
        except Exception as error:
            results.append(
                {
                    "type": validation_type,
                    "status": "FAIL",
                    "message": str(error),
                }
            )
    return {
        "results": results,
        "ready": sum(result["status"] == "READY" for result in results),
        "failed": sum(result["status"] == "FAIL" for result in results),
        "sent_to_zatca": False,
    }


@frappe.whitelist()
def run_automatic_zatca_onboarding_checks(company_name: str):
    """Run all six ZATCA compliance checks using temporary synthetic documents."""
    validation_types = COMPLIANCE_TYPES
    company_doc = read_issuing_doc(frappe, "Company", company_name)
    def submit(validation_type):
        return _submit_onboarding_document(company_doc, validation_type)

    results = collect_issuing_compliance(
        frappe, validation_types, submit, company_abbr=company_doc.abbr,
        source_doc=company_doc, translate=_,
    )

    passed = sum(result["status"] == "PASS" for result in results)
    return {
        "results": results,
        "passed": passed,
        "failed": len(results) - passed,
        "all_passed": passed == len(results),
        "alternative_to_invoice_compliance": True,
    }


@frappe.whitelist()
def resubmit_invoices(invoice_numbers, bypass_background_check=False):
    """Process saved invoices or authorized B2C drafts as an explicit manual action.

    Submitted native invoices use owned custody. Drafts retain manual intent
    through the ordinary ERP submit hook and its committed native handoff.
    """
    if isinstance(invoice_numbers, str):
        invoice_numbers = frappe.parse_json(invoice_numbers)

    results = {}
    for invoice_number in invoice_numbers:
        try:
            # Fetch the Sales Invoice document
            sales_invoice_doc = read_issuing_doc(frappe, "Sales Invoice", invoice_number)
            company_doc = read_issuing_doc(frappe, "Company", sales_invoice_doc.company)
            customer_doc = read_issuing_doc(frappe, "Customer", sales_invoice_doc.customer)
            if (
                sales_invoice_doc.docstatus == 1
            ):  # Check if the invoice is already submitted
                from .collection_intent import register_native_collection
                native=register_native_collection(sales_invoice_doc,runtime=frappe,translate=_,intent='manual')
                if native is not None:
                    results[invoice_number]=native
                    continue
                # Call the zatca_background_on_submit function
                zatca_background_on_submit(
                    sales_invoice_doc, bypass_background_check=True
                )

            # elif company_doc.custom_submit_or_not == 1:
            elif (
                sales_invoice_doc.docstatus == 0
                and company_doc.custom_submit_or_not == 1
                and get_alias_value("customer_b2c", customer_doc, 0) == 1
            ):
                from .draft_submission import submit_draft
                submit_draft(sales_invoice_doc,runtime=frappe,translate=_,operation='manual')

        except (DeclaredVatError, ExistingXmlSubmissionError):
            raise
        except (ValueError, TypeError, KeyError, frappe.ValidationError) as e:
            frappe.throw(_(f"Error in background call: {str(e)}"))
            # Log errors and add to the results

    return results
