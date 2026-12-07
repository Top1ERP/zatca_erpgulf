"""Atomic local preparation/read of a captured legacy recovery request.

No sender invocation, acceptance writer, allocator, signing material or projection.
This is the durable original for a later explicit recovery protocol, not an old
HTTP request/receipt archive or permission to contact the authority.
"""

import base64
from dataclasses import dataclass
import json
import re
from types import MappingProxyType
from uuid import uuid4

import frappe
from frappe import _

from .api_routing import resolve_api_route
from .certificate_evidence import inspect_embedded_certificate_declarations
from .chain_registration import reason_bytes
from .dispatch_record_codec import _identifier, decode_record_header
from .dispatch_store import DispatchStore, DispatchStoreError, MAX_CIPHERTEXT_CHARS
from .legacy_archive import load_captured_source, _identity
from .legacy_delivery_codec import (
    PROFILE, DOMAIN, DOCTYPE, TABLE, INDEX_FIELDS, sha, delivery_key, invoice_key,
    validate_header, pack_request, open_request, captured_endpoint,
)
from .legacy_unit_store import validate_legacy_unit_header, BODY as UNIT_BODY
from .local_integrity_evidence import inspect_local_integrity, PREHASHED, REHASHED
from .native_identity_inventory import require_range_engines, require_range_isolation
from .native_registration import _saved
from .operation_messages import mute_operation_messages
from .worker_transaction import owned_worker_transaction


REVIEW = 'The local legacy delivery review could not be confirmed. Review the saved source, captured evidence, permissions and existing review before continuing. Nothing was sent or changed on the invoice.'
SAVED = 'A local legacy delivery review was saved. Its captured XML, UUID and ICV were preserved. The previous submission outcome remains unconfirmed. No request was sent.'


class LegacyDeliveryReviewError(RuntimeError):
    http_status_code = 417

    def __init__(self, code, message=REVIEW, *, commit_uncertain=False):
        self.code, self.commit_uncertain = code, commit_uncertain
        super().__init__(message)


@dataclass(frozen=True, repr=False)
class RetainedLegacyDeliveryReview:
    header: object
    request_bytes: bytes

    def __reduce_ex__(self, protocol):
        raise TypeError('legacy_delivery_review_not_serializable')


class LegacyDeliveryReviewStore(DispatchStore):
    """Fixed service table with authenticated immutable header/body/indexes."""

    def __init__(self, owner):
        super().__init__(owner.database, storage_namespace=owner.storage_namespace,
            cipher=owner.cipher, owner_check=owner.owner_current)
        self._sql('SELECT name FROM '+TABLE+' LIMIT 0')
        require_range_isolation(owner)
        require_range_engines(owner, ('tab'+DOCTYPE, 'tabZATCA EGS Unit', 'tabZATCA Issuing Chain',
            'tabCompany', 'tabZATCA Multiple Setting', 'tabFile', 'tabSales Invoice', 'tabPOS Invoice'))
        columns = self._sql('SELECT COLUMN_NAME AS field,DATA_TYPE AS kind,CHARACTER_MAXIMUM_LENGTH AS capacity '
            'FROM information_schema.columns WHERE table_schema=DATABASE() AND table_name=%s', ('tab'+DOCTYPE,))
        found = {row['field']: row for row in columns}
        for field in ('header', 'request_ciphertext'):
            if found.get(field, {}).get('kind') != 'longtext':
                raise DispatchStoreError('legacy_delivery_storage_columns')
        for field in INDEX_FIELDS:
            column = found.get(field, {})
            if (column.get('kind') not in ('char', 'varchar') or type(column.get('capacity')) is not int
                    or column['capacity'] < (64 if field.endswith('_sha256') or field.endswith('_key') else
                        36 if field in ('record_id', 'unit_id', 'review_id', 'page_id', 'invoice_uuid') else 140)):
                raise DispatchStoreError('legacy_delivery_storage_columns')
        indexes = self._sql('SELECT INDEX_NAME AS index_name,NON_UNIQUE AS non_unique,SEQ_IN_INDEX AS position,'
            'COLUMN_NAME AS column_name,SUB_PART AS prefix FROM information_schema.statistics '
            'WHERE table_schema=DATABASE() AND table_name=%s', ('tab'+DOCTYPE,))
        for field in ('record_id', 'delivery_key', 'invoice_key'):
            if not any(row['column_name'] == field and row['non_unique'] == 0 and row['position'] == 1
                    and row['prefix'] is None and sum(other['index_name'] == row['index_name'] for other in indexes) == 1
                    for row in indexes):
                raise DispatchStoreError('legacy_delivery_storage_index')

    def rows(self, where, values):
        if where not in ('name=%s', 'delivery_key=%s OR invoice_key=%s'):
            raise DispatchStoreError('legacy_delivery_lookup')
        return self._sql('SELECT name,'+','.join('`'+f+'`' for f in INDEX_FIELDS)+
            ',last_attempt,active_attempt,state_version,publication,publication_version,'
            'SUBSTRING(header,1,32769) AS header,SUBSTRING(request_ciphertext,1,%s) AS ciphertext '
            'FROM '+TABLE+' WHERE '+where+' LIMIT 2 FOR UPDATE NOWAIT', (MAX_CIPHERTEXT_CHARS+1, *values))

    def header(self, row):
        if type(row['header']) is not str or not 0 < len(row['header']) <= 32768:
            raise DispatchStoreError('legacy_delivery_header_size')
        header = dict(decode_record_header(row['header'].encode()))
        validate_header(header)
        if row['name'] != header['record_id'] or any(row[field] != header[field] for field in INDEX_FIELDS):
            raise DispatchStoreError('legacy_delivery_index_binding')
        return header

    def open(self, row, header, captured):
        return self.open_retained(row, header, expected_xml=captured.artifact.xml_bytes)

    def open_retained(self, row, header, *, expected_xml):
        """Authenticate against an already authorized exact retained XML copy.

        Publication readers own separate Source-authorized custody; they do not
        construct an archive/Source proxy to bypass the diagnostic group's ACL.
        This internal method supplies no permissions or authority acceptance.
        """
        payload = self._cipher.open(header['record_id'], DOMAIN, validate_header(header), row['ciphertext'])
        request, xml = open_request(header, payload)
        if type(expected_xml) is not bytes or xml != expected_xml:
            raise DispatchStoreError('legacy_delivery_capture_changed')
        return RetainedLegacyDeliveryReview(MappingProxyType(header), request)

    def insert(self, header, request, reason, *, owner):
        encoded = validate_header(header)
        payload = pack_request(request, reason)
        open_request(header, payload)
        clock = owner.utc_now()
        values = {field: header[field] for field in INDEX_FIELDS}
        values.update(name=header['record_id'], last_attempt=None, active_attempt=None, state_version=0, header=encoded.decode(),
            request_ciphertext=self._cipher.seal(header['record_id'], DOMAIN, encoded, payload),
            owner=owner.actor, modified_by=owner.actor, creation=clock, modified=clock, docstatus=0)
        fields = tuple(values)
        self._sql('INSERT INTO '+TABLE+' ('+','.join('`'+f+'`' for f in fields)+') VALUES ('+
            ','.join('%s' for _ in fields)+')', tuple(values[f] for f in fields))


def _binding(captured, *, runtime):
    """Authenticate the saved legacy Unit without opening current credentials."""
    owner, review, source, artifact = captured.owner, captured.review, captured.source, captured.artifact
    rows = captured.repository._sql('SELECT name,record_id,owner_key,owner_doctype,owner_name,environment,'
        'identity_key,initial_chain,initial_epoch_key,SUBSTRING(identity_header,1,8193) AS header,'
        'SUBSTRING(identity_ciphertext,1,513) AS ciphertext FROM `tabZATCA EGS Unit` WHERE owner_key=%s '
        'LIMIT 2 LOCK IN SHARE MODE NOWAIT', (review['owner_key'],))
    if len(rows) != 1:
        raise DispatchStoreError('legacy_delivery_unit_required')
    row = rows[0]
    _saved(runtime, 'ZATCA EGS Unit', _identifier(row['record_id']), owner.actor)
    _saved(runtime, review['owner_doctype'], review['owner_name'], owner.actor)
    if type(row['header']) is not str or not 0 < len(row['header']) <= 8192:
        raise DispatchStoreError('legacy_delivery_unit_header')
    encoded = row['header'].encode(); unit = dict(decode_record_header(encoded))
    validate_legacy_unit_header(unit)
    if (row['name'] != unit['record_id'] or any(row[field] != unit[field] for field in
            ('record_id', 'owner_key', 'owner_doctype', 'owner_name', 'environment', 'identity_key', 'initial_chain', 'initial_epoch_key'))
            or any(unit[field] != review[field] for field in ('owner_key', 'owner_doctype', 'owner_name',
                'company', 'environment', 'seller_tax_id'))
            or unit['legacy_source_unit'] != review['source_unit'] or unit['legacy_counter'] != review['legacy_counter']
            or int(unit['observed_icv']) > int(review['icv'])
            or unit['observed_icv'] == review['icv'] and unit['observed_pih'] != review['invoice_hash']
            or owner.cipher.open(unit['record_id'], 'egs-legacy-unit', encoded, row['ciphertext']) != UNIT_BODY):
        raise DispatchStoreError('legacy_delivery_unit_binding')
    certificate, declared = inspect_embedded_certificate_declarations(artifact.xml_bytes)
    integrity = inspect_local_integrity(artifact.xml_bytes)
    if (certificate.der_sha256 != review['certificate_sha256']
            or certificate.public_key_sha256 != review['public_key_sha256']
            or certificate.der_sha256 != unit['initial_certificate_sha256']
            or certificate.public_key_sha256 != unit['initial_public_key_sha256']
            or unit['identity_key'] not in declared or not integrity.invoice_digest_matches
            or integrity.signature_profile not in (PREHASHED, REHASHED)):
        raise DispatchStoreError('legacy_delivery_integrity_review')
    from .artifact_evidence import inspect_invoice_artifact
    observed = inspect_invoice_artifact(artifact.xml_bytes)
    endpoint = captured_endpoint(artifact.xml_bytes)
    page = captured.capture.row('name', artifact.page_id)
    return dict(unit_id=unit['record_id'], unit_header_sha256=sha(encoded), review_id=artifact.review_id,
        page_id=artifact.page_id, capture_page_sha256=sha(page[1]), file_id=None,
        review_evidence_sha256=captured.chain['registration_evidence_sha256'],
        owner_key=review['owner_key'], owner_doctype=review['owner_doctype'], owner_name=review['owner_name'],
        company=review['company'], environment=review['environment'], seller_tax_id=review['seller_tax_id'],
        source_doctype=source.doctype, source_name=source.name, source_unit=review['source_unit'],
        source_docstatus=source.docstatus, invoice_uuid=observed.uuid, icv=str(observed.icv),
        invoice_hash=observed.invoice_digest, previous_hash=observed.previous_hash,
        certificate_sha256=certificate.der_sha256, public_key_sha256=certificate.public_key_sha256,
        xml_sha256=artifact.sha256, endpoint=endpoint, base_url_sha256=review['base_url_sha256'],
        integrity_profile=integrity.profile, signature_profile=integrity.signature_profile,
        delivery_key=delivery_key(unit['record_id'], observed.uuid, str(observed.icv)),
        invoice_key=invoice_key(review['environment'], observed.uuid))


def _require_manager(runtime, owner):
    if 'System Manager' not in runtime.get_roles(owner.actor):
        raise DispatchStoreError('legacy_delivery_manager_required')


def _result(header, *, reused, translate):
    return dict(record_id=header['record_id'], review_id=header['review_id'], source_doctype=header['source_doctype'],
        source_name=header['source_name'], file_id=header['file_id'], reused=reused,
        outcome='UNCONFIRMED', message=translate(SAVED))


def prepare_delivery_review(review_id, doctype, invoice_name, file_id, reason, *, runtime, translate=str):
    """Freeze one new recovery envelope; previous HTTP outcome stays unknown."""
    _identity(review_id, doctype, invoice_name, file_id)
    text = reason_bytes(reason)
    with owned_worker_transaction(runtime) as owner:
        _require_manager(runtime, owner)
        store = LegacyDeliveryReviewStore(owner)
        captured = load_captured_source(review_id, doctype, invoice_name, file_id,
            runtime=runtime, owner=owner, require_source_write=True)
        binding = _binding(captured, runtime=runtime); binding['file_id'] = file_id
        company = _saved(runtime, 'Company', binding['company'], owner.actor)
        settings = company.as_dict() if hasattr(company, 'as_dict') else vars(company)
        route = resolve_api_route(settings, binding['endpoint'], environment=binding['environment'])
        if sha(route.url.removesuffix('/'+route.endpoint).encode()) != binding['base_url_sha256']:
            raise DispatchStoreError('legacy_delivery_route_changed')
        existing = store.rows('delivery_key=%s OR invoice_key=%s', (binding['delivery_key'], binding['invoice_key']))
        if existing:
            if len(existing) != 1:
                raise DispatchStoreError('legacy_delivery_duplicate_identity')
            _saved(runtime, DOCTYPE, existing[0]['name'], owner.actor)
            header = store.header(existing[0])
            if any(header[field] != value for field, value in binding.items()) or header['reason_sha256'] != sha(text):
                raise DispatchStoreError('legacy_delivery_existing_changed')
            store.open(existing[0], header, captured)
            return _result(header, reused=True, translate=translate)
        request = json.dumps(dict(invoiceHash=binding['invoice_hash'], uuid=binding['invoice_uuid'],
            invoice=base64.b64encode(captured.artifact.xml_bytes).decode()), sort_keys=True, separators=(',', ':')).encode()
        header = dict(binding, record_id=str(uuid4()), profile=PROFILE, initial_outcome='UNCONFIRMED',
            artifact_sha256=sha(request), created_by=owner.actor,
            created_at_utc=owner.utc_now().strftime('%Y-%m-%dT%H:%M:%S.%f'), reason_sha256=sha(text))
        store.insert(header, request, reason, owner=owner)
        saved = store.rows('name=%s', (header['record_id'],))
        if (len(saved) != 1 or store.header(saved[0]) != header
                or store.open(saved[0], header, captured).request_bytes != request):
            raise DispatchStoreError('legacy_delivery_readback')
        owner.commit()
        return _result(header, reused=False, translate=translate)


@dataclass(frozen=True, repr=False)
class LoadedDeliveryReview:
    store: object
    row: object
    captured: object
    retained: RetainedLegacyDeliveryReview

    def __reduce_ex__(self, protocol):
        raise TypeError('loaded_delivery_review_not_serializable')


def load_delivery_review(record_id, *, runtime, owner, require_source_write=False, store=None):
    """Authorize and open immutable custody inside the caller's owned scope."""
    _identifier(record_id); owner.require_owner(); _require_manager(runtime, owner)
    _saved(runtime, DOCTYPE, record_id, owner.actor)
    store = LegacyDeliveryReviewStore(owner) if store is None else store
    rows = store.rows('name=%s', (record_id,))
    if len(rows) != 1:
        raise DispatchStoreError('legacy_delivery_record_missing')
    header = store.header(rows[0])
    captured = load_captured_source(header['review_id'], header['source_doctype'], header['source_name'],
        header['file_id'], runtime=runtime, owner=owner, require_source_write=require_source_write)
    binding = _binding(captured, runtime=runtime); binding['file_id'] = header['file_id']
    if any(header[field] != value for field, value in binding.items() if field != 'source_docstatus'):
        raise DispatchStoreError('legacy_delivery_capture_changed')
    return LoadedDeliveryReview(store, rows[0], captured, store.open(rows[0], header, captured))


def read_delivery_review(record_id, *, runtime):
    """Authorize saved capture and Unit before decrypting request/reason custody."""
    _identifier(record_id)
    with owned_worker_transaction(runtime) as owner:
        return load_delivery_review(record_id, runtime=runtime, owner=owner).retained


@frappe.whitelist(methods=['POST'])
def prepare_saved_delivery_review(review_id, doctype, invoice_name, file_id, reason):
    """One translated local result; never accept XML, route, state or approval."""
    code = None; uncertain = False
    try:
        with mute_operation_messages(frappe):
            result = prepare_delivery_review(review_id, doctype, invoice_name, file_id, reason, runtime=frappe, translate=_)
    except Exception as error:
        value = getattr(error, 'code', None)
        code = value if type(value) is str and re.fullmatch(r'[a-z][a-z0-9_]{0,100}', value) else 'legacy_delivery_review_unconfirmed'
        uncertain = getattr(error, 'commit_uncertain', False) is True
    if code is not None:
        try: frappe.log_error(title='ZATCA local legacy delivery review', message=code)
        except Exception: pass
        raise LegacyDeliveryReviewError(code, _(REVIEW), commit_uncertain=uncertain)
    return result
