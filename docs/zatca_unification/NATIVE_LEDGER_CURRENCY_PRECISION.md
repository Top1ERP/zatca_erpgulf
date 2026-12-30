# Native ledger Currency precision and Dunning fee admission

Workstream3 remains active. This corrects the temporary guard at68a8825, which
treated a native sub-cent unallocated Customer amount as unrepresentable. Actual
native persistence contradicts that assumption. The guard is removed; the
other current-source, fee ownership, direction, capacity, permission, lock,
amendment and optional-schema checks remain intact.

## Display precision is not storage scale

Pinned Frappe 15 (`7b430f5eec8c0537f2f0cde9d30e175ae9068647`) and Frappe 16
(`e8d41dd0061a32ee781caefe5d0b0d2bb7c15362`) both declare MariaDB Currency as
`DECIMAL(21,9)`. The complete native `_fix_numeric_types`, `_validate_length`,
`get_valid_dict` and `db_insert` bodies do not force a Currency field's display
precision2 onto its stored amount. The native database type-map method executes
unchanged too. Physical SQL rounds at scale9, not scale2. Examples:

| Supplied internal amount | Native serialized value | Actual SQL value |
| --- | --- | --- |
| 0.003201584 | Same value as float | 0.003201584 |
| 0.000000001 | Same value as float | 0.000000001 |
| 0.0000000006 | Same value as float | 0.000000001 after native physical scale9 rounding |

The source-only16 Document file merges the older BaseDocument implementation;
its legacy module is a compatibility shim. Only parseable, hash-pinned complete
method excerpts execute under the available Python/Frappe15 environment. Full
framework files and excerpt hashes are retained in
`tests/fixtures/native_currency_persistence_oracle.json`, with the upstream MIT
notice/license. The16 source cache is fetched explicitly from the fixed public
GitHub commit before offline tests; tests never download sources or discover a
working site/default database.

## Joined native foreign receipt

With10USD current principal and10USD fee at3.123456, the unchanged native
constructor and amount validator accept20USD/62.47SAR. Its GL contains31.23SAR
against the original invoice,31.23SAR fee income and0.01SAR of unallocated AR.
The native account quantity of that last leg is a positive USD fraction below
0.01; the transaction-amount processing remains the original native behavior.

The qualification executes the original native field-length/serialization/INSERT
on the Payment Entry parent and complete GL rows, using fixture-owned tables.
Native PLE mapping and on_update then store the same fractional account credit
against the Payment Entry's own reference. The original invoice account quantity
closes to0 and its native stored outstanding becomes0. The fee reader observes
exactly31.23SAR paid; the unallocated fraction never becomes an additional fee
or an original-invoice allocation.

The current fee guard now accepts that native observation without changing the
draft, bank, fee, source tax or historical GL. The57.50+57.50USD request split
still recalculates to359.20SAR; the1+114USD split still recalculates to359.19SAR
plus its native unallocated credit. Both retain their unchanged native amounts
and fee capacity checks. No forced zero, rounding journal, invented FX leg or
relaxation of fiscal XML validation is introduced.

## Exact limits and next requirements

These are complete selected native monetary/persistence bodies with explicit
metadata, naming, private schema and SQL execution services. The actual GL
currency check runs; permission/master/lifecycle policy remains the existing
fixture boundary. PLE insertion remains the already declared owned SQL seam.
This is not installed save/submit/cancel/repost acceptance or a claim that every
original/final carrying vector or bank/account statement is closed.

The follow-up [ADVANCE_DUNNING_FUNDING.md](ADVANCE_DUNNING_FUNDING.md) now
qualifies recorded Dunning fee/nonfunding-credit attribution through the actual
original-advance funding writer. Its bank total and own credit still do not
become original-advance cash. Ordinary raw bank/own-credit compatibility is
subsequently qualified in [ORDINARY_RECEIPT_UNITS.md](ORDINARY_RECEIPT_UNITS.md).
Separate fee/tax modes, mixed invoice/AR units, legacy history and all other requirements
in WORKSTREAM_3 remain active.

All execution uses the mandatory external-network/site-init guard and newly
owned TCP-disabled MariaDB/private Unix sockets. No live code/site/schema,
configuration, service, installed/dummy Company, authority request, SDK/scanner
or deployment is part of this package.

## Verification

Final affected local selection: 214 passed in 30.36s. Final native persistence
and complete current Dunning private selection: 144 passed in 99.54s. The latter
contains the earlier 136 payment controls and eight persistence controls; focused
runs overlap and must not be added. Six new local controls distinguish display
precision from native conversion/serialization. The first fixture run lacked
the native Unicode service used by field-length checks; its private dependency
binding was corrected without changing the native methods or expected money.

Registration is 314 local suites, 165 private suites and one UI suite. The
unchanged fixed 81 workstream1 selection and UI VM were not rerun. Changed
Python/JSON parsing, diff checks, all five immutable financial witnesses and
read-only live HEAD/dirty/address/signature witnesses pass. No installed,
authority, release/adoption or Workstream4 acceptance is inferred.
