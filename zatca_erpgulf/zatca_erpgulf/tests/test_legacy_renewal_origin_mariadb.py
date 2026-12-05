"""Legacy-origin candidate/readers, with the real delivery gate kept separate.

Actual reviewed-prefix activation and renewal custody run on private Unix SQL.
The first successor-reader fixture ONLY substitutes the delivery-census result,
after asserting real activation refuses the unresolved legacy prefix. Later
renewed predecessors use their actual native census and retained paused counter.
The first sealed transition is not evidence that full legacy renewal is complete.
No transport, installed ERP, authority certificate or acceptance is used.
"""

import base64
from datetime import timezone
import json
import os
from types import SimpleNamespace

from cryptography import x509
from cryptography.x509.oid import NameOID
import pytest

from zatca_erpgulf.zatca_erpgulf import renewal_activation as activation
from zatca_erpgulf.zatca_erpgulf import legacy_epoch_proof
from zatca_erpgulf.zatca_erpgulf.dispatch_store import DispatchStore, DispatchStoreError
from zatca_erpgulf.zatca_erpgulf.dispatch_record_codec import DispatchRecordError
from zatca_erpgulf.zatca_erpgulf.epoch_activation import active_epoch_proof
from zatca_erpgulf.zatca_erpgulf.invoice_xml_core import INITIAL_PREVIOUS_HASH
from zatca_erpgulf.zatca_erpgulf.native_dispatch import read_retained_invoice
from zatca_erpgulf.zatca_erpgulf.native_renewal import prepare_renewal, NativeRenewalError
from zatca_erpgulf.zatca_erpgulf.native_transport import NativeResponse
from zatca_erpgulf.zatca_erpgulf.renewal_exchange import RenewalExchangeStore
from zatca_erpgulf.zatca_erpgulf.renewal_pause import transition_local_pause
from zatca_erpgulf.zatca_erpgulf.worker_transaction import owned_worker_transaction
from zatca_erpgulf.zatca_erpgulf.tests.test_legacy_epoch_proof_mariadb import (
    continuity, boundary, materials, connections, isolated_server, tables,
)
from zatca_erpgulf.zatca_erpgulf.tests.test_renewal_source_company_mariadb import configure
from zatca_erpgulf.zatca_erpgulf.tests.test_onboarding_response import issued_body


pytestmark = pytest.mark.skipif(os.environ.get('ZATCA_RUN_ISOLATED_MARIADB') != '1',
    reason='Fixture-owned Unix SQL only')
REASON = 'Synthetic successor reader qualification; legacy delivery is not closed.'


def repository(owner):
    return DispatchStore(owner.database, storage_namespace=owner.storage_namespace,
        cipher=owner.cipher, owner_check=owner.owner_current)


def row(t, identifier):
    return t.database.sql('SELECT * FROM `tabZATCA Issuing Chain` WHERE name=%s', (identifier,), as_dict=True)[0]


def candidate(t, old_id):
    """Use direct internal custody as other CA fixtures do; no sender is called."""
    configure(t)
    pending = prepare_renewal(old_id, REASON, runtime=t.runtime)
    transition_local_pause(pending.record_id, 'pause', runtime=t.runtime, translate=str)
    old_material = t.runtime.get_doc(t.selected.doctype, t.selected.name)
    leaf = x509.load_der_x509_certificate(base64.b64decode(old_material.custom_certificate, validate=True))
    names = leaf.extensions.get_extension_for_class(x509.SubjectAlternativeName).value.get_values_for_type(x509.DirectoryName)
    serial = next(a.value for name in names for a in name.get_attributes_for_oid(NameOID.SURNAME))
    with owned_worker_transaction(t.runtime) as owner:
        request, _body = RenewalExchangeStore(owner).reserve_renewal(pending.record_id,
            actor=owner.actor, occurred_at=owner.utc_now())
        owner.commit()
    csr = x509.load_pem_x509_csr(base64.b64decode(pending.csr_data))
    response = NativeResponse(200, 'SYNTHETIC-ONLY', issued_body(csr, serial=serial))
    with owned_worker_transaction(t.runtime) as owner:
        RenewalExchangeStore(owner).retain_renewal_response(pending.record_id, request['record_id'],
            request['fence_token'], response)
        owner.commit()
    with owned_worker_transaction(t.runtime) as owner:
        RenewalExchangeStore(owner).admit_renewal_response(pending.record_id,
            observed_at=owner.utc_now().replace(tzinfo=timezone.utc))
        owner.commit()
    successor = t.database.sql('SELECT name FROM `tabZATCA Issuing Chain` WHERE previous_epoch_chain=%s',
        (old_id,), as_dict=True)
    assert len(successor) == 1
    return pending.record_id, successor[0]['name']


def synthetic_reader_transition(t, old_id, monkeypatch):
    """Substitute only the unresolved initial legacy census, never later epochs."""
    pending, successor = candidate(t, old_id)
    before = row(t, old_id); inactive = row(t, successor); commits = t.database.commits
    legacy = before['registration_kind'] == 'LEGACY_REVIEWED'
    if legacy:
        with pytest.raises(NativeRenewalError) as caught:
            activation.activate_renewal_epoch(pending, REASON, runtime=t.runtime, translate=str)
        assert caught.value.code == 'renewal_activation_legacy_history'
        assert row(t, old_id) == before and row(t, successor) == inactive and t.database.commits == commits
    # The prefix fixture has only observed owner columns. Its generic metadata
    # claims every field exists, including absent optional credential aliases.
    # Reflect actual fixture columns for credential writes; do not weaken the
    # production metadata/capacity guard or alter the private SQL schema.
    metadata = t.runtime.get_meta
    columns = {dt: {r['field'] for r in t.database.sql('SELECT COLUMN_NAME AS field FROM information_schema.columns '
        'WHERE table_schema=DATABASE() AND table_name=%s', ('tab'+dt,), as_dict=True)}
        for dt in ('Company', 'ZATCA Multiple Setting')}
    def actual_metadata(dt):
        if dt not in columns: return metadata(dt)
        fields = columns[dt]
        return SimpleNamespace(get_field=lambda name: SimpleNamespace(fieldtype='Long Text') if name in fields else None,
            has_field=lambda name: name in fields, get_table_fields=lambda: [])
    t.runtime.get_meta = actual_metadata
    def fixture_delivery(owner, runtime, target, store, chain, preparation):
        return dict(originals=chain['last_icv'], requests='0', inventory_sha256='a'*64,
            chain_version=chain['state_version'], scope='LOCKED_NATIVE_CUSTODY_V2',
            corrected_rejections_closed='0', dispositions_sha256='b'*64)
    try:
        if legacy:
            with monkeypatch.context() as patch:
                patch.setattr(activation, 'require_native_delivery_closure', fixture_delivery)
                value = activation.activate_renewal_epoch(pending, REASON, runtime=t.runtime, translate=str)
        else:
            # The current renewed epoch has no unresolved native originals.
            # Its authenticated historical paused counter is no permanent hold.
            # Keep the actual census; this does not retroactively qualify the
            # earlier synthetic legacy transition used by this reader fixture.
            value = activation.activate_renewal_epoch(pending, REASON, runtime=t.runtime, translate=str)
    except NativeRenewalError as error:
        pytest.fail(error.code, pytrace=False)
    assert value['active'] and not value['reused']
    assert row(t, old_id)['last_icv'] == before['last_icv']
    assert row(t, old_id)['previous_hash'] == before['previous_hash']
    return successor


@pytest.mark.parametrize('continuity', [(kind, index, 3, source, 'owned')
    for kind, index in [('company', 0), ('device', 2), ('linked', 1)] for source in ('sales', 'pos')], indirect=True)
def test_retained_renewal_response_can_register_a_legacy_unit_successor_but_cannot_activate_it(continuity):
    t = continuity; old_id = t.review_id; pending, successor = candidate(t, old_id)
    before = row(t, old_id); inactive = row(t, successor); commits = t.database.commits
    assert inactive['native_unit_id'] == old_id and inactive['epoch_number'] == 2
    assert inactive['last_icv'] == '0' and inactive['previous_hash'] is None and not inactive['active']
    with pytest.raises(NativeRenewalError) as caught:
        activation.activate_renewal_epoch(pending, REASON, runtime=t.runtime, translate=str)
    assert caught.value.code == 'renewal_activation_legacy_history'
    assert row(t, old_id) == before and row(t, successor) == inactive and t.database.commits == commits
    t.b.request.assert_not_called()


@pytest.mark.parametrize('continuity', [(kind, index, 3, source, 'owned')
    for kind, index in [('company', 0), ('device', 2), ('linked', 1)] for source in ('sales', 'pos')], indirect=True)
def test_successor_reader_keeps_legacy_identity_and_retired_positive_prefix_then_issues_one(continuity, monkeypatch):
    t = continuity; old_id = t.review_id; old = row(t, old_id)
    successor = synthetic_reader_transition(t, old_id, monkeypatch)
    with owned_worker_transaction(t.runtime) as owner:
        store = repository(owner); held = store.lock_active_chain(old['owner_key'])
        proof = active_epoch_proof(store, held)
        retired = store.lock_recorded_chain(old_id, old['owner_key'])
        legacy = legacy_epoch_proof.open_activation(store, retired)
        assert proof['epoch_number'] == 2 and proof['seed_icv'] == '0'
        assert legacy['seed_icv'] == '3' and retired['active'] == 0
        with pytest.raises(DispatchStoreError): store._require_active(retired)
    source = t.fresh(); t.prepare(source)
    artifact = read_retained_invoice(source.doctype, source.name, runtime=t.runtime)
    assert artifact.icv == '1' and not artifact.accepted
    current = row(t, successor)
    assert current['native_unit_id'] == old_id and current['previous_epoch_chain'] == old_id
    assert row(t, old_id)['last_icv'] == old['last_icv']
    assert row(t, old_id)['previous_hash'] == old['previous_hash']
    assert json.loads(current['activation_header'])['seed_pih'] == INITIAL_PREVIOUS_HASH
    t.b.request.assert_not_called()


@pytest.mark.parametrize('continuity', [('company', 0, 3, 'sales', 'owned')], indirect=True)
def test_epoch_three_keeps_legacy_unit_and_checks_its_immediate_renewed_parent(continuity, monkeypatch):
    t = continuity; second = synthetic_reader_transition(t, t.review_id, monkeypatch)
    third = synthetic_reader_transition(t, second, monkeypatch)
    with owned_worker_transaction(t.runtime) as owner:
        store = repository(owner); active = store.lock_active_chain(row(t, third)['owner_key'])
        proof = active_epoch_proof(store, active)
        assert proof['epoch_number'] == 3 and proof['unit_id'] == t.review_id
    assert row(t, second)['active'] == 0 and row(t, third)['last_icv'] == '0'
    assert t.runtime.get_doc(t.counter.doctype, t.counter.name).last_issued_icv == '3'


@pytest.mark.parametrize('continuity', [('company', 0, 1, 'sales', 'paused')], indirect=True)
def test_successor_preserves_first_unit_when_the_activated_legacy_review_is_a_later_proposal(continuity, monkeypatch):
    t = continuity; unit_id = t.review_id
    original = json.loads(row(t, unit_id)['registration_header'])
    t.review(expected_xml_sha256=original['xml_sha256'], history_review_id=unit_id,
        history_page_after='0', legacy_allocation_operation='resume')
    newer = t.review(expected_xml_sha256=original['xml_sha256'], reason=REASON, supersedes_review_id=unit_id)
    def operation(**options):
        return t.review(expected_xml_sha256=original['xml_sha256'], reason=REASON,
            history_review_id=newer.record_id, history_page_after='0', **options)
    assert operation(legacy_unit_mapping=True).unit_mapping.unit_id == unit_id
    operation(history_capture=True); operation(history_audit=True)
    held = operation(legacy_allocation_operation='pause').allocation_hold
    assert operation(legacy_epoch_activation=True).active
    t.review_id = newer.record_id; t.hold_id = held.hold_id
    successor = synthetic_reader_transition(t, newer.record_id, monkeypatch)
    assert row(t, successor)['native_unit_id'] == unit_id
    assert row(t, successor)['previous_epoch_chain'] == newer.record_id
    assert unit_id != newer.record_id != successor
    with owned_worker_transaction(t.runtime) as owner:
        store = repository(owner); selected = store.lock_active_chain(row(t, successor)['owner_key'])
        assert active_epoch_proof(store, selected)['unit_id'] == unit_id


@pytest.mark.parametrize('continuity', [('company', 0, 3, 'sales', 'owned')], indirect=True)
@pytest.mark.parametrize('fault', ['parent-proof', 'parent-review', 'parent-audit', 'parent-pause',
    'parent-counter', 'unit-domain', 'unit-selector', 'unit-header', 'parent-unit-digest'])
def test_retired_legacy_or_unit_evidence_drift_cannot_grant_new_epoch_admission(continuity, monkeypatch, fault):
    t = continuity; successor = synthetic_reader_transition(t, t.review_id, monkeypatch)
    with t.connection.cursor() as cursor:
        if fault == 'parent-counter':
            cursor.execute('UPDATE `tabZATCA ICV Counter` SET active=1 WHERE name=%s', (t.counter.name,))
        elif fault == 'parent-pause':
            cursor.execute('UPDATE `tabZATCA Legacy Allocation Hold` SET pause_ciphertext=%s WHERE name=%s',
                ('v1.PRIVATE', t.hold_id))
        elif fault.startswith('unit-'):
            field, value = {'unit-domain': ('identity_ciphertext', 'v1.PRIVATE'),
                'unit-selector': ('active_epoch_id', t.review_id), 'unit-header': ('identity_header', '{}')}[fault]
            cursor.execute('UPDATE `tabZATCA EGS Unit` SET `'+field+'`=%s WHERE name=%s', (value, t.review_id))
        elif fault == 'parent-unit-digest':
            # A different well-shaped parent header cannot be substituted under
            # the successor's exact immutable parent-header digest.
            header = json.loads(row(t, t.review_id)['activation_header'])
            header['unit_header_sha256'] = 'e'*64
            encoded = legacy_epoch_proof.validate_activation(header)
            cursor.execute('UPDATE `tabZATCA Issuing Chain` SET activation_header=%s WHERE name=%s',
                (encoded.decode(), t.review_id))
        else:
            field = {'parent-proof': 'activation_ciphertext', 'parent-review': 'registration_header',
                'parent-audit': 'legacy_audit_ciphertext'}[fault]
            cursor.execute('UPDATE `tabZATCA Issuing Chain` SET `'+field+'`=%s WHERE name=%s', ('v1.PRIVATE', t.review_id))
    t.connection.commit(); commits = t.database.commits; before = row(t, successor)
    with pytest.raises((DispatchStoreError, DispatchRecordError)):
        with owned_worker_transaction(t.runtime) as owner:
            repository(owner).lock_active_chain(before['owner_key'])
    assert row(t, successor) == before and t.database.commits == commits
    t.b.request.assert_not_called()
