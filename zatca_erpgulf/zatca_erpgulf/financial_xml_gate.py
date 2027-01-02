"""Bind pure financial admission to one authorized issuance execution scope."""

from .financial_xml_validation import (
    ADVANCE_REFERENCE_REVIEW, FinancialXMLValidationError, validate_financial_xml, number,
)
from .issuing_attempt import ACTIVE
from .issuing_reads import read_issuing_doc
from .template_vat_source import fail_declared_vat
from zatca_erpgulf.ksa_compliance.component_financials import (
    REVIEW as COMPONENT_REVIEW, has_document_adjustments,
)


REVIEW = 'The generated financial XML does not match the saved invoice or its VAT sources. Review the invoice amounts, tax sources, discounts, rounding and advance allocations before trying again.'
NOMINAL_REVIEW = 'Nominal invoices require a saved taxable valuation and its VAT. Review the invoice: a 100% discount cannot replace the deemed-supply valuation.'


def require_financial_xml(content, scope):
    """No alternate source, metadata flag or automatic amount repair is accepted."""
    scope.require_runtime(scope.runtime)
    scope.confirm_current()
    source = scope.prepared_source
    def read_advance(name):
        from .zatca_runtime import is_advance_payment_invoice
        advance = read_issuing_doc(scope.runtime, 'Sales Invoice', name)
        if not is_advance_payment_invoice(advance):
            raise FinancialXMLValidationError(('financial_reference_original_marker',))
        return advance
    from .advance_reference_source import resolve_reference_source
    try:
        if source is None or source.get('doctype') not in ('Sales Invoice', 'POS Invoice'):
            raise FinancialXMLValidationError(('financial_source_unbound',))
        if has_document_adjustments(source):
            from .zatca_runtime import is_advance_payment_invoice
            if is_advance_payment_invoice(source):
                # Imported builder overrides do not authorize an unqualified
                # charge-adjusted original advance resource contract either.
                raise FinancialXMLValidationError(('financial_tax_component_advance_contract',))
            if any(row.get('advance_invoice') and number(row.get('allocated_total_amount') or 0) != 0
                    for row in source.get('custom_zatca_advance_deduction_details') or []):
                # A builder override cannot turn a financial representation
                # into proof of original custody and actual available funds.
                raise FinancialXMLValidationError(('financial_tax_component_prepayment_contract',))
        validate_financial_xml(content, source, company_currency=scope.company.get('default_currency'),
            read_template=lambda dt, name: read_issuing_doc(scope.runtime, dt, name),
            read_advance=read_advance, read_reference_source=lambda advance: resolve_reference_source(scope, advance))
    except FinancialXMLValidationError as error:
        message = NOMINAL_REVIEW if 'financial_nominal_valuation_missing' in error.issues else REVIEW
        if any(issue.startswith('financial_reference') for issue in error.issues):
            message = ADVANCE_REFERENCE_REVIEW
        if any(issue.startswith('financial_tax_component') for issue in error.issues):
            message = COMPONENT_REVIEW
        fail_declared_vat(scope.runtime, scope.translate, 'financial_xml_reconciliation', message, str(error))
    scope.confirm_current()


def require_scoped_financial_xml(content, *, runtime):
    """Formatting outside invoice execution retains its non-issuing contract.

    Actual canonical Sales/POS/Debug/single-Compliance entries own their scope.
    Native handoff independently requires the same admission on final bytes,
    even when an integration replaced formatting or signing callbacks.
    """
    scope = ACTIVE.get()
    if scope is not None:
        scope.require_runtime(runtime)
        require_financial_xml(content, scope)


# Code identity for explicit financial integration qualifications; no data cache.
_CANONICAL_REQUIRE_FINANCIAL_XML = require_financial_xml
