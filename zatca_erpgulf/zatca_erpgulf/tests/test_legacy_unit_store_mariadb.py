"""Actual inactive observation/replay on owned Unix-only SQL, no ERP/API."""

import base64
import hashlib
import json
import os
from types import SimpleNamespace
from uuid import uuid4

import pytest

from zatca_erpgulf.zatca_erpgulf import native_registration as registration
from zatca_erpgulf.zatca_erpgulf.dispatch_record_codec import DispatchRecordCipher
from zatca_erpgulf.zatca_erpgulf.legacy_unit_store import ORIGIN
from zatca_erpgulf.zatca_erpgulf.tests.test_native_registration_mariadb import (
    boundary, materials, legacy, isolated_server, connections, tables, REASON,
)


pytestmark = pytest.mark.skipif(os.environ.get('ZATCA_RUN_ISOLATED_MARIADB') != '1', reason='Owned Unix SQL only')
IDENTITY = '1-SYNTHETIC|2-FIXTURE|3-LEGACY'


def bind(t, review, **options):
    return t.review(history_review_id=review.record_id, history_page_after='0', legacy_unit_mapping=True, **options)


def unit(t):
    return list(t.database.sql('SELECT * FROM `tabZATCA EGS Unit` WHERE owner_name=%s', (t.selected.name,), as_dict=True))


def chain(t, record_id):
    return t.database.sql('SELECT * FROM `tabZATCA Issuing Chain` WHERE name=%s', (record_id,), as_dict=True)[0]


def advance_review(t, first, *, value='28'):
    """Produce a genuinely new signed synthetic tail with the same certificate.

    This bypasses no real issuer: it is fixture-owned metadata generation and
    explicit synthetic master writes, not an installed ERP or sending rehearsal.
    Preserve the earlier File so predecessor ACL/custody can be checked later.
    """
    from zatca_erpgulf.zatca_erpgulf.issuing_attempt import issuing_attempt
    from zatca_erpgulf.zatca_erpgulf.native_preparation import native_preparation, PreparedRequestHandoff
    from zatca_erpgulf.zatca_erpgulf.tests.test_native_dispatch import signed_build
    from zatca_erpgulf.zatca_erpgulf.tests.test_native_preparation import registration as chain_values
    material = next(item for item in t.materials if item.text == t.selected.custom_certificate)
    values = chain_values(t.b, t.selected, material)
    values.update(last_icv=str(int(value)-1), previous_hash=t.selected.custom_pih)
    with pytest.raises(PreparedRequestHandoff) as ready:
        with native_preparation(t.b.frappe, source_identity=(t.source.doctype,t.source.name),
                company_name=t.b.company.name,chain=values,invoice_uuid=str(uuid4()),owner_check=lambda:True):
            with issuing_attempt('TC',t.source,purpose='production',runtime=t.b.frappe,
                    translate=str,invoice_doc=t.source):
                signed_build(t.b,t.source)
    packet = ready.value.packet; xml = base64.b64decode(json.loads(packet.request_bytes)['invoice'])
    for doc,key,new in ((t.source,'custom_uuid',packet.invoice_uuid),(t.source,'custom_zatca_icv',value),
            (t.counter,'last_issued_icv',value),(t.selected,'custom_pih',packet.invoice_hash)):
        t.change(doc,key,new)
    file_id = 'FILE-'+str(uuid4()); filename = file_id+'.xml'
    t.path.with_name(filename).write_bytes(xml)
    with t.connection.cursor() as cursor:
        cursor.execute('INSERT INTO `tabFile` (name,attached_to_doctype,attached_to_name,is_private,file_name,file_url) '
            'VALUES (%s,%s,%s,1,%s,%s)', (file_id,t.source.doctype,t.source.name,filename,'/private/files/'+filename))
    t.connection.commit()
    options = dict(doctype=t.source.doctype,invoice_name=t.source.name,counter_name=t.counter.name,file_id=file_id,
        runtime=t.runtime,translate=str,reason=REASON,expected_xml_sha256=hashlib.sha256(xml).hexdigest())
    current = registration.review_legacy_registration(**options,supersedes_review_id=first.record_id)
    def mapped():
        return registration.review_legacy_registration(**options,history_review_id=current.record_id,
            history_page_after='0',legacy_unit_mapping=True)
    return SimpleNamespace(review=current,bind=mapped,file_id=file_id)


@pytest.mark.parametrize('legacy', [(kind,index,value,source,'Simplified Invoice',IDENTITY)
    for kind,index in [('company',0),('device',2),('linked',1)] for source in ('sales','pos')
    for value in ('27','9007199254740993')], indirect=True)
def test_observation_preserves_counter_head_owner_and_source_company_without_activation(legacy):
    t = legacy; reviewed = t.review(); before = chain(t, reviewed.record_id)
    counter_before = t.database.sql('SELECT * FROM `tabZATCA ICV Counter` WHERE name=%s', (t.counter.name,), as_dict=True)
    result = bind(t, reviewed); mapping = result.unit_mapping
    assert mapping.unit_id == reviewed.record_id and mapping.current_review_id == reviewed.record_id
    assert mapping.observed_icv == before['last_icv'] and not mapping.reused and not mapping.active
    assert result.active is False and result.history is None and result.history_page is None
    row, = unit(t); header = json.loads(row['identity_header'])
    assert header['origin'] == ORIGIN and header['company'] == t.b.company.name
    assert header['owner_name'] == t.selected.name and header['observed_pih'] == t.selected.custom_pih
    assert not {'initial_final_attempt','initial_receipt_sha256','initial_intent_sha256'} & header.keys()
    assert row['active_epoch_id'] is None and row['state_version'] == 0
    after = chain(t, reviewed.record_id)
    assert after == dict(before, legacy_unit_observation_id=reviewed.record_id)
    assert after['native_unit_id'] is None and after['epoch_number'] in (None,0)
    assert t.database.sql('SELECT * FROM `tabZATCA ICV Counter` WHERE name=%s', (t.counter.name,), as_dict=True) == counter_before
    assert t.database.sql('SELECT COUNT(*) AS n FROM `tabZATCA Onboarding Attempt` WHERE chain=%s',
        (reviewed.record_id,), as_dict=True)[0]['n'] == 0
    saved = unit(t)
    again = bind(t, reviewed)
    assert again.unit_mapping.reused and unit(t) == saved and t.database.commits == 2
    t.b.request.assert_not_called()
    for doc in (t.source,t.selected): doc.save.assert_not_called(); doc.db_set.assert_not_called()


@pytest.mark.parametrize('legacy', [('company',0,'27','sales','Simplified Invoice',IDENTITY)], indirect=True)
@pytest.mark.parametrize('fault', ['missing-unit','missing-marker','wrong-marker','unit-header','unit-cipher',
    'unit-index','unit-active','unit-version','chain-link','chain-head'])
def test_partial_or_tampered_mapping_never_rebuilds_or_activates(legacy, fault):
    t = legacy; reviewed = t.review(); bind(t, reviewed)
    with t.connection.cursor() as cursor:
        if fault == 'missing-unit': cursor.execute('DELETE FROM `tabZATCA EGS Unit` WHERE name=%s', (reviewed.record_id,))
        elif fault in ('missing-marker','wrong-marker','chain-link','chain-head'):
            key,value = {'missing-marker':('legacy_unit_observation_id',None),
                'wrong-marker':('legacy_unit_observation_id',str(uuid4())), 'chain-link':('native_unit_id',reviewed.record_id),
                'chain-head':('last_icv','999')}[fault]
            cursor.execute('UPDATE `tabZATCA Issuing Chain` SET `'+key+'`=%s WHERE name=%s', (value,reviewed.record_id))
        else:
            key,value = {'unit-header':('identity_header','{}'), 'unit-cipher':('identity_ciphertext','v1.PRIVATE'),
                'unit-index':('initial_chain',str(uuid4())), 'unit-active':('active_epoch_id',reviewed.record_id),
                'unit-version':('state_version',1)}[fault]
            cursor.execute('UPDATE `tabZATCA EGS Unit` SET `'+key+'`=%s WHERE name=%s', (value,reviewed.record_id))
    t.connection.commit()
    saved = unit(t); before = chain(t, reviewed.record_id)
    with pytest.raises(registration.ChainRegistrationError) as failed: bind(t, reviewed)
    assert failed.value.__context__ is None and 'PRIVATE' not in str(failed.value)
    assert unit(t) == saved and chain(t, reviewed.record_id) == before and t.database.commits == 2


@pytest.mark.parametrize('legacy', [('company',0,'27','sales','Simplified Invoice',IDENTITY)], indirect=True)
def test_lost_commit_ack_recovers_exact_mapping_once(legacy, monkeypatch):
    t = legacy; reviewed = t.review(); commit = t.database.commit
    def unknown():
        commit()
        raise RuntimeError('PRIVATE-LOST-ACK')
    with monkeypatch.context() as patch:
        patch.setattr(t.database, 'commit', unknown)
        with pytest.raises(registration.ChainRegistrationError) as failed: bind(t, reviewed)
    assert failed.value.code == 'registration_commit_unknown' and failed.value.commit_uncertain
    saved = unit(t)
    assert bind(t, reviewed).unit_mapping.reused and unit(t) == saved and t.database.commits == 2


@pytest.mark.parametrize('legacy', [('company',0,'27','sales','Simplified Invoice',IDENTITY)], indirect=True)
def test_locator_failure_rolls_back_insert_and_next_explicit_attempt_can_bind(legacy, monkeypatch):
    t = legacy; reviewed = t.review(); sql = t.database.sql
    def broken(statement, values=(), **kwargs):
        result = sql(statement, values, **kwargs)
        if statement.startswith('UPDATE `tabZATCA Issuing Chain` SET legacy_unit_observation_id='):
            raise RuntimeError('PRIVATE-DRIVER')
        return result
    with monkeypatch.context() as patch:
        patch.setattr(t.database, 'sql', broken)
        with pytest.raises(registration.ChainRegistrationError): bind(t, reviewed)
    assert unit(t) == [] and chain(t, reviewed.record_id)['legacy_unit_observation_id'] is None
    assert not bind(t, reviewed).unit_mapping.reused and t.database.commits == 2


@pytest.mark.parametrize('legacy', [('company',0,'27','sales','Simplified Invoice',IDENTITY)], indirect=True)
@pytest.mark.parametrize('fault', ['unit-read','chain-read','owner-write','source-read','file-read'])
def test_current_saved_permissions_precede_unit_or_root_decryption(legacy, monkeypatch, fault):
    t = legacy; reviewed = t.review(); bind(t, reviewed)
    denied = {'unit-read':('ZATCA EGS Unit','read'), 'chain-read':('ZATCA Issuing Chain','read'),
        'owner-write':(t.selected.doctype,'write'), 'source-read':(t.source.doctype,'read'), 'file-read':('File','read')}[fault]
    t.runtime.has_permission = lambda doctype,operation,*,doc,user,raise_exception=True:(doctype,operation) != denied
    opened = []; original = DispatchRecordCipher.open
    def observe(self, record, kind, *args):
        opened.append(kind)
        return original(self, record, kind, *args)
    monkeypatch.setattr(DispatchRecordCipher, 'open', observe)
    with pytest.raises(registration.ChainRegistrationError): bind(t, reviewed)
    assert 'egs-legacy-unit' not in opened and t.database.commits == 2
    if fault != 'unit-read': assert 'chain-registration' not in opened


@pytest.mark.parametrize('legacy', [('company',0,'27','sales','Simplified Invoice',IDENTITY)], indirect=True)
@pytest.mark.parametrize('operation', ['replay','delete-unit','delete-root','deny-old-file'])
def test_superseding_review_reuses_authenticated_original_observation(legacy, monkeypatch, operation):
    t = legacy; first = t.review(); bind(t, first); saved = unit(t)
    reason = 'A later explicit review of the unchanged generated head.'
    current = t.review(reason=reason, supersedes_review_id=first.record_id)
    assert chain(t, first.record_id)['state_version'] == 1
    if operation in ('delete-unit','delete-root'):
        table = 'ZATCA EGS Unit' if operation == 'delete-unit' else 'ZATCA Issuing Chain'
        with t.connection.cursor() as cursor: cursor.execute('DELETE FROM `tab'+table+'` WHERE name=%s', (first.record_id,))
        t.connection.commit()
    elif operation == 'deny-old-file':
        # Current and original use the same file here: the current service must
        # already stop before decryption rather than relying on prior permission.
        t.runtime.has_permission = lambda doctype,operation,*,doc,user,raise_exception=True:doctype != 'File'
    if operation == 'replay':
        result = bind(t, current, reason=reason).unit_mapping
        assert result.unit_id == first.record_id and result.current_review_id == current.record_id and result.reused
        assert unit(t) == saved and chain(t,current.record_id)['legacy_unit_observation_id'] is None
    else:
        with pytest.raises(registration.ChainRegistrationError): bind(t, current, reason=reason)
    assert t.database.commits == 3


def test_missing_certificate_serial_cannot_be_inferred_from_owner_name_or_counter(legacy):
    t = legacy; reviewed = t.review()
    with pytest.raises(registration.ChainRegistrationError): bind(t, reviewed)
    assert unit(t) == [] and t.database.commits == 1


@pytest.mark.parametrize('legacy', [(kind,index,'27','sales','Simplified Invoice',IDENTITY)
    for kind,index in [('company',0),('device',2),('linked',1)]], indirect=True)
@pytest.mark.parametrize('operation', ['advance','delete-unit','deny-original-file','lower-head'])
def test_newer_generated_review_keeps_first_observation_and_requires_original_custody(legacy,monkeypatch,operation):
    t = legacy; first = t.review(); bind(t, first); saved = unit(t)
    later = advance_review(t, first, value='26' if operation == 'lower-head' else '28')
    if operation == 'delete-unit':
        with t.connection.cursor() as cursor: cursor.execute('DELETE FROM `tabZATCA EGS Unit` WHERE name=%s',(first.record_id,))
        t.connection.commit()
    elif operation == 'deny-original-file':
        t.runtime.has_permission = lambda doctype,operation,*,doc,user,raise_exception=True:not (
            doctype == 'File' and doc.name == t.file_doc.name)
    opened = []; original = DispatchRecordCipher.open
    def observe(self, record, kind, *args):
        opened.append((record,kind)); return original(self,record,kind,*args)
    monkeypatch.setattr(DispatchRecordCipher,'open',observe)
    if operation == 'advance':
        result = later.bind().unit_mapping
        assert result.unit_id == first.record_id and result.observed_icv == '27' and result.reused
        assert unit(t) == saved and chain(t,later.review.record_id)['last_icv'] == '28'
    else:
        with pytest.raises(registration.ChainRegistrationError): later.bind()
        if operation == 'deny-original-file': assert (first.record_id,'chain-registration') not in opened
    assert t.database.commits == 3


@pytest.mark.parametrize('legacy', [('company',0,'27','sales','Simplified Invoice',IDENTITY)], indirect=True)
def test_inactive_observation_does_not_claim_native_material_or_enable_initial_activation(legacy,monkeypatch):
    from zatca_erpgulf.zatca_erpgulf import icv
    from zatca_erpgulf.zatca_erpgulf.native_owner_registry import has_registered_native_material
    from zatca_erpgulf.zatca_erpgulf.epoch_activation import active_epoch_proof
    from zatca_erpgulf.zatca_erpgulf.dispatch_store import DispatchStore, DispatchStoreError
    from zatca_erpgulf.zatca_erpgulf.worker_transaction import owned_worker_transaction
    t = legacy; reviewed = t.review(); bind(t,reviewed)
    t.runtime.get_meta = lambda doctype:SimpleNamespace(has_field=lambda field:field == 'custom_zatca_native_chain')
    assert has_registered_native_material(t.runtime,t.selected,environment='Production') is False
    monkeypatch.setattr(icv,'frappe',t.runtime)
    assert icv._locked_counter(t.counter.name) == 27
    with owned_worker_transaction(t.runtime) as owner:
        store = DispatchStore(owner.database,storage_namespace=owner.storage_namespace,
            cipher=owner.cipher,owner_check=owner.owner_current)
        recorded = store.lock_chain_reference(reviewed.record_id)
        with pytest.raises(DispatchStoreError): active_epoch_proof(store,recorded)


@pytest.mark.parametrize('legacy', [('company',0,'27','sales','Simplified Invoice',IDENTITY)], indirect=True)
@pytest.mark.parametrize('limit', ['links','bytes'])
def test_supersession_checks_are_bounded_and_do_not_rebase_on_limit(legacy,monkeypatch,limit):
    from zatca_erpgulf.zatca_erpgulf import legacy_unit_store
    t = legacy; first = t.review(); bind(t,first); saved = unit(t)
    current = t.review(reason='Later explicit bounded review',supersedes_review_id=first.record_id)
    monkeypatch.setattr(legacy_unit_store,'MAX_REVIEW_LINKS' if limit == 'links' else 'MAX_REVIEW_XML_BYTES',0)
    with pytest.raises(registration.ChainRegistrationError,match='legacy_unit_review_'):
        bind(t,current,reason='Later explicit bounded review')
    assert unit(t) == saved and t.database.commits == 3


@pytest.mark.parametrize('legacy', [('company',0,'27','sales','Simplified Invoice',IDENTITY)], indirect=True)
def test_current_unit_lock_conflict_holds_without_waiting_or_allocating(legacy):
    t = legacy; reviewed = t.review(); bind(t,reviewed); saved = unit(t)
    other = t.connections()
    try:
        with other.cursor() as cursor:
            cursor.execute('SELECT name FROM `tabZATCA EGS Unit` WHERE name=%s FOR UPDATE',(reviewed.record_id,))
        with pytest.raises(registration.ChainRegistrationError,match='dispatch_store_busy'): bind(t,reviewed)
    finally: other.rollback(); other.close()
    assert bind(t,reviewed).unit_mapping.reused and unit(t) == saved and t.database.commits == 2


@pytest.mark.parametrize('options', [dict(history_capture=True),dict(history_audit=True),
    dict(history_page_after='27'),dict(supersedes_review_id=str(uuid4())),dict(legacy_unit_mapping='yes')])
def test_mapping_is_a_fixed_explicit_operation_not_an_approval_flag(legacy, options):
    t = legacy; reviewed = t.review()
    arguments = dict(history_review_id=reviewed.record_id, history_page_after='0', legacy_unit_mapping=True)
    arguments.update(options)
    with pytest.raises(registration.ChainRegistrationError, match='registration_legacy_unit_operation'): t.review(**arguments)
    assert unit(t) == [] and t.database.commits == 1
