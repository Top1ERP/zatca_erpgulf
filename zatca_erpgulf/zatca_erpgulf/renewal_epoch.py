"""Retain an inactive successor epoch from an exact verified renewal receipt.

This is certificate-ledger registration, not renewal transport or activation.
The old unit selector, credentials, ICV/PIH and original custody stay intact.
The successor has no PIH seed until a separate reviewed activation establishes
the renewal seed policy. Missing pointers never reconstruct an existing epoch.
"""

from datetime import datetime
from uuid import uuid4

from .dispatch_record_codec import _identifier, encode_record_header, decode_record_header
from .dispatch_store import DispatchStoreError, _fingerprint
from .egs_unit_store import EGSUnitStore, certificate_epoch_key
from .epoch_activation import active_epoch_proof
from .onboarding_response import IssuedCSID
from .renewal_custody import sha256


BODY = b'zatca-native-renewal-epoch/v1'
SEED_POLICY = 'DEFERRED_RENEWAL_ACTIVATION'
FIELDS = ('record_id','unit_id','owner_key','owner_doctype','owner_name','company','environment','seller_tax_id',
    'previous_chain','epoch_number','epoch_certificate_key','certificate_sha256','public_key_sha256',
    'renewal_id','renewal_attempt','preparation_sha256','pause_sha256','request_sha256','receipt_header_sha256',
    'unit_header_sha256','parent_activation_sha256','old_certificate_sha256','old_public_key_sha256',
    'old_chain_version','old_last_icv','old_previous_hash','old_tail_issuance','unit_version',
    'registered_by','registered_at_utc','seed_policy')


def validate_epoch_header(header):
    if type(header) is not dict or set(header) != set(FIELDS):
        raise DispatchStoreError('renewal_epoch_fields')
    for key in ('record_id','unit_id','previous_chain','renewal_id','renewal_attempt'):
        _identifier(header[key])
    if header['old_tail_issuance'] is not None: _identifier(header['old_tail_issuance'])
    for key in ('owner_key','epoch_certificate_key','certificate_sha256','public_key_sha256',
            'preparation_sha256','pause_sha256','request_sha256','receipt_header_sha256',
            'unit_header_sha256','parent_activation_sha256','old_certificate_sha256','old_public_key_sha256'):
        _fingerprint(header[key])
    if (header['record_id'] in (header['unit_id'],header['previous_chain'],header['renewal_id'])
            or header['owner_doctype'] not in ('Company','ZATCA Multiple Setting')
            or header['epoch_certificate_key'] != certificate_epoch_key(header['environment'],header['certificate_sha256'])
            or header['certificate_sha256'] == header['old_certificate_sha256']
            or header['seed_policy'] != SEED_POLICY
            or any(type(header[key]) is not int or not minimum <= header[key] < 2**31
                for key,minimum in (('epoch_number',2),('unit_version',1),('old_chain_version',1)))):
        raise DispatchStoreError('renewal_epoch_binding')
    from .dispatch_store import _counter
    _counter(header['old_last_icv'],zero=True)
    for key in ('owner_name','company','seller_tax_id','registered_by','old_previous_hash'):
        value = header[key]
        if type(value) is not str or not 0 < len(value) <= 140 or value != value.strip() or any(ord(c)<32 for c in value):
            raise DispatchStoreError('renewal_epoch_identity')
    if header['registered_by'] == 'Guest': raise DispatchStoreError('renewal_epoch_actor')
    try:
        clock = datetime.strptime(header['registered_at_utc'],'%Y-%m-%dT%H:%M:%S.%f')
        valid = clock.strftime('%Y-%m-%dT%H:%M:%S.%f') == header['registered_at_utc']
    except (TypeError,ValueError): valid = False
    if not valid: raise DispatchStoreError('renewal_epoch_clock')
    return encode_record_header(header)


class RenewalEpochStore(EGSUnitStore):
    """Called inside the same owned transaction as renewal candidate admission."""

    def bind_candidate(self, preparation, pause, request, receipt, issued, *, owner, create):
        with self._operation():
            if request['http_method']=='POST':
                from .renewal_followup import validate_header
                validate_header(dict(request))
            else:
                from .renewal_exchange import validate_renewal_request
                validate_renewal_request(dict(request))
            old = self.lock_recorded_chain(preparation['old_chain'],preparation['owner_key'])
            parent = active_epoch_proof(self,old)
            if (type(issued) is not IssuedCSID or receipt['http_status'] != 200
                    or request['http_method'] not in ('PATCH','POST') or request['endpoint'] != 'production/csids'
                    or request['chain'] != preparation['record_id'] or request['old_chain'] != old['record_id']
                    or any(old[key] != pause[key] for key in ('last_icv','previous_hash','tail_issuance'))
                    or issued.public_key_sha256 != preparation['new_public_key_sha256']):
                raise DispatchStoreError('renewal_epoch_candidate_required')
            links = self._sql('SELECT native_unit_id,epoch_number,epoch_certificate_key FROM `tabZATCA Issuing Chain` '
                'WHERE name=%s LOCK IN SHARE MODE NOWAIT',(old['record_id'],))[0]
            units = self._sql('SELECT record_id,active_epoch_id,state_version,SUBSTRING(identity_header,1,8193) AS header '
                'FROM `tabZATCA EGS Unit` WHERE record_id=%s FOR UPDATE NOWAIT',(links['native_unit_id'],))
            if (len(units) != 1 or units[0]['active_epoch_id'] != old['record_id']
                    or type(links['epoch_number']) is not int or not 1 <= links['epoch_number'] < 2**31-1):
                raise DispatchStoreError('renewal_epoch_parent_selector')
            unit = units[0]
            identity = decode_record_header(unit['header'].encode())
            if identity['company'] != preparation['company'] or identity['identity_key'] != preparation['egs_identity_key']:
                raise DispatchStoreError('renewal_epoch_logical_identity')
            expected = dict(unit_id=unit['record_id'],owner_key=old['owner_key'],owner_doctype=old['owner_doctype'],
                owner_name=old['owner_name'],company=preparation['company'],environment=old['environment'],
                seller_tax_id=old['seller_tax_id'],previous_chain=old['record_id'],epoch_number=links['epoch_number']+1,
                epoch_certificate_key=certificate_epoch_key(old['environment'],issued.certificate_sha256),
                certificate_sha256=issued.certificate_sha256,public_key_sha256=issued.public_key_sha256,
                renewal_id=preparation['record_id'],renewal_attempt=request['record_id'],
                preparation_sha256=sha256(encode_record_header(dict(preparation))),pause_sha256=sha256(encode_record_header(pause)),
                request_sha256=request['request_sha256'],receipt_header_sha256=sha256(encode_record_header(dict(receipt))),
                unit_header_sha256=sha256(unit['header'].encode()),parent_activation_sha256=sha256(encode_record_header(parent)),
                old_certificate_sha256=old['certificate_sha256'],old_public_key_sha256=old['public_key_sha256'],
                old_last_icv=old['last_icv'],old_previous_hash=old['previous_hash'],old_tail_issuance=old['tail_issuance'],
                unit_version=unit['state_version'],seed_policy=SEED_POLICY)
            pointers = self._sql('SELECT candidate_epoch_id FROM `tabZATCA CSID Renewal` WHERE name=%s '
                'AND pending_owner_key=%s FOR UPDATE NOWAIT',(preparation['record_id'],preparation['owner_key']))
            if len(pointers) != 1: raise DispatchStoreError('renewal_epoch_pending_binding')
            candidate_id = pointers[0]['candidate_epoch_id']
            if not create:
                _identifier(candidate_id)
                self._verify(candidate_id,expected,old)
                return candidate_id
            if candidate_id is not None:
                raise DispatchStoreError('renewal_epoch_partial_pointer')
            # Current unique predecessor/certificate slots prevent forks and
            # duplicate certificates, even across different saved owners.
            conflicts = self._sql('SELECT name FROM `tabZATCA Issuing Chain` WHERE previous_epoch_chain=%s '
                'OR epoch_certificate_key=%s LIMIT 1 LOCK IN SHARE MODE NOWAIT',
                (old['record_id'],expected['epoch_certificate_key']))
            if conflicts: raise DispatchStoreError('renewal_epoch_existing_history')
            candidate_id = str(uuid4())
            clock = owner.utc_now()
            header = dict(expected,record_id=candidate_id,old_chain_version=old['state_version'],
                registered_by=owner.actor,registered_at_utc=clock.strftime('%Y-%m-%dT%H:%M:%S.%f'))
            encoded = validate_epoch_header(header)
            values = {key:header[key] for key in ('record_id','owner_key','owner_doctype','owner_name',
                'environment','seller_tax_id','certificate_sha256','public_key_sha256','epoch_number','epoch_certificate_key')}
            values.update(name=candidate_id,native_unit_id=unit['record_id'],previous_epoch_chain=old['record_id'],
                registration_kind='RENEWED_CSID',registration_evidence_sha256=sha256(encoded+BODY),
                registration_header=encoded.decode(),registration_ciphertext=self._cipher.seal(candidate_id,'egs-renewal-epoch',encoded,BODY),
                active=0,active_owner_key=None,last_icv='0',previous_hash=None,tail_issuance=None,active_attempt=None,state_version=0,
                owner=owner.actor,modified_by=owner.actor,creation=clock,modified=clock,docstatus=0)
            self._insert('`tabZATCA Issuing Chain`',values)
            self._sql('UPDATE `tabZATCA CSID Renewal` SET candidate_epoch_id=%s WHERE name=%s '
                'AND state=%s AND pending_owner_key=%s AND candidate_epoch_id IS NULL',
                (candidate_id,preparation['record_id'],
                 'RENEWAL_RESPONSE' if request['http_method']=='PATCH' else 'RENEWAL_FINAL_RESPONSE',preparation['owner_key']))
            self._changed_once()
            self._verify(candidate_id,expected,old)
            return candidate_id

    def _verify(self, candidate_id, expected, old):
        chain = self.lock_recorded_chain(candidate_id,old['owner_key'])
        rows = self._sql('SELECT native_unit_id,epoch_number,previous_epoch_chain,epoch_certificate_key,'
            'SUBSTRING(registration_header,1,8193) AS header,SUBSTRING(registration_ciphertext,1,513) AS ciphertext,'
            'activation_header,activation_ciphertext FROM `tabZATCA Issuing Chain` WHERE name=%s LOCK IN SHARE MODE NOWAIT',
            (candidate_id,))
        if len(rows) != 1: raise DispatchStoreError('renewal_epoch_missing')
        row = rows[0]
        if (any(type(row[key]) is not str or not 0 < len(row[key]) <= bound
                for key,bound in (('header',8192),('ciphertext',512)))
                or any(row[key] not in (None,'') for key in ('activation_header','activation_ciphertext'))):
            raise DispatchStoreError('renewal_epoch_envelope')
        encoded = row['header'].encode()
        header = dict(decode_record_header(encoded)); validate_epoch_header(header)
        if (header['record_id'] != candidate_id or any(header[key] != value for key,value in expected.items())
                or header['old_chain_version'] > old['state_version']
                or any(chain[key] != header[key] for key in ('owner_key','owner_doctype','owner_name','environment',
                    'seller_tax_id','certificate_sha256','public_key_sha256'))
                or row['native_unit_id'] != header['unit_id'] or row['epoch_number'] != header['epoch_number']
                or row['previous_epoch_chain'] != header['previous_chain'] or row['epoch_certificate_key'] != header['epoch_certificate_key']
                or chain['registration_evidence_sha256'] != sha256(encoded+BODY)
                or chain['registration_kind'] != 'RENEWED_CSID' or chain['active'] != 0
                or chain['active_owner_key'] is not None or chain['last_icv'] != '0' or chain['previous_hash'] is not None
                or chain['tail_issuance'] is not None or chain['active_attempt'] is not None or chain['state_version'] != 0
                or self._cipher.open(candidate_id,'egs-renewal-epoch',encoded,row['ciphertext']) != BODY):
            raise DispatchStoreError('renewal_epoch_saved_binding')
        return header
