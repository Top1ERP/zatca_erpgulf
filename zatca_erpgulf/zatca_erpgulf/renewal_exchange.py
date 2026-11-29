"""Renewal request/receipt custody under an already-owned transaction.

Use the existing certificate-attempt table and bounded receipt reader. Renewal
has distinct authenticated method/root/pause/old-chain bindings and cipher
domains. No method here sends HTTP, commits, replaces credentials or activates
an epoch. The future coordinator must prove drain before reserving/invoking.
"""

import base64
from datetime import datetime
import json
from uuid import uuid4

from .csr_draft import _configuration
from .dispatch_record_codec import _identifier, encode_record_header
from .dispatch_store import DispatchStoreError, _fingerprint
from .native_identity_inventory import require_range_engines
from .native_transport import NativeResponse
from .onboarding_response import parse_renewed_csid, OnboardingResponseError
from .onboarding_store import OnboardingStore, FIELDS, TABLE as ATTEMPTS, _receipt, validate_request_header
from .renewal_custody import RenewalStore, TABLE, sha256


EXTRA_FIELDS = ('http_method', 'old_chain', 'old_certificate_sha256', 'preparation_sha256', 'pause_sha256')
REQUEST_FIELDS = (*FIELDS, *EXTRA_FIELDS)
RECEIVED_STATES = ('RENEWAL_RESPONSE', 'RENEWAL_CCSID_READY', 'RENEWAL_FINAL_PENDING', 'RENEWAL_FINAL_RESPONSE', 'RENEWAL_FINAL_READY')


def validate_renewal_request(header):
    if type(header) is not dict or set(header) != set(REQUEST_FIELDS):
        raise DispatchStoreError('renewal_request_fields')
    validate_request_header({key: header[key] for key in FIELDS})
    _identifier(header['old_chain'])
    for key in ('old_certificate_sha256', 'preparation_sha256', 'pause_sha256'):
        _fingerprint(header[key])
    if (header['http_method'] != 'PATCH' or header['endpoint'] != 'production/csids'
            or header['previous_attempt'] is not None or header['old_chain'] == header['chain']
            or header['intent_sha256'] != header['preparation_sha256']):
        raise DispatchStoreError('renewal_request_binding')
    return encode_record_header(header)


def _body(csr):
    return json.dumps({'csr': base64.b64encode(csr).decode('ascii')},
        sort_keys=True, separators=(',', ':'), ensure_ascii=True).encode('ascii')


class RenewalExchangeStore(OnboardingStore):
    """One request per pending flow; uncertainty never grants another PATCH."""

    header_fields = REQUEST_FIELDS
    validate_header = staticmethod(validate_renewal_request)
    request_domain = 'renewal-request'
    response_domain = 'renewal-response'

    def __init__(self, owner):
        self.owner = owner
        self.renewals = RenewalStore(owner)
        super().__init__(owner.database, storage_namespace=owner.storage_namespace,
            cipher=owner.cipher, owner_check=owner.owner_current)
        tables = ('tabZATCA Issuing Chain', 'tabZATCA CSID Renewal', 'tabZATCA Onboarding Attempt')
        # Pin transaction metadata locks before checking engines. A concurrent
        # ALTER must not replace transactional storage after the engine check.
        for table in tables:
            self._sql('SELECT name FROM `'+table+'` LIMIT 0')
        require_range_engines(owner, tables)
        columns = self._sql('SELECT COLUMN_NAME AS field,DATA_TYPE AS kind,CHARACTER_MAXIMUM_LENGTH AS capacity,IS_NULLABLE AS nullable '
            'FROM information_schema.columns WHERE table_schema=DATABASE() AND table_name=%s AND column_name IN (%s,%s)',
            ('tabZATCA CSID Renewal', 'renewal_attempt', 'candidate_epoch_id'))
        if (len(columns) != 2 or {row['field'] for row in columns} != {'renewal_attempt','candidate_epoch_id'}
                or any(row['kind'] not in ('char','varchar') or row['nullable'] != 'YES'
                    or type(row['capacity']) is not int or row['capacity'] < 36 for row in columns)):
            raise DispatchStoreError('renewal_request_storage')
        indexes = self._sql('SELECT INDEX_NAME AS index_name,NON_UNIQUE AS non_unique,SEQ_IN_INDEX AS position,'
            'COLUMN_NAME AS field,SUB_PART AS prefix FROM information_schema.statistics '
            'WHERE table_schema=DATABASE() AND table_name=%s',('tabZATCA CSID Renewal',))
        if not any(row['field']=='candidate_epoch_id' and row['non_unique']==0 and row['position']==1 and row['prefix'] is None
                and sum(other['index_name']==row['index_name'] for other in indexes)==1 for row in indexes):
            raise DispatchStoreError('renewal_epoch_pointer_storage')

    def _context(self, renewal_id, *, paused_head=False):
        _identifier(renewal_id)
        rows = self._sql('SELECT old_chain,owner_key FROM '+TABLE+' WHERE name=%s', (renewal_id,))
        if len(rows) != 1:
            raise DispatchStoreError('renewal_request_flow_missing')
        chain = self.lock_recorded_chain(rows[0]['old_chain'], rows[0]['owner_key'])
        pending = self.renewals.exchange_pending(chain['owner_key'])
        if pending is None or pending[0]['record_id'] != renewal_id:
            raise DispatchStoreError('renewal_request_pending_binding')
        preparation, material = pending
        row = self.renewals.transition_row(renewal_id)
        pause = self.renewals.open_transition(row, preparation, 'pause')
        pointers = self._sql('SELECT renewal_attempt FROM '+TABLE+' WHERE name=%s FOR UPDATE NOWAIT', (renewal_id,))
        if len(pointers) != 1 or any(row[key] not in (None, '') for key in ('cancel_header', 'cancel_ciphertext')):
            raise DispatchStoreError('renewal_request_transition_binding')
        row['renewal_attempt'] = pointers[0]['renewal_attempt']
        if row['renewal_attempt'] is not None:
            _identifier(row['renewal_attempt'])
        if paused_head:
            held = self._sql('SELECT renewal_hold FROM `tabZATCA Issuing Chain` WHERE name=%s FOR UPDATE NOWAIT',
                (chain['record_id'],))
            if (chain['active'] != 1 or chain['active_owner_key'] != chain['owner_key']
                    or len(held) != 1 or held[0]['renewal_hold'] != renewal_id
                    or any(chain[key] != pause[key] for key in ('last_icv', 'previous_hash', 'tail_issuance'))
                    or chain['state_version'] < pause['chain_version']
                    or chain['certificate_sha256'] != preparation['old_certificate_sha256']
                    or chain['public_key_sha256'] != preparation['old_public_key_sha256']):
                raise DispatchStoreError('renewal_request_paused_head')
        return preparation, material, pause, row

    @staticmethod
    def _binding(preparation, pause):
        root_sha = sha256(encode_record_header(dict(preparation)))
        return dict(chain=preparation['record_id'], old_chain=preparation['old_chain'],
            owner_key=preparation['owner_key'], company=preparation['company'], environment=preparation['environment'],
            endpoint='production/csids', http_method='PATCH', base_url_sha256=preparation['base_url_sha256'],
            public_key_sha256=preparation['new_public_key_sha256'], csr_sha256=preparation['csr_sha256'],
            configuration_sha256=preparation['configuration_sha256'], intent_sha256=root_sha,
            preparation_sha256=root_sha, pause_sha256=sha256(encode_record_header(pause)),
            old_certificate_sha256=preparation['old_certificate_sha256'], previous_attempt=None)

    def _bound_attempt(self, record_id, preparation, material, pause, row):
        header, body, receipt, response = self.open_attempt(record_id)
        if (row['renewal_attempt'] != record_id or any(header[key] != value for key, value in
                self._binding(preparation, pause).items()) or body != _body(material.csr)):
            raise DispatchStoreError('renewal_request_attempt_binding')
        return header, receipt, response

    def reserve_renewal(self, renewal_id, *, actor, occurred_at):
        """Retain the exact public CSR request. Caller must commit before HTTP.

        This storage operation is not a drain verifier or an invocation factory.
        There is deliberately no replacement of an uncertain/rejected request.
        """
        with self._operation():
            preparation, material, pause, row = self._context(renewal_id, paused_head=True)
            if row['state'] != 'PAUSED_LOCAL' or row['renewal_attempt'] is not None:
                raise DispatchStoreError('renewal_request_already_reserved')
            if type(occurred_at) is not datetime or occurred_at.tzinfo is not None:
                raise DispatchStoreError('renewal_request_clock')
            existing = self._sql('SELECT name FROM '+ATTEMPTS+' WHERE chain=%s LIMIT 1 LOCK IN SHARE MODE NOWAIT', (renewal_id,))
            if existing:
                raise DispatchStoreError('renewal_request_orphan_attempt')
            body = _body(material.csr)
            header = dict(self._binding(preparation, pause), record_id=str(uuid4()), fence_token=str(uuid4()),
                request_sha256=sha256(body), created_by=actor, created_at_utc=occurred_at.strftime('%Y-%m-%dT%H:%M:%S.%f'))
            encoded = validate_renewal_request(header)
            ciphertext = self._cipher.seal(header['record_id'], self.request_domain, encoded, body)
            values = {key: header[key] for key in ('record_id', 'chain', 'owner_key', 'environment',
                'endpoint', 'fence_token', 'previous_attempt', 'request_sha256')}
            values.update(name=header['record_id'], state='RESERVED', request_header=encoded.decode(),
                request_ciphertext=ciphertext, owner=actor, modified_by=actor, creation=occurred_at, modified=occurred_at, docstatus=0)
            self._insert(ATTEMPTS, values)
            self._sql('UPDATE '+TABLE+' SET state=%s,renewal_attempt=%s WHERE name=%s AND state=%s '
                'AND pending_owner_key=%s AND renewal_attempt IS NULL',
                ('RENEWAL_PENDING', header['record_id'], renewal_id, 'PAUSED_LOCAL', preparation['owner_key']))
            self._changed_once()
            return header, body

    def retain_renewal_response(self, renewal_id, record_id, fence_token, response):
        """Retain late exact bytes even if the old head/settings later drifted."""
        with self._operation():
            if type(response) is not NativeResponse:
                raise DispatchStoreError('renewal_response_type')
            preparation, material, pause, row = self._context(renewal_id)
            header, receipt, saved_body = self._bound_attempt(record_id, preparation, material, pause, row)
            if header['fence_token'] != fence_token:
                raise DispatchStoreError('renewal_response_fence')
            expected, encoded = _receipt(dict(header), response.http_status, response.request_id, response.body)
            if receipt is not None:
                if dict(receipt) != expected or saved_body != response.body or row['state'] not in RECEIVED_STATES:
                    raise DispatchStoreError('renewal_response_already_retained')
                return False
            if row['state'] != 'RENEWAL_PENDING':
                raise DispatchStoreError('renewal_response_state')
            encrypted = self._cipher.seal(record_id, self.response_domain, encoded, response.body)
            self._sql('UPDATE '+ATTEMPTS+' SET receipt_header=%s,receipt_ciphertext=%s,state=%s '
                'WHERE name=%s AND state=%s', (encoded.decode(), encrypted, 'RESPONSE_RETAINED', record_id, 'RESERVED'))
            self._changed_once()
            self._sql('UPDATE '+TABLE+' SET state=%s WHERE name=%s AND state=%s AND renewal_attempt=%s',
                ('RENEWAL_RESPONSE', renewal_id, 'RENEWAL_PENDING', record_id))
            self._changed_once()
            return True

    def admit_renewal_response(self, renewal_id, *, observed_at):
        """Bind a retained candidate; caller owns commit. Active fields stay old."""
        with self._operation():
            preparation, material, pause, row = self._context(renewal_id, paused_head=True)
            if row['state'] not in RECEIVED_STATES:
                raise DispatchStoreError('renewal_response_not_retained')
            header, receipt, body = self._bound_attempt(row['renewal_attempt'], preparation, material, pause, row)
            if receipt is None:
                raise DispatchStoreError('renewal_response_missing')
            intent = dict(public_key_sha256=preparation['new_public_key_sha256'], csr_sha256=preparation['csr_sha256'],
                seller_tax_id=preparation['seller_tax_id'], csr_serial=_configuration(material.old['custom_csr_config'])['csr.serial.number'])
            issued = None
            try:
                issued = parse_renewed_csid(receipt['http_status'], body, intent=intent, csr=material.csr, observed_at=observed_at)
            except OnboardingResponseError:
                pass
            if issued is None:
                raise DispatchStoreError('renewal_response_binding_review')
            desired = 'RENEWAL_CCSID_READY' if receipt['http_status'] == 428 else 'RENEWAL_FINAL_READY'
            if row['state'] not in ('RENEWAL_RESPONSE',desired):
                raise DispatchStoreError('renewal_response_purpose')
            if desired == 'RENEWAL_FINAL_READY':
                from .renewal_epoch import RenewalEpochStore
                RenewalEpochStore(self.owner,credential_owner_doctype=preparation['owner_doctype']).bind_candidate(
                    preparation,pause,header,receipt,issued,owner=self.owner,create=row['state']=='RENEWAL_RESPONSE')
            elif self._sql('SELECT candidate_epoch_id FROM '+TABLE+' WHERE name=%s LOCK IN SHARE MODE NOWAIT',
                    (renewal_id,))[0]['candidate_epoch_id'] is not None:
                raise DispatchStoreError('renewal_compliance_unexpected_epoch')
            if row['state'] == desired:
                return issued, True
            self._sql('UPDATE '+TABLE+' SET state=%s WHERE name=%s AND state=%s AND renewal_attempt=%s',
                (desired, renewal_id, 'RENEWAL_RESPONSE', header['record_id']))
            self._changed_once()
            return issued, False
