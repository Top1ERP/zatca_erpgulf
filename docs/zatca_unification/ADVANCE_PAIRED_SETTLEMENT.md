# Paired recorded settlement in the development writer — 2026-12-19

Workstream3 remains active. This package integrates the previously staged
resource planner, observed collection and pair verifier into the direct GL
writer in DEV. It is not a release/adoption approval. Native final FX rounding,
external original-allocated receipt attribution and the wider financial/report
requirements below remain open. No live source/site, Company, schema, receipt,
worker, installed rehearsal or authority call changes.

## Intended accounting change

Keep the fiscal receivable release **against the original advance**. Transfer
only proved settled resources with a separate balanced pair: debit original AR,
credit final AR, using the exact same base/account/transaction and dimension
vectors. No bank, write-off expense, income or VAT amount is changed by that pair.

For a230 fully cash-settled original, a230 final and fiscal allocation115 in SAR:

| Receivable movement | Original advance | Final |
| --- | ---: | ---: |
| Native principal |230 |230 |
| Recorded original collection |-230 |0 |
| Unchanged fiscal release |-115 |0 |
| New cash transfer pair |115 |-115 |
| Result |0 |115 |

Previously the last pair was missing, leaving original-115 and final230. This is
an intentional **per-voucher accounting change**, not a change to the allocation,
source invoice amount, fiscal reference, XML PrepaidAmount, income or VAT.
Unconditionally retargeting the fiscal leg would invent a cash settlement for
an unpaid original and can duplicate separately allocated native receipts.

Cash and write-off remain separate resources and separate tagged pairs. With225
cash and5 write-off, a115 allocation transfers112.50 cash and2.50 write-off.
The latter is non-cash receivable settlement, not refundable cash. A fiscal115
allocation from an original with only50 collected transfers at most50. Subsequent
allocations use the remaining recorded resources; exhaustion does not invent a
payment. Last shares retain the exact remaining base/account cents.

## Independent proof before exclusion from the fiscal map

`advance_settlement_budget` validates the complete recorded settlement history:
one allocation per saved voucher/detail identity, correct directions, kind/key
budgets, per-allocation fiscal caps, original-final return references and their
cumulative fiscal/resource bounds. It reuses recorded valid pair shares rather
than regenerating accepted history at a new FX or rounding policy.

The runtime binds these inputs to current locked source/credit documents,
submitted allocation headers/children and actual active GL. Both sides of a
kind-specific pair must have the exact company/customer/account/currencies,
voucher and native final/return target, with negated vectors and every dimension.
Only then can their known markers be excluded from fiscal-component selection;
the independent resource budget must also pass before any plan is returned.
Unrecognized extra receivable legs remain fiscal errors. A balanced correctly
referenced60 transfer cannot use a proved50 collection.

The fiscal AR leg also carries a bounded versioned Data marker. This records that
the new checked writer considered funding even when it legitimately found none,
which differs from ambiguous old fiscal-only history beside collected resources.
Markers are tracking identifiers, not access or payment-authorization tokens.
There is no new Company field, table, schema migration or sequence reset.

Both fiscal and source transfer legs keep their against-original reference. An
active pair cannot disappear from the orphan check when its allocation child is
deleted or its parent becomes draft/cancelled. The writer accumulates a private
map and extends the caller's map only after every allocation succeeds. Native
merging retains the recorded disabled/current dimensions via `_skip_merge`.
After insertion the guard re-reads both fiscal components, source observations
and actual paired movements before the caller can commit. No helper ends the
transaction; native cancellation/repost ownership is retained.

## Returns and current reads

A partial final credit reverses the actually funded share of that original
allocation. For50 funded within fiscal115, a57.50 fiscal return reverses25,
and the next half closes the exact remaining recorded vectors. Total funding
is rounded once before sharing cash/write-off, so a one-cent fiscal return cannot
reverse two cents. Return pair targets follow the saved native
`update_outstanding_for_self` flag; they cannot be redirected by the current
invoice's flags. Before narrowing to the returned final, the reader also checks
the entire original fiscal component budget, so a return cannot hide unrelated
overdrawn historical releases.

Original advance locks still precede the current consumption reads. The private
SQL matrix includes funded/unfunded two-connection waits in both REPEATABLE READ
and READ COMMITTED; the second planner must see the committed first pair even
when its ordinary snapshot predates that posting. A complete return restores
the recorded resource availability for a later allocation without altering the
original collection or allocating a new receipt.

Current net fiscal capacity/remaining principal also bounds the untransferred
funding. An allocation originally unfunded cannot silently absorb a later230
collection when only115 principal remains: that would strand115 on full fiscal
closure. Later50 within the remaining115 can be used. Explicit original
overpayment/credit excess stays customer credit, never an automatic write-off or
an extra transfer beyond the fiscal request.

## Admission boundaries and work still required

The adopted resource reader covers attributed own-voucher POS cash/write-off and
direct original credit-note counterparts. An original refund without a proved
original collection cannot create positive funding. Unknown native change,
loyalty/mixed noncash, inconsistent declared roles/counterlegs, unmarked historical
fiscal-only allocations beside collected resources, and conflicting dimensions
require review rather than guessed cash or rewritten old GL.

Original principal AR must actually reference the original advance, not another
voucher. Direct original credit notes with their own outstanding reference need
separate reconciliation and are held by this contract; this differs from the
qualified **final** credit's self-outstanding target described above. A balanced
voucher or matching source total alone does not establish per-voucher ownership.

Active non-Sales-Invoice AR entries allocated against the **original** are now
explicitly held (`advance_settlement_external_collection`) pending their current
PaymentEntry/reference/FX reader. This is an intentional new admission limit of
the in-development writer; do not deploy it as complete receipt support. A linked
unallocated receipt later allocated by native ERP to the **final** remains a
separate flow; neither its link name nor fiscal PrepaidAmount supplies this pool.
The existing12 native receipt cases continue qualifying that distinction.

The distinct fully settled foreign-final/local-AR cent remains open. For a230USD
final recorded as718.39SAR, a359.20 transfer plus actual115USD final cash359.20
leaves final-0.01SAR. Updated native outstanding/PLE cases continue exposing it;
passing characterization is not acceptance of that residual. Do not mask it with
a tolerance, change VAT, recompute old base money or relabel it as cash. A proved
native settlement-rounding/exchange policy and its complete consumer lifecycle
must be implemented before workstream3 can close.

The native outer POS/write-off/loyalty path can defer outstanding updates and
refresh only its final target. Complete stored original/status refresh under
that native mode still needs explicit integration/qualification, especially for
partially collected originals. The SQL/PLE consumers here recompute both targets;
that is not proof of the complete installed/deferred-update workflow.

Complete external/separate-account receipt and reconciliation lifecycles,
change/loyalty/charge attribution, cumulative fiscal group/legacy/custom advance
adapters, tax-report consumers, whole cancellation/repost recovery and the other
[WORKSTREAM_3](WORKSTREAM_3.md) requirements remain. Installed15/16, SDK/scanner,
fictional-company and adoption acceptance retain their separate later gates.

## Evidence

The new pure funding-history suite qualifies allocation/reversal/reuse, resource
exhaustion versus unmarked legacy history, overspend, wrong kind/key/direction,
duplicate identities, missing/mis-bound originals and exact replay binding.

The new private writer suite executes the actual reader/planner/writer, native
merger and native outer posting over owned DECIMAL tables. It checks all three
supported invoice/party currency combinations in15/16, distinct write-off,
partial funded returns/native targets, source overdraw despite balanced pairs,
orphan/external holds and caller rollback. Existing native outstanding/PLE cases
now assert the actual adopted pair rather than inserting a test-local substitute;
they still reject an extra unbound pair. The old principal assertions continue
checking fiscal rows separately so extra settlement legs cannot be mistaken for
a changed fiscal amount.

Source/master ORM, actual installation, status storage, insertion and some
exchange-journal services remain explicit fixture seams. No installed ERP or
official tax acceptance is inferred. Offline guards deny external network/site
initialization and permit only a fixture-owned TCP-disabled MariaDB. Original
financial closures, FX/principal fixtures and both240-case review CSVs are
unchanged. Exact final run results are recorded below after qualification.

| Check | Result | Exact log |
| --- | --- | --- |
| Six local funding/kernel/native-pipeline/reference/reversal/balance suites |374 passed /82.42s |`/tmp/zatca-axis3-paired-writer-funding-origin-local.log` |
| Source-facing pipeline/reference/reversal after the final principal-reference guard |236 passed /80.82s; included in the374 cases |`/tmp/zatca-axis3-paired-writer-reference-local.log` |
| Optional-capability/compatibility contracts |33 passed /0.58s |`/tmp/zatca-axis3-paired-writer-compatibility.log` |
| Current private component reader and new paired writer |119 passed /52.31s |`/tmp/zatca-axis3-paired-writer-reference-private.log` |
| Current private observations/native posting/outstanding/receipts |106 passed /47.70s; disjoint from119 |`/tmp/zatca-axis3-paired-writer-reference-consumers.log` |

The two final private commands cover225 distinct cases. Timing-sensitive
concurrency observations now wait for the actual source-lock SQL request, then
query an engine wait for the exact requesting/blocking fixture connection IDs.
An earlier broad run's three observation timeouts were not accepted as passing;
the corrected funded/unfunded cases pass under concurrent local qualification.
Only fixture timing changed; no product retry/sleep or transaction setting did.

The reviewed manifest now contains299 local,147 private and the unchanged fixed81
suites. The fixed81 profile was not rerun for this accounting increment. The
unregistered older metadata-only `test_advance_deduction_return_validation.py`
does not qualify this recorded reader/writer; migrating/retiring such legacy
fixtures remains part of the later consumer/cleanup audit, not a claimed pass.

SHA256 witnesses still match: original financial manifest
`bd710681f766f8cf6b5ca06e9abe6962c5a51b2e7010d147a0de59e0899e257f`,
historical240 review
`e0358293c7a0e18bc5809b91dc0ec50a81e44d33a5b18da5aca406d5cd50593d`,
separate nominal240 review
`0c4e13e4ccb71fa0f1e5b0668fc7a26159c759d563a9fb35ef7ed9ea13191956`,
frozen FX
`338c93b86e7927ce2425859c547ad5fcc3b65fd8f59a30c883ac99f7f744359d`,
and prior principal closure
`4584f9e6467147021fa9ab45bbf7cdeb98f05d83ff68a4696f6004821239c4c2`.

The read-only live witness remains HEAD56e27b97 with only its pre-existing
customer tooltip JS change; customer_address.py remains
`d4360df7195ac4e3e63d74f005c000a3adadaa55caa7681cd1de1b058d4f7f01`.
This verifies the bounded source witness, not unrelated tenant/service state.
