"""The real borrowed submit finalizer refuses an issuer maintenance hold."""

import os
from uuid import uuid4

import pytest

from zatca_erpgulf.zatca_erpgulf import deferred_submission as deferred
from zatca_erpgulf.zatca_erpgulf.tests.test_submission_intent_mariadb import handoff
from zatca_erpgulf.zatca_erpgulf.tests.test_native_provider_mariadb import case, boundary, materials, isolated_server, connections, tables


pytestmark = pytest.mark.skipif(os.environ.get('ZATCA_RUN_ISOLATED_MARIADB') != '1', reason='Fixture-owned Unix SQL only')


@pytest.mark.parametrize('case', [(0, 'company', 'Live', True), (1, 'device', 'Live', True),
    (3, 'linked', 'Background', True), (5, 'linked', 'Background', True)], indirect=True)
def test_existing_erp_parent_work_is_not_committed_when_renewal_pause_blocks_its_finalization(handoff):
    c = handoff; commits = c.database.commits
    # A separate committed pause existed before this ERP transaction. Malformed/
    # unavailable pause proof cannot open issuance; the guard fails closed.
    c.change('UPDATE `tabZATCA Issuing Chain` SET renewal_hold=%s WHERE name=%s', (str(uuid4()), c.identifier))
    c.register()
    c.database.sql('UPDATE `tab'+c.source.doctype+'` SET grand_total=119 WHERE name=%s', (c.source.name,))
    with pytest.raises(deferred.DeferredSubmissionError): c.database.commit()
    assert c.database.commits == commits and not c.built and not c.sent
    c.runtime.enqueue.assert_not_called()
    assert c.rows()[0]['state'] == 'STAGED'
    c.database.rollback()
    assert not c.rows()
