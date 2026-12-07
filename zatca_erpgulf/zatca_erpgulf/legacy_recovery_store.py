"""Atomic recovery reservations and raw receipts; never regenerate an invoice.

Every receipt is retained before interpretation. Incomplete earlier calls stay
visible after a later matching response. These are separate legacy records,
never imported into the generated native ledger or its ICV/PIH progression.
"""

from datetime import timedelta
from uuid import uuid4

from .chain_registration import reason_bytes
from .dispatch_record_codec import decode_record_header, encode_record_header, _identifier
from .dispatch_store import DispatchStoreError, MAX_CIPHERTEXT_CHARS
from .legacy_delivery_codec import TABLE as REVIEW_TABLE, sha
from .legacy_delivery_review import LegacyDeliveryReviewStore
from .legacy_recovery_codec import (
    TABLE, DOCTYPE, INDEX_FIELDS, FIELDS, REQUEST_DOMAIN, RESPONSE_DOMAIN, MAX_RESPONSE_BYTES,
    attempt_key, validate_request, validate_receipt, check_reason, stamp,
)
from .native_identity_inventory import require_range_engines
from .native_registration import _saved
from .native_response import assess_native_receipt
from .native_transport import NativeResponse


MATCHED = frozenset(('REPORTING_MATCHED', 'REPORTING_DUPLICATE_MATCHED', 'CLEARANCE_MATCHED', 'CLEARANCE_DUPLICATE_MATCHED'))
RETRYABLE = frozenset(('AUTHORIZATION_FAILED', 'TECHNICAL_FAILURE', 'UNCONFIRMED', 'DUPLICATE_REVIEW_REQUIRED'))
LEASE_SECONDS = 120
MAX_ATTEMPTS = 128


class LegacyRecoveryStore(LegacyDeliveryReviewStore):
    def __init__(self, owner):
        super().__init__(owner)
        self.owner = owner
        self._sql('SELECT name FROM '+TABLE+' LIMIT 0')
        require_range_engines(owner, ('tab'+DOCTYPE,))
        indexes = self._sql('SELECT INDEX_NAME AS index_name,NON_UNIQUE AS non_unique,SEQ_IN_INDEX AS position,'
            'COLUMN_NAME AS column_name,SUB_PART AS prefix FROM information_schema.statistics '
            'WHERE table_schema=DATABASE() AND table_name=%s', ('tab'+DOCTYPE,))
        for field in ('record_id', 'attempt_key', 'previous_attempt', 'active_owner_key'):
            if not any(row['column_name'] == field and row['non_unique'] == 0 and row['position'] == 1
                    and row['prefix'] is None and sum(other['index_name'] == row['index_name'] for other in indexes) == 1
                    for row in indexes):
                raise DispatchStoreError('legacy_recovery_storage_index')
        columns = self._sql('SELECT TABLE_NAME AS table_name,COLUMN_NAME AS field,DATA_TYPE AS kind,'
            'CHARACTER_MAXIMUM_LENGTH AS capacity FROM information_schema.columns WHERE table_schema=DATABASE() '
            'AND table_name IN (%s,%s,%s)', ('tab'+DOCTYPE, 'tabZATCA Legacy Delivery Review', 'tabZATCA Issuing Chain'))
        found = {(r['table_name'],r['field']):r for r in columns}
        for field in ('header', 'reason_ciphertext', 'receipt_header', 'receipt_ciphertext'):
            if found.get(('tab'+DOCTYPE,field),{}).get('kind') != 'longtext':
                raise DispatchStoreError('legacy_recovery_storage_columns')
        for table,field in [('tab'+DOCTYPE,f) for f in INDEX_FIELDS if f != 'attempt_number']+[
                ('tab'+DOCTYPE,'active_owner_key'),('tabZATCA Issuing Chain','legacy_recovery_attempt'),
                ('tabZATCA Legacy Delivery Review','last_attempt'),('tabZATCA Legacy Delivery Review','active_attempt')]:
            c = found.get((table,field),{})
            if c.get('kind') not in ('char','varchar') or type(c.get('capacity')) is not int or c['capacity'] < 64:
                raise DispatchStoreError('legacy_recovery_storage_columns')
        for table,field in (('tab'+DOCTYPE,'attempt_number'),('tabZATCA Legacy Delivery Review','state_version')):
            if found.get((table,field),{}).get('kind') != 'int':
                raise DispatchStoreError('legacy_recovery_storage_columns')

    def attempt(self, identifier, *, receipt=False):
        _identifier(identifier)
        extra = ',SUBSTRING(receipt_ciphertext,1,%s) AS receipt_ciphertext' if receipt else ''
        rows = self._sql('SELECT name,'+','.join('`'+f+'`' for f in INDEX_FIELDS)+
            ',active_owner_key,SUBSTRING(header,1,32769) AS header,'
            'SUBSTRING(reason_ciphertext,1,8193) AS reason_ciphertext,'
            'SUBSTRING(receipt_header,1,32769) AS receipt_header'+extra+' FROM '+TABLE+
            ' WHERE name=%s FOR UPDATE NOWAIT', (MAX_CIPHERTEXT_CHARS+1,identifier) if receipt else (identifier,))
        if len(rows) != 1: raise DispatchStoreError('legacy_recovery_attempt_missing')
        row = rows[0]
        if type(row['header']) is not str or not 0 < len(row['header']) <= 32768:
            raise DispatchStoreError('legacy_recovery_header_size')
        header = dict(decode_record_header(row['header'].encode())); validate_request(header)
        if row['name'] != identifier or any(row[f] != header[f] for f in INDEX_FIELDS):
            raise DispatchStoreError('legacy_recovery_index_binding')
        return header,row

    def open_attempt(self, identifier):
        header,row = self.attempt(identifier)
        reason = self._cipher.open(identifier,REQUEST_DOMAIN,validate_request(header),row['reason_ciphertext'])
        check_reason(header,reason)
        receipt,body = None,None
        if row['receipt_header'] not in (None,''):
            if type(row['receipt_header']) is not str or len(row['receipt_header']) > 32768:
                raise DispatchStoreError('legacy_recovery_receipt_size')
            receipt = dict(decode_record_header(row['receipt_header'].encode()))
            encoded = validate_receipt(receipt,header)
            _header,full = self.attempt(identifier,receipt=True)
            framed = self._cipher.open(identifier,RESPONSE_DOMAIN,encoded,full['receipt_ciphertext'])
            body=framed[1:]
            if not framed.startswith(b'\x01') or len(body) > MAX_RESPONSE_BYTES or sha(body) != receipt['response_sha256']:
                raise DispatchStoreError('legacy_recovery_response_binding')
        elif self._sql('SELECT name FROM '+TABLE+' WHERE name=%s AND COALESCE(receipt_ciphertext,\'\')<>\'\'',(identifier,)):
            raise DispatchStoreError('legacy_recovery_partial_response')
        return header,row,receipt,body

    @staticmethod
    def state(row):
        if type(row.get('state_version')) is not int or not 0 <= row['state_version'] < 2**31-1:
            raise DispatchStoreError('legacy_recovery_review_revision')
        for field in ('last_attempt','active_attempt'):
            if row[field] is not None: _identifier(row[field])
        if row['active_attempt'] is not None and row['last_attempt'] != row['active_attempt']:
            raise DispatchStoreError('legacy_recovery_review_pointer')

    def history(self, loaded, *, runtime):
        """Exhausted ordered attempts, current ACL, exact parent/fallback custody."""
        return self._history(loaded.row, loaded.retained,
            require_access=lambda identifier: _saved(runtime,DOCTYPE,identifier,self.owner.actor))

    def source_history(self, row, retained, *, runtime):
        """Internal assessment under current saved Source/Company READ.

        Ordinary fiscal publication does not expose operator reasons or raw
        response logs. Recheck actual saved rows against authenticated recovery
        identity rather than accepting a role/status/approved flag from a caller.
        The publication reader separately authenticates its reviewed Source copy.
        """
        header = self.header(row)
        if dict(retained.header) != header:
            raise DispatchStoreError('legacy_publication_delivery_binding')
        source = _saved(runtime,header['source_doctype'],header['source_name'],self.owner.actor)
        _saved(runtime,'Company',header['company'],self.owner.actor)
        if (source.get('company') != header['company'] or source.get('docstatus') != 1
                or source.get('custom_uuid') != header['invoice_uuid']
                or str(source.get('custom_zatca_icv')) != header['icv']
                or source.get('custom_zatca_issuing_unit') != header['source_unit']):
            raise DispatchStoreError('legacy_publication_source_identity')
        return self._history(row, retained, require_access=lambda identifier: self.owner.require_owner())

    def _history(self, review_row, retained, *, require_access):
        self.state(review_row)
        original = dict(retained.header); previous = None; after = 0
        values = []; matched = unknown = 0
        while True:
            rows = self._sql('SELECT name,attempt_number FROM '+TABLE+' WHERE delivery_review=%s '
                'AND attempt_number>%s ORDER BY attempt_number LIMIT 32 FOR UPDATE NOWAIT', (original['record_id'],after))
            if not rows: break
            for candidate in rows:
                if after >= MAX_ATTEMPTS: raise DispatchStoreError('legacy_recovery_history_limit')
                require_access(candidate['name'])
                request,row,receipt,body = self.open_attempt(candidate['name'])
                if (request['attempt_number'] != after+1 or request['delivery_review'] != original['record_id']
                        or request['delivery_header_sha256'] != sha(encode_record_header(original))
                        or request['request_sha256'] != original['artifact_sha256']
                        or request['owner_key'] != original['owner_key'] or request['unit_id'] != original['unit_id']
                        or request['environment'] != original['environment'] or request['base_url_sha256'] != original['base_url_sha256']
                        or row['active_owner_key'] not in (None,original['owner_key'])):
                    raise DispatchStoreError('legacy_recovery_original_binding')
                if previous is not None:
                    p = previous['request']; pr = previous['receipt']
                    if request['previous_attempt'] != p['record_id'] or request['previous_fence'] != p['fence_token']:
                        raise DispatchStoreError('legacy_recovery_parent_binding')
                    # The locked reservation retained exactly what was known.
                    # A late response or adjusted UTC clock cannot rewrite it.
                    observed = request['previous_receipt_sha256'] is not None
                    if observed and (pr is None or request['previous_receipt_sha256']!=sha(encode_record_header(pr))):
                        raise DispatchStoreError('legacy_recovery_parent_receipt_binding')
                    if request['mode'] == 'retry':
                        if request['endpoint'] != p['endpoint'] or request['fallback_attempt'] != p['fallback_attempt']:
                            raise DispatchStoreError('legacy_recovery_retry_operation')
                        if (observed and previous['outcome'] not in RETRYABLE or not observed
                                and stamp(request['created_at_utc']) < stamp(p['lease_expires_at_utc'])):
                            raise DispatchStoreError('legacy_recovery_retry_evidence')
                    elif not observed or previous['outcome'] != 'CLEARANCE_DISABLED':
                        raise DispatchStoreError('legacy_recovery_fallback_evidence')
                fallback = None
                if request['endpoint'] != original['endpoint']:
                    if original['endpoint'] != 'invoices/clearance/single' or request['fallback_attempt'] is None:
                        raise DispatchStoreError('legacy_recovery_operation_binding')
                    require_access(request['fallback_attempt'])
                    fh,_row,fr,fb = self.open_attempt(request['fallback_attempt'])
                    if (fr is None or fh['delivery_review'] != original['record_id'] or fr['http_status'] != 303
                            or fh['endpoint'] != original['endpoint'] or fh['request_sha256'] != original['artifact_sha256']):
                        raise DispatchStoreError('legacy_recovery_fallback_evidence')
                    fallback = (dict(fr,issuance=original['record_id']),fb)
                elif request['fallback_attempt'] is not None:
                    raise DispatchStoreError('legacy_recovery_operation_binding')
                outcome = None; assessment = None
                if receipt is not None:
                    assessment = assess_native_receipt(original,retained.request_bytes,
                        dict(receipt,issuance=original['record_id']),body,fallback_receipt=fallback)
                    outcome = assessment.outcome
                    matched += outcome in MATCHED
                else: unknown += 1
                item = dict(request=request,receipt=receipt,outcome=outcome,active=row['active_owner_key'] is not None,
                    assessment=assessment)
                values.append(item); previous=item; after=request['attempt_number']
        if (review_row['last_attempt'] != (None if previous is None else previous['request']['record_id'])
                or any(v['active'] != (v['request']['record_id'] == review_row['active_attempt']) for v in values)):
            raise DispatchStoreError('legacy_recovery_review_pointer')
        return dict(attempts=values,matched=matched,unknown=unknown,
            closed=bool(matched and not unknown and review_row['active_attempt'] is None))

    def reserve(self, loaded, history, *, chain, mode, reason, previous_attempt=None, previous_fence=None):
        """Hold owner/chain and review together; exact explicit retry fences only."""
        self.state(loaded.row); original=dict(loaded.retained.header); now=self.owner.utc_now()
        reason_data=reason_bytes(reason); attempts=history['attempts']; prior=attempts[-1] if attempts else None
        if mode not in ('initial','retry','fallback') or history['matched'] or len(attempts)>=MAX_ATTEMPTS:
            raise DispatchStoreError('legacy_recovery_new_attempt_refused')
        if prior is None:
            if mode != 'initial' or previous_attempt is not None or previous_fence is not None:
                raise DispatchStoreError('legacy_recovery_prior_required')
            endpoint=original['endpoint']; fallback=None
        else:
            p=prior['request']
            if (mode=='initial' or previous_attempt!=p['record_id'] or previous_fence!=p['fence_token']):
                raise DispatchStoreError('legacy_recovery_explicit_retry_required')
            if mode=='fallback':
                if prior['outcome']!='CLEARANCE_DISABLED':raise DispatchStoreError('legacy_recovery_fallback_evidence')
                endpoint='invoices/reporting/single'; fallback=p['record_id']
            else:
                if (prior['receipt'] is None and now<stamp(p['lease_expires_at_utc']) or prior['receipt'] is not None
                        and prior['outcome'] not in RETRYABLE):
                    raise DispatchStoreError('legacy_recovery_retry_evidence')
                endpoint=p['endpoint'];fallback=p['fallback_attempt']
        holds=self._sql('SELECT legacy_recovery_attempt FROM `tabZATCA Issuing Chain` WHERE name=%s FOR UPDATE NOWAIT',(chain['record_id'],))
        expected=loaded.row['active_attempt']
        if len(holds)!=1 or holds[0]['legacy_recovery_attempt']!=expected:
            raise DispatchStoreError('legacy_recovery_chain_hold')
        active=self._sql('SELECT record_id FROM '+TABLE+' WHERE active_owner_key=%s FOR UPDATE NOWAIT',(original['owner_key'],))
        if (expected is None and active or expected is not None
                and (len(active)!=1 or active[0]['record_id']!=expected)):
            raise DispatchStoreError('legacy_recovery_owner_hold')
        if expected is not None:
            self._sql('UPDATE '+TABLE+' SET active_owner_key=NULL WHERE name=%s AND active_owner_key=%s',
                (expected,original['owner_key']));self._changed_once()
        identifier=str(uuid4()); number=len(attempts)+1
        header=dict(profile='LEGACY_RECOVERY_ATTEMPT_V1',record_id=identifier,delivery_review=original['record_id'],
            attempt_key=attempt_key(original['record_id'],number),previous_attempt=previous_attempt,previous_fence=previous_fence,
            previous_receipt_sha256=None if prior is None or prior['receipt'] is None else sha(encode_record_header(prior['receipt'])),
            fallback_attempt=fallback,attempt_number=number,fence_token=str(uuid4()),mode=mode,unit_id=original['unit_id'],
            owner_key=original['owner_key'],chain=chain['record_id'],environment=original['environment'],endpoint=endpoint,
            base_url_sha256=original['base_url_sha256'],delivery_header_sha256=sha(encode_record_header(original)),
            request_sha256=original['artifact_sha256'],created_by=self.owner.actor,created_at_utc=now.strftime('%Y-%m-%dT%H:%M:%S.%f'),
            lease_expires_at_utc=(now+timedelta(seconds=LEASE_SECONDS)).strftime('%Y-%m-%dT%H:%M:%S.%f'),reason_sha256=sha(reason_data))
        encoded=validate_request(header)
        values={f:header[f] for f in INDEX_FIELDS}
        values.update(name=identifier,active_owner_key=original['owner_key'],header=encoded.decode(),
            reason_ciphertext=self._cipher.seal(identifier,REQUEST_DOMAIN,encoded,reason_data),
            owner=self.owner.actor,modified_by=self.owner.actor,creation=now,modified=now,docstatus=0)
        fields=tuple(values)
        self._sql('INSERT INTO '+TABLE+' ('+','.join('`'+f+'`' for f in fields)+') VALUES ('+','.join('%s' for _ in fields)+')',tuple(values[f] for f in fields))
        self._sql('UPDATE '+REVIEW_TABLE+' SET last_attempt=%s,active_attempt=%s,state_version=state_version+1 '
            'WHERE name=%s AND last_attempt <=> %s AND active_attempt <=> %s AND state_version=%s',
            (identifier,identifier,original['record_id'],loaded.row['last_attempt'],expected,loaded.row['state_version']));self._changed_once()
        self._sql('UPDATE `tabZATCA Issuing Chain` SET legacy_recovery_attempt=%s WHERE name=%s AND legacy_recovery_attempt <=> %s',
            (identifier,chain['record_id'],expected));self._changed_once()
        saved,_row,_receipt,_body=self.open_attempt(identifier)
        if saved!=header:raise DispatchStoreError('legacy_recovery_reservation_readback')
        return header

    def retain(self, invocation, response):
        """Late raw evidence outlives source rights; invocation binds its ticket."""
        if type(response) is not NativeResponse or type(response.body) is not bytes or len(response.body)>MAX_RESPONSE_BYTES:
            raise DispatchStoreError('legacy_recovery_response_shape')
        request,row=self.attempt(invocation.attempt_id,receipt=True)
        if (sha(validate_request(request))!=invocation.attempt_sha256 or request['created_by']!=self.owner.actor
                or request['fence_token']!=invocation.fence_token or request['delivery_review']!=invocation.review_id
                or request['request_sha256']!=invocation.request_sha256 or request['chain']!=invocation.chain_id):
            raise DispatchStoreError('legacy_recovery_response_owner')
        if row['receipt_header'] not in (None,''):
            _h,_r,receipt,body=self.open_attempt(invocation.attempt_id)
            if receipt['http_status']!=response.http_status or receipt['request_id']!=response.request_id or body!=response.body:
                raise DispatchStoreError('legacy_recovery_response_conflict')
            return False
        if row['receipt_ciphertext'] not in (None,''):
            raise DispatchStoreError('legacy_recovery_partial_response')
        receipt=dict(request,http_status=response.http_status,request_id=response.request_id,response_sha256=sha(response.body),
            received_at_utc=self.owner.utc_now().strftime('%Y-%m-%dT%H:%M:%S.%f'))
        encoded=validate_receipt(receipt,request)
        self._sql('UPDATE '+TABLE+' SET receipt_header=%s,receipt_ciphertext=%s WHERE name=%s '
            'AND receipt_header IS NULL AND receipt_ciphertext IS NULL',
            (encoded.decode(),self._cipher.seal(request['record_id'],RESPONSE_DOMAIN,encoded,b'\x01'+response.body),request['record_id']));self._changed_once()
        return True

    def settle(self, invocation):
        """Release only this completed call's slots, after raw custody committed.

        Any local compare failure leaves the already committed response intact.
        A late older response cannot release a replacement attempt's hold.
        """
        request,_row,receipt,_body=self.open_attempt(invocation.attempt_id)
        if (self.owner.site!=invocation.site or self.owner.actor!=invocation.actor or receipt is None
                or sha(validate_request(request))!=invocation.attempt_sha256
                or request['fence_token']!=invocation.fence_token or request['delivery_review']!=invocation.review_id):
            raise DispatchStoreError('legacy_recovery_settlement_binding')
        review=self.rows('name=%s',(invocation.review_id,))
        if len(review)!=1:raise DispatchStoreError('legacy_recovery_review_missing')
        self.state(review[0])
        if review[0]['active_attempt']==request['record_id']:
            self._sql('UPDATE '+REVIEW_TABLE+' SET active_attempt=NULL,state_version=state_version+1 '
                'WHERE name=%s AND active_attempt=%s AND last_attempt=%s AND state_version=%s',
                (invocation.review_id,request['record_id'],request['record_id'],review[0]['state_version']));self._changed_once()
            self._sql('UPDATE `tabZATCA Issuing Chain` SET legacy_recovery_attempt=NULL WHERE name=%s AND legacy_recovery_attempt=%s',
                (request['chain'],request['record_id']));self._changed_once()
            self._sql('UPDATE '+TABLE+' SET active_owner_key=NULL WHERE name=%s AND active_owner_key=%s',
                (request['record_id'],request['owner_key']));self._changed_once()
            return True
        return False
