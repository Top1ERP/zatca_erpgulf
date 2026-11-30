# Inactive successor epoch from a retained renewal certificate

The subsequent [local activation bundle](NATIVE_RENEWAL_ACTIVATION.md) now adopts
an explicit native successor transition. Registration below still leaves the
candidate inactive; no activation is inferred merely from Final admission.

Workstream2 development,2026-11-29. The actual saved-renewal response review now
registers a verified200 Production candidate as a separate inactive CSID epoch
of the same logical EGS. The lower-level candidate admission uses the same
transition, so FINAL_READY cannot be newly committed without its epoch mapping.
This is local retained-response adoption, not a renewal sender or activation.
No working site/source/schema/service, authority API or installed dummy Company
was touched. The work remains isolated and workstream2 stays open.
The later [428 follow-up bundle](NATIVE_RENEWAL_FOLLOWUP.md) also feeds the same
inactive mapping from an admitted Final POST after its exact required check set.
That does not activate the epoch or adopt a sender/pending-key generator.

## Certificate and ledger ownership

The renewal request and raw response remain encrypted in the existing attempt
table. Pending new key/CSR and old credentials stay in the existing renewal
capsule. The old active chain, selected unit, credentials and generated ICV/PIH
are unchanged. The registration duplicates no private key, authorization or
response: its encrypted body is a typed constant, with authenticated public
identity/fingerprint metadata.

| Retained response | Local admission |
| --- | --- |
|428/NOT_COMPLIANT with a matching new CSR/certificate|RENEWAL_CCSID_READY; no Production epoch; Compliance and Final are still required|
|200/ISSUED with a matching new CSR/certificate|RENEWAL_FINAL_READY and one separate inactive RENEWED_CSID chain linked to its unit and predecessor|
|Missing, unknown, malformed or mismatched response|Retain evidence and hold; no replacement request, epoch or activation|

The current activated parent must authenticate through the real unit/activation
proof reader, even while locally paused. Its unit's registered Company and
declared EGS identity must match the pending preparation. The new chain gets a
different UUID, the same unit ID, predecessor chain ID and next ordinal. Its
certificate-epoch key remains a hash of environment plus DER fingerprint,
independent of token text, invoice naming and OTP.

The new chain is inactive, has no active-owner slot or attempt/tail, and stores
last_icv text0 with **previous_hash=NULL**. NULL is deliberate unseeded candidate
state, not default PIH, continuity from the old head or permission to issue.
Its header fixes `DEFERRED_RENEWAL_ACTIVATION`; the first generated document will
require a separate reviewed activation/seed transition. The initial-enrollment
activation service rejects this successor. No old ledger is set back to0.

## Immutable binding and atomic admission

The new `egs-renewal-epoch` domain uses the existing protected registration
header/ciphertext columns, distinguished by RENEWED_CSID. It binds logical unit,
owner/type/name/Company/environment/taxpayer, old/new certificate and public-key
fingerprints, old head/revision/tail, ordinal, renewal root/pause hashes, exact
request and retained receipt-header hashes, parent activation/unit-header hashes,
actor/UTC and deferred seed policy. Receipt-header custody includes the raw
response hash. Existing envelope formats/domains are unchanged.

One optional read-only unique Data pointer, `candidate_epoch_id`, is added to
CSID Renewal. The existing predecessor field on Issuing Chain becomes nullable
unique; the current certificate slot is already unique. Fixed InnoDB/schema
checks require these exact unprefixed single-column indexes. Current locking
reads inspect predecessor/certificate conflicts; no orphan is inferred empty.
There is no new DocType/table or installed migration in this bundle.

The successor insert, pending pointer and FINAL_READY update share one owned
transaction. A later compare failure rolls them back together, leaving the exact
previously committed response available. Lost commit acknowledgment is uncertain;
replay validates the same stored epoch and makes no additional commit or request.
It checks the entire public/header/cipher/slot/head binding. Missing pointer,
missing child, contradictory metadata, inferred seed or bare activation holds
instead of creating another epoch. An existing child with no pending pointer
also holds. Separate connections cannot register competing successors.

## Saved action and permissions

The existing fixed POST accepts only renewal ID. System Manager, native rollout,
current selected-owner READ+WRITE and Company/old-chain/renewal READ precede
private pending material. Current locking locators require unit READ and, on
replay, saved candidate READ before opening the pending capsule; a stale MVCC
locator cannot skip that ACL. Newly staged candidate READ is checked before
commit. The response adds only candidate UUID/null and one translated aggregate.

The form requires a canonical candidate UUID for FINAL_READY and null for
CCSID_READY before presenting success. Stale/dirty/route/duplicate-click guards
remain. Arabic display strings describe the inactive state; diagnostics remain
static English codes. Refresh starts no request or activation.

## Qualification and limits

The focused selection passed75 private SQL cases across3 suites in15.53s and
122 local cases across4 suites in0.50s. The local release selection passed270
cases across11 suites in1.68s. The English/Arabic Desk VM passed76 pause/response/
readiness cases. Logs:

- `/tmp/zatca-axis2-renewal-epoch-private-focused.log`
- `/tmp/zatca-axis2-renewal-epoch-local-focused.log`
- `/tmp/zatca-axis2-renewal-epoch-local-release.log`
- `/tmp/zatca-axis2-renewal-epoch-ui.log`
- `/tmp/zatca-axis2-renewal-epoch-preparation-ui.log` (30 preparation cases)

The affected private release selection passed414 cases across13 suites in50.13s:
`/tmp/zatca-axis2-renewal-epoch-private-release.log`. It includes actual initial
enrollment/activation, existing unit custody, renewal preparation/pause/response/
readiness, the new successor service, repository, provider, existing XML and
submission handoff. The new suites contain16 local and19 private cases.
Selections overlap; these are synthetic CA/framework/HTTP and fixture-owned Unix SQL cases,
not installed ERP, GL/File/PDF, authentic SDK/CA, real authority receipt or fleet
acceptance. No financial/golden reference changed; original240 remains91/117/32.
Manifest264 local/99 private, not run in full; fixed81 was not rerun.

This bundle qualifies the first inactive successor of the currently supported
first active epoch. Repeated renewals need the later active-epoch proof/switch
contract. It does not implement PATCH orchestration, the428 Compliance/Final
coordinator, remote trust, full legacy/fleet drain or renewal PIH activation.
Those remain workstream2 development; installed15/16, official SDK and actual
dummy-company/pilot rehearsals retain their separate authorization gates.
