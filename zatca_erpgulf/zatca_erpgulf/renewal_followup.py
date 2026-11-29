"""Exact Compliance and Final custody following a retained renewal428.

All operations run inside their caller's owned transaction. They neither send
HTTP nor commit, project credentials, seed PIH or activate an epoch. Reservations
are spent until an exact response arrives; a timeout never permits replacement.
"""

from dataclasses import dataclass, field
from datetime import datetime, timezone
import json
from uuid import UUID, uuid4, uuid5

from cryptography import x509
from cryptography.hazmat.primitives import serialization

from .api_routing import ENVIRONMENT_FIELDS, resolve_api_route
from .compliance_evidence import ComplianceRequirements, ComplianceExchangeObservation, ComplianceCheckSet, STEP_CLASSIFICATION
from .credential_bundle import CredentialSlot, CredentialBundleManifest
from .csr_draft import _configuration
from .dispatch_record_codec import _identifier, encode_record_header
from .dispatch_store import DispatchStoreError, _fingerprint
from .epoch_activation import active_epoch_proof
from .native_transport import NativeResponse
from .onboarding_response import parse_renewed_csid, parse_issued_csid
from .onboarding_store import OnboardingStore, FIELDS, TABLE, _receipt, validate_request_header
from .renewal_custody import sha256
from .renewal_epoch import RenewalEpochStore
from .renewal_exchange import RenewalExchangeStore, EXTRA_FIELDS


REQUEST_FIELDS = (*FIELDS,*EXTRA_FIELDS,'root_attempt','root_receipt_sha256','compliance_certificate_sha256','step','checks_sha256')
FINAL_STATES = ('RENEWAL_FINAL_PENDING','RENEWAL_FINAL_RESPONSE','RENEWAL_FINAL_READY')
MATCHED = ('PASS_MATCHED_OBSERVATION','ALREADY_COMPLETED_MATCHED_OBSERVATION')


def utc(text):
    try:
        value=datetime.strptime(text,'%Y-%m-%dT%H:%M:%S.%f').replace(tzinfo=timezone.utc)
        valid=value.strftime('%Y-%m-%dT%H:%M:%S.%f')==text
    except (TypeError,ValueError):valid=False
    if not valid:raise DispatchStoreError('renewal_followup_clock')
    return value


def check_id(renewal_id,step):
    _identifier(renewal_id)
    if step not in STEP_CLASSIFICATION:raise DispatchStoreError('renewal_followup_step')
    return str(uuid5(UUID(renewal_id),'zatca-renewal-compliance/v1/'+step))


def validate_header(header):
    if type(header) is not dict or set(header)!=set(REQUEST_FIELDS):
        raise DispatchStoreError('renewal_followup_fields')
    validate_request_header({key:header[key] for key in FIELDS},allowed_endpoints=('compliance/invoices','production/csids'))
    for key in ('old_chain','root_attempt'):_identifier(header[key])
    for key in ('old_certificate_sha256','preparation_sha256','pause_sha256','root_receipt_sha256','compliance_certificate_sha256'):
        _fingerprint(header[key])
    if (header['http_method']!='POST' or header['previous_attempt']!=header['root_attempt']
            or header['intent_sha256']!=header['preparation_sha256'] or header['old_chain']==header['chain']):
        raise DispatchStoreError('renewal_followup_binding')
    if header['endpoint']=='compliance/invoices':
        if header['record_id']!=check_id(header['chain'],header['step']) or header['checks_sha256'] is not None:
            raise DispatchStoreError('renewal_followup_sample_binding')
    elif header['step'] is not None:
        raise DispatchStoreError('renewal_followup_final_binding')
    else:_fingerprint(header['checks_sha256'])
    return encode_record_header(header)


@dataclass(frozen=True,repr=False)
class RenewalComplianceContext:
    preparation: object = field(repr=False)
    material: object = field(repr=False)
    pause: object = field(repr=False)
    row: object = field(repr=False)
    request: object = field(repr=False)
    receipt: object = field(repr=False)
    issued: object = field(repr=False)
    requirements: object = field(repr=False)

    def __reduce_ex__(self,protocol):raise TypeError('renewal_compliance_context_not_serializable')


class RenewalFollowupStore(OnboardingStore):
    header_fields=REQUEST_FIELDS
    validate_header=staticmethod(validate_header)
    request_domain='renewal-followup-request'
    response_domain='renewal-followup-response'
    receipt_extra_fields=('received_at_utc',)

    def __init__(self,owner):
        self.owner=owner;self.root=RenewalExchangeStore(owner)
        super().__init__(owner.database,storage_namespace=owner.storage_namespace,cipher=owner.cipher,owner_check=owner.owner_current)
        columns=self._sql('SELECT DATA_TYPE AS kind,CHARACTER_MAXIMUM_LENGTH AS capacity,IS_NULLABLE AS nullable '
            'FROM information_schema.columns WHERE table_schema=DATABASE() AND table_name=%s AND column_name=%s',
            ('tabZATCA CSID Renewal','final_attempt'))
        if (len(columns)!=1 or columns[0]['kind'] not in ('char','varchar') or columns[0]['nullable']!='YES'
                or type(columns[0]['capacity']) is not int or columns[0]['capacity']<36):
            raise DispatchStoreError('renewal_followup_pointer_storage')
        indexes=self._sql('SELECT INDEX_NAME AS index_name,NON_UNIQUE AS non_unique,SEQ_IN_INDEX AS position,'
            'COLUMN_NAME AS field,SUB_PART AS prefix FROM information_schema.statistics '
            'WHERE table_schema=DATABASE() AND table_name=%s',('tabZATCA CSID Renewal',))
        if not any(row['field']=='final_attempt' and row['non_unique']==0 and row['position']==1 and row['prefix'] is None
                and sum(other['index_name']==row['index_name'] for other in indexes)==1 for row in indexes):
            raise DispatchStoreError('renewal_followup_pointer_index')

    def context(self,renewal_id,*,observed_at,paused_head=True):
        preparation,material,pause,row=self.root._context(renewal_id,paused_head=paused_head)
        pointers=self._sql('SELECT final_attempt FROM `tabZATCA CSID Renewal` WHERE name=%s FOR UPDATE NOWAIT',(renewal_id,))
        row['final_attempt']=pointers[0]['final_attempt']
        if row['final_attempt'] is not None:_identifier(row['final_attempt'])
        if row['state'] not in ('RENEWAL_CCSID_READY',*FINAL_STATES):
            raise DispatchStoreError('renewal_followup_compliance_required')
        request,receipt,response=self.root._bound_attempt(row['renewal_attempt'],preparation,material,pause,row)
        if receipt is None or receipt['http_status']!=428:raise DispatchStoreError('renewal_followup_root428_required')
        intent=dict(public_key_sha256=preparation['new_public_key_sha256'],csr_sha256=preparation['csr_sha256'],
            seller_tax_id=preparation['seller_tax_id'],csr_serial=_configuration(material.old['custom_csr_config'])['csr.serial.number'])
        issued=parse_renewed_csid(428,response,intent=intent,csr=material.csr,observed_at=observed_at)
        kind='multiple_setting' if preparation['owner_doctype']=='ZATCA Multiple Setting' else (
            'company' if preparation['owner_name']==preparation['company'] else 'linked_company')
        manifest=CredentialBundleManifest(CredentialSlot(preparation['owner_doctype'],preparation['owner_name'],
            preparation['environment'],'compliance'),request['record_id'],renewal_id,issued.request_id,None,
            preparation['company'],kind,utc(request['created_at_utc']),issued.certificate_sha256,
            issued.public_key_sha256,sha256(issued.certificate_text.encode()))
        csr_der=x509.load_pem_x509_csr(material.csr).public_bytes(serialization.Encoding.DER)
        requirements=ComplianceRequirements(self.owner.storage_namespace,manifest,csr_der)
        if paused_head:
            chain=self.root.lock_recorded_chain(preparation['old_chain'],preparation['owner_key'])
            active_epoch_proof(self.root,chain)
        return RenewalComplianceContext(preparation,material,pause,row,request,receipt,issued,requirements)

    def _binding(self,context,endpoint,step=None,checks_sha256=None):
        values=self.root._binding(context.preparation,context.pause)
        values.update(http_method='POST',endpoint=endpoint,previous_attempt=context.request['record_id'],
            root_attempt=context.request['record_id'],root_receipt_sha256=sha256(encode_record_header(dict(context.receipt))),
            compliance_certificate_sha256=context.issued.certificate_sha256,step=step,checks_sha256=checks_sha256)
        return values

    def _open_bound(self,context,record_id):
        header,body,receipt,response=self.open_attempt(record_id)
        expected=self._binding(context,header['endpoint'],header['step'],header['checks_sha256'])
        if any(header[key]!=value for key,value in expected.items()):
            raise DispatchStoreError('renewal_followup_saved_binding')
        return header,body,receipt,response

    def _reserve(self,context,record_id,endpoint,body,*,step=None,checks_sha256=None):
        if type(body) is not bytes or not 0<len(body)<16*1024*1024:
            raise DispatchStoreError('renewal_followup_request_size')
        header=dict(self._binding(context,endpoint,step,checks_sha256),record_id=record_id,fence_token=str(uuid4()),
            request_sha256=sha256(body),created_by=self.owner.actor,created_at_utc=self.owner.utc_now().strftime('%Y-%m-%dT%H:%M:%S.%f'))
        encoded=validate_header(header)
        values={key:header[key] for key in ('record_id','chain','owner_key','environment','endpoint','fence_token','previous_attempt','request_sha256')}
        clock=utc(header['created_at_utc']).replace(tzinfo=None)
        values.update(name=record_id,state='RESERVED',request_header=encoded.decode(),
            request_ciphertext=self._cipher.seal(record_id,self.request_domain,encoded,body),
            owner=self.owner.actor,modified_by=self.owner.actor,creation=clock,modified=clock,docstatus=0)
        self._insert(TABLE,values)
        return header

    def _route(self,context,route):
        # Public route objects must still match the retained configured base.
        from .api_routing import ApiRoute
        if (type(route) is not ApiRoute or route.environment!=context.preparation['environment'] or route.required_credential!='compliance'
                or type(route.url) is not str or len(route.url)>4096 or not route.url.endswith('/'+route.endpoint)):
            raise DispatchStoreError('renewal_followup_route')
        checked=resolve_api_route({'custom_select':route.environment,ENVIRONMENT_FIELDS[route.environment]:
            route.url.removesuffix('/'+route.endpoint)},route.endpoint,onboarding_only=True)
        if checked!=route or sha256(route.url.removesuffix('/'+route.endpoint).encode())!=context.preparation['base_url_sha256']:
            raise DispatchStoreError('renewal_followup_route')
        return route

    def reserve_check(self,renewal_id,step,request_bytes,*,route):
        with self._operation():
            context=self.context(renewal_id,observed_at=self.owner.utc_now().replace(tzinfo=timezone.utc))
            if context.row['state']!='RENEWAL_CCSID_READY' or context.row['final_attempt'] is not None or step not in context.requirements.required_steps:
                raise DispatchStoreError('renewal_followup_check_state')
            self._route(context,route)
            if route.endpoint!='compliance/invoices':raise DispatchStoreError('renewal_followup_route')
            record_id=check_id(renewal_id,step)
            if self._sql('SELECT name FROM '+TABLE+' WHERE name=%s LOCK IN SHARE MODE NOWAIT',(record_id,)):
                raise DispatchStoreError('renewal_followup_check_reserved')
            observed=ComplianceExchangeObservation(context.requirements,record_id,route,
                self.owner.utc_now().replace(tzinfo=timezone.utc),None,request_bytes,None,None)
            if observed.step!=step:raise DispatchStoreError('renewal_followup_step_mismatch')
            header=self._reserve(context,record_id,route.endpoint,request_bytes,step=step)
            return header

    def expected_receipt(self,header,receipt,response):
        expected=_receipt(header,receipt['http_status'],receipt['request_id'],response)[0]
        # A backwards server clock is evidence to review, not a reason to lose
        # an exact response. Temporal order is enforced only at admission.
        utc(receipt['received_at_utc'])
        return dict(expected,received_at_utc=receipt['received_at_utc'])

    def retain(self,renewal_id,record_id,fence_token,response):
        with self._operation():
            if type(response) is not NativeResponse:raise DispatchStoreError('renewal_followup_response_type')
            # Do not discard a late exact response merely because the old head
            # changed. Current-head and current-certificate admission is separate.
            root=self.root._context(renewal_id,paused_head=False)
            header,body,receipt,saved=self.open_attempt(record_id)
            preparation,material,pause,row=root
            if (header['chain']!=renewal_id or header['owner_key']!=preparation['owner_key']
                    or header['fence_token']!=fence_token or header['root_attempt']!=row['renewal_attempt']
                    or header['preparation_sha256']!=sha256(encode_record_header(dict(preparation)))
                    or header['pause_sha256']!=sha256(encode_record_header(pause))):
                raise DispatchStoreError('renewal_followup_response_binding')
            expected=_receipt(dict(header),response.http_status,response.request_id,response.body)[0]
            received=receipt['received_at_utc'] if receipt else self.owner.utc_now().strftime('%Y-%m-%dT%H:%M:%S.%f')
            expected['received_at_utc']=received
            expected=self.expected_receipt(header,expected,response.body)
            if receipt is not None:
                if dict(receipt)!=expected or saved!=response.body:raise DispatchStoreError('renewal_followup_response_conflict')
                return False
            final=header['endpoint']=='production/csids'
            if final and (row['state']!='RENEWAL_FINAL_PENDING' or self._sql('SELECT final_attempt FROM `tabZATCA CSID Renewal` '
                    'WHERE name=%s LOCK IN SHARE MODE NOWAIT',(renewal_id,))[0]['final_attempt']!=record_id):
                raise DispatchStoreError('renewal_followup_final_pointer')
            encoded=encode_record_header(expected)
            self._sql('UPDATE '+TABLE+' SET state=%s,receipt_header=%s,receipt_ciphertext=%s WHERE name=%s AND state=%s',
                ('RESPONSE_RETAINED',encoded.decode(),self._cipher.seal(record_id,self.response_domain,encoded,response.body),record_id,'RESERVED'))
            self._changed_once()
            if final:
                self._sql('UPDATE `tabZATCA CSID Renewal` SET state=%s WHERE name=%s AND state=%s AND final_attempt=%s',
                    ('RENEWAL_FINAL_RESPONSE',renewal_id,'RENEWAL_FINAL_PENDING',record_id));self._changed_once()
            return True

    def checks(self,context,*,route):
        self._route(context,route)
        if route.endpoint!='compliance/invoices':raise DispatchStoreError('renewal_followup_route')
        allowed={context.request['record_id']};observations=[]
        for step in context.requirements.required_steps:
            record_id=check_id(context.preparation['record_id'],step);allowed.add(record_id)
            if not self._sql('SELECT name FROM '+TABLE+' WHERE name=%s LOCK IN SHARE MODE NOWAIT',(record_id,)):continue
            header,body,receipt,response=self._open_bound(context,record_id)
            observation=ComplianceExchangeObservation(context.requirements,record_id,route,utc(header['created_at_utc']),
                utc(receipt['received_at_utc']) if receipt else None,body,receipt['http_status'] if receipt else None,response)
            if observation.step!=step:raise DispatchStoreError('renewal_followup_saved_step')
            observations.append(observation)
        if context.row['final_attempt'] is not None:allowed.add(context.row['final_attempt'])
        rows=self._sql('SELECT name FROM '+TABLE+' WHERE chain=%s LIMIT 10 LOCK IN SHARE MODE NOWAIT',(context.preparation['record_id'],))
        if any(row['name'] not in allowed for row in rows) or len(rows)>8:
            raise DispatchStoreError('renewal_followup_unattributed_attempt')
        return ComplianceCheckSet(context.requirements,tuple(observations))

    def reserve_final(self,renewal_id,*,route,compliance_route):
        with self._operation():
            context=self.context(renewal_id,observed_at=self.owner.utc_now().replace(tzinfo=timezone.utc))
            if context.row['state']!='RENEWAL_CCSID_READY' or context.row['final_attempt'] is not None:
                raise DispatchStoreError('renewal_followup_final_reserved')
            self._route(context,route)
            if route.endpoint!='production/csids':raise DispatchStoreError('renewal_followup_route')
            checks=self.checks(context,route=compliance_route)
            if (len(checks.exchanges)!=len(context.requirements.required_steps) or any(check.outcome not in MATCHED for check in checks.exchanges)):
                raise DispatchStoreError('renewal_followup_incomplete_checks')
            digest=sha256(encode_record_header({check.step:check.observation_sha256 for check in checks.exchanges}))
            body=json.dumps({'compliance_request_id':context.issued.request_id},separators=(',',':')).encode()
            header=self._reserve(context,str(uuid4()),route.endpoint,body,checks_sha256=digest)
            self._sql('UPDATE `tabZATCA CSID Renewal` SET state=%s,final_attempt=%s WHERE name=%s AND state=%s AND final_attempt IS NULL',
                ('RENEWAL_FINAL_PENDING',header['record_id'],renewal_id,'RENEWAL_CCSID_READY'));self._changed_once()
            return header,body

    def admit_final(self,renewal_id,*,observed_at,compliance_route):
        with self._operation():
            preparation,material,pause,row=self.root._context(renewal_id,paused_head=True)
            pointer=self._sql('SELECT final_attempt FROM `tabZATCA CSID Renewal` WHERE name=%s FOR UPDATE NOWAIT',(renewal_id,))[0]['final_attempt']
            header,body,receipt,response=self.open_attempt(_identifier(pointer))
            if row['state'] not in ('RENEWAL_FINAL_RESPONSE','RENEWAL_FINAL_READY') or receipt is None:
                raise DispatchStoreError('renewal_followup_final_response_required')
            context=self.context(renewal_id,observed_at=utc(header['created_at_utc']))
            header,body,receipt,response=self._open_bound(context,pointer)
            checks=self.checks(context,route=compliance_route)
            digest=sha256(encode_record_header({check.step:check.observation_sha256 for check in checks.exchanges}))
            expected=json.dumps({'compliance_request_id':context.issued.request_id},separators=(',',':')).encode()
            if (header['endpoint']!='production/csids' or body!=expected or header['checks_sha256']!=digest
                    or not utc(header['created_at_utc'])<=utc(receipt['received_at_utc'])<=observed_at
                    or len(checks.exchanges)!=len(context.requirements.required_steps)
                    or any(check.outcome not in MATCHED or check.received_at>utc(header['created_at_utc']) for check in checks.exchanges)):
                raise DispatchStoreError('renewal_followup_final_checks_binding')
            intent=dict(public_key_sha256=preparation['new_public_key_sha256'],csr_sha256=preparation['csr_sha256'],
                seller_tax_id=preparation['seller_tax_id'],csr_serial=_configuration(material.old['custom_csr_config'])['csr.serial.number'])
            issued=parse_issued_csid(receipt['http_status'],response,intent=intent,csr=material.csr,observed_at=observed_at)
            reused=row['state']=='RENEWAL_FINAL_READY'
            RenewalEpochStore(self.owner,credential_owner_doctype=preparation['owner_doctype']).bind_candidate(
                preparation,pause,header,receipt,issued,owner=self.owner,create=not reused)
            if not reused:
                self._sql('UPDATE `tabZATCA CSID Renewal` SET state=%s WHERE name=%s AND state=%s AND final_attempt=%s',
                    ('RENEWAL_FINAL_READY',renewal_id,'RENEWAL_FINAL_RESPONSE',pointer));self._changed_once()
            return issued,reused
