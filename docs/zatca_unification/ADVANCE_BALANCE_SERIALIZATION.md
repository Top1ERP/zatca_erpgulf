# Advance balance serialization — 2026-12-17

Workstream 3 remains active. This increment closes the diagnosed stale-balance
read in positive direct allocations and credit notes against an advance. It does
not close cumulative recorded transaction/base component conservation or the
other financial/source requirements in WORKSTREAM_3.md. Development is isolated;
no working source/site, installed rehearsal or authority endpoint is used.

## Prior failure and current transaction contract

Acquiring the original advance's row lock does not refresh an existing InnoDB
REPEATABLE READ snapshot. Positive allocations previously queried submitted final
allocations using a plain aggregate SELECT, and advance credit notes queried
previous credit notes before acquiring that lock. Both paths could authorize
spending a balance already consumed by another committed operation.

Positive allocation submission now acquires all original advance locks in sorted
order, then reads both submitted advance credit notes and submitted allocation
rows using current locking reads. Advance credit-note submission acquires the
same original advance lock before either balance read. Both share the small
`advance_balance_reads.locked_submitted_advance_credit_notes` reader. The net
allocation read retains parent type/table-field/source/submission/self filters
and the existing parent-return sign policy, including earlier positive copied
return rows. It locks ordered actual rows instead of using a snapshot aggregate.

Draft inspection retains its plain snapshot reads. An explicit before-submit
event also enables the current credit-note check; a submitted document recheck
continues to do so. Missing custom deduction capability retains the existing
compatibility boundary: no optional child SQL or advance lock is introduced.
These functions never commit, roll back or reset a caller's snapshot. All writes,
lock release and transaction error handling remain the native caller's job.

## Deliberate admission differences

A submitted allocation or an advance credit note can no longer consume one cent
above the available original balance. The previous `balance + 0.01` comparison
allowed that overspend. An original230 less115 already consumed admits115 and
rejects115.01. Exact valid allocations, source tax/line values, XML/QR output and
ledger amounts are not changed by this correction.

Credit-note budget arithmetic now uses two-decimal Decimal amounts instead of
binary float sums. The prior grand-total/rounded-total fallback order is retained;
this increment does not establish a new rounding, cash or receivable policy.
For example0.30 less0.10 credit less0.10 allocation permits0.10 and rejects0.11.
No stored invoice, allocation or historical ledger is repaired.

## Verification boundaries

The new private SQL matrix executes actual application validators and balance
queries on two physical connections, with both REPEATABLE READ and READ COMMITTED.
All four first/next combinations (allocation/allocation, allocation/credit,
credit/allocation and credit/credit) are tested. A real INNODB_LOCK_WAITS entry
proves the second submission is waiting on the common original; after the first
commits, it rejects115.01 and permits115. A snapshot established beforehand stays
old under REPEATABLE READ until caller rollback. Separate filters cover drafts,
cancelled rows, wrong advance/parent/table, self, and signed/legacy return rows.

The private database is NEW, fixture owned, started with --no-defaults and TCP
networking disabled, and reachable only through its registered private Unix
socket. Saved source documents, schema capability and default/account metadata
are explicit synthetic boundaries. The native15/16 local tests additionally run
pinned native tax computation before actual application allocation validation.
They check sorted lock order, draft/current behavior and exact cent budgets.
Canonical generation/signing/custody tests intercept synthetic CA/HTTP replies;
they do not call the authority. No installed ERP posting or tenant DB is used.

| Selection | Final result | Log |
| --- | --- | --- |
| Native pipeline/reversal/balance and compatibility |222 passed /42.96s |`/tmp/zatca-axis3-balance-local-final.log` |
| Real SQL balance/reversal snapshots and concurrency |43 passed /3.58s |`/tmp/zatca-axis3-balance-sql.log` |
| Five canonical private suites |986 passed /97.22s |`/tmp/zatca-axis3-balance-canonical-final.log` |
| Fixed81 issuer-binding profile |20,770 passed /130.83s |`/tmp/zatca-axis3-balance-contract81-final.log` |

Counts overlap. New coverage is19 local and29 private cases. The manifest now
contains296 local/140 private suites and the fixed81 selection, not a claim that
the full private manifest was rerun. Initial local fixture failures were an
omitted synthetic custom field; the fixture explicitly initializes it and the
complete selected local run is green. The production guard was not weakened.
The original financial baseline, both review CSV files and prior-function
oracles are unchanged. Read-only live-source witness remains HEAD56e27b97,
only the pre-existing customer_zatca_tooltips.js edit, and customer_address.py
SHA256d4360df7195ac4e3e63d74f005c000a3adadaa55caa7681cd1de1b058d4f7f01.
No Bench, worker, service or site setting was changed.

## Remaining obligations

This is a current **consumption-balance** contract, not full original-eligibility,
cancellation or historical authenticity proof. In particular a saved document
loaded through a pre-existing snapshot is not made current merely by this change;
source eligibility/current custody admission must still be joined to the final
original-source contract. Whole cancellation/posting rollback behavior needs its
own native/installed acceptance. The capability-missing path retains its earlier
compatibility limitations rather than claiming the new lock guarantee.

Cumulative income/VAT/rounding/base pools still require recorded original and
previous-release components, including credit notes and partial returns. The
known repeated-partial residual characterization remains unresolved. Current
master tax templates cannot prove historical issued zero-rate classifications.
Legacy separate advance adapters, cash/charge/VAT reporting and old prepared/
retry/history admission obligations remain in WORKSTREAM_3.md. No workstream4
transition or production/financial acceptance is announced.
