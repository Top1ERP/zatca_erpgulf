"""Pure credential field policies; no database, HTTP, or secret-bearing errors."""

from dataclasses import dataclass, field
from collections.abc import Mapping, Sequence


# Shared owner vocabulary stays dependency-free: ordinary Company form hooks
# must not import invoice builders or the onboarding cryptography/service graph.
NATIVE_OWNER_MARKER = 'custom_zatca_native_chain'
NATIVE_OWNER_TABLES = {'Company': '`tabCompany`', 'ZATCA Multiple Setting': '`tabZATCA Multiple Setting`'}
NATIVE_CREDENTIAL_FIELDS = (
    'custom_private_key', 'custom_public_key', 'custom_csr_data', 'custom_certificate',
    'custom_certficate', 'custom_basic_auth_from_csid', 'custom_basic_auth_from_production',
    'custom_final_auth_csid', 'custom_compliance_request_id_',
)


class CredentialConfigurationError(ValueError):
    def __init__(self, code: str):
        self.code = code
        super().__init__(code)


def owner_kind_for_binding(company_name, owner_doctype, owner_name):
    """Classify already validated IDs; this does not authenticate saved links.

    Retained credential operations have Company/owner identity in their sealed
    bindings. A Company owner with a different name is shared, not the source
    Company's own credentials. Device owners keep their separate alias policy.
    """
    if owner_doctype == 'ZATCA Multiple Setting':
        return 'multiple_setting'
    if owner_doctype == 'Company':
        return 'company' if owner_name == company_name else 'linked_company'
    raise CredentialConfigurationError('owner')


@dataclass(frozen=True)
class CredentialOwner:
    """Read-only projection of one saved credential owner; secrets stay out of repr."""

    company_name: str
    doctype: str
    name: str
    source_kind: str
    values: Mapping[str, object] = field(repr=False, compare=False)


@dataclass(frozen=True)
class ApiAuthorization:
    """Safe provenance and purpose, with a deliberately hidden header value."""

    owner_doctype: str
    owner_name: str
    source_kind: str
    purpose: str
    fieldname: str
    header: str = field(repr=False)


def use_linked_company(value) -> bool:
    """Respect an explicit false checkbox; never coerce arbitrary strings true."""
    if value is None or value is False or value == 0:
        return False
    if value is True or value == 1:
        return True
    if isinstance(value, str):
        if value.strip() in ("", "0"):
            return False
        if value.strip() == "1":
            return True
    raise CredentialConfigurationError("link_flag")


def validate_declared_linked_company_taxpayer(company_name, company_tax_id, linked_name, linked_tax_id):
    """Shared legacy declaration check, NOT authenticated taxpayer provenance.

    Caller resolves and authorizes saved identities. Same-company links retain
    the existing policy; cross-company links require equal nonempty stripped
    Tax IDs even when the device chooses its OWN credentials.
    """
    if linked_name != company_name:
        company_vat = str(company_tax_id or "").strip()
        linked_vat = str(linked_tax_id or "").strip()
        if not company_vat or not linked_vat or company_vat != linked_vat:
            raise CredentialConfigurationError("taxpayer")


def certificate_value(values: Mapping, aliases: Sequence[str]) -> str:
    """Read registered spellings without silently choosing conflicting certificates.

    Whitespace-only differences may be equivalent, but do not rewrite the chosen
    text: the legacy digest code hashes those exact stored characters.
    """
    candidates = []
    for fieldname in aliases:
        value = values.get(fieldname)
        if value is None or value == "":
            continue
        if not isinstance(value, str):
            raise CredentialConfigurationError("certificate")
        if value.strip():
            candidates.append(value.strip())
    if not candidates:
        raise CredentialConfigurationError("certificate")
    if len({"".join(value.split()) for value in candidates}) != 1:
        raise CredentialConfigurationError("certificate_conflict")
    return candidates[0]


def authorization_field_for_owner(owner: CredentialOwner, purpose: str) -> str:
    """Single shared purpose/owner field policy for selection and snapshot capture."""
    if purpose == "compliance":
        fieldname = "custom_basic_auth_from_csid"
    elif purpose == "production":
        fieldname = (
            "custom_final_auth_csid" if owner.doctype == "ZATCA Multiple Setting"
            else "custom_basic_auth_from_production"
        )
    else:
        raise CredentialConfigurationError("purpose")
    return fieldname


def authorization_for_owner(owner: CredentialOwner, purpose: str) -> ApiAuthorization:
    """Select one purpose-specific field; never fall back across credential types."""
    fieldname = authorization_field_for_owner(owner, purpose)
    value = owner.values.get(fieldname)
    if not isinstance(value, str) or not value.strip():
        raise CredentialConfigurationError("authorization")
    value = value.strip()
    parts = value.split(None, 1)
    if parts[0].lower() == "basic":
        value = parts[1] if len(parts) == 2 else ""
    token = "".join(value.split())
    if not token:
        raise CredentialConfigurationError("authorization")
    return ApiAuthorization(
        owner.doctype, owner.name, owner.source_kind, purpose, fieldname, "Basic " + token,
    )
