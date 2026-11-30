# Retained428 Compliance checks and Final certificate admission

The later [pending signing/owned operations bundle](NATIVE_RENEWAL_OPERATIONS.md)
adopts this custody in an actual pending-material signer, POST coordinator and
source form actions. The original bundle's narrower limits below are historical;
Root PATCH coordination, full drain and epoch activation remain open.

Workstream2 development,2026-11-29. A retained renewal428 now has separate
Compliance/Final request and timed-response custody. The actual saved-response
review adopts a retained Final POST and registers its inactive successor through
the existing epoch service. This is storage/admission development: no sender,
pending-key XML generator or Company/device send-button coordinator is adopted
by this bundle. No authority request, installed site/schema/service or actual
dummy-company rehearsal occurred. Workstream2 remains open.

## Exact pending certificate and required steps

The store reopens the authenticated renewal preparation/pause and exact retained
PATCH response. Only a matching428/NOT_COMPLIANT Compliance certificate can
enter this branch; a direct200 candidate keeps its separate existing path.
Requirements derive from the signature-valid retained new CSR, including its
taxpayer and1000/0100/1100 functionality map: three Standard, three Simplified,
or all six document types. There is no caller-supplied completed/approved flag.

Each sample request must contain the exact pending certificate/public key,
matching seller/UUID/digest metadata and the XML classification for its step.
The currently active old certificate cannot substitute for that pending one.
The existing Compliance evidence evaluator is reused, including exact-step406
handling and rejection of local success markers. Receipt provenance comes from
the protected attempt store; the pure evaluator's diagnostic flags remain false.
This does not introduce an SDK/signature or CA-trust claim.

One deterministic UUID slot per renewal/step prevents a second reservation for
an uncertain sample. Unknown, rejected, malformed or technical outcomes hold;
there is no timer, replacement sample or automatic resend. The final request
requires every expected step to have a matching retained response, with no
unattributed request in the same flow. A general PASS or a different step's406
cannot complete that set. Its immutable digest binds each exact observation.

## Storage lifecycle

| Operation | Result |
| --- | --- |
|Reserve a supported sample under RENEWAL_CCSID_READY|One encrypted RESERVED attempt; caller must commit before any future HTTP|
|Retain a sample response|Exact bytes/status/request ID and UTC receipt time; renewal stays RENEWAL_CCSID_READY|
|Reserve Final after the complete exact set|RENEWAL_FINAL_PENDING, immutable Final pointer/request body and check-set digest|
|Retain Final response|RENEWAL_FINAL_RESPONSE; raw response commits independently of certificate admission|
|Review a valid retained Final200|RENEWAL_FINAL_READY plus one inactive successor, in one transaction|

Final uses POST `/production/csids` and a body containing the pending Compliance
request ID, never the old Production request ID or a supplied ID. The storage
contract binds its preparation, old chain/certificate, authenticated pause,
root PATCH attempt/receipt hash, new CSR/key, pending Compliance certificate and
check-set digest. Authorization/OTP/private key are not stored in these headers.
Actual transient authentication release/HTTP remains a coordinator task.

The existing attempt table is reused with separate `renewal-followup-request`
and `renewal-followup-response` domains. One nullable read-only unique Data
pointer, `final_attempt`, and two renewal states are added. The attempt operation
Select includes compliance/invoices; there is no new DocType/table. Fixed storage
checks require a nullable bounded pointer and exact single-column unique index.
No installed migration was executed.

OnboardingStore's bounded reader now permits a store-specific receipt-field/
verification hook. The initial and PATCH stores retain their original exact
header/domain/receipt formats. Follow-up receipts alone add authenticated
`received_at_utc`. Raw bytes are preserved even if the server clock moved
backwards; temporal contradictions block later admission rather than discarding
the response. Late Final responses also remain retainable after old-head drift.

Before Final admission, the pending Compliance leaf is validated historically
at the retained Final request time; the Production leaf must validate currently.
All required check receipts must predate that Final request and reproduce its
stored digest. Final receipt time must be ordered and not in the future relative
to admission. The request's original Compliance ID stays bound even when the
Production response has a different requestID.

## Actual saved-response adoption and recovery

The existing saved-renewal POST takes only renewal ID. Its current saved owner/
Company/chain/unit/renewal and candidate ACL checks precede pending custody.
A retained Final pointer selects the follow-up parser; direct PATCH200 retains
its previous parser. Routes derive from current saved Company settings and
must match the authenticated base/environment. The form offers review for the
new retained-Final state, starts nothing on refresh and displays one Arabic/
English aggregate with inactive candidate metadata only.

The existing epoch envelope format is unchanged. Its certificate-exchange
reference can now identify the admitted Final POST; that attempt authenticates
the root PATCH/check-set linkage. Epoch creation and final-state transition are
atomic. Unknown Final reservation commits remain spent; a lost admission commit
acknowledgment reuses the same epoch. Negative Final responses stay retained and
do not authorize a new request. Explicit rejection/reconciliation policy and
sender adoption remain open rather than being inferred from a timeout/status.

Old owner credentials, active-unit selector, old ICV/PIH and originals are never
projected or reset. New candidate activation and renewal PIH policy remain
separate. Initial activation cannot activate a renewed candidate.

## Qualification and limits

The new suites contain14 local and23 private SQL cases. The first focused run
passed20 private cases in8.44s before three additional refusal/recovery cases,
and111 local cases across3 suites in0.48s. The local release selection passed364
cases across11 suites in1.81s. Desk VM passed78 pause/response/readiness cases in
English/Arabic. The private release selection passed424 cases across13 suites
in56.15s, including all23 new follow-up cases and existing initial enrollment,
activation, renewal, epoch, repository, existing-XML and submission handoff.
Logs:

- `/tmp/zatca-axis2-renewal-followup-private-focused.log`
- `/tmp/zatca-axis2-renewal-followup-local-focused.log`
- `/tmp/zatca-axis2-renewal-followup-local-release.log`
- `/tmp/zatca-axis2-renewal-followup-private-release.log`
- `/tmp/zatca-axis2-renewal-followup-ui.log`

Private fixtures use correctly shaped synthetic taxpayer/CSR data, unsigned XML
with synthetic embedded certificates, fake API responses and their own TCP-off
Unix SQL server. They qualify request/response/CSR/classification/custody binding,
not actual signing, QR/financial validity, CA/SDK or remote acceptance. They cover
Company/device, three/six steps, exact406, incomplete/unknown/local-marker/wrong
step/auth rejection, old-certificate refusal, orphan attempts, technical Final
errors, late receipts, backwards clocks, historical Compliance expiry and lost
reservation/admission acknowledgment. One first broad-run test expected the raw
evidence error instead of the existing sanitized store error; the expectation
was corrected without weakening rejection or the no-write assertion.

Manifest265 local/100 private, not run in full; fixed81 was not rerun. Financial/
golden references and original240 characterization91/117/32 are unchanged.
Next core adoption is pending-material signing and committed transport/button
coordination. Repeated epochs/activation, broader legacy/fleet/publication and
whole-runtime closure remain workstream2 tasks. Installed15/16, authentic SDK
and real dummy-company/pilot rehearsals keep their separate authorization gates.
