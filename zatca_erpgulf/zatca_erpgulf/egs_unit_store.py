"""Stable logical EGS identity and its first retained CSID epoch.

The initial enrollment coordinator verifies the exact issued material first.
This store binds that result to immutable request/receipt custody in the same
owned transaction. It never activates a chain or resets an existing ledger.
"""

from datetime import datetime
import hashlib

from .credential_identity import declared_egs_identity_key
from .dispatch_record_codec import _identifier, encode_record_header, decode_record_header
from .dispatch_store import DispatchStoreError, _fingerprint
from .native_identity_inventory import require_range_engines
from .onboarding_response import IssuedCSID
from .onboarding_store import OnboardingStore


TABLE = '`tabZATCA EGS Unit`'
BODY = b'zatca-native-egs-initial-epoch/v1'
FIELDS = ('record_id', 'owner_key', 'owner_doctype', 'owner_name', 'company', 'environment', 'seller_tax_id',
    'identity_key', 'initial_chain', 'initial_certificate_sha256', 'initial_public_key_sha256',
    'initial_epoch_key', 'initial_intent_sha256', 'initial_final_attempt', 'initial_receipt_sha256',
    'registered_by', 'registered_at_utc')
INDEX_FIELDS = ('record_id', 'owner_key', 'identity_key', 'initial_chain', 'initial_epoch_key')


def certificate_epoch_key(environment, certificate_sha256):
    if environment not in ('Sandbox', 'Simulation', 'Production'):
        raise DispatchStoreError('egs_epoch_environment')
    _fingerprint(certificate_sha256)
    # This is certificate identity, independent of secret/token spelling,
    # human invoice numbers and the owner name. It is not a stable EGS ID.
    return hashlib.sha256(('zatca-csid-epoch/v1\0'+environment+'\0'+certificate_sha256).encode()).hexdigest()


def validate_unit_header(header):
    if type(header) is not dict or set(header) != set(FIELDS):
        raise DispatchStoreError('egs_unit_header_fields')
    _validate_unit_identity(header)
    _identifier(header['initial_final_attempt'])
    for key in ('initial_intent_sha256', 'initial_receipt_sha256'):
        _fingerprint(header[key])
    return encode_record_header(header)


def unit_envelope_contract(header):
    """Select an existing origin's validator/domain without inventing receipts.

    This is syntax/domain selection, not active-epoch admission or permission
    to open custody. Initial-enrollment writers retain their strict validator.
    """
    if type(header) is not dict:
        raise DispatchStoreError('egs_unit_header_fields')
    if 'origin' in header:
        from .legacy_unit_store import BODY as LEGACY_BODY, validate_legacy_unit_header
        return validate_legacy_unit_header(header), 'egs-legacy-unit', LEGACY_BODY
    return validate_unit_header(header), 'egs-unit', BODY


def _validate_unit_identity(header):
    """Shared identity syntax; enrollment and legacy origins remain distinct."""
    for key in ('record_id', 'initial_chain'):
        _identifier(header[key])
    for key in ('owner_key', 'identity_key', 'initial_certificate_sha256', 'initial_public_key_sha256',
            'initial_epoch_key'):
        _fingerprint(header[key])
    if (header['record_id'] != header['initial_chain'] or header['owner_doctype'] not in ('Company', 'ZATCA Multiple Setting')
            or header['initial_epoch_key'] != certificate_epoch_key(header['environment'], header['initial_certificate_sha256'])):
        raise DispatchStoreError('egs_unit_initial_binding')
    for key in ('owner_name', 'company', 'seller_tax_id', 'registered_by'):
        value = header[key]
        if type(value) is not str or not 0 < len(value) <= 140 or value != value.strip() or any(ord(c) < 32 for c in value):
            raise DispatchStoreError('egs_unit_identity')
    if header['registered_by'] == 'Guest':
        raise DispatchStoreError('egs_unit_actor')
    try:
        clock = datetime.strptime(header['registered_at_utc'], '%Y-%m-%dT%H:%M:%S.%f')
        valid = clock.strftime('%Y-%m-%dT%H:%M:%S.%f') == header['registered_at_utc']
    except (TypeError, ValueError): valid = False
    if not valid:
        raise DispatchStoreError('egs_unit_clock')


class EGSUnitStore(OnboardingStore):
    def __init__(self, owner, *, credential_owner_doctype):
        if credential_owner_doctype not in ('Company', 'ZATCA Multiple Setting'):
            raise DispatchStoreError('egs_unit_owner_type')
        super().__init__(owner.database, storage_namespace=owner.storage_namespace,
            cipher=owner.cipher, owner_check=owner.owner_current)
        tables = tuple(dict.fromkeys(('tabZATCA EGS Unit', 'tabZATCA Issuing Chain',
            'tabZATCA Onboarding Attempt', 'tabCompany', 'tab'+credential_owner_doctype)))
        for table in tables:
            self._sql('SELECT name FROM `'+table+'` LIMIT 0')
        require_range_engines(owner, tables)
        self._schema()

    def _schema(self):
        for table, expected in (('tabZATCA EGS Unit', (*INDEX_FIELDS, 'active_epoch_id')),
                ('tabZATCA Issuing Chain', ('epoch_certificate_key', 'previous_epoch_chain'))):
            indexes = self._sql('SELECT INDEX_NAME AS index_name,NON_UNIQUE AS non_unique,SEQ_IN_INDEX AS position,'
                'COLUMN_NAME AS column_name,SUB_PART AS prefix FROM information_schema.statistics '
                'WHERE table_schema=DATABASE() AND table_name=%s', (table,))
            for field in expected:
                if not any(row['column_name'] == field and row['non_unique'] == 0 and row['position'] == 1 and row['prefix'] is None
                        and sum(other['index_name'] == row['index_name'] for other in indexes) == 1 for row in indexes):
                    raise DispatchStoreError('egs_unit_unique_storage')
        columns = self._sql('SELECT TABLE_NAME AS table_name,COLUMN_NAME AS column_name,DATA_TYPE AS kind,'
            'CHARACTER_MAXIMUM_LENGTH AS capacity,IS_NULLABLE AS nullable FROM information_schema.columns '
            'WHERE table_schema=DATABASE() AND table_name IN (%s,%s)', ('tabZATCA EGS Unit', 'tabZATCA Issuing Chain'))
        found = {(row['table_name'], row['column_name']): row for row in columns}
        for field in (*INDEX_FIELDS, 'owner_doctype', 'owner_name', 'environment'):
            row = found.get(('tabZATCA EGS Unit', field), {})
            if row.get('kind') not in ('char', 'varchar') or type(row.get('capacity')) is not int or row['capacity'] < 64:
                raise DispatchStoreError('egs_unit_column_storage')
        for field in ('identity_header', 'identity_ciphertext'):
            if found.get(('tabZATCA EGS Unit', field), {}).get('kind') != 'longtext':
                raise DispatchStoreError('egs_unit_column_storage')
        for field, minimum in (('native_unit_id', 36), ('previous_epoch_chain', 36), ('epoch_certificate_key', 64)):
            row = found.get(('tabZATCA Issuing Chain', field), {})
            if (row.get('kind') not in ('char', 'varchar') or type(row.get('capacity')) is not int
                    or row['capacity'] < minimum or row.get('nullable') != 'YES'):
                raise DispatchStoreError('egs_epoch_column_storage')
        if found.get(('tabZATCA Issuing Chain', 'epoch_number'), {}).get('kind') != 'int':
            raise DispatchStoreError('egs_epoch_column_storage')
        if any(found.get(('tabZATCA Issuing Chain',field),{}).get('kind') != 'longtext'
                for field in ('activation_header','activation_ciphertext')):
            raise DispatchStoreError('egs_epoch_activation_storage')
        active = found.get(('tabZATCA EGS Unit', 'active_epoch_id'), {})
        if (active.get('kind') not in ('char','varchar') or type(active.get('capacity')) is not int
                or active['capacity'] < 36 or active.get('nullable') != 'YES'
                or found.get(('tabZATCA EGS Unit','state_version'),{}).get('kind') != 'int'):
            raise DispatchStoreError('egs_unit_selector_storage')

    def bind_initial_epoch(self, chain, intent, final_header, issued, *, actor, occurred_at, create):
        """Bind first verified Final-CSID admission, leaving both records inactive.

        The logical unit ID initially equals its first chain's opaque UUID; the
        entities have distinct roles/tables and later epochs retain this unit ID.
        Replays authenticate the existing mapping; they cannot rebuild a missing
        unit or overwrite a partial historical linkage.
        """
        return self._initial_epoch(chain, intent, final_header, issued, actor=actor,
            occurred_at=occurred_at, create=create, inspect_active=False)

    def inspect_initial_epoch(self, chain, intent, final_header, issued):
        """Authenticate an existing first mapping, including after issuance.

        This read cannot create a mapping or change the current generated head.
        Activation owns its separate proof and current unit-selector checks.
        """
        return self._initial_epoch(chain, intent, final_header, issued, actor=None,
            occurred_at=None, create=False, inspect_active=True)

    def _initial_epoch(self, chain, intent, final_header, issued, *, actor, occurred_at, create, inspect_active):
        with self._operation():
            if inspect_active and chain['active'] == 1:
                if (create or self._locked_chains.get(chain['record_id']) is not chain
                        or chain['registration_kind'] != 'NEW_EGS' or chain['active_owner_key'] != chain['owner_key']):
                    raise DispatchStoreError('egs_unit_inspection_binding')
                states = self._sql('SELECT onboarding_state,onboarding_final_attempt FROM `tabZATCA Issuing Chain` '
                    'WHERE name=%s LOCK IN SHARE MODE NOWAIT', (chain['record_id'],))
                if len(states) != 1: raise DispatchStoreError('egs_unit_initial_state')
                state = states[0]
            else:
                self._initial_locked(chain)
                state = self.state(chain)
            saved, _request, receipt, _response = self.open_attempt(final_header['record_id'])
            if (type(issued) is not IssuedCSID or state['onboarding_state'] != 'FINAL_READY'
                    or state['onboarding_final_attempt'] != final_header['record_id']
                    or dict(saved) != dict(final_header) or receipt is None or receipt['http_status'] != 200
                    or final_header['endpoint'] != 'production/csids' or final_header['chain'] != chain['record_id']
                    or final_header['intent_sha256'] != chain['registration_evidence_sha256']
                    or issued.certificate_sha256 != chain['certificate_sha256']
                    or issued.public_key_sha256 != chain['public_key_sha256']):
                raise DispatchStoreError('egs_unit_final_admission_binding')
            binding = {key: intent[key] for key in ('owner_key', 'owner_doctype', 'owner_name', 'company', 'environment', 'seller_tax_id')}
            binding.update(record_id=chain['record_id'], initial_chain=chain['record_id'],
                identity_key=declared_egs_identity_key(intent['environment'], intent['seller_tax_id'], intent['csr_serial']),
                initial_certificate_sha256=issued.certificate_sha256, initial_public_key_sha256=issued.public_key_sha256,
                initial_epoch_key=certificate_epoch_key(intent['environment'], issued.certificate_sha256),
                initial_intent_sha256=chain['registration_evidence_sha256'], initial_final_attempt=final_header['record_id'],
                initial_receipt_sha256=hashlib.sha256(encode_record_header(dict(receipt))).hexdigest())
            rows = self._sql('SELECT name,'+','.join(INDEX_FIELDS)+',owner_doctype,owner_name,environment,'
                'SUBSTRING(identity_header,1,8193) AS identity_header,SUBSTRING(identity_ciphertext,1,513) AS identity_ciphertext '
                'FROM '+TABLE+' WHERE record_id=%s OR owner_key=%s OR identity_key=%s OR initial_epoch_key=%s '
                'LIMIT 3 FOR UPDATE NOWAIT', (binding['record_id'], binding['owner_key'], binding['identity_key'], binding['initial_epoch_key']))
            links = self._sql('SELECT native_unit_id,epoch_number,previous_epoch_chain,epoch_certificate_key '
                'FROM `tabZATCA Issuing Chain` WHERE name=%s FOR UPDATE NOWAIT', (chain['record_id'],))
            expected_links = dict(native_unit_id=binding['record_id'], epoch_number=1, previous_epoch_chain=None,
                epoch_certificate_key=binding['initial_epoch_key'])
            if len(links) != 1:
                raise DispatchStoreError('egs_unit_chain_missing')
            if rows:
                if len(rows) != 1:
                    raise DispatchStoreError('egs_unit_conflicting_identity')
                row = rows[0]; encoded = row['identity_header']
                if type(encoded) is not str or not 0 < len(encoded) <= 8192:
                    raise DispatchStoreError('egs_unit_identity_envelope')
                header = dict(decode_record_header(encoded.encode())); validate_unit_header(header)
                if (row['name'] != binding['record_id'] or any(header[key] != value for key, value in binding.items())
                        or any(row[key] != header[key] for key in (*INDEX_FIELDS, 'owner_doctype', 'owner_name', 'environment'))
                        or links[0] != expected_links or self._cipher.open(binding['record_id'], 'egs-unit',
                            encoded.encode(), row['identity_ciphertext']) != BODY):
                    raise DispatchStoreError('egs_unit_saved_mapping')
                return binding['record_id'], True
            if (not create or links[0]['epoch_number'] not in (None, 0)
                    or any(links[0][key] not in (None, '') for key in ('native_unit_id', 'previous_epoch_chain', 'epoch_certificate_key'))):
                raise DispatchStoreError('egs_unit_mapping_missing_or_partial')
            if type(occurred_at) is not datetime or occurred_at.tzinfo is not None:
                raise DispatchStoreError('egs_unit_clock')
            header = dict(binding, registered_by=actor, registered_at_utc=occurred_at.strftime('%Y-%m-%dT%H:%M:%S.%f'))
            encoded = validate_unit_header(header)
            encrypted = self._cipher.seal(binding['record_id'], 'egs-unit', encoded, BODY)
            values = {key: binding[key] for key in (*INDEX_FIELDS, 'owner_doctype', 'owner_name', 'environment')}
            values.update(name=binding['record_id'], identity_header=encoded.decode(), identity_ciphertext=encrypted,
                active_epoch_id=None, state_version=0,
                owner=actor, modified_by=actor, creation=occurred_at, modified=occurred_at, docstatus=0)
            self._insert(TABLE, values)
            self._sql('UPDATE `tabZATCA Issuing Chain` SET native_unit_id=%s,epoch_number=1,epoch_certificate_key=%s,state_version=state_version+1 '
                'WHERE name=%s AND active=0 AND state_version=%s AND native_unit_id IS NULL AND (epoch_number IS NULL OR epoch_number=0) '
                'AND previous_epoch_chain IS NULL AND epoch_certificate_key IS NULL',
                (binding['record_id'], binding['initial_epoch_key'], chain['record_id'], chain['state_version']))
            self._changed_once()
            return binding['record_id'], False
