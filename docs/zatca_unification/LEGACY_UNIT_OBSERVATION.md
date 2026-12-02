# Inactive legacy EGS identity observation

Workstream2 development, 2026-12-02. This is a preparatory identity binding in
the isolated development source. It is not legacy activation or release closure.

## Why a separate origin is necessary

An existing certificate with generated history is not a new enrollment. Its
observed ICV/PIH must survive migration to the native custody path. The current
legacy service retains a positive generated tail and its exact original XML;
it does not possess the historical enrollment request and Final-CSID receipt.
Using the initial-enrollment Unit contract would require inventing those facts.

The new `LEGACY_REVIEW_V1` origin therefore has its own exact header, cipher
domain `egs-legacy-unit`, and body discriminator. It shares the existing logical
Unit table and unique owner/environment, declared EGS identity and first retained
certificate indexes. The first observed review UUID identifies the Unit; it is
not a claim that the observed invoice was the certificate's first document.
There is no initial Final attempt, initial receipt hash or invented CSR intent.
The initial enrollment validator still rejects this origin, and the legacy
validator rejects initial enrollment headers. Valid initial header bytes and
the financial/signing algorithms are unchanged.

The identity key comes from the actual current certificate's unambiguous
taxpayer and full DirectoryName surname/EGS serial claims. Missing identity is
a hold; owner names, token spelling, human invoice numbers and the raw legacy
unit fingerprint are not substitutes. These claims are local observations,
not CA trust, revocation or proof of complete remote history.

## Owned operation and retained facts

`review_legacy_registration(..., legacy_unit_mapping=True)` is an internal
operation on one explicitly identified, unchanged saved review at cursor0.
The existing service rechecks saved System Manager/source/Company/counter/File
access, selected credential-owner read/write, current route and material,
the exact saved XML, counter/tail uniqueness and current source observations.
It cannot capture/audit/supersede and bind in the same command. The boolean
chooses an operation; it supplies no approval, counter seed or activation proof.
There is no new whitelist, form action, hook, worker entry or API invocation.

The Unit retains the first observed positive ICV, PIH, source Company, selected
credential owner, environment, certificate/key fingerprints, declared identity,
literal legacy unit/counter, root review evidence hash, actor and UTC time.
For a linked Company credential, the source Company remains the operational
Company; it is not silently replaced by the linked credential owner's name.

The insert and a new root-only `legacy_unit_observation_id` locator are committed
atomically. The locator is nullable, unique, hidden, read-only Data with no-copy
semantics in the development Chain DocType. It is separate from native ownership
and activation. The operation checks its actual nullable string capacity and
unprefixed single-column unique index; it cannot repair a missing migration.
No installed schema or working-site migration was performed.

The immutable root locator deliberately does not increment the review's lifecycle
version: the current inactive proposal stays version0 and can later be explicitly
superseded by the existing review service. That service closes its old slot at
version1 and retains the locator/header/cipher/head. The initial observation
uses a conditional null-to-ID write with exactly-one-row verification.

| Record | After observation |
| --- | --- |
| Legacy counter and source invoice | Existing values unchanged; counter remains active |
| Review Chain | Existing positive head retained; root observation locator recorded |
| Native Chain links/epoch/activation | Unassigned; no new native ownership |
| Logical Unit | Inactive, selector null, version0, distinct authenticated legacy origin |
| Onboarding/Final requests and receipts | No new records |
| Credential projections | Unchanged |

## Recovery and supersession

Replay authenticates both the retained header/cipher and their physical indexes;
it changes neither Unit nor head and performs no additional commit. Lost commit
acknowledgment is recovered by the same exact observation. A failed locator write
rolls back both insert and locator. Missing Unit with a retained locator, missing
locator with a retained Unit, altered indexes/custody/selectors, partial native
links and conflicting identities hold rather than reconstructing records.

A later same-certificate saved review may reuse the Unit only by following
authenticated supersession links to its original observation. The walk checks
current saved permissions before each private review payload, inactive states,
closed/current review slots, unchanged owner/source Company/environment/material/
route/unit/counter, and nondecreasing observed ICV. Equal ICV requires equal PIH.
It does not replace the first observation with the latest tail. The walk is
bounded to64 links and32MiB of decrypted XML observations; a limit holds rather
than shortening the lineage or rebasing the identity. Before first creation,
the same traversal detects an older root locator whose Unit went missing.

This verifies observation lineage, not every intervening fiscal document or
the full cryptographic PIH history; captured history/audit is separate. A key,
certificate, declared identity or counter transition requires its own reviewed
history/epoch treatment. Missing earlier saved File records or changed permissions remain
operator review conditions. No guessed maximum or reset field is introduced.

The staging observation does not add `native_unit_id` or mark active ownership;
the existing negative material registry therefore does not prematurely disable
ordinary legacy issuance. Initial native activation/proof admission still rejects
the staged legacy proposal. An inactive mapping is not a fleet fence or dispatch
capability and cannot authorize a Root PATCH request.

## Qualification and remaining closure

Focused source/custody qualification uses synthetic certificate/ERP metadata,
temporary private XML files and fixture-owned Unix-only MariaDB with all HTTP
intercepted/denied. It covers Company/device/linked owners, Sales/POS, exact
large counters, encrypted origin separation, repeat/lost acknowledgment/rollback,
current permissions, missing/tampered state, actual newly signed later tails,
decreasing-head refusal, old File access, bounded walks and a second connection's
Unit lock. A separate case checks that the legacy active counter remains readable
and staged identity is neither registered native material nor an active epoch.

Final qualification:498 local cases across17 suites in2.25s;636 private cases
across25 suites in165.85s;fixed81 issuer-binding profile20,751 cases in118.04s.
Log paths are recorded in STATUS.md. The
earlier focused55 private cases and126 local cases overlap those selections.
The initial private fixture reused a declared serial across independent fresh
owners; the actual alias guard correctly held those cases. The fixture now
assigns each independent issuer a fresh serial as well as a fresh key. Subsequent
fixture assertions were corrected for the driver's empty tuple and the counter
helper's exact integer return. No application guard was weakened.

This component does not close legacy activation, retired counters, stopped
workers, full issuer-history coverage, renewed legacy-unit adoption, linked-owner
renewal routing, publication/whole-runtime adoption or workstream2. The next
handoff must authenticate the saved observation, current reviewed/audited head,
and an owned legacy-writer/fleet boundary before atomically enabling native
issuance at the preserved head. It must not use a read-only readiness result or
caller-supplied drained/approved flag as that capability. Repeated certificate
import must continue the same ledger; a separately evidenced new Production
CSID starts its own ICV1 epoch without modifying this historical observation.

The next preparatory component now provides an owned reversible allocator pause
at the unchanged current review, requiring an already saved Unit and retaining
separate pause/resume proofs plus a root reference. It changes no position and
is not a transport/fleet grant:
[LEGACY_ALLOCATION_HOLD.md](LEGACY_ALLOCATION_HOLD.md).

Installed ERPNext15/16, actual dummy-company, GL/File/PDF and pinned official SDK
acceptance remain separate gates. There was no authority request, live-site
change, service restart, counter reset, invoice repair or golden rebaseline.
The original financial240 classification91/117/32 remains unchanged.
