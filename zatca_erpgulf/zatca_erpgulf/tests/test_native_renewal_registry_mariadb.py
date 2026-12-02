"""Historical renewal material remains native on fixture-owned Unix SQL.

Real saved renewal/activation services produce inactive and superseded epochs;
the ERP/CA/receipt/XML inputs are synthetic. No authority or installed site runs.
"""

import base64
from datetime import timezone
import os
from types import SimpleNamespace
from uuid import uuid4

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec
import hashlib
import pytest

from zatca_erpgulf.zatca_erpgulf import native_owner_registry as registry
from zatca_erpgulf.zatca_erpgulf import native_owner_guard as guard, native_preparation
from zatca_erpgulf.zatca_erpgulf.credential_material import CredentialOwner
from zatca_erpgulf.zatca_erpgulf.issuing_attempt import ACTIVE, IssuingAttemptError
from zatca_erpgulf.zatca_erpgulf.native_onboarding import NativeOnboardingError
from zatca_erpgulf.zatca_erpgulf.native_renewal import prepare_renewal
from zatca_erpgulf.zatca_erpgulf.renewal_exchange import RenewalExchangeStore
from zatca_erpgulf.zatca_erpgulf.worker_transaction import owned_worker_transaction
from zatca_erpgulf.zatca_erpgulf.tests.test_credential_selection import Document
from zatca_erpgulf.zatca_erpgulf.tests.test_renewal_activation_mariadb import ready, final_ready
from zatca_erpgulf.zatca_erpgulf.tests.test_renewal_readiness_mariadb import issuer, original
from zatca_erpgulf.zatca_erpgulf.tests.test_renewal_pause_mariadb import prepared, chain
from zatca_erpgulf.zatca_erpgulf.tests.test_native_renewal_mariadb import active
from zatca_erpgulf.zatca_erpgulf.tests.test_native_enrollment_mariadb import flow
from zatca_erpgulf.zatca_erpgulf.tests.test_native_onboarding_mariadb import target, boundary, materials, connections, isolated_server, tables


pytestmark = pytest.mark.skipif(os.environ.get('ZATCA_RUN_ISOLATED_MARIADB') != '1', reason='Fixture-owned private Unix SQL only')
FIELDS = ('custom_private_key', 'custom_public_key', 'custom_csr_data', 'custom_certificate',
    'custom_certficate', 'custom_basic_auth_from_csid', 'custom_basic_auth_from_production', 'custom_final_auth_csid')


@pytest.fixture
def registry_epoch(ready, request):
    t = ready
    stage = getattr(request, 'param', 'historical')
    with owned_worker_transaction(t.runtime) as owner:
        store = RenewalExchangeStore(owner)
        _preparation, material, _pause, _row = store._context(t.pending.record_id, paused_head=True)
        issued, reused = store.admit_renewal_response(t.pending.record_id,
            observed_at=owner.utc_now().replace(tzinfo=timezone.utc))
        assert reused
        public = serialization.load_pem_private_key(material.private_key.encode(), password=None).public_key()
        values = dict(custom_private_key=material.private_key,
            custom_public_key=public.public_bytes(serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo).decode(),
            custom_csr_data=base64.b64encode(material.csr).decode(),
            custom_certificate=issued.certificate_text, custom_certficate=issued.certificate_text,
            custom_basic_auth_from_csid=issued.authorization,
            custom_basic_auth_from_production=issued.authorization, custom_final_auth_csid=issued.authorization)
    candidate = t.candidate()
    if stage == 'historical':
        t.activate()
        t.chain_id = candidate['record_id']
        t.pending = prepare_renewal(t.chain_id, 'Synthetic registry second renewal.', runtime=t.runtime)
        original(t)
        final_ready(t)
        t.activate()
    assert stage in ('candidate', 'historical')
    saved = t.database.sql('SELECT active,onboarding_header,native_unit_id,registration_kind,public_key_sha256 '
        'FROM `tabZATCA Issuing Chain` WHERE name=%s', (candidate['record_id'],), as_dict=True)[0]
    assert saved['active'] == 0 and saved['onboarding_header'] is None
    assert saved['native_unit_id'] and saved['registration_kind'] == 'RENEWED_CSID'
    # Reproduce the former false negative, without modifying the stored row.
    assert not t.database.sql('SELECT name FROM `tabZATCA Issuing Chain` WHERE public_key_sha256=%s '
        'AND (onboarding_header IS NOT NULL OR active=1)', (saved['public_key_sha256'],), as_dict=True)
    t.copied_values = values
    t.registry_id = candidate['record_id']
    t.copy = lambda field: Document(doctype='Company', name='UNMARKED-SYNTHETIC-COPY', **{field: values[field]})
    return t


@pytest.mark.parametrize('target', ['company', 'device'], indirect=True)
@pytest.mark.parametrize('registry_epoch', ['candidate', 'historical'], indirect=True)
@pytest.mark.parametrize('field', FIELDS)
def test_each_material_alias_recognizes_inactive_and_superseded_renewal_epochs(registry_epoch, field):
    t = registry_epoch
    copied = t.copy(field)
    assert copied.get('custom_zatca_native_chain') is None
    assert registry.has_registered_native_material(t.runtime, copied)
    with pytest.raises(NativeOnboardingError, match='native_onboarding_service_required'):
        guard.reject_legacy_owner_credentials(t.runtime, copied)
    t.b.request.assert_not_called()


@pytest.mark.parametrize('locator', ['native_unit_id', 'registration_kind'])
def test_partial_lineage_locator_loss_still_holds_material_instead_of_granting_legacy(registry_epoch, locator):
    t = registry_epoch
    with t.connection.cursor() as cursor:
        cursor.execute('UPDATE `tabZATCA Issuing Chain` SET `' + locator + '`=NULL WHERE name=%s', (t.registry_id,))
    t.connection.commit()
    assert registry.has_registered_native_material(t.runtime, t.copy('custom_private_key'))


@pytest.mark.parametrize('registry_epoch', ['candidate', 'historical'], indirect=True)
def test_historical_certificate_cannot_enter_legacy_preparation_without_an_owner_marker(registry_epoch):
    # The direct production guard reads its execution scope and the real SQL
    # registry; it does not receive a caller-supplied registry result.
    t = registry_epoch
    owner = CredentialOwner(t.b.company.name, 'Company', 'UNMARKED-SYNTHETIC-COPY',
        'company', {'custom_private_key': t.copied_values['custom_private_key']})
    token = ACTIVE.set(SimpleNamespace(purpose='production', owner=owner,
        company=t.runtime.get_doc('Company', t.b.company.name), transport_started=False))
    try:
        with pytest.raises(IssuingAttemptError, match='issuer settings') as caught:
            native_preparation.reject_legacy_native_preparation(Document(doctype='Sales Invoice', name='UNISSUED'), t.runtime)
        assert caught.value.code == 'native_dispatch_required'
    finally:
        ACTIVE.reset(token)
    t.b.request.assert_not_called()


def test_an_inactive_flat_legacy_proposal_does_not_claim_native_material(ready):
    t = ready
    key = ec.generate_private_key(ec.SECP256K1())
    identifier = str(uuid4())
    fingerprint = hashlib.sha256(key.public_key().public_bytes(serialization.Encoding.DER,
        serialization.PublicFormat.SubjectPublicKeyInfo)).hexdigest()
    copied = Document(doctype='Company', name='SYNTHETIC-UNREGISTERED-LEGACY',
        custom_private_key=key.private_bytes(serialization.Encoding.PEM,
            serialization.PrivateFormat.PKCS8, serialization.NoEncryption()).decode())
    try:
        with t.connection.cursor() as cursor:
            cursor.execute('INSERT INTO `tabZATCA Issuing Chain` '
                '(name,record_id,public_key_sha256,registration_kind,active) VALUES (%s,%s,%s,%s,0)',
                (identifier, identifier, fingerprint, 'LEGACY_REVIEWED'))
        t.connection.commit()
        assert not registry.has_registered_native_material(t.runtime, copied)
    finally:
        with t.connection.cursor() as cursor:
            cursor.execute('DELETE FROM `tabZATCA Issuing Chain` WHERE name=%s', (identifier,))
        t.connection.commit()


@pytest.mark.parametrize('copy_owner', [False, True])
@pytest.mark.parametrize('rollout', [0, 1])
def test_native_current_or_copied_historical_owner_cannot_enter_legacy_seeding(registry_epoch, monkeypatch, copy_owner, rollout):
    from zatca_erpgulf.zatca_erpgulf import icv
    t = registry_epoch
    name = 'SYNTHETIC-COPIED-SEED-' + str(uuid4()) if copy_owner else t.b.company.name
    if copy_owner:
        with t.connection.cursor() as cursor:
            cursor.execute('INSERT INTO `tabCompany` (name,custom_private_key) VALUES (%s,%s)',
                (name, t.copied_values['custom_private_key']))
        t.connection.commit()
    t.runtime.conf['zatca_native_dispatch'] = rollout
    monkeypatch.setattr(icv, 'frappe', t.runtime)
    monkeypatch.setattr(icv, '_', str)
    def fail(message, *, exc):
        raise exc
    t.runtime.throw = fail
    before = t.database.sql('SELECT COUNT(*) AS n FROM `tabZATCA ICV Counter`', as_dict=True)[0]['n']
    try:
        with pytest.raises(icv.LegacyCounterError) as caught:
            icv.seed_company_counter(name, 200)
        assert caught.value.code == 'legacy_icv_native_seed'
        assert t.database.sql('SELECT COUNT(*) AS n FROM `tabZATCA ICV Counter`', as_dict=True)[0]['n'] == before
        t.b.request.assert_not_called()
    finally:
        if copy_owner:
            with t.connection.cursor() as cursor:
                cursor.execute('DELETE FROM `tabCompany` WHERE name=%s', (name,))
            t.connection.commit()
