"""Retained428/Final activation, using synthetic CA/check XML and private SQL.

No authority request, installed site or actual dummy-company rehearsal.
"""

import os
from datetime import datetime, timezone

import pytest

from zatca_erpgulf.zatca_erpgulf.renewal_activation import activate_renewal_epoch
from zatca_erpgulf.zatca_erpgulf.api_routing import resolve_api_route
from zatca_erpgulf.zatca_erpgulf.credential_material import CredentialOwner, NATIVE_CREDENTIAL_FIELDS
from zatca_erpgulf.zatca_erpgulf.credential_settings import _certificate_for_owner
from zatca_erpgulf.zatca_erpgulf.credential_snapshot import CredentialSnapshot
from zatca_erpgulf.zatca_erpgulf.tests.test_renewal_followup_mariadb import (
    followup, paused, prepared, chain, flow, target, functionality, ccsid_after,
    boundary, materials, connections, isolated_server, tables,
)
from zatca_erpgulf.zatca_erpgulf.tests.test_native_renewal_mariadb import active as nonzero_active


pytestmark = pytest.mark.skipif(os.environ.get('ZATCA_RUN_ISOLATED_MARIADB') != '1', reason='Fixture-owned private Unix SQL only')


@pytest.fixture
def active(flow):
    t = nonzero_active.__wrapped__(flow)
    # The parent fixture explicitly seeds27 as a synthetic history input. This
    # variant starts from its actual empty first epoch before pause/renewal.
    with t.connection.cursor() as cursor:
        cursor.execute('UPDATE `tabZATCA Issuing Chain` SET last_icv=%s WHERE name=%s', ('0', t.chain_id))
    t.connection.commit()
    return t


@pytest.mark.parametrize('target', ['company', 'device'], indirect=True)
@pytest.mark.parametrize('functionality', ['1000', '0100', '1100'])
def test_428_final_activates_only_its_bound_pending_key_and_clears_the_unique_slot(followup):
    t = followup
    t.complete()
    request, _body = t.final()
    t.capture(request, t.production())
    t.review()
    result = activate_renewal_epoch(t.pending.record_id, 'Synthetic428 local transition.', runtime=t.runtime, translate=str)
    assert result['active'] and not result['reused'] and result['last_icv'] == '0'
    current = t.runtime.get_doc(t.selected.doctype, t.selected.name)
    assert current.custom_private_key != t.old_values['custom_private_key']
    assert current.custom_basic_auth_from_csid != t.old_values['custom_basic_auth_from_csid']
    assert current.custom_zatca_native_chain == result['chain_id']
    # Exercise the existing generic alias reader and actual purpose material
    # constructor, rather than checking only the active SQL selector.
    owner = CredentialOwner(t.b.company.name, current.doctype, current.name,
        'company' if current.doctype == 'Company' else 'multiple_setting',
        {key: current.get(key) for key in NATIVE_CREDENTIAL_FIELDS})
    certificate = _certificate_for_owner(owner)
    snapshot = CredentialSnapshot(owner, resolve_api_route(vars(t.b.company), 'invoices/reporting/single'),
        certificate, datetime.now(timezone.utc))
    assert snapshot.public_key_sha256 != t.database.sql('SELECT public_key_sha256 FROM `tabZATCA Issuing Chain` '
        'WHERE name=%s', (t.chain_id,), as_dict=True)[0]['public_key_sha256']
    assert t.renewals()[0]['state'] == 'ACTIVATED_LOCAL' and t.renewals()[0]['pending_owner_key'] is None
    assert activate_renewal_epoch(t.pending.record_id, 'Synthetic428 local transition.', runtime=t.runtime, translate=str)['reused']
    assert chain(t)['active'] == 0 and chain(t)['last_icv'] == '0'
    t.b.request.assert_not_called()
