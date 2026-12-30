# Native Payment Request splitting within a current Dunning receipt

This source qualification extends
[ADVANCE_DUNNING_PAYMENTS.md](ADVANCE_DUNNING_PAYMENTS.md). Runtime code does not
change in this package. The earlier explicit Payment Request allocator stub is
replaced by the complete pinned native15/16 discovery and allocation functions.
Workstream3 remains active.

## Executed route and controls

The actual Dunning Payment Entry constructor calls the original native query
for submitted, positive, unpaid requests belonging to its actual invoice
references, in native date/creation order. The original allocator then splits
reference rows while preserving invoice/term grouped allocation. SQL executes
on the fixture-owned server. Child-row copying is an explicit unsaved ORM copy
seam; reference quantities, Payment Request names, indices and split choices
are assigned by the unchanged native body.

| Current principal | Active request capacities | Native reference allocations |
| ---: | --- | --- |
| 10 | 3,4 | 3 to first request,4 to second,3 without request |
| 10 | 10 | 10 to first request |
| 10 | 20 | 10 to first request; saved capacity remains20 |
| 10 | 3,20 | 3 to first request,7 to second |
| Two terms of5 | 5,3 | 5 to first request,3 to second,2 without request |
| 10 | None eligible | 10 without request |

Reverse insertion order and earlier unrelated/wrong-doctype, draft, paid, zero
and negative requests exercise actual query selection and ordering. The
constructor does not change request records. Grouped current principal stays10,
one owned fee remains and all bank/base/Customer amounts, rates, difference and
unallocated fields match the same constructor with native request allocation
deferred. The exact native query executes once; the native deferred flag skips
the constructor's request allocation without bypassing the current-claim guard.

These are requests against the referenced invoices, not a new Payment Request
whose reference is Dunning. Internal vendor/custom Payment Request caller
routing, permissions and installed request status/save/submit/cancel lifecycle
are not qualified by this fixture. In particular this package does not globally
rewrite vendor imports or claim to implement a missing native Dunning request
type.

## Foreign split exposes a second-stage rounding dependency

With115USD principal and10USD fee at3.123456, the native constructor initially
calculates359.20SAR allocated principal and390.43SAR received. It then splits
references for Payment Requests. Calling the original complete native
`set_amounts` again, as native validation does, has these results:

| Allocation split | Recalculated principal SAR | Outcome |
| --- | ---: | --- |
| 57.50+57.50USD | 359.20 | Bank/fee amounts remain unchanged, unallocated0 and fee admission passes |
| 1+114USD | 359.19 | Native difference remains0 and a sub-cent USD unallocated credit remains; after native storage qualification the fee guard preserves it |

No desired base value or compensating GL row is supplied by the test. The
source GL/PLE and Dunning records remain unchanged in both controls. These
cases demonstrate why a preview's cached totals or zero difference cannot
establish final receipt closure after reference splitting. The original cent-only
hold was superseded by actual native serialization/INSERT/GL/PLE evidence in
[NATIVE_LEDGER_CURRENCY_PRECISION.md](NATIVE_LEDGER_CURRENCY_PRECISION.md).
Original/final carrying-budget, external fee-funding and complete bank/account
statement integration still need engineering and installed acceptance.

All native file/excerpt hashes remain fixed in
`tests/fixtures/dunning_payment_native_oracle.json`. No live source/site, default
database discovery, schema migration, installed/dummy Company, service, SDK or
authority request occurs. The mandatory offline guard and fixture-owned
TCP-disabled/private-Unix SQL boundary remain in force.

## Verification

Original full current-payment private selection atf4c7062:136 passed in95.49s after removing
the allocator stub. This includes the preceding120,12 new native discovery/
split controls and4 foreign recalculation controls; do not add overlapping
focused runs. The local current-payment/native-callable selection passes58
cases in1.16s. Native source and complete excerpt hashes are checked during
execution, changed Python/JSON parse and diff checks pass. The five immutable
financial witnesses and read-only live witnesses remain unchanged. No runtime
adoption, installed lifecycle or transition out of Workstream3 is inferred.
