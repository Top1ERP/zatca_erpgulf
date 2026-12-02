"""Local mathematical observations over exact retained XML; never acceptance.

Recompute the existing application's invoice-digest profile and distinguish two
ECDSA encodings over the declared digest. Neither profile grants SDK, XAdES,
SignedProperties, QR, taxpayer, certificate-path, revocation or authority trust.
No key lookup, source mutation, signing, file, database or transport occurs.
"""

import base64
from dataclasses import dataclass
import hashlib
import re

from cryptography.exceptions import InvalidSignature, UnsupportedAlgorithm
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec, utils
from lxml import etree

from .artifact_evidence import ArtifactEvidenceError, inspect_invoice_artifact, parse_diagnostic_xml
from .certificate_evidence import CERTIFICATE_NS, SIGNATURE_PATH, _embedded_certificate_material
from .invoice_hash_transform import transform_invoice_tree


PROFILE = 'APP_C14N1_WITH_COMMENTS_ECDSA_V1'
PREHASHED = 'ECDSA_PREHASHED_SHA256'
REHASHED = 'ECDSA_SHA256_OF_DIGEST'
UNVERIFIED = 'UNVERIFIED'
SIGNATURE_METHOD = 'http://www.w3.org/2001/04/xmldsig-more#ecdsa-sha256'


@dataclass(frozen=True)
class LocalIntegrityEvidence:
    xml_sha256: str
    invoice_digest_matches: bool
    signature_profile: str
    profile: str = PROFILE


def _one(parent, path):
    nodes = parent.xpath(path, namespaces=CERTIFICATE_NS)
    if len(nodes) != 1:
        raise ArtifactEvidenceError('local_integrity_signature_shape')
    return nodes[0]


def inspect_local_integrity(content):
    """Return bounded hash/signature observations with static error context."""
    code = None
    try:
        return _inspect_local_integrity(content)
    except ArtifactEvidenceError as error:
        code = error.code
    # Private parser/resource diagnostics must not remain in exception context.
    raise ArtifactEvidenceError(code)


def _inspect_local_integrity(content):
    """Verify arithmetic against a declared hash, without endorsing its profile.

    A valid signature over a declared digest can coexist with a changed body;
    keep those observations separate. The rehash profile is only a compatibility
    observation of older producer behavior, not a compliant-signature decision.
    """
    observed = inspect_invoice_artifact(content)
    root = parse_diagnostic_xml(content)
    transformed = transform_invoice_tree(root)
    canonical = etree.tostring(transformed, method='c14n', with_comments=True)
    calculated = base64.b64encode(hashlib.sha256(canonical).digest()).decode('ascii')
    certificate, _der, _text = _embedded_certificate_material(content)
    signature = _one(root, SIGNATURE_PATH)
    method = _one(signature, './ds:SignedInfo/ds:SignatureMethod')
    value = _one(signature, './ds:SignatureValue')
    result = UNVERIFIED
    try:
        if len(method) or method.get('Algorithm') != SIGNATURE_METHOD or len(value):
            raise ValueError
        encoded = value.text
        if type(encoded) is not str or len(encoded) > 1024:
            raise ValueError
        raw = base64.b64decode(re.sub(r'[ \t\r\n]', '', encoded), validate=True)
        digest = base64.b64decode(observed.invoice_digest, validate=True)
        key = certificate.public_key()
        if (len(digest) != 32 or not 8 <= len(raw) <= 144
                or not isinstance(key, ec.EllipticCurvePublicKey) or key.curve.name != 'secp256k1'):
            raise ValueError
        for label, algorithm in ((PREHASHED, utils.Prehashed(hashes.SHA256())), (REHASHED, hashes.SHA256())):
            try:
                key.verify(raw, digest, ec.ECDSA(algorithm))
            except InvalidSignature:
                continue
            result = label
            break
    except (ValueError, TypeError, UnsupportedAlgorithm):
        pass
    return LocalIntegrityEvidence(observed.file_sha256, calculated == observed.invoice_digest, result)
