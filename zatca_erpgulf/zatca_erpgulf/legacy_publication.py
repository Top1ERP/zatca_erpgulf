"""Reviewed historical Source publication through the ordinary XML/print/PDF path.

A reconciled Source profile is explicitly distinct from a generation-time
snapshot. Every read requires current Source/Company access and authenticated
review custody; acceptance is rederived from exact saved recovery receipts.
No invoice output, counter, File, key or authority request is written here.
"""

import hashlib

import frappe
from frappe import _

from .dispatch_record_codec import _identifier
from .dispatch_store import DispatchStoreError
from .issuing_attempt import _source_observation
from .issuance_candidate import _invoice_classification
from .issued_parties import extract_issued_parties
from .legacy_delivery_codec import TABLE as DELIVERY_TABLE
from .legacy_delivery_review import load_delivery_review
from .legacy_financial_review import compare_captured_in_transaction
from .legacy_publication_store import LegacyPublicationStore
from .legacy_recovery_store import LegacyRecoveryStore, MATCHED
from .legacy_source_retention import TABLE as REFERENCES, require_reference_storage
from .historical_financial_xml import compare_financial_xml
from .native_artifact import NativeInvoiceArtifact
from .native_registration import _saved
from .operation_messages import mute_operation_messages
from .publication_source import publication_source_sha256, render_source_sha256
from .qr_xml_contract import _clock, _payload
from .worker_transaction import owned_worker_transaction


REVIEW = 'The historical print review could not be confirmed. Review its captured XML, current invoice, financial comparison and saved responses. No invoice or counter was changed and nothing was sent.'
SAVED = 'The historical print source was reviewed and retained. Printing will recheck the saved source and response evidence. No invoice, XML or counter was changed and nothing was sent.'


def available(runtime):
    from .native_provider import _schema_available
    if not _schema_available(runtime): return False
    getter = getattr(runtime, 'get_meta', None)
    if not callable(getter): return False
    meta = getter('ZATCA Legacy Delivery Review')
    has_field = getattr(meta, 'has_field', None)
    return callable(has_field) and has_field('publication') is True


def _source_binding(source, original):
    if ((source.doctype, source.name, source.get('company'), source.get('docstatus'), source.get('custom_uuid'),
            str(source.get('custom_zatca_icv')), source.get('custom_zatca_issuing_unit')) !=
            (original['source_doctype'], original['source_name'], original['company'], 1, original['invoice_uuid'],
                original['icv'], original['source_unit'])):
        raise DispatchStoreError('legacy_publication_source_identity')


def _source_sha(source):
    value = publication_source_sha256((source.doctype, source.name), _source_observation(source))
    if type(value) is not str:
        raise DispatchStoreError('legacy_publication_native_source_profile_required')
    return value


def _managed(doctype, name, *, runtime, owner=None):
    """Current indexed classification before starting native storage services.

    Ordinary Phase1/unregistered sources must remain printable with no native
    namespace/key configuration. No protected body is read in this borrowed
    query, and no caller transaction is committed or rolled back.
    """
    from .native_provider import _permitted
    from .native_publication import _identity
    from .worker_transaction import current_database
    if owner is not None:
        owner.require_owner()
        if owner.runtime is not runtime:
            raise DispatchStoreError('legacy_publication_owner_binding')
    _identity(doctype, name)
    source = runtime.get_doc(doctype, name)
    if (source.doctype, source.name) != (doctype, name):
        raise DispatchStoreError('legacy_publication_source_identity')
    _permitted(runtime, source)
    marker = source.get('custom_zatca_issuing_unit')
    if type(marker) is str and marker.startswith('egs:'): return False
    # These fixed custody-index queries belong to the owner, not to the
    # business-read facade installed while canonical builders are running.
    database = current_database(runtime) if owner is None else owner.database
    for table in ('tabZATCA Legacy Source Reference', 'tabZATCA Legacy Delivery Review'):
        database.sql('SELECT name FROM `'+table+'` LIMIT 0', as_dict=True)
        index = database.sql('SELECT index_name FROM information_schema.statistics '
            'WHERE table_schema=DATABASE() AND table_name=%s AND column_name=%s '
            'AND seq_in_index=1 AND sub_part IS NULL', (table, 'source_name'), as_dict=True)
        if not index: raise DispatchStoreError('legacy_publication_storage_index')
        rows = database.sql('SELECT name FROM `'+table+'` WHERE source_name=%s AND source_doctype=%s '
            'LIMIT 1 LOCK IN SHARE MODE NOWAIT', (name, doctype), as_dict=True)
        if owner is not None: owner.require_owner()
        if rows: return True
    return False


def _view(original, xml, history):
    """Use current immutable receipt assessment, never an old source status."""
    _code, indicator = _invoice_classification(xml)
    latest = history['attempts'][-1] if history['attempts'] else None
    outcome = None if latest is None else latest['outcome']
    if (outcome in ('VALIDATION_REJECTED', 'UNCONFIRMED', 'DUPLICATE_REVIEW_REQUIRED')
            or history['matched'] and outcome not in MATCHED):
        raise DispatchStoreError('legacy_publication_response_review')
    accepted = bool(outcome in MATCHED and history['closed'])
    state = ('CLEARED' if accepted and outcome.startswith('CLEARANCE') else 'REPORTED' if accepted else
        'PREPARED' if latest is None else 'OUTCOME_UNKNOWN')
    if indicator.startswith('02'):
        kind, content = 'SIMPLIFIED_GENERATED_XML', xml
    elif indicator.startswith('01') and accepted:
        assessment = latest['assessment']
        if outcome.startswith('CLEARANCE') and assessment.returned_xml is not None:
            kind, content = 'STANDARD_CLEARED_XML', assessment.returned_xml
        elif outcome.startswith('REPORTING') and latest['request']['fallback_attempt'] is not None:
            kind, content = 'STANDARD_303_REPORTED_XML', xml
        else: raise DispatchStoreError('legacy_publication_standard_response_required')
    else: raise DispatchStoreError('legacy_publication_standard_response_required')
    parties = extract_issued_parties(xml)
    if content != xml and (_clock(content) != _clock(xml) or extract_issued_parties(content) != parties
            or compare_financial_xml(xml, content).status not in ('IDENTICAL', 'VALUE_EQUIVALENT')):
        raise DispatchStoreError('legacy_publication_returned_document_changed')
    qr, _length = _payload(content)
    return state, kind, accepted, content, qr, parties


def review_historical_publication(record_id, reason, *, runtime):
    """Explicit Source-WRITE review/review revision; never enable a boolean gate."""
    _identifier(record_id)
    with owned_worker_transaction(runtime) as owner:
        recovery = LegacyRecoveryStore(owner)
        loaded = load_delivery_review(record_id, runtime=runtime, owner=owner, store=recovery, require_source_write=True)
        original = dict(loaded.retained.header); source = loaded.captured.source
        _source_binding(source, original)
        _view(original, loaded.captured.artifact.xml_bytes, recovery.history(loaded, runtime=runtime))
        before = _source_sha(source)
        comparison = compare_captured_in_transaction(original['review_id'], source.doctype, source.name,
            original['file_id'], runtime=runtime, owner=owner)
        if comparison.status not in ('IDENTICAL', 'VALUE_EQUIVALENT'):
            raise DispatchStoreError('legacy_publication_financial_difference')
        current = _saved(runtime, source.doctype, source.name, owner.actor, write=True)
        _source_binding(current, original)
        if _source_sha(current) != before:
            raise DispatchStoreError('legacy_publication_source_changed')
        store = LegacyPublicationStore(owner)
        header, reused = store.stage(loaded, source_sha256=before,
            financial_value_sha256=comparison.retained_value_sha256, reason=reason)
        if not reused: owner.commit()
        return dict(record_id=record_id, publication_id=header['record_id'], version=header['version'],
            status='REVIEWED', reused=reused, accepted=False)


def _load(doctype, name, *, runtime, owner, require_current_source=True):
    source = _saved(runtime, doctype, name, owner.actor)
    _saved(runtime, 'Company', source.company, owner.actor)
    marker = source.get('custom_zatca_issuing_unit')
    if type(marker) is str and marker.startswith('egs:'): return None
    recovery = LegacyRecoveryStore(owner); store = LegacyPublicationStore(owner)
    rows = recovery._sql('SELECT name FROM '+DELIVERY_TABLE+' WHERE source_name=%s AND source_doctype=%s '
        'AND invoice_uuid=%s AND icv=%s LIMIT 2 FOR UPDATE NOWAIT',
        (name, doctype, source.get('custom_uuid'), str(source.get('custom_zatca_icv'))))
    if not rows:
        require_reference_storage(recovery._sql)
        known = recovery._sql('SELECT name FROM '+REFERENCES+' WHERE source_name=%s AND source_doctype=%s '
            'LIMIT 1 LOCK IN SHARE MODE NOWAIT', (name, doctype))
        if known: raise DispatchStoreError('legacy_publication_review_required')
        return None
    if len(rows) != 1: raise DispatchStoreError('legacy_publication_ambiguous')
    row = recovery.rows('name=%s', (rows[0]['name'],))[0]
    original = recovery.header(row)
    _source_binding(source, original)
    header = store.head(row, original)
    if header is None: raise DispatchStoreError('legacy_publication_review_required')
    if require_current_source and _source_sha(source) != header['source_sha256']:
        raise DispatchStoreError('legacy_publication_source_changed')
    xml = store.open(header)
    retained = recovery.open_retained(row, original, expected_xml=xml)
    return source, recovery, row, retained, header, xml


def read_historical_artifact(doctype, invoice_name, *, runtime):
    if not available(runtime) or not _managed(doctype, invoice_name, runtime=runtime): return None
    with owned_worker_transaction(runtime) as owner:
        return read_historical_artifact_in_transaction(doctype, invoice_name, runtime=runtime, owner=owner)


def read_historical_artifact_in_transaction(doctype, invoice_name, *, runtime, owner):
    """Use the same reviewed publication/receipt reader in an existing owner."""
    owner.require_owner()
    loaded = _load(doctype, invoice_name, runtime=runtime, owner=owner)
    if loaded is None: return None
    source, recovery, row, retained, header, xml = loaded
    original = dict(retained.header)
    history = recovery.source_history(row, retained, runtime=runtime)
    state, kind, accepted, content, qr, parties = _view(original, xml, history)
    return NativeInvoiceArtifact(header['record_id'], state, kind, accepted, content, qr,
        hashlib.sha256(content).hexdigest(), hashlib.sha256(qr.encode('ascii')).hexdigest(), *_clock(xml),
        source_sha256=header['source_sha256'], invoice_uuid=original['invoice_uuid'], icv=original['icv'],
        chain_id=original['review_id'], publication_sha256=header['source_sha256'],
        render_source_sha256=render_source_sha256((doctype, invoice_name), _source_observation(source)),
        issued_parties=parties, source_unit=original['source_unit'],
        source_modified=str(source.get('modified')) if source.get('modified') is not None else None)


def read_historical_original(doctype, invoice_name, *, runtime):
    if not available(runtime) or not _managed(doctype, invoice_name, runtime=runtime): return None
    with owned_worker_transaction(runtime) as owner:
        loaded = _load(doctype, invoice_name, runtime=runtime, owner=owner, require_current_source=False)
        return None if loaded is None else (loaded[4]['record_id'], loaded[5])


@frappe.whitelist(methods=['POST'])
def review_saved_historical_publication(record_id, reason):
    code = None
    try:
        with mute_operation_messages(frappe):
            result = review_historical_publication(record_id, reason, runtime=frappe)
    except Exception as error:
        code = error.code if isinstance(error, DispatchStoreError) else 'legacy_publication_review_unconfirmed'
    if code is not None:
        try: frappe.log_error(title='ZATCA historical publication review', message=code)
        except Exception: pass
        from .native_publication import NativePublicationError
        raise NativePublicationError(code, _(REVIEW))
    return dict(result, message=_(SAVED))
