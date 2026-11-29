# Local native issuer pause before renewal

Workstream2 development,2026-11-22. The pending renewal form now adopts a local
pause and cancellation service. The actual native repository and borrowed ERP
handoff finalizer enforce that pause. No installed site/schema/asset, service,
real invoice or authority API was changed. This closes local admission only;
previously reserved invocations and the wider worker/legacy fleet still require
separate drain evidence before any remote renewal.

## State and permissions

One preparation has at most one local pause cycle:

| From | Explicit action | Result |
| --- | --- | --- |
| CSR_READY | Pause Issuer for Renewal | PAUSED_LOCAL; chain retains its active slot, credentials, ICV and PIH, with a renewal hold. |
| PAUSED_LOCAL | Review Local Issuer Pause | Reuse the authenticated pause; refresh current metadata counts without another commit. |
| PAUSED_LOCAL | Resume Issuer and Cancel Preparation | Clear the hold and retain CANCELLED_LOCAL only after the no-recorded-renewal-request check. |
| CANCELLED_LOCAL | Repeat the same cancellation | Recover authenticated saved closure without another commit, if current state still permits it. |

A subsequent preparation gets a separate record/key; it cannot overwrite the
cancelled record. Normal generic insert/save/delete/rename/import remains denied.
The operation accepts only a renewal ID and fixed pause/cancel choice. System
Manager and current selected owner READ+WRITE, routing Company/chain/renewal READ,
native marker, active owner slot, exact old material/configuration/route and
taxpayer/EGS binding are rechecked before private pending-material decryption.
The service acquires a clean owned transaction, never commits or discards foreign
parent writes/callbacks, and changes no owner key/auth/certificate fields.

## Admission floor and transaction boundaries

The chain has one new nullable read-only Data field, `renewal_hold`. Native
DispatchStore checks it during active lookup and again at both generation and
attempt reservation, including recorded-chain capabilities. It also checks the
indexed current pending-renewal row for a pause state or orphaned pause envelope;
clearing only the chain pointer cannot reopen admission. A nonempty unknown hold
fails closed. These are current locking reads, not an older repeatable-read view.
Unmarked legacy/Phase1 processing is unchanged by this native-only floor.

The durable native submit finalizer now acquires the same current chain lock in
the borrowed ERP transaction. A pause prevents that new invoice's handoff from
becoming READY/committed. Failure propagates through the existing translated
deferred-submission boundary; the framework owns rollback of fiscal work. No
issuer commit, signing, queue publication or HTTP occurs in that finalizer.
Queued native work which reaches the generation/reservation floor after a pause
also holds. Its existing request/fiscal/actor/epoch binding is retained; nothing
is automatically relabelled for a later CSID. Existing requests may need explicit
review after resuming.

The pause service uses the same owner/chain locking order and atomic compare
updates. If an operation already owns the chain transaction, a conflicting pause
cannot pass it silently. Captured old chain capabilities remain transaction-bound.
No row lock is held across HTTP by this feature. Retained-original reads and late
receipt persistence use historical custody, so a pause does not discard a response
or prevent evidence from being assessed. Their chain state-version changes are
permitted while the paused ICV/PIH/tail remain exactly unchanged.

## Authenticated transitions and cancellation

Four nullable hidden/no-copy/print-hidden Long Text fields on the existing CSID
Renewal retain pause/cancellation headers and ciphertext. Distinct `renewal-pause`
and `renewal-cancel` cipher domains bind site, namespace, preparation-header hash,
flow/chain/owner identity, actor, UTC clock and typed constant payloads. The pause
pins the generated ICV/PIH/tail and chain revision. Cancellation links that exact
pause and a later revision. Existing preparation/key custody stays immutable.
Both row updates are one owned transaction with compare checks; failure rolls
back both. Lost COMMIT acknowledgment remains uncertain and replays the same
stored transition, never resets counters or replaces history.

Cancellation checks the actual Onboarding Attempt table for this renewal flow
ID, not a client approval or an absent receipt label. Future renewal orchestration
must reserve under that flow ID before transport. Any recorded request, including
partial/malformed custody, holds cancellation. This verifies native recorded
history only; it does not attest that no out-of-band portal/API operation happened
or that the old credential remains remotely authorized.

When no pending slot exists, preparing another renewal first authenticates all
retained local cancellation metadata under that owner, up to64 previous proposals.
Missing pointers, unclosed states, tampered proof or greater history require review
instead of silently creating another key. Closed private-key payloads are not
decrypted again by that check; cancellation evidence is point-in-time, not a
perpetual integrity guarantee for every archived payload. Privileged whole DB/key
rollback or arbitrary raw-SQL administration remains outside the local epoch model.

## Counts and user presentation

Every result explicitly retains `drain_verified=False`. Current service metadata
counts show originals needing review and attempts without a retained response.
Zero counts do not grant renewal, activation, invoice acceptance or a complete
source/queue/worker audit. A previously committed invocation may still run after
the pause; timeout or an expired lease alone cannot prove it stopped. No PATCH,
OTP/CSID request, resend, invoice regeneration or counter rewind is implemented
or authorized by these actions.

The form requires deliberate confirmation for pause/cancellation; refresh starts
no work. One aggregated message is translated for display, with Arabic catalog
entries and static English diagnostics. Duplicate clicks, dirty/stale forms and
late responses after actual route departure are held. The normal native invoice
facade names a renewal hold while retaining its single-message error ownership.

## Storage and qualification

Source metadata only was updated; no new DocType/table was added by this bundle.
Participating chain/renewal/request/owner/Company tables must be InnoDB. The exact
nullable identifier column and renewal-request flow-ID capacity are verified
before writes. Transition SQL header/ciphertext reads are bounded. Metadata
revision stamps advance for the later explicitly approved schema synchronization;
no installation/migration was performed or qualified on ERP15/16.

Final selections:353 local cases across10 suites,283 private SQL cases across10
suites,20,751 across the fixed81 issuer-binding suites, and38 synthetic Desk VM
cases in English/Arabic. Exact logs/timings are in STATUS. New suites add10 local,
25 private pause cases and one private borrowed-ERP handoff case. These are
overlapping/different selections, not additive release totals. The first handoff
fixture used the wrong identity attribute; correcting it exercised the real
finalizer refusal. An engine-fault run found an initial-CSID test observer keeping
a metadata lock; closing that observer after its reservation assertion fixed the
fixture resource leak without weakening any storage/admission guard.

Private active-chain inputs, declared artifact/request bytes, framework loaders
and CA/HTTP responses are synthetic. No real GL/File/SDK, installed ERP15/16,
authority or dummy-company activation acceptance is claimed. Financial/golden
references and original240 characterization91/117/32 are unchanged. Complete
old-worker/legacy drain, pending remote renewal/compliance/Final custody, stable
EGS versus CSID epochs, reviewed activation and whole runtime acceptance remain
workstream2 tasks. Do not announce workstream3 from this local pause.
