"""In-memory renewal samples signed only with retained pending material.

The owned coordinator authorizes current saved records and supplies a protected
context/address. These functions do not commit, allocate fiscal ICV, create ERP
documents/files, replace current credentials or grant authority to send.
"""

from dataclasses import replace
from functools import partial
import json
import base64
from types import MappingProxyType

from .credential_material import CredentialOwner
from .credential_snapshot import CredentialSnapshot
from .native_renewal import NativeRenewalError
from .renewal_custody import sha256
from .renewal_followup import RenewalComplianceContext, STEP_CLASSIFICATION
from .signed_xml_pipeline import SigningTools


def pending_snapshot(context, route, *, observed_at):
    if type(context) is not RenewalComplianceContext or route.endpoint != 'compliance/invoices':
        raise NativeRenewalError('renewal_sample_context')
    root = context.preparation
    if (
        route.environment != root['environment'] or route.required_credential != 'compliance'
        or sha256(route.url.removesuffix('/' + route.endpoint).encode()) != root['base_url_sha256']
    ):
        raise NativeRenewalError('renewal_sample_route')
    kind = 'multiple_setting' if root['owner_doctype'] == 'ZATCA Multiple Setting' else (
        'company' if root['owner_name'] == root['company'] else 'linked_company'
    )
    values = MappingProxyType(dict(
        custom_private_key=context.material.private_key,
        custom_basic_auth_from_csid=context.issued.authorization,
    ))
    owner = CredentialOwner(root['company'], root['owner_doctype'], root['owner_name'], kind, values)
    material = CredentialSnapshot(owner, route, context.issued.certificate_text, observed_at)
    if (
        material.public_key_sha256 != root['new_public_key_sha256']
        or material.certificate_der_sha256 != context.requirements.manifest.certificate_der_sha256
    ):
        raise NativeRenewalError('renewal_sample_material')
    return material


def snapshot_tools(material):
    """Bind material explicitly; do not override a global/current issuer scope."""
    from . import sign_invoice_first as signing
    if type(material) is not CredentialSnapshot or material.route.required_credential != 'compliance':
        raise NativeRenewalError('renewal_sample_snapshot')
    if signing.digital_signature is not signing._CANONICAL_DIGITAL_SIGNATURE:
        raise NativeRenewalError('renewal_sample_signer_extension_review')
    tools = SigningTools.from_namespace(vars(signing))
    return replace(tools, **{
        name: partial(getattr(signing, name), _snapshot=material)
        for name in (
            'digital_signature', 'extract_certificate_details', 'certificate_hash',
            'signxml_modify', 'populate_the_ubl_extensions_output', 'generate_tlv_xml',
        )
    })


def build_pending_sample(company, context, step, *, route, observed_at, address):
    """Reuse the canonical automatic UBL and stabilization pipeline unchanged."""
    from .sign_invoice import _build_onboarding_invoice_xml, _sign_onboarding_xml
    if step not in context.requirements.required_steps or company.name != context.preparation['company']:
        raise NativeRenewalError('renewal_sample_source')
    material = pending_snapshot(context, route, observed_at=observed_at)
    identifier, xml = _build_onboarding_invoice_xml(
        company, STEP_CLASSIFICATION[step][0], issue_instant=observed_at, address=address,
    )
    signed = _sign_onboarding_xml(xml, company, tools=snapshot_tools(material))
    return json.dumps(dict(
        uuid=identifier, invoiceHash=signed.encoded_hash,
        invoice=base64.b64encode(signed.xml.encode()).decode(),
    ), sort_keys=True, separators=(',', ':')).encode()
