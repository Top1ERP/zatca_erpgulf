"""Synthetic mathematical checks, not SDK/XAdES/CA or authority acceptance."""

import base64
from dataclasses import FrozenInstanceError
from datetime import datetime
import hashlib

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec, utils
from cryptography.x509.oid import NameOID
from lxml import etree
import pytest

from zatca_erpgulf.zatca_erpgulf import local_integrity_evidence as integrity
from zatca_erpgulf.zatca_erpgulf.invoice_hash_transform import HASH_STYLESHEET, transform_invoice_tree
from zatca_erpgulf.zatca_erpgulf.artifact_evidence import ArtifactEvidenceError
from zatca_erpgulf.zatca_erpgulf.tests.test_certificate_evidence import certificate_root, node, signature, find
from zatca_erpgulf.zatca_erpgulf.tests.test_artifact_evidence import xml_bytes


@pytest.fixture
def signed():
    key = ec.generate_private_key(ec.SECP256K1())
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, 'SYNTHETIC-LOCAL-ONLY')])
    certificate = x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(key.public_key()).serial_number(7).not_valid_before(
        datetime(2026, 1, 1)).not_valid_after(datetime(2030, 1, 1)).sign(key, hashes.SHA256())
    root = certificate_root(certificate.public_bytes(serialization.Encoding.DER))
    node(find(signature(root), './ds:SignedInfo'), 'ds', 'SignatureMethod', Algorithm=integrity.SIGNATURE_METHOD)
    def seal(profile=integrity.PREHASHED):
        digest = hashlib.sha256(etree.tostring(transform_invoice_tree(root), method='c14n')).digest()
        find(signature(root), "./ds:SignedInfo/ds:Reference[@Id='invoiceSignedData']/ds:DigestValue").text = base64.b64encode(digest).decode()
        algorithm = utils.Prehashed(hashes.SHA256()) if profile == integrity.PREHASHED else hashes.SHA256()
        find(signature(root), './ds:SignatureValue').text = base64.b64encode(key.sign(digest, ec.ECDSA(algorithm))).decode()
        return xml_bytes(root)
    return root, seal


@pytest.mark.parametrize('profile', [integrity.PREHASHED, integrity.REHASHED])
def test_hash_and_signature_observations_preserve_distinct_profiles_without_trust(signed, profile):
    root, seal = signed
    raw = seal(profile)
    found = integrity.inspect_local_integrity(raw)
    assert found.invoice_digest_matches and found.signature_profile == profile
    assert found.xml_sha256 == hashlib.sha256(raw).hexdigest() and found.profile == integrity.PROFILE
    assert not hasattr(found, 'accepted') and not hasattr(found, 'certificate_trust_verified')
    assert xml_bytes(root) == raw and 'SYNTHETIC' not in repr(found)
    with pytest.raises(FrozenInstanceError):
        found.signature_profile = 'OTHER'


@pytest.mark.parametrize('profile', [integrity.PREHASHED, integrity.REHASHED])
def test_tampered_body_does_not_hide_behind_a_valid_signature_of_the_declared_hash(signed, profile):
    root, seal = signed
    seal(profile)
    find(root, './cbc:Note').text = 'Changed fiscal content after signing'
    found = integrity.inspect_local_integrity(xml_bytes(root))
    assert not found.invoice_digest_matches and found.signature_profile == profile


@pytest.mark.parametrize('fault', ['bad-base64', 'wrong-signature', 'wrong-method', 'duplicate-signature', 'missing-certificate'])
def test_signature_or_structure_failures_never_obtain_a_positive_profile(signed, fault):
    root, seal = signed
    seal()
    sig = signature(root)
    if fault == 'bad-base64':
        find(sig, './ds:SignatureValue').text = 'PRIVATE-INVALID'
    elif fault == 'wrong-signature':
        find(sig, './ds:SignatureValue').text = base64.b64encode(b'0' * 72).decode()
    elif fault == 'wrong-method':
        find(sig, './ds:SignedInfo/ds:SignatureMethod').set('Algorithm', 'PRIVATE-OTHER')
    elif fault == 'duplicate-signature':
        node(root, 'ds', 'Signature')
    else:
        value = find(sig, './ds:KeyInfo/ds:X509Data/ds:X509Certificate')
        value.getparent().remove(value)
    if fault in ('duplicate-signature', 'missing-certificate'):
        with pytest.raises(ArtifactEvidenceError) as caught:
            integrity.inspect_local_integrity(xml_bytes(root))
        assert 'PRIVATE' not in str(caught.value) and caught.value.__context__ is None
    else:
        found = integrity.inspect_local_integrity(xml_bytes(root))
        assert found.invoice_digest_matches and found.signature_profile == integrity.UNVERIFIED


def test_signature_xml_whitespace_does_not_change_the_decoded_value(signed):
    root, seal = signed
    seal()
    value = find(signature(root), './ds:SignatureValue')
    value.text = '\n ' + value.text[:40] + '\r\n\t' + value.text[40:] + ' '
    assert integrity.inspect_local_integrity(xml_bytes(root)).signature_profile == integrity.PREHASHED


@pytest.mark.parametrize('fault', ['qr', 'signature', 'extension'])
def test_excluded_publication_nodes_do_not_change_the_application_invoice_hash(signed, fault):
    root, seal = signed
    raw = seal()
    if fault == 'qr':
        find(root, "./cac:AdditionalDocumentReference[cbc:ID='QR']/cac:Attachment/cbc:EmbeddedDocumentBinaryObject").text = 'OTHER-QR'
    elif fault == 'signature':
        find(signature(root), './ds:SignatureValue').text = 'INVALID'
    else:
        node(find(root, './ext:UBLExtensions/ext:UBLExtension/ext:ExtensionContent'), 'cbc', 'Note', 'EXCLUDED')
    assert integrity.inspect_local_integrity(xml_bytes(root)).invoice_digest_matches
    assert raw != xml_bytes(root)


def test_shared_transform_preserves_the_original_stylesheet_output(signed):
    root, seal = signed
    seal()
    legacy = etree.XSLT(etree.fromstring(HASH_STYLESHEET))(root.getroottree())
    assert etree.tostring(transform_invoice_tree(root), method='c14n') == etree.tostring(legacy, method='c14n')


@pytest.mark.parametrize('raw', [b'PRIVATE-INVALID-XML', b'<!DOCTYPE Invoice [<!ENTITY x SYSTEM "file:///etc/passwd">]><Invoice>&x;</Invoice>'])
def test_unsafe_or_unparseable_input_never_escapes_as_a_private_parser_message(raw):
    with pytest.raises(ArtifactEvidenceError) as caught:
        integrity.inspect_local_integrity(raw)
    assert 'PRIVATE' not in str(caught.value) and caught.value.__context__ is None
