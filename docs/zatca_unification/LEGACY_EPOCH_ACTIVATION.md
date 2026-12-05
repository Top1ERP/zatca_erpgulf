# Owned local legacy epoch activation — 2026-12-05

The inactive legacy review now has an internal owned activation writer. This
replaces the synthetic activation capsule only in the actual-writer tests; the
separate codec-reader fixtures remain explicit. This is local source engineering,
not an installed cutover, fleet/drain approval, legacy-delivery closure or a new
CSID. Workstream2 remains active and no authority request is authorized.

## Entry and current evidence

`review_legacy_registration(..., legacy_epoch_activation=True)` is an explicit
internal operation at the current saved review's cursor0. It is not exposed by
an RPC, form, scheduler or invoice hook. The default review path keeps its prior
behavior. Exact boolean/action shape is checked before a transaction; activation
cannot combine with Unit creation, allocator pause/resume, capture/audit actions
or review supersession. No caller counter, seed, XML, approval or drained flag
is accepted. `zatca_native_dispatch` and `zatca_native_only` must already be on
in the supplied runtime. Those settings are negative runtime gates, not fleet
attestations, and are not written to any installed configuration here.

The existing owned coordinator repeats Manager, current source/Company/selected
credential owner, route/material, exact counter/tail, saved File/private XML,
identity-inventory and unchanged registration review checks. Current saved-slot
probes include both Sales/POS tables and other Companies, with canonical unique
ICV/UUID and range/engine admission. Current same-certificate/key/taxpayer and
the exact reviewed positive head are required; blank PIH, changed credentials,
missing history or the maximum observed invoice cannot infer another seed.

The writer requires an existing authenticated inactive legacy Unit observation,
current inactive review and an already paused allocator. It requires current
counter WRITE, Chain/Unit/Hold READ and credential-owner WRITE. It creates no Unit
or pause implicitly. The pause proof, indexed state, root locator, actual inactive
counter/head/tail and exact Unit/review/certificate binding are authenticated
before it proceeds. A resumed or advanced old counter holds. Native originals
or claimable/incomplete scheduling work cannot be silently adopted; both first-
epoch and legacy activation now share the same current paged pending-request
reader. Its closed scheduler states make no invoice-acceptance claim. Unassigned
work holds, and source ACL precedes request decryption. Scan tables require
InnoDB; the caller's existing isolation/range admission remains mandatory.

## Refresh, switch and replay

The number of current old-unit slots must equal the reviewed positive ICV, after
the canonical/unique/tail checks. Every immutable captured page is then audited
again from genesis under the same owned transaction. The existing bounded audit
segments keep per-segment payload limits, but the coordinator continues through
the complete prefix before switching. Current saved source/File access and slot
identity are checked before private XML decryption. The final V2 checkpoint must
have complete local digest/signature/declaration/PIH coverage. Old V1 or completed
reports alone cannot grant activation; a fresh actual audit is necessary. A
missing/corrupt page, changed reference, removed source or current ACL denial
holds without overwriting the old saved checkpoint after rollback.

Total one-time maintenance work scales with the whole prefix and can hold its
local range/row locks for that scan. This internal operation has no interactive
latency promise and no automatic worker/UI loop. Large installed histories need
a controlled maintenance plan and measured acceptance. No DB lock spans HTTP:
this operation has no transport.

The existing distinct `egs-legacy-activation` format binds the freshly retained
review/capture/audit/pause/Unit evidence and immutable positive seed. Three CAS
writes select the Unit's current epoch, activate/link the reviewed chain and
set only the selected owner's native marker. They share one commit with the
refreshed audit. Source invoices, old counter position/tail/inactive state,
owner PIH, certificate/key/auth aliases and all old XML remain unchanged.
Common native admission authenticates the result before commit.

Fresh activation failure rolls back the audit and all three projections. Lost
commit acknowledgment is surfaced as uncertain; repeating the exact reviewed
operation authenticates the saved activation without another switch. Replay
checks current permissions/material/source/seed/reason and preserved paused
counter, permits an already advanced native head and never resets it. A later
activation/renewal cannot revive an earlier legacy epoch. Ordinary allocator
resume is refused after this native selection. A superseding same-head review
can select the original observed Unit through its actual authenticated lineage;
its current review UUID need not equal the original Unit UUID.

## Counter and delivery meaning

This continues the **same certificate's** generated ledger at head+1. Initial
and positively admitted renewed CSIDs retain their separate ICV1 genesis policy
in [CSID_COUNTER_EPOCHS.md](CSID_COUNTER_EPOCHS.md). No old ledger is reset and
there is no editable first-counter field or token-spelling reset rule.

Local integrity/activation is not historical ZATCA acceptance. The old encrypted
prefix remains custody, not fabricated accepted native originals or receipts.
No legacy status is promoted, unknown result erased, request retried, XML
relabelled or old counter reactivated. Existing legacy-origin renewal/history
holds remain. They must not be bypassed by subtracting the seed from native
counts to claim the earlier documents were delivered.

## Qualification and remaining adoption

The actual-writer private suite uses real review/Unit/capture/audit/pause/activation
services and genuine synthetic signed prefixes on TCP-disabled fixture MariaDB.
It covers Company/device/linked owners, Sales/POS, positive heads1/27, exact
replay and next-head generation, allocator-resume refusal, current permission/
policy/counter/source/page/cipher/pending-work holds, all three CAS rollbacks,
lost-ack recovery, a65-source two-page scan forced into one-page audit segments,
competing physical connections and original-Unit/current-review lineage. The
CA/framework/signing inputs remain synthetic; there is no installed Company,
SDK/trust-path qualification, stopped fleet or authority response acceptance.
The separate codec suite continues its explicitly synthetic activation cases.

An early negative fixture inserted an incomplete READY outbox row and left it
in the module's shared temporary SQL. Later otherwise valid operations correctly
held on that unrelated unreadable work. It now supplies authenticated pending
custody and cleans it with a finalizer. Assertions reject generic failures for
the intended negative cases. The initial multipage fixture used27 sources,
which fits the actual64-source page limit;65 now verifies two segments. No
application admission or offline boundary was relaxed for either correction.
Final counts/logs are in STATUS.md.

Full installed handoff remains gated: prove the controlled code/configuration/
worker fleet and in-flight work, account for pending/unknown legacy delivery,
provide historical publication/recovery adoption and complete legacy-origin
renewal and linked SourceCompany routing. This writer cannot attest external
signers or old workers. It is deliberately unexposed while those release items
remain; neither its flag checks nor its result are an operational drain grant.
Installed ERP15/16, SDK and fictional-company rehearsals retain their separate
authorization gates. No live source/site/database/schema/configuration/service,
invoice/counter/credential or authority endpoint was changed by this increment.
