"""Bind reference classifications and clocks to retained issued financial data.

Native and reviewed historical sources use authenticated custody/receipt readers.
Phase1 without XML can use only its explicit saved invoice declaration and native
tax records; today's Item Tax Template cannot establish a past classification.
No source, artifact, credential, counter or authority request is written here.
"""

from dataclasses import dataclass
from decimal import Decimal, localcontext

from .advance_reference import inspect_advance_reference
from .artifact_evidence import parse_diagnostic_xml, NS
from .financial_xml_validation import (
    AdvanceReferenceGroup, FinancialXMLValidationError, _source_lines, category,
    money, one, q2, text, ZERO,
    advance_source_totals,
    vat_from_group,
)
from .issue_timestamp import parse_issue_datetime


@dataclass(frozen=True, repr=False)
class AdvanceReferenceSource:
    """Immutable observations, not an acceptance or permission capability."""
    invoice_id: str
    uuid: str | None
    currency: str
    issue_date: str
    issue_time: str
    groups: tuple[AdvanceReferenceGroup, ...]
    net: Decimal
    tax: Decimal
    source_kind: str
    file_sha256: str | None = None


def inspect_original(content, advance, seller_tax_id, *, source_kind):
    """Observe exact issued groups/clock, without consulting current templates.

    Custody, current-source matching and accepted-receipt checks belong to the
    caller. This bounded financial parser does not verify signature/XSD or itself
    authenticate arbitrary supplied bytes. Existing originals are never changed.
    """
    with localcontext() as context:
        context.prec = 160
        reference = inspect_advance_reference(content, expected_invoice_id=advance.name,
            expected_uuid=advance.get('custom_uuid'), expected_seller_tax_id=seller_tax_id)
        root = parse_diagnostic_xml(content)
        currency = text(root, 'cbc:DocumentCurrencyCode')
        detailed = [row for row in root.findall('cac:TaxTotal', NS) if row.findall('cac:TaxSubtotal', NS)]
        if currency != advance.currency or len(detailed) != 1:
            raise FinancialXMLValidationError(('financial_reference_original_currency',))
        groups, seen = [], set()
        for subtotal in detailed[0].findall('cac:TaxSubtotal', NS):
            code, rate = category(subtotal, 'cac:TaxCategory')
            reason = one(subtotal, 'cac:TaxCategory/cbc:TaxExemptionReasonCode', optional=True)
            reason_text = one(subtotal, 'cac:TaxCategory/cbc:TaxExemptionReason', optional=True)
            reason = reason.text if reason is not None else None
            reason_text = reason_text.text if reason_text is not None else None
            if (code not in ('S', 'Z', 'E', 'O') or rate < 0 or rate != q2(rate)
                    or (code == 'S' and (rate <= 0 or reason is not None))
                    or (code != 'S' and (rate != 0 or not reason))
                    or text(subtotal, 'cac:TaxCategory/cac:TaxScheme/cbc:ID') != 'VAT'):
                raise FinancialXMLValidationError(('financial_reference_original_category',))
            key = code, rate, reason
            if key in seen:
                raise FinancialXMLValidationError(('financial_reference_original_duplicate_group',))
            seen.add(key)
            base, tax = money(subtotal, 'cbc:TaxableAmount', currency), money(subtotal, 'cbc:TaxAmount', currency)
            if min(base, tax) < 0:
                raise FinancialXMLValidationError(('financial_reference_original_sign',))
            if tax != vat_from_group(base, rate):
                raise FinancialXMLValidationError(('financial_reference_original_group_vat',))
            groups.append(AdvanceReferenceGroup(code, rate, reason, base, tax, reason_text))
        net, tax = sum((row.net for row in groups), ZERO), sum((row.tax for row in groups), ZERO)
        expected_net, expected_tax = advance_source_totals(advance)
        totals = one(root, 'cac:LegalMonetaryTotal')
        if (net != money(totals, 'cbc:TaxExclusiveAmount', currency)
                or tax != money(detailed[0], 'cbc:TaxAmount', currency)
                or net+tax != money(totals, 'cbc:TaxInclusiveAmount', currency)
                or net != expected_net or tax != expected_tax
                or net+tax != q2(advance.get('grand_total'))):
            raise FinancialXMLValidationError(('financial_reference_original_totals',))
        return AdvanceReferenceSource(reference.invoice_id, reference.uuid, currency,
            reference.issue_date, reference.issue_time, tuple(groups), net, tax, source_kind, reference.file_sha256)


class _SavedDeclaration:
    """Read view only; strip mutable template links without changing a document."""
    def __init__(self, source, *, item=False):
        self.source, self.item = source, item

    def get(self, name, default=None):
        if name in ('item_tax_template', 'taxes_and_charges'): return None
        if name == 'items' and not self.item:
            return [_SavedDeclaration(row, item=True) for row in self.source.get('items') or []]
        return self.source.get(name, default)

    def __getattr__(self, name):
        return self.get(name)


def saved_phase1_declaration(advance):
    """Use explicit saved classification, not a reconstruction of past masters.

    The existing single-VAT-account invoice-source policy applies. Ambiguous
    mixed zero-rate/template classifications or missing saved declarations hold
    for historical review instead of inventing an exemption/rate/role.
    """
    with localcontext() as context:
        context.prec = 160
        if len(advance.get('taxes') or []) != 1 or not advance.get('custom_zatca_tax_category'):
            raise FinancialXMLValidationError(('financial_reference_phase1_declaration',))
        issues, grouped = [], {}
        def no_template(*args):
            raise FinancialXMLValidationError(('financial_reference_phase1_template',))
        rows = _source_lines(_SavedDeclaration(advance), no_template, issues)
        for row in rows:
            key = row.code, row.rate, row.reason
            grouped[key] = grouped.get(key, ZERO) + row.net
        from .financial_xml_validation import vat_from_group
        from .xml_tax_data import resolve_exemption_reason_text
        groups = tuple(AdvanceReferenceGroup(*key, net, vat_from_group(net, key[1]),
            resolve_exemption_reason_text(key[2], advance.get('custom_exemption_reason')) if key[2] else None)
            for key, net in grouped.items())
        net, tax = sum((row.net for row in groups), ZERO), sum((row.tax for row in groups), ZERO)
        if issues or net != q2(advance.get('net_total')) or tax != q2(advance.get('total_taxes_and_charges')):
            raise FinancialXMLValidationError(('financial_reference_phase1_declaration', *issues))
        clock = parse_issue_datetime(advance.get('posting_date'), advance.get('posting_time'))
        return AdvanceReferenceSource(advance.name, advance.get('custom_uuid') or None, advance.currency,
            clock.date().isoformat(), clock.timetz().isoformat(timespec='seconds'), groups, net, tax,
            'SAVED_PHASE1_DECLARATION')


def resolve_reference_source(scope, advance):
    """Normalize known read/custody faults without raw body/driver diagnostics."""
    from .advance_reference import AdvanceReferenceError
    from .artifact_evidence import ArtifactEvidenceError
    from .dispatch_store import DispatchStoreError
    from .issue_timestamp import IssueTimestampError
    from .native_dispatch import NativeDispatchError
    from .native_registration import ChainRegistrationError
    from .permission_compat import PermissionCompatibilityError
    from .worker_transaction import WorkerTransactionError
    from .preparation_database import PreparationDatabaseError
    try:
        return _resolve_reference_source(scope, advance)
    except (AdvanceReferenceError, ArtifactEvidenceError, DispatchStoreError, IssueTimestampError,
            NativeDispatchError, ChainRegistrationError, PermissionCompatibilityError,
            WorkerTransactionError, PreparationDatabaseError) as error:
        code = getattr(error, 'code', type(error).__name__)
    raise FinancialXMLValidationError(('financial_reference_custody:' + code,)) from None


def prepare_compliance_references(scope, invoice):
    """Read retained advances before the separate Compliance counter writes.

    A batch shares this execution-local cache. Later builders still recheck
    source identity and READ access; no parent writes are committed or discarded
    to obtain a custody reader. Failed admission precedes sample allocation.
    """
    from .financial_xml_validation import ADVANCE_REFERENCE_REVIEW
    from .issuing_reads import read_issuing_doc
    from .template_vat_source import fail_declared_vat
    try:
        for row in invoice.get('custom_zatca_advance_deduction_details') or ():
            if row.get('advance_invoice') and q2(row.get('allocated_total_amount')) != ZERO:
                advance = read_issuing_doc(scope.runtime, 'Sales Invoice', row.advance_invoice)
                resolve_reference_source(scope, advance)
    except FinancialXMLValidationError as error:
        fail_declared_vat(scope.runtime, scope.translate, 'advance_reference_source',
            ADVANCE_REFERENCE_REVIEW, str(error))


def _resolve_reference_source(scope, advance):
    """One execution-local read; an issuing scope is mandatory for admission."""
    scope.require_runtime(scope.runtime)
    if advance.get('company') != scope.company.name:
        raise FinancialXMLValidationError(('financial_reference_original_company',))
    runtime = scope.runtime
    from .permission_compat import saved_row_has_permission
    if not saved_row_has_permission(runtime.has_permission, 'Sales Invoice', 'read', doc=advance, user=runtime.session.user):
        raise FinancialXMLValidationError(('financial_reference_source_access',))
    binding = tuple(advance.get(field) for field in ('company', 'customer', 'currency', 'docstatus', 'is_return',
        'is_advance_payment', 'custom_is_advance_payment', 'custom_uuid', 'custom_zatca_issuing_unit',
        'custom_zatca_icv', 'custom_zatca_status'))
    from .issuing_observation import invoice_source_observation
    try:
        binding += (invoice_source_observation(advance),)
    except ValueError:
        raise FinancialXMLValidationError(('financial_reference_source_observation',)) from None
    if advance.name in scope.reference_sources:
        previous, value = scope.reference_sources[advance.name]
        if binding != previous:
            raise FinancialXMLValidationError(('financial_reference_original_changed',))
        return value
    marker = advance.get('custom_zatca_issuing_unit')
    native = type(marker) is str and marker.startswith('egs:')
    from . import legacy_publication
    from .worker_transaction import OWNED_WORKER, owned_worker_transaction
    owner = OWNED_WORKER.get()
    historical = not native and legacy_publication.available(runtime) and legacy_publication._managed(
        'Sales Invoice', advance.name, runtime=runtime, owner=owner)
    if not native and not historical:
        from .advance_lifecycle import normalize_zatca_status
        if normalize_zatca_status(advance.get('custom_zatca_status')) not in ('PHASE 1 QR CREATED', 'PHASE-1 QR GENERATED'):
            raise FinancialXMLValidationError(('financial_reference_original_required',))
        result = saved_phase1_declaration(advance)
    else:
        from .native_dispatch import read_retained_in_transaction
        def load(owner):
            owner.require_owner()
            if native:
                view = read_retained_in_transaction('Sales Invoice', advance.name, runtime=runtime, owner=owner, require_current_source=True)
                if view is None or not view.accepted:
                    raise FinancialXMLValidationError(('financial_reference_original_unaccepted',))
                result = inspect_original(view.original_xml, advance, scope.company.get('tax_id'), source_kind='NATIVE_ISSUED_ORIGINAL')
                if view.returned_xml is not None:
                    returned = inspect_original(view.returned_xml, advance, scope.company.get('tax_id'), source_kind='NATIVE_ISSUED_ORIGINAL')
                    fields = ('invoice_id', 'uuid', 'currency', 'issue_date', 'issue_time', 'net', 'tax')
                    def group_values(value):
                        return {(group.code, group.rate, group.reason): (group.net, group.tax, group.reason_text)
                                for group in value.groups}
                    if (any(getattr(returned, field) != getattr(result, field) for field in fields)
                            or group_values(returned) != group_values(result)):
                        raise FinancialXMLValidationError(('financial_reference_cleared_original_difference',))
                return result
            artifact = legacy_publication.read_historical_artifact_in_transaction('Sales Invoice', advance.name, runtime=runtime, owner=owner)
            if artifact is None or not artifact.accepted:
                raise FinancialXMLValidationError(('financial_reference_original_unaccepted',))
            return inspect_original(artifact.xml_bytes, advance, scope.company.get('tax_id'), source_kind='REVIEWED_HISTORICAL_ORIGINAL')
        owner = OWNED_WORKER.get()
        if owner is not None:
            if owner.runtime is not runtime:
                raise FinancialXMLValidationError(('financial_reference_original_owner',))
            result = load(owner)
        else:
            with owned_worker_transaction(runtime) as owner:
                result = load(owner)
    scope.reference_sources[advance.name] = (binding, result)
    return result
