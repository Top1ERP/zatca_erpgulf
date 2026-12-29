# Native repost workers and capture immediately before deletion

Follow-up: [ADVANCE_WRITEOFF_IDENTITY.md](ADVANCE_WRITEOFF_IDENTITY.md) qualifies
the unchanged ordinary financial identity before deletion/reversal and current
Account/Company custody. Legitimate reconciliation/reference migrations remain
separate from ordinary replay; the earlier open requirement below is narrowed,
not silently removed.

Follow-up: [ADVANCE_WRITEOFF_DISTRIBUTION.md](ADVANCE_WRITEOFF_DISTRIBUTION.md)
qualifies native CC/offset transaction conservation, precision and historical
dimension custody. The initial worker evidence below remains valid; complete
settings/custom-history and installed lifecycle acceptance stay open.

Workstream3 remains active. This package implements the pre-delete seam required
by the recorded-history package. It preserves native ERP15/16 scheduling and
worker business logic, and adds no historical-money archive, document field,
database schema, alternate GL engine or authority operation.

## Runtime route and ownership

The DEV Repost Accounting Ledger override selects history-aware worker entry
points. Native15 keeps its inline threshold of five vouchers, background job
name and enqueue-after-commit option. Native16 keeps its status row lock,
permission check, running-job check, scheduler warning, deduplicated job ID,
queue, timeout, test-mode and commit options. The queued payload contains the
native repost document name/options; no ledger snapshot is queued.

Both worker adapters run the installed native function code with private service
bindings. Native module globals, process imports and vendor files are unchanged.
All ordinary native services forward to their original objects. The v15 legacy
RPC now explicitly checks write permission on Repost Accounting Ledger before
starting; native server-initiated submit paths retain their existing permission
context. The worker functions themselves are not whitelisted endpoints.

Native15 obtains the exact document instance through its private document
service and captures actual active GL under `FOR UPDATE` immediately before its
first GL deletion. Native16 retains the native document/file-lock stage without
capturing money there. That stage precedes a native status commit, so an early
monetary snapshot could become stale. Capture instead runs immediately before
the native deletion helper, inside the native voucher savepoint and transaction.
The snapshot binds to the same locked document object later used for posting.

The native16 worker imports its deletion functions inside its body. A private
builtins/import binding reaches only those named local services. Other imports,
all module objects and the worker's exact code remain native. There is no
runtime AST rewriting, global import hook or copy of the vendor's job logic.

Recorded history supplies base/account/reference and transaction-unit vectors.
The native builder must agree on base/account values; saved transaction amounts
are restored before posting, then actual materialized GL is checked. Frames are
consumed after success and any remaining job-owned frames are discarded at job
exit. Current invoice debt is never used to recalculate a historical share.
Preview remains on the existing read-only route, without capture or row locks.

Native15 retains caller transaction ownership. Native16 retains per-voucher
savepoint rollback, status updates, commit policy, handled-voucher filtering,
progress notifications and unlock/finalization. A failure is not converted into
a successful posting. Original fiscal invoice/tax GL is not modified.

## Real Frappe validation decorators

Review exposed a gap in earlier source-oracle tests: native whitelisted methods
carry a Frappe argument-validation closure, while those tests executed only the
body. A dependency binder cannot find body globals on that outer closure.
`native_callables` now privately binds the wrapped body while retaining the
wrapper's exact code, validation condition and other closure cells. It neither
unwraps away validation nor adds the private callable to the whitelist registry.
Composed global/import bindings retain earlier bindings and type validation.

The positive Payment Entry reference oracle now also uses the actual Frappe15
whitelist wrapper. Native selectors therefore exercise this fixed shared seam,
not an unwrapped-only stand-in. The v16 ERP bodies are still source-only and use
the available Frappe15 validation wrapper in this local qualification. Installed
Frappe16 decorator/lifecycle compatibility remains a separate required gate.

## Qualification scope

`receivable_repost_native_oracle.json` pins complete source hashes and unchanged
controller, scheduler and worker excerpts from ERPNext15
`572d8530b6258231e31f294474cc1818f693d10b` and ERPNext16
`ade850bbd6a7412e9994a9637d2c5c713771632a`. It includes the full native16 worker,
document-lock helper, status derivation/failure helpers, voucher dispatch and
actual GL/PLE/advance-PLE deletion helpers. Native functions execute on owned
Unix-only MariaDB. ORM metadata, policy services, file locks, permissions,
scheduler, notifications and status-document persistence are declared seams;
status rows, transaction boundaries, GL and PLE changes use actual owned SQL.

Controls include both deletion modes, immutable/nonimmutable ledgers, local and
foreign AR, account bridges, current-debt closure, repeated native retries and
the earlier179.59/179.60 SAR partial tail. A two-voucher native16 job commits the
first successful replay, rolls back the second failed replay, exposes Partially
Reposted to another SQL connection and retries only the failed voucher. Missing
history fails before deletion. Native15 failure leaves rollback to its caller.

Two-connection controls under REPEATABLE READ and READ COMMITTED change the
stored transaction unit after the native status commit but before deletion.
The final replay retains that newly committed actual unit and unchanged
base/account/PLE amounts, demonstrating that capture did not occur at the
earlier lock stage. This is a controlled ledger migration fixture, not a
production data-repair command or proof of every concurrent accounting writer.

One action-specific review replaces the historical report-specific message.
Its actual Arabic catalog translation is used only for display; canonical
diagnostic text remains English. Native worker status/traceback semantics are
preserved, not replaced by a success popup.

Final qualification:219 private cases pass in158.26s, comprising37 complete
repost-job cases,44 recorded-history cases and138 reference-selector cases.
Local168 pass in1.70s, including real validation-wrapper composition, controller
dispatch, scheduling/permission denials, the Arabic catalog and offline guards.
The earlier212-case run predates the additional partial-job/tail controls and
is superseded by this run; it is not added to the total. Registration310 local,
160 private and1 UI remains explicit. Fixed81 and the unchanged UI VM were not
rerun. All five immutable financial witnesses and live source HEAD/address/
signature/dirty witnesses match. Development remains isolated.

## Remaining work and acceptance boundaries

- Changed source references/accounts/finance books, dimension redistribution,
  offsetting dimensions and changed precision/settings still need complete
  historical monetary qualification. Capture alone does not solve those cases.
- Legacy/custom write-off data, linked native FX documents, external write-off
  funding attribution, base-only residuals, Dunning conversion/history and the
  other Workstream3 financial/advance requirements remain engineering work.
- Existing queued jobs targeting vendor paths are not rewritten. Their adoption,
  native16 process termination/timeouts, real file-lock concurrency, supported
  installed Frappe16/Python/database combinations and hook coexistence require
  the later installed/recovery workstream. No worker deployment was performed.
- No live application, tenant, dummy Company or authority API was used. Full
  installed acceptance, SDK/scanner checks, fictional-Company rehearsal and
  eventual financial adoption still require their distinct authorized stages.
  This package does not close Workstream3 or transition to Workstream4.
