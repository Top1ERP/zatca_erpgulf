# Recorded debt for write-off and Dunning

Follow-up: [ADVANCE_DUNNING_STATUS.md](ADVANCE_DUNNING_STATUS.md) qualifies native
linked status/fee readers, submitted-history preservation and the joined SAR
receipt/PLE callback with caller rollback. Mixed-unit conversion and schedule
repair remain open; the earlier linked-Dunning requirement below is narrowed,
not removed wholesale.

Follow-up: [ADVANCE_WRITEOFF_CARRYING.md](ADVANCE_WRITEOFF_CARRYING.md) replaces
the company-account-only draft/foreign hold described below with a qualified
full-debt carrying plan, native monetary/GL checks and company transaction units.
It also pins the actual `Write Off Entry` route and native default settings.
The sections below record package0092b1a; Dunning conversion and the listed
whole-lifecycle/resource/partial requirements remain open.

Workstream3 remains active. This package replaces the remaining blanket advance
exclusions in bulk receivable write-off and Dunning with qualified current debt.
It does not close foreign-unit accounting, payment-term recovery, whole native
lifecycle or the other financial release obligations.

## Shared balance owner

`read_invoice_reference_balances` in `receivable_selector.py` is the current
Customer invoice-balance reader for negative payment references, write-off and
Dunning. It uses the same recorded query/role snapshot as the positive payment
and reconciliation adapters. Account, voucher, party and currency stay separate;
duplicate keys require review. Differently named/costed receipts stay in reference
balances. Candidate permission/visibility belongs to each caller; this helper
does not grant access, authorize a bank transaction or prove a new GL posting.

Candidate/header selection, current ledger verification and saved schedules are
separate read statements. The role/GL/PLE packet within the ledger statement is
coherent; a whole-action atomic snapshot is not claimed. A mismatch fails without
locks, transaction controls, automatic cache repair or mutation of old money.

## Bulk receivable write-off

The existing Journal Entry override delegates `get_values` to
`receivable_writeoff.py`. Accounts Payable, other modes and absent optional
deduction schema keep the exact bound native call/result. Customer candidates
use parameterized QB predicates with native Sales Invoice match conditions,
Sales Invoice read permission and each selected Customer's read permission.

Candidate discovery includes submitted saved-positive headers **or** currently
positive active Customer/Receivable references, grouped by actual company,
account, party, reference and currency. A stale zero header cannot silently hide
real debt. The native positive write-off ceiling applies to either candidate
source in account units. Each selected header must exactly match its current
recorded account balance and actual Account company/type. Unknown/missing/stale
balances require one translated review with a canonical English diagnostic.

For company-currency accounts, native row fields and threshold behavior remain
unchanged. The complete pinned native draft builder still creates party credit
rows, their original invoice references and one unassigned counterleg. The guard
does not post that draft, choose a write-off expense account or claim a balanced
final Journal Entry. An advance marker cannot hide a real remaining receivable.

The native bulk builder adds account quantities to one blank counterleg. Until
its complete foreign-account rate/FX/counterleg lifecycle is qualified, a selected
account currency different from actual Company currency requires
`receivable_writeoff_currency` review. This is a deliberate new hold, including a
single foreign-account row; treating its quantity as company currency would also
be wrong. Invoice currency may differ when the selected AR account is in company
currency: the actual company/account balance is still preserved. Foreign-unit
write-off support remains unfinished engineering, not accepted narrowing of the
release requirement.

Example: original230, final230, fiscal deduction115 and original collection50
leave actual source debt115 and final debt180. The frozen previous application
returned only the final; the new selection retains both. Neither fiscal XML,
VAT, bank balance nor posted GL/PLE changes.

## Dunning

The existing public wrapper delegates the original native mapper without an
advance-marker ban, preserving source/target/ignore-permissions arguments and
result identity. The Dunning controller checks recorded debt **before** its
native validation. Optional-schema absence keeps native validation unchanged.
The supplementary guard always requires its own invoice/Customer reads; the
native mapper flag does not bypass this financial read boundary.

Submitted non-return invoice identity binds actual company/customer/account,
read permissions and native match predicates. Current debt must be positive and
equal the saved header. A row is bound to an existing Payment Schedule child of
that invoice and `payment_schedule` field, with a matching saved due date before
the Dunning posting date. Repeated schedule identities, changed amounts, another
invoice/customer/company or future dates require review before native interest.

One saved term retains the native mapper's explicit convention: the requested
overdue amount is the current saved invoice debt even when the single schedule
amount is stale. No schedule is repaired. Multiple terms retain their saved
amounts; their total must equal current invoice debt, requested amounts must
match their own terms and the requested total cannot exceed invoice debt. The
guard does not invent a distribution for stale multi-term history. Native
interest, fees, contact services, letter settings and dunning levels remain owned
by ERPNext after this check.

Invoice, Dunning and account currency must agree. The native mapping labels rows
in invoice currency while taking invoice outstanding in account units. Different
units therefore require `receivable_dunning_currency` review until independently
qualified historical conversion is available. Current-rate multiplication or
relabelling cannot resolve it. A coherent USD invoice with USD AR remains
supported, as does SAR/SAR; USD invoice with SAR AR is an explicit new hold.

## Test ownership and retained gates

Full pinned ERPNext15/16 Journal Entry selection/draft and Dunning validation/
math/mapping bodies are recorded with file/body hashes in the two
`receivable_*_native_oracle.json` fixtures. The existing actual original/final
posting fixtures supply owned GL/PLE, receipts and saved debt. The mapper is a
declared ORM service seam executing native table conditions and postprocess;
contact/dunning-history services and fixed native clock are explicit seams.
This does not prove an installed document lifecycle, mapper permission resolver,
foreign journal GL or actual email/bank operation.

Ten obsolete assertions from `TestAdvanceReceivableExclusions` are retired from
the unregistered installed-only smoke file. Their old ban/filter requirements
contradicted the recorded readers. Qualified selector/report/write-off/Dunning
suites now cover those consumers. The legacy row-filter export's two contracts
move to the registered site-free selector suite. The export itself remains for
compatibility pending the later full dependency inventory. The frozen previous
application and all original financial/review oracles remain unchanged. Other
installed-only mapping/cancellation smoke tests are retained, not run or claimed
as qualified by this package.

Foreign-unit write-off, historical Dunning conversion, multi-term repair,
refund/final FX cents, cancelled/reposted/reconciled debt and linked-Dunning
resolved/reopened/payment lifecycle remain open. No Workstream4 transition or
installed/SDK/scanner/adoption/authority acceptance follows from these guards.

## Verification — 2026-12-28

The final combined private run passed **242 cases in163.95 seconds**:46 write-off,
58 Dunning and138 payment/reconciliation selector regressions. The final affected
local run passed **159 cases in1.38 seconds**, including read/fallback/translation,
framework, legacy-export and mandatory offline-guard contracts. Registration is
306 local /158 private /fixed81; the fixed profile was not rerun. These are source/
owned-SQL checks, not installed acceptance or final journal-posting evidence.

Write-off controls compare native threshold/row fields and full native draft
population across both pins, source collection levels and company-account invoice
units. Frozen previous code independently reproduces the lost115 original debt.
Stale zero/positive headers, read denial and foreign-account holds are covered.
Dunning controls compare native interest/totals across both pins, one/two terms,
SAR and USD account units and collection levels; fully settled originals leave
the claim. Duplicate/wrong terms, modified amounts/dates, wrong company/customer,
stale invoice/schedule balances, read denial and unit mismatch fail before native
interest/metadata. The native mapper's single-term230-to115 correction executes
unchanged through the declared ORM seam.

An initial private write-off comparison had36 passes and8 raw-SQL Decimal versus
Frappe-decoded float mismatches. The control now uses the installed NEWDECIMAL
float codec, without amount rounding. The intermediate shared182-case run passed.
The first Dunning run had45 passes and one fixture-clock/System Settings lookup
failure in the16 predicate. A fixed date/time-zone service replaced that undeclared
installed dependency; no native predicate/body changed. The complete242-case
final run above includes all those controls and the additional boundary cases.

Five immutable baseline/review/FX/principal witnesses match, native file/body pins
match, changed Python sources parse and diff checks pass. The readonly live
witness retains HEAD56e27b9, address hashd4360df7 and signature hashcf0729ae, with
the same earlier tooltip/sign_invoice dirty paths. No live file/site/schema/DB,
Bench/worker, installed Company or authority API operation occurred. Every data
statement belongs to a newly fixture-owned TCP-disabled MariaDB with its private
registered Unix socket; mandatory guards deny site initialization and external
network.
