"""ZATCA E-Invoicing Integration for ERPNext
This module facilitates the generation, validation, and submission of
 ZATCA-compliant e-invoices for companies
using ERPNext. It supports compliance with the ZATCA requirements for Phase 2,
including the creation of UBL XML
invoices, signing, and submission to ZATCA servers for clearance and reporting."""

from .issuing_reads import read_issuing_doc
from .deferred_submission import invoice_submit_hook, maybe_defer_invoice_submission
from .issuing_attempt import (
    confirm_issuing_transport, issuing_attempt, invoice_issuing_attempt,
)
from .existing_xml_submission import ExistingXmlSubmissionError
from .invoice_payload import read_invoice_payload
from .native_preparation import capture_before_legacy_side_effects
from .invoice_generation_data import prepare_invoice_generation
from .template_vat_source import resolve_invoice_template_mode
import base64
import json
from functools import partial
import requests
from frappe import _
import frappe
from .invoice_type_xml import populate_invoice_type
from zatca_erpgulf.zatca_erpgulf.template_vat_source import (
    item_vat_rows, DeclaredVatError, verified_declared_templates, prepare_component_templates,
)
from zatca_erpgulf.zatca_erpgulf.pos_financial_xml import PosFinancialError
from zatca_erpgulf.zatca_erpgulf.createxml import _has_erp_distributed_discount
from zatca_erpgulf.zatca_erpgulf.pos_financial_composition import populate_pos_financials
# Imported hooks remain available to the compositor through globals().
from zatca_erpgulf.zatca_erpgulf.document_tax_xml import (
    DocumentTaxTools, populate_document_tax,
)
from zatca_erpgulf.zatca_erpgulf.invoice_party_xml import (
    PartyXmlTools, populate_invoice_parties,
)
from zatca_erpgulf.zatca_erpgulf.signed_xml_pipeline import (
    SigningTools, sign_invoice_xml,
)
from zatca_erpgulf.zatca_erpgulf.compliance_dispatch import (
    dispatch_generator_compliance, normalize_generator_compliance_type,
)
from zatca_erpgulf.zatca_erpgulf.zatca_runtime import PHASE_1_VALUE, PHASE_2_VALUE, resolve_zatca_phase, is_zatca_invoice_enabled
from zatca_erpgulf.ksa_compliance.field_compat import get_alias_value
from zatca_erpgulf.zatca_erpgulf.country import is_saudi_country
from zatca_erpgulf.zatca_erpgulf.customer_address import resolve_customer_address
from zatca_erpgulf.zatca_erpgulf.compliance_types import resolve_compliance_type
from zatca_erpgulf.zatca_erpgulf.nonproduction import temporary_compliance_xml
from zatca_erpgulf.zatca_erpgulf.event_log import log_zatca_event
from zatca_erpgulf.zatca_erpgulf.zatca_response import (
    format_zatca_response,
    set_zatca_full_response,
)
from zatca_erpgulf.zatca_erpgulf.posxml import (
    xml_tags,
    salesinvoice_data,
    add_document_level_discount_with_tax_template,
    add_document_level_discount_with_tax,
    invoice_typecode_simplified,
    invoice_typecode_standard,
    get_address,
    doc_reference,
    additional_reference,
    company_data,
    customer_data,
    delivery_and_paymentmeans,
    tax_data,
    invoice_typecode_compliance,
    delivery_and_paymentmeans_for_compliance,
    doc_reference_compliance,
)
from zatca_erpgulf.zatca_erpgulf.pos_final import (
    tax_data_with_template,
    item_data_with_template,
    item_data,
    xml_structuring,
)
from zatca_erpgulf.zatca_erpgulf.create_qr import create_qr_code

from zatca_erpgulf.zatca_erpgulf.sign_invoice import (
    xml_base64_decode,
    get_api_url,
    attach_qr_image,
    success_log,
    error_log,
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
    populate_the_ubl_extensions_output,
    generate_tlv_xml,
    structuring_signedxml,
    format_zatca_signed_xml,
    get_tlv_for_value,
    update_qr_toxml,
    compliance_api_call,
)
from zatca_erpgulf.zatca_erpgulf.pos_submit_with_xml_qr import submit_pos_withxmlqr
from zatca_erpgulf.zatca_erpgulf.pos_submit__without_xml import (
    zatca_call_pos_without_xml,
)

from zatca_erpgulf.zatca_erpgulf.submit_poswithqr_notmultiple import (
    submit_pos_invoice_simplifeid,
)

from zatca_erpgulf.zatca_erpgulf.pos_schedule_background import (
    zatca_call_pos_without_xml_background,
)
from zatca_erpgulf.zatca_erpgulf.submission_context import (
    get_submission_context, record_submission_owner_success,
)
from zatca_erpgulf.zatca_erpgulf.phase2_artifacts import (
    _extract_qr_payload_from_xml,
)
from zatca_erpgulf.zatca_erpgulf.primary_qr_attachment import require_primary_qr_attachment
from zatca_erpgulf.zatca_erpgulf.response_processing import (
    raise_local_response_review, run_received_response_step, received_response_message,
)

ITEM_TAX_TEMPLATE_WARNING = "If any one item has an Item Tax Template,"
" all items must have an Item Tax Template."
CONTENT_TYPE_JSON = "application/json"


def _persist_pos_rejection(invoice_number):
    """Preserve the legacy POS rejection writes inside a received-step guard.

    Both POS APIs use placeholders, unlike Sales; do not silently change that
    policy during local-error isolation. The three existing commits can leave
    partial state and can commit parent work. This is not durable receipt custody
    or rollback protection. Deliberate remote rejection throws stay at the caller.
    """
    invoice_doc = read_issuing_doc(frappe, "POS Invoice", invoice_number)
    for field in ("custom_uuid", "custom_zatca_status", "custom_zatca_full_response"):
        invoice_doc.db_set(field, "Not Submitted", commit=True, update_modified=True)


def reporting_api(
    uuid1, encoded_hash, signed_xmlfile_name, invoice_number, pos_invoice_doc
):
    """Function for reporting api"""
    # Before legacy POS XML creation and any HTTP/error-persistence side effects.
    require_primary_qr_attachment(pos_invoice_doc, expected_doctype="POS Invoice")
    processing_response = local_response_failure = False
    try:
        # Retrieve the company abbreviation based on the company in the sales invoice
        company_abbr = frappe.db.get_value(
            "Company", {"name": pos_invoice_doc.company}, "abbr"
        )

        if not company_abbr:
            frappe.throw(
                _(f"Company with abbreviation {pos_invoice_doc.company} not found.")
            )

        # Retrieve the company document using the abbreviation
        company_doc = read_issuing_doc(frappe, "Company", {"abbr": company_abbr})
        submission = get_submission_context(
            company_abbr, pos_invoice_doc, invoice_number, "invoices/reporting/single",
            expected_doctype="POS Invoice",
        )

        # Prepare the payload without JSON formatting
        submitted_invoice = read_invoice_payload(
            uuid1, encoded_hash, signed_xmlfile_name, read_xml=xml_base64_decode
        )
        capture_before_legacy_side_effects(company_abbr, pos_invoice_doc, runtime=frappe)

        xml_cleared_data = submitted_invoice.xml_text()
        file = read_issuing_doc(frappe,
            {
                "doctype": "File",
                "file_name": "Reported xml file " + pos_invoice_doc.name + ".xml",
                "is_private": 1,
                "attached_to_doctype": pos_invoice_doc.doctype,
                "attached_to_name": pos_invoice_doc.name,
                "content": xml_cleared_data,
            }
        )
        file.is_private = 1
        file.save(ignore_permissions=True)
        pos_invoice_doc.db_set("custom_ksa_einvoicing_xml", file.file_url)
        if file.is_private == 0:
            frappe.db.set_value("File", file.name, "is_private", 1)
            frappe.db.commit()
        # file.reload()
        # frappe.throw(file.is_private)
        payload = submitted_invoice.as_payload()

        headers = {
            "accept": CONTENT_TYPE_JSON,
            "accept-language": "en",
            "Clearance-Status": "0",
            "Accept-Version": "V2",
            "Authorization": submission.authorization.header,
            "Content-Type": CONTENT_TYPE_JSON,
            "Cookie": (
                "TS0106293e=0132a679c0639d13d069bcba831384623a2ca6da47fac8d91bef610c47c7119d"
                "cdd3b817f963ec301682dae864351c67ee3a402866"
            ),
        }
        if company_doc.custom_send_invoice_to_zatca != "Batches":
            try:
                frappe.publish_realtime(
                    "show_gif",
                    {"gif_url": "/assets/zatca_erpgulf/js/loading.gif"},
                    user=frappe.session.user,
                )
                confirm_issuing_transport(company_abbr, pos_invoice_doc, runtime=frappe)
                response = requests.post(
                    url=submission.route.url,
                    headers=headers,
                    json=payload,
                    timeout=300,
                )
                # Local rendering/logging is separate from intentional HTTP
                # rejection handling for both successful and error statuses.
                response_step = partial(
                    run_received_response_step, validation_error_type=frappe.ValidationError
                )
                render_response = partial(response_step, received_response_message, format_zatca_response)
                # Error boundary only, not authority acceptance classification.
                processing_response = response.status_code in (200, 202, 409)
                response_step(frappe.publish_realtime, "hide_gif", user=frappe.session.user)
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
                        f"Status Code: {response.status_code}<br>"
                        f"ZATCA Response: {render_response(response)}"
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
                    
                    status_label = f"Failed (HTTP {response.status_code})"
                    title = f"ZATCA API Failed - {invoice_number}"
                    msg = (
                        f"Status Code: {response.status_code}<br>"
                        f"ZATCA Response: {render_response(response)}"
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
                    response_step(_persist_pos_rejection, invoice_number)
                    frappe.throw(
                        _(
                            (
                                "Error: The request you are sending to ZATCA is in incorrect format. "
                                "Please report to system administrator. "
                                f"Status code: {response.status_code}<br><br> "
                                f"{render_response(response)}"
                            )
                        )
                    )

                if response.status_code in (401, 403, 407, 451):
                    response_step(_persist_pos_rejection, invoice_number)
                    frappe.throw(
                        _(
                            (
                                "Error: ZATCA Authentication failed."
                                "Your access token may be expired or not valid. "
                                "Please contact your system administrator. "
                                f"Status code: {response.status_code}<br><br> "
                                f"{render_response(response)}"
                            )
                        )
                    )
                if response.status_code == 409:
                    msg = "SUCCESS: <br><br>"
                    msg += (
                        f"Status Code: {response.status_code}<br><br> "
                        f"ZATCA Response: {render_response(response)}<br><br>"
                    )

                    # Update PIH
                    record_submission_owner_success(
                        submission, encoded_hash, pos_invoice_doc, msg
                    )

                    invoice_doc = read_issuing_doc(frappe, "POS Invoice", invoice_number)
                    invoice_doc.custom_zatca_full_response = response.text
                    invoice_doc.custom_uuid = uuid1
                    invoice_doc.custom_zatca_status = "REPORTED"
                    invoice_doc.save(ignore_permissions=True)
                    frappe.db.commit()
                    

                    success_log(response.text, uuid1, invoice_number)
                
                if response.status_code not in (200, 202, 409):
                    response_step(_persist_pos_rejection, invoice_number)
                    frappe.throw(
                        _(
                            (
                                "Error: ZATCA server busy or not responding."
                                " Try after sometime or contact your system administrator. "
                                f"Status code: {response.status_code}<br><br> "
                                f"{render_response(response)}"
                            )
                        )
                    )

                if response.status_code in (200, 202):
                    msg = (
                        "SUCCESS: <br><br>"
                        if response.status_code == 200
                        else (
                            "REPORTED WITH WARNINGS: <br><br> "
                            "Please copy the below message and send it to your system administrator "
                            "to fix this warnings before next submission <br><br>"
                        )
                    )
                    msg += (
                        f"Status Code: {response.status_code}<br><br>"
                        f"ZATCA Response: {render_response(response)}<br><br>"
                    )

                    record_submission_owner_success(
                        submission, encoded_hash, pos_invoice_doc, msg
                    )

                    invoice_doc = read_issuing_doc(frappe, "POS Invoice", invoice_number)
                    invoice_doc.db_set(
                        "custom_zatca_full_response",
                        msg,
                        commit=True,
                        update_modified=True,
                    )
                    invoice_doc.db_set(
                        "custom_uuid", uuid1, commit=True, update_modified=True
                    )
                    invoice_doc.db_set(
                        "custom_zatca_status",
                        "REPORTED",
                        commit=True,
                        update_modified=True,
                    )

                    success_log(response.text, uuid1, invoice_number)
                else:
                    error_log()
            except (ValueError, TypeError, KeyError) as e:
                if processing_response:
                    raise
                frappe.throw(_(("Error in reporting API-2 Normal POS invoice" f"error: {str(e)}")))

    except (ValueError, TypeError, KeyError, frappe.ValidationError) as e:
        if processing_response:
            local_response_failure = True
        else:
            invoice_doc = read_issuing_doc(frappe, "POS Invoice", invoice_number)
            invoice_doc.db_set(
                "custom_zatca_full_response",
                f"Error: {str(e)}",
                commit=True,
                update_modified=True,
            )
            frappe.throw(_(("Error in reporting API-1 " f"error: {str(e)}")))
    if local_response_failure:
        raise_local_response_review()


def clearance_api(
    uuid1, encoded_hash, signed_xmlfile_name, invoice_number, pos_invoice_doc
):
    """Function for clearence api"""
    require_primary_qr_attachment(pos_invoice_doc, expected_doctype="POS Invoice")
    processing_response = local_response_failure = False
    try:
        # Retrieve the company name based on the abbreviation in the POS Invoice
        company_abbr = frappe.db.get_value(
            "Company", {"name": pos_invoice_doc.company}, "abbr"
        )
        if not company_abbr:
            frappe.throw(
                _(
                    (
                        "There is a problem with company name in invoice "
                        f"{pos_invoice_doc.company} not found."
                    )
                )
            )

        submission = get_submission_context(
            company_abbr, pos_invoice_doc, invoice_number, "invoices/clearance/single",
            expected_doctype="POS Invoice",
        )
        submitted_invoice = read_invoice_payload(
            uuid1, encoded_hash, signed_xmlfile_name, read_xml=xml_base64_decode
        )
        capture_before_legacy_side_effects(company_abbr, pos_invoice_doc, runtime=frappe)
        payload = submitted_invoice.as_payload()

        headers = {
            "accept": CONTENT_TYPE_JSON,
            "accept-language": "en",
            "Clearance-Status": "1",
            "Accept-Version": "V2",
            "Authorization": submission.authorization.header,
            "Content-Type": CONTENT_TYPE_JSON,
            "Cookie": (
                "TS0106293e=0132a679c03c628e6c49de86c0f6bb76390abb4416868d6368d6d7c05da619c8"
                "326266f5bc262b7c0c65a6863cd3b19081d64eee99"
            ),
        }
        frappe.publish_realtime(
            "show_gif",
            {"gif_url": "/assets/zatca_erpgulf/js/loading.gif"},
            user=frappe.session.user,
        )
        confirm_issuing_transport(company_abbr, pos_invoice_doc, runtime=frappe)
        response = requests.post(
            url=submission.route.url,
            headers=headers,
            json=payload,
            timeout=300,
        )
        # Only local display/log steps use the guard, not the rejection throws.
        response_step = partial(
            run_received_response_step, validation_error_type=frappe.ValidationError
        )
        render_response = partial(response_step, received_response_message, format_zatca_response)
        # POS clearance's legacy 409 rejection remains a separate outcome gate.
        processing_response = response.status_code in (200, 202)
        response_step(frappe.publish_realtime, "hide_gif", user=frappe.session.user)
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
                f"Status Code: {response.status_code}<br>"
                f"ZATCA Response: {render_response(response)}"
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
            
            status_label = f"Failed (HTTP {response.status_code})"
            title = f"ZATCA API Failed - {invoice_number}"
            msg = (
                f"Status Code: {response.status_code}<br>"
                f"ZATCA Response: {render_response(response)}"
            )
            response_step(
                log_zatca_event,
                invoice_number=invoice_number,
                response_text=msg,
                status=status_label,
                uuid=uuid1,
                title=title
            )
        if response.status_code in (400, 405, 406, 409):
            response_step(_persist_pos_rejection, invoice_number)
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
            response_step(_persist_pos_rejection, invoice_number)
            frappe.throw(
                _(
                    (
                        "Error: ZATCA Authentication failed. "
                        f"Status code: {response.status_code}<br><br>"
                        f"{render_response(response)}"
                    )
                )
            )

        if response.status_code not in (200, 202):
            response_step(_persist_pos_rejection, invoice_number)
            frappe.throw(
                _(
                    f"Error: ZATCA server busy or not responding. Status code: {response.status_code}"
                )
            )

        if response.status_code in (200, 202):
            msg = (
                "CLEARED WITH WARNINGS: <br><br>"
                if response.status_code == 202
                else "SUCCESS: <br><br>"
            )
            msg += (
                f"Status Code: {response.status_code}<br><br>"
                f"ZATCA Response: {render_response(response)}<br><br>"
            )

            record_submission_owner_success(
                submission, encoded_hash, pos_invoice_doc, msg
            )

            invoice_doc = read_issuing_doc(frappe, "POS Invoice", invoice_number)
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
                    "file_name": "Cleared xml file " + pos_invoice_doc.name + ".xml",
                    "is_private": 1,  # Ensure this is explicitly set
                    "attached_to_doctype": pos_invoice_doc.doctype,
                    "attached_to_name": pos_invoice_doc.name,
                    "content": xml_cleared,
                }
            )

            file.is_private = 1  # Force private before saving
            file.save(ignore_permissions=True)
            if file.is_private == 0:
                frappe.db.set_value("File", file.name, "is_private", 1)
                frappe.db.commit()

            # Build the local QR from ZATCA's authoritative clearedInvoice
            # without submitting the POS invoice again.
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
            return None

    except (ValueError, TypeError, KeyError, frappe.ValidationError) as e:
        if processing_response:
            local_response_failure = True
        else:
            invoice_doc = read_issuing_doc(frappe, "POS Invoice", invoice_number)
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
            frappe.throw(_(("Error in clearance API " f"error: {str(e)}")))
            return None
    if local_response_failure:
        raise_local_response_review()


@frappe.whitelist(allow_guest=False)
def zatca_call(
    invoice_number,
    compliance_type="0",
    any_item_has_tax_template=False,
    company_abbr=None,
    source_doc=None,
):
    """Function for zatca call"""
    compliance_type = normalize_generator_compliance_type(compliance_type)
    if compliance_type != "0":
        return dispatch_generator_compliance(
            "POS Invoice", invoice_number, compliance_type, company_abbr
        )
    if maybe_defer_invoice_submission('POS Invoice', invoice_number, runtime=frappe, translate=_):
        return
    from .native_provider import maybe_process_native_invoice
    native = maybe_process_native_invoice('POS Invoice', invoice_number, runtime=frappe, translate=_,
        build=lambda locked: zatca_call(locked.name))
    if native is not None:
        return native
    try:

        if not frappe.db.exists("POS Invoice", invoice_number):
            frappe.throw("Invoice Number is NOT Valid: " + str(invoice_number))

        with invoice_issuing_attempt('POS Invoice', invoice_number, runtime=frappe,
                                     translate=_, namespace=globals()) as issuing_context:
            invoice = xml_tags()
            invoice, uuid1, pos_invoice_doc, any_item_has_tax_template = prepare_invoice_generation(
                invoice, invoice_number, namespace=globals(), doctype='POS Invoice',
            )
            # Signing and HTTP must follow the same saved invoice issuer.
            source_doc = pos_invoice_doc
            issuing_context.bind_prepared_invoice(source_doc)
            issuing_context.confirm_current()

            # Get the company abbreviation
            company_abbr = issuing_context.company_abbr

            customer_doc = read_issuing_doc(frappe, "Customer", pos_invoice_doc.customer)

            invoice = populate_invoice_type(
                invoice, pos_invoice_doc, customer_doc,
                namespace=globals(), doctype="POS Invoice",
            )
            invoice = populate_invoice_parties(
                invoice, pos_invoice_doc, invoice_number, company_abbr,
                tools=PartyXmlTools.from_namespace(
                    globals(), doctype="POS Invoice", purpose="invoice",
                ),
            )
            invoice = populate_pos_financials(
                invoice, pos_invoice_doc, namespace=globals(),
                has_template=any_item_has_tax_template,
            )

            file_content = xml_structuring(invoice)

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
                attach_qr_image(qrcodeb64, pos_invoice_doc)
                reporting_api(
                    uuid1,
                    encoded_hash,
                    signed_xmlfile_name,
                    invoice_number,
                    pos_invoice_doc,
                )

            else:
                clearance_api(
                    uuid1,
                    encoded_hash,
                    signed_xmlfile_name,
                    invoice_number,
                    pos_invoice_doc,
                )
                attach_qr_image(qrcodeb64, pos_invoice_doc)

    except PosFinancialError:
        raise
    except DeclaredVatError:
        raise
    except (ValueError, KeyError, TypeError, frappe.ValidationError) as e:
        frappe.log_error(
            title="ZATCA invoice call failed",
            message=f"{frappe.get_traceback()} \n Error: {str(e)}",
        )


@frappe.whitelist(allow_guest=False)
def zatca_call_compliance(
    invoice_number,
    company_abbr,
    compliance_type="0",
    any_item_has_tax_template=False,
    source_doc=None,
    validation_type=None,
):
    """Function for zatca call compliance"""

    try:

        company_name = frappe.db.get_value("Company", {"abbr": company_abbr}, "name")

        if not company_name:
            frappe.throw(f"Company with abbreviation {company_abbr} not found.")

        company_doc = read_issuing_doc(frappe, "Company", company_name)

        try:
            compliance_type = resolve_compliance_type(
                company_doc.custom_validation_type if validation_type is None else validation_type,
                fallback=compliance_type if validation_type is None else "0",
            )
        except ValueError:
            frappe.throw(_("Select a valid ZATCA compliance document type."))
        # Validate the invoice number
        if not frappe.db.exists("POS Invoice", invoice_number):
            frappe.throw("Invoice Number is NOT Valid1: " + str(invoice_number))

        # Fetch and process the sales invoice data
        invoice = xml_tags()
        invoice, uuid1, pos_invoice_doc = salesinvoice_data(
            invoice, invoice_number, purpose="compliance"
        )
        if source_doc is None:
            source_doc = pos_invoice_doc
        if pos_invoice_doc.company != company_doc.name:
            frappe.throw(
                _("Sample Invoice {0} belongs to Company {1}, not selected Company {2}.").format(
                    invoice_number, pos_invoice_doc.company, company_doc.name
                )
            )
        # Check if any item has a tax template and validate it
        with issuing_attempt(company_abbr, source_doc, purpose='compliance',
                             runtime=frappe, translate=_, invoice_doc=pos_invoice_doc) as issuing_context:
            any_item_has_tax_template = resolve_invoice_template_mode(
                pos_invoice_doc, runtime=frappe, translate=_)
            invoice = invoice_typecode_compliance(invoice, compliance_type)
            invoice = populate_invoice_parties(
                invoice, pos_invoice_doc, invoice_number, company_abbr,
                tools=PartyXmlTools.from_namespace(
                    globals(), doctype="POS Invoice", purpose="compliance",
                ),
                compliance_type=compliance_type,
            )
            invoice = populate_pos_financials(
                invoice, pos_invoice_doc, namespace=globals(),
                has_template=any_item_has_tax_template,
                use_item_result=not bool(any_item_has_tax_template),
            )

            # Generate and process the XML data
            file_content = xml_structuring(invoice)

            issuing_context.confirm_current()
            signed_xml = sign_invoice_xml(
                file_content, company_abbr, source_doc,
                tools=SigningTools.from_namespace(globals()),
            )
            encoded_hash = signed_xml.encoded_hash
            qrcodeb64 = signed_xml.qr_payload
            updated_xml_string = signed_xml.xml
            issuing_context.confirm_current()
            formatted_xml = format_zatca_signed_xml(updated_xml_string)
            with temporary_compliance_xml(formatted_xml) as sample_path:
                issuing_context.seal_xml(sample_path, formatted_xml, identity=(uuid1, encoded_hash))
                return compliance_api_call(
                    uuid1, encoded_hash, sample_path, company_abbr, source_doc
                )

    except PosFinancialError:
        raise
    except DeclaredVatError:
        raise
    except (ValueError, KeyError, TypeError, frappe.ValidationError) as e:
        frappe.log_error(
            title="ZATCA invoice call failed",
            message=f"{frappe.get_traceback()} \n Error: {str(e)}",
        )
        frappe.throw(_("Error in ZATCA invoice call: " + str(e)))


@frappe.whitelist(allow_guest=False)
def zatca_background_(invoice_number, source_doc, bypass_background_check=False):
    """Function for zatca background"""
    try:
        if source_doc:
            source_doc = read_issuing_doc(frappe,
                json.loads(source_doc)
            )  # Deserialize if sent as JSON

        pos_invoice_doc = read_issuing_doc(frappe, "POS Invoice", invoice_number)
        company_name = pos_invoice_doc.company

        settings = read_issuing_doc(frappe, "Company", company_name)
        company_abbr = settings.abbr

        any_item_has_tax_template = any(
            item.item_tax_template for item in pos_invoice_doc.items
        )
        if any_item_has_tax_template and not all(
            item.item_tax_template for item in pos_invoice_doc.items
        ):
            frappe.throw(_(ITEM_TAX_TEMPLATE_WARNING))

        pos_profile = pos_invoice_doc.pos_profile
        if not pos_profile:
            frappe.throw(_("POS Profile is not set in the POS Invoice."))
        pos_profile_doc = read_issuing_doc(frappe, "POS Profile", pos_profile)
        taxes_and_charges = pos_profile_doc.taxes_and_charges
        taxes_template_doc = read_issuing_doc(frappe,
            "Sales Taxes and Charges Template", taxes_and_charges
        )

        tax_rate = taxes_template_doc.taxes[0]
        if tax_rate and tax_rate.included_in_print_rate == 1:
            if (any(item.item_tax_template for item in pos_invoice_doc.items)
                    and not verified_declared_templates(pos_invoice_doc, runtime=frappe, translate=_, sales=False)):
                frappe.throw(
                    _(
                        "As per ZATCA regulation,Item Tax Template cannot be used when taxes are included in "
                        "the print rate. Please remove Item Tax Templates."
                    )
                )
        component_templates = prepare_component_templates(pos_invoice_doc, runtime=frappe, translate=_)
        tax_categories = set()
        for item in pos_invoice_doc.items:
            if item.item_tax_template:
                item_tax_template = read_issuing_doc(frappe,
                    "Item Tax Template", item.item_tax_template
                )
                zatca_tax_category = item_tax_template.custom_zatca_tax_category
                tax_categories.add(zatca_tax_category)
                for tax in item_vat_rows(item_tax_template, runtime=frappe, translate=_, projection=component_templates):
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
                                "As per ZATCA regulation, ZATCA tax category should be 'Zero Rated', 'Exempted' or "
                                "'Services outside scope of tax / Not subject to VAT' for items with "
                                "tax rate not equal to 5.00 or 15.00."
                            )
                        )

                    if (
                        f"{tax_rate:.2f}" == "15.00"
                        and zatca_tax_category != "Standard"
                    ):
                        frappe.throw(
                            _(
                                "As per ZATCA regulation, Check the ZATCA category code and enable it as standard."
                            )
                        )
        customer_doc = read_issuing_doc(frappe, "Customer", pos_invoice_doc.customer)
        if get_alias_value("customer_b2c", customer_doc, 0) == 0:
            if not get_alias_value("customer_buyer_id", customer_doc, ""):
                frappe.throw(
                    "As per ZATCA regulation- For B2B Customers, customer CR number has to be provided"
                )
        if get_alias_value("customer_b2c", customer_doc, 0) != 1:
            address, _source = resolve_customer_address(pos_invoice_doc, customer_doc)

            if not address:
                frappe.throw(
                    _(
                        "As per ZATCA regulation, Customer address is mandatory for non-B2C customers."
                    )
                )

            # ZATCA-required field validation
            if not address.address_line1:
                frappe.throw(
                    _(
                        "As per ZATCA regulation, Address Line 1 is required in customer address."
                    )
                )
            if not address.address_line2:
                frappe.throw(
                    _(
                        "As per ZATCA regulation,Address Line 2 is required in customer address."
                    )
                )
            if (
                not address.custom_building_number
                or not address.custom_building_number.isdigit()
                or len(address.custom_building_number) != 4
            ):
                frappe.throw(
                    _(
                        "As per ZATCA regulation, Building Number must be exactly 4 digits in customer address."
                    )
                )
            if (
                not address.pincode
                or not address.pincode.isdigit()
                or len(address.pincode) != 5
            ):
                frappe.throw(
                    _(
                        "As per ZATCA regulation, Pincode must be exactly 5 digits in customer address."
                    )
                )
            if address and is_saudi_country(address.country):
                if not customer_doc.tax_id:
                    frappe.throw(
                        _(
                            "As per ZATCA regulation, Tax ID is required for customers in Saudi Arabia."
                        )
                    )
                elif (
                    not customer_doc.tax_id.isdigit() or len(customer_doc.tax_id) != 15
                ):
                    frappe.throw(
                        _(
                            "As per ZATCA regulation, Customer Tax ID must be exactly 15 digits."
                        )
                    )

        company_doc = read_issuing_doc(frappe, "Company", {"abbr": company_abbr})
        if not company_doc.tax_id:
            frappe.throw(_("As per ZATCA regulation, Company Tax ID is mandatory"))
        if company_doc.tax_id and not (
            company_doc.tax_id.isdigit() and len(company_doc.tax_id) == 15
        ):
            frappe.throw(
                _("As per ZATCA regulation, Company Tax ID must be a 15-digit number")
            )
        address = get_address(pos_invoice_doc, company_doc)
        if not address.address_line1:
            frappe.throw(
                _(
                    "As per ZATCA regulation, Address Line 1 is required in the company address."
                )
            )

        if not address.address_line2:
            frappe.throw(
                _(
                    "As per ZATCA regulation, Address Line 2 is required in the company address."
                )
            )

        if (
            not address.custom_building_number
            or not address.custom_building_number.isdigit()
            or len(address.custom_building_number) != 4
        ):
            frappe.throw(
                _(
                    "As per ZATCA regulation, Building Number must be exactly 4 digitsin company address."
                )
            )

        if (
            not address.pincode
            or not address.pincode.isdigit()
            or len(address.pincode) != 5
        ):
            frappe.throw(
                _(
                    "As per ZATCA regulation,Pincode must be exactly 5 digits in company address."
                )
            )
        base_discount_amount = pos_invoice_doc.get("base_discount_amount", 0.0)
        if (len(tax_categories) > 1 and base_discount_amount > 0
                and (pos_invoice_doc.get("custom_zatca_nominal_invoice") == 1
                     or not _has_erp_distributed_discount(pos_invoice_doc))):
            frappe.throw(
                _(
                    "As per ZATCA regulation, ZATCA does not respond for multiple items with multiple tax categories"
                    " with doc-level discount. Please ensure all items have the same tax category."
                )
            )
        if not frappe.db.exists("POS Invoice", invoice_number):
            frappe.throw(
                _(
                    "Please save and submit the invoice before sending to ZATCA: "
                    + str(invoice_number)
                )
            )
        if base_discount_amount < 0:
            frappe.throw(
                _(
                    "Additional discount cannot be negative. Please enter a positive value."
                )
            )

        if pos_invoice_doc.docstatus in [0, 2]:
            frappe.throw(
                _(
                    "Please submit the invoice before sending to ZATCA: "
                    + str(invoice_number)
                )
            )

        if pos_invoice_doc.custom_zatca_status in ["REPORTED", "CLEARED"]:
            frappe.throw(_("Already submitted to Zakat and Tax Authority"))

        if not is_zatca_invoice_enabled(settings):
            frappe.throw(
                _(
                    "ZATCA Invoice is not enabled in Company Settings, "
                    "Please contact your system administrator"
                )
            )

        # if resolve_zatca_phase(settings) == PHASE_2_VALUE:
        is_gpos_installed = "gpos" in frappe.get_installed_apps()
        field_exists = frappe.get_meta("POS Invoice").has_field("custom_unique_id")
        if is_gpos_installed:
            if pos_invoice_doc.custom_xml and not pos_invoice_doc.custom_qr_code:
                frappe.throw(
                    _(
                        "Please provide the 'qr_code' field data when 'custom_xml' is filled for invoice: "
                        + str(invoice_number)
                    )
                )
        if resolve_zatca_phase(settings) == PHASE_2_VALUE:
            if field_exists and pos_invoice_doc.custom_unique_id:
                if not pos_invoice_doc.custom_zatca_pos_name:
                    frappe.throw(_("pos name required"))
                if is_gpos_installed and pos_invoice_doc.custom_xml:
                    # Set the custom XML field
                    custom_xml_field = pos_invoice_doc.custom_xml
                    submit_pos_withxmlqr(
                        pos_invoice_doc, custom_xml_field, invoice_number
                    )
                else:
                    zatca_call_pos_without_xml(
                        invoice_number,
                        "0",
                        any_item_has_tax_template,
                        company_abbr,
                        source_doc,
                    )
            else:
                if is_qr_and_xml_attached(pos_invoice_doc):
                    custom_xml_field = frappe.db.get_value(
                        "File",
                        {
                            "attached_to_doctype": pos_invoice_doc.doctype,
                            "attached_to_name": pos_invoice_doc.name,
                            "file_name": ["like", "%Reported xml file%"],
                        },
                        "file_url",
                    )
                    submit_pos_invoice_simplifeid(
                        pos_invoice_doc, custom_xml_field, invoice_number
                    )
                elif (
                    settings.custom_send_invoice_to_zatca == "Background"
                    and not bypass_background_check and get_alias_value("customer_b2c", customer_doc, 0) == 1
                ):
                    zatca_call_pos_without_xml_background(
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
            create_qr_code(pos_invoice_doc, method=None)

    except PosFinancialError:
        raise
    except (DeclaredVatError, ExistingXmlSubmissionError):
        raise
    except (ValueError, KeyError, TypeError, frappe.ValidationError) as e:
        frappe.throw(_("Error in background call: " + str(e)))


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
            "file_name": ["like", "%Reported xml file%"],
        },
        "file_url",
    )

    # Ensure both files exist before confirming attachment
    return is_file_attached(qr_code) and is_file_attached(xml_file)


@frappe.whitelist(allow_guest=False)
def zatca_background_on_submit(doc, _method=None, bypass_background_check=False):
    """Validate normally; defer Phase2 transport until the ERP commit succeeds."""
    with invoice_submit_hook('POS Invoice', doc, runtime=frappe, translate=_):
        return _process_submitted_invoice(doc, _method, bypass_background_check)


def _process_submitted_invoice(doc, _method=None, bypass_background_check=False):
    """Function for zatca background on submit"""

    try:
        source_doc = doc
        pos_invoice_doc = doc
        invoice_number = pos_invoice_doc.name
        pos_invoice_doc = read_issuing_doc(frappe, "POS Invoice", invoice_number)
        company_abbr = frappe.db.get_value(
            "Company", {"name": pos_invoice_doc.company}, "abbr"
        )

        customer_doc = read_issuing_doc(frappe, "Customer", pos_invoice_doc.customer)
        company_doc = read_issuing_doc(frappe, "Company", {"abbr": company_abbr})
        if not company_abbr:
            frappe.throw(
                _(f"Company abbreviation for {pos_invoice_doc.company} not found.")
            )
        if not is_zatca_invoice_enabled(company_doc):
            # frappe.msgprint("Zatca Invoice is not enabled. Submitting the document.")
            return 
        
        if company_doc.tax_id and customer_doc.tax_id:
            if company_doc.tax_id.strip() == customer_doc.tax_id.strip():
                pos_invoice_doc.custom_zatca_status = "Intra-company transfer"
                pos_invoice_doc.custom_zatca_full_response = "Intra-company transfer"
                # These output fields belong to the enclosing ERP transaction.
                # Avoid save hooks and an early commit of its accounting writes.
                frappe.db.set_value(pos_invoice_doc.doctype, pos_invoice_doc.name, {
                    'custom_zatca_status': 'Intra-company transfer',
                    'custom_zatca_full_response': 'Intra-company transfer',
                }, update_modified=False)
                doc.custom_zatca_status = 'Intra-company transfer'
                doc.custom_zatca_full_response = 'Intra-company transfer'
                return

        if not get_alias_value("customer_buyer_id_type", customer_doc, "") and get_alias_value("customer_buyer_id", customer_doc, ""):
            frappe.throw(_("Buyer ID must be blank if Buyer ID Type is not set."))
        any_item_has_tax_template = False

        for item in pos_invoice_doc.items:
            if item.item_tax_template:
                any_item_has_tax_template = True
                break

        if any_item_has_tax_template:
            for item in pos_invoice_doc.items:
                if not item.item_tax_template:
                    frappe.throw(_(ITEM_TAX_TEMPLATE_WARNING))

        pos_profile = pos_invoice_doc.pos_profile
        if not pos_profile:
            frappe.throw(_("POS Profile is not set in the POS Invoice."))
        pos_profile_doc = read_issuing_doc(frappe, "POS Profile", pos_profile)
        taxes_and_charges = pos_profile_doc.taxes_and_charges
        taxes_template_doc = read_issuing_doc(frappe,
            "Sales Taxes and Charges Template", taxes_and_charges
        )

        tax_rate = taxes_template_doc.taxes[0]
        if tax_rate and tax_rate.included_in_print_rate == 1:
            if (any(item.item_tax_template for item in pos_invoice_doc.items)
                    and not verified_declared_templates(pos_invoice_doc, runtime=frappe, translate=_, sales=False)):
                frappe.throw(
                    _(
                        "As per ZATCA regulation, Item Tax Template cannot be used when taxes are included in "
                        "the print rate. Please remove Item Tax Templates."
                    )
                )
        component_templates = prepare_component_templates(pos_invoice_doc, runtime=frappe, translate=_)
        tax_categories = set()
        for item in pos_invoice_doc.items:
            if item.item_tax_template:
                item_tax_template = read_issuing_doc(frappe,
                    "Item Tax Template", item.item_tax_template
                )
                zatca_tax_category = item_tax_template.custom_zatca_tax_category
                tax_categories.add(zatca_tax_category)
                for tax in item_vat_rows(item_tax_template, runtime=frappe, translate=_, projection=component_templates):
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
                                "As per ZATCA regulation, ZATCA tax category should be 'Zero Rated', 'Exempted' or "
                                "'Services outside scope of tax / Not subject to VAT' for items with "
                                "tax rate not equal to 5.00 or 15.00."
                            )
                        )

                    if (
                        f"{tax_rate:.2f}" == "15.00"
                        and zatca_tax_category != "Standard"
                    ):
                        frappe.throw(
                            _(
                                "As per ZATCA regulation,Check the ZATCA category code and enable it as standard."
                            )
                        )

        customer_doc = read_issuing_doc(frappe, "Customer", pos_invoice_doc.customer)
        if get_alias_value("customer_b2c", customer_doc, 0) == 0:
            if not get_alias_value("customer_buyer_id", customer_doc, ""):
                frappe.throw(
                    "As per ZATCA regulation- For B2B Customers, customer CR number has to be provided"
                )
        if get_alias_value("customer_b2c", customer_doc, 0) != 1:
            address, _source = resolve_customer_address(pos_invoice_doc, customer_doc)

            if not address:
                frappe.throw(
                    _(
                        "As per ZATCA regulation, Customer address is mandatory for non-B2C customers."
                    )
                )

            # ZATCA-required field validation
            if not address.address_line1:
                frappe.throw(
                    _(
                        "As per ZATCA regulation, Address Line 1 is required in customer address."
                    )
                )
            if not address.address_line2:
                frappe.throw(
                    _(
                        "As per ZATCA regulation,Address Line 2 is required in customer address."
                    )
                )
            if (
                not address.custom_building_number
                or not address.custom_building_number.isdigit()
                or len(address.custom_building_number) != 4
            ):
                frappe.throw(
                    _(
                        "As per ZATCA regulation, Building Number must be exactly 4 digits in customer address."
                    )
                )
            if (
                not address.pincode
                or not address.pincode.isdigit()
                or len(address.pincode) != 5
            ):
                frappe.throw(
                    _(
                        "As per ZATCA regulation, Pincode must be exactly 5 digits in customer address."
                    )
                )
            if address and is_saudi_country(address.country):
                if not customer_doc.tax_id:
                    frappe.throw(
                        _(
                            "As per ZATCA regulation, Tax ID is required for customers in Saudi Arabia."
                        )
                    )
                elif (
                    not customer_doc.tax_id.isdigit() or len(customer_doc.tax_id) != 15
                ):
                    frappe.throw(
                        _(
                            "As per ZATCA regulation, Customer Tax ID must be exactly 15 digits."
                        )
                    )

        company_doc = read_issuing_doc(frappe, "Company", {"abbr": company_abbr})
        if not company_doc.tax_id:
            frappe.throw(_("As per ZATCA regulation, Company Tax ID is mandatory"))
        if company_doc.tax_id and not (
            company_doc.tax_id.isdigit() and len(company_doc.tax_id) == 15
        ):
            frappe.throw(
                _("As per ZATCA regulation, Company Tax ID must be a 15-digit number")
            )
        address = get_address(pos_invoice_doc, company_doc)
        if not address.address_line1:
            frappe.throw(
                _(
                    "As per ZATCA regulation, Address Line 1 is required in the company address."
                )
            )

        if not address.address_line2:
            frappe.throw(
                _(
                    "As per ZATCA regulation, Address Line 2 is required in the company address."
                )
            )

        if (
            not address.custom_building_number
            or not address.custom_building_number.isdigit()
            or len(address.custom_building_number) != 4
        ):
            frappe.throw(
                _(
                    "As per ZATCA regulation, Building Number must be exactly 4 digitsin company address."
                )
            )

        if (
            not address.pincode
            or not address.pincode.isdigit()
            or len(address.pincode) != 5
        ):
            frappe.throw(
                _(
                    "As per ZATCA regulation,Pincode must be exactly 5 digits in company address."
                )
            )
        base_discount_amount = pos_invoice_doc.get("base_discount_amount", 0.0)
        if (len(tax_categories) > 1 and base_discount_amount > 0
                and (pos_invoice_doc.get("custom_zatca_nominal_invoice") == 1
                     or not _has_erp_distributed_discount(pos_invoice_doc))):
            frappe.throw(
                _(
                    "As per ZATCA regulation, ZATCA does not respond for multiple items with multiple tax categories "
                    "with doc-level discount. Please ensure all items have the same tax category."
                )
            )
        # Check if Zatca Invoice is enabled in the Company document

        if not is_zatca_invoice_enabled(company_doc):
            frappe.throw(
                _(
                    "ZATCA Invoice is not enabled in the Company settings,"
                    " Please contact your system administrator"
                )
            )

        if not frappe.db.exists("POS Invoice", invoice_number):
            frappe.throw(
                _(
                    "Please save and submit the invoice before sending to ZATCA:  "
                    + str(invoice_number)
                )
            )
        if base_discount_amount < 0:
            frappe.throw(
                _(
                    "Additional discount cannot be negative. Please enter a positive value."
                )
            )

        if pos_invoice_doc.docstatus in [0, 2]:
            frappe.throw(
                _(
                    "Please submit the invoice before sending to ZATCA:  "
                    + str(invoice_number)
                )
            )

        if pos_invoice_doc.custom_zatca_status in ["REPORTED", "CLEARED"]:
            frappe.throw(_("Already submitted to Zakat and Tax Authority"))
        company_name = pos_invoice_doc.company

        # Retrieve the company document to access settings
        settings = read_issuing_doc(frappe, "Company", company_name)
        # if resolve_zatca_phase(settings) == PHASE_2_VALUE:
        #     zatca_call(
        #         invoice_number, "0", any_item_has_tax_template, company_abbr, source_doc
        #     )
        # else:
        #     create_qr_code(pos_invoice_doc, method=None)
        settings = read_issuing_doc(frappe, "Company", company_name)

        is_gpos_installed = "gpos" in frappe.get_installed_apps()
        field_exists = frappe.get_meta("POS Invoice").has_field("custom_unique_id")
        if is_gpos_installed:
            if pos_invoice_doc.custom_xml and not pos_invoice_doc.custom_qr_code:
                frappe.throw(
                    _(
                        "Please provide the 'qr_code' field data when 'custom_xml' is filled for invoice: "
                        + str(invoice_number)
                    )
                )
        if resolve_zatca_phase(settings) == PHASE_2_VALUE:
            if field_exists and pos_invoice_doc.custom_unique_id:
                if not pos_invoice_doc.custom_zatca_pos_name:
                    frappe.throw(_("pos name required"))
                if is_gpos_installed and pos_invoice_doc.custom_xml:
                    # Set the custom XML field
                    custom_xml_field = pos_invoice_doc.custom_xml
                    submit_pos_withxmlqr(
                        pos_invoice_doc, custom_xml_field, invoice_number
                    )
                else:
                    zatca_call_pos_without_xml(
                        invoice_number,
                        "0",
                        any_item_has_tax_template,
                        company_abbr,
                        source_doc,
                    )
            else:
                if is_qr_and_xml_attached(pos_invoice_doc):
                    custom_xml_field = frappe.db.get_value(
                        "File",
                        {
                            "attached_to_doctype": pos_invoice_doc.doctype,
                            "attached_to_name": pos_invoice_doc.name,
                            "file_name": ["like", "%Reported xml file%"],
                        },
                        "file_url",
                    )
                    # frappe.throw("custom_xml_field: " + str(custom_xml_field))
                    submit_pos_invoice_simplifeid(
                        pos_invoice_doc, custom_xml_field, invoice_number
                    )
                elif (
                    settings.custom_send_invoice_to_zatca == "Background"
                    and not bypass_background_check and get_alias_value("customer_b2c", customer_doc, 0) == 1
                ):
                    zatca_call_pos_without_xml_background(
                        invoice_number,
                        "0",
                        any_item_has_tax_template,
                        company_abbr,
                        source_doc,
                    )
                else:
                    # Handle the case where custom_unique_id is missing
                    zatca_call(
                        invoice_number,
                        "0",
                        any_item_has_tax_template,
                        company_abbr,
                        source_doc,
                    )
        else:
            # If not Phase-2, create a QR code
            create_qr_code(pos_invoice_doc, method=None)

    except PosFinancialError:
        raise
    except (DeclaredVatError, ExistingXmlSubmissionError):
        raise
    except (ValueError, KeyError, TypeError, frappe.ValidationError) as e:
        frappe.throw(_("Error in background call submit: " + str(e)))



@frappe.whitelist()
def resubmit_invoices_pos(invoice_numbers, bypass_background_check=False):
    """Process saved POS invoices or authorized B2C drafts as a manual action.

    Submitted native invoices use owned custody. Drafts retain manual intent
    through the ordinary ERP submit hook and its committed native handoff.
    """
    if isinstance(invoice_numbers, str):
        invoice_numbers = frappe.parse_json(invoice_numbers)

    results = {}
    for invoice_number in invoice_numbers:
        try:
            # Fetch the Sales Invoice document
            pos_invoice_doc = read_issuing_doc(frappe, "POS Invoice", invoice_number)
            company_doc = read_issuing_doc(frappe, "Company", pos_invoice_doc.company)
            customer_doc = read_issuing_doc(frappe, "Customer", pos_invoice_doc.customer)


            if (
                pos_invoice_doc.docstatus == 1
            ):  # Check if the invoice is already submitted
                from .collection_intent import register_native_collection
                native=register_native_collection(pos_invoice_doc,runtime=frappe,translate=_,intent='manual')
                if native is not None:
                    results[invoice_number]=native
                    continue
                # Call the zatca_background_on_submit function
                zatca_background_on_submit(
                    pos_invoice_doc, bypass_background_check=True
                )

            # elif company_doc.custom_submit_or_not == 1:
            elif (
                pos_invoice_doc.docstatus == 0
                and company_doc.custom_submit_or_not == 1
                and get_alias_value("customer_b2c", customer_doc, 0) == 1
            ):
                from .draft_submission import submit_draft
                submit_draft(pos_invoice_doc,runtime=frappe,translate=_,operation='manual')

        except (DeclaredVatError, ExistingXmlSubmissionError):
            raise
        except (ValueError, TypeError, KeyError, frappe.ValidationError) as e:
            frappe.throw(_(f"Error in background call: {str(e)}"))
            # Log errors and add to the results

    return results
