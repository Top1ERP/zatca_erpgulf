# Current advance outstanding after native posting — 2026-12-20

Workstream3 remains active. This package completes the deferred stored-balance
dependency identified in ADVANCE_PAIRED_SETTLEMENT for the qualified same-account
direct flows. It does not complete all accounting/reporting or advance lifecycles.
No live source/site, Company, schema, worker, installed rehearsal or authority
call is changed. All SQL qualifications use owned temporary databases only.

## Reproduced defect and resulting behavior

Both pinned native SalesInvoice versions defer PLE outstanding updates when POS,
a write-off account or the loyalty flag is configured. The native outer method
then refreshes its final target; it does not refresh the original advance altered
by the application's fiscal release/settlement pair.

With a230SAR original,50 collected, final230 and fiscal prepayment115, the
original starts with180 outstanding. Applying115 fiscal principal and transferring
the actual50 collection leaves115 outstanding on the original. The previous
hook left its stored field at180 even though native QueryPaymentLedger returned
115. A230 uncollected original similarly remained230 instead of115. The final's
own native payment can be correct while the original's stored field is stale.

`finalize_posted_releases` now performs the existing complete posted-release and
funding checks, then refreshes the affected stored balances. The new
`advance_outstanding` reader takes current locked GL and PLE rows for each target.
It requires their base/account vectors to match per voucher, detail and standard
dimension key, with the exact company/currency/Receivable identity and submitted
PLE status. Matching aggregate totals alone are insufficient: two extra offsetting
PLE vouchers without their GL counterparts still hold.

Every document/ledger check finishes before the refresher writes any header.
It updates outstanding through the native Currency API boundary and dispatches
the normal dunning/status/notification services. No payment, fiscal component,
bank amount, exchange journal or tolerance adjustment is created. Unchanged
balances do not cause duplicate updates or notifications. The caller retains
commit/rollback ownership, including when a later native service fails.
The dunning callback receives the original native field value/type, while the
comparison uses exact Decimal money; no Decimal replacement changes that ABI.

The exact previous method closure from bba7b0c is retained at
`tests/fixtures/advance_posting_bba7b0c.py`, SHA256
`31ac27987e03a84d988e5d65757d643a6b791a167dfeae5517c1b3642e649893`.
Four15/16 SAR comparisons reproduce both stale originals and prove identical GL,
PLE and financial XML bytes before/after this stored-state correction. The
frozen original financial/FX/principal oracles and240-case reviews are untouched.

## Current reads preserve the caller's transaction

Blindly calling the ordinary native updater is insufficient for an old
REPEATABLE READ transaction: its native CTE uses that earlier read view. In the
two-connection qualification, an original with50 collected has a first115 fiscal
allocation committed after the second connection's snapshot. A second115
allocation must leave original0. The unmodified native CTE still reports65 from
that old snapshot, while the new current GL/PLE read correctly persists0.

The ordinary snapshot continues hiding the first allocation afterwards; the
helper did not commit, reset isolation or open a replacement connection. READ
COMMITTED also passes and the native CTE then agrees at0. Current GL/PLES
reconciliation is a stored-balance consumer, not a second valuation/FX engine.

Final credit pair targets follow the native self-outstanding flag. The native
outer deferred branch can refresh the original final even when the credit's own
target is selected; the new finalizer refreshes the actual target. Tests execute
the native POS refund, fiscal reversal and funded return: the source becomes
147.50, and either the original final or the self-outstanding credit correctly
becomes0. The original source collection and all recorded fiscal money remain.

## Prepared child binding and late hooks

The append coordinator now binds prepared metadata to the actual nonzero child
rows and their exact current gross/net/VAT amounts before extending a GL map.
Changed/removed/extra rows, an empty stale cache, negative positive-invoice
amounts and sub-cent discrepancies hold with the existing localized review and
one canonical English diagnostic. The established signed/legacy-positive return
representation is retained using the return's existing direction policy.

Removing deductions after an earlier GL preview clears the obsolete request-local
plan and preserves ordinary native posting. A legitimate late native hook that
adds deductions must still run posted verification/finalization even when no
deduction was present at method entry. The append coordinator itself also holds
automatic-commit-on-many-writes before generating custom entries, so that late
path cannot bypass the outer transaction guard. No product sleep/retry is added.

## Native code qualification and explicit boundaries

The source manifest now pins native PLE creation, PLE `on_update`, the whole
QueryPaymentLedger class, its native updater and the16 outstanding-doctype
constant at the existing commits:
[v15 accounts utilities](https://github.com/frappe/erpnext/blob/572d8530b6258231e31f294474cc1818f693d10b/erpnext/accounts/utils.py),
[v16 accounts utilities](https://github.com/frappe/erpnext/blob/ade850bbd6a7412e9994a9637d2c5c713771632a/erpnext/accounts/utils.py),
[v15 PLE controller](https://github.com/frappe/erpnext/blob/572d8530b6258231e31f294474cc1818f693d10b/erpnext/accounts/doctype/payment_ledger_entry/payment_ledger_entry.py),
[v16 PLE controller](https://github.com/frappe/erpnext/blob/ade850bbd6a7412e9994a9637d2c5c713771632a/erpnext/accounts/doctype/payment_ledger_entry/payment_ledger_entry.py).
The new16 PLE full-file SHA256 is
`ed117b34e128f8ed6f08469868c7009e2b34b48271f6268eabcbb22a47463be0`.

Frappe's real MariaDB SQL builder constructs the full native CTE; only its
execution and ORM insertion route to the owned temporary connection. PLE flags,
native update dispatch and native monetary generation run. Account validation,
status/dunning/notifications, source ORM and exchange-journal services retain
explicit fixture seams. Both ERP algorithm versions use the available15 SQL
builder; this is not an installed Frappe/ERP16 or complete ORM lifecycle test.

All fixture DDL occurs before voucher transactions. Test insertion/updates after
that point use ordinary transactional DML, so an implicit DDL commit cannot make
the caller-rollback proof pass accidentally. Tests verify failed final GL/header
changes disappear while the separately committed prior source remains unchanged.
The offline plugin denies site initialization and external network; the only
database is fixture-owned, Unix-socket-only, TCP-disabled MariaDB.

Remaining requirements include:

- An actual source-to-final AR account/currency bridge. Different final AR is
  explicitly held rather than storing a misleading balance from one account.
- Original-allocated external/separate-account receipt and reconciliation readers;
  the current paired writer still holds that unqualified source mode.
- Native final FX-cent disposition: a fully paid USD final with SAR receivable
  can still expose-0.01 in the actual ledgers. This package retains it rather
  than silently changing tax, bank money or a tolerance.
- Complete cancellation/repost/reconciliation recovery, direct original credits
  with self-outstanding, nonzero loyalty/change/charge/write-off workflows,
  cumulative fiscal groups and legacy/custom advance adapters.
- Full report semantics, including native CTE invoice/paid amounts and historical
  disabled dimensions. This qualification proves its outstanding consumer only.
- Other WORKSTREAM_3 requirements and later separately gated installed15/16,
  SDK/scanner, fictional-company and adoption acceptance.

No workstream4 transition or complete release/financial acceptance is claimed.

## Final engineering evidence

| Check | Result | Exact log |
| --- | --- | --- |
| Initial current-balance qualification |57 passed /27.95s |`/tmp/zatca-axis3-outstanding-first.log` |
| Seven affected local financial/compatibility suites |407 passed /90.14s |`/tmp/zatca-axis3-outstanding-local-final.log` |
| Seven affected private SQL/native posting suites |298 passed /133.44s |`/tmp/zatca-axis3-outstanding-private-final.log` |
| Final native-service argument boundary and outer-posting checks |87 passed /41.75s; included in298 |`/tmp/zatca-axis3-outstanding-service-boundary.log` |

The298 includes73 new current-balance/binding cases and the existing225 private
cases. It covers both native versions, three invoice/party currency combinations,
POS/from-repost modes, zero-amount configured deferral flags, both return targets,
old snapshots, exact prior-method reproduction, projection/native-service failures,
idempotency, changed child/cache rows, preview removal and late native hooks.
Counts overlap across runs; no larger combined acceptance count is inferred.
Manifest:299 local/148 private/the unchanged fixed81 suites. The fixed81 profile
was not rerun for this accounting increment.

Read-only witnesses match the previous financial baseline/review and frozen
FX/principal hashes. Live source remains HEAD56e27b97 with only its pre-existing
customer tooltip JS change; customer_address.py still hashes to
`d4360df7195ac4e3e63d74f005c000a3adadaa55caa7681cd1de1b058d4f7f01`.
This bounds the source witness; no unrelated tenant/service state is certified.
