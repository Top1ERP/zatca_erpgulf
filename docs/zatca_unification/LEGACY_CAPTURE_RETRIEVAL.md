# Captured legacy XML retrieval — 2026-12-05

Workstream2 remains active. This increment adopts a real saved-chain form and
authenticated GET consumer for encrypted captured legacy XML. It does not
activate an issuer, send a request, migrate a tenant or establish acceptance.

## Problem and resulting behavior

The saved history actions intentionally accept only unchanged inactive review
proposals. Reusing them after activation is therefore invalid. Meanwhile an
original File's bytes/path can disappear even though the encrypted captured
page still holds the exact original bytes. There was no fixed operator download
for this evidence after local activation or supersession.

`legacy_archive.read_captured_xml` reads the existing capture under one owned
transaction. The new **Download Captured Legacy XML** chain-form action names
the Sales/POS source and the actual File explicitly. The protected GET returns
only that captured File's exact bytes. Inactive, active and superseded
`LEGACY_REVIEWED` chains use the same read path. No new table, cipher format,
background task, source field or server setting is introduced.

## Read boundaries

- Require System Manager and current Chain/Company/root Source/root private File
  READ before opening the registration's private root XML/reason. Compare the
  source's current UUID, positive ICV, Company and raw issuing unit to the root
  locator and the authenticated registration. Require target Source/private File
  READ and their current attachment/Company/unit bindings too.
- Read the recorded chain directly, without active-chain selection. No current
  credential owner WRITE, key parsing, signing material, live Company phase,
  rollout flag, Unit selector, allocator approval or complete-history audit is
  required for this diagnostic download. These are not issuance capabilities.
- Authenticate the existing capture head and page index. Select the unique
  numeric containing page with `after < ICV <= through`, using DECIMAL(65,0) for
  canonical counters of at most64 digits. This avoids floats and excludes the
  repeated boundary record in the following page. Reject missing/ambiguous,
  out-of-head or index-conflicting pages.
- Require page READ, then use the existing `HistoryCaptureStore.opened`. Its
  access manifest checks current READ and exact bindings on **every Source and
  File in that page** before decrypting the grouped XML body. Selecting one File
  does not bypass sibling permissions. Its declaration/manifest/cipher checks
  remain intact. This is not a fresh full-history traversal or crypto/SDK audit.
- Select exactly one nonboundary record and the explicit captured File ID.
  Preserve declaration, encoding and every XML byte. Never read a current File
  path, infer an original/cleared variant, sign again or rebuild from ERP data.
  Source and File records must still exist and be readable; missing records or
  changed UUID/ICV/unit/Company/attachment bindings hold rather than bypass ACL.

Cancelled saved sources can be inspected while their recorded slot remains
intact. Current monetary/status edits do not turn this diagnostic evidence into
a financial-match or acceptance assertion. In particular a mutable `REPORTED`
field is ignored. There is no `accepted` or fiscal-publication capability in the
returned nonserializable in-memory artifact. Original registration root XML and
other page members are never exported by this selection.

The operation performs no commit, File insertion, source save, counter/PIH/status
projection or HTTP transport. The existing owned transaction rejects foreign
pending writes/callbacks before taking ownership and leaves them intact.
Opaque review UUID/content-digest filenames and the shared private/no-store/
nosniff response helper avoid injecting invoice/File names into HTTP headers.
No guessed HTTP charset contradicts a preserved XML declaration.

The form opens only an explicit download. Refresh does not retrieve evidence.
Dirty/stale forms, route/document/version/kind changes and invalid selections
cannot launch it. File lookup is filtered by current private attachment binding;
the server repeats all authorization independently. English labels and one
aggregated error have Arabic catalog entries. Stored diagnostics contain static
English codes, with private exception context suppressed in the public error.

## Counter policy is unchanged

The developer-community clarification independently rechecked2026-12-05 says a
new CSID, including renewal/replacement, starts its own ICV at1:
[renewal/revocation reply](https://zatca1.discourse.group/t/invoice-counter-value-reset/659/5),
[per-CSID sequence clarification](https://zatca1.discourse.group/t/onboarding-an-egs-multiple-times/6151).
The existing new-CSID epoch keeps an internal unissued head0 so the first
generation obtains1. Importing the **same certificate's** reviewed legacy headN
instead continues atN+1. Neither path rewinds the old ledger or commercial
invoice numbering. Retrieval changes neither path.

## Qualification and remaining limits

New local tests cover identifier rejection before storage, exact-byte UTF16
response with no guessed charset, nonserializability, opaque filenames, restored
message ownership, translated errors and static diagnostics even when logging
fails. The synthetic Desk VM exercises both languages, inactive/active/
superseded forms, encoded identifiers/private File filters and stale-form guards.

New private SQL tests use actual signed/captured legacy review and owned
activation services with synthetic CA/framework/metadata/amount inputs. They
exercise Company/device/shared ownership and Sales/POS before/after activation,
missing original and root XML files, invalid current keys/disabled rollout/
Phase1 settings,65 sources across the actual64-source page boundary,10 current
ACL refusals,12 current resource-binding refusals,5 custody corruptions,
supersession, cancelled/status/financial drift, audit/Unit/allocator independence
and foreign pending writes/callbacks. No accepted receipt is fabricated.

Final release selections and log evidence are recorded in STATUS.md. Tests are
explicitly allowlisted and run with mandatory offline guards; private MariaDB
uses only fixture-owned temporary directories, `--no-defaults`, TCP disabled and
a private Unix socket. No installed ERP15/16 or fictional Company acceptance
is claimed. New local/private manifest entries are not a full-manifest run.

This closes the missing diagnostic archive consumer, **not normal historical
fiscal publication**. Captured pages do not contain a full immutable ERP fiscal
generation snapshot or authoritative accepted clearance/reporting receipts.
Those, old pending/unknown delivery disposition, full legacy-origin renewal,
controlled fleet/in-flight adoption and whole publication/runtime coverage
remain workstream2 work. Installed engines, official SDK and separately approved
fictional-company acceptance retain their later gates. The financial240
91-identical/117-review/32-blocked golden remains unchanged.
