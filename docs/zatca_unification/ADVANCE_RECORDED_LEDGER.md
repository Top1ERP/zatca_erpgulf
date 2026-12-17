# Recorded advance ledger components — 2026-12-17

Workstream3 remains active. Direct advance accounting releases now use original
and prior **recorded GL**, instead of converting every new transaction allocation
at the exchange rate again. This closes the concrete repeated-partial residual
in ADVANCE_NATIVE_FINANCIAL_PIPELINE.md within the qualified posting contract.
It does not close the whole financial/advance workstream or approve adoption.
No live source/site, installed rehearsal, tenant schema or authority API is used.

## Financial differences that require adoption review

Original230USD at3.123456 has recorded receivable718.39SAR, income624.70,
VAT93.70 and a0.01 rounding debit. For two115 allocations with the same income
account/dimensions:

| Release | Prior base AR credit / income debit / VAT debit / round debit | Current recorded-component release |
| --- | --- | --- |
| First115 |359.20 /312.34 /46.85 /0.01 |359.20 /312.35 /46.85 /0.00 |
| Second115 |359.20 /312.34 /46.85 /0.01 |359.19 /312.35 /46.85 /-0.01 |
| Original plus both releases, remaining |AR-0.01 /income-0.02 /VAT0 /round+0.03 |Every account0 |

A negative round debit above is a credit. The kernel does not change the stored
original or prior postings. A previously recorded first release of312.34 income,
46.85 VAT,359.20 AR and0.01 round can close with312.36 income,46.85 VAT,
359.19 AR and0.02 round credit. It never rewrites that earlier release.

Amounts in transaction currency and fiscal XML remain unchanged. Two source
income rows with the same accounting key now share their recorded pool:1USD at
3.75 releases3.75 income, rather than converting two0.50 shares to1.88 each and
adding a0.01 rounding credit. Different recorded cost centers remain separate
pools and can receive different base cents.

VAT base cents can move between requests too. Three allocations76.67/76.67/76.66
use native saved nets66.67/66.67/66.66 and VAT10/10/10USD. All actual XML/group
admissions pass. Their recorded SAR VAT releases are31.23/31.24/31.23, conserving
93.70, instead of independently releasing31.23 three times and leaving0.01.
This is an accounting allocation policy, not a claim that ZATCA mandates this
particular distribution. These intended base/dimension differences need the
separately authorized accounting/adoption acceptance before deployment.

## Structure and ownership

`ksa_compliance.advance_ledger_budget` is framework independent. Immutable
component keys contain role, Account, Account Currency, cost center, project,
finance book and declared additional dimensions. Immutable movements carry
signed debit-minus-credit base/account/transaction amounts. The source pool is
the negation of the original principal; submitted release/credit/return postings
are signed recorded consumption. No current FX conversion supplies a past amount.

Transaction targets are apportioned over **remaining** component weights by the
shared largest-remainder kernel. Base shares use each component's remaining
base/transaction ratio. A last share takes the exact remaining base. This avoids
subtracting independently apportioned cumulative totals, which need not be
monotone. A complete release closes every component, including earlier base-only
rounding keys. Unknown, contradictory or overdrawn components require review;
no last VAT line or guessed residual supplies missing income/tax principal.

`advance_ledger_release` owns current SQL reads inside the native caller's existing
transaction. It reads submitted custom allocation identities and original advance
credit notes first, then the exact corresponding GL vouchers. It avoids an
OR/EXISTS ledger-wide discovery query. Parent type/table field, Company, submitted
parent and non-cancelled GL filters remain explicit. No connection, commit,
rollback, site configuration, migration or authority request is created here.

Active against-advance receivable vouchers are independently cross-checked against
those identities. A cancelled/draft/deleted parent or missing child cannot make
an active GL release disappear from the budget. Such contradictions hold for
review; ignored/cancelled metadata is not evidence that the actual ledger moved.

```mermaid
flowchart LR
  Original[Recorded original principal] --> Balance[Remaining component pools]
  History[Posted allocations / credit notes / returns] --> Balance
  Balance --> Plan[Exact release plan]
  Fiscal[Saved transaction net / VAT / gross] --> Plan
  Plan --> Native[Native posting and distribution]
  Native --> Check[Compare actual posted components]
  Check --> Caller[Native caller may commit or roll back]
```

All original advance locks are acquired in sorted order before release planning.
The original and its children are then loaded with a current `get_doc(for_update)`
read and the accepted marker/party/currency/rate checks still apply. The actual GL
queries use current locking reads, so an earlier REPEATABLE READ snapshot cannot
hide a just-committed first release. Two physical private connections demonstrate
that the second reader waits, sees the first posted115 and releases359.19;
its earlier plain snapshot remains unchanged until the caller ends it.

## Attribution, cash and history

Original income/VAT roles use saved source accounts and actual recorded GL.
The positive customer receivable is issuance principal; opposite cash/write-off
legs and their counterpart entries must form a separately balanced remainder.
Pinned native POS cash/write-off methods exercise this separation. Cash is not
silently removed from the principal or invented by fiscal PrepaidAmount.

Submitted final/return components require their actual allocation-child Data
reference. The receivable keeps the existing against-advance settlement identity.
A direct credit note against the advance is selected by that original reference
and its ordinary recorded native principal. Partial allocation returns reverse
the original **posted allocation** and its prior returns, rather than reconstruct
that allocation using current item rows. The new data reference does not invoke
a non-party outstanding updater or add a new schema field.

Missing/old merged untagged final releases cannot be reverse engineered from
remarks, current templates, file names or a guessed exchange rate. They hold for
legacy review. Original advances and direct original credit notes do not need a
new child reference merely to recognize their separate native principal.
Current Account Currency must agree with recorded currency. Invalid sub-cent
ledger amounts, missing original/history, wrong dimension or conflicting roles
hold before extending the caller's GL map.

This qualification preserves the existing against-advance receivable policy. It
is **not** acceptance of complete final outstanding/payment reconciliation. The
current fiscal payable versus final/advance receivable allocation still needs
joining to native payment/outstanding/reporting consumers. In particular a paid
POS advance's cash legs are isolated here, not claimed to be fully reconciled by
this accounting extension.

## Native posting guard and display

The public GL facade now builds from the recorded planner. It keeps an immutable
request-local expected plan in flags; the flag is not an invoice field or an API
capability. Existing exact attributed postings can be reused on a recheck/repost.
All GL remarks introduced by this path stay English. Native defaults cannot
replace a recorded zero account amount or a historical dimension value.

`ZatcaSalesInvoice.make_gl_entries` retains the native15/16 posting entry, then
reads the actual posted custom components and compares all planned amounts and
keys before the caller can commit. This detects native cost-center redistribution
of historical leaf components, missing posting or an absent plan. Its error
propagates for the caller's rollback; the hook does not repair GL or end a
transaction. The optional automatic-commit-on-many-writes mode is held before
native posting. Missing optional deduction schema keeps the compatibility path,
and cancellation delegates to native reversal without planning a new allocation.

The native merger uses current active dimensions, so release rows use its
supported transient `_skip_merge` marker to preserve differing recorded disabled
dimension values too. Current dimension definitions include disabled records.
Deleted definitions/schema columns and past rounding-account role changes still
need an explicit legacy provenance/review contract. Present metadata cannot
establish a deleted field's former accounting meaning.

A canonical English accounting review has an Arabic display translation and
shared aggregate Debug presentation. Technical diagnostics contain static English
codes. Browser tests preserve stored/raw values and show one localized result.

## Qualification scope and remaining work

Native source pins remain15 `572d8530b6258231e31f294474cc1818f693d10b` and16
`ade850bbd6a7412e9994a9637d2c5c713771632a`. This increment additionally executes
unchanged native account-default/currency validation, POS/write-off GL, negative
side normalization, full outer SalesInvoice posting and GL cost distribution.
Whole-file and individual function hashes are checked. The base source is read
only;16 is staged public source, not an installed ERP rehearsal.

Explicit boundaries remain source ORM/metadata, precision/default/account
services, budget validation, exchange-journal service and ORM GL insertion. A
fixture inserts the actual native/application maps into NEW private DECIMAL(21,9)
tables. This removes binary noise at the same storage scale while retaining and
rejecting real sub-cent values; the production reader does not round them away.
The outer native posting tests run actual cost distribution before that insert,
then demonstrate review plus caller rollback when the recorded plan is changed.
They do not qualify installed posting, custom third-party hooks or a real VAT
report. Saved cash input fields are fixtures, not a claim that the complete cash
calculation/reconciliation ran in this matrix.

The existing source/ratio fiscal allocation remains separate from recorded GL
planning. A conflict with remaining transaction components is held, not repaired.
Issued-original VAT classification provenance, legacy separate advance adapters,
full cash/charges/rounding and VAT/outstanding reporting, prepared/retry/history
financial admission and the other WORKSTREAM_3 requirements remain open. No
workstream4 transition, installed/dummy Company or SDK/scanner acceptance is
announced. The original financial baseline and both review CSV files are unchanged.

## Verification

| Selection | Final result | Log |
| --- | --- | --- |
| Six local financial/advance/compatibility suites |313 passed /77.32s |`/tmp/zatca-axis3-ledger-local-final.log` |
| Four private ledger/posting/balance/reversal suites |107 passed /30.61s |`/tmp/zatca-axis3-ledger-sql-final.log` |
| Five canonical generation/consumer/nonproduction/nominal suites |986 passed /93.35s |`/tmp/zatca-axis3-ledger-canonical-final.log` |
| Fixed81 issuer-binding profile |20,770 passed /123.96s |`/tmp/zatca-axis3-ledger-contract81-final.log` |
| Aggregate Debug presenter |152 synthetic cases passed |`/tmp/zatca-axis3-ledger-browser.log` |

Counts overlap. New coverage is25 pure component cases and64 private cases
(50 recorded-ledger cases,14 outer posting cases). The manifest contains297 local
and142 private suites plus the fixed81 profile, not a claim that the full private
manifest was rerun. Actual engine waits are observed with a bounded fixture-only
window; the test timeout is not a product retry/polling delay.

The original six-module baseline and prior-function oracle are unchanged. Oracle
SHA256 remains338c93b86e7927ce2425859c547ad5fcc3b65fd8f59a30c883ac99f7f744359d.
The Arabic catalog also loses one pre-existing byte-identical duplicate row;
its previous effective key/value map is unchanged, with only the new review key
added. The catalog now has unique keys and exactly two nonempty columns per row.

Read-only live-source witness remains HEAD56e27b97dd5b309205a09bfb2b05268e02632f12,
only the pre-existing customer_zatca_tooltips.js edit, and customer_address.py
SHA256d4360df7195ac4e3e63d74f005c000a3adadaa55caa7681cd1de1b058d4f7f01.
No Bench, worker, service or site setting was changed. All SQL resource creation,
insertion, commit and rollback belong to the NEW owned fixtures, not a tenant.
