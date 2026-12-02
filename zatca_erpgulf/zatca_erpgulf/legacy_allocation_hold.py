"""Owned, reversible pause of legacy ICV allocation at an observed saved head.

This is not a fleet drain, transport fence, counter retirement or native epoch
activation. Already prepared documents and in-flight HTTP need separate custody
and operational treatment. No caller-supplied stopped/approved flag is accepted.
"""

from dataclasses import dataclass
from datetime import datetime
import hashlib
from uuid import uuid4

from .dispatch_record_codec import _identifier, decode_record_header, encode_record_header
from .dispatch_store import DispatchStore, DispatchStoreError, _counter, _fingerprint
from .egs_unit_store import TABLE as UNIT_TABLE
from .legacy_unit_store import BODY as UNIT_BODY, validate_legacy_unit_header
from .native_identity_inventory import require_range_engines, require_range_isolation


TABLE = '`tabZATCA Legacy Allocation Hold`'
PAUSE_DOMAIN = 'legacy-allocation-pause'
RESUME_DOMAIN = 'legacy-allocation-resume'
BODY = b'zatca-legacy-allocation-control/v1'
FIELDS = ('record_id','review_id','unit_id','owner_key','owner_doctype','owner_name','company',
    'environment','seller_tax_id','certificate_sha256','public_key_sha256','legacy_counter',
    'source_unit','last_icv','previous_hash','review_evidence_sha256','unit_header_sha256',
    'paused_by','paused_at_utc')
RESUME_FIELDS = (*FIELDS,'pause_sha256','resumed_by','resumed_at_utc')


@dataclass(frozen=True, repr=False)
class AllocationHoldResult:
    hold_id: str
    unit_id: str
    review_id: str
    state: str
    last_icv: str
    reused: bool


def _clock(value):
    try:
        clock = datetime.strptime(value,'%Y-%m-%dT%H:%M:%S.%f')
        valid = clock.strftime('%Y-%m-%dT%H:%M:%S.%f') == value
    except (TypeError,ValueError): valid = False
    if not valid: raise DispatchStoreError('legacy_allocation_clock')


def validate_header(header, *, resumed=False):
    if type(header) is not dict or set(header) != set(RESUME_FIELDS if resumed else FIELDS):
        raise DispatchStoreError('legacy_allocation_header_fields')
    for key in ('record_id','review_id','unit_id'): _identifier(header[key])
    if header['record_id'] in (header['review_id'],header['unit_id']):
        raise DispatchStoreError('legacy_allocation_identity')
    for key in ('owner_key','certificate_sha256','public_key_sha256','review_evidence_sha256','unit_header_sha256'):
        _fingerprint(header[key])
    _counter(header['last_icv'])
    for key in ('owner_name','company','seller_tax_id','legacy_counter','source_unit','previous_hash','paused_by'):
        _name(header[key])
    if (header['owner_doctype'] not in ('Company','ZATCA Multiple Setting')
            or header['environment'] not in ('Sandbox','Simulation','Production')
            or header['source_unit'].startswith('egs:')):
        raise DispatchStoreError('legacy_allocation_binding')
    _clock(header['paused_at_utc'])
    if header['paused_by'] == 'Guest': raise DispatchStoreError('legacy_allocation_actor')
    if resumed:
        _fingerprint(header['pause_sha256']); _name(header['resumed_by']); _clock(header['resumed_at_utc'])
        if header['resumed_by'] == 'Guest' or header['resumed_at_utc'] < header['paused_at_utc']:
            raise DispatchStoreError('legacy_allocation_actor_or_clock')
    return encode_record_header(header)


def _name(value):
    if type(value) is not str or not 0 < len(value) <= 140 or value != value.strip() or any(ord(c)<32 for c in value):
        raise DispatchStoreError('legacy_allocation_identity')


class LegacyAllocationStore(DispatchStore):
    def __init__(self, runtime, owner):
        super().__init__(owner.database,storage_namespace=owner.storage_namespace,
            cipher=owner.cipher,owner_check=owner.owner_current)
        self._runtime, self._owner = runtime, owner
        tables = ('tabZATCA Legacy Allocation Hold','tabZATCA ICV Counter','tabZATCA Issuing Chain','tabZATCA EGS Unit')
        for table in tables: self._sql('SELECT name FROM `'+table+'` LIMIT 0')
        require_range_isolation(owner); require_range_engines(owner,tables)
        for table, fields in (('tabZATCA Legacy Allocation Hold',('record_id','review_id','active_owner_key')),
                ('tabZATCA Issuing Chain',('legacy_allocation_hold_id',))):
            rows = self._sql('SELECT INDEX_NAME AS index_name,NON_UNIQUE AS non_unique,SEQ_IN_INDEX AS position,'
                'COLUMN_NAME AS column_name,SUB_PART AS prefix FROM information_schema.statistics '
                'WHERE table_schema=DATABASE() AND table_name=%s',(table,))
            for field in fields:
                if not any(row['column_name']==field and row['non_unique']==0 and row['position']==1 and row['prefix'] is None
                        and sum(other['index_name']==row['index_name'] for other in rows)==1 for row in rows):
                    raise DispatchStoreError('legacy_allocation_unique_storage')
        columns = self._sql('SELECT COLUMN_NAME AS column_name,DATA_TYPE AS kind,CHARACTER_MAXIMUM_LENGTH AS capacity,'
            'IS_NULLABLE AS nullable FROM information_schema.columns WHERE table_schema=DATABASE() AND table_name=%s',
            ('tabZATCA Legacy Allocation Hold',))
        found = {row['column_name']:row for row in columns}
        for field in ('record_id','review_id','unit_id','owner_key','active_owner_key','state'):
            row = found.get(field,{})
            if row.get('kind') not in ('char','varchar') or type(row.get('capacity')) is not int or row['capacity'] < 64:
                raise DispatchStoreError('legacy_allocation_column_storage')
        if (found['active_owner_key']['nullable']!='YES' or found.get('state_version',{}).get('kind')!='int'
                or any(found.get(field,{}).get('kind')!='longtext' for field in
                    ('pause_header','pause_ciphertext','resume_header','resume_ciphertext'))):
            raise DispatchStoreError('legacy_allocation_column_storage')
        # A durable reference on the reviewed Chain detects missing hold rows,
        # including after a legitimate resume left the counter active again.
        rows = self._sql('SELECT COLUMN_NAME AS column_name,DATA_TYPE AS kind,CHARACTER_MAXIMUM_LENGTH AS capacity,'
            'IS_NULLABLE AS nullable FROM information_schema.columns WHERE table_schema=DATABASE() '
            'AND table_name=%s AND column_name=%s',('tabZATCA Issuing Chain','legacy_allocation_hold_id'))
        if (len(rows)!=1 or rows[0]['kind'] not in ('char','varchar') or type(rows[0]['capacity']) is not int
                or rows[0]['capacity']<36 or rows[0]['nullable']!='YES'):
            raise DispatchStoreError('legacy_allocation_reference_storage')

    def _unit(self, unit_id):
        from .native_registration import _saved
        _saved(self._runtime,'ZATCA EGS Unit',unit_id,self._owner.actor)
        rows = self._sql('SELECT active_epoch_id,state_version,SUBSTRING(identity_header,1,8193) AS header,'
            'SUBSTRING(identity_ciphertext,1,513) AS ciphertext FROM '+UNIT_TABLE+' WHERE name=%s FOR UPDATE NOWAIT',(unit_id,))
        if len(rows)!=1 or rows[0]['active_epoch_id'] is not None or rows[0]['state_version']!=0:
            raise DispatchStoreError('legacy_allocation_inactive_unit_required')
        encoded = rows[0]['header']
        if type(encoded) is not str or not 0 < len(encoded)<=8192:
            raise DispatchStoreError('legacy_allocation_unit_envelope')
        header = dict(decode_record_header(encoded.encode())); validate_legacy_unit_header(header)
        if (header['record_id']!=unit_id or self._cipher.open(unit_id,'egs-legacy-unit',encoded.encode(),rows[0]['ciphertext'])!=UNIT_BODY):
            raise DispatchStoreError('legacy_allocation_unit_binding')
        return hashlib.sha256(encoded.encode()).hexdigest()

    def _counter(self, header):
        rows = self._sql('SELECT active,last_issued_icv,last_invoice,last_invoice_doctype,company,issuing_unit,'
            'environment,counter_key FROM `tabZATCA ICV Counter` WHERE name=%s FOR UPDATE NOWAIT',(header['legacy_counter'],))
        if len(rows)!=1: raise DispatchStoreError('legacy_allocation_counter_missing')
        row = rows[0]
        if (type(row['active']) is not int or row['active'] not in (0,1)
                or type(row['last_issued_icv']) not in (int,str) or str(row['last_issued_icv'])!=header['last_icv']
                or row['company']!=header['company'] or row['issuing_unit']!=header['source_unit']
                or row['environment']!='Production' or row['counter_key']!=header['legacy_counter']):
            raise DispatchStoreError('legacy_allocation_counter_binding')
        return row

    def operate(self, operation, review, chain, unit_id):
        """Use only after fresh owned source/identity/Unit review by the service."""
        from .native_registration import _saved
        with self._operation():
            if operation not in ('pause','resume'): raise DispatchStoreError('legacy_allocation_operation')
            unit_sha = self._unit(unit_id)
            binding = {key:review[key] for key in ('owner_key','owner_doctype','owner_name','company','environment',
                'seller_tax_id','certificate_sha256','public_key_sha256','legacy_counter','source_unit')}
            binding.update(review_id=review['record_id'],unit_id=unit_id,last_icv=review['icv'],
                previous_hash=review['invoice_hash'],review_evidence_sha256=chain['registration_evidence_sha256'],unit_header_sha256=unit_sha)
            locators = self._sql('SELECT legacy_allocation_hold_id FROM `tabZATCA Issuing Chain` WHERE name=%s '
                'FOR UPDATE NOWAIT',(review['record_id'],))
            if len(locators)!=1: raise DispatchStoreError('legacy_allocation_reference_missing')
            locator = locators[0]['legacy_allocation_hold_id']
            if locator is not None: _identifier(locator)
            _saved(self._runtime,'ZATCA ICV Counter',binding['legacy_counter'],self._owner.actor,write=True)
            counter = self._counter(binding)
            if (counter['last_invoice'],counter['last_invoice_doctype'])!=(review['source_name'],review['source_doctype']):
                raise DispatchStoreError('legacy_allocation_tail_changed')
            rows = self._sql('SELECT name,record_id,unit_id,review_id,owner_key,active_owner_key,state,state_version,'
                'SUBSTRING(pause_header,1,8193) AS pause_header,SUBSTRING(pause_ciphertext,1,513) AS pause_ciphertext,'
                'SUBSTRING(resume_header,1,8193) AS resume_header,SUBSTRING(resume_ciphertext,1,513) AS resume_ciphertext '
                'FROM '+TABLE+' WHERE review_id=%s OR active_owner_key=%s LIMIT 2 FOR UPDATE NOWAIT',
                (review['record_id'],review['owner_key']))
            clock = self._owner.utc_now()
            if type(clock) is not datetime or clock.tzinfo is not None: raise DispatchStoreError('legacy_allocation_clock')
            if not rows:
                if locator is not None: raise DispatchStoreError('legacy_allocation_saved_reference_missing')
                if operation!='pause' or counter['active']!=1:
                    raise DispatchStoreError('legacy_allocation_pause_required')
                record_id = str(uuid4())
                header = dict(binding,record_id=record_id,paused_by=self._owner.actor,
                    paused_at_utc=clock.strftime('%Y-%m-%dT%H:%M:%S.%f'))
                encoded = validate_header(header)
                values = dict(name=record_id,record_id=record_id,unit_id=unit_id,review_id=review['record_id'],
                    owner_key=review['owner_key'],active_owner_key=review['owner_key'],state='PAUSED',state_version=0,
                    pause_header=encoded.decode(),pause_ciphertext=self._cipher.seal(record_id,PAUSE_DOMAIN,encoded,BODY),
                    owner=self._owner.actor,modified_by=self._owner.actor,creation=clock,modified=clock,docstatus=0)
                self._insert(TABLE,values)
                self._sql('UPDATE `tabZATCA Issuing Chain` SET legacy_allocation_hold_id=%s WHERE name=%s '
                    'AND active=0 AND state_version=0 AND legacy_allocation_hold_id IS NULL',(record_id,review['record_id']))
                self._changed_once()
                self._set_active(binding,0)
                return AllocationHoldResult(record_id,unit_id,review['record_id'],'PAUSED',review['icv'],False)
            if len(rows)!=1: raise DispatchStoreError('legacy_allocation_ambiguous')
            row = rows[0]
            if locator!=row['record_id']: raise DispatchStoreError('legacy_allocation_reference_binding')
            _saved(self._runtime,'ZATCA Legacy Allocation Hold',row['name'],self._owner.actor)
            encoded = row['pause_header']
            if type(encoded) is not str or not 0<len(encoded)<=8192: raise DispatchStoreError('legacy_allocation_pause_envelope')
            header = dict(decode_record_header(encoded.encode())); validate_header(header)
            if (row['name']!=header['record_id'] or row['record_id']!=header['record_id']
                    or any(header[key]!=value for key,value in binding.items())
                    or any(row[key]!=header[key] for key in ('unit_id','review_id','owner_key'))
                    or self._cipher.open(row['name'],PAUSE_DOMAIN,encoded.encode(),row['pause_ciphertext'])!=BODY):
                raise DispatchStoreError('legacy_allocation_saved_binding')
            paused = row['state']=='PAUSED'
            if (row['state'] not in ('PAUSED','RESUMED') or type(row['state_version']) is not int
                    or row['state_version']!=(0 if paused else 1) or counter['active']!=(0 if paused else 1)
                    or row['active_owner_key']!=(binding['owner_key'] if paused else None)):
                raise DispatchStoreError('legacy_allocation_state_binding')
            if not paused:
                resumed = row['resume_header']
                if type(resumed) is not str or not 0<len(resumed)<=8192: raise DispatchStoreError('legacy_allocation_resume_envelope')
                saved = dict(decode_record_header(resumed.encode())); validate_header(saved,resumed=True)
                if (any(saved[key]!=value for key,value in header.items())
                        or saved['pause_sha256']!=hashlib.sha256(encoded.encode()).hexdigest()
                        or self._cipher.open(row['name'],RESUME_DOMAIN,resumed.encode(),row['resume_ciphertext'])!=BODY):
                    raise DispatchStoreError('legacy_allocation_resume_binding')
                if operation!='resume': raise DispatchStoreError('legacy_allocation_review_already_resumed')
                return AllocationHoldResult(row['name'],unit_id,review['record_id'],'RESUMED',review['icv'],True)
            if row['resume_header'] is not None or row['resume_ciphertext'] is not None:
                raise DispatchStoreError('legacy_allocation_partial_resume')
            if operation=='pause':
                return AllocationHoldResult(row['name'],unit_id,review['record_id'],'PAUSED',review['icv'],True)
            resumed = dict(header,pause_sha256=hashlib.sha256(encoded.encode()).hexdigest(),resumed_by=self._owner.actor,
                resumed_at_utc=clock.strftime('%Y-%m-%dT%H:%M:%S.%f'))
            sealed = validate_header(resumed,resumed=True)
            self._set_active(binding,1)
            self._sql('UPDATE '+TABLE+' SET state=%s,state_version=1,active_owner_key=NULL,resume_header=%s,'
                'resume_ciphertext=%s,modified=%s,modified_by=%s WHERE name=%s AND state=%s AND state_version=0 '
                'AND active_owner_key=%s',('RESUMED',sealed.decode(),self._cipher.seal(row['name'],RESUME_DOMAIN,sealed,BODY),
                    clock,self._owner.actor,row['name'],'PAUSED',binding['owner_key']))
            self._changed_once()
            return AllocationHoldResult(row['name'],unit_id,review['record_id'],'RESUMED',review['icv'],False)

    def _set_active(self, binding, active):
        self._sql('UPDATE `tabZATCA ICV Counter` SET active=%s WHERE name=%s AND active=%s AND last_issued_icv=%s',
            (active,binding['legacy_counter'],1-active,binding['last_icv']))
        self._changed_once()
