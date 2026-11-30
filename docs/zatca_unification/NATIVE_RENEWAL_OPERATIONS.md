# Pending renewal signing and owned follow-up operations

The subsequent [local activation bundle](NATIVE_RENEWAL_ACTIVATION.md) adds a
separate explicit successor transition. Final request/admission below still
leaves its candidate inactive until that reviewed local action is performed.

Workstream 2 development, 2026-11-30. This bundle adopts pending-key signing,
Compliance collection and Final POST coordination for the retained renewal 428
branch. Source form actions invoke fixed POST services with identifiers only.
No working site, installed schema, service, real certificate or authority API
was touched. Workstream 2 remains open.

## Signing from the pending certificate

The canonical automatic onboarding builder and its hash stabilization, signing,
formatting and QR sequence are shared. The existing automatic-test entry point
keeps its current issuing-attempt scope and default callbacks. Renewal instead
supplies an explicit, immutable CredentialSnapshot constructed solely from the
retained new private key and pending Compliance authorization. Its certificate,
public key, environment and base route must match authenticated renewal custody.
No global/current-issuer getter is replaced and no current certificate can
substitute for the pending one.

Six material-dependent signing callbacks accept this internal snapshot; their
default behavior, certificate/property hash rules and QR monetary rules remain
unchanged. The renewal snapshot binds the signature, embedded certificate, QR
public key and, for Simplified documents, QR certificate signature to the same
pending material. An opaque replacement of the canonical signer is held for
explicit extension review.

Company Address selection is performed inside the owned preparation lifetime,
with current saved Address read permission and a matching Company link. The
temporary UBL uses that saved address without creating or rewriting an Address,
Customer, Sales Invoice, POS Invoice or File. Fiscal ICV/PIH are not allocated.
Required document types come from the retained CSR functionality map: three
Standard, three Simplified, or all six checks. These are onboarding samples,
not fiscal invoice submissions.

## Request and response ownership

| Boundary | Behavior |
| --- | --- |
| Preparation transaction | Check current Manager/owner read-write, Company/chain/unit/renewal/candidate read access and saved configuration; sign a new supported sample or derive Final from all exact positive checks; retain one exact encrypted request; commit. |
| Preflight transaction | Reopen current saved access and authenticated context; verify exact request/fence/root/route/site/actor/pending authorization; release all owned locks before HTTP. |
| Transient POST | Use the pending Compliance credential on the fixed Compliance or Final route, without OTP, fallback or automatic retry. Refuse an active owned worker scope or ERP submit-hook transport. |
| Receipt transaction | Retain exact bytes/status/request ID before interpretation, independently of later owner permission loss or candidate admission. |
| Interpretation transaction | Reopen current authorization; evaluate saved check evidence or admit a valid saved Final into the existing inactive successor registry. |

The request commits before transport; the response commits before admission.
A timeout, admission error or lost acknowledgment never releases another request
slot. Explicit later collection reads already reserved checks without resigning
or resending them and may execute other required types not previously reserved.
An unknown check holds Final. Existing Final requests are reviewed rather than
resent, including historical responses after Compliance leaf expiry. Direct
PATCH 200 admission retains its existing path.

`renewal_access.py` shares the saved authorization previously embedded in response
review. It opens no lifetime or transport itself. Candidate and unit permissions
precede private pending/candidate custody. `renewal_operations.py` owns the short
transactions; `renewal_samples.py` builds the in-memory signed bytes;
`renewal_transport.py` performs a single bounded POST only after ownership cleanup.
Transient capabilities are not serializable and contain no queue entry point.

## Source form and messages

The saved Renewal form offers **Run Renewal Compliance Checks** and **Request
Final Renewal CSID** only for a Manager on a pending Compliance-ready record
without a Final reservation. Each has an explicit confirmation. Refresh performs
no request. Shared busy and saved-form/route/state guards prevent duplicate clicks
or stale callbacks from being presented as success.

Check results appear in one escaped translated table and summary; Final presents
only inactive candidate metadata. English and Arabic VM cases exercise both.
Logs use bounded static English diagnostics; display text uses the user's
translation. Child popups are muted through the existing operation scope.

Current owner credentials, active unit selector, old ledger, counters and hashes
are preserved. A Final candidate remains inactive and unseeded. Neither these
actions nor their local tests authorize Root PATCH renewal, activation, a counter
reset, live installation or authority sending.

## Qualification and remaining boundaries

Qualification results are recorded in STATUS.md with exact logs and scope.
The new private tests run the actual sample signer/coordinator against synthetic
certificates and a fixture-owned TCP-off Unix SQL server. An intercepted sender
uses a second physical connection to observe committed reservations and acquire
request/old-chain locks NOWAIT. It verifies the actual local signature, recomputed
formatted invoice hash, embedded certificate and QR key/certificate signature.
It also covers Company/device owners, three/six required types, no current-key
getter, unknown delivery, current preflight permission loss and Address denial.
All API responses and framework/CA data remain synthetic.

This is not an official SDK, CA-trust, remote acceptance, installed ERPNext 15/16,
whole-fleet or actual dummy-company claim. Root PATCH sending coordination and
complete drain admission, repeated epoch activation/renewal PIH policy, reviewed
legacy continuity, publication and the whole runtime matrix remain open. The
ban on all authority API calls is unchanged. Installed/dummy rehearsals retain
their separate authorization gates. The original financial characterization and
golden references must not be rebaselined by this bundle.
