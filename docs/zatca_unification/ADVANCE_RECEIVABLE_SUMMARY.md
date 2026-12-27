# Recorded receivable summary by customer and currency

Workstream 3 remains active. The DEV standard **Accounts Receivable Summary** now
consumes the qualified detail provider once, replacing the older advance
post-filter and second report execution. This adopts the summary dependency of
[ADVANCE_RECEIVABLE_SNAPSHOT.md](ADVANCE_RECEIVABLE_SNAPSHOT.md); selectors,
complete native lifecycle and other financial obligations remain open.

## Result and intended differences

The 230 SAR original / 230 final / 115 fiscal allocation / 50 collected example now
shows 460 invoiced, 50 paid, 115 credit and 295 outstanding. The earlier application
summary hid the original 115 debt and showed 180 outstanding. Native aggregation
without the role correction instead showed 510 invoiced and 100 paid despite the
correct 295 net. Detail and summary now use the same signed fiscal/settlement
classification, without changing posted money.

| Situation | Previous presentation | Current DEV presentation |
| --- | --- | --- |
| Original 115 USD and final 359.19 SAR outstanding | One 474.19 amount labelled in one currency | Separate 115 USD and 359.19 SAR rows for the same customer |
| One report total across mixed currencies | Adds incompatible quantities | Native framework total is skipped; each currency remains explicit |
| 50 USD unallocated credit recorded at 156.17 SAR | Native helper supplies 156.17 even in party-currency reporting | 156.17 in company mode, 50 in USD account mode |
| A 50 credit belongs to cost center OTHER, while COST is selected | Native auxiliary helper can still include the company's wider 50 | Advance and GL comparisons follow the visible COST scope; that credit is excluded |
| A separate advance account receives 50 and pays 20 | Requires its recorded account net, not all receipts treated as fresh funding | 30 in party units; company amount follows its actual recorded base balance |

These are explicit **report presentation/grouping/scope changes** for later
adoption review. No GL, PLE, bank, tax, invoice allocation, stored outstanding,
XML, numbering, certificate or transport value is written. Historical accepted
documents are not rebuilt. Original financial 240-case review and current nominal
review remain separate and unapproved by this package.

## Ownership and native reuse

```mermaid
flowchart TD
    F[Frappe permissions, custom and prepared routing] --> S[Standard AR Summary executor]
    S --> D[Qualified native detail provider once]
    D --> Q[One ledger SQL: visible PLE, role proof, advance units and optional GL]
    Q --> R[Native detail classification, terms, ageing and layout]
    R --> G[Partition rows by recorded currency]
    G --> N[Installed native summary aggregation and party metadata]
    N --> O[Recorded advance and GL comparison in the same unit]
    O --> T[Frappe result handling and valid total policy]
```

`receivable_summary.py` owns the unit boundary and summary detail provider.
Installed ERPNext 15/16 still owns summary columns, float aggregation, ageing-field
totals, sales-person/group metadata and naming conventions. Its aggregation runs
over in-memory rows once per unit; it does not rerun detail queries per currency.
Detail party subtotal rows are disabled for this acquisition to avoid counting
an invoice twice. Source/final debt, native return targets and recorded company
cents remain unchanged. The 57.50 USD return case remains 179.59 SAR in company
mode, without a new currency conversion.

No installed function globals are patched or rebound. The old
`overrides.advance_receivables.ZatcaAccountsReceivableSummary` path is an import
alias to the one implementation. Its direct `run` contract still returns two
results. The public script executor alone appends Frappe's native six-part skip
flag for mixed currencies. The existing RPC is now a transparent native forwarder
for detail, summary, custom reports and prepared results, including Frappe16
client filter definitions. It no longer replaces an already filtered/formatted
result or discards native metadata/user options.

Optional deduction-schema absence delegates the complete native summary. With
ordinary ledger data and the schema present, native columns/results are retained.
Existing prepared reports are returned unchanged; this package does not rewrite
historical prepared data. Native 16's distinct unsupported AR snapshot-report
switch is not implemented or represented as a qualified historical report.

## Coherent ledger evidence and scope

The shared SQL owner now has a summary acquisition beside its unchanged detail
contract. Visible rows and saved allocation/physical GL/active PLE role proof are
read together with advance-account metrics and optional independent GL balances
in one statement. No rate, current exchange conversion, bank-cash inference,
per-party data query, lock, commit or rollback is introduced.

Advance metrics use native invoice-doctype exclusions and the actual account
type/root: own negative non-invoice receivable credit for Asset accounts, and
the negative net of non-invoice movements for Liability advance accounts. Each
actual account is grouped separately before credits are summed. Positive account
debt is not turned into credit with an absolute value. Actual base and account
quantities remain independent. Missing/inconsistent account identity or currency,
null/malformed amounts and changed reporting context require review.

Both advance comparisons and the independent GL comparison follow visible
company/customer/accounts and selected native expanded dimension values. GL
also retains its own native match predicates and report-date cutoff. Its scope
joins distinct visible keys, so repeated invoice/PLE rows cannot multiply GL.
This explicitly narrows the old auxiliary company's broader account/dimension
read, as illustrated in the COST/OTHER example above. A GL scope denied by its
match predicates remains blank, with the native comparison difference; it does
not expose an otherwise hidden balance.

Exact Decimal arithmetic groups recorded metric units. The display boundary uses
the installed native float conventions, not a new tax or XML rounding policy.
Every summary currency must bind an acquired metric group; missing evidence is
not silently replaced with a zero advance. Native callbacks cannot change the
acquired company/date/account/unit context and retain its earlier metrics.
Review display uses the shared Arabic catalog key; the canonical diagnostic stays
English. The native report framework still owns its additional failure logging.

Native invoice/CRM metadata and future-payment declarations retain their native
queries before the coherent ledger acquisition; no claim is made that every
report service is one SQL snapshot. Nonempty saved Payment Entry and Journal
Entry future queries and allocation bodies are exercised in both reporting units,
preserving their native forecast arithmetic. Complete multi-party/reference-type,
future/revaluation/payment-term permissions and lifecycle coverage remain tasks
in Workstream 3; these bounded cases do not retire them.

## Qualification and boundaries

The original pinned ERPNext 15/16 whole report classes remain independent controls.
The public DEV report classes and executor bodies run with those parents over
actual owned GL/PLE. Native receipt builders, GL processing and PLE creation
supply ordinary unallocated/separate-account credits and outgoing payments.
Source/master/status/ORM insertion and permission-resolution services remain
explicit fixtures; no installed runtime acceptance is claimed.

`receivable_summary_native_oracle.json` adds complete native advance and GL helper
bodies at ERPNext 15 commit 572d8530 and ERPNext 16 commit ade850bb, with full-file/excerpt
hashes. Native company-unit advance/GL results are compared with the new reader;
foreign quantities use the actual saved ledger, never a calculated replacement.
Frappe routing/result/totals bodies remain pinned by the preceding framework
oracle. Tests include source/final collection levels, same/different AR accounts,
three currency combinations, company/party mode, returns, ordinary/no-schema
fallback, cost/permission scope, nonempty future declarations, context mutation,
single execution, custom/prepared results and mixed-currency total suppression.

All fixture tables are created before voucher transactions in a newly owned
TCP-disabled MariaDB with its registered private Unix socket. Mandatory guards
deny site initialization and external network. No live application/site/DB/schema,
Bench/worker, installation, installed fictional-company rehearsal or authority operation occurs.
Installed ERPNext 15/16/override coexistence, SDK/scanner and later adoption remain
separately gated. Positive/negative/order/reconciliation/write-off/Dunning
selectors, native final/refund FX cents, complete legacy and other financial
requirements remain active. This package does not transition to Workstream4.

## Verification

The final combined private run passed **539 cases in 369.82 seconds**:196 new
summary cases,168 shared detail snapshot regressions and175 independent native/
frozen-app receivable controls. The final affected local selection passed **282
cases in 45.60 seconds**, including16 pure summary checks,52 controller/framework/
localization checks and existing offline/permission/PE/JE contracts. Registered
selection is303 local /155 private /fixed81; the fixed profile was not rerun.
These are source/owned-SQL qualifications, not installed or authority acceptance.

The original baseline manifest, both240 review CSVs and frozen FX/principal hashes
match their preceding values. Both acquired native auxiliary-helper full-file
hashes match their pinned records. Changed runtime modules parse and
`git diff --check` passes. The readonly live witness retains HEAD56e27b9 and the
same customer-address file hash. It also observes the existing customer-tooltip
dirty path and an address-line2 customization in live `sign_invoice.py` compared
with the earlier package witness. Neither live edit is copied, modified or
reverted by this package; they must remain part of the later adoption comparison.
