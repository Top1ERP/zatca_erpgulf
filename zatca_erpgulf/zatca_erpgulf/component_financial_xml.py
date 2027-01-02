"""Shared Sales/POS emission for explicitly classified document adjustments.

Source preparation qualifies the complete native fiscal frame first. Existing
tax-category, monetary-total and line emitters retain UBL formatting. Temporary
nodes are appended only after success; this adapter never writes ERP documents,
allocates identity, signs, attaches, commits or calls a transport.
"""

from types import SimpleNamespace
import xml.etree.ElementTree as ET

from zatca_erpgulf.ksa_compliance.component_financials import (
    CATEGORIES, REVIEW, ComponentFinancialError, prepare_component_financials,
)
from .issuing_reads import read_issuing_doc
from .template_vat_source import fail_declared_vat

def render_component_section(invoice, doc, *, section, runtime, translate):
    """Return None only for legacy/all-VAT sources; never fallback on errors."""
    if section not in ('totals', 'lines', 'complete'):
        raise ValueError('component_financial_section')
    prepared = checked_component_financials(doc, runtime=runtime, translate=translate)
    if prepared is None:
        return None
    return append_component_section(invoice, doc, prepared, section=section)


def checked_component_financials(doc, *, runtime, translate, allow_pending_details=False):
    """One localized preparation error shared by renderers and preflight."""
    missing = getattr(runtime, 'DoesNotExistError', KeyError)
    try:
        prepared = prepare_component_financials(doc,
            read_doc=lambda dt, name: read_issuing_doc(runtime, dt, name),
            allow_pending_details=allow_pending_details)
        if prepared is not None:
            from .zatca_runtime import is_advance_payment_invoice
            if is_advance_payment_invoice(doc):
                # The original-advance cash/reference contract must also own
                # the charge-adjusted taxable base before this mode can issue.
                raise ComponentFinancialError('financial_tax_component_advance_contract')
            if prepared.prepaid:
                # Money/reference representation alone does not establish
                # actual collection or the complete original funding contract.
                raise ComponentFinancialError('financial_tax_component_prepayment_contract')
    except ComponentFinancialError as error:
        review = REVIEW
        if (error.code.startswith('financial_tax_component_prepayment')
                and error.code != 'financial_tax_component_prepayment_contract'):
            from .financial_xml_validation import ADVANCE_REFERENCE_REVIEW
            review = ADVANCE_REFERENCE_REVIEW
        fail_declared_vat(runtime, translate, error.code, review)
    except (KeyError, missing):
        fail_declared_vat(runtime, translate, 'financial_tax_component_master_missing', REVIEW)
    return prepared


def append_component_section(invoice, doc, prepared, *, section):
    """Emit from one checked projection; callers retain source/error ownership."""
    staging = ET.Element('ComponentFinancials')
    # Imports are lazy to preserve the established Sales/POS module graph.
    from . import xml_tax_data as totals, create_xml_final_part as lines
    inverse = {code: category for category, code in CATEGORIES.items()}
    view_values = dict(currency=doc.currency, custom_exemption_reason=doc.get('custom_exemption_reason'),
        base_total_taxes_and_charges=prepared.accounting_vat, is_return=0)
    view = SimpleNamespace(**view_values, get=lambda field, default=None: view_values.get(field, default))
    if section in ('totals', 'complete'):
        for adjustment in prepared.adjustments:
            node = ET.SubElement(staging, 'cac:AllowanceCharge')
            ET.SubElement(node, 'cbc:ChargeIndicator').text = 'true' if adjustment.role == 'Charge' else 'false'
            ET.SubElement(node, 'cbc:AllowanceChargeReason').text = adjustment.description
            ET.SubElement(node, 'cbc:Amount', currencyID=doc.currency).text = f'{adjustment.amount:.2f}'
            totals._add_tax_category(node, adjustment.category, adjustment.rate,
                adjustment.reason, doc.get('custom_exemption_reason'))
        breakdown = [dict(zatca_tax_category=inverse[code], tax_rate=rate,
            exemption_reason_code=reason, taxable_amount=net, tax_amount=vat)
            for code, rate, reason, net, vat in prepared.breakdown]
        totals._append_tax_totals(staging, doc.currency, breakdown, view)
        totals._build_legal_monetary_total(staging, doc.currency, prepared.line_net,
            prepared.net, prepared.vat, prepared.allowances,
            prepaid_amount=prepared.prepaid, payable_rounding_amount=prepared.rounding,
            charge_amount=prepared.charges)
    if section in ('lines', 'complete'):
        for line in prepared.lines:
            view.custom_zatca_tax_category = line.category
            node = lines._append_sales_invoice_line(staging, view, line.item, line.net,
                line.price, totals.vat_from_group(line.net, line.rate), line.rate)
            if line.gross_price is not None:
                price = node.find('cac:Price')
                lines._append_unit_price_discount(price, doc, line.item, line.price, line.gross_price)
        if prepared.prepaid:
            lines._append_direct_advance_reference_lines(staging, doc)
    invoice.extend(list(staging))
    return invoice
