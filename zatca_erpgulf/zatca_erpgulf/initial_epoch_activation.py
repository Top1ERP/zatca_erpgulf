"""Reviewed first native epoch activation from retained initial enrollment.

Development/qualification of this service is separate from installed rollout.
It performs no authority request, invoice generation, credential replacement,
legacy adoption, worker restart or renewal. The native rollout/fleet acceptance
gate must be satisfied operationally before enabling this on an installed site.
"""

from datetime import datetime, timezone
import hashlib
import re

import frappe
from frappe import _

from .api_routing import resolve_api_route
from .chain_registration import reason_bytes
from .credential_material import NATIVE_OWNER_MARKER
from .credential_identity import declared_egs_identity_key
from .credential_settings import _resolve_owner_record_from_saved_company
from .dispatch_record_codec import _identifier, encode_record_header
from .egs_unit_store import EGSUnitStore
from .epoch_activation import active_epoch_proof, validate_activation
from .invoice_xml_core import INITIAL_PREVIOUS_HASH
from .native_dispatch import owner_key
from .native_enrollment import _compliance, _issued, _matches_owner, _writes
from .native_identity_inventory import require_distinct_new_declaration, require_range_engines, require_range_isolation
from .native_onboarding import native_mode_enabled, _verify_saved_csr, intent_sha256
from .native_registration import _saved
from .operation_messages import mute_operation_messages
from .worker_transaction import owned_worker_transaction


REVIEW = 'The initial certificate epoch could not be activated. Review its saved enrollment, logical unit, pending work and existing counters. No invoice was generated or sent and no existing counter was reset.'
ACTIVATED = 'The first local certificate epoch was activated from its saved enrollment. Its first generated document will use ICV 1. No invoice was generated or sent and no credentials were replaced.'
REUSED = 'The saved initial activation was verified. This epoch was already active; its current counter and credentials were preserved. No invoice was generated or sent.'


class InitialActivationError(RuntimeError):
    http_status_code = 417
    def __init__(self, code, message=REVIEW, *, commit_uncertain=False):
        self.code, self.commit_uncertain = code, commit_uncertain
        super().__init__(message)


def _load(chain_id, runtime, owner):
    rows = owner.database.sql('SELECT owner_doctype,owner_name FROM `tabZATCA Issuing Chain` WHERE name=%s', (chain_id,), as_dict=True)
    owner.require_owner()
    if len(rows) != 1 or rows[0]['owner_doctype'] not in ('Company','ZATCA Multiple Setting'):
        raise InitialActivationError('initial_activation_locator')
    target = _saved(runtime, rows[0]['owner_doctype'], rows[0]['owner_name'], owner.actor, write=True)
    company = target if target.doctype == 'Company' else _saved(runtime,'Company',target.get('custom_linked_doctype'),owner.actor)
    selected, _kind = _resolve_owner_record_from_saved_company(company,target,
        load_doc=lambda dt,name:_saved(runtime,dt,name,owner.actor))
    if (selected.doctype,selected.name) != (target.doctype,target.name):
        raise InitialActivationError('initial_activation_shared_owner')
    settings = company.as_dict() if hasattr(company,'as_dict') else vars(company)
    route = resolve_api_route(settings,'compliance',onboarding_only=True)
    store = EGSUnitStore(owner,credential_owner_doctype=target.doctype)
    chain = store.lock_recorded_chain(chain_id,owner_key(target.doctype,target.name,route.environment))
    _saved(runtime,'ZATCA Issuing Chain',chain_id,owner.actor)
    links = store._sql('SELECT native_unit_id FROM `tabZATCA Issuing Chain` WHERE name=%s LOCK IN SHARE MODE NOWAIT', (chain_id,))
    if len(links) != 1: raise InitialActivationError('initial_activation_unit_locator')
    unit_id = _identifier(links[0]['native_unit_id'])
    _saved(runtime,'ZATCA EGS Unit',unit_id,owner.actor)
    intent, csr, state = store.open_onboarding_intent(chain)
    if (state != 'FINAL_READY' or target.get(NATIVE_OWNER_MARKER) != chain_id
            or intent['company'] != company.name or intent['seller_tax_id'] != company.get('tax_id')
            or intent['environment'] != route.environment
            or intent['base_url_sha256'] != hashlib.sha256(route.url.removesuffix('/compliance').encode()).hexdigest()
            or intent_sha256(encode_record_header(dict(intent)),csr) != chain['registration_evidence_sha256']):
        raise InitialActivationError('initial_activation_saved_binding')
    _verify_saved_csr(target,intent,csr)
    status = store._sql('SELECT onboarding_compliance_attempt,onboarding_final_attempt FROM `tabZATCA Issuing Chain` '
        'WHERE name=%s LOCK IN SHARE MODE NOWAIT',(chain_id,))[0]
    final_id = _identifier(status['onboarding_final_attempt'])
    final_header, _body, _receipt, _response = store.open_attempt(final_id)
    # The Compliance certificate is historical evidence at the Final request's
    # retained time; a valid current Production leaf must not depend forever on
    # the earlier Compliance leaf remaining unexpired.
    final_clock = datetime.strptime(final_header['created_at_utc'],'%Y-%m-%dT%H:%M:%S.%f').replace(tzinfo=timezone.utc)
    compliance = _compliance(store,status,target=target,intent=intent,csr=csr,chain=chain,
        observed_at=final_clock,final_saved=True)
    final_header, issued = _issued(store,final_id,intent=intent,csr=csr,chain=chain,endpoint='production/csids',
        compliance=compliance,observed_at=owner.utc_now().replace(tzinfo=timezone.utc))
    _matches_owner(target,_writes(target,issued,'production/csids'),allow_compliance=True)
    store.inspect_initial_epoch(chain,intent,final_header,issued)
    return target,store,chain,intent


def _empty_first_epoch(owner, runtime, target, store, chain, intent):
    store._initial_locked(chain)
    if target.get('custom_zatca_icv_counter') or target.get('custom_pih') not in (None,'',INITIAL_PREVIOUS_HASH):
        raise InitialActivationError('initial_activation_owner_history')
    require_range_isolation(owner)
    inventory = require_distinct_new_declaration(runtime,owner,target,
        declared_egs_identity_key(chain['environment'],chain['seller_tax_id'],intent['csr_serial']))
    related = tuple(row for row in inventory.owners if (row.doctype,row.name)==(target.doctype,target.name)
        or target.doctype=='Company' and row.delegates_to_company and row.linked_company==target.name)
    aliases = tuple(sorted({row.legacy_unit for row in related}))
    tables = ('tabZATCA ICV Counter','tabSales Invoice','tabPOS Invoice','tabZATCA Submission Intent','tabZATCA Issuance')
    for table in tables: store._sql('SELECT name FROM `'+table+'` LIMIT 0')
    require_range_engines(owner,tables)
    counters = store._sql('SELECT name FROM `tabZATCA ICV Counter` WHERE issuing_unit IN ('+
        ','.join('%s' for _ in aliases)+') LIMIT 1 LOCK IN SHARE MODE NOWAIT',aliases)
    if counters or any(row.counter_reference for row in related):
        raise InitialActivationError('initial_activation_legacy_counter')
    if store._sql('SELECT name FROM `tabZATCA Issuance` WHERE chain=%s LIMIT 1 LOCK IN SHARE MODE NOWAIT',(chain['record_id'],)):
        raise InitialActivationError('initial_activation_existing_original')
    if store._sql('SELECT name FROM `tabZATCA Issuing Chain` WHERE owner_key=%s AND name<>%s LIMIT 1 '
            'LOCK IN SHARE MODE NOWAIT',(chain['owner_key'],chain['record_id'])):
        raise InitialActivationError('initial_activation_other_registration')
    for table in ('tabSales Invoice','tabPOS Invoice'):
        if store._sql('SELECT name FROM `'+table+'` WHERE custom_zatca_issuing_unit=%s AND '
                '(COALESCE(CAST(custom_zatca_icv AS CHAR),\'\') NOT IN (\'\',\'0\') OR COALESCE(custom_uuid,\'\')<>\'\') '
                'LIMIT 1 LOCK IN SHARE MODE NOWAIT',('egs:'+chain['record_id'],)):
            raise InitialActivationError('initial_activation_saved_source_history')
    # Chain is authenticated inside intent headers, not a plain SQL column.
    # Inspect claimable/incomplete scheduling work. Closed states here are only
    # a scheduler predicate, never invoice-acceptance evidence: this new epoch
    # must independently have no generated original or earlier activation.
    # Unassigned stages are held rather than inferred to belong elsewhere.
    from .submission_intent import open_intent
    after = ''
    while True:
        rows = store._sql('SELECT name,source_doctype,source_name FROM `tabZATCA Submission Intent` '
            'WHERE name>%s AND (state IS NULL OR state NOT IN (\'COMPLETE\',\'RETIRED\')) '
            'ORDER BY name LIMIT 32 LOCK IN SHARE MODE NOWAIT',(after,))
        if not rows: break
        for row in rows:
            _saved(runtime,row['source_doctype'],row['source_name'],owner.actor)
            saved, header = open_intent(owner,row['name'],lock=True,allow_staged=True)
            if saved['state'] not in ('COMPLETE','RETIRED') and header.get('chain') in (None,chain['record_id']):
                raise InitialActivationError('initial_activation_pending_request')
            after = _identifier(row['name'])


def activate_initial_epoch(chain_id, reason, *, runtime, translate):
    try:
        _identifier(chain_id); reason_data = reason_bytes(reason)
        if not native_mode_enabled(runtime): raise InitialActivationError('initial_activation_disabled')
        with owned_worker_transaction(runtime) as owner:
            if 'System Manager' not in runtime.get_roles(owner.actor): raise InitialActivationError('initial_activation_manager_required')
            target,store,chain,intent = _load(chain_id,runtime,owner)
            if chain['active'] == 1:
                if active_epoch_proof(store,chain) is None: raise InitialActivationError('initial_activation_proof_missing')
                return dict(chain_id=chain_id,unit_id=chain_id,active=True,reused=True,last_icv=chain['last_icv'],message=translate(REUSED))
            _empty_first_epoch(owner,runtime,target,store,chain,intent)
            row = store._sql('SELECT active_epoch_id,state_version,SUBSTRING(identity_header,1,8193) AS identity_header '
                'FROM `tabZATCA EGS Unit` WHERE record_id=%s FOR UPDATE NOWAIT',(chain_id,))[0]
            existing = store._sql('SELECT activation_header,activation_ciphertext FROM `tabZATCA Issuing Chain` WHERE name=%s '
                'FOR UPDATE NOWAIT',(chain_id,))[0]
            if row['active_epoch_id'] is not None or row['state_version'] not in (None,0) or any(value not in (None,'') for value in existing.values()):
                raise InitialActivationError('initial_activation_partial_state')
            clock = owner.utc_now()
            from .egs_unit_store import certificate_epoch_key
            proof = dict(record_id=chain_id,unit_id=chain_id,unit_header_sha256=hashlib.sha256(row['identity_header'].encode()).hexdigest(),
                owner_key=chain['owner_key'],epoch_certificate_key=certificate_epoch_key(chain['environment'],chain['certificate_sha256']),
                certificate_sha256=chain['certificate_sha256'],public_key_sha256=chain['public_key_sha256'],epoch_number=1,unit_version=1,
                chain_version=chain['state_version']+1,seed_icv='0',seed_pih=INITIAL_PREVIOUS_HASH,
                activated_by=owner.actor,activated_at_utc=clock.strftime('%Y-%m-%dT%H:%M:%S.%f'),reason_sha256=hashlib.sha256(reason_data).hexdigest())
            encoded = validate_activation(proof)
            encrypted = owner.cipher.seal(chain_id,'egs-activation',encoded,reason_data)
            store._sql('UPDATE `tabZATCA EGS Unit` SET active_epoch_id=%s,state_version=1,modified=%s,modified_by=%s '
                'WHERE record_id=%s AND active_epoch_id IS NULL AND COALESCE(state_version,0)=0',(chain_id,clock,owner.actor,chain_id))
            store._changed_once()
            store._sql('UPDATE `tabZATCA Issuing Chain` SET active=1,active_owner_key=owner_key,activation_header=%s,'
                'activation_ciphertext=%s,state_version=state_version+1,modified=%s,modified_by=%s WHERE name=%s AND active=0 '
                'AND active_owner_key IS NULL AND state_version=%s',(encoded.decode(),encrypted,clock,owner.actor,chain_id,chain['state_version']))
            store._changed_once()
            current = store.lock_active_chain(chain['owner_key'])
            if active_epoch_proof(store,current) != proof: raise InitialActivationError('initial_activation_readback')
            owner.commit()
            return dict(chain_id=chain_id,unit_id=chain_id,active=True,reused=False,last_icv='0',message=translate(ACTIVATED))
    except Exception as error:
        value = getattr(error,'code',None)
        code = value if type(value) is str and re.fullmatch(r'[a-z][a-z0-9_]{0,100}',value) else 'initial_activation_review'
        uncertain = getattr(error,'commit_uncertain',False) is True
    raise InitialActivationError(code,REVIEW,commit_uncertain=uncertain)


@frappe.whitelist(methods=['POST'])
def activate_saved_initial_epoch(chain_id, reason):
    code = None; uncertain = False
    try:
        with mute_operation_messages(frappe): result = activate_initial_epoch(chain_id,reason,runtime=frappe,translate=_)
    except Exception as error:
        code = error.code if isinstance(error,InitialActivationError) else 'initial_activation_review'
        uncertain = getattr(error,'commit_uncertain',False) is True
    if code is not None:
        try: frappe.log_error(title='ZATCA initial epoch activation review',message=code)
        except Exception: pass
        raise InitialActivationError(code,_(REVIEW),commit_uncertain=uncertain)
    return result
