"""Durable, local-only consumption of independently reviewed legacy acceptance.

Use the existing outbox and worker, but keep this origin separate from a native
issuance and an explicit legacy HTTP recovery command. Registration only reads;
the worker can project the two bookkeeping outputs from retained receipts. A
stopped worker can finish those outputs and its resolution in one transaction.
Current credential selection never identifies an already issued historical XML.
"""

from .collection_intent import CollectionIntent
from .dispatch_store import DispatchStoreError
from .legacy_projection import (
    inspect_loaded_acceptance, stage_loaded_acceptance,
    maybe_reuse_reviewed_legacy,
)
from .legacy_publication import _load
from .native_registration import _saved
from .submission_intent import (
    TABLE, LEGACY_CACHE_KINDS, SubmissionIntentError, fiscal_sha, open_intent,
)
from .zatca_runtime import is_zatca_invoice_enabled, resolve_zatca_phase, PHASE_2_VALUE


ACCEPTANCE_HOLDS = frozenset((
    'legacy_publication_review_required', 'legacy_projection_acceptance_required',
    'legacy_publication_response_review', 'legacy_publication_standard_response_required',
))


def bound_acceptance(owner, header, *, runtime):
    """Reopen the exact reviewed publication, Source profile and real receipt."""
    if header.get('request_kind') not in LEGACY_CACHE_KINDS:
        raise SubmissionIntentError('legacy_cache_origin')
    loaded = _load(header['source_doctype'], header['source_name'], runtime=runtime, owner=owner)
    if loaded is None:
        raise SubmissionIntentError('legacy_cache_publication_required')
    evidence = inspect_loaded_acceptance(owner, loaded, runtime=runtime)
    if ((evidence.source.doctype, evidence.source.name, evidence.source.company)
            != (header['source_doctype'], header['source_name'], header['company'])
            or fiscal_sha(evidence.source) != header['source_sha256']
            or evidence.original['review_id'] != header['chain']
            or evidence.original['record_id'] != header['legacy_delivery_review_id']
            or evidence.publication['record_id'] != header['legacy_publication_id']):
        raise SubmissionIntentError('legacy_cache_review_changed')
    return loaded, evidence


class LegacyCachedIntent(CollectionIntent):
    """Borrow the business transaction; never project acceptance before commit."""
    OPERATIONS = ('manual', 'scheduled')
    REPLACE_REVIEW_OPERATIONS = ()

    def __init__(self, runtime, doctype, name, *, intent):
        self.review = self.publication = None
        self.accepted = self.policy_skipped = False
        super().__init__(runtime, doctype, name, intent=intent)

    def snapshot(self):
        self.require_owner()
        r = self.runtime
        source = _saved(r, *self.source, self.actor, write=True)
        company = _saved(r, 'Company', source.company, self.actor)
        if (source.doctype, source.name) != self.source or source.docstatus != 1:
            raise SubmissionIntentError('legacy_cache_saved_source')
        if not is_zatca_invoice_enabled(company) or resolve_zatca_phase(company) != PHASE_2_VALUE:
            if self.publication is not None:
                raise SubmissionIntentError('legacy_cache_policy_changed')
            self.policy_skipped = True
            return source, company, None, None, None
        digest = fiscal_sha(source)
        try:
            loaded = _load(*self.source, runtime=r, owner=self)
            if loaded is None:
                raise SubmissionIntentError('legacy_cache_publication_required')
            evidence = inspect_loaded_acceptance(self, loaded, runtime=r)
        except DispatchStoreError as error:
            if error.code not in ACCEPTANCE_HOLDS or self.publication is not None:
                raise
            return source, company, None, digest, None
        review, publication = evidence.original['record_id'], evidence.publication['record_id']
        if self.publication is not None and (self.review, self.publication) != (review, publication):
            raise SubmissionIntentError('legacy_cache_review_changed')
        self.review, self.publication = review, publication
        self.accepted = True
        chain = evidence.original['review_id']
        expected = dict(source_doctype=source.doctype, source_name=source.name, company=company.name,
            actor=self.actor, chain=chain, intent=self.intent, source_sha256=digest, expected_issuance_id=None,
            request_kind=self.kind(), legacy_delivery_review_id=review, legacy_publication_id=publication)
        # A new publication must not silently replace an older open approval.
        # Source row locks serialize this census with all fixed parent writers.
        indices = self.sql('SELECT index_name FROM information_schema.statistics WHERE table_schema=DATABASE() '
            'AND table_name=%s AND column_name=%s AND seq_in_index=1 AND sub_part IS NULL LIMIT 1',
            ('tabZATCA Submission Intent', 'source_name'))
        if not indices:
            raise SubmissionIntentError('legacy_cache_source_index_required')
        rows = self.sql('SELECT name,state FROM '+TABLE+' WHERE source_name=%s AND source_doctype=%s '
            'AND state NOT IN (%s,%s) LIMIT 2 FOR UPDATE NOWAIT', (self.source[1], self.source[0], 'COMPLETE', 'RETIRED'))
        if len(rows) > 1:
            raise SubmissionIntentError('legacy_cache_open_work')
        for row in rows:
            _row, header = open_intent(self, row['name'], lock=True, allow_staged=True)
            if row['state'] in ('STAGED', 'READY', 'WAITING') and all(header.get(k) == v for k,v in expected.items()):
                continue
            raise SubmissionIntentError('legacy_cache_open_work')
        return evidence.source, company, chain, digest, None

    def kind(self):
        return next(kind for kind, operation in LEGACY_CACHE_KINDS.items() if operation == self.intent)

    def safe_latest(self):
        return self.accepted

    def header_fields(self):
        # The publication ID is authenticated header data; it needs no new
        # column/index. The existing physical legacy review index stays bound.
        return dict(super().header_fields(), request_kind=self.kind(),
            legacy_delivery_review_id=self.review, legacy_publication_id=self.publication)

    def result(self):
        if self.policy_skipped:
            return dict(status='SKIPPED', accepted=False, reason='company_policy_changed')
        return super().result()


def run_cached_command(header, *, runtime, translate):
    """The fixed worker never selects a signer or a transport for this kind."""
    if header.get('request_kind') not in LEGACY_CACHE_KINDS:
        raise SubmissionIntentError('legacy_cache_origin')
    result = maybe_reuse_reviewed_legacy(header['source_doctype'], header['source_name'],
        runtime=runtime, translate=translate)
    if result is None:
        raise SubmissionIntentError('legacy_cache_publication_required')
    return result


def reconcile_cached_result(owner, row, header, *, runtime):
    """Local-only completion; current keys, phase and rollout are irrelevant."""
    from .legacy_recovery_command import open_command_resolution, complete_legacy_resolution
    repeated = row['state'] == 'COMPLETE'
    previous = open_command_resolution(owner, row, header) if repeated else None
    loaded, saved = bound_acceptance(owner, header, runtime=runtime)
    evidence = dict(delivery_review=header['legacy_delivery_review_id'], attempt_id=saved.attempt_id,
        outcome=saved.outcome, original_xml_sha256=saved.original['xml_sha256'], accepted=True)
    if repeated:
        if (any(previous[key] != value for key,value in evidence.items())
                or saved.source.get('custom_zatca_status') != saved.status
                or saved.source.get('custom_zatca_full_response') != saved.response_text):
            raise SubmissionIntentError('legacy_cache_resolution_evidence_changed')
        result = dict(status='COMPLETE', intent_id=header['record_id'], reused=True, **evidence)
    else:
        # Stage only: a capsule/CAS/readback failure rolls back BOTH the Source
        # outputs and this request. No intermediate bookkeeping commit escapes.
        staged = stage_loaded_acceptance(owner, loaded, runtime=runtime)
        if (staged['attempt_id'], staged['outcome']) != (saved.attempt_id, saved.outcome):
            raise SubmissionIntentError('legacy_cache_acceptance_changed')
        result = complete_legacy_resolution(owner, row, header, evidence, runtime=runtime)
    return dict(result, operation_status='SUCCESS', legacy_delivery_review_id=header['legacy_delivery_review_id'],
        publication_id=header['legacy_publication_id'])
