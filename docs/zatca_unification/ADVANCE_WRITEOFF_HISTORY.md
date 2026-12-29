# Recorded write-off cancellation and nondeleting repost

Follow-up: [ADVANCE_REPOST_WORKERS.md](ADVANCE_REPOST_WORKERS.md) implements
capture immediately before native deletion and qualifies the native16 worker
status/savepoint/commit/retry flow. The initial evidence below describes package
f7a8a77; installed lifecycle and the remaining historical/settings work stay open.

Workstream3 remains active. This package implements the stored-ledger handoff
for Customer Write Off Entry cancellation and nondeleting native repost. It
does not close the complete cancellation/repost requirement or authorize any
installed, tenant, dummy Company or authority operation.

## Why current debt cannot drive historical operations

The native Journal Entry `make_gl_entries(cancel=1)` first calls `build_gl_map`.
The DEV draft guard correctly rechecks current debt, but a posted write-off has
already reduced that debt. Rebuilding the historical write-off from current debt
would either reject an ordinary cancellation or select a different carrying
rate/cent. The new cancellation route reads the actual active voucher GL under
`FOR UPDATE` and passes those rows to the native reversal. All six monetary
fields are reversed by that native function. Native PLE delinking, outstanding
updates, period/freeze/closing checks, immutable reversal dates and linked FX
cancellation remain in place. The wrapper owns no commit or rollback.

This historical route is specifically Write Off Entry + Accounts Receivable.
It does not depend on today's optional advance schema: recorded money must not
be rebuilt because fields were subsequently removed. Other Journal Entry,
Accounts Payable and Exchange Gain Or Loss routes delegate unchanged. Fresh
draft calculation retains its existing schema check and current-debt admission.

## Same-request historical repost and preview

For native nondeleting repost, cancellation captures a deep copy of the active
GL in a server-request frame bound to the exact document instance, Company and
name. It is not a document/client flag, saved accounting field or durable
archive. The new native map must reproduce the historical Company/account and
reference vectors before its transaction currency, rate and amounts are restored
from that frame. Current invoice debt is never the historical allocation source.

After the native posting pipeline runs, the actual active GL vectors must match
the saved frame, including transaction units. The frame is consumed only after
that verification. Failures rely on the normal request/job transaction rollback.
The native repost preview reads the existing GL without row locks, posting,
updating invoice debt or creating a replay frame. Invalid identity, changed
amounts, missing history or ambiguous distribution requires one translated
review; diagnostic codes remain English.

Dimensions stay under native distribution. The comparison groups by Company,
account/account currency, party, invoice reference and finance book. It does
not invent a new allocation for several fresh rows sharing one key, rewrite
historical fiscal amounts, choose a current FX rate or repair old malformed GL.

## Initial qualified evidence and exact limits

`receivable_writeoff_history_native_oracle.json` pins complete source hashes and
unchanged function excerpts from ERPNext15 commit
`572d8530b6258231e31f294474cc1818f693d10b` and ERPNext16 commit
`ade850bbd6a7412e9994a9637d2c5c713771632a`. The exercised bodies include native
Journal Entry posting, GL processing/save/reversal, PLE cancellation/outstanding,
repost preview and the version-specific voucher replay dispatch. The v15
`start_repost` body runs; v16 runs `_repost_vouchers`/`_repost_pe_je`, not its
whole background-job, locking, scheduler, per-voucher status or commit lifecycle.
ERP16 is a fixed source oracle, not an installed ERP16 bench.

The owned Unix-only SQL fixture declares ORM insertion, account/settings metadata,
budget/period/freeze policy services and notifications. It executes native money,
GL/PLE SQL and balance updates rather than another monetary solver. Controls cover
local/foreign accounts, separate account bridges, immutable/nonimmutable ledgers,
two repeated reposts, read-only preview and caller rollback after native PLE
cancellation followed by a denied freeze check. Existing original invoice GL and
tax rows remain byte-for-field equal in those controls.

The cent-tail control starts with115 USD carried at359.19 SAR. Native partial
write-offs record179.59 and179.60 SAR. Once the second closes current debt, an
earlier partial cancellation reopens exactly179.59 SAR/57.5 USD; an earlier
partial repost preserves its own179.59 and leaves debt zero. No invoice XML,
invoice exchange rate or original VAT is changed.

Local negative controls reject forged/stale/cross-document frames, altered
references/amounts/units, out-of-range stored money and partial mutation. They
verify native delegation and preserve a frame after materialization failure.

Qualification logs: the current/history SQL run passes170 cases in145.46s. The
final history/receipt-FX run passes209 in168.43s (44 history,165 receipt-FX).
These are overlapping runs, not379 distinct cases. Local regression passes242
in47.62s before the final numeric-boundary case; the final focused history run
passes33 in0.38s. The registered UI VM runner passes44. Registration308 local,
159 private and1 UI is explicit; fixed81 was not rerun. The five immutable
financial witnesses match. Live source HEAD, its two pre-existing dirty files
and the address/signature hashes remain unchanged.

## Required continuation before full lifecycle closure

- The pre-delete and native worker requirements are addressed by
  [ADVANCE_REPOST_WORKERS.md](ADVANCE_REPOST_WORKERS.md). The initial missing-
  history rollback control remains a negative guard, not a success simulation.
- Changed source references/accounts/finance books, dimension redistribution,
  offsetting dimensions and changed precision/settings still require explicit
  lifecycle qualification. Aggregate post-insertion verification is not proof
  that every such setting combination can replay successfully.
- Whole ERP15/16 installed cancellation, native v16 installed worker/status/retry behavior,
  saved custom/legacy write-offs and original linked FX documents require their
  own complete evidence. No installed lifecycle is inferred from excerpts.
- External write-off funding attribution for future advance deductions, base-only
  residuals, Dunning conversion/history and the remaining financial/legacy/VAT
  obligations in WORKSTREAM_3 remain engineering work. This package does not
  transition to Workstream4 or approve financial adoption.
