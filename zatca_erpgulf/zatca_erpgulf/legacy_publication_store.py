"""Append-only reconciled historical print reviews, not generation provenance.

Each explicit revision freezes the currently reconciled Source profile and an
independent exact XML copy. Neither the review nor its head is an acceptance
flag. Source authorization precedes opening this copy; live receipt assessment
remains separate. Caller owns the transaction and all commits/rollbacks.
"""

from datetime import datetime
from uuid import uuid4

from .artifact_evidence import MAX_XML_BYTES
from .chain_registration import reason_bytes
from .custody_frames import encode_frames, decode_frames
from .dispatch_record_codec import _identifier, encode_record_header, decode_record_header
from .dispatch_store import DispatchStore, DispatchStoreError, _fingerprint, _counter, MAX_CIPHERTEXT_CHARS
from .legacy_delivery_codec import sha
from .native_identity_inventory import require_range_engines
from .saved_form_source import saved_form_name


TABLE = '`tabZATCA Legacy Publication`'
PROFILE = 'RECONCILED_LEGACY_PUBLICATION_V1'
SOURCE_PROFILE = 'CURRENT_RECONCILED_LEGACY_SOURCE_V1'
MAGIC = b'zatca-legacy-publication/v1\0'
BOUNDS = (4096, MAX_XML_BYTES)
MAX_VERSIONS = 64
FIELDS = frozenset(('profile', 'source_profile', 'record_id', 'delivery_review', 'delivery_header_sha256',
    'company', 'source_doctype', 'source_name', 'source_unit', 'invoice_uuid', 'icv', 'xml_sha256',
    'source_sha256', 'financial_value_sha256', 'version', 'previous_record', 'previous_header_sha256',
    'reason_sha256', 'reviewed_by', 'reviewed_at_utc'))
INDEX = ('record_id', 'delivery_review', 'source_doctype', 'source_name', 'version', 'previous_record')


def validate_header(header):
    if (type(header) is not dict or set(header) != FIELDS or header['profile'] != PROFILE
            or header['source_profile'] != SOURCE_PROFILE or header['source_doctype'] not in ('Sales Invoice', 'POS Invoice')
            or type(header['version']) is not int or not 1 <= header['version'] <= MAX_VERSIONS):
        raise DispatchStoreError('legacy_publication_header')
    for field in ('record_id', 'delivery_review', 'invoice_uuid'): _identifier(header[field])
    for field in ('company', 'source_name', 'source_unit', 'reviewed_by'): saved_form_name(header[field])
    if header['source_unit'].startswith('egs:'):
        raise DispatchStoreError('legacy_publication_native_source')
    for field in ('delivery_header_sha256', 'xml_sha256', 'source_sha256', 'financial_value_sha256',
            'previous_header_sha256', 'reason_sha256'): _fingerprint(header[field])
    _counter(header['icv'])
    if header['version'] == 1:
        if header['previous_record'] is not None or header['previous_header_sha256'] != '0'*64:
            raise DispatchStoreError('legacy_publication_previous')
    else: _identifier(header['previous_record'])
    stamp = header['reviewed_at_utc']
    if type(stamp) is not str or datetime.strptime(stamp, '%Y-%m-%dT%H:%M:%S.%f').strftime('%Y-%m-%dT%H:%M:%S.%f') != stamp:
        raise DispatchStoreError('legacy_publication_clock')
    return encode_record_header(header)


class LegacyPublicationStore(DispatchStore):
    def __init__(self, owner):
        super().__init__(owner.database, storage_namespace=owner.storage_namespace,
            cipher=owner.cipher, owner_check=owner.owner_current)
        self.owner = owner
        self._sql('SELECT name FROM '+TABLE+' LIMIT 0')
        require_range_engines(owner, ('tabZATCA Legacy Publication', 'tabZATCA Legacy Delivery Review'))
        columns = self._sql('SELECT column_name,data_type FROM information_schema.columns '
            'WHERE table_schema=DATABASE() AND table_name=%s', ('tabZATCA Legacy Publication',))
        found = {row['column_name']: row['data_type'] for row in columns}
        if any(found.get(field) != 'longtext' for field in ('header', 'xml_ciphertext')) or found.get('version') != 'int':
            raise DispatchStoreError('legacy_publication_storage')
        for table, field in (('tabZATCA Legacy Publication', 'delivery_review'),
                ('tabZATCA Legacy Delivery Review', 'source_name')):
            indexes = self._sql('SELECT index_name FROM information_schema.statistics '
                'WHERE table_schema=DATABASE() AND table_name=%s AND column_name=%s '
                'AND seq_in_index=1 AND sub_part IS NULL', (table, field))
            if not indexes: raise DispatchStoreError('legacy_publication_storage_index')

    def head(self, row, original):
        identifier, version = row['publication'], row['publication_version']
        if identifier is None and version in (None, 0): return None
        _identifier(identifier)
        if type(version) is not int or not 1 <= version <= MAX_VERSIONS:
            raise DispatchStoreError('legacy_publication_pointer')
        expected, first = None, None
        while identifier is not None:
            rows = self._sql('SELECT name,'+','.join('`'+field+'`' for field in INDEX)+
                ',SUBSTRING(header,1,32769) AS header FROM '+TABLE+' WHERE name=%s FOR UPDATE NOWAIT', (identifier,))
            if len(rows) != 1 or type(rows[0]['header']) is not str:
                raise DispatchStoreError('legacy_publication_missing')
            current = rows[0]; encoded = current['header'].encode()
            header = dict(decode_record_header(encoded)); validate_header(header)
            if (current['name'] != header['record_id'] or any(current[field] != header[field] for field in INDEX)
                    or header['version'] != version or expected is not None and sha(encoded) != expected
                    or header['delivery_review'] != original['record_id']
                    or header['delivery_header_sha256'] != sha(encode_record_header(dict(original)))
                    or any(header[field] != original[field] for field in
                        ('company', 'source_doctype', 'source_name', 'source_unit', 'invoice_uuid', 'icv', 'xml_sha256'))):
                raise DispatchStoreError('legacy_publication_binding')
            # The authenticated tip commits its predecessor header digest. Older
            # header links are checked without decrypting every old XML copy.
            if first is None:
                self.open(header)
                first = header
            identifier, expected = header['previous_record'], header['previous_header_sha256']
            version -= 1
        if version != 0: raise DispatchStoreError('legacy_publication_history')
        return first

    def open(self, header):
        rows = self._sql('SELECT SUBSTRING(xml_ciphertext,1,%s) AS body FROM '+TABLE+' WHERE name=%s '
            'FOR UPDATE NOWAIT', (MAX_CIPHERTEXT_CHARS+1, header['record_id']))
        if len(rows) != 1: raise DispatchStoreError('legacy_publication_missing')
        payload = self._cipher.open(header['record_id'], 'legacy-publication', validate_header(header), rows[0]['body'])
        reason, xml = decode_frames(MAGIC, BOUNDS, payload)
        if sha(reason) != header['reason_sha256'] or reason_bytes(reason.decode()) != reason or sha(xml) != header['xml_sha256']:
            raise DispatchStoreError('legacy_publication_payload')
        return xml

    def stage(self, loaded, *, source_sha256, financial_value_sha256, reason):
        original = dict(loaded.retained.header); current = self.head(loaded.row, original)
        text = reason_bytes(reason)
        if (current is not None and current['source_sha256'] == source_sha256
                and current['financial_value_sha256'] == financial_value_sha256 and current['reason_sha256'] == sha(text)):
            return current, True
        clock = self.owner.utc_now()
        header = dict(profile=PROFILE, source_profile=SOURCE_PROFILE, record_id=str(uuid4()),
            delivery_review=original['record_id'], delivery_header_sha256=sha(encode_record_header(original)),
            **{field: original[field] for field in ('company', 'source_doctype', 'source_name', 'source_unit', 'invoice_uuid', 'icv', 'xml_sha256')},
            source_sha256=source_sha256, financial_value_sha256=financial_value_sha256,
            version=1 if current is None else current['version']+1, previous_record=None if current is None else current['record_id'],
            previous_header_sha256='0'*64 if current is None else sha(validate_header(current)), reason_sha256=sha(text),
            reviewed_by=self.owner.actor, reviewed_at_utc=clock.strftime('%Y-%m-%dT%H:%M:%S.%f'))
        encoded = validate_header(header)
        xml = loaded.captured.artifact.xml_bytes
        values = {field: header[field] for field in INDEX}
        values.update(name=header['record_id'], header=encoded.decode(),
            xml_ciphertext=self._cipher.seal(header['record_id'], 'legacy-publication', encoded, encode_frames(MAGIC, BOUNDS, (text, xml))),
            owner=self.owner.actor, modified_by=self.owner.actor, creation=clock, modified=clock, docstatus=0)
        fields = tuple(values)
        self._sql('INSERT INTO '+TABLE+' ('+','.join('`'+field+'`' for field in fields)+') VALUES ('+
            ','.join('%s' for field in fields)+')', tuple(values[field] for field in fields))
        self._sql('UPDATE `tabZATCA Legacy Delivery Review` SET publication=%s,publication_version=%s '
            'WHERE name=%s AND publication <=> %s AND publication_version <=> %s',
            (header['record_id'], header['version'], original['record_id'], loaded.row['publication'], loaded.row['publication_version']))
        self._changed_once()
        if self.open(header) != xml: raise DispatchStoreError('legacy_publication_readback')
        return header, False
