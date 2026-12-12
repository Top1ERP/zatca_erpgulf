# Durable historical acceptance requests — 2026-12-12

Workstream2 remains active. This closes routing-independent admission and local
stopped-result reconciliation for a **reviewed historical acceptance**. It does
not import acceptance from UUIDs, mutable status fields, logs or an operator
boolean. All authority responses in qualification are intercepted synthetic
fixtures; no site was installed, activated or contacted.

## One outbox, distinct origins

Ordinary manual/scheduled collection first classifies a saved historical Source.
`LegacyCachedIntent` borrows the same business connection and existing Submission
Intent outbox, callbacks and fixed worker. It neither commits nor projects status
during registration. Only before-commit finalization makes a request READY; a
parent rollback removes it and cancels queue registration.

Two authenticated kinds, `legacy-cache-manual-v1` and
`legacy-cache-scheduled-v1`, use the `legacy-cache-intent` domain. Their headers
pin the original actor, Company, full current fiscal Source profile, actual
retained registration ID, delivery review ID and exact independent publication
ID. The publication ID is header-only; the existing physical delivery-review
index remains authenticated. No new table, column, queue or schema migration is
needed. Expected native issuance stays None: a review/publication UUID is never
presented as a native ledger original.

Registration requires submitted Source READ/WRITE and Company READ. It uses the
manager-reviewed independent XML copy and reassesses the actual closed receipt
history. Normal actors need no private review-record, File or current issuer
permission. Current signing key, owner selector, rollout flag and original disk
attachment are irrelevant to this local reuse. Current disabled/Phase1 policy
returns SKIPPED before requiring a Phase2 fiscal profile. Unreviewed/generated/rejected/unknown history returns one
translated REVIEW and no executable request. Corrupt evidence fails closed.

The parent repeats current Source, policy, permissions, receipt and exact review
checks before commit. A leading full Source-name index is required before its
bounded open-request census. Identical STAGED/READY/WAITING approval coalesces;
another open approval, changed publication or RUNNING/REVIEW request cannot be
silently replaced. Explicit local retirement is required before new approval.

## Worker and queue recovery

The fixed worker claims the immutable actor request and routes this kind before
looking up the current issuer. It reuses `maybe_reuse_reviewed_legacy`, repeats
the exact review/publication/fiscal binding and validates its live durable claim
under the Source/receipt transaction. It invokes no builder, allocator or HTTP
adapter. Ordinary and operator paths still share the same exact-receipt reader
and fixed two-field bookkeeping writer. Revocation prevents a resumed worker
from projecting. Current disabled/Phase1 execution holds the request for review.

READY/WAITING discovery can recover a lost cache queue registration after native
rollout is switched off. Indexed legacy-review/operation hints select candidates;
the authenticated kind grants the local-only exception. Native generation and
explicit legacy HTTP recovery commands remain excluded with rollout off. The
original enabled actor is preserved; RUNNING/REVIEW is never reclaimed by age.
With rollout off and no eligible cached request, a borrowed existence probe
returns without starting native storage. Migrated Phase1 sites therefore do not
need a native encryption namespace merely to have an empty queue.

## Stopped result: one atomic local completion

The existing System Manager `Reconcile Saved Result` action recognizes this
origin before requiring a native `egs:` marker or ledger original. It reopens
the exact approved publication, full current Source profile and real accepted
receipt. Local reconciliation does not need current phase/rollout/key/selector
settings. It cannot substitute another review, publication, receipt or fence.

`inspect_loaded_acceptance` reads only. `stage_loaded_acceptance` stages the
existing status and exact raw response outputs without committing. The shared
typed resolution writer then locks the current request claim, seals a distinct
`legacy-cache-resolution` proof, reads it back and commits **both** outputs and
resolution once. A capsule/CAS/readback failure rolls both back. Existing native
and explicit recovery-resolution domains/contracts remain unchanged.

A commit exception remains COMMIT_UNKNOWN, never inferred rollback or automatic
retry. Qualification separately models a server rollback and a lost successful
commit acknowledgement. After the latter, explicit replay authenticates the
same resolution and bookkeeping and performs no additional write or transport.
Repeated completion cannot silently repair later-changed output fields.

Pure cache retirement revokes this local request, not the historical invoice or
receipt. It remains available after fiscal/publication drift, preserves history
and never rewinds ICV/PIH. It does not authorize cancellation of an issued Source.

## Qualification and limits

The private cases use actual captured/encrypted delivery/publication/receipt
services and parent/worker/reconciliation over fixture-owned Unix-only MariaDB.
The mandatory guard denies external network and site initialization. Source,
framework, CA and reply fixtures do not establish installed ERP15/16, official
SDK or authority acceptance. Tests cover six Company/device/shared × Sales/POS
routes, both document classes, manual/scheduled, mixed item VAT and USD, policy/
issuer/file drift, strict ordinary permissions, rollback/coalescing, held history,
stale approval, revoked claim, stopped projection, queue loss, atomic failure,
COMMIT_UNKNOWN and lost acknowledgement. Local tests authenticate distinct
header/resolution domains and reject native aliases and approval flags.

Final counts/logs are recorded in [STATUS.md](STATUS.md). The seven-suite SQL
regression selection passed305 cases before the final two Phase1
guards. The final affected55-case SQL selection,246 local cases and the fixed81
profile's20,751 cases passed after those guards. The scopes overlap; no executable
change followed final qualification. The previous generic
collection limitation in [HISTORICAL_RUNTIME_REUSE.md](HISTORICAL_RUNTIME_REUSE.md)
is superseded by this typed lifecycle. No financial arithmetic, QR/XML/signing or
counter behavior changed; the original financial240 classification is preserved.
Complete direct-adapter/fleet/in-flight/drain integration and independent old
receipt provenance remain open. Installed ERP/SDK/fictional-company acceptance
remains separately gated. This component does not close workstream2.
