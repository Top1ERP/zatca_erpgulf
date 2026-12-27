# Recorded advance roles in the detailed receivable report

Follow-up: [ADVANCE_RECEIVABLE_SUMMARY.md](ADVANCE_RECEIVABLE_SUMMARY.md) implements
the summary dependency and removes its older post-filter/double execution. The
scope and remaining-work statements below describe this earlier detail package.

Workstream 3 remains active. This package implements the public read-only role
owner and integrates it into **Accounts Receivable (detail)** in the isolated
development branch. It does not close the summary, payment/reconciliation
selectors, complete historical lifecycle or the other financial requirements.
The earlier native diagnosis and test-local proposals remain independent controls
in [ADVANCE_RECEIVABLE_CLASSIFICATION.md](ADVANCE_RECEIVABLE_CLASSIFICATION.md).

## Result and intended presentation changes

For a230 SAR original advance, a230 SAR final invoice, a115 fiscal allocation and
50 collected on the original, the recorded customer debt remains295. The detail
report now preserves both115 on the original and180 on the final. The earlier
application post-filter hid the original115 merely because it was an advance.

The original is presented as230 invoiced,0 paid,115 credit and115 outstanding.
The final is230 invoiced,50 paid,0 credit and180 outstanding. The transfer debit
on the original reverses a settlement; it is not another sale. Fiscal release
is a credit. These are deliberate **report column/visibility changes**; no bank,
GL, PLE, stored outstanding, tax, invoice allocation or XML amount is changed.
This package changes no posting or ZATCA transport path.

Recorded return targets are retained: a return that updates its original and a
self-outstanding return use the native reference rules. In the qualified USD
case, the remaining balance is57.50 USD in party-currency mode and179.59 SAR in
company-currency mode. The latter is the sum of recorded359.19 and-179.60 SAR;
it must not be reconstructed from57.50 using a new FX calculation.

## Read ownership and proof

```mermaid
flowchart TD
    F[Frappe report permissions and prepared routing] --> C[Standard AR detail executor]
    C --> N[Native report filters and PLE query]
    N --> S[One read-only SQL statement: visible rows and proof packets]
    S --> O[Pure recorded-role observer]
    O --> B[Bind roles to the actual visible row objects]
    B --> A[Native allocation, ageing, chart and layout]
    A --> R[Frappe custom columns, user filtering and totals]
    F --> P[Existing prepared result]
```

`receivable_snapshot.py` receives the original native permission/filter query.
It clones its declared selection, preserving native predicates and remarks,
and acquires visible PLE and complete associated allocation/ledger proof in one
read-only SQL statement. The union carries an explicit native party/date ordinal.
No per-row data query, lock, transaction boundary, rate reconstruction, customer
record or credential lookup occurs. Accounting-dimension metadata is separate;
both enabled and disabled recorded dimensions are considered.

The native query is inside the visible-entries CTE. Only relevant visible Sales
Invoice parents can introduce proof packets. Each packet joins the saved child,
submitted original/parent/native return target, actual receivable accounts and
company currency, plus all active attributed AR GL and PLE for that child.
One statement keeps all monetary evidence in the caller's existing consistent
view under both REPEATABLE READ and READ COMMITTED; it never commits, rolls back
or promotes an older caller view to a new one.

`receivable_roles.py` is a pure observer. It binds exact child/header identities,
signed allocation totals, physical base/account/transaction amounts, actual
account currencies, paired transfer counterparts, dates and shared dimensions.
It matches complete active PLE to actual AR GL before returning roles for visible
rows only. A marker by itself proves nothing. Missing or incoherent records,
unbound markers and nonzero legacy/unmarked allocations require review; they
are neither repaired nor silently treated as payments. Proof packets do not
authorize posting or establish bank-cash provenance.

Exact Decimal arithmetic is used for proof. Only the native display boundary
converts amounts to float, matching Frappe's existing MariaDB NEWDECIMAL codec.
This is unrelated to XML decimal formatting and introduces no rate/rounding.
The report binds the identity and complete content of each role row before
native initialization callbacks; changes before classification cannot retain an
earlier role simply by reusing its name.

## Native execution and compatibility

`RecordedReceivableReportMixin` joins the verified roles before the native
classification, payment-term allocation, ageing, rounding, chart and layout.
Native invoice rows and unknown ordinary rows delegate to their installed parent
methods. Fiscal roles change signed credit-note totals; transfer roles change
signed settlement totals in the same native reporting/account units.

The new Report controller override replaces only the standard Accounts-module
Accounts Receivable executor. Other report types/modules delegate to Frappe.
The framework still owns report/user permissions, custom-report references,
saved/unsaved columns, linked-column services, prepared results and totals. The
compatibility RPC returns the complete detail result unchanged; it no longer
post-filters advances, deletes chart metadata or recalculates a second result.
Frappe16 client `js_filters` reach native filter permission validation; an ordinary
Frappe15 call retains its original signature shape.

When the optional deduction schema is absent, the complete native detail path
remains the fallback. With that schema present but ordinary ledger data, the
complete native result is preserved. The qualified snapshot serves Buffered,
UnBuffered and the legacy Raw SQL setting without changing its saved value.
Frappe16 removed the native procedure branch; the in-memory Buffered selection
prevents that migrated setting from returning an empty report.

An incoherent snapshot raises one review translated at display time. Its
canonical diagnostic remains English. The existing financial diagnostic handler
is reused; the Arabic catalog has one corresponding source key. Native report
framework failure logging remains owned by Frappe.

## Qualification scope and remaining work

Tests execute pinned ERPNext15/16 native report monetary bodies over actual
owned GL/PLE from the existing posting fixtures. New cases cover collection
levels0/50/115/230, three invoice/account currency combinations, same/distinct AR
accounts, company/party units, returns, historical dates, malformed attribution,
ordinary/no-schema fallback, native scope/Customer permission predicates,
callback mutation, fetch settings and existing RR/RC caller views. GL/PLE remain
identical across report execution. The SQL fixture is new, TCP-disabled and uses
only its registered owned Unix socket.

Frappe routing/result/totals bodies are pinned separately to15 commit
`7b430f5eec8c0537f2f0cde9d30e175ae9068647` and16 commit
`e8d41dd0061a32ee781caefe5d0b0d2bb7c15362` in
`receivable_framework_oracle.json`. Whole selected function/method bodies run
unchanged with explicit ORM/ACL/cache/timer/prepared-storage/linked-column service
outputs. Their checks cover access denial before execution, single execution,
saved custom reports, native user semantics, prepared results, timer cleanup,
metadata preservation and localized review. This is not installed authorization
or another application's override-coexistence acceptance.

The Accounts Receivable Summary implementation still has its older broad
exclusion/double-execution behavior. It must move to the same snapshot with
currency-aware grouping and complete native advance/future/GL-balance semantics.
Positive/negative/order/advance-account/reconciliation/write-off/Dunning selectors
also remain open. No test-local copied CTE rewrite or global patch is adopted as
their public implementation. Payment terms, full future/revaluation services,
legacy cancel/repost/relink cases, native final/refund FX cents and all other
Workstream3 requirements retain their original scope.

Historical prepared results are returned unchanged; this package does not
invalidate or rewrite an earlier stored report. Native16's distinct snapshot
report switch also retains native behavior: its pinned AR module has no snapshot
executor, so enabling that unsupported switch returns the native empty result.
It must not be represented as a qualified historical/DuckDB report. Installed
ERP15/16, prepared-worker/override-coexistence and separately authorized fictional
Company/SDK/scanner/adoption acceptance remain gated. No live source/site/database,
Bench/worker, installation or authority operation occurs.

## Verification

The final complete new private suite passed168 cases in123.43 seconds. The broader
affected run had792 passes and two full-result control failures caused solely by
the minimal fixture's varchar posting dates versus native Date fields. The new
snapshot fixture now uses native Date column types; its complete168-case rerun
passed without changing the product date codec or weakening full-result equality.
Together this qualifies794 distinct private cases across the affected runs,
including626 existing report/posting/outstanding/bridge/ordinary/separate-receipt
regressions. This is not a claim that the earlier794-case run was entirely green.

The final affected local selection passed242 cases in43.49 seconds, including28
new controller/framework/localization checks, the offline guard, permission
compatibility and existing PE/JE currency contracts. Registered selection is
302 local /154 private /fixed81; the fixed profile was not rerun. Both acquired
Frappe framework full-file hashes match the oracle records. The five original
financial/review/FX/principal witnesses and the live-source HEAD/status/address
file witness remain unchanged. `git diff --check` passes. This package does not
advance to Workstream4.
