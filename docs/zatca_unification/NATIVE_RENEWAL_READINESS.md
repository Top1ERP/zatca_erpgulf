# Current native delivery review before renewal

The subsequent [correction-family disposition](CORRECTED_DELIVERY_DISPOSITION.md)
adds separate closed-correction/review counts and a custody digest. A verified
rejection may close through its exact accepted correction; it never becomes an
accepted original. Unknown attempts and invalid links remain holds.

Workstream2 development,2026-11-29. The paused renewal form now has an explicit
**Review Native Delivery Readiness** action. Its fixed local POST authenticates
saved native originals, all their known attempts and queued request headers.
No source/status/counter/credential, schema, report checkpoint or File is written.
No authority API is invoked. This is a native custody report, not a whole-fleet
drain certificate or permission to invoke the internal renewal PATCH adapter.

## Evidence checked

Current System Manager, native rollout, saved selected owner READ+WRITE, routing
Company/chain/renewal READ, active old-chain slot, marker, old material, route,
pending preparation and authenticated frozen-head pause are required again for
each batch. Only PAUSED_LOCAL before any renewal reservation is eligible.
Participating fixed tables must be InnoDB, with transaction metadata locks pinned
before engine checks, under REPEATABLE-READ/SERIALIZABLE range semantics.

Every original requires current saved source and Company READ before decryption.
The exact encrypted request/hash and recorded chain/source/ICV-slot binding are
checked. Mutable REPORTED/CLEARED labels are not receipt evidence. All known
attempts are inspected through the common bounded history reader, including
older attempts. Retained responses are decrypted and assessed against the exact
original and operation; Standard-to-Reporting fallback uses its retained303
evidence. A matching acceptance does not hide another unanswered attempt.
Prepared, uncorrected rejected and technical-failure originals without matching
acceptance remain work needing review. Corrected rejections keep their separate
historical unaccepted count and explicit closed disposition. More than100 attempts or the16MiB
per-original response budget requires review; no suffix is called complete.

Queued requests have no plain SQL chain column in the existing schema. The
review therefore scans their authenticated headers, under current source/Company
READ, rather than guessing a nonexistent index or treating an empty lookup as
an empty queue. READY/WAITING/RUNNING/REVIEW remain nonterminal. Existing retired
and reconciled requests use the common authenticated closure reader. A completed
request does not itself establish invoice acceptance; originals are checked
independently. Unsealed/unassigned stages and orphan attempts are visible holds.
Authenticated retired stages without an assigned chain cannot execute again and
are not pending work. Another Company's private source IDs/payloads are never
returned. Insufficient access or corrupt scoped custody stops the report rather
than silently omitting it. The conservative site-wide outbox/orphan census can
require review even when the selected issuer's known queue looks empty.

Native NEW_EGS/RENEWED_CSID artifact coverage must match the retained generated counter;
missing positions cannot look like a fresh empty ledger. A LEGACY_REVIEWED chain
retains an explicit coverage hold because this native reader does not replace
the separate complete legacy/history inventory. An active-attempt pointer also
remains a hold. No counter seed, reset, automatic repair or history import follows.

## Short owned transactions and report scope

The server owns both the cursor and32-row keyset batches, without OFFSET or
floating-point counters. Each batch has a separate clean owned transaction and
releases its read locks before the next; there is no commit or persisted cursor.
This avoids holding the chain lock for an entire large ledger walk. The next
batch rechecks actor, current admission, pending material and chain revision.
A late receipt/assessment or another chain revision invalidates the whole report
instead of joining evidence from different revisions. Final current censuses must
match the complete traversed originals and request headers. A page boundary is
not completion. The action currently waits for the complete local review; large
ledgers/outboxes have linear work and no installed latency guarantee is claimed.

Only counts, current chain revision, explicit holds and one translated aggregate
message leave the service. `native_delivery_closed` describes this known native
delivery review only. Every result keeps `drain_verified=False`, including a
zero-issue native report. It cannot attest stopped old binaries/external workers,
complete physical-EGS inventory, CA/revocation/SDK trust or a remote CSID outcome.
The future renewal sender must perform its own current admission/fleet fencing;
it must never accept this Desk JSON or a client approval flag as a capability.
Repeated review rereads current custody; no saved green label becomes permanent.

The Desk action is deliberate and starts no work on refresh. A shared form/route
guard now serves pause, retained-response review and readiness review, avoiding
three copies of stale-response checks. Duplicate clicks, dirty forms, route
departure and fabricated global-drain responses are held. Display text has Arabic
catalog entries; failures log a static English code and produce one message.

## Qualification

- 210 local cases across6 explicit suites passed in0.76s:
  `/tmp/zatca-axis2-renewal-readiness-local-release.log`.
- 142 private SQL cases across4 suites passed in17.87s:
  `/tmp/zatca-axis2-renewal-readiness-private-release.log`.
- 70 synthetic Desk VM cases in English/Arabic passed:
  `/tmp/zatca-axis2-renewal-readiness-ui.log`.

New suites contain2 local and24 private cases, including33 originals across a
real keyset page boundary, queued states, a forged success label, a retained
earlier acceptance plus a newer unknown attempt, corrupt original/receipt bytes,
access denial, missing coverage/attribution and foreign parent preservation.
A second physical connection's NOWAIT lock succeeds between batches and its
simulated late revision invalidates the report. Earlier129 local and21 focused
private cases overlap these selections. The first private run exposed an
incorrect SQL chain-column assumption; using the actual authenticated intent
headers fixed it without schema changes or weaker checks.

Fixtures use private temporary SQL, synthetic active issuers and metadata XML;
they are not valid signing/CA/authority receipts or installed ERP Companies. The
manifest has261 local/96 private suites, not run in full; fixed81 was not rerun.
Financial/golden references and original240 characterization91/117/32 are
unchanged. Workstream2 remains open for complete native/legacy fleet fencing,
renewal coordinator/Compliance/Final adoption, CSID epochs, activation and whole
runtime closure. Installed ERP15/16, authentic SDK/GL/File/PDF and separately
authorized dummy-company/pilot acceptance remain external gates.
