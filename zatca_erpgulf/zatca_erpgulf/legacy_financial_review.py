"""Read-only financial replay of one permission-checked captured original.

This is a required historical-publication comparison, not a publication token.
It captures no approval, imports no receipt and authorizes no printing/sending.
All ordinary financial builders run inside the owned read-only preparation view.
"""

from dataclasses import asdict
from html import escape

import frappe
from frappe import _

from .historical_financial_xml import HistoricalFinancialError, compare_financial_xml, render_current_financial_xml
from .issuing_attempt import ACTIVE, _source_observation
from .legacy_archive import load_captured_source, _identity
from .native_dispatch import _business_tables
from .native_preparation import ACTIVE_PREPARATION
from .operation_messages import mute_operation_messages
from .worker_transaction import owned_worker_transaction


REVIEW = 'The captured financial XML comparison could not be completed. Review the saved source, captured XML and current tax settings. No invoice or saved evidence was changed and nothing was sent.'
MESSAGES = {
    'IDENTICAL': 'The captured financial XML matches the current canonical financial builders. This does not confirm ZATCA acceptance or authorize historical printing. Nothing was changed or sent.',
    'VALUE_EQUIVALENT': 'The financial values match, with decimal text formatting differences only. This does not confirm ZATCA acceptance or authorize historical printing. Nothing was changed or sent.',
    'DIFFERENT': 'The captured financial XML differs from the current canonical financial builders. Review the listed sections before historical printing. Nothing was changed or sent.',
}
SECTIONS = {
    'DocumentCurrencyCode': 'Document Currency', 'TaxCurrencyCode': 'Tax Currency',
    'AllowanceCharge': 'Document Discounts and Charges', 'TaxTotal': 'Tax Totals',
    'WithholdingTaxTotal': 'Withholding Tax Totals', 'LegalMonetaryTotal': 'Invoice Monetary Totals',
    'InvoiceLine': 'Invoice Lines and Advance References', 'PrepaidPayment': 'Prepaid Payments',
    'TaxExchangeRate': 'Tax Exchange Rate', 'PricingExchangeRate': 'Pricing Exchange Rate',
    'PaymentExchangeRate': 'Payment Exchange Rate', 'PaymentAlternativeExchangeRate': 'Alternative Payment Exchange Rate',
    'SectionOrder': 'Financial Section Order',
}


def compare_captured_in_transaction(review_id, doctype, invoice_name, file_id, *, runtime, owner):
    """Repeat in the publication owner's transaction; never trust a browser result."""
    if ACTIVE.get() is not None or ACTIVE_PREPARATION.get() is not None:
        raise HistoricalFinancialError('historical_financial_nested_preparation')
    loaded = load_captured_source(review_id, doctype, invoice_name, file_id, runtime=runtime, owner=owner)
    before = _source_observation(loaded.source)
    writes = owner.database.transaction_writes
    with owner.preparing(_business_tables(runtime, loaded.source)):
        current = render_current_financial_xml(loaded.source, runtime=runtime)
        if _source_observation(loaded.source) != before:
            raise HistoricalFinancialError('historical_financial_source_changed')
        result = compare_financial_xml(loaded.artifact.xml_bytes, current)
    owner.require_owner()
    if owner.database.transaction_writes != writes:
        raise HistoricalFinancialError('historical_financial_write_observed')
    return result


def inspect_captured_financials(review_id, doctype, invoice_name, file_id, *, runtime):
    _identity(review_id, doctype, invoice_name, file_id)
    with owned_worker_transaction(runtime) as owner:
        result = compare_captured_in_transaction(review_id, doctype, invoice_name, file_id, runtime=runtime, owner=owner)
        return dict(review_id=review_id, source_doctype=doctype, source_name=invoice_name, file_id=file_id,
            **asdict(result), accepted=False, print_ready=False)


@frappe.whitelist(methods=['POST'])
def compare_saved_financial_xml(review_id, doctype, invoice_name, file_id):
    """Only saved identifiers; one localized summary, static English diagnostics."""
    code = None
    try:
        with mute_operation_messages(frappe):
            result = inspect_captured_financials(review_id, doctype, invoice_name, file_id, runtime=frappe)
    except Exception as error:
        from .legacy_archive import LegacyArchiveError
        from .chain_registration import ChainRegistrationError
        code = error.code if isinstance(error, (HistoricalFinancialError, LegacyArchiveError, ChainRegistrationError)) else 'historical_financial_unconfirmed'
    if code is not None:
        try:
            frappe.log_error(title='ZATCA captured financial XML comparison', message=code)
        except Exception:
            pass
        from .native_invoice_lifecycle import NativeInvoiceLifecycleError
        raise NativeInvoiceLifecycleError(code, _(REVIEW))
    message = _(MESSAGES[result['status']])
    if result['changed_sections']:
        message += '<br>' + escape(_('Changed Financial Sections')) + ': ' + ', '.join(
            escape(_(SECTIONS[key])) for key in result['changed_sections'])
    return dict(result, message=message)
