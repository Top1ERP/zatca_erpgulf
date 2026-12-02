"""Inactive logical identity observed from retained legacy review custody.

This origin has no initial enrollment request or Final-CSID receipt. Never
invent those records to reuse the new-EGS activation path. The observation
reserves a logical identity but leaves both the legacy counter and all chain
native mapping/activation selectors untouched. A later owned handoff is required.
"""

from dataclasses import dataclass
from datetime import datetime

from .credential_identity import claimed_egs_identity_key
from .credential_snapshot import CredentialSnapshot
from .dispatch_record_codec import _identifier, decode_record_header, encode_record_header
from .dispatch_store import DispatchStoreError, _counter, _fingerprint
from .egs_unit_store import EGSUnitStore, INDEX_FIELDS, TABLE, _validate_unit_identity, certificate_epoch_key


BODY = b'zatca-observed-legacy-egs-unit/v1'
ORIGIN = 'LEGACY_REVIEW_V1'
FIELDS = ('record_id', 'owner_key', 'owner_doctype', 'owner_name', 'company', 'environment',
    'seller_tax_id', 'identity_key', 'initial_chain', 'initial_certificate_sha256',
    'initial_public_key_sha256', 'initial_epoch_key', 'origin', 'review_evidence_sha256',
    'legacy_source_unit', 'legacy_counter', 'observed_icv', 'observed_pih',
    'registered_by', 'registered_at_utc')
CONTINUITY = ('owner_key', 'owner_doctype', 'owner_name', 'company', 'environment',
    'seller_tax_id', 'certificate_sha256', 'public_key_sha256', 'base_url_sha256',
    'source_unit', 'legacy_counter')
MAX_REVIEW_LINKS = 64
MAX_REVIEW_XML_BYTES = 32 * 1024 * 1024


@dataclass(frozen=True, repr=False)
class LegacyUnitMapping:
    """Metadata only; not a delivery, activation or counter-seeding capability."""
    unit_id: str
    current_review_id: str
    observed_icv: str
    reused: bool
    active: bool = False


def validate_legacy_unit_header(header):
    if type(header) is not dict or set(header) != set(FIELDS):
        raise DispatchStoreError('legacy_unit_header_fields')
    _validate_unit_identity(header)
    _fingerprint(header['review_evidence_sha256'])
    _counter(header['observed_icv'])
    if header['origin'] != ORIGIN:
        raise DispatchStoreError('legacy_unit_origin')
    for key in ('legacy_source_unit', 'legacy_counter', 'observed_pih'):
        value = header[key]
        if (type(value) is not str or not 0 < len(value) <= 140 or value != value.strip()
                or any(ord(c) < 32 for c in value)):
            raise DispatchStoreError('legacy_unit_anchor')
    if header['legacy_source_unit'].startswith('egs:'):
        raise DispatchStoreError('legacy_unit_anchor')
    return encode_record_header(header)


def _binding(review, chain, identity_key):
    result = {key: review[key] for key in ('owner_key', 'owner_doctype', 'owner_name',
        'company', 'environment', 'seller_tax_id')}
    result.update(record_id=review['record_id'], initial_chain=review['record_id'], identity_key=identity_key,
        initial_certificate_sha256=review['certificate_sha256'], initial_public_key_sha256=review['public_key_sha256'],
        initial_epoch_key=certificate_epoch_key(review['environment'], review['certificate_sha256']), origin=ORIGIN,
        review_evidence_sha256=chain['registration_evidence_sha256'], legacy_source_unit=review['source_unit'],
        legacy_counter=review['legacy_counter'], observed_icv=review['icv'], observed_pih=review['invoice_hash'])
    return result


class LegacyUnitStore(EGSUnitStore):
    """Use the same indexed identity table with a distinct authenticated origin."""

    def __init__(self, runtime, owner, *, credential_owner_doctype):
        super().__init__(owner, credential_owner_doctype=credential_owner_doctype)
        self._runtime = runtime
        self._owner = owner
        indexes = self._sql('SELECT INDEX_NAME AS index_name,NON_UNIQUE AS non_unique,SEQ_IN_INDEX AS position,COLUMN_NAME AS column_name,'
            'SUB_PART AS prefix FROM information_schema.statistics WHERE table_schema=DATABASE() '
            'AND table_name=%s', ('tabZATCA Issuing Chain',))
        if not any(row['column_name'] == 'legacy_unit_observation_id' and row['non_unique'] == 0
                and row['position'] == 1 and row['prefix'] is None
                and sum(other['index_name'] == row['index_name'] for other in indexes) == 1 for row in indexes):
            raise DispatchStoreError('legacy_unit_observation_storage')
        columns = self._sql('SELECT DATA_TYPE AS kind,CHARACTER_MAXIMUM_LENGTH AS capacity,IS_NULLABLE AS nullable '
            'FROM information_schema.columns WHERE table_schema=DATABASE() AND table_name=%s AND column_name=%s',
            ('tabZATCA Issuing Chain', 'legacy_unit_observation_id'))
        if (len(columns) != 1 or columns[0]['kind'] not in ('char', 'varchar')
                or type(columns[0]['capacity']) is not int or columns[0]['capacity'] < 36
                or columns[0]['nullable'] != 'YES'):
            raise DispatchStoreError('legacy_unit_observation_storage')

    def _open_review(self, record_id, owner_key, *, current):
        from .chain_registration import decode_registration_header
        from .native_registration import _saved

        # Locators are untrusted until custody is authenticated. Check current
        # saved permissions before opening any root or predecessor XML payload.
        _saved(self._runtime, 'ZATCA Issuing Chain', record_id, self._owner.actor)
        chain = self.lock_recorded_chain(record_id, owner_key)
        rows = self._sql('SELECT registration_review_key,native_unit_id,epoch_number,previous_epoch_chain,'
            'epoch_certificate_key,activation_header,activation_ciphertext,legacy_unit_observation_id,'
            'SUBSTRING(registration_header,1,32769) AS header FROM `tabZATCA Issuing Chain` '
            'WHERE name=%s FOR UPDATE NOWAIT', (record_id,))
        if (len(rows) != 1 or chain['registration_kind'] != 'LEGACY_REVIEWED' or chain['active'] != 0
                or chain['active_owner_key'] is not None or chain['tail_issuance'] is not None
                or chain['active_attempt'] is not None or chain['state_version'] != (0 if current else 1)):
            raise DispatchStoreError('legacy_unit_review_state')
        row = rows[0]
        observation = row['legacy_unit_observation_id']
        if observation is not None:
            _identifier(observation)
            if observation != record_id:
                raise DispatchStoreError('legacy_unit_observation_binding')
        if (row['registration_review_key'] != (owner_key if current else None)
                or row['epoch_number'] not in (None, 0)
                or any(row[key] not in (None, '') for key in ('native_unit_id', 'previous_epoch_chain',
                    'epoch_certificate_key', 'activation_header', 'activation_ciphertext'))):
            raise DispatchStoreError('legacy_unit_review_mapping')
        locator, _encoded = decode_registration_header(row['header'])
        for doctype, name in ((locator['source_doctype'], locator['source_name']),
                ('Company', locator['company']), ('ZATCA ICV Counter', locator['legacy_counter']),
                ('File', locator['file_id'])):
            _saved(self._runtime, doctype, name, self._owner.actor)
        _saved(self._runtime, locator['owner_doctype'], locator['owner_name'], self._owner.actor, write=True)
        header, xml, _reason = self.open_reviewed_registration(chain)
        if (dict(header) != dict(locator) or chain['last_icv'] != header['icv']
                or chain['previous_hash'] != header['invoice_hash']):
            raise DispatchStoreError('legacy_unit_review_head')
        return chain, header, len(xml), observation

    def _previous_review(self, current, selected_key, seen, total):
        if (len(seen) >= MAX_REVIEW_LINKS or current['record_id'] in seen
                or current['supersedes_review'] is None):
            raise DispatchStoreError('legacy_unit_review_lineage')
        seen.add(current['record_id'])
        chain, previous, size, observation = self._open_review(current['supersedes_review'], selected_key, current=False)
        total += size
        if total > MAX_REVIEW_XML_BYTES:
            raise DispatchStoreError('legacy_unit_review_budget')
        if (any(previous[key] != current[key] for key in CONTINUITY)
                or int(previous['icv']) > int(current['icv'])
                or (previous['icv'] == current['icv'] and previous['invoice_hash'] != current['invoice_hash'])):
            raise DispatchStoreError('legacy_unit_review_continuity')
        return chain, previous, total, observation

    def bind_reviewed_unit(self, review_id, material, *, create=True):
        """Reserve/replay an inactive identity after the service's fresh review.

        A later same-certificate review must reach the original observation
        through authenticated supersession links. Keep the original observed
        head; never substitute the newer head or infer genesis from missing data.
        """
        from .native_registration import _saved
        from .native_dispatch import owner_key

        with self._operation():
            if type(material) is not CredentialSnapshot:
                raise DispatchStoreError('legacy_unit_material_required')
            key = material.owner
            selected_key = owner_key(key.doctype, key.name, material.route.environment)
            chain, review, total, observation = self._open_review(review_id, selected_key, current=True)
            if (review['certificate_sha256'] != material.certificate_der_sha256
                    or review['public_key_sha256'] != material.public_key_sha256):
                raise DispatchStoreError('legacy_unit_material_changed')
            identity_key = claimed_egs_identity_key(material.certificate, review['environment'])
            binding = _binding(review, chain, identity_key)
            rows = self._sql('SELECT name,'+','.join(INDEX_FIELDS)+',owner_doctype,owner_name,environment,'
                'active_epoch_id,state_version,SUBSTRING(identity_header,1,8193) AS identity_header,'
                'SUBSTRING(identity_ciphertext,1,513) AS identity_ciphertext FROM '+TABLE+
                ' WHERE record_id=%s OR owner_key=%s OR identity_key=%s OR initial_epoch_key=%s '
                'LIMIT 3 FOR UPDATE NOWAIT', (review_id, selected_key, identity_key, binding['initial_epoch_key']))
            if not rows:
                if create is not True:
                    raise DispatchStoreError('legacy_unit_observation_required')
                if observation is not None:
                    raise DispatchStoreError('legacy_unit_observation_missing')
                # The root-only observation locator survives review supersession.
                # A missing Unit must not be silently reconstructed as a new one.
                previous = review
                seen = set()
                while previous['supersedes_review'] is not None:
                    _chain, previous, total, marker = self._previous_review(previous, selected_key, seen, total)
                    if marker is not None:
                        raise DispatchStoreError('legacy_unit_observation_missing')
                clock = self._owner.utc_now()
                if type(clock) is not datetime or clock.tzinfo is not None:
                    raise DispatchStoreError('egs_unit_clock')
                header = dict(binding, registered_by=self._owner.actor,
                    registered_at_utc=clock.strftime('%Y-%m-%dT%H:%M:%S.%f'))
                encoded = validate_legacy_unit_header(header)
                values = {key: header[key] for key in (*INDEX_FIELDS, 'owner_doctype', 'owner_name', 'environment')}
                values.update(name=review_id, active_epoch_id=None, state_version=0,
                    identity_header=encoded.decode(),
                    identity_ciphertext=self._cipher.seal(review_id, 'egs-legacy-unit', encoded, BODY),
                    owner=self._owner.actor, modified_by=self._owner.actor, creation=clock, modified=clock, docstatus=0)
                self._insert(TABLE, values)
                self._sql('UPDATE `tabZATCA Issuing Chain` SET legacy_unit_observation_id=%s '
                    'WHERE name=%s AND active=0 AND state_version=0 AND legacy_unit_observation_id IS NULL',
                    (review_id, review_id))
                self._changed_once()
                return LegacyUnitMapping(review_id, review_id, header['observed_icv'], False)
            if len(rows) != 1:
                raise DispatchStoreError('legacy_unit_conflicting_identity')
            row = rows[0]
            _saved(self._runtime, 'ZATCA EGS Unit', row['name'], self._owner.actor)
            encoded = row['identity_header']
            if type(encoded) is not str or not 0 < len(encoded) <= 8192:
                raise DispatchStoreError('legacy_unit_identity_envelope')
            header = dict(decode_record_header(encoded.encode()))
            validate_legacy_unit_header(header)
            if (row['name'] != header['record_id'] or row['active_epoch_id'] is not None or row['state_version'] != 0
                    or any(row[key] != header[key] for key in (*INDEX_FIELDS, 'owner_doctype', 'owner_name', 'environment'))
                    or self._cipher.open(row['name'], 'egs-legacy-unit', encoded.encode(), row['identity_ciphertext']) != BODY):
                raise DispatchStoreError('legacy_unit_saved_mapping')
            current, original = review, chain
            seen = set()
            while current['record_id'] != header['initial_chain']:
                if observation is not None:
                    raise DispatchStoreError('legacy_unit_observation_binding')
                original, current, total, observation = self._previous_review(current, selected_key, seen, total)
            if observation != header['record_id']:
                raise DispatchStoreError('legacy_unit_observation_missing')
            expected = _binding(current, original, identity_key)
            if any(header[key] != value for key, value in expected.items()):
                raise DispatchStoreError('legacy_unit_original_binding')
            # A different certificate/counter/declared identity is a separately
            # reviewed transition, never permission to reset this observation.
            if any(binding[key] != header[key] for key in ('owner_key', 'owner_doctype', 'owner_name',
                    'company', 'environment', 'seller_tax_id', 'identity_key', 'initial_certificate_sha256',
                    'initial_public_key_sha256', 'initial_epoch_key', 'legacy_source_unit', 'legacy_counter')):
                raise DispatchStoreError('legacy_unit_material_changed')
            return LegacyUnitMapping(header['record_id'], review_id, header['observed_icv'], True)
