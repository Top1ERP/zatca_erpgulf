# Reviewed activation of the first native CSID epoch

Workstream2 development,2026-11-29. A saved initial FINAL_READY chain now has a
fixed local **Activate Initial CSID Epoch** POST/form action. This source service
and its admission proof are qualified on private synthetic inputs only. No
working Company/device was activated, no site/schema/service/key was changed
and no authority API was invoked. Installed rollout/fleet and dummy-company
acceptance retain their separate authorization gates.

## Positive initial proof, not an empty-database inference

The action accepts only chain ID and a bounded review reason. A clean owned
transaction, explicit native rollout and System Manager are mandatory. Saved
selected owner READ+WRITE, Company/chain/logical-unit READ, owner/delegate routing,
native marker, taxpayer, environment and configured base are rechecked before
private CSR/unit/receipt custody is opened. Current saved key/CSR/configuration
must match the authenticated initial intent. The retained Compliance and Final
requests/responses are bound to that exact intent and request bodies; the current
Production leaf must pass the existing key/taxpayer/serial/time parser. The older
Compliance leaf is historical evidence at the retained Final request time, so
its later expiry does not by itself invalidate a current Production leaf.

The stable logical unit and first epoch mapping must already exist and validate;
this action cannot recreate missing history. It is restricted to NEW_EGS and
epoch1. A pending renewal or a later epoch cannot pass through it. The initial
chain must have no active slot, generated head/tail/attempt or previous activation;
its ICV must be text0 and PIH the established initial seed. No statement sets an
existing counter back to0.

Current owner/delegate identity inventory excludes copied material/declarations.
Known owner/delegate legacy counter aliases or counter references, another saved
registration for this owner, a native original, and saved Sales/POS UUID/ICV
evidence under this chain require review. Canonical source/counter/outbox tables
and InnoDB range semantics are required; missing schema is not treated as empty.
Incomplete outbox entries use authenticated headers because this schema has no
plain request-chain column. Unassigned stages hold; unrelated positively bound
requests do not silently become this new issuer's work. Closed outbox states
are a scheduling predicate only, not receipt/acceptance evidence. Independently,
this initial branch must have no earlier generated original or activation.
The local inventory does not attest that old binaries/external workers stopped.

## One commit and immutable activation custody

Two optional fields on the unit select its active epoch and track unit revision.
Two hidden read-only Long Text fields on the chain retain activation header and
ciphertext. The `egs-activation` domain binds site/namespace, logical-unit-header
hash, chain/unit/owner, certificate/key/epoch fingerprints, first epoch/unit
revision, chain activation revision, initial ICV/PIH, actor/UTC and reason hash.
The bounded reason is encrypted; it is never copied into diagnostics or a popup.

The unit selector/version and chain active-owner slot/proof advance in one owned
transaction with compare checks. A second-compare failure rolls both back. The
existing exact key/auth/certificate, source documents, financial data, initial
PIH and ICV are unchanged. No invoice, transport, queue publication or worker
operation occurs. The first normal allocator operation then uses ICV1.

Lost commit acknowledgment remains uncertain. Replay authenticates the saved
mapping and activation, returning the current generated counter without another
commit or proof. It never runs the initial empty-history checks as a reset and
does not rewrite a later head. Expired/changed current material still requires
review; replay is not a credential replacement mechanism.

## Actual generation/reservation adoption

Native DispatchStore's shared active admission floor now verifies the current
unit selector, both chain links, immutable unit capsule and per-chain activation
capsule. Active lookup, generation and attempt reservation all use it, including
recorded-chain capabilities. A bare active flag, missing pointer or corrupted
proof on a mapped unit cannot issue. Historical original/receipt custody does
not call this floor and remains readable for late evidence.

The earlier aca9cfe flat-registration exception has now been removed:
[NATIVE_ACTIVATION_ADMISSION.md](NATIVE_ACTIVATION_ADMISSION.md). Every native
issuing admission requires a unit and proof, even if all mapping fields are
empty. Historical custody remains readable; no unknown legacy unit is adopted.
The complete canonical runtime matrix still requires closure review.
Subsequent CSID epoch selection/activation needs its own retained
old/new transition and renewal-specific PIH rule; this initial capsule cannot
be relabelled as an old-counter reset.

The form starts no work on refresh, accepts no counter/approval flag, requires a
review reason and suppresses duplicate/stale/dirty/route-departed responses. A
retained activation proof hides the first-activation action even if that epoch
later becomes inactive. Display uses one Arabic/English aggregate; diagnostics
use static English codes and preserve uncertain-commit status.

## Qualification and limits

- 246 local cases across8 explicit suites passed in1.31s:
  `/tmp/zatca-axis2-initial-activation-local-release.log`.
- 318 private SQL cases across11 suites passed in42.33s:
  `/tmp/zatca-axis2-initial-activation-private-release.log`.
- After removal of an unused helper argument, all22 activation-private cases
  passed again in4.17s: `/tmp/zatca-axis2-initial-activation-private-focused-final.log`.
- Desk VM profiles passed32 initial-activation,30 renewal-preparation and36 saved
  history cases in English/Arabic:
  `/tmp/zatca-axis2-initial-activation-ui.log`,
  `/tmp/zatca-axis2-initial-activation-renewal-ui.log`,
  `/tmp/zatca-axis2-initial-activation-history-ui.log`.

New suites contain9 local/22 private cases. They exercise Company/device, first
stored generation at ICV1, replay after advancement, lost commit acknowledgment,
legacy/source/registration contradictions, current permissions, pending work,
expired material, proof/pointer loss, atomic rollback and foreign parent work.
A second physical connection/thread is refused at the same owner lock while the
first activation is in progress; one committed decision survives. Shared renewal
fixtures now use this actual service before applying their explicit synthetic
nonzero-history inputs. The first focused run expected the wrong exception class
for corrupt crypto; the corrected typed refusal passed without relaxing the guard.
One broader command named a nonexistent delivery suite; the offline guard rejected
it before execution and the reviewed existing-file selection was then used.

The stored-generation case qualifies the allocator/repository with synthetic
request bytes, not ERP financial/XML/SDK acceptance. Other selected canonical
runtime cases in that original selection included older flat fixtures. The later
admission bundle supplies synthetic authenticated unit/activation envelopes;
do not present either as a whole matrix of actual installed activation.
No real CA trust, GL/File/PDF, installed15/16,
authority or actual dummy-company acceptance is claimed. Manifest263 local/98
private, not run in full; fixed81 was not rerun. Financial/golden references and
original240 characterization91/117/32 are unchanged.

Workstream2 stays open: subsequent CSID epochs, remote renewal/Compliance/Final
coordinator adoption, complete legacy/fleet fencing, remaining publication and
whole-runtime closure still require authorized development. Installed operational
rollout, authentic SDK and actual dummy/pilot rehearsals remain external gates.
