"""Resolve an epoch's Company from authenticated logical-Unit custody.

Credential ownership and the Company supplying API/settings are distinct for
shared issuers. Never substitute the owner's Company or a mutable device link
for the Unit's retained Company. This read grants no activation or transport.
"""

from .credential_material import validate_declared_linked_company_taxpayer
from .credential_settings import _resolve_owner_record_from_saved_company
from .dispatch_record_codec import _identifier, decode_record_header
from .dispatch_store import DispatchStoreError
from .egs_unit_store import BODY as INITIAL_BODY, validate_unit_header
from .legacy_unit_store import BODY as LEGACY_BODY, validate_legacy_unit_header
from .native_dispatch import owner_key
from .native_registration import _saved


def load_epoch_company(chain_id, target, *, runtime, owner):
    """Authorize identities, authenticate Unit binding, then select settings.

    Called after current owner WRITE. Current Chain/Unit/Company READ precedes
    opening Unit custody and any later old-key/renewal-payload decryption. No
    initial enrollment receipt is invented for the distinct legacy origin.
    """
    _identifier(chain_id)
    _saved(runtime,'ZATCA Issuing Chain',chain_id,owner.actor)
    rows = owner.database.sql('SELECT c.owner_key,c.owner_doctype,c.owner_name,c.environment,c.seller_tax_id,'
        'c.native_unit_id,c.epoch_number,u.name AS unit_name,u.record_id AS unit_id,'
        'u.owner_key AS unit_owner_key,u.owner_doctype AS unit_owner_doctype,u.owner_name AS unit_owner_name,'
        'u.environment AS unit_environment,u.identity_key,u.initial_chain,u.initial_epoch_key,'
        'u.active_epoch_id,u.state_version AS unit_version,'
        'SUBSTRING(u.identity_header,1,8193) AS header,SUBSTRING(u.identity_ciphertext,1,513) AS ciphertext '
        'FROM `tabZATCA Issuing Chain` c LEFT JOIN `tabZATCA EGS Unit` u ON u.record_id=c.native_unit_id '
        'WHERE c.name=%s LOCK IN SHARE MODE NOWAIT',(chain_id,),as_dict=True)
    owner.require_owner()
    if len(rows) != 1 or rows[0]['unit_id'] is None:
        raise DispatchStoreError('epoch_company_unit_missing')
    row = rows[0]
    unit_id = _identifier(row['unit_id'])
    _saved(runtime,'ZATCA EGS Unit',unit_id,owner.actor)
    if (row['unit_name'] != unit_id or row['native_unit_id'] != unit_id
            or row['active_epoch_id'] != chain_id or type(row['unit_version']) is not int
            or row['unit_version'] < 1 or type(row['epoch_number']) is not int
            or row['unit_version'] != row['epoch_number']
            or (row['owner_doctype'],row['owner_name']) != (target.doctype,target.name)
            or row['owner_key'] != owner_key(target.doctype,target.name,row['environment'])
            or type(row['header']) is not str or not 0 < len(row['header']) <= 8192):
        raise DispatchStoreError('epoch_company_unit_binding')
    encoded = row['header'].encode()
    header = dict(decode_record_header(encoded))
    if 'origin' in header:
        validate_legacy_unit_header(header)
        domain, expected = 'egs-legacy-unit', LEGACY_BODY
    else:
        validate_unit_header(header)
        domain, expected = 'egs-unit', INITIAL_BODY
    company = _saved(runtime,'Company',header['company'],owner.actor)
    if (header['record_id'] != unit_id or header['initial_chain'] != row['initial_chain']
            or header['initial_epoch_key'] != row['initial_epoch_key'] or header['identity_key'] != row['identity_key']
            or any(header[key] != row[key] for key in ('owner_key','owner_doctype','owner_name','environment','seller_tax_id'))
            or any(row['unit_'+key] != row[key] for key in ('owner_key','owner_doctype','owner_name','environment'))
            or company.get('tax_id') != header['seller_tax_id']
            or owner.cipher.open(unit_id,domain,encoded,row['ciphertext']) != expected):
        raise DispatchStoreError('epoch_company_identity_binding')
    if target.doctype == 'Company' and target.name != company.name:
        # A registered Unit already binds this shared owner to this Company.
        # Its certificate lifecycle must survive removal of an old invoice or
        # device; an arbitrary same-VAT Company is not a caller-selectable route.
        validate_declared_linked_company_taxpayer(company.name,company.get('tax_id'),target.name,target.get('tax_id'))
        kind = 'linked_company'
    else:
        selected, kind = _resolve_owner_record_from_saved_company(company,target,
            load_doc=lambda dt,name:_saved(runtime,dt,name,owner.actor))
        if (selected.doctype,selected.name) != (target.doctype,target.name):
            raise DispatchStoreError('epoch_company_owner_changed')
    return company, kind, header['environment']
