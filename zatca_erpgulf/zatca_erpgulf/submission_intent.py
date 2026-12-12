"""Authenticated durable native ERP handoff; no invoice generation or transport.

The parent writer borrows its existing connection and never commits/rolls back.
Only before-commit finalization makes an intent READY. Owned workers consume that
immutable source/actor/chain binding; queue delivery alone grants no authority.
"""

from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from datetime import datetime, timezone
import hashlib
from uuid import uuid4

from .dispatch_record_codec import _identifier, encode_record_header, decode_record_header
from .dispatch_storage_context import CONTROL, CONTROL_FIELDS, derive_storage_cipher, verify_storage_probe
from .dispatch_store import _fingerprint
from .issuing_observation import native_record_observation
from .publication_source import publication_source_sha256
from .saved_form_source import saved_form_name


TABLE = '`tabZATCA Submission Intent`'
METHOD = 'zatca_erpgulf.zatca_erpgulf.submission_intent_worker.execute_submission_intent'
BODY = b'zatca-committed-erp-handoff/v1'
RESOLUTION_FIELDS = ('resolution_header','resolution_ciphertext')
RETIREMENT_BODY = b'zatca-unissued-request-retirement/v1'
RECONCILIATION_BODY = b'zatca-saved-result-reconciliation/v1'
FIELDS = ('record_id','source_key','source_doctype','source_name','company','actor','chain',
    'intent','source_sha256','created_at_utc')
COLLECTION_FIELDS = ('request_kind','active_key','expected_issuance_id')
RETRY_FIELDS = ('retry_attempt_id','retry_fence_token')
CORRECTION_FIELDS = ('rejected_attempt_id','rejected_fence_token')
LEGACY_CORRECTION_FIELDS = (*CORRECTION_FIELDS, 'legacy_delivery_review_id')
LEGACY_RECOVERY_KINDS = {'legacy-recovery-v1':'initial', 'legacy-retry-v1':'retry', 'legacy-fallback-v1':'fallback'}
LEGACY_RECOVERY_FIELDS = ('legacy_delivery_review_id',)
LEGACY_CACHE_KINDS = {'legacy-cache-manual-v1':'manual', 'legacy-cache-scheduled-v1':'scheduled'}
LEGACY_CACHE_FIELDS = ('legacy_delivery_review_id','legacy_publication_id')
ATTEMPT_KINDS = {'retry-v1':('retry',RETRY_FIELDS),'correction-v1':('correction',CORRECTION_FIELDS),
    'legacy-correction-v1':('correction',LEGACY_CORRECTION_FIELDS),
    **{kind:('recovery',LEGACY_RECOVERY_FIELDS+(() if mode=='initial' else RETRY_FIELDS))
       for kind,mode in LEGACY_RECOVERY_KINDS.items()},
    **{kind:(operation,LEGACY_CACHE_FIELDS) for kind,operation in LEGACY_CACHE_KINDS.items()}}
COLLECTION_BODY = b'zatca-submitted-collection/v1'
RETRY_BODY = b'zatca-explicit-exact-retry/v1'
CORRECTION_BODY = b'zatca-explicit-corrected-preparation/v1'
LEGACY_CORRECTION_BODY = b'zatca-explicit-legacy-corrected-preparation/v1'
LEGACY_RECOVERY_BODY = b'zatca-explicit-legacy-recovery/v1'
LEGACY_CACHE_BODY = b'zatca-reviewed-legacy-cache/v1'
STAGE_BODY = b'zatca-unfinalized-source-request/v1'
STAGE_FIELDS = ('record_id','source_key','source_doctype','source_name','actor',
    'intent','created_at_utc','request_kind')
CURRENT = ContextVar('zatca_submission_intent',default=None)


class SubmissionIntentError(RuntimeError):
    def __init__(self,code):
        self.code=code
        super().__init__(code)


def source_key(doctype,name):
    if doctype not in ('Sales Invoice','POS Invoice'):
        raise SubmissionIntentError('submission_intent_source')
    saved_form_name(name)
    return hashlib.sha256((doctype+'\0'+name).encode()).hexdigest()


def fiscal_sha(source):
    value=publication_source_sha256((source.doctype,source.name),native_record_observation(source))
    if value is None:
        raise SubmissionIntentError('submission_intent_native_source_required')
    return value


def _chain(runtime,source,company):
    from .credential_settings import _resolve_owner_record_from_saved_company
    from .native_provider import _permitted
    hint=source.get('custom_zatca_issuing_unit')
    if type(hint) is str and hint.startswith('egs:'):
        return _identifier(hint[4:])
    def load(dt,name):
        record=runtime.get_doc(dt,name)
        if (record.doctype,record.name)!=(dt,name):
            raise SubmissionIntentError('submission_intent_owner')
        _permitted(runtime,record)
        return record
    selected,_kind=_resolve_owner_record_from_saved_company(company,source,load_doc=load)
    return _identifier(selected.get('custom_zatca_native_chain'))


def validate_header(header):
    if type(header) is not dict or set(header) not in (set(FIELDS),set(FIELDS+COLLECTION_FIELDS),
            set(FIELDS+COLLECTION_FIELDS+RETRY_FIELDS),set(FIELDS+COLLECTION_FIELDS+CORRECTION_FIELDS),
            set(FIELDS+COLLECTION_FIELDS+LEGACY_CORRECTION_FIELDS),
            set(FIELDS+COLLECTION_FIELDS+LEGACY_RECOVERY_FIELDS),
            set(FIELDS+COLLECTION_FIELDS+LEGACY_RECOVERY_FIELDS+RETRY_FIELDS),
            set(FIELDS+COLLECTION_FIELDS+LEGACY_CACHE_FIELDS)):
        raise SubmissionIntentError('submission_intent_header')
    _identifier(header['record_id']);_identifier(header['chain'])
    for key in ('company','actor'):saved_form_name(header[key])
    if header['actor']=='Guest' or header['intent'] not in ('submit','scheduled','manual','recovery','retry','correction'):
        raise SubmissionIntentError('submission_intent_actor_or_operation')
    base_key=source_key(header['source_doctype'],header['source_name'])
    collection='request_kind' in header
    expected_key=collection_source_key(header['record_id']) if collection else base_key
    if expected_key!=header['source_key']:
        raise SubmissionIntentError('submission_intent_source_binding')
    if collection:
        attempted=ATTEMPT_KINDS.get(header['request_kind'])
        if attempted is not None:
            operation,fields=attempted
            if header['intent']!=operation or set(header)!=set(FIELDS+COLLECTION_FIELDS+fields):
                raise SubmissionIntentError('submission_intent_collection_kind')
            for field in fields:_identifier(header[field])
        elif (header['request_kind']!='collection-v1' or set(header)!=set(FIELDS+COLLECTION_FIELDS)
                or header['intent'] not in ('manual','scheduled','recovery')):
            raise SubmissionIntentError('submission_intent_collection_kind')
        if header['expected_issuance_id'] is not None:
            _identifier(header['expected_issuance_id'])
        if header['active_key']!=collection_active_key(header):
            raise SubmissionIntentError('submission_intent_active_binding')
        legacy = (header['request_kind'] == 'legacy-correction-v1' or header['request_kind'] in LEGACY_RECOVERY_KINDS
            or header['request_kind'] in LEGACY_CACHE_KINDS)
        if legacy and header['expected_issuance_id'] is not None:
            raise SubmissionIntentError('submission_intent_legacy_origin')
        if not legacy and header['intent'] in ('recovery','retry','correction') and header['expected_issuance_id'] is None:
            raise SubmissionIntentError('submission_intent_recovery_version')
    elif header['intent'] in ('recovery','retry','correction'):
        raise SubmissionIntentError('submission_intent_recovery_kind')
    _fingerprint(header['source_sha256'])
    try:
        value=datetime.strptime(header['created_at_utc'],'%Y-%m-%dT%H:%M:%S.%f')
    except (ValueError,TypeError):
        raise SubmissionIntentError('submission_intent_clock') from None
    if value.strftime('%Y-%m-%dT%H:%M:%S.%f')!=header['created_at_utc']:
        raise SubmissionIntentError('submission_intent_clock')
    return encode_record_header(header)


def collection_source_key(record_id):
    return hashlib.sha256(('collection\0'+_identifier(record_id)).encode()).hexdigest()


def collection_active_key(header):
    values=[source_key(header['source_doctype'],header['source_name'])]
    values.extend(header[key] for key in ('company','actor','chain','intent','source_sha256'))
    values.append(header['expected_issuance_id'] or '')
    kind=header.get('request_kind')
    attempted=ATTEMPT_KINDS.get(kind)
    if attempted is not None:values.extend(header[field] for field in attempted[1])
    if any(type(value) is not str or '\0' in value for value in values):
        raise SubmissionIntentError('submission_intent_active_binding')
    return hashlib.sha256(((kind+'\0' if attempted is not None else 'collection-v1\0')+'\0'.join(values)).encode()).hexdigest()


def envelope_kind(header):
    if header.get('request_kind') in LEGACY_CACHE_KINDS:return 'legacy-cache-intent'
    if header.get('request_kind') in LEGACY_RECOVERY_KINDS:return 'legacy-recovery-intent'
    if header.get('request_kind')=='submit-stage-v1':return 'submission-stage'
    if header.get('request_kind')=='retry-v1':return 'retry-intent'
    if header.get('request_kind')=='correction-v1':return 'correction-intent'
    if header.get('request_kind')=='legacy-correction-v1':return 'legacy-correction-intent'
    return 'collection-intent' if 'request_kind' in header else 'submission-intent'


def envelope_body(header):
    if header.get('request_kind') in LEGACY_CACHE_KINDS:return LEGACY_CACHE_BODY
    if header.get('request_kind') in LEGACY_RECOVERY_KINDS:return LEGACY_RECOVERY_BODY
    if header.get('request_kind')=='submit-stage-v1':return STAGE_BODY
    if header.get('request_kind')=='correction-v1':return CORRECTION_BODY
    if header.get('request_kind')=='legacy-correction-v1':return LEGACY_CORRECTION_BODY
    return RETRY_BODY if header.get('request_kind')=='retry-v1' else COLLECTION_BODY if 'request_kind' in header else BODY


def validate_stage_header(header):
    """Bind the initial source/actor only; never claim final fiscal authority."""
    if type(header) is not dict or set(header)!=set(STAGE_FIELDS):
        raise SubmissionIntentError('submission_stage_header')
    _identifier(header['record_id']);saved_form_name(header['actor'])
    if (header['request_kind']!='submit-stage-v1' or header['actor']=='Guest'
            or header['intent'] not in ('submit','scheduled','manual')
            or header['source_key']!=source_key(header['source_doctype'],header['source_name'])):
        raise SubmissionIntentError('submission_stage_binding')
    try:clock=datetime.strptime(header['created_at_utc'],'%Y-%m-%dT%H:%M:%S.%f')
    except (ValueError,TypeError):raise SubmissionIntentError('submission_stage_clock') from None
    if clock.strftime('%Y-%m-%dT%H:%M:%S.%f')!=header['created_at_utc']:
        raise SubmissionIntentError('submission_stage_clock')
    return encode_record_header(header)


def request_header_bytes(header):
    return validate_stage_header(header) if header.get('request_kind')=='submit-stage-v1' else validate_header(header)


def open_intent(owner,record_id,*,lock=False,allow_staged=False):
    _identifier(record_id);owner.require_owner()
    rows=owner.database.sql('SELECT record_id,source_key,source_doctype,source_name,actor,state,fence_token,'
        'active_key,expected_issuance_id,operation,retry_attempt_id,retry_fence_token,rejected_attempt_id,rejected_fence_token,legacy_delivery_review_id,'
        'SUBSTRING(resolution_header,1,8193) AS resolution_header,'
        'SUBSTRING(resolution_ciphertext,1,8193) AS resolution_ciphertext,'
        'SUBSTRING(intent_header,1,8193) AS intent_header,SUBSTRING(intent_ciphertext,1,8193) AS intent_ciphertext '
        'FROM '+TABLE+' WHERE name=%s'+(' FOR UPDATE NOWAIT' if lock else ' LOCK IN SHARE MODE NOWAIT'),
        (record_id,),as_dict=True)
    owner.require_owner()
    if len(rows)!=1:
        raise SubmissionIntentError('submission_intent_missing')
    row=rows[0]
    if row['state'] not in ('READY','WAITING','RUNNING','COMPLETE','REVIEW','RETIRED') and not (allow_staged and row['state']=='STAGED'):
        raise SubmissionIntentError('submission_intent_unfinalized')
    if row['state']=='STAGED' and row['fence_token'] is not None:
        raise SubmissionIntentError('submission_stage_claim_forbidden')
    if any(type(row[key]) is not str or not 0<len(row[key])<=8192 for key in ('intent_header','intent_ciphertext')):
        raise SubmissionIntentError('submission_intent_envelope')
    header=dict(decode_record_header(row['intent_header'].encode()))
    stage=header.get('request_kind')=='submit-stage-v1'
    if stage and row['state'] not in ('STAGED','RETIRED'):
        raise SubmissionIntentError('submission_stage_execution_forbidden')
    encoded=request_header_bytes(header)
    if any(row[key]!=header[key] for key in ('record_id','source_key','source_doctype','source_name','actor')) or header['record_id']!=record_id:
        raise SubmissionIntentError('submission_intent_index_binding')
    collection='request_kind' in header and not stage
    if collection:
        if (row['expected_issuance_id']!=header['expected_issuance_id'] or row['operation']!=header['intent']
                or row['active_key'] not in (None,header['active_key'])
                or row['state'] in ('STAGED','READY','WAITING','RUNNING') and row['active_key']!=header['active_key']):
            raise SubmissionIntentError('submission_intent_collection_index')
    elif any(row[key] is not None for key in ('active_key','expected_issuance_id','operation')):
        raise SubmissionIntentError('submission_intent_collection_index')
    expected_fields=ATTEMPT_KINDS.get(header.get('request_kind'), ('', ()))[1]
    for field in set(RETRY_FIELDS+LEGACY_CORRECTION_FIELDS):
        if row[field] != (header[field] if field in expected_fields else None):
            raise SubmissionIntentError('submission_intent_attempt_index')
    if owner.cipher.open(record_id,envelope_kind(header),encoded,row['intent_ciphertext'])!=envelope_body(header):
        raise SubmissionIntentError('submission_intent_integrity')
    if row['state']=='RETIRED':
        open_retirement(owner,row,header)
    elif row['state']=='COMPLETE' and any(row[field] is not None for field in RESOLUTION_FIELDS):
        open_reconciliation(owner,row,header)
    elif any(row[field] is not None for field in RESOLUTION_FIELDS):
        raise SubmissionIntentError('submission_intent_retirement_state')
    return row,header


def open_retirement(owner,row,header):
    """Authenticate negative local retirement evidence, never remote acceptance."""
    for field in RESOLUTION_FIELDS:
        if type(row[field]) is not str or not 0<len(row[field])<=8192:
            raise SubmissionIntentError('submission_intent_retirement_envelope')
    proof=dict(decode_record_header(row['resolution_header'].encode()))
    if set(proof)!={'record_id','intent_sha256','retired_by','retired_at_utc','prior_state','prior_fence','reason'}:
        raise SubmissionIntentError('submission_intent_resolution_header')
    if (proof['record_id']!=header['record_id'] or proof['reason']!='unissued_request_retired'
            or proof['intent_sha256']!=hashlib.sha256(request_header_bytes(header)).hexdigest()
            or proof['prior_state'] not in ('STAGED','READY','WAITING','RUNNING','REVIEW')
            or proof['prior_fence']!=row['fence_token'] or row['active_key'] is not None):
        raise SubmissionIntentError('submission_intent_retirement_binding')
    if ((header.get('request_kind')=='submit-stage-v1' and proof['prior_state']!='STAGED')
            or proof['prior_state']=='STAGED' and proof['prior_fence'] is not None):
        raise SubmissionIntentError('submission_stage_retirement_binding')
    saved_form_name(proof['retired_by'])
    if proof['retired_by']=='Guest':raise SubmissionIntentError('submission_intent_retirement_actor')
    if proof['prior_state']=='RUNNING' and proof['prior_fence'] is None:
        raise SubmissionIntentError('submission_intent_retirement_fence')
    if proof['prior_fence'] is not None:_identifier(proof['prior_fence'])
    try:clock=datetime.strptime(proof['retired_at_utc'],'%Y-%m-%dT%H:%M:%S.%f')
    except (ValueError,TypeError):raise SubmissionIntentError('submission_intent_retirement_clock') from None
    if clock.strftime('%Y-%m-%dT%H:%M:%S.%f')!=proof['retired_at_utc']:
        raise SubmissionIntentError('submission_intent_retirement_clock')
    encoded=encode_record_header(proof)
    if owner.cipher.open(header['record_id'],'intent-retirement',encoded,row['resolution_ciphertext'])!=RETIREMENT_BODY:
        raise SubmissionIntentError('submission_intent_retirement_integrity')
    owner.require_owner()
    return proof


def open_reconciliation(owner,row,header):
    """Authenticate the operator audit capsule; fresh receipt reads stay separate."""
    if header.get('request_kind') in LEGACY_RECOVERY_KINDS or header.get('request_kind') in LEGACY_CACHE_KINDS:
        from .legacy_recovery_command import open_command_resolution
        return open_command_resolution(owner,row,header)
    for field in RESOLUTION_FIELDS:
        if type(row[field]) is not str or not 0<len(row[field])<=8192:
            raise SubmissionIntentError('submission_intent_reconciliation_envelope')
    proof=dict(decode_record_header(row['resolution_header'].encode()))
    if set(proof)!={'record_id','intent_sha256','resolved_by','resolved_at_utc','prior_state','prior_fence',
            'reason','issuance_id','issuance_state','attempt_id','outcome','original_xml_sha256'}:
        raise SubmissionIntentError('submission_intent_reconciliation_header')
    if (proof['record_id']!=header['record_id']
            or proof['intent_sha256']!=hashlib.sha256(validate_header(header)).hexdigest()
            or proof['prior_state'] not in ('RUNNING','REVIEW') or proof['prior_fence']!=row['fence_token']
            or row['active_key'] is not None):
        raise SubmissionIntentError('submission_intent_reconciliation_binding')
    _identifier(proof['issuance_id']);_fingerprint(proof['original_xml_sha256'])
    saved_form_name(proof['resolved_by'])
    if proof['resolved_by']=='Guest':raise SubmissionIntentError('submission_intent_reconciliation_actor')
    if proof['prior_state']=='RUNNING' and proof['prior_fence'] is None:
        raise SubmissionIntentError('submission_intent_reconciliation_fence')
    if proof['prior_fence'] is not None:_identifier(proof['prior_fence'])
    if proof['reason']=='reconciled_prepared':
        valid=(proof['issuance_state']=='PREPARED' and proof['attempt_id'] is None and proof['outcome']=='RETAINED_ORIGINAL')
    elif proof['reason']=='reconciled_accepted':
        _identifier(proof['attempt_id'])
        valid=((proof['issuance_state']=='REPORTED' and proof['outcome'] in ('REPORTING_MATCHED','REPORTING_DUPLICATE_MATCHED'))
            or (proof['issuance_state']=='CLEARED' and proof['outcome'] in ('CLEARANCE_MATCHED','CLEARANCE_DUPLICATE_MATCHED')))
    else:valid=False
    if not valid:raise SubmissionIntentError('submission_intent_reconciliation_outcome')
    try:clock=datetime.strptime(proof['resolved_at_utc'],'%Y-%m-%dT%H:%M:%S.%f')
    except (ValueError,TypeError):raise SubmissionIntentError('submission_intent_reconciliation_clock') from None
    if clock.strftime('%Y-%m-%dT%H:%M:%S.%f')!=proof['resolved_at_utc']:
        raise SubmissionIntentError('submission_intent_reconciliation_clock')
    encoded=encode_record_header(proof)
    if owner.cipher.open(header['record_id'],'intent-reconciliation',encoded,row['resolution_ciphertext'])!=RECONCILIATION_BODY:
        raise SubmissionIntentError('submission_intent_reconciliation_integrity')
    owner.require_owner()
    return proof


def require_intent_schema(owner):
    """Inspect after opening table MDL; never repair an installed schema.

    Parent rollback must remove the staged row. Unique source/record slots and
    sufficient text capacity cannot depend on SQL mode or silent truncation.
    """
    sql = owner.sql
    rows = sql('SELECT table_name,engine FROM information_schema.tables '
        'WHERE table_schema=DATABASE() AND table_name IN (%s,%s)',
        ('tabZATCA Submission Intent', 'tabSingles'))
    if len(rows) != 2 or any(row['engine'] != 'InnoDB' for row in rows):
        raise SubmissionIntentError('submission_intent_transactional_schema')
    rows = sql('SELECT column_name,data_type,character_maximum_length AS max_chars,'
        'character_octet_length AS max_bytes FROM information_schema.columns '
        'WHERE table_schema=DATABASE() AND table_name=%s', ('tabZATCA Submission Intent',))
    columns = {row['column_name']: row for row in rows}
    required = dict.fromkeys(('name','record_id','source_key','source_doctype','source_name',
        'actor','state','fence_token','result_code','owner','modified_by'),140)
    required.update(intent_header=8192,intent_ciphertext=8192,resolution_header=8192,resolution_ciphertext=8192)
    for name, length in required.items():
        row = columns.get(name)
        if (row is None or row['data_type'] not in ('char','varchar','text','mediumtext','longtext')
                or type(row['max_chars']) is not int or row['max_chars'] < length
                or type(row['max_bytes']) is not int or row['max_bytes'] < length * 4):
            raise SubmissionIntentError('submission_intent_capacity')
    rows = sql('SELECT index_name,non_unique,GROUP_CONCAT(column_name ORDER BY seq_in_index) AS columns_used '
        'FROM information_schema.statistics WHERE table_schema=DATABASE() AND table_name=%s '
        'GROUP BY index_name,non_unique', ('tabZATCA Submission Intent',))
    unique = {row['columns_used'] for row in rows if row['non_unique'] == 0}
    if not {'name','record_id','source_key'} <= unique:
        raise SubmissionIntentError('submission_intent_unique_slots')


class ParentIntent:
    """Pinned borrowed parent transaction; no ownership of fiscal commit/rollback."""
    def __init__(self,runtime,doctype,name,*,intent='submit'):
        self.bind_parent(runtime,doctype,name,intent=intent)
        self.stage_initial()

    def bind_parent(self,runtime,doctype,name,*,intent):
        """Shared borrowed connection/key acquisition, without staging a request."""
        from .worker_transaction import current_database
        self.runtime=runtime;self.database=current_database(runtime);self.site=runtime.local.site;self.actor=runtime.session.user
        self.key=runtime.conf.get('encryption_key');self.db_name=runtime.conf.get('db_name')
        self.connection=self.database._conn;self.socket=getattr(self.connection,'_sock',None)
        self.record_id=str(uuid4());self.source=(doctype,name);self.intent=intent
        self.finalized=False;self.closed=False
        self.require_owner()
        saved_form_name(self.actor)
        if self.actor == 'Guest' or intent not in ('submit','scheduled','manual','recovery','retry','correction'):
            raise SubmissionIntentError('submission_intent_actor_or_operation')
        rows=self.sql('SELECT DATABASE() AS db_name',())
        if len(rows)!=1 or rows[0].get('db_name')!=self.db_name:
            raise SubmissionIntentError('submission_intent_database')
        rows=self.sql('SELECT field,SUBSTRING(value,1,513) AS value FROM `tabSingles` '
            'WHERE doctype=%s AND field IN (%s,%s,%s) LOCK IN SHARE MODE NOWAIT',(CONTROL,*CONTROL_FIELDS))
        values={row['field']:row['value'] for row in rows}
        if len(rows)!=3 or set(values)!=set(CONTROL_FIELDS) or values['storage_version']!='1':
            raise SubmissionIntentError('submission_intent_storage')
        self.storage_namespace=values['storage_namespace']
        self.cipher=derive_storage_cipher(self.key,site=self.site,namespace=self.storage_namespace)
        verify_storage_probe(self.cipher,self.storage_namespace,values['storage_key_check'])

    def stage_initial(self):
        # Open table metadata without locking a missing-key gap: unrelated ERP
        # invoices must not deadlock solely because this outbox starts empty.
        # The unique source slot arbitrates a concurrent insert, even when an
        # older parent snapshot cannot see its existing committed row.
        rows=self.sql('SELECT name FROM '+TABLE+' WHERE source_key=%s LIMIT 1',(source_key(*self.source),))
        require_intent_schema(self)
        if rows:
            raise SubmissionIntentError('submission_intent_existing_review')
        stamp=datetime.now(timezone.utc).replace(tzinfo=None)
        self.created=stamp.strftime('%Y-%m-%dT%H:%M:%S.%f')
        self.stage_header=dict(record_id=self.record_id,source_key=source_key(*self.source),
            source_doctype=self.source[0],source_name=self.source[1],actor=self.actor,intent=self.intent,
            created_at_utc=self.created,request_kind='submit-stage-v1')
        encoded=validate_stage_header(self.stage_header)
        sealed=self.cipher.seal(self.record_id,'submission-stage',encoded,STAGE_BODY)
        self.sql('INSERT INTO '+TABLE+' (name,record_id,source_key,source_doctype,source_name,actor,state,'
            'intent_header,intent_ciphertext,state_version,owner,modified_by,creation,modified,docstatus) '
            'VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,0,%s,%s,%s,%s,0)',
            (self.record_id,self.record_id,source_key(*self.source),*self.source,self.actor,'STAGED',
             encoded.decode(),sealed,self.actor,self.actor,stamp,stamp))

    def require_owner(self):
        from .worker_transaction import current_database
        r=self.runtime;c=self.connection
        if (self.closed or current_database(r) is not self.database or r.local.site!=self.site
                or r.session.user!=self.actor or r.conf.get('db_name')!=self.db_name or r.conf.get('encryption_key')!=self.key
                or self.database.db_type!='mariadb' or self.database._conn is not c or c._sock is not self.socket
                or self.socket is None or not c.open or c.get_autocommit() is not False
                or getattr(self.database,'auto_commit_on_many_writes',None) not in (False,0)):
            raise SubmissionIntentError('submission_intent_parent_binding')

    def sql(self,statement,values):
        self.require_owner();rows=self.database.sql(statement,values,as_dict=True);self.require_owner();return rows

    def finalize(self,*,translate):
        from .deferred_submission import _require_source
        from .native_provider import _selection
        from .zatca_runtime import is_zatca_invoice_enabled,resolve_zatca_phase,PHASE_2_VALUE
        self.require_owner()
        if self.finalized:
            raise SubmissionIntentError('submission_intent_already_finalized')
        row,initial=open_intent(self,self.record_id,lock=True,allow_staged=True)
        if row['state']!='STAGED' or initial!=self.stage_header:
            raise SubmissionIntentError('submission_stage_changed')
        source,company=_require_source(self.runtime,translate,*self.source)
        if (not is_zatca_invoice_enabled(company) or resolve_zatca_phase(company)!=PHASE_2_VALUE
                or _selection(self.runtime,*self.source,source) is None):
            raise SubmissionIntentError('submission_intent_policy_changed')
        header=dict(record_id=self.record_id,source_key=source_key(*self.source),source_doctype=self.source[0],
            source_name=self.source[1],company=company.name,actor=self.actor,chain=_chain(self.runtime,source,company),
            intent=self.intent,source_sha256=fiscal_sha(source),created_at_utc=self.created)
        # Borrow the ERP transaction: a maintenance pause must not let a new
        # submitted invoice finalize its handoff behind the operator's stop.
        # The same current chain lock serializes pause with this parent commit.
        from .dispatch_store import DispatchStore
        repository=DispatchStore(self.database,storage_namespace=self.storage_namespace,
            cipher=self.cipher,owner_check=self.owner_current)
        chain=repository.lock_chain_reference(header['chain'])
        repository._require_active(chain)
        encoded=validate_header(header)
        sealed=self.cipher.seal(self.record_id,'submission-intent',encoded,BODY)
        self.sql('UPDATE '+TABLE+' SET state=%s,intent_header=%s,intent_ciphertext=%s,state_version=1 '
            'WHERE name=%s AND state=%s AND state_version=0',('READY',encoded.decode(),sealed,self.record_id,'STAGED'))
        if self.sql('SELECT ROW_COUNT() AS affected',())[0]['affected']!=1:
            raise SubmissionIntentError('submission_intent_finalize_changed')
        self.finalized=True

    def owner_current(self):
        try:self.require_owner()
        except Exception:return False
        return True


@dataclass(repr=False)
class _Execution:
    site: str
    actor: str
    header: dict
    fence: str
    closed: bool=False

    def __reduce_ex__(self,protocol):raise TypeError('submission_intent_context_not_serializable')


@contextmanager
def execution_context(runtime,header,fence):
    if CURRENT.get() is not None or runtime.session.user!=header['actor']:
        raise SubmissionIntentError('submission_intent_execution_context')
    validate_header(header)
    _identifier(fence)
    current=_Execution(runtime.local.site,runtime.session.user,header,fence);token=CURRENT.set(current)
    try:yield
    finally:current.closed=True;CURRENT.reset(token)


def require_bound_source(runtime,source,chain_id,*,owner=None):
    current=CURRENT.get()
    if current is None:return
    h=current.header
    if (current.closed or runtime.local.site!=current.site or runtime.session.user!=current.actor
            or (source.doctype,source.name)!=(h['source_doctype'],h['source_name'])
            or source.company!=h['company'] or chain_id!=h['chain'] or fiscal_sha(source)!=h['source_sha256']):
        raise SubmissionIntentError('submission_intent_source_changed')
    if owner is not None:
        # A resumed worker must prove its claim while holding the same source
        # lock as generation/reservation. Retirement takes that lock too. A
        # shared request lock lasts through the owned commit, so revocation
        # cannot slip between this check and artifact/attempt persistence.
        row,header=open_intent(owner,h['record_id'])
        if header!=h or row['state']!='RUNNING' or row['fence_token']!=current.fence:
            raise SubmissionIntentError('submission_intent_execution_fence')
