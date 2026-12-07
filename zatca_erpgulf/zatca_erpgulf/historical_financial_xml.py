"""Compare retained financial XML with canonical Sales/POS financial builders.

No identity/time allocation, issuer selection, signing, QR, files or transport.
Equality covers only the declared financial section, never historical authority
acceptance, signature trust, complete ERP provenance or fiscal-print admission.
Numeric comparison uses exact decimal tuples, with no rounding/float conversion.
"""

from dataclasses import dataclass
from decimal import Decimal
import hashlib
import json
import re
import xml.etree.ElementTree as ET

from .artifact_evidence import NS, parse_diagnostic_xml


FINANCIAL = frozenset(('DocumentCurrencyCode', 'TaxCurrencyCode', 'AllowanceCharge',
    'TaxTotal', 'WithholdingTaxTotal', 'LegalMonetaryTotal', 'InvoiceLine',
    'PrepaidPayment', 'TaxExchangeRate', 'PricingExchangeRate', 'PaymentExchangeRate',
    'PaymentAlternativeExchangeRate'))
CONTEXT = frozenset(('UBLExtensions', 'UBLVersionID', 'CustomizationID', 'ProfileID',
    'ProfileExecutionID', 'ID', 'UUID', 'IssueDate', 'IssueTime', 'DueDate',
    'InvoiceTypeCode', 'Note', 'TaxPointDate', 'AccountingCostCode', 'AccountingCost',
    'LineCountNumeric', 'BuyerReference', 'InvoicePeriod', 'OrderReference',
    'BillingReference', 'DespatchDocumentReference', 'ReceiptDocumentReference',
    'StatementDocumentReference', 'OriginatorDocumentReference', 'ContractDocumentReference',
    'AdditionalDocumentReference', 'ProjectReference', 'Signature',
    'AccountingSupplierParty', 'AccountingCustomerParty', 'PayeeParty',
    'BuyerCustomerParty', 'SellerSupplierParty', 'TaxRepresentativeParty',
    'Delivery', 'DeliveryTerms', 'PaymentMeans', 'PaymentTerms'))
NUMBERS = frozenset(('Amount', 'BaseAmount', 'TaxAmount', 'TaxableAmount',
    'LineExtensionAmount', 'TaxExclusiveAmount', 'TaxInclusiveAmount',
    'AllowanceTotalAmount', 'ChargeTotalAmount', 'PrepaidAmount', 'PayableAmount',
    'PayableRoundingAmount', 'RoundingAmount', 'PriceAmount', 'Percent',
    'InvoicedQuantity', 'BaseQuantity', 'CalculationRate'))
DECIMAL = re.compile(r'[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)\Z', re.ASCII)
CBC_CONTEXT = frozenset(('UBLVersionID', 'CustomizationID', 'ProfileID', 'ProfileExecutionID',
    'ID', 'UUID', 'IssueDate', 'IssueTime', 'DueDate', 'InvoiceTypeCode', 'Note',
    'TaxPointDate', 'AccountingCostCode', 'AccountingCost', 'LineCountNumeric', 'BuyerReference'))


class HistoricalFinancialError(ValueError):
    def __init__(self, code):
        self.code = code
        super().__init__(code)


@dataclass(frozen=True)
class FinancialComparison:
    status: str
    changed_sections: tuple
    retained_section_sha256: str
    current_section_sha256: str
    retained_value_sha256: str
    current_value_sha256: str


def _decimal(value):
    text = (value or '').strip(' \r\n\t')
    if len(text) > 128 or DECIMAL.fullmatch(text) is None:
        raise HistoricalFinancialError('historical_financial_decimal')
    sign, digits, exponent = Decimal(text).as_tuple()
    if len(digits) > 64 or abs(exponent) > 64:
        raise HistoricalFinancialError('historical_financial_decimal_bound')
    if not any(digits):
        return ('decimal', 0, '0', 0)
    digits = list(digits)
    while digits[-1] == 0:
        digits.pop(); exponent += 1
    return ('decimal', sign, ''.join(str(digit) for digit in digits), exponent)


def _name(tag):
    if type(tag) is not str or not tag.startswith('{') or '}' not in tag:
        raise HistoricalFinancialError('historical_financial_namespace')
    return tag[1:].split('}', 1)


def _node(node):
    """Build lexical/value projections together; do not parse/walk XML twice."""
    namespace, name = _name(node.tag)
    children = [child for child in node if type(child.tag) is str]
    text = node.text or ''
    if any((child.tail or '').strip() for child in node):
        raise HistoricalFinancialError('historical_financial_mixed_text')
    if children:
        if text.strip() or (namespace == NS['cbc'] and name in NUMBERS):
            raise HistoricalFinancialError('historical_financial_mixed_text')
        text = ''
    numeric_text = _decimal(text) if not children and namespace == NS['cbc'] and name in NUMBERS else text
    projected = tuple(_node(child) for child in children)
    attributes = tuple(sorted(node.attrib.items()))
    return ((node.tag, attributes, text, tuple(pair[0] for pair in projected)),
        (node.tag, attributes, numeric_text, tuple(pair[1] for pair in projected)))


def _sections(content):
    root = parse_diagnostic_xml(content)
    if (root.text or '').strip() or any((child.tail or '').strip() for child in root):
        raise HistoricalFinancialError('historical_financial_mixed_text')
    lexical, values = [], []
    counts = {}
    for node in root:
        if type(node.tag) is not str: continue
        namespace, name = _name(node.tag)
        if name in FINANCIAL and namespace == (NS['cbc'] if name.endswith('CurrencyCode') else NS['cac']):
            counts[name] = counts.get(name, 0) + 1
            literal, numeric = _node(node)
            lexical.append((name, literal)); values.append((name, numeric))
        elif (name not in CONTEXT or namespace != (NS['cbc'] if name in CBC_CONTEXT else
                'urn:oasis:names:specification:ubl:schema:xsd:CommonExtensionComponents-2'
                if name == 'UBLExtensions' else NS['cac'])):
            raise HistoricalFinancialError('historical_financial_unknown_section')
    if (counts.get('DocumentCurrencyCode') != 1 or counts.get('TaxCurrencyCode') != 1
            or counts.get('LegalMonetaryTotal') != 1 or not counts.get('InvoiceLine')
            or not counts.get('TaxTotal')):
        raise HistoricalFinancialError('historical_financial_incomplete')
    return tuple(lexical), tuple(values)


def _sha(value):
    content = json.dumps(value, ensure_ascii=False, separators=(',', ':'), allow_nan=False).encode('utf-8')
    return hashlib.sha256(b'zatca-financial-xml/v1\0' + content).hexdigest()


def compare_financial_xml(retained, current):
    """Preserve line/group order, namespaces, units, currencies and all attributes.

    Prefix/indentation changes are irrelevant. Decimal-equivalent lexical changes
    are reported separately; a changed tax group/discount/reference is different.
    Unknown top-level sections are held rather than silently declared equal.
    """
    before, values_before = _sections(retained)
    after, values_after = _sections(current)
    status = ('IDENTICAL' if before == after else
        'VALUE_EQUIVALENT' if values_before == values_after else 'DIFFERENT')
    names = tuple(dict.fromkeys(name for name, _node_value in (*before, *after)))
    changed = tuple(name for name in names if
        tuple(value for key, value in values_before if key == name) !=
        tuple(value for key, value in values_after if key == name))
    if status == 'DIFFERENT' and not changed:
        changed = ('SectionOrder',)
    return FinancialComparison(status, changed, _sha(before), _sha(after), _sha(values_before), _sha(values_after))


def render_current_financial_xml(doc, *, runtime):
    """Use actual canonical financial functions only; caller owns a read-only DB.

    This deliberately excludes metadata, parties, credentials and every signing/
    attachment adapter. It does not recalculate ERP taxes or distribute discounts.
    Existing native final net rows, nominal logic and advance references apply.
    """
    from . import createxml, create_xml_final_part, xml_tax_data
    from .document_tax_xml import DocumentTaxTools, populate_document_tax
    from .sales_item_xml import populate_sales_items
    from .template_vat_source import resolve_invoice_template_mode
    from .zatca_runtime import supports_advance_deduction_schema
    from .pos_financial_xml import render_pos_financials
    from zatca_erpgulf.ksa_compliance.tax_details import get_item_tax_rate
    if doc.doctype not in ('Sales Invoice', 'POS Invoice'):
        raise HistoricalFinancialError('historical_financial_source_type')
    if any(module.frappe is not runtime for module in (createxml, create_xml_final_part, xml_tax_data)):
        raise HistoricalFinancialError('historical_financial_runtime_binding')
    root = ET.Element('Invoice', {'xmlns': NS['ubl'], 'xmlns:cac': NS['cac'], 'xmlns:cbc': NS['cbc']})
    ET.SubElement(root, 'cbc:DocumentCurrencyCode').text = doc.currency
    ET.SubElement(root, 'cbc:TaxCurrencyCode').text = 'SAR'
    has_template = resolve_invoice_template_mode(doc, runtime=runtime, translate=str)
    if doc.doctype == 'POS Invoice':
        root = render_pos_financials(root, doc, has_template=has_template,
            get_doc=runtime.get_doc, read_rate=get_item_tax_rate, section='complete')
    else:
        suffix = '_with_template' if has_template else ''
        tools = DocumentTaxTools(
            getattr(createxml, 'add_document_level_discount_with_tax_template' if has_template else
                'add_document_level_discount_with_tax'),
            getattr(xml_tax_data, 'tax_data' + suffix), createxml.add_nominal_discount_tax,
            getattr(create_xml_final_part, 'tax_data' + suffix + '_nominal'))
        root = populate_document_tax(root, doc, tools=tools,
            is_nominal=lambda: doc.get('custom_zatca_nominal_invoice') == 1)
        namespace = {'frappe': runtime, 'supports_advance_deduction_schema': supports_advance_deduction_schema,
            **{name: getattr(create_xml_final_part, name) for name in ('item_data', 'item_data_with_template',
                'item_data_advance_invoice', 'item_data_with_template_advance_invoice')}}
        root = populate_sales_items(root, doc, namespace=namespace, has_template=has_template)
    return ET.tostring(root, encoding='utf-8')
