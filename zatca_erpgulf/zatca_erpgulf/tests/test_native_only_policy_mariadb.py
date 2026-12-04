"""Controlled native-only entry adoption with real custody and intercepted wire.

Temporary fixture-owned SQL and synthetic activation/ERP/XML/CA inputs only;
no installed application, operational fleet attestation or authority call.
"""

import os
import base64
import json
from uuid import uuid4

import pytest

from zatca_erpgulf.zatca_erpgulf import native_provider as provider
from zatca_erpgulf.zatca_erpgulf.native_only_policy import CONFIG
from zatca_erpgulf.zatca_erpgulf.tests.test_native_provider_mariadb import (
    case,boundary,materials,isolated_server,connections,tables,
)


pytestmark=pytest.mark.skipif(os.environ.get('ZATCA_RUN_ISOLATED_MARIADB')!='1',reason='Owned Unix SQL only')
ENTRIES=tuple((index,kind) for index in range(6) for kind in ('company','device','linked')
    if not (index in (2,4) and kind=='company'))


@pytest.mark.parametrize('case',[(index,kind,'Live',simplified) for index,kind in ENTRIES
    for simplified in ((False,True) if index in (0,1) else (True,))],indirect=True)
def test_actual_native_entries_keep_committed_original_and_receipt_paths_under_strict_policy(case):
    c=case;c.runtime.conf[CONFIG]=1
    first=c.run(); assert first['accepted'] and c.head()=='1' and len(c.built)==1
    saved=tuple(c.sent);commits=c.database.commits
    again=c.run()
    assert again['accepted'] and again['reused'] and tuple(c.sent)==saved and c.head()=='1'
    assert c.database.commits==commits and len(c.built)==1
    c.b.request.assert_not_called()


@pytest.mark.parametrize('case',[(index,kind,'Live',True) for index,kind in ENTRIES],indirect=True)
@pytest.mark.parametrize('recorded',[False,True])
def test_genuinely_unregistered_saved_owner_cannot_reenter_legacy_generation_or_transport(case,recorded):
    c=case;c.runtime.conf[CONFIG]=1
    # Remove only this fixture's synthetic native setup. The owner now has
    # no registration/Unit, rather than a copied marker hiding a native key.
    c.selected.custom_zatca_native_chain=None
    with c.connection.cursor() as cursor:
        cursor.execute('DELETE FROM `tabZATCA EGS Unit` WHERE name=%s',(c.identifier,))
        cursor.execute('DELETE FROM `tabZATCA Issuing Chain` WHERE name=%s',(c.identifier,))
        if recorded:
            cursor.execute('UPDATE `tab'+c.source.doctype+'` SET custom_uuid=%s,custom_zatca_icv=%s,'
                'custom_zatca_issuing_unit=%s WHERE name=%s',(str(uuid4()),'27','company:legacy-observation',c.source.name))
    c.connection.commit();commits=c.database.commits
    before=c.runtime.get_doc(c.source.doctype,c.source.name)
    with pytest.raises(provider.NativeProviderError) as failed:c.run()
    assert failed.value.code=='native_only_registration_required'
    after=c.runtime.get_doc(c.source.doctype,c.source.name)
    for field in ('custom_uuid','custom_zatca_icv','custom_zatca_issuing_unit'):
        assert after.get(field)==before.get(field)
    assert not c.built and not c.sent and c.database.commits==commits
    assert not c.database.sql('SELECT name FROM `tabZATCA Issuance` WHERE chain=%s',(c.identifier,),as_dict=True)
    c.adapter.send.assert_not_called();c.b.request.assert_not_called()


@pytest.mark.parametrize('case',[(index,kind,method,True) for index,kind in ENTRIES
    for method in ('Batches','Background')],indirect=True)
def test_strict_preparation_and_later_manual_or_scheduled_dispatch_keep_the_exact_original(case):
    c=case;c.runtime.conf[CONFIG]=1
    first=c.run(); assert first['status']=='PREPARED' and not c.sent and c.head()=='1' and len(c.built)==1
    view=provider.read_retained_invoice(c.source.doctype,c.source.name,runtime=c.runtime)
    assert view.state=='PREPARED' and not view.accepted
    intent='manual' if c.company.custom_send_invoice_to_zatca=='Batches' else 'scheduled'
    result=provider.maybe_process_native_invoice(c.source.doctype,c.source.name,runtime=c.runtime,
        translate=str,intent=intent,build=lambda _source:pytest.fail('Retained XML must not be rebuilt'))
    assert result['accepted'] and len(c.sent)==1 and len(c.built)==1 and c.head()=='1'
    request=json.loads(c.sent[0])
    assert request['invoiceHash']==view.invoice_hash and request['uuid']==view.invoice_uuid
    assert base64.b64decode(request['invoice'])==view.original_xml
    c.b.request.assert_not_called()
