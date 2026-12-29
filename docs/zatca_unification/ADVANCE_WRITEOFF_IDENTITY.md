# Early recorded identity admission and Account/Company custody

Workstream3 remains active. This development package qualifies ordinary saved
write-off replay before destructive native accounting work. It does not migrate
references, accounts or finance books, repair reconciled history, deploy workers
or authorize installed, tenant, dummy Company or authority operations.

## Native editing policy and the early boundary

The fixed ERP15/16 Journal Entry metadata permits cost-center and project edits
after submission. Account, account currency, party, reference type/name and
finance book have no default `allow_on_submit` grant. Finance book and account
currency are also read-only in their native forms. The new metadata oracle pins
both complete parent/child files; no custom Property Setter is inferred.

Before native GL reversal or deletion, the adapter locks the actual saved GL,
then calls the original native builder without the current-debt/replay adapter.
It restores the builder's transient transaction header and party-validation flag
even on failure. The projected Company/account/party/reference/book keys and
their base/account totals must match the saved ledger. An edited protected key,
changed amount or extra opposite movement cannot hide behind an equal net total.
Failure precedes GL/PLE/invoice mutation, rather than relying solely on a later
post-insertion comparison and rollback. Native permissions, period/freeze policy,
voucher savepoints, worker status and transaction ownership are retained.

This is the policy for an ordinary replay, not an assertion that ERP has no
legitimate reference-changing operation. Native payment reconciliation can
change a journal reference and rebuild PLE without retargeting its GL. Such
legacy/custom custody requires explicit reconciliation evidence and remains an
engineering obligation. A historical reference migration is not authorized by
an ordinary Repost Accounting Ledger action or a matching current debt.

## Uncached master identity and compatible locks

One parameterized Account-to-Company join reads each selected account's actual
owner/currency and the Company's default currency. Cached native metadata cannot
authorize a deleted account, another Company or a changed unit. Before reversal
and at the native offset-to-posting handoff, the join takes shared locks that
remain under the caller/native transaction. The second boundary also covers
generated offset accounts. Concurrent readers coexist; account/Company edits
wait. The adapter owns no commit or rollback and locks no other site's data.
Read-only preview applies the same check without locks.

The locking read sees a newly committed master edit even when the caller already
has an older REPEATABLE READ snapshot. The database backend must be explicitly
identified. MariaDB uses `LOCK IN SHARE MODE`; the PostgreSQL spelling is
`FOR SHARE`, but this package qualifies only fixture-owned MariaDB. Installed
backend/optimizer and real lock-order/deadlock acceptance remain separate gates.
This is not yet a serialization contract for all accounting settings, dimension
metadata, allocations, currency precision or every concurrent accounting writer.

## Repeated saved references without changing principal amounts

The former replay binder held every native map containing several rows with the
same financial key, including legitimate saved cost-center splits. The new pure
binder admits same-direction rows only when their base/account sums exactly
reproduce the saved key. Those two native amount fields remain unchanged.

Saved transaction units then determine the shares: Company currency/rate1 uses
each row's Company amount; matching account currency uses its account amount;
one row in another saved unit retains the exact saved amount. Several rows in
that third unit consume the exact saved transaction budget using the existing
allocator, native field quantum and native base weights. All shares are proved
before row mutation. No invoice/current market rate, new VAT or rounding leg
supplies money. This extends historical replay, not fresh draft admission: the
current draft planner still requires one checked row per selected reference.
Third-unit redistribution is an explicit detail allocation pending adoption
review; saved key totals and original invoice/tax/XML data are not rewritten.

## Verification and limits

Final verification passes207 private cases in184.64s:38 early identity/master/
repeated-reference cases,44 recorded-history cases,37 native worker cases and88
distribution/rounding cases. The affected local run passes489 cases in41.28s.
Earlier focused runs overlap and are not added. Registration is312 local/162
private/1 UI; fixed81 and the unchanged UI VM were not rerun. The five immutable
financial witnesses and readonly live HEAD/dirty/address/signature witnesses
match. Changed artifacts parse and the diff check is clean.

Qualification uses the original pinned
ERP15/16 monetary, GL/PLE, reversal and worker bodies with declared metadata,
ORM lifecycle, permission/policy and file-lock service seams. It is not installed
ERPNext/Frappe16 or proof of arbitrary custom hooks and Property Setters.

The mandatory offline guard denies external network and site initialization.
SQL exists only on a fixture-owned TCP-disabled server/private Unix socket. The
immutable financial baseline and original review are retained. No live source,
site/schema/configuration, Bench/service, authority call or deployment occurs.

The remaining historical/custom reconciliation, linked FX, foreign offset,
rounding contamination, funding attribution and broader Workstream3 financial
requirements are not closed by this admission boundary. No Workstream4
transition or adoption decision follows.
