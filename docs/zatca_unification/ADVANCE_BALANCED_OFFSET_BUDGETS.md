# Balanced fractional offsets and verified CC rounding residues

Follow-up: [ADVANCE_WRITEOFF_IDENTITY.md](ADVANCE_WRITEOFF_IDENTITY.md) adds
pre-destructive financial identity checks, uncached shared Account/Company
locks and repeated-reference historical rebinding. Remaining custom reference
migration and settings serialization are explicitly separate.

Workstream3 remains active. This package addresses fractional offset slices and
recorded multiple-counterleg replay left open by20ae148. It deliberately changes
some generated dimension/CC detail amounts, with the original source budgets
preserved. These are development changes pending financial/adoption review; no
live application, tenant, dummy Company or authority operation is authorized.

## Exact margins, not repeated independent rounding

Native dimension offsets propose the same equal split of each original Company
amount over all configured axes. A359.19 SAR source split over two axes produces
179.595 on each. Repeated field rounding can lose the exact original budget.
The preceding DEV package held that unrepresentable result.

The new pure handoff first verifies every observed native offset intermediate
against that native equal-split calculation, and verifies its account, currency,
party/reference clearing and metadata provenance. Those raw float intermediates
are observations, not the monetary budget. Amounts come from the exact recorded
source values and the actual native field quantum.

The shared `apportion_rows` allocator consumes prescribed column capacities
without changing either row or column totals. Both credit and debit sources
consume the same balanced aggregate axis targets. Many one-cent rows therefore
alternate across available axes instead of sending every tie to the first axis.
Observed account/remark signatures supply a deterministic axis tie order; source
row order breaks source ties. This is allocation within the configured native
axes, not selection of a different account, invoice, tax or current FX rate.

Company amounts and transaction amounts each conserve their own source/axis
budgets. Local offset account amounts equal Company amounts. Multiple positive
and negative sources use the same margins, so there is no special last row that
can absorb an unexplained difference. Zero movements are removed before native
account validation/merge and persistence; no zero-value GL/PLE leg is fabricated.

| Source budget | Native intermediate | New representable slices | Preserved total |
| --- | --- | --- | --- |
|359.19 SAR across two axes |179.595 /179.595 |179.60 /179.59 |359.19 |
|Two credit sources of0.01 in another transaction unit |Repeated first-axis tie |Aggregate0.01 /0.01 across the axes |0.02 |
|One cent across two axes |0.005 /0.005 |0.01 /0.00; zero movement omitted |0.01 |

## Native CC arithmetic remains the admission evidence

The runtime observes the actual dated cost-center allocation returned inside
the native distributor. It records that metadata for the exact tagged source
without a second query or a vendor/global patch. Each actual native four-field
slice must match the installed native rounding helper and those percentages.
The declared percentages must total100; altered slices and invalid metadata
remain review errors, not candidates for normalization.

Already-conserved native Company/account slices are kept exactly, including
Banker's rounding choices. Only a proved native field-rounding residue is
apportioned from that source's exact budget using the existing scalar kernel.
For example, the native Commercial50%/50% proposals179.60 +179.60 for359.19
become179.60 +179.59. Account units are independently conserved; transaction
units then follow their recorded Company/account/third-currency identity.
No new rounding-account or VAT movement closes this difference.

This extends20ae148's transaction-only correction with a deliberately bounded
Company/account **detail** correction when the native slices fail conservation.
It does not rewrite original issued invoice totals, fiscal/principal GL entries,
tax ledger, invoice XML/QR, exchange rate or immutable240-case baseline/review.
Native PLE outstanding/status updates still execute for the actual write-off.
The precise
before/after detail change is part of required financial adoption review.

## Recorded multiple-counterleg scope

The current native draft builder/balance action still creates its one checked
counter-account. This package does not weaken draft validation to accept extra
unattributed rows. For existing recorded journals, historical replay can use
several native debit/credit counterpart rows: each original row and each axis
conserves all its relevant budgets. The fixture posts that historical data with
the pinned original native builder/core, then exercises both native repost
modes through the actual DEV history and worker adapters.

Whole historical source amounts remain the authority; current outstanding is
already zero in these controls. Native period/freeze/budget policy, source ACL,
history capture and native/caller transaction ownership remain in place. The
post-processing and materialized GL checks still verify both recorded totals
and the exact planned dimension distribution.

## Evidence and remaining scope

Controls cover ERP15 and pinned-source ERP16, Commercial and Banker's native
rounding helpers, merge on/off, one/two axes, multiple recorded counterpart
accounts, one-cent movements, unknown altered native slices, source/axis matrix
conservation at precisions0..9 and the existing recorded-history/worker routes.
The prior404 default-cent scalar comparisons remain unchanged; the new matrix
uses the same scalar allocator, not a replacement of its legacy behavior.

Final verification:169 private cases pass in142.32s (88 distribution/rounding/
historical-multiple-counterleg cases,44 recorded-history cases and37 native-job
cases). Local412 pass in30.14s across exact allocation, prior scalar comparisons,
affected ledger/settlement/balance/reversal budgets, native controller/binding and
offline guard contracts. The first broad private run exposed two one-cent merge
failures; removal of proved zero slices before merge is covered by the final
passing merge-on/off controls. Earlier/focused runs overlap and are not added.
Registration311 local/161 private/1 UI remains explicit. Fixed81 and unchanged
UI VM were not rerun. Immutable financial witnesses and live source HEAD/address/
signature/dirty witnesses match. Development remains isolated.

The available Frappe15 helper/ORM/common-metadata/policy services remain declared
fixture seams. v16 is source-only; installed ERP16/Frappe16 rounding, actual GL
Document lifecycle, locks and worker behavior still require their separate
acceptance stage. No installed or authority acceptance follows from these tests.

Unattributed fractional history, previously posted rounding-account/offset
contamination, foreign-currency offset accounts and arbitrary custom journals
still need explicit source/custody and monetary policy. Changed references,
accounts/finance books, concurrent settings serialization, funding attribution,
linked FX, Dunning conversion/history and the wider Workstream3 requirements
remain open. No Workstream4 transition or adoption approval is implied.
