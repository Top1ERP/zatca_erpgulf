"""Append-only linkage from a rejected captured original to native custody.

The legacy original is never imported as a native issuance or relabelled accepted.
Only the owned preparation service writes this link in the same commit as the
first native correction and source-output handoff. Historical readers require
current saved permissions before opening the link or either original.
"""

from uuid import uuid4

from .chain_registration import reason_bytes
from .delivery_disposition import inspect_delivery_family
from .dispatch_record_codec import _identifier, decode_record_header, encode_record_header
from .dispatch_store import DispatchStore, DispatchStoreError, _counter, _fingerprint
from .legacy_delivery_codec import sha
from .legacy_history_capture_codec import _name
from .legacy_recovery_codec import stamp
from .native_identity_inventory import require_range_engines, require_range_isolation
from .native_registration import _saved


DOCTYPE = 'ZATCA Legacy Correction'
TABLE = '`tab'+DOCTYPE+'`'
DOMAIN = 'legacy-correction-link'
PROFILE = 'LEGACY_TO_NATIVE_CORRECTION_V1'
INDEX_FIELDS = ('record_id', 'delivery_review', 'source_key', 'unit_id', 'legacy_chain', 'native_chain',
    'native_issuance', 'source_doctype', 'source_name', 'company', 'legacy_source_unit', 'legacy_invoice_uuid', 'legacy_icv')
FIELDS = {*INDEX_FIELDS, 'profile', 'legacy_header_sha256', 'rejected_attempt', 'rejected_fence',
    'rejected_receipt_sha256', 'native_header_sha256', 'created_by', 'created_at_utc', 'reason_sha256'}


def source_key(unit_id, doctype, name):
    _identifier(unit_id); _name(name)
    if doctype not in ('Sales Invoice', 'POS Invoice'):
        raise DispatchStoreError('legacy_correction_source_type')
    return sha(b'zatca-legacy-correction-source/v1\0'+unit_id.encode()+b'\0'+doctype.encode()+b'\0'+name.encode())


def validate_header(header):
    if type(header) is not dict or set(header) != FIELDS:
        raise DispatchStoreError('legacy_correction_fields')
    for field in ('record_id', 'delivery_review', 'unit_id', 'legacy_chain', 'native_chain',
            'native_issuance', 'legacy_invoice_uuid', 'rejected_attempt', 'rejected_fence'):
        _identifier(header[field])
    for field in ('source_key', 'legacy_header_sha256', 'rejected_receipt_sha256', 'native_header_sha256', 'reason_sha256'):
        _fingerprint(header[field])
    for field in ('source_name', 'company', 'legacy_source_unit', 'created_by'):
        _name(header[field])
    _counter(header['legacy_icv']); stamp(header['created_at_utc'])
    if (header['profile'] != PROFILE or header['created_by'] == 'Guest'
            or header['native_chain'] != header['legacy_chain']
            or header['native_issuance'] in (header['record_id'], header['delivery_review'])
            or header['legacy_source_unit'].startswith('egs:')
            or header['source_key'] != source_key(header['unit_id'], header['source_doctype'], header['source_name'])):
        raise DispatchStoreError('legacy_correction_binding')
    return encode_record_header(header)


class LegacyCorrectionStore(DispatchStore):
    def __init__(self, owner):
        super().__init__(owner.database, storage_namespace=owner.storage_namespace,
            cipher=owner.cipher, owner_check=owner.owner_current)
        self.owner = owner
        self._sql('SELECT name FROM '+TABLE+' LIMIT 0')
        require_range_isolation(owner); require_range_engines(owner, ('tab'+DOCTYPE,))
        columns = self._sql('SELECT COLUMN_NAME AS field,DATA_TYPE AS kind,CHARACTER_MAXIMUM_LENGTH AS capacity '
            'FROM information_schema.columns WHERE table_schema=DATABASE() AND table_name=%s', ('tab'+DOCTYPE,))
        found = {row['field']:row for row in columns}
        if any(found.get(field, {}).get('kind') != 'longtext' for field in ('header', 'reason_ciphertext')):
            raise DispatchStoreError('legacy_correction_storage_columns')
        for field in INDEX_FIELDS:
            column = found.get(field, {})
            if (column.get('kind') not in ('char', 'varchar') or type(column.get('capacity')) is not int
                    or column['capacity'] < 140):
                raise DispatchStoreError('legacy_correction_storage_columns')
        indexes = self._sql('SELECT INDEX_NAME AS index_name,NON_UNIQUE AS non_unique,SEQ_IN_INDEX AS position,'
            'COLUMN_NAME AS field,SUB_PART AS prefix FROM information_schema.statistics '
            'WHERE table_schema=DATABASE() AND table_name=%s', ('tab'+DOCTYPE,))
        for field in ('record_id', 'delivery_review', 'source_key', 'native_issuance'):
            if not any(row['field'] == field and row['non_unique'] == 0 and row['position'] == 1 and row['prefix'] is None
                    and sum(other['index_name'] == row['index_name'] for other in indexes) == 1 for row in indexes):
                raise DispatchStoreError('legacy_correction_storage_index')

    def rows(self, where, values):
        if where not in ('delivery_review=%s', 'source_doctype=%s AND source_name=%s AND legacy_source_unit=%s AND company=%s'):
            raise DispatchStoreError('legacy_correction_lookup')
        return self._sql('SELECT name,'+','.join('`'+f+'`' for f in INDEX_FIELDS)+
            ',SUBSTRING(header,1,32769) AS header,SUBSTRING(reason_ciphertext,1,8193) AS reason_ciphertext '
            'FROM '+TABLE+' WHERE '+where+' LIMIT 2 FOR UPDATE NOWAIT', values)

    def opened(self, row, *, runtime):
        _saved(runtime, DOCTYPE, row['name'], self.owner.actor)
        if type(row['header']) is not str or not 0 < len(row['header']) <= 32768:
            raise DispatchStoreError('legacy_correction_header_size')
        header = dict(decode_record_header(row['header'].encode())); encoded = validate_header(header)
        if row['name'] != header['record_id'] or any(row[field] != header[field] for field in INDEX_FIELDS):
            raise DispatchStoreError('legacy_correction_index_binding')
        text = self._cipher.open(header['record_id'], DOMAIN, encoded, row['reason_ciphertext'])
        if sha(text) != header['reason_sha256'] or reason_bytes(text.decode()) != text:
            raise DispatchStoreError('legacy_correction_reason')
        return header

    def native_family(self, header, *, runtime):
        """Current saved source and exact first/version lineage, even when retired."""
        source = _saved(runtime, header['source_doctype'], header['source_name'], self.owner.actor)
        _saved(runtime, 'Company', header['company'], self.owner.actor)
        if source.company != header['company'] or source.get('docstatus') not in (1, 2):
            raise DispatchStoreError('legacy_correction_source_binding')
        chain = self.lock_chain_reference(header['native_chain'])
        families = inspect_delivery_family(self, chain, doctype=source.doctype, name=source.name, company=source.company)
        first, _body = self.open_issuance(header['native_issuance'])
        latest = self.latest_issuance(chain['record_id'], source.doctype, source.name)
        if (header['native_issuance'] not in families or latest is None or latest['record_id'] not in families
                or sha(encode_record_header(dict(first))) != header['native_header_sha256']
                or first['source_version'] != 1 or first['replaces_issuance'] is not None
                or first['invoice_uuid'] == header['legacy_invoice_uuid']
                or int(first['icv']) <= int(header['legacy_icv'])):
            raise DispatchStoreError('legacy_correction_native_binding')
        current, _body = self.open_issuance(latest['record_id'])
        if (source.get('custom_zatca_issuing_unit') != 'egs:'+chain['record_id']
                or source.get('custom_uuid') != current['invoice_uuid']
                or str(source.get('custom_zatca_icv')) != current['icv']):
            raise DispatchStoreError('legacy_correction_current_outputs')
        return source, first, latest, families[header['native_issuance']]

    def insert_link(self, loaded, rejected, native, reason, *, chain, unit_id):
        original = loaded.retained.header; text = reason_bytes(reason); now = self.owner.utc_now()
        header = dict(profile=PROFILE, record_id=str(uuid4()), delivery_review=original['record_id'],
            source_key=source_key(unit_id, original['source_doctype'], original['source_name']), unit_id=unit_id,
            legacy_chain=chain['record_id'], native_chain=native['chain'], native_issuance=native['record_id'],
            source_doctype=original['source_doctype'], source_name=original['source_name'], company=original['company'],
            legacy_source_unit=original['source_unit'], legacy_invoice_uuid=original['invoice_uuid'], legacy_icv=original['icv'],
            legacy_header_sha256=sha(encode_record_header(dict(original))), rejected_attempt=rejected['request']['record_id'],
            rejected_fence=rejected['request']['fence_token'], rejected_receipt_sha256=sha(encode_record_header(rejected['receipt'])),
            native_header_sha256=sha(encode_record_header(native)), created_by=self.owner.actor,
            created_at_utc=now.strftime('%Y-%m-%dT%H:%M:%S.%f'), reason_sha256=sha(text))
        encoded = validate_header(header)
        values = {field:header[field] for field in INDEX_FIELDS}
        values.update(name=header['record_id'], header=encoded.decode(),
            reason_ciphertext=self._cipher.seal(header['record_id'], DOMAIN, encoded, text),
            owner=self.owner.actor, modified_by=self.owner.actor, creation=now, modified=now, docstatus=0)
        fields = tuple(values)
        self._sql('INSERT INTO '+TABLE+' ('+','.join('`'+f+'`' for f in fields)+') VALUES ('+
            ','.join('%s' for _ in fields)+')', tuple(values[f] for f in fields))
        return header


def resolve_legacy_source(document, *, company, legacy_unit, runtime, owner):
    """Return original identity separately; never impersonate a saved ERP source.

    Ordinary historical sources keep their existing direct identity contract.
    A source now pointing to native custody needs the exact sealed correction
    bridge and complete native version family. No status or current key is used.
    The caller must enforce current saved-source READ before this private read.
    """
    if document.get('company') != company or document.get('docstatus') not in (1, 2):
        raise DispatchStoreError('legacy_correction_source_binding')
    if document.get('custom_zatca_issuing_unit') == legacy_unit:
        return _identifier(document.get('custom_uuid')), str(_counter(str(document.get('custom_zatca_icv'))))
    store = LegacyCorrectionStore(owner)
    rows = store.rows('source_doctype=%s AND source_name=%s AND legacy_source_unit=%s AND company=%s',
        (document.doctype, document.name, legacy_unit, company))
    if len(rows) != 1:
        raise DispatchStoreError('legacy_correction_source_link_required')
    header = store.opened(rows[0], runtime=runtime)
    if any(header[field] != value for field, value in dict(source_doctype=document.doctype,
            source_name=document.name, legacy_source_unit=legacy_unit, company=company).items()):
        raise DispatchStoreError('legacy_correction_lookup_binding')
    store.native_family(header, runtime=runtime)
    return header['legacy_invoice_uuid'], header['legacy_icv']
