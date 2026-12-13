# Workstream 2 — issuance, receipt and retry lifecycle

Local engineering closed after workstream1 commit44fdd50. All ten requirements
below have source-level and assembled offline evidence, subject to the explicit
runtime contracts in [WORKSTREAM_2_CONTRACTS.md](WORKSTREAM_2_CONTRACTS.md).
Installed ERP/queue/File, SDK, historical receipt provenance, fleet drain and
adoption acceptance remain separate gates. Development remains isolated/offline;
this closure neither enables native mode on a site nor certifies the legacy lane.

## Closure checklist

Current requirement-by-requirement audit, authoritative proof scope and finite
completed engineering assemblies:
[LIFECYCLE_CLOSURE_AUDIT.md](LIFECYCLE_CLOSURE_AUDIT.md). Checked items mean the
adopted local contracts are qualified; they do not imply release acceptance.

- [x] No authority transport or issuance-side commit inside an ERP invoice submit
  transaction; Phase1 stays local. Preserve fiscal validation ordering and normal
  source permissions. Worker handoff must not serialize documents/credentials.
- [x] Durable exact artifact + UUID/ICV/PIH/issuer/environment/version ownership,
  committed before transport. Missing/uncertain storage cannot regenerate or send.
- [x] Stable logical EGS mapping with separate new-CSID issuance epochs across
  renewal, retaining prior ledgers. Explicit NEW_EGS genesis and reviewed legacy
  continuity; never infer a reset from missing XML, blank PIH or changed token text.
- [x] Atomic local chain advancement on document generation, independent of remote
  acceptance. Retain rejected originals; no counter/hash rewind or silent reuse.
- [x] Serialize competing workers and preparation; durable attempt fencing and
  crash/unknown commit recovery; never hold DB row locks across HTTP.
- [x] Exact captured receipt before derived invoice/QR/status updates. Distinguish
  validation rejection, technical/unknown failure, late response and local failure.
- [x] Endpoint/environment-aware duplicate208/409 handling and clearance303
  fallback, bound to the original artifact/attempt. A generic status is not enough.
- [x] Unknown outcome retries preserve exact bytes/UUID/hash/ICV; corrected verified
  rejection creates a new linked document version with the current local PIH.
- [x] Saved-source cancellation/printing/recovery decisions use issued/accepted
  evidence, not UUID presence. No automatic historical invoice repair.
- [x] Whole runtime Sales/POS/manual/worker/background/Debug/Compliance matrix,
  concurrent/restart/lost-response/private-SQL tests and readable operator messages.

## Primary guidance and deliberate policies

Final canonical qualification2026-12-13 resolves the audit's two finite gaps:
actual local initial/renewal activation now feeds ordinary Sales/POS generation,
and actual canonical workers exercise stopped receipt assessment/projection and
explicit recovery. The378 new cases preserve old ledgers, new-CSID first1 and
exact original identity; no application implementation or financial expectation
changed. Final seven-suite private selection566 passed; six local suites299
passed. Scope, logs and limits:
[CANONICAL_EPOCH_RECEIPT_QUALIFICATION.md](CANONICAL_EPOCH_RECEIPT_QUALIFICATION.md)
and STATUS.md. Workstream3 now owns the financial/advance review; this transition
does not authorize installed trials or authority sending.

The increment notes below retain their historical scope and then-open items;
the closure contract/audit above supersedes their current-workstream status.

Canonical nonproduction qualification2026-12-13 fixes two reproduced integration
defects: native Debug now freezes ICV/PIH together from authenticated custody,
and Company-selected Compliance may read PIH for its exact bound invoice without
changing authentication source. Cold/next Debug, real single/all/automatic
Compliance clients, all three environments, negative receipts and temporary-file
cleanup are exercised with intercepted HTTP. No production allocation or money/
QR/signing arithmetic changes. Full concurrent/transition audit and separately
gated acceptance remain: [CANONICAL_NONPRODUCTION.md](CANONICAL_NONPRODUCTION.md).

Canonical attached-XML qualification2026-12-13 now consumes the actual ordinary
financial/signed original through all eight raw API/wrapper entries. It preserves
current policy, exact bytes and saved identity, cached acceptance across current
key/marker/rollout loss, and all Source/File permission guards. Standard cached
clearance cannot be sent again as Reporting; technical/rejected custody cannot
blindly retry. No production path or financial expectation changed. The250 new
synthetic cases close this compound-consumer gap, not the whole workstream:
[CANONICAL_XML_CONSUMERS.md](CANONICAL_XML_CONSUMERS.md).

Canonical runtime qualification2026-12-13 now executes all six ordinary metadata/
party/financial/signing/QR generator bodies through native SQL custody rather
than supplying prepared onboarding XML in a metadata stub. The assembled matrix
also covers Standard publication, manual/scheduled committed workers with real
validators, post-issuance Debug, explicit technical retries and rejected-original
correction. It changes no production code or financial expectation. Its260
synthetic cases narrow the integration gap, without proving installed ERP,
SDK, independent historical receipt provenance or fleet drain:
[CANONICAL_RUNTIME_QUALIFICATION.md](CANONICAL_RUNTIME_QUALIFICATION.md).

Durable historical cache requests2026-12-12 now adopt the same outbox and fixed
worker with distinct manual/scheduled origins, exact reviewed publication and
retained registration binding, without current issuer routing or a fake native
original. Borrowed registration is read-only until parent finalization. Queue
loss remains recoverable with rollout off; no HTTP command gains that exception.
Stopped local completion stages the two bookkeeping outputs and authenticated
resolution atomically. Explicit retirement preserves historical receipts and
revokes resumed workers. Full fleet/runtime/independent receipt scope remains:
[LEGACY_CACHED_REQUEST.md](LEGACY_CACHED_REQUEST.md).

Ordinary historical reuse2026-12-12 now recognizes reviewed Source-authorized
acceptance before current issuer fallback in generated Sales/POS and all eight
attached-XML entries. It shares exact-receipt projection with the explicit
operator action, returns a distinct legacy origin without fake native issuance
IDs and holds unaccepted history without generating/sending. Existing registered
collection workers recheck current claim and fiscal binding before projection.
The following typed cache-request bundle closes the earlier routing-independent
admission/stopped-result gap. Full fleet/runtime/historical-receipt scope remains:
[HISTORICAL_RUNTIME_REUSE.md](HISTORICAL_RUNTIME_REUSE.md).

Committed legacy recovery2026-12-12 now adopts the existing outbox/fixed worker
through explicit initial/retry/303 saved-review actions, owned canonical financial
comparison, full Source/actor/epoch binding and actual reservation/preflight
worker fences. One exact original is sent per command in intercepted tests.
RECORDED completion is distinct from acceptance; unknown parents stay retained.
Local saved-response reconciliation and provably-unstarted retirement share the
existing operator actions with distinct legacy custody. No runtime was activated
and no authority was contacted. Fleet/drain/whole runtime and independent old
receipt provenance remain open:
[LEGACY_RECOVERY_COMMAND.md](LEGACY_RECOVERY_COMMAND.md).

Saved legacy acceptance projection2026-12-07 adopts an explicit local saved-review
action with exact attempt/fence approval, current Review/Source/Company access,
reviewed full Source profile and independently assessed receipt history. The
native/historical callers share one fixed two-field bookkeeping writer; no
authority request, re-signing or counter change occurs. Mutable old fields/logs
remain untrusted and cannot become acceptance evidence. Independent historical
receipts, controlled recovery commands/fleet and full runtime remain open:
[LEGACY_ACCEPTANCE_PROJECTION.md](LEGACY_ACCEPTANCE_PROJECTION.md).

Reconciled historical publication2026-12-07 now adopts ordinary Sales/POS
preview/print/XML/PDF through an explicit Source-WRITE review and independent
exact XML custody. It repeats canonical financial comparison and freezes the
current full reconciled Source profile, distinctly from original generation
provenance. Ordinary Source/Company readers need no private operator-record
permissions; actual retained receipt assessment determines acceptance and
Standard eligibility on every read. No QR/signing/financial path is duplicated.
Independent historical receipts, controlled legacy sender/projection/fleet and
whole runtime closure remain open:
[HISTORICAL_PUBLICATION.md](HISTORICAL_PUBLICATION.md).

Historical financial comparison2026-12-07 now replays current canonical Sales/
POS financial fragments in an owned read-only view against exact captured XML.
An actual saved-chain inspector distinguishes decimal-format equivalence from
financial structure/value differences, with current saved custody permissions
and no mutation, identity/signing/QR/transport path. Independent old/current240
classification remains91/117/32. This necessary comparison does not authorize
historical fiscal publication or replace remaining receipt/fleet/runtime scope:
[HISTORICAL_FINANCIAL_REVIEW.md](HISTORICAL_FINANCIAL_REVIEW.md).

Legacy captured-source retention2026-12-05 now joins the actual destructive
Sales/POS hook through atomic indexed root/fresh-page references and current
coverage checks. An explicit saved-chain root/page restoration derives missing
references from authenticated retained custody, with Source WRITE/page/File ACL,
hash-reachable pages and idempotent uncertain-commit recovery. No accepted state,
invoice/amount/XML/counter rewrite or transport is inferred. Pre-upgrade gaps
remain held until explicit verification; historical publication/receipt and full
fleet/runtime closure remain open:
[LEGACY_SOURCE_RETENTION.md](LEGACY_SOURCE_RETENTION.md).

Legacy correction requests2026-12-05 now have a saved-review prepare-only action,
distinct encrypted origin/fiscal/actor/rejection custody, borrowed parent commit
callbacks and actual fixed worker adoption. Explicit saved-result reconciliation
requires the link and is independent of current generation policy/keys. Other
open work holds new approval until explicit unissued retirement; no sender is
called by the command. Historical/fleet/runtime closure remains open:
[LEGACY_CORRECTED_REQUEST.md](LEGACY_CORRECTED_REQUEST.md).

Legacy rejection2026-12-05 now has an internal linked native-preparation handoff
with atomic original/head/source-output/link custody. Current historical readers
retain the original identity through the authenticated link; the actual delivery
census and renewal writer close only its exact accepted native family. V4 keeps
legacy/native correction counts distinct. Ordinary sender/projection and actual
renewal/first1 are qualified with intercepted transport; new operator/request/
background adoption and full runtime/fleet closure remain open:
[LEGACY_CORRECTION_LINK.md](LEGACY_CORRECTION_LINK.md).

Legacy-prefix delivery2026-12-05 now has a fresh complete captured-page/original/
recovery-response census adopted by actual internal Root reservation/preflight
and the existing successor writer. Its positive prefix and native tail are
distinct; V3 activation custody preserves both counts/digests and the old paused
counter. Actual intercepted full-census renewal/first1/epoch3 qualification does
not adopt a public sender or attest a stopped fleet. Legacy rejection correction,
independent historical receipts and full runtime adoption remain open:
[LEGACY_PREFIX_DELIVERY_CLOSURE.md](LEGACY_PREFIX_DELIVERY_CLOSURE.md).

Legacy recovery2026-12-05 now has an internal exact-request reservation/preflight/
intercepted-transport/raw-response/settlement/history cycle. Native admission
shares its local owner/chain hold. Explicit unknown retry and303 fallback retain
all prior observations; receipt snapshots survive late responses/clock changes.
Only inspection is public; no sender RPC/form/worker is adopted. Complete legacy
prefix/correction/renewal reconciliation and fleet/runtime adoption remain open:
[LEGACY_RECOVERY_PROTOCOL.md](LEGACY_RECOVERY_PROTOCOL.md).

Legacy delivery review2026-12-05 now freezes a new local recovery envelope over
exact captured original XML, UUID/hash/ICV and retained Unit identity. A real
saved-chain action adopts permission-checked atomic custody/readback, uncertain-
commit replay and one translated UNCONFIRMED result. It cannot send, import old
acceptance or unlock renewal. Attempt/receipt/retry and full prefix reconciliation
remain required: [LEGACY_DELIVERY_REVIEW.md](LEGACY_DELIVERY_REVIEW.md).

Legacy-origin renewal readers2026-12-05 now retain distinct Unit origin domains
and authenticate a retired positive-head legacy parent. Initial enrollment
remains strict. Actual legacy candidate custody is qualified, but the real
delivery gate still refuses unresolved old history. Post-transition reader cases
use an explicit fixture-only census substitute after proving that real refusal;
they do not establish full legacy renewal:
[LEGACY_RENEWAL_READERS.md](LEGACY_RENEWAL_READERS.md).

Captured legacy XML2026-12-05 now has an explicit saved-chain diagnostic download
before/after activation and supersession. The reader authenticates saved review/
capture custody and current Source/File/page permissions, preserves exact bytes
after original File loss and requires no current signing settings. It grants no
accepted/fiscal-print status, complete-history approval or issuance capability.
Full historical publication and pending/unknown delivery remain open:
[LEGACY_CAPTURE_RETRIEVAL.md](LEGACY_CAPTURE_RETRIEVAL.md).

Renewal Company2026-12-05 now comes from authenticated Unit custody rather
than the owner's Company/current device link. The actual owner still supplies
credentials/configuration. Shared-owner payload classification is corrected
and unified across renewal readers/manifests/samples/root auth; paused lifecycle
inspection also authenticates the active epoch. Local shared preparation/pause
works without lifting legacy delivery/fleet/full-renewal gates:
[RENEWAL_SOURCE_COMPANY.md](RENEWAL_SOURCE_COMPANY.md).

Owned legacy activation2026-12-05 now switches an unchanged already-paused
same-certificate prefix after a fresh complete captured-history audit and current
permissions/census. Unit/chain/owner-marker CAS, audit refresh and uncertain-
commit replay are source-qualified separately from the reader's synthetic
fixtures. The internal operation is unexposed; fleet/legacy delivery/history
publication/renewal/linked SourceCompany adoption remain open:
[LEGACY_EPOCH_ACTIVATION.md](LEGACY_EPOCH_ACTIVATION.md).

Native PDF2026-12-05 adopts the actual Sales PDF consumer plus a shared Sales/
POS download into exact current publication custody. Source READ/PRINT, transient
issued parties and post-render version/source checks precede in-memory embedding.
The native route uses no guessed File or tenant output path and makes no PDF/A
certification claim. Current templates/Letter Head/direct File and installed
engine acceptance remain separate:
[NATIVE_PDF_EXPORT.md](NATIVE_PDF_EXPORT.md).

Positive-head admission2026-12-05 adds a distinct same-certificate legacy
activation reader to common native generation/reservation. It authenticates
the observed Unit, saved review/capture/completed V2 audit and frozen allocation
pause/counter. Fixture activation qualifies continuation, not a real handoff
writer, fleet drain or legacy renewal closure:
[LEGACY_EPOCH_ADMISSION.md](LEGACY_EPOCH_ADMISSION.md).

Native-only policy2026-12-05 adds an explicit default-off server barrier across
saved generation, pre-signed adapters, UUID/ICV, legacy side-effect capture and
the final production HTTP gate. Unregistered/missing-schema Phase2 paths hold
instead of falling back; owned native, local Debug/Phase1 and separate Compliance
contracts remain. This is not a stopped-fleet or legacy-activation capability:
[NATIVE_ONLY_POLICY.md](NATIVE_ONLY_POLICY.md).

Legacy allocation control2026-12-02 adds an owned pause/resume at an existing
observed head. Separate sealed proofs, a persistent root reference and atomic
active-flag changes preserve position through replay/uncertain commit, while
missing evidence holds. This pauses allocation only; it is not transport/fleet
drain or positive-seed activation:
[LEGACY_ALLOCATION_HOLD.md](LEGACY_ALLOCATION_HOLD.md).

Legacy identity observation2026-12-02 now reserves a distinct inactive Unit
origin from a fresh saved legacy review, without inventing initial enrollment/
Final receipt evidence or assigning native ownership. Root locator plus sealed
identity prevent reconstruction of a partial observation; authenticated later
reviews retain the same first observed head. Legacy activation/owned fleet
handoff remain open: [LEGACY_UNIT_OBSERVATION.md](LEGACY_UNIT_OBSERVATION.md).

Legacy counter allocation/seeding now check current active state and exact
position under their write lock. Seeding cannot overwrite a newer committed
position hidden by a stale snapshot and cannot create a parallel counter for
native ownership or a copied historical key. Debug/recorded reads and ordinary
active numbers stay compatible. This is a prerequisite writer floor, not a
retirement/activation/fleet grant:
[LEGACY_COUNTER_WRITE_ADMISSION.md](LEGACY_COUNTER_WRITE_ADMISSION.md).

Captured history audits now add computed application-digest and local ECDSA
observations. Matching declared PIH links no longer imply unperformed integrity
checks. V2 checkpoints retain these counters, while authenticated V1 reports
remain declaration-only until explicit restart. No signature algorithm, financial
output, activation grant or authority call changes:
[LOCAL_HISTORY_INTEGRITY.md](LOCAL_HISTORY_INTEGRITY.md).

Historical renewed material now stays registered even before activation or
after a later renewal supersedes it. Existing form/legacy production guards
refuse an unmarked copy; inactive flat legacy proposals keep their classification.
A six-entrypoint private matrix verifies maintenance holds before new work,
manual prepared dispatch and accepted historical reads, with Sales/POS borrowed
finalization coverage: [HISTORICAL_NATIVE_MATERIAL.md](HISTORICAL_NATIVE_MATERIAL.md).
This closes the historical material lookup defect, not whole-fleet attestation.

Retained renewal428 now has protected per-step and Final POST custody, including
exact pending CSR/certificate binding, three/six required steps, timed raw
responses, check-set digest and actual saved-Final review into an inactive epoch:
[NATIVE_RENEWAL_FOLLOWUP.md](NATIVE_RENEWAL_FOLLOWUP.md). Pending-material signing,
committed POST coordination and source form actions now adopt that custody:
[NATIVE_RENEWAL_OPERATIONS.md](NATIVE_RENEWAL_OPERATIONS.md). The root PATCH now
has an internal committed coordinator with a repeated owned native census, response-first custody and no public sender adoption:
[NATIVE_RENEWAL_REQUEST.md](NATIVE_RENEWAL_REQUEST.md). Complete fleet/legacy
fencing and exposed root sending remain open; subsequent local activation is
described below.

Local successor activation now atomically switches the unit/owner to the exact
admitted new CSID after current locked native delivery review. Each successor
starts a distinct ICV1 series with an explicit derived first-document PIH policy;
the old head and history remain intact. Native proof/replay and repeated renewal
are adopted, while Root PATCH coordination and legacy/fleet/whole-runtime
acceptance remain open:
[NATIVE_RENEWAL_ACTIVATION.md](NATIVE_RENEWAL_ACTIVATION.md).

Native readiness and activation now distinguish an original's own acceptance
from closure of a verified rejection through its exact accepted correction
family. No original/status/counter is rewritten. Unknown attempts and broken
links still hold; V1 activation custody remains readable while V2 binds the
disposition evidence: [CORRECTED_DELIVERY_DISPOSITION.md](CORRECTED_DELIVERY_DISPOSITION.md).

The current renewal/counter decision supersedes the earlier assumption of a
single never-reset counter across all certificates. A new admitted CSID has its
own ICV series starting1; stable logical EGS identity and all prior ledger custody
must survive. Evidence, derived PIH policy and remaining adoption requirements:
[CSID_COUNTER_EPOCHS.md](CSID_COUNTER_EPOCHS.md).

Initial Final admission now retains the first stable logical EGS Unit/CSID epoch
mapping in the same transaction. Both stay inactive; ICV/PIH and prior custody
are not rewritten. This is the initial relationship only, with subsequent epoch
transitions/activation still required: [NATIVE_EGS_UNIT.md](NATIVE_EGS_UNIT.md).

The first epoch now has a reviewed local activation service with positive saved
enrollment, empty-first-ledger/known-history admission and atomic unit/chain
proof. Native generation/reservation enforce it; replay cannot reset a generated
head. Subsequent renewal epochs and whole-fleet/runtime closure remain separate:
[INITIAL_EPOCH_ACTIVATION.md](INITIAL_EPOCH_ACTIVATION.md).

Verified200 renewal admission now retains one separate inactive successor under
the same unit, with immutable old/new/root/request/receipt binding and no PIH
seed. The saved response action adopts that transaction;428 creates no Production
epoch. Selector/credentials/old counter stay unchanged. This is not repeated
renewal activation or a sending coordinator: [NATIVE_RENEWAL_EPOCH.md](NATIVE_RENEWAL_EPOCH.md).

The earlier flat-registration admission exception is removed. All native active
lookup/generation/reservation needs authenticated unit/activation custody, even
when the mapping fields are empty. Historical reads remain available. Private
integration fixtures now carry synthetic proofs rather than relying on a bare
active flag: [NATIVE_ACTIVATION_ADMISSION.md](NATIVE_ACTIVATION_ADMISSION.md).

Active native chains now have a fixed local **Prepare Certificate Renewal**
action. Owned encrypted custody retains a separate new key/CSR and exact old
material; replay recovers the same pending key. The shared resolver distinguishes
initial POST/Compliance from renewal PATCH/Production on the same path. No PATCH,
old-issuer drain, active credential replacement or ICV reset is performed:
[NATIVE_RENEWAL_PREPARATION.md](NATIVE_RENEWAL_PREPARATION.md).

The saved preparation now has an authenticated local pause/cancellation cycle.
Native generation/reservation and the borrowed ERP submit finalizer enforce the
same current hold. Counters/credentials stay intact and late receipt custody stays
available. Cancellation requires no recorded renewal request; its immutable proof
is required before another preparation. This is not complete worker/legacy drain
or permission for PATCH; every report keeps drain_verified=False:
[NATIVE_RENEWAL_PAUSE.md](NATIVE_RENEWAL_PAUSE.md).

Renewal request/receipt storage and the internal PATCH adapter now bind the new
CSR to the authenticated preparation, pause, old chain and certificate. A fixed
saved-response review action adopts local candidate verification only;428 remains
Compliance and200 a Production candidate, with no credential projection or epoch
activation. The adapter has no sender RPC/worker and must await complete drain
and coordinator adoption: [NATIVE_RENEWAL_EXCHANGE.md](NATIVE_RENEWAL_EXCHANGE.md).

A current native delivery review now traverses exact originals, all attempts and
authenticated queued headers in short owned keyset batches. Chain revision drift
aborts the report; matching acceptance cannot erase another unknown call. This
closes neither the wider fleet nor legacy inventory and never grants PATCH or
activation: [NATIVE_RENEWAL_READINESS.md](NATIVE_RENEWAL_READINESS.md).

The [official detailed technical guideline](https://www.zatca.gov.sa/en/E-Invoicing/Introduction/Guidelines/Documents/E-invoicing-Detailed-Technical-Guideline.pdf)
distinguishes corrected rejection from an unchanged retry, retains generated
rejected-document chain positions, and bases the next PIH on the immediately
preceding generated document. A network timeout alone is not a verified rejection;
our unknown-outcome policy preserves the original artifact for review/retry.
Unmarked legacy owners still use their existing allocator/success-only PIH path.
Selected native owners already use custody-backed runtime generation and atomic
local head advancement; complete adoption and the whole runtime matrix remain
closure requirements, not merely the pure issuing-chain model's tests.

The [Fatoora Development Team announcement, 2025-08-07](https://zatca1.discourse.group/t/deployment-notification-duplication-check-response-codes-208-and-409/7954)
adds Production clearance duplicate208 with returned cleared XML and Reporting
409 for a previously reported hash. Do not treat every409 as accepted or use the
Reporting duplicate rule for clearance. An older guideline's unrestricted-repeat
wording predates this deployed duplicate check. Receipt/source/operation binding
and returned XML integrity still require their own verification.

Local Frappe15 `enqueue(...enqueue_after_commit=True)` supports handoff but obtains
Redis before adding its callback and has a migration-mode synchronous fallback.
A hook handoff must register its callback before any queue access, forbid inline
transport, and recheck saved source/settings/permissions in the worker. Queue
deduplication is not a durable invoice/chain lock or outbox. These are separate
closure items; an after-commit helper alone cannot close workstream2.

No live migration/worker operation, authority API request, credential activation,
installed acceptance or fictional Company on a working site is authorized.

Implementation sequence and current adoption limits: [WORKSTREAM_2_RUNTIME_DESIGN.md](WORKSTREAM_2_RUNTIME_DESIGN.md).

The first actual custody-backed Desk/transient-print adapter is documented in
[NATIVE_PUBLICATION.md](NATIVE_PUBLICATION.md). It does not close the publication
checklist: [generation-time collection evidence](PUBLICATION_COLLECTION_STATE.md)
now admits named payment/POS updates; legacy NULL evidence keeps its old full
comparison. Frozen master/print information, saved File consumers, external print
engines still require explicit adoption/acceptance. Named saved native sources
before worker preparation now have a saved-owner print hold, with Phase1/legacy
preservation: [NATIVE_PRINT_ADMISSION.md](NATIVE_PRINT_ADMISSION.md). Desk preview
now shares the decision, with no Error Log for a normal wait and stale-form/legacy
visibility guards: [NATIVE_PREVIEW_ADMISSION.md](NATIVE_PREVIEW_ADMISSION.md).
Installed POS/print remains a separate open boundary.

The four existing-XML wrapper/API pairs now have actual native admission for
exact private attached originals, version fences and frozen retained type policy:
[NATIVE_EXISTING_XML.md](NATIVE_EXISTING_XML.md). This is not legacy-history import
or completion of activation/drain, explicit retry/correction and whole-runtime gates.

Initial native CSR preparation now uses a bounded, permission-checked saved-owner
identity inventory under verified InnoDB range-lock semantics. It rejects another
material/history-backed declaration of the same unit before generating a key.
This covers owner/key/serial discovery only; full legacy counter/source/File
history and drained dispatchers remain open. See
[NATIVE_IDENTITY_INVENTORY.md](NATIVE_IDENTITY_INVENTORY.md).

Inactive legacy review now also rejects saved Sales/POS contradictions to the
counter tail, with exact ICV comparison and verified source/counter storage
semantics. This is neither a full older-slot/PIH inventory nor activation/drain:
[NATIVE_LEGACY_TAIL.md](NATIVE_LEGACY_TAIL.md).

The same review now checks canonical older saved UUIDs and duplicate ICV/UUID
slots within and between Sales/POS, using current locking aggregates/joins so an
older ORM snapshot cannot hide a newly committed duplicate. Gaps are not a zero
seed or a reason to renumber. Bounded known-unit XML/PIH observations now accompany
actual inactive review/reuse: [NATIVE_LEGACY_HISTORY.md](NATIVE_LEGACY_HISTORY.md).
Current integer-only aggregates now census all literal-unit saved positions even
above the older-XML budget. Exact missing positions and total unprobed evidence
remain visible; no partial scan is promoted to activation or acceptance.
Archived/rotated/large-history XML inventory, crypto evidence, drain and activation remain open.

The actual internal review now also has a saved-review-bound numeric XML page
mode.64-source pages reread the actual cursor boundary under current permissions;
last-page/suffix exhaustion is not cumulative completion. No review creation,
superseding, commit or issuance occurs: [NATIVE_HISTORY_PAGES.md](NATIVE_HISTORY_PAGES.md).
Explicit capture now retains encrypted exact page/XML bytes and its authenticated
head atomically, with idempotent replay and current ACL before XML decryption:
[NATIVE_HISTORY_CAPTURE.md](NATIVE_HISTORY_CAPTURE.md). A resumable backward audit
now checks the whole captured head's header/body/coverage declarations under
current Source/File ACL, retaining authenticated counts, actor and UTC time.
Saved-report replay differs from explicit fresh recheck. Gaps/unresolved/broken
PIH remain observations, not activation grants:
[NATIVE_HISTORY_AUDIT.md](NATIVE_HISTORY_AUDIT.md). Broader qualification and
adoption remain open.

Existing inactive reviews now expose fixed local capture/audit/restart actions
on the chain form, with server-derived arguments and a second current admission
after owned read preflight. One translated aggregate report is shown per action;
no refresh loop, worker, authority call or invoice is created. Initial proposal
creation, wider archive publication and activation remain separate:
[HISTORY_REVIEW_ACTIONS.md](HISTORY_REVIEW_ACTIONS.md).

Known owner/delegate/declared-unit consumer closure and a permission-checked,
current locked counter catalog are now adopted in that inactive review. Another
known Production counter holds without maximum/zero inference. Captured issuer
records are also compared with current locking reads before material admission.
This is not full unattributed history, drain or activation:
[NATIVE_LEGACY_CONSUMERS.md](NATIVE_LEGACY_CONSUMERS.md).

Otherwise unattributed counter references now have a bounded attached-XML probe.
Saved source/File permissions and current identity binding precede public-key/
declared-unit comparisons. Potential overlap holds; missing/over-budget evidence
is unresolved, and infrastructure failures abort review. No complete history,
cryptographic trust, drain or activation is inferred:
[NATIVE_LEGACY_ARTIFACT_PROBE.md](NATIVE_LEGACY_ARTIFACT_PROBE.md).

Selected native submit hooks now stage a separate authenticated submission intent
in the parent ERP transaction and seal its final source/actor/chain binding before
commit. Identifier-only after-commit enqueue and bounded READY recovery use a
fixed worker; RUNNING/REVIEW never authorize automatic retry. Unmarked legacy
handoff is unchanged. This is not complete started/crash/PREPARED discovery
or installed lifecycle acceptance: [NATIVE_SUBMISSION_INTENT.md](NATIVE_SUBMISSION_INTENT.md).

Manual/Scheduled draft origins now enter that header through one scoped ERP submit
helper. The native Sales external-ID Background early return is covered. Only an
exact pre-transport scheduled window skip may wait with a new future claim fence;
uncertain/rejected originals and other policy/source failures remain review.
Canonical batch rollback/callback isolation and installed behavior remain open:
[NATIVE_DRAFT_SUBMISSION.md](NATIVE_DRAFT_SUBMISSION.md).

Selected native drafts now use a borrowed savepoint and owned callback suffixes
to cancel their handoff and confirm local rollback before a collector continues.
Lost parent provenance stops the batch. Wider post-hook native/legacy transport
and owned-worker entry are fenced. This does not qualify installed GL/File or
complete mixed submitted-invoice batches:
[NATIVE_DRAFT_ISOLATION.md](NATIVE_DRAFT_ISOLATION.md).

Native submitted collection entries now stage separate protected commands in the
same store and fixed worker, with exact expected-version and original-actor
binding. Native Background PREPARED discovery is age-independent; rejected/
uncertain states remain held. Borrowed guards now compare the physical target of
Frappe's LocalProxy, with real proxy/private SQL evidence. None of this qualifies
installed schema/GL/File, complete recovery or activation:
[NATIVE_COLLECTION_REQUESTS.md](NATIVE_COLLECTION_REQUESTS.md).

Sales/POS cancellation, deletion and rename/merge now retain saved native issuance
and queued-source identities through a borrowed current-lock guard, even after
source output erasure or a phase/rollout change. UUID alone remains insufficient.
A hold does not assert acceptance; installed lifecycle acceptance remains open:
[NATIVE_INVOICE_LIFECYCLE.md](NATIVE_INVOICE_LIFECYCLE.md).

Explicit unissued request retirement now uses a fixed permissioned Desk/POST
action. It preserves authenticated history and excludes resumed old workers under
generation/reservation source locks. All bounded requests need valid retirement
proof before an unissued source passes the retention guard. Issued/expected
originals and uncertain delivery remain held; no counter rewind, replay or remote
acceptance is inferred:
[NATIVE_UNISSUED_RETIREMENT.md](NATIVE_UNISSUED_RETIREMENT.md).

Stopped RUNNING/REVIEW requests can now be completed explicitly from canonical
current original/receipt custody. Untouched PREPARED is local completion without
acceptance; matched accepted receipts confirm acceptance. An interrupted current
receipt assessment and request completion commit together. Unknown/rejected/late
or contradictory evidence does not authorize completion or transport. Both local
operator actions use one protected resolution slot; original headers remain:
[NATIVE_INTENT_RECONCILIATION.md](NATIVE_INTENT_RECONCILIATION.md).

An explicit **Queue Saved Original** action now registers the existing manual
version-pinned command from an authenticated untouched PREPARED record. It supports
Standard and Simplified Live/Batches/Background without a second build, while
unknown/rejected/in-flight states remain held. Background automatic discovery is
unchanged; automatic non-Background recovery/origin policy remains open:
[PREPARED_ORIGINAL_RECOVERY.md](PREPARED_ORIGINAL_RECOVERY.md).

New canonical originals now retain authenticated generation origin in their
atomic insertion. First-send discovery resumes a captured DISPATCH under its
original enabled actor/operation, including Standard and Simplified Live/manual
origins; deferred Background retains its distinct scheduler authorization.
Missing origin, changed policy, disabled/lost-access senders and uncertain attempts
do not grant automatic dispatch. This supersedes the earlier current-policy-only
Background admission for NULL-origin native rows, which now need explicit manual
recovery. No legacy/live migration or backfill was performed:
[ISSUANCE_ORIGIN_RECOVERY.md](ISSUANCE_ORIGIN_RECOVERY.md).

Explicit exact retry now has a permissioned Attempt-form action and a separate
authenticated retry command in the same store/worker. Version, prior attempt and
fence are immutable; current lease or rederived encrypted failure evidence is
rechecked before reservation. Unknowns remain excluded from automatic discovery,
and no invoice identity/bytes are regenerated. Matching late-current acceptance
can satisfy the queued request without another send:
[EXACT_RETRY_OPERATOR.md](EXACT_RETRY_OPERATOR.md).

New initial draft/collection stages now retain authenticated source/actor custody
before before-commit finalization. Normal workers still refuse STAGED; an explicit
unissued retirement may close a verified stopped stage without generation, source
changes or transport. Old NULL envelopes remain held and no history is backfilled:
[AUTHENTICATED_STAGED_REQUESTS.md](AUTHENTICATED_STAGED_REQUESTS.md).

Explicit late acceptance review now binds an earlier matching receipt of the
same current original/operation to a separate authenticated decision. The newer
attempt must satisfy the shared expired-unknown/received-failure gate. Technical
history remains intact; current readers and projection use that reviewed receipt.
No automatic late overwrite, replay or corrected version is inferred:
[LATE_ACCEPTANCE_REVIEW.md](LATE_ACCEPTANCE_REVIEW.md).

The explicit correction backend now reviews all bounded original-attempt custody
before building: a latest400 cannot erase an older unknown, technical failure or
acceptance. An opt-in server XML clock is adopted by both Sales/POS metadata
adapters without changing ERP posting fields. Linked PREPARED custody remains
unsent; Desk/durable correction commands still need adoption:
[CORRECTION_HISTORY_AND_CLOCK.md](CORRECTION_HISTORY_AND_CLOCK.md).

The fixed **Prepare Corrected XML** operator now stages a distinct authenticated
command through the shared store/worker. It approves current saved fiscal data and
the exact rejected version/attempt/fence, prepares only after commit, and never
authorizes delivery. Stopped work reuses or explicitly reconciles only verified
linked current custody; no second version is blindly generated:
[CORRECTED_PREPARATION_COMMAND.md](CORRECTED_PREPARATION_COMMAND.md).

The transient print hook now freezes seller/buyer legal/VAT/address fields and
party link titles from the exact retained XML. Cleared party drift is refused;
same-object reprint preserves the current saved fiscal/render guard without
weakening stored profiles. No template, source, amount or counter is rewritten.
Letter Head/direct custom lookups and other print/File/engine gates remain open:
[ISSUED_PRINT_PARTIES.md](ISSUED_PRINT_PARTIES.md).
The subsequent actual PDF-consumer adoption is described in
[NATIVE_PDF_EXPORT.md](NATIVE_PDF_EXPORT.md); it does not supply installed print
engine or PDF/A qualification.
