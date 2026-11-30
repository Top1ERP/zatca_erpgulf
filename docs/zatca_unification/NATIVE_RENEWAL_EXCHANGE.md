# Retained renewal requests, responses and local candidate review

Workstream2 development,2026-11-29. Request/receipt custody and a fixed local
**Review Saved Renewal Response** action are implemented. The renewal PATCH
adapter is internal and has no RPC, worker or Company-button sender. Complete
drain qualification and the sending coordinator are still required before it
can be adopted. No authority API, installed schema, site setting, service or
working invoice was touched. Workstream2 remains open.
The later [native root request coordinator](NATIVE_RENEWAL_REQUEST.md) now
implements committed invocation and repeated owned native delivery admission.
It remains internal, without a public sender; full legacy/fleet fencing and
installed adoption are still open. The qualification below is the original
request/receipt bundle, not the later coordinator release.
The subsequent local native delivery review is described in
[NATIVE_RENEWAL_READINESS.md](NATIVE_RENEWAL_READINESS.md). Its result is not a
whole-fleet drain grant or adoption of this internal sending adapter.
The later [inactive successor-epoch admission](NATIVE_RENEWAL_EPOCH.md) now
atomically binds a verified200 candidate to the same logical unit and old chain.
428 creates no Production epoch. Old material/head/selector stay unchanged;
activation, PIH seed and a sending coordinator remain separate.
The subsequent [428 follow-up custody](NATIVE_RENEWAL_FOLLOWUP.md) now binds
the required step receipts, Final POST and actual saved-Final review. The pending
signer and sending/button coordinators are still open; no request was sent.

## Protocol evidence and scope

The [official Developer Portal manual](https://www.zatca.gov.sa/en/E-Invoicing/SystemsDevelopers/ComplianceEnablementToolbox/Documents/Developer%20Portal%20User%20Manual.pdf)
documents PATCH `/production/csids` and OTP for renewal. Developer clarification
in [How to renew expired PCSID](https://zatca1.discourse.group/t/how-to-renew-expired-pcsid/524)
describes old Production authentication and a new CSR. A428 with a renewed
Compliance certificate requires compliance checks and subsequent Final issuance.
The [reported response and follow-up](https://zatca1.discourse.group/t/renew-pcsid-simulation-env/3905)
include `NOT_COMPLIANT` and nullable `tokenType`. Those are community evidence
for the supported response profile, not an independently executed SDK/API test.
No real token or secret from that public example is copied into fixtures.

The parser preserves the raw status/body. It accepts the supported200/ISSUED
Production-candidate profile or428/NOT_COMPLIANT Compliance-candidate profile
only with complete issued material and a positive exact requestID. It checks
new CSR/key equality, taxpayer, full EGS serial and current certificate dates.
Empty428, a bare200, negative IDs, errors, duplicate JSON fields and mismatched
material hold. It does not verify CA paths, revocation or remote compliance.
Initial issuance retains its separate strict200/ISSUED contract.

## Storage lifecycle

The existing Onboarding Attempt table stores renewal requests too, distinguished
by separate `renewal-request` and `renewal-response` cipher domains. The shared
bounded reader uses an explicit per-store header contract; initial records and
their cipher/header formats are unchanged. Renewal headers additionally bind
PATCH, preparation-header hash, authenticated pause-header hash, old chain and
old certificate. The exact new CSR request, fence, actor and UTC time are retained.
OTP and authorization are transient and are never stored in request metadata.

| From | Internal storage action | Result |
| --- | --- | --- |
| PAUSED_LOCAL | Reserve once | RENEWAL_PENDING, exact encrypted request and retained attempt pointer |
| RENEWAL_PENDING | Retain exact response | RENEWAL_RESPONSE, immutable encrypted response and its actual HTTP status |
| RENEWAL_RESPONSE | Verify supported428 candidate | RENEWAL_CCSID_READY; compliance/Final still needed |
| RENEWAL_RESPONSE | Verify supported200 candidate | RENEWAL_FINAL_READY; separate activation still needed |

There is one PATCH attempt per pending renewal in this implementation. The
separate428 branch has its own protected sample/Final attempts. Unknown,
rejected, malformed or technical outcomes cannot reserve a replacement or cancel
the local preparation. There is no timer, POST fallback or automatic resend.
The store never commits; its owned caller must commit reservation before any
future transport, and receipt before parsing/admission. Both row updates roll
back together on failure. Lost commit acknowledgments recover retained state;
they are not permission to send again. Late exact response retention can survive
old-head drift; candidate admission then holds instead of discarding evidence.

The chain hold, old credentials, original key/CSR custody, last ICV/PIH and all
old originals remain unchanged. `RENEWAL_FINAL_READY` is a verified local
candidate state, not an active epoch, a remotely trusted certificate or an
invoice-acceptance result. New-CSID counter1 activation remains governed by
[CSID_COUNTER_EPOCHS.md](CSID_COUNTER_EPOCHS.md), including the open first-PIH rule.

Participating storage must be InnoDB, with transaction metadata locks pinned
before the engine check to exclude a concurrent engine-changing ALTER.
The original exchange bundle added one nullable read-only Data field,
`renewal_attempt`, to CSID Renewal, with source revision metadata and new state
options. The later epoch bundle adds the unique `candidate_epoch_id` pointer
and a unique predecessor slot on Issuing Chain. No installed migration or new
DocType/table is involved.

## Actual local operator adoption

The saved-renewal form shows **Review Saved Renewal Response** only for retained
response/candidate states. Refresh initiates no work. The fixed POST takes only
the renewal ID and owns a clean transaction. System Manager, native rollout,
current owner READ+WRITE, Company/chain/renewal READ, route, active old-chain slot,
marker, old material/configuration and frozen paused head are checked before
opening private pending custody. Replay authenticates the saved candidate again.

Only metadata and one translated result are returned; no CSR, key, token, secret
or raw response is projected. Failures preserve uncertain-commit status and log
a static English diagnostic. Arabic catalog entries cover the displayed text.
Dirty/stale forms, route departures and duplicate clicks cannot display a late
result. Cancellation/resume actions are not offered after a request reservation.
This action performs no network I/O and grants no drain or activation approval.

## Qualification and remaining integration

- 372 local cases across10 explicit suites passed in1.61s:
  `/tmp/zatca-axis2-renewal-exchange-local-release.log`.
- 152 private SQL cases across6 suites passed in18.64s:
  `/tmp/zatca-axis2-renewal-exchange-private-release.log`.
- 58 synthetic Desk VM cases in English/Arabic passed:
  `/tmp/zatca-axis2-renewal-exchange-ui.log`.

New suites contain32 local and31 private cases. Earlier188 local and95 focused
private cases overlap these selections and are not additive release totals.
An initial private run had6 failures because parser refusals crossed the
repository's generic error boundary; the store now emits a specific safe review
code while preserving the exact response, and the corrected cases passed.
The final private selection also faults all three participating table engines;
nontransactional storage is refused before a request or pending pointer is written.
The manifest has260 local/95 private suites; it was not run in full. The fixed81
issuer-binding set was not rerun for this bundle. Financial/golden references
and original240 characterization91 identical/117 review/32 blocked are unchanged.

Private active issuers, framework objects, CA responses and HTTP are fixtures.
The internal request store and adapter have not been adopted into a sending
coordinator: complete native/legacy worker drain, renewal Compliance samples and
Final custody, stable EGS/successive CSID epoch mapping and reviewed activation
remain required. Actual installed ERP15/16, SDK/CA, GL/File/PDF and separately
authorized dummy-company/pilot rehearsals remain external acceptance gates.
