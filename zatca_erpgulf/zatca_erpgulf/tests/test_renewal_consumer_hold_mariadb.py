"""Six issuance entrypoints enforce a persisted renewal hold before new work.

The provider/SQL/transport boundaries are real source. The activation capsule,
ERP/CA/XML inputs and pause locator are synthetic; this is not fleet attestation.
"""

import os
from uuid import uuid4

import pytest

from zatca_erpgulf.zatca_erpgulf import native_provider as provider
from zatca_erpgulf.zatca_erpgulf.dispatch_store import ARTIFACT_FIELDS
from zatca_erpgulf.zatca_erpgulf.tests.test_native_provider_mariadb import (
    case, boundary, materials, isolated_server, connections, tables,
)


pytestmark = pytest.mark.skipif(os.environ.get('ZATCA_RUN_ISOLATED_MARIADB') != '1', reason='Fixture-owned private Unix SQL only')
ENTRIES = tuple((index, kind) for index in range(6) for kind in ('company', 'device', 'linked')
    if not (index in (2, 4) and kind == 'company'))


def hold(c):
    # A nonempty persisted locator is itself a hold. Missing/invalid private
    # pause custody cannot grant issuance, and is not reconstructed by this test.
    with c.connection.cursor() as cursor:
        cursor.execute('UPDATE `tabZATCA Issuing Chain` SET renewal_hold=%s WHERE name=%s',
            (str(uuid4()), c.identifier))
    c.connection.commit()


def originals(c):
    return c.database.sql('SELECT ' + ','.join(ARTIFACT_FIELDS) + ',artifact_ciphertext FROM `tabZATCA Issuance` '
        'WHERE chain=%s ORDER BY name', (c.identifier,), as_dict=True)


@pytest.mark.parametrize('case', [(index, kind, 'Live', True) for index, kind in ENTRIES], indirect=True)
def test_six_entries_hold_before_building_or_transport_and_never_allocate_a_new_counter(case):
    c = case
    hold(c)
    commits = c.database.commits
    with pytest.raises(provider.NativeProviderError) as caught:
        c.run()
    assert caught.value.code == 'dispatch_chain_renewal_hold'
    assert not c.built and not c.sent and not originals(c) and c.head() == '0'
    assert c.database.commits == commits
    c.adapter.send.assert_not_called()
    c.b.request.assert_not_called()


@pytest.mark.parametrize('case', [(index, kind, 'Batches', True) for index, kind in ENTRIES], indirect=True)
def test_manual_dispatch_of_a_prepared_original_cannot_cross_the_renewal_hold(case):
    c = case
    assert c.run()['status'] == 'PREPARED'
    saved = originals(c)
    hold(c)
    commits = c.database.commits
    with pytest.raises(provider.NativeProviderError) as caught:
        provider.maybe_process_native_invoice(c.source.doctype, c.source.name,
            runtime=c.runtime, translate=str, intent='manual',
            build=lambda source: pytest.fail('A retained original must not be rebuilt'))
    assert caught.value.code == 'dispatch_chain_renewal_hold'
    assert originals(c) == saved and len(c.built) == 1 and not c.sent and c.head() == '1'
    assert c.database.commits == commits
    c.adapter.send.assert_not_called()
    c.b.request.assert_not_called()


@pytest.mark.parametrize('case', [(index, kind, 'Live', True) for index, kind in ENTRIES], indirect=True)
def test_an_accepted_original_remains_readable_without_new_http_during_renewal(case):
    c = case
    first = c.run()
    assert first['accepted']
    saved = originals(c)
    hold(c)
    again = c.run()
    assert again['accepted'] and again['reused']
    assert originals(c) == saved and len(c.built) == len(c.sent) == 1 and c.head() == '1'
    c.b.request.assert_not_called()
