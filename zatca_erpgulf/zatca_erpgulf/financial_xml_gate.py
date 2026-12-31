"""Bind pure financial admission to one authorized issuance execution scope."""

from .financial_xml_validation import (
    ADVANCE_REFERENCE_REVIEW, FinancialXMLValidationError, validate_financial_xml,
)
from .issuing_attempt import ACTIVE
from .issuing_reads import read_issuing_doc
from .template_vat_source import fail_declared_vat


REVIEW = 'The generated financial XML does not match the saved invoice or its VAT sources. Review the invoice amounts, tax sources, discounts, rounding and advance allocations before trying again.'
NOMINAL_REVIEW = 'Nominal invoices require a saved taxable valuation and its VAT. Review the invoice: a 100% discount cannot replace the deemed-supply valuation.'
COMPONENT_REVIEW = 'The declared VAT, charges and allowances do not have a reconciled financial XML representation. Review their amounts, tax categories and rates.'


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
