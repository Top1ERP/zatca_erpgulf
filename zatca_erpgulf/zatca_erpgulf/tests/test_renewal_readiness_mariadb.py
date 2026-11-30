"""Whole native delivery review on private SQL and synthetic metadata XML.

The issuer activation and XML signatures are fixtures. No installed Company,
authority API, real acceptance, whole-fleet drain or CA trust is qualified.
"""

import base64
import hashlib
import json
import os
from uuid import uuid4

import pytest

from zatca_erpgulf.zatca_erpgulf import renewal_readiness as readiness
from zatca_erpgulf.zatca_erpgulf.native_renewal import NativeRenewalError
from zatca_erpgulf.zatca_erpgulf.worker_transaction import owned_worker_transaction
from zatca_erpgulf.zatca_erpgulf.submission_intent import source_key, validate_header, BODY
from zatca_erpgulf.zatca_erpgulf.tests.test_renewal_pause_mariadb import prepared, chain, repository
from zatca_erpgulf.zatca_erpgulf.tests.test_native_renewal_mariadb import active
from zatca_erpgulf.zatca_erpgulf.tests.test_native_enrollment_mariadb import flow
from zatca_erpgulf.zatca_erpgulf.tests.test_native_onboarding_mariadb import target, boundary, materials, connections, isolated_server, tables
from zatca_erpgulf.zatca_erpgulf.tests.test_native_dispatch_store_mariadb import header
from zatca_erpgulf.zatca_erpgulf.tests.test_artifact_evidence import artifact_root, node, xml_bytes
from zatca_erpgulf.zatca_erpgulf.artifact_evidence import NS


pytestmark = pytest.mark.skipif(os.environ.get('ZATCA_RUN_ISOLATED_MARIADB') != '1', reason='Fixture-owned private Unix SQL only')


@pytest.fixture
def issuer(prepared):
    t = prepared
    # Replace the fixture's synthetic legacy-sized head before the pause. This
    # tests a native zero-origin ledger, not a live counter correction/activation.
    with t.connection.cursor() as cursor:
        cursor.execute('UPDATE `tabZATCA Issuing Chain` SET last_icv=%s WHERE name=%s', ('0', t.chain_id))
        cursor.execute('CREATE TABLE IF NOT EXISTS `tabSales Invoice` (name VARCHAR(140) PRIMARY KEY,company VARCHAR(140)) ENGINE=InnoDB')
    t.connection.commit()
    t.review = lambda: readiness.review_native_readiness(t.pending.record_id, runtime=t.runtime, translate=lambda text:'AR:'+text)
    return t


def original(t, mode='accepted', *, replaces=None, doctype='Sales Invoice'):
    assert doctype in ('Sales Invoice', 'POS Invoice')
    with owned_worker_transaction(t.runtime) as owner:
        repo = repository(owner); held = repo.lock_active_chain(chain(t)['owner_key']); values = header(held)
        values['source_doctype'] = doctype
        if replaces is not None:
            values.update(source_name=replaces['source_name'], source_version=replaces['source_version'] + 1,
                replaces_issuance=replaces['record_id'])
        icv = str(int(held['last_icv'])+1); invoice_uuid = str(uuid4())
        digest = base64.b64encode(hashlib.sha256(invoice_uuid.encode()).digest()).decode()
        root = artifact_root(invoice_id=values['source_name'], uuid=invoice_uuid, icv=icv, seller='TEST-VAT')
        node(root, 'cbc', 'InvoiceTypeCode', '388', name='0200000')
        root.xpath('//cac:AdditionalDocumentReference[cbc:ID="PIH"]/cac:Attachment/cbc:EmbeddedDocumentBinaryObject', namespaces=NS)[0].text = held['previous_hash']
        root.xpath('//ds:Reference[@Id="invoiceSignedData"]/ds:DigestValue', namespaces=NS)[0].text = digest
        body = json.dumps(dict(invoiceHash=digest, uuid=invoice_uuid, invoice=base64.b64encode(xml_bytes(root)).decode())).encode()
        values.update(company=t.b.company.name, invoice_uuid=invoice_uuid, invoice_hash=digest, icv=icv,
            icv_key=hashlib.sha256((t.chain_id+'\0'+icv).encode()).hexdigest(), previous_hash=held['previous_hash'],
            certificate_sha256=held['certificate_sha256'], public_key_sha256=held['public_key_sha256'],
            artifact_sha256=hashlib.sha256(body).hexdigest())
        if replaces is None:
            owner.database.sql('INSERT INTO `tab' + doctype + '` (name,company) VALUES (%s,%s)', (values['source_name'], t.b.company.name))
        repo.stage_issuance(held, values, body, actor=owner.actor, occurred_at=owner.utc_now()); owner.commit()
    if mode in ('prepared', 'forged-status'):
        if mode == 'forged-status':
            with t.connection.cursor() as cursor:
                cursor.execute('UPDATE `tabZATCA Issuance` SET state=%s WHERE name=%s', ('REPORTED', values['record_id']))
            t.connection.commit()
        return values
    with owned_worker_transaction(t.runtime) as owner:
        repo = repository(owner); held = repo.lock_active_chain(chain(t)['owner_key']); issued = repo.lock_issuance(held, values['record_id'])
        attempt = repo.start_attempt(held, issued, record_id=str(uuid4()), fence_token=str(uuid4()), actor=owner.actor, now_utc=owner.utc_now()); owner.commit()
    if mode == 'unknown': return values
    if mode == 'accepted-with-later-unknown':
        with t.connection.cursor() as cursor:
            cursor.execute('UPDATE `tabZATCA Dispatch Attempt` SET lease_expires_at_utc=DATE_SUB(UTC_TIMESTAMP(),INTERVAL 1 MINUTE) WHERE name=%s', (attempt['record_id'],))
        t.connection.commit()
        with owned_worker_transaction(t.runtime) as owner:
            repo = repository(owner); held = repo.lock_active_chain(chain(t)['owner_key']); issued = repo.lock_issuance(held, values['record_id'])
            repo.start_attempt(held, issued, record_id=str(uuid4()), fence_token=str(uuid4()), actor=owner.actor,
                now_utc=owner.utc_now(), supersedes_attempt=attempt['record_id']); owner.commit()
    response = json.dumps(dict(reportingStatus='REPORTED', validationResults=dict(status='PASS', infoMessages=[], warningMessages=[], errorMessages=[]))).encode()
    if mode == 'technical': status = 503; response = b'SYNTHETIC TECHNICAL FAILURE'
    elif mode == 'rejected':
        status = 400; response = json.dumps(dict(reportingStatus='NOT_REPORTED', validationResults=dict(status='ERROR',
            infoMessages=[], warningMessages=[], errorMessages=[dict(type='ERROR', status='ERROR', message='Synthetic rejection')]))).encode()
    else: status = 200
    with owned_worker_transaction(t.runtime) as owner:
        repo = repository(owner); held = repo.lock_recorded_chain(t.chain_id, chain(t)['owner_key']); issued = repo.lock_issuance(held, values['record_id'])
        repo.retain_receipt(held, issued, attempt_id=attempt['record_id'], fence_token=attempt['fence_token'], http_status=status,
            request_id='SYNTHETIC', body=response); owner.commit()
    return values


@pytest.mark.parametrize('mode,unaccepted,unknown', [('accepted', '0', '0'), ('prepared', '1', '0'),
    ('forged-status', '1', '0'), ('unknown', '1', '1'), ('technical', '1', '0'), ('rejected', '1', '0'),
    ('accepted-with-later-unknown', '0', '1')])
def test_all_attempts_are_reviewed_and_mutable_success_does_not_hide_unknown_or_unsent_work(issuer, mode, unaccepted, unknown):
    t = issuer; original(t, mode); t.transition(); commits = t.database.commits
    result = t.review()
    assert result['originals_checked'] == '1' and result['originals_without_acceptance'] == unaccepted
    assert result['attempts_without_response'] == unknown and result['drain_verified'] is False
    assert result['native_delivery_closed'] is (mode == 'accepted')
    assert t.database.commits == commits and 'AR:' in result['message'] and len(t.flow.calls) == t.initial_calls


def test_full_keyset_census_continues_beyond_the_query_page_size(issuer):
    t = issuer
    for _ in range(readiness.PAGE_SIZE+1): original(t)
    t.transition(); result = t.review()
    assert result['originals_checked'] == str(readiness.PAGE_SIZE+1) and result['native_delivery_closed']
    assert result['drain_verified'] is False


@pytest.mark.parametrize('kind', ['unattributed-request', 'orphan-attempt', 'missing-ledger'])
def test_missing_attribution_or_native_artifact_coverage_cannot_become_an_empty_ready_queue(issuer, kind):
    t = issuer; identity = str(uuid4())
    with t.connection.cursor() as cursor:
        if kind == 'unattributed-request': cursor.execute('INSERT INTO `tabZATCA Submission Intent` (name,record_id,state) VALUES (%s,%s,%s)', (identity, identity, 'STAGED'))
        elif kind == 'orphan-attempt': cursor.execute('INSERT INTO `tabZATCA Dispatch Attempt` (name,record_id,issuance) VALUES (%s,%s,%s)', (identity, identity, str(uuid4())))
        else: cursor.execute('UPDATE `tabZATCA Issuing Chain` SET last_icv=%s WHERE name=%s', ('1', t.chain_id))
    t.connection.commit(); t.transition(); result = t.review()
    assert not result['native_delivery_closed'] and not result['drain_verified']
    assert result['ledger_coverage_unverified'] is (kind == 'missing-ledger')
    if kind != 'missing-ledger':
        with t.connection.cursor() as cursor:
            cursor.execute('DELETE FROM `'+('tabZATCA Submission Intent' if kind == 'unattributed-request' else 'tabZATCA Dispatch Attempt')+'` WHERE name=%s', (identity,))
        t.connection.commit()


@pytest.mark.parametrize('fault', ['source-read', 'original-cipher', 'receipt-cipher', 'manager', 'owner-write'])
def test_permissions_and_corrupt_evidence_stop_the_review_without_writes(issuer, monkeypatch, fault):
    t = issuer; values = original(t); t.transition(); commits = t.database.commits
    if fault == 'manager': t.runtime.get_roles = lambda actor: []
    elif fault in ('source-read', 'owner-write'):
        t.runtime.has_permission = lambda dt, op, *, doc, user, raise_exception=True: not (
            fault == 'source-read' and dt == 'Sales Invoice' or fault == 'owner-write' and op == 'write')
    else:
        with t.connection.cursor() as cursor:
            if fault == 'original-cipher': cursor.execute('UPDATE `tabZATCA Issuance` SET artifact_ciphertext=%s WHERE name=%s', ('PRIVATE INVALID', values['record_id']))
            else: cursor.execute('UPDATE `tabZATCA Dispatch Attempt` SET receipt_ciphertext=%s WHERE issuance=%s', ('PRIVATE INVALID', values['record_id']))
        t.connection.commit()
    with pytest.raises(NativeRenewalError) as caught: t.review()
    assert 'PRIVATE' not in str(caught.value) and caught.value.__context__ is None and t.database.commits == commits


@pytest.mark.parametrize('state', ['READY', 'WAITING', 'RUNNING', 'REVIEW', 'COMPLETE'])
def test_authenticated_queued_work_is_counted_separately_from_original_acceptance(issuer, state):
    t = issuer; values = original(t)
    with owned_worker_transaction(t.runtime) as owner:
        record_id = str(uuid4())
        h = dict(record_id=record_id, source_key=source_key('Sales Invoice', values['source_name']),
            source_doctype='Sales Invoice', source_name=values['source_name'], company=t.b.company.name,
            actor=owner.actor, chain=t.chain_id, intent='submit', source_sha256='a'*64,
            created_at_utc=owner.utc_now().strftime('%Y-%m-%dT%H:%M:%S.%f'))
        encoded = validate_header(h); encrypted = owner.cipher.seal(record_id, 'submission-intent', encoded, BODY)
        owner.database.sql('INSERT INTO `tabZATCA Submission Intent` '
            '(name,record_id,source_key,source_doctype,source_name,actor,state,intent_header,intent_ciphertext) '
            'VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)', (record_id,record_id,h['source_key'],
                h['source_doctype'],h['source_name'],h['actor'],state,encoded.decode(),encrypted))
        owner.commit()
    t.transition(); result = t.review()
    assert result['originals_without_acceptance'] == '0' and result['requests_checked'] == '1'
    assert result['nonterminal_requests'] == ('0' if state == 'COMPLETE' else '1')
    assert result['native_delivery_closed'] is (state == 'COMPLETE') and not result['drain_verified']


def test_batches_release_locks_and_a_late_chain_revision_invalidates_the_whole_report(issuer, monkeypatch):
    t = issuer; original(t); t.transition(); page = readiness._review_page; observed = []
    def changed(*args, **kwargs):
        result = page(*args, **kwargs)
        if not observed:
            observer = t.connections()
            try:
                with observer.cursor() as cursor:
                    # This NOWAIT probe would fail if the previous page still
                    # owned its chain lock. Simulate a late receipt revision.
                    cursor.execute('SELECT state_version FROM `tabZATCA Issuing Chain` WHERE name=%s FOR UPDATE NOWAIT', (t.chain_id,))
                    cursor.execute('UPDATE `tabZATCA Issuing Chain` SET state_version=state_version+1 WHERE name=%s', (t.chain_id,))
                observer.commit()
            finally: observer.close()
            observed.append(True)
        return result
    monkeypatch.setattr(readiness, '_review_page', changed)
    with pytest.raises(NativeRenewalError) as caught: t.review()
    assert observed and caught.value.code == 'renewal_readiness_changed_between_pages'


@pytest.mark.parametrize('parent', ['write', 'callback'])
def test_readiness_never_commits_or_discards_foreign_parent_work(issuer, parent):
    t = issuer; t.transition(); commits = t.database.commits
    if parent == 'write': t.database.sql('UPDATE `tabZATCA Issuing Chain` SET state_version=state_version+1 WHERE name=%s', (t.chain_id,))
    else: t.database.before_commit._functions.append(lambda: None)
    with pytest.raises(NativeRenewalError) as caught: t.review()
    assert caught.value.code == 'worker_transaction_parent_state' and t.database.commits == commits
    if parent == 'write': assert t.database.transaction_writes == 1
    else: assert len(t.database.before_commit._functions) == 1
