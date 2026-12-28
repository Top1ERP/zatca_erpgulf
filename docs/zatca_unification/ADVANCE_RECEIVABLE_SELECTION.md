# Recorded invoice selection for payments and reconciliation

Workstream 3 remains active. This package adopts a recorded positive outstanding
provider inside the native Customer Payment Entry and Payment Reconciliation
callers. It removes their blanket advance-invoice exclusion and completes the
public selector dependency of the preceding detail/summary packages. It does not
close write-off/Dunning, order/payment-term/future/legacy lifecycle or other
financial requirements.

Follow-up: qualified write-off and Dunning now use this recorded reference reader
instead of their blanket advance bans. Foreign-unit, schedule-recovery and whole
native lifecycle obligations remain open. See
[ADVANCE_RECEIVABLE_ACTIONS.md](ADVANCE_RECEIVABLE_ACTIONS.md).

## Result and intended differences

Use the existing 230 SAR original advance, 230 final invoice, 115 fiscal allocation
and 50 collected on the original. Actual debt remains 115 original + 180 final.
The original is now available for collection/reconciliation while debt remains;
its advance marker alone cannot erase a genuine receivable.

| Situation | Previous native/application output | Current DEV output |
| --- | --- | --- |
| Final metadata with a 50 transferred settlement | Invoice amount 115, payment amount -65, outstanding 180 | Invoice amount 180, payment amount 0, outstanding 180 |
| Source/final receivable accounts have different currencies | Parent voucher aggregate can mix USD and SAR or choose the wrong account | Separate company/account/party/currency keys; the qualified final AR2/SAR record remains 562.22 SAR |
| Request only FINAL after an additional 30 receipt | A common own-voucher identity predicate excludes the differently named receipt | Invoice metadata 180, payment 30, outstanding 150; the receipt remains in the reference balance |
| Invoice COST, receipt OTHER, with COST selected | Applying display predicates to all receipts would restore an already settled debt | Candidate selection follows COST; complete native common-scope receipts still reduce operational outstanding |
| Saved negative outstanding disagrees with actual current PLE | A stale header can be returned as a refund reference | One localized review; no reference is offered and no header/ledger is repaired |
| Actual negative PLE balance with a zero/positive saved header | Header-only discovery silently omits the credit and its inconsistency | Current negative reference keys also nominate the header for the same review; no automatic cache repair or refund authorization |
| Five requested invoices in a larger ledger | Reading every raw row then slicing would be unbounded | Candidate reference CTE limits the actual read; all selected references' movements are retained |

These are deliberate **selection/metadata/filter changes**, not posted-money
changes. The selector retains native **net own-voucher** metadata, including own
POS settlement and the target leg of a proved transfer. It is not the fiscal XML
gross, and native `payment_amount` is not a bank-cash assertion. The original's
metadata keeps that same native convention; the detail report's classified
invoiced/paid/credit columns serve a different presentation purpose.

No invoice, GL, PLE, bank, tax, stored outstanding, accepted XML, numbering,
certificate or authority request is written. The original financial review and
current nominal review CSVs remain separate and unapproved by this package.

## Native caller ownership without global patches

```mermaid
flowchart TD
    P[Native Customer payment caller] --> B[Private callable with declared dependency]
    C[Native reconciliation invoice-entry method] --> B
    B --> F[Installed positive helper and public ledger filter state]
    F --> Q[Recorded query provider and bounded candidates]
    Q --> S[One current ledger and complete role-proof SQL snapshot]
    S --> R[Own-voucher metadata and every scoped reference balance]
    R --> N[Native precision, sorting, terms, rates and child-row population]
    P --> H[Bound negative header predicates and current ledger check]
    P --> O[Unchanged native order services]
```

`native_callables.py` creates a private callable with the exact native code,
defaults/closure/metadata and a copied dependency namespace. The installed native
function and its module dictionary are never mutated. There is no request-local
module patch, runtime AST transformation, copied vendor caller/monetary body or
test-local rewrite of a private native CTE. Missing declared dependencies require
review. Private copies do not inherit Frappe's whitelist registration. The native
whitelisted reference function is retained behind a module object rather than
exported as another callable alias/RPC path.

The installed helper still controls precision thresholds, held-invoice handling,
post-query range checks and due-date sorting. The native Payment Entry body still
owns separate advance-account routing, payment-term services, saved conversion
rates, order services and normal result/empty-message handling. The native
reconciliation method still owns requested accounts, limits/date/name filters,
return-note exclusions, sorting and child population. Source code/helper field
shapes remain qualified separately for ERPNext 15 and 16.

Customer read permission precedes selection in the public Customer adapters,
including ERPNext 15. Selection does not grant invoice write, payment creation or
relink authorization. Native mutation validation and the existing write checks
remain separate. Other party types and absent optional deduction schema delegate
their original native call, preserving argument/result behavior.

## Ledger acquisition and projection

`RecordedQueryPaymentLedger` implements the parent's public filter-state seam.
It acquires native common-scope active PLE with explicit SQL eligibility flags
for own metadata, reference balances and limited candidates. The shared read-only
owner binds complete saved allocation/header/account/GL/PLE packets before roles
can influence metadata. Only proved fiscal/transfer rows belonging to another
original leave voucher metadata; they remain in their actual reference balance.

Projection uses exact recorded base/account sums and separate company/account/
party/currency keys. It neither groups unlike units nor calculates FX. API output
converts at the same native DECIMAL-to-float boundary. Native dimensions and
posting/due filters select voucher candidates; native common scope determines
the complete operational reference balance. Report-only PLE display restrictions
are not added to receipts here. Applying them could offer another payment for a
debt already settled outside that display slice. Customer/native request access
and complete installed authorization acceptance are distinct requirements.

When a caller requests a specific voucher, the two exact native own-identity
equalities are moved from common scope to explicit candidate/reference identity.
Their QB field/operator/value shape is checked first. Company/party/permission
and unknown filters are retained; unsupported identity contracts require review.
This keeps differently named receipts without broadening the requested invoice.

Positive limits use a candidate reference CTE before raw acquisition. Separate
own/reference joins preserve a single physical PLE row even when both its keys
are candidates. Parent role packets remain complete in the same statement. The
owned 300-row volume control returns five references while acquiring fewer than
twenty actual rows, in one data statement, with no locks or transaction control.

Selectors can span account/company units without a single cached Company
currency. Each packet still binds its actual Company currency/account/GL/PLE in
the same statement. Detailed/summary readers keep their existing explicit
single-company currency fence, including rejection of an absent expected value.
No proof result authorizes a new receipt or changes funding provenance.

## Negative references and remaining eligibility work

The Customer negative adapter retains native invoice/header amount, date, rate
and ordering fields. ERPNext 16's additional
currency column is retained; ERPNext 15 keeps its original response shape.
Original formatted condition SQL is not executed. QB predicates bind the actual
company, customer, account, requested identity, date and configured dimensions,
with native Sales Invoice match conditions. Filter text cannot become SQL.

Candidate discovery includes both saved-negative headers and currently negative
active PLE references. A grouped derived table supplies negative reference keys
in the requested Customer/account/currency/company scope. Its join also binds
the header's actual company and debit account. Credits from delinked movements,
another party/account/currency/company or another reference type cannot nominate
this invoice. Candidate dates/dimensions/access remain header predicates; receipt
dates/dimensions do not erase money already applied to the reference. Repeated
movements are summed before the negative test, and each candidate key joins once.

Each candidate must also match a current proved PLE balance for the same
account/invoice. The check is batched; it never invents or repairs a stored
outstanding amount. Both stale-negative and stale-nonnegative headers are blocked
once with the shared translated review and canonical English diagnostic. A native
self-return with a coherent header keeps exactly the pinned native response.
Discovery and role/balance verification remain separate read statements, as in
the earlier adapter; no whole-request atomic snapshot or lock is claimed.
Concurrent inconsistency requires review. The grouped candidate discovery does
not acquire raw ledger JSON for every positive reference.

This closes silent omission for the qualified submitted invoice/header scope,
not legacy/cache repair, missing/cancelled headers, lifecycle recovery or bank
payment authorization. A company with inconsistent saved balances still needs a
separately reviewed repair procedure before those references become usable.

The later write-off/Dunning follow-up above replaces their older exclusions.
Complete negative lifecycle,
order/advance-account/term/revaluation/current-history permissions and cancelled/
reposted/relinked lifecycles, native final/refund FX cents and other Workstream 3
tasks remain active. The old row-filter compatibility export is not silently
deleted in this package; its remaining consumers belong to the later inventory.

## Qualification and boundaries

Public DEV query/provider code and complete pinned native helper/payment/
reconciliation bodies run over actual owned GL/PLE from the existing posting
fixtures. Native receipt and credit-return builders supply current payment and
negative-reference controls. ERPNext source/negative/reconciliation excerpts are
recorded in `receivable_selector_native_oracle.json` with complete file/body
hashes. The original independent native and frozen-app consumers remain controls.

Metadata, status, ORM insertion, empty payment-term/configured-dimension services
and permission-resolution outputs are explicit fixture boundaries. Ordinary
response identity, native 15/16 negative field shapes, limits/ranges, both AR
accounts, three currency combinations, source funding levels, request identity,
different receipt cost center, stale headers, malformed attribution and currency
fences are exercised. These tests are not installed ERP or full custom-permission
acceptance; unchanged native order/term bodies are not claimed as exercised end
to end by this suite.

All SQL belongs to a newly owned TCP-disabled MariaDB with its registered private
Unix socket. Mandatory guards deny site initialization and external network.
There is no live application/site/DB/schema/Bench/worker change, installed Company
rehearsal, installation or authority call. Installed/SDK/scanner/adoption gates
remain separate, and this package does not transition to Workstream 4.

## Verification

The2026-12-28 discovery follow-up passed the **complete138-case private selector
suite in93.55 seconds** and **65 affected local binding/report contracts in0.63
seconds**. Its22 additional cases cover zero/positive stale headers for actual
native self-returns in both versions and account-unit modes; six excluded ledger
scopes per version; and an actual native200 receipt that changes original debt
from115 to-85 while the saved header stays positive. The latter also preserves
an OTHER-cost receipt when requesting the COST invoice by exact identity. Both
incoherent signs produce one review, without header or PLE repair. The initial
focused28-case run also passed. The previous broad655/295 suites below were not
rerun for this scoped query change. Suite registration and immutable financial
witnesses are unchanged. The readonly live witness still matches the previous
HEAD/address/signature hashes and dirty paths.

Earlier provider integration:

The final combined private run passed **655 cases in 459.24 seconds**: 116 new
selector cases and 539 shared detail/summary/original-native regressions. The final
affected local run passed **295 cases in 61.77 seconds**, including 13 new native
binding/projection/fallback checks and existing controller, permission, offline
and currency contracts. Registered selection is 304 local /156 private /fixed81;
the fixed profile was not rerun. These counts do not represent installed or
authority acceptance.

The five immutable financial/review/FX/principal witnesses and both acquired
native selector source pins match. Changed runtime modules parse, and package
diff checks pass. The readonly live witness retains HEAD 56e27b9, the same
customer-address hash and the same two earlier dirty tooltip/sign_invoice paths;
those live files are not changed, copied or reverted by this package.
