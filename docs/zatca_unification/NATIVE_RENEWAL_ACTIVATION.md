# Local renewal activation and successive CSID epochs

The later [correction-family disposition](CORRECTED_DELIVERY_DISPOSITION.md)
allows verified rejections to close through accepted linked corrections. New
review bodies use V2 disposition evidence; outer proof/V1 compatibility remains.

Workstream 2 development, 2026-11-30. A saved positive renewal Final can now be
activated through one owned local transition. The source Renewal form adopts a
fixed identifier/reason POST. No authority request, installed site/schema/service,
actual dummy Company or real credential was used. The source service is not an
installed rollout or external-fleet attestation; workstream 2 remains open.

## Seed policy and evidence level

The development seed policy is `NEW_CSID_FIRST_DOCUMENT_V1`: an admitted new
Production CSID uses its own ICV series starting at 1, and its first document
uses the standard first-document PIH. Reimporting the same certificate, an OTP,
new key/CSR alone, Compliance certificate or projected FINAL_READY label cannot
establish a new series. The previous epoch is retained rather than reset.

This PIH policy is an implementation inference from three explicit premises:

- Renewal revokes the previous CSID and issues a new one: official Detailed
  Technical Guidelines v2, sections 3.2.2 and 3.3.5.
- ICV starts at 1 on a renewed CSID, and PIH sequence is maintained per CSID:
  the developer replies of 2024-11-06 and 2025-08-17.
- The XML Implementation Standard v1.2, BR-KSA-26, printed page 54, specifies the
  first-document PIH constant, also used by the existing initial-epoch code.

The PDFs do not contain a sentence explicitly saying that renewal resets PIH.
Do not cite that inferred conclusion as a direct PDF quotation or evidence of
remote acceptance. Exact primary links and the distinction are recorded in
[CSID_COUNTER_EPOCHS.md](CSID_COUNTER_EPOCHS.md). The literal published constant
is reused; no hash encoding, normal invoice amount or QR monetary policy changes.

## Admission and atomic transition

Current Manager, native rollout, saved owner read/write and Company/renewal/
old-chain/unit/candidate read permissions precede private pending custody.
The owner marker, taxpayer, full serial, configuration, environment and base
route must match. A direct retained PATCH200 and a retained428 plus exact positive
Compliance set/Final POST use their existing candidate verifiers. Compliance
validity is evaluated at the saved Final request time; the Production leaf must
be valid currently. No caller-supplied completed/drained/reset flag exists.

Under the same owner and old-chain locks, a current native delivery census opens
exact originals and every attempt, plus all authenticated queued headers. Range
isolation and transactional engines are checked. Every native original must have
matching acceptance or an explicitly closed verified correction disposition;
every known attempt needs a retained response, and all relevant
queued work must be terminal. Missing ledger coverage, orphan/unattributed work,
legacy counters, another material-backed identity declaration or current source
permission loss holds. A mutable invoice success label cannot fill missing
receipt custody. All read pages remain locked through the local transition;
there is no HTTP or lock release window between census and CAS.

One transaction performs five checked writes:

1. Deactivate the previous epoch's active slot, preserving its generated head,
   certificate fingerprints, originals, requests, receipts and renewal hold.
2. Activate the already registered successor at ICV 0 and first-document PIH,
   retaining its separate encrypted activation proof. Its allocator next uses 1.
3. Move the logical unit selector and increment its epoch/version by one.
4. Project the exact retained new private key/CSR/Production certificate and
   authorization onto the same credential owner. Preserve configuration; clear
   obsolete aliases that actually exist in that owner's schema. Generic signing
   certificate aliases consistently contain the Production leaf; the428 branch
   retains separate Compliance authentication/request ID and immutable receipt
   custody. Foreign optional aliases need not have columns; unmapped populated
   material and missing required native primary columns hold. The native owner
   marker selects the successor.
5. Close the renewal as ACTIVATED_LOCAL and clear its unique pending-owner slot.

Readback validates the new active proof and exact saved projection before commit.
Any intermediate failure rolls back all five changes. Lost commit acknowledgment
does not open a new series: explicit replay verifies the same active transition
and preserves its advanced head. An old transition cannot reactivate a predecessor
after a newer successor is selected.

## Proof and repeated renewal

The immutable candidate registration remains unchanged, including its deferred
seed declaration at registration time. Activation has a separate 27-field proof
and `egs-renewal-activation` cipher domain in the existing activation columns.
It binds the unit/registration/preparation/previous activation digests, previous
head/revision, new certificate and projected material digests, local delivery
census, reason, actor, UTC time and explicit seed policy.

The common native issuing floor now distinguishes initial and renewed proofs.
Initial proof/envelope formats are unchanged. Renewed admission authenticates
the current unit, transition, registration, closed renewal reference and immediate
predecessor's retained activation/head. This has constant lineage depth; it does not reparse all prior
certificates or traverse the complete epoch history on each invoice.

Closed renewal history verifies the activation capsule without reopening prior
private keys. A later preparation can reserve the pending slot again under the
same logical unit; each admitted new CSID retains a new predecessor-linked chain
and distinct certificate slot. The read-only native readiness report now also
understands zero-origin renewed epochs and checks their activation proof. Its
`drain_verified` remains false: local native custody is not an external fleet
attestation or a Root PATCH sending grant.

The form prompts for a reason and explicit confirmation. Dirty/changed records,
route/refresh changes, candidate substitution and stale responses are discarded.
One translated message is displayed; bounded static English diagnostics are
logged. Refresh never activates, creates an invoice or sends a request.

## Initial Final projection uses the same alias rule

The shared native enrollment `_writes` now also writes the Production leaf to
both generic device certificate aliases. Previously its Final projection could
leave the Compliance leaf in `custom_certficate` and the Production leaf in
`custom_certificate`; the existing strict alias reader then refused signing or
Debug despite a valid Production token. The reader remains strict. The writer
now supplies consistent fields, while Compliance remains bound to its exact
retained response and separate authentication rather than the generic field.
Company already used this generic-field replacement policy.

Two initial Company/device tests and all six renewal functionality/owner cases
exercise the existing `_certificate_for_owner` reader and real CredentialSnapshot
constructor after Final/activation. This is material selection/key binding,
not full invoice/SDK acceptance. Existing conflicting saved Final projections
hold for review; no migration or historical field repair is attempted. Unmarked
legacy enrollment writers and all financial/signature-hash algorithms are unchanged.

## Qualification and limits

Exact qualification counts/logs are recorded in STATUS.md. Private tests use
synthetic enrollment/certificates/framework and metadata XML, and a fixture-owned
TCP-off Unix SQL server. They exercise actual owned activation, separate physical
connection contention, Company/device owners, direct200 and three/six-step428
Final admission, first ICV, replay after advancement, immutable old originals,
multiple renewal epochs, each CAS rollback, lost commit acknowledgment, old
unknown/technical/rejected/unsent work, current ACL and tampered lineage. Two
schema cases physically drop foreign optional owner columns and restore them
inside fixture SQL; required native primary columns remain. This is not an
installed schema migration or proof that every raw legacy schema meets the
existing native enrollment prerequisites.

Uncorrected, unknown or inconsistent rejection/correction families remain held.
The subsequently adopted disposition is linked above; it changes no original's
own acceptance/status and does not relax the other activation gates.
Full legacy/archived continuity, shared linked-owner inventory, stopped external
issuer fleet, Root PATCH coordinator, all publication/old-print consumers and
the complete Sales/POS/Debug/runtime matrix remain open. No synthetic test proves
SDK, CA-trust, installed ERPNext15/16 or authority acceptance. Installed/dummy
rehearsals and actual authority sending remain separately gated; this bundle
does not authorize any of them. Original financial/golden references are unchanged.

The shared owned delivery admission now lives in `renewal_delivery.py` and is
also required by the internal [root renewal coordinator](NATIVE_RENEWAL_REQUEST.md)
before reservation and immediately before transport. Its V2 decisions/evidence
are unchanged. This does not close installed/legacy fleet or public-sender gates.
