# Write-off distribution, dimension custody and native precision

Follow-up: [ADVANCE_BALANCED_OFFSET_BUDGETS.md](ADVANCE_BALANCED_OFFSET_BUDGETS.md)
implements bounded fractional offset/CC residue conservation and recorded
multiple-counterleg replay. The initial20ae148 evidence below remains valid;
its unrepresentable-offset hold is replaced only for the newly proved sources.

Workstream3 remains active. This package joins fresh write-offs and historical
repost to the native cost-center/dimension pipeline, preserving recorded money
and actual native Company/account slices. It adds no invoice/QR/XML change,
database field, authority request, current FX lookup or alternative posting
engine. It does not approve the deliberate transaction-field changes below.

## Reproduced native gap and explicit monetary changes

The pinned native cost-center distributor rounds/splits debit, credit and the
two account-currency amounts. Its copied transaction amounts are not split.
Consequently, a359.19 SAR source transaction amount can appear on both native
40%/60% slices, totaling718.38 rather than359.19. A balanced whole journal alone
does not reveal this reference-level error. Native dimension offset creation
also copies the original transaction side while reversing the Company side.

The DEV handoff now changes **only transaction debit/credit shares** after the
actual native four-field distribution. Company and account amounts, native cost
centers, project, reference and active dimension metadata remain native. A
temporary server-owned source ordinal attributes each native copy and is removed
before merge, PLE or GL insertion. A private callable binding selects that seam;
no native module/global/import or vendor source is patched.

| Case | Previous native transaction fields | New transaction fields | Company/account fields |
| --- | --- | --- | --- |
|359.19 SAR,40%/60% CC |359.19 +359.19 =718.38 |143.68 +215.51 =359.19 |Identical to native |
|Company-currency dimension offset |Copied original transaction side |Opposite side, matching actual native offset base |Identical to native |
|Previously stored foreign/account unit |Unsplit copied amount on CC children |Actual native account shares when the units coincide |Identical to native |
|Recorded third transaction unit |Unsplit copied amount |Largest-remainder shares of the recorded total, weighted by native base slices |Identical to native |

These are intentional corrections to write-off GL transaction fields. They are
not a restatement of the immutable240-case financial baseline or its review CSV,
and they do not establish adoption approval. Independent native before/after
controls compare all four Company/account fields, identities and dimensions
with both native merge settings; they also expose the718.38→359.19 difference.
Original fiscal invoice GL and tax remain unchanged in the owned controls.

## Shared exact allocation and source admission

The existing pure `apportion_money` kernel accepts an explicit native field
quantum from1 through1e-9; its default stays0.01. A pinned pre-change copy from
0b88195 supplies404 independent default-cent comparisons. Existing ledger-budget
tests continue to exercise their original cent behavior. This is a shared
allocator extension, not a second transaction rounding algorithm.

Company-currency transaction units must have rate1 and equal Company amounts.
When transaction/account currencies coincide, their saved amounts must agree.
Other recorded units use the exact saved transaction total and the actual native
base-slice weights, with no market/invoice rate reconstruction. All source and
slice proofs complete before transaction fields are updated. Native base/account
drift or amounts unrepresentable at the configured field precision require one
review, never a new tax/rounding adjustment or movement to another invoice.

Native offset legs retain their actual Company/account amounts and local
offset-account identity. Per-axis transaction shares are opposite entries, using
the native write-off's single debit counterleg to close the exact credit-source
shares. Both each source and each offset account conserve their recorded total.
Unattributed metadata changes, source-tag collisions, unsupported offset account
units and unknown source shape hold before posting.

The final native process/merge result is checked before PLE creation, including
native zero-row filtering. Actual GL is checked after posting against both the
source totals and the exact distributed plan by account/reference, finance book,
cost center, project, voucher detail and active dimensions. A failure remains
inside native/caller transaction rollback. Cancellation still reverses the
actual stored six amounts; it does not redistribute through current settings.

## Historical dimension and precision settings

Repost reads current dimension declarations independently of the native dimension
cache and checks stored frame columns against current GL metadata. Populated
disabled dimensions, deleted/unknown populated columns and stale active-dimension
cache require review. Standard optional Frappe collaboration fields are not
mistaken for removed dimensions. Empty retired fields alone do not block replay.

Current cost-center destinations and representable precision changes follow the
native explicit repost. Aggregate Company/account/transaction totals stay fixed;
detail slices may change with the chosen settings. For example:

| Source359.19 SAR,40%/60% |CC-A |CC-B |Total |
| --- | --- | --- | --- |
|Precision2 |143.68 |215.51 |359.19 |
|Precision3 or4 |143.676 |215.514 |359.19 |

This detail change is explicit for financial review. Reducing precision so saved
amounts cannot be represented holds without repricing them. Native two-axis
offsets can create a half-cent Company/account slice at precision2; this package
does not repair that four-field native result. Representable precision3 cases
are qualified separately. A full policy for those fractional native offsets
remains engineering work, not an accepted workaround.

## Evidence boundary and remaining work

The source oracle pins complete native GL files and unchanged offset/metadata
helper excerpts from the same ERPNext15/16 commits as the worker package. Owned
Unix SQL holds actual dimension declarations, offset-account settings and dated
cost-center percentages. Native lookup/distribution/offset/merge/GL/PLE bodies
execute; ORM/common-field metadata and native policy services remain declared
fixture seams. v16 is source-only with Frappe15 helper/validation services, not
an installed ERP16/Frappe16 acceptance.

Historical foreign/third-unit migrations in the fixture explicitly save both
native debit/credit sides and balanced totals; they are synthetic historical
ledger data, not a live migration/repair command. Missing/disabled metadata and
precision-loss controls verify native16 failure rollback and native15 caller
rollback. No live, dummy Company or authority transport is involved.

Final checks:145 private cases pass in132.62s (64 distribution/settings cases,
44 recorded-history cases and37 native-job cases). Local394 pass in29.38s across
the projection, prior-cent comparison and affected ledger/settlement/balance/
reversal budgets, native binding/controller and offline guard contracts. The
final explicit-reader dependency cleanup is followed by95 overlapping local
checks in1.22s and the full145-case private run above; counts are not added.
Registration311 local/161 private/1 UI remains explicit. Fixed81 and unchanged
UI VM were not rerun. Immutable original baseline/review and frozen accounting
witnesses match, as do live source HEAD/address/signature/dirty witnesses.

Remaining required work includes fractional Company/account offset policy,
manual/multiple-counterleg history, changed references/accounts/finance books,
unknown legacy/custom dimension custody and concurrent settings serialization.
External write-off funding attribution, linked FX/old queued-job recovery,
Dunning conversion/history and the wider Workstream3 fiscal/advance requirements
also remain open. Installed metadata/dependency/hook/lifecycle compatibility,
SDK/scanner and fictional-Company adoption are still separately gated. No
Workstream4 transition or approval of the transaction-field changes is implied.
