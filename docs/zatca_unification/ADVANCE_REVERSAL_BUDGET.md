# Advance reversal budgets and GL attribution — 2026-12-14

Followup: [ADVANCE_REFERENCE_VAT_GROUPS.md](ADVANCE_REFERENCE_VAT_GROUPS.md) fixes
the derived-rate finding below and unifies cent apportionment. The investigation
and counts in this document describe806f810; other stated obligations stay open.

Workstream 3 remains active. This increment corrects return authorization against
a financial allocation and preserves advance attribution through native GL merging.
It does not resolve the recorded-base conservation finding in
[ADVANCE_NATIVE_FINANCIAL_PIPELINE.md](ADVANCE_NATIVE_FINANCIAL_PIPELINE.md).
No working source/site, installed application, tenant schema, invoice or CSID is
changed; no authority API is called.

## Corrected return contract

Previously each return row was compared only with the original final invoice's
allocation, with a one-cent tolerance. Other submitted returns were ignored, the
return branch skipped the advance locks, and its combined reversal was compared
with the original final invoice total rather than the current credit note total.

A final invoice of 230 with an allocation of 115 can legitimately have two goods
returns of 115 each. Both pass the pinned native quantity kernel (each returns
half of the original goods). The application previously allowed each to reverse
115 of the same original allocation. It now permits only 115 **in total** across
submitted returns for that final invoice/advance pair. A second 57.51 reversal
after 57.50 is rejected; 57.50 remains valid. An individual or combined reversal
above the current credit note total is rejected before the accounting release.
For example, a credit note of 23 cannot reverse 24, or two advances of 20 each.
These are intentional corrections to invalid admission, not changes to valid
invoice tax, prices, UUIDs, counter values or remote acceptance.

The original final invoice must be submitted, must not be a return and must
match the return's Company, customer, invoice currency and full exchange rate.
The query counts only submitted return parents with the exact original final,
advance, parent type and custom table field. Drafts, cancelled returns and the
current return are excluded. Both earlier positive copied rows and signed
negative rows consume the absolute reversal amount, following the availability
query's existing parent-return interpretation. No historical row is rewritten.

Before submission all referenced advances are locked in sorted order before
reading any pair's budget. A `FOR UPDATE` read sees a just-committed return even
when the transaction already has an older REPEATABLE READ snapshot. Draft
inspection does not acquire these locks. The helper does not commit or roll back;
the caller retains transaction ownership. This is a return-budget guarantee,
not proof that all positive allocation/advance-credit-note readers or the whole
parent cancellation lifecycle have the same current-read contract.

Removing all reversal rows now clears both derived prepaid fields and the cached
GL allocation rows. Previously the cached rows could survive that edit and still
be emitted by the GL extension after the custom child table had become empty.
The correction also applies when Return Against is cleared with an empty table.
No row/reference/counter is repaired on an already issued invoice.

The budget review keeps one canonical English diagnostic and a translated
Arabic display key, including the shared aggregate Debug presenter. The original
state validation also has an Arabic catalog entry. Source errors retain the
existing validation aggregation; no new dialog or background transport is added.

## Native accounting attribution

Each application income, VAT, document-rounding and base-only-rounding entry now
carries `voucher_detail_no = saved_custom_allocation_row.name`. The native merger
includes that Data field in its key. The source child row already identifies its
advance and parent final/return. Missing, ambiguous or invalid row identity rejects
before extending the caller's GL map; no name is guessed from amounts or remarks.
The ordinary receivable entry keeps its existing against-advance settlement
reference and unchanged detail shape. Existing native fields are used; no field,
site migration or historical GL edit is introduced.

Executing the original pinned15/16 merge bodies demonstrates that a final
invoice's ordinary VAT credit and VAT debits for two different advances remain
three distinct entries. Previously matching account/dimension keys could merge
these components together. Net base/transaction amounts are unchanged. Native
payment-ledger projection still includes only the receivable entries.

Using an `against_voucher` settlement reference on the non-party components would
enter the native GL Entry `on_update` outstanding updater. Its original15/16
methods are now executed too: the chosen child-row Data reference invokes no
outstanding writer, while a positive control with an against-voucher on a VAT
entry does invoke it. Account/dimension/balance/frozen-account validation services
are explicit synthetic boundaries. The test intercepts the writer; no actual
outstanding value is written. This distinction is required to preserve accounting
behavior while retaining merge attribution.

This supplies necessary attribution for consuming recorded components later. It
is not independent provenance for old untagged/merged GL, an installed posting,
a VAT report qualification or a repair of the remaining base balances. Native
account/dimension/default services are the explicit synthetic seams documented
in the preceding pipeline note. Complete posting, custom dimensions and the
installed physical ledger remain later acceptance work.

## Primary source pins and verification scope

`fixtures/advance_native_ledger_sources.json` additionally pins full source files
and individual original method bodies for:

- ERPNext 15 `572d8530b6258231e31f294474cc1818f693d10b`;
- ERPNext 16 `ade850bbd6a7412e9994a9637d2c5c713771632a`.

The native `validate_quantity`, GL merge/key functions and GL Entry `on_update`
execute unchanged.
Version 15 files were compared to the exact Git objects read only; version 16 is
public source staged in `/tmp`, not an installed ERP rehearsal. Framework/account
metadata and the stock exception type are explicit test boundaries. These tests
do not call the full native return controller, ORM, GL posting or authority.

The new SQL suite uses an owned `--no-defaults`, TCP-disabled MariaDB and private
Unix socket. It verifies both REPEATABLE READ and READ COMMITTED, signed/legacy
rows, parent/table/source filtering and two concurrent submit-budget readers.
The concurrency test observes an actual `INNODB_LOCK_WAITS` entry before releasing
the first transaction, instead of assuming that a fixed sleep proves a lock.
The second reader sees the committed 115. Current reads do not reset the caller's
older snapshot or implicitly end its transaction.

| Selection | Final result | Log |
| --- | --- | --- |
| Joined advance pipeline and reversal rules |170 passed /39.37s |`/tmp/zatca-axis3-return-budget-local-final.log` |
| Real SQL snapshots/filtering/concurrency |14 passed /1.86s |`/tmp/zatca-axis3-return-budget-sql-final.log` |
| Canonical runtime/consumers/nonproduction/nominal |914 passed /85.76s |`/tmp/zatca-axis3-return-budget-canonical-final.log` |
| Fixed81 issuer-binding profile |20,770 passed /123.80s |`/tmp/zatca-axis3-return-budget-contract81-final.log` |
| Debug aggregate browser presenter |144 synthetic cases passed |`/tmp/zatca-axis3-return-budget-browser.log` |

The local cases include 45 new reversal/merge/attribution cases, the preceding 121 joined
pipeline cases, and the four explicit unresolved reference-rate characterizations
below. A characterized incorrect output is not successful fiscal admission.
Counts overlap. All checks use the mandatory offline guard; no tenant database
is opened. The manifest contains 294 local/138 private suites and the fixed81
profile; this is not a claim that the full private manifest was rerun.

Read-only live-source witness remains HEAD56e27b97dd5b309205a09bfb2b05268e02632f12,
only the previously present `customer_zatca_tooltips.js` modification, and
`customer_address.py` SHA256
`d4360df7195ac4e3e63d74f005c000a3adadaa55caa7681cd1de1b058d4f7f01`.
The frozen financial baseline and both review CSV files are unchanged. No Bench,
worker, service or site configuration is restarted or changed.

## Additional unresolved reference-rate finding

Four actual native-calculation/enrichment/XML cases now demonstrate a separate
fiscal-source issue in 15/16 and invoice/item template modes. A 15% advance's 0.05
allocation is stored as net 0.04 and VAT 0.01. The existing 386 reference writer
derives its Percent as tax/net and therefore emits **25.00%**. The current final
financial gate admits that internally consistent arithmetic without binding the
reference classification to the original advance's declared 15% source.

The new test explicitly characterizes this incorrect result; its passing status
is not approval. This predates the return-budget increment. The reference builder
and gate must share the original advance's declared category/rate/reason groups,
including multiple groups, before release. Never infer a rate from already rounded
allocation amounts or change the source template to explain that ratio.

This finding must precede the remaining cumulative component allocator: repeated
partial allocation must conserve **both** recorded transaction and base components,
including prior releases, advance credit notes and partial reversals. Repeating
independent proportional rounding can also exhaust VAT before gross. The new
attribution is necessary but does not yet solve that accounting contract. Older
untagged/merged records require an explicit recoverable-source policy; neither
current masters nor a guessed base conversion can prove their historical amounts.
Other cash/charges/rounding, reporting and prepared/retry/history obligations in
WORKSTREAM_3.md remain open. No workstream 4 transition is announced.
