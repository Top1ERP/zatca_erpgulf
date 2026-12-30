# Native later reconciliation and recorded receipt attribution

Workstream3 remains active. This package addresses a diagnosed native receipt
history: `reconcile_against_document` saves appended references and rebuilds PLE
without rewriting the original ordinary Payment Entry GL. A strict comparison
of today's reference links to the older GL links therefore cannot describe all
legitimate native receipts.

## Native reproduction and intended behavior change

Both pinned native15/16 callers run with their actual modification guards,
reference update, amount recalculation, PLE deletion/rebuild and outstanding
services on owned SQL. The original GL is retained byte-for-byte. The new
`payment_reconciliation_native_oracle.json` pins complete caller/helper bodies
and whole source files; it does not replace the earlier financial/source oracles.
The private import binding supplies the selected native GL rounding dependency
without mutating its installed module or process-wide imports.

The reproduction establishes two old failures:

- An initially unallocated receipt has no nonzero original-invoice GL link.
  Discovery from GL alone misses its later native PLE allocation entirely.
- A receipt initially allocating10, then reconciling another5 to the same
  original, retains its old GL allocation10. Today's saved references and PLE
  contain15. The old reader rejects it as `advance_payment_reference_ledger`.

Discovery now locks current nonzero original-reference PLE as well as GL and
deduplicates voucher identities. All-zero reference rows are not cash evidence;
base-only exchange and nonzero account/transaction witnesses remain discoverable.
This also prevents an unmerged zero original reference or fee-only receipt from
being classified as original cash.

The intended monetary behavior is new admission of verified later allocation,
not modification of issued invoice values. Only the original's current15 enters
its funding budget; the receipt's unallocated balance and any Dunning fee remain
outside it. Stable direct-receipt declarations and their prior strict reader are
retained when GL and PLE already match.

## Proper-prefix proof, not a blanket mismatch exception

The initial runtime contract covers Receive receipts whose invoice, party and
bank account units are the Company currency, ordinary party accounts and unchanged
recorded dimensions/date. Current saved positive references must preserve an
ordered proper prefix that exactly explains the older GL invoice allocations.
Removed/reordered/unknown reference history does not qualify automatically.

Complete actual GL and current PLE must retain the same Company/customer/account,
date, dimension and monetary totals. Every physical side and all currency units
are checked. The current saved header, references, bank, own credit, optional
declared fee roles and exact GL-to-PLE view are then proved by the existing
ordinary observer. The view exists only in memory. It does not retarget, cancel,
repair or insert a historical GL row.

The old allocation-prefix proof matters: compensated edits moving an amount
between old original and own-credit GL rows cannot pass merely because their
whole voucher stays balanced. Current PLE edits must also match every current
saved allocation and complete bank budget, not just an aggregate customer sum.
Source GL and current PLE declarations are retained with the collection.

The current outstanding comparison consumes that same freshly proved receipt
attribution for the affected voucher keys. All other vouchers retain strict
GL/PLE equality. This closes the independently reproduced later finalizer failure
`advance_outstanding_projection_changed` without changing the historical GL.

## Joined settlement and consumer evidence

The joined native control performs the later reconciliation, consumes115 fiscal
advance on a new final and transfers only the original's current receipt cash.
The original closes to0 and the final retains230 minus that cash due. Both
version pins, initially unallocated/partly allocated receipts, optional fees and
merged/unmerged GL execute. Receipt GL and financial XML fragments stay exact.

The actual permission-scoped receivable report reads the native current PLE and
keeps the added original payment visible. The test supplies only declared field/
dimension, invoice/CRM metadata and permission services; report money, predicates,
classification and SQL execute. Its read changes neither GL nor PLE.

A later native reconciliation after a partial final adds3 to the same receipt's
earlier5. The next final consumes only the new3, retaining the already posted5
on the preceding final. Actual original/preceding/current outstanding stays
0/225/227 after the final fiscal allocation. The original receipt GL and current
financial XML remain exact. Current zero original-reference and fee-only
counterlegs are also independently excluded from cash discovery.

```mermaid
flowchart TD
  A[Nonzero original GL and current PLE discovery] --> B[Locked receipt, complete GL and active PLE]
  B --> C{Reference shapes match}
  C -->|yes| D[Existing ordinary or separate observer]
  C -->|no| E[Proper saved prefix, same units, date and dimensions]
  E --> F[Read-only current attribution view]
  F --> D
  D --> G[Original-only cash resource budget]
  D --> H[Same proved attribution for outstanding comparison]
```

## Boundaries still open

The recorded ordinary foreign-AR/native own-credit recalc follow-up is qualified
in [FOREIGN_RECONCILED_RECEIPTS.md](FOREIGN_RECONCILED_RECEIPTS.md). It proves
the retained and current frames independently; it does not equate their raw
account totals or extend fiscal resources beyond cents.

Missing or unsupported mixed currency vectors,
Pay/reverse/removed or reordered reference history, changed reconciliation
dimensions/date, separate-account later reconciliation, linked FX journal
creation and full write-off reconciliation still require their source contracts.
The append-only same-unit proof does not authorize these cases or guess a
missing vector. Ordinary direct foreign/fee/FX and separate-account contracts
from prior packages remain available through their existing readers.

Complete historical/repost/recovery, wider financial requirements and all
Workstream3 exit conditions remain active. This is native source/owned-SQL
qualification, not an installed save/submit/reconcile/cancel lifecycle, provider
authenticity or authority acceptance. ORM get/filter/append/save, field precision,
existing master/contact defaults and metadata remain explicit services.

No live source/site/schema/configuration/service, installed/dummy Company,
authority request, SDK/scanner, deployment or adoption action occurs. All SQL
is fixture-owned, TCP-disabled and uses registered private Unix sockets under
the mandatory offline guard. Workstream3 remains open.

## Verification

The initial four source cases reproduce the real GL-only discovery miss and
reference mismatch in both versions after completing the normal precision/
query-function services and running native merge/zero-row filtering. Corrected
funding plus final-outstanding integration passes16 joined cases in20.66s.
The expanded funding/negative selection passes44 in46.36s. Four added report
controls bring the focused selection to48, passing in52.88s.

The final affected local selection passes540 in90.52s. Source-test metadata corrections
matched native child-precision signatures, supplied native16 `get_precision`/
`Round`, and preserved the report's declared dimension service. An intermediate
test-edit placement error was corrected without changing runtime math or expected
positive results. Final zero-reference/cumulative and broader regression evidence
is recorded after terminal completion; overlapping runs are not additive. The
final focused selection passes54 in56.96s after adding four zero-reference/fee-
only and two cumulative-after-partial-final controls. The broad regression also
rechecks the preceding final's unchanged225 stored/native outstanding.

The first broad regression passes785 with two diagnostic-only mismatches: the
old custom-dimension conflict still rejects, but its code became the native
projection's origin error. A positive allocated-total increment now gates the
new proof, preserving the previous strict reader/diagnostic when nothing was
appended. The initial compatibility rerun exposed a local quantity-reader name
shadow; its import alias was corrected. Direct matched Company-unit raw own
credit also receives a physical-SQL regression so the attribution probe cannot
reintroduce fiscal-cent coercion. The final affected compatibility selection
passes270 in187.47s:54 new reconciliation controls,125 ordinary receipts,
18 native-unit controls including two new Company-unit legacy quantity cases,
and73 outstanding-refresh controls. The other broad lanes are unchanged by
the allocation-increment gate and direct quantity-reader alias. These runs
overlap and must not be added.

Two fast local matched-receipt controls also bind the no-projection precision
boundary, so a quantity-reader alias regression is caught before SQL replay.
Registration is317 local/170 private/1 UI. Fixed81 and unchanged UI VM were not
rerun. Changed Python parsing/diff checks, five immutable financial and read-only
live HEAD/dirty/address/signature witnesses match. Workstream3 remains active;
this evidence does not establish installed or external acceptance.
