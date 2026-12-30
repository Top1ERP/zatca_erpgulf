# Original-allocated external receipts — 2026-12-20

Workstream3 remains active. This package replaces the blanket external-receipt
hold for qualified ordinary Payment Entries with recorded cash provenance. It
does not authorize a live migration, authority call, installed rehearsal or
adoption. All development and fixtures remain isolated and offline.

The subsequent qualified separate-account Receive reader and native metadata/
clearing compatibility work are documented in
[SEPARATE_ADVANCE_RECEIPTS.md](SEPARATE_ADVANCE_RECEIPTS.md). They narrow the
separate-account boundary below; Pay/reverse/offset and other modes remain open.
Recorded ordinary Dunning fee receipts/refunds are additionally qualified in
[ADVANCE_DUNNING_FUNDING.md](ADVANCE_DUNNING_FUNDING.md). Their fee and own-credit
counterlegs are verified without becoming original-advance cash. Other deduction/
tax requirements remain open. The subsequent ordinary bank/own-credit unit
contract is qualified in [ORDINARY_RECEIPT_UNITS.md](ORDINARY_RECEIPT_UNITS.md).

## Ownership and the accounting change

The original advance's own POS cash/write-off reader stays in place. The new
`advance_payment_collection` reader joins external receipt/refund observations
to that same shared funding budget and the existing paired settlement writer.
It neither creates a receipt nor allocates a previously unallocated payment.

For an original230 with receipt230, where only50 is allocated to the original,
a final using115 of fiscal advance now transfers50 of recorded collection. The
other180 stays unallocated to the receipt; it cannot be claimed as advance cash.
The original ends at115 outstanding and the unpaid final at180. If the receipt
also allocated65 directly to that final and leaves115 unallocated, the final
ends at115, not0. Its separate native65 is not transferred a second time.

Previously these original-allocated external receipts were explicitly held by
`advance_settlement_external_collection`. This is a deliberate admission change
and a per-voucher receivable change for newly supported receipts, not an assertion
of unchanged old admission/output. Fiscal net, VAT,386 references/XML and original
receipt/bank amounts are unchanged. No new tax/FX rounding or tolerance is used.

## Current evidence, not a linked Payment Entry field

The caller first locks the ordered original advances. Discovery locks active
non-Sales-Invoice GL against the original's company/account/customer/reference.
Every discovered Payment Entry is loaded with `for_update=True`, including saved
references/children. Complete active receipt GL and active PLE are separately read
with `FOR UPDATE`; no caller transaction is committed or isolation changed.
Missing/cancelled receipts with active GL fail rather than disappearing through
a submitted-parent join. Unknown voucher types remain an explicit hold.

The saved header binds company/customer, Receive/Pay direction, actual party and
bank account/currencies, amount totals, reference totals and native ledger
counterlegs. A Bank/Cash account is required. Each saved invoice allocation must
match its actual GL reference and account amount; GL base allocated totals also
match the saved header. The complete voucher must balance in base/transaction
currency, with only its recorded bank, receivable and native base-only Round Off
roles. Current PLE must match GL per reference/detail/standard and shared installed
custom dimension and base/account amount, including the receipt's still-unallocated
credit. A GL-only historical dimension stays in its source resource vectors;
its absent PLE field is not fabricated.

Only GL legs actually against this original enter its cash pool, with all their
recorded GL dimensions. Another invoice's allocation and unallocated credit are
verified as part of the receipt but contribute no source funding. A native Pay
refund has the opposite resource sign; shared funding conservation prevents it
from legitimizing overdrawn allocations. Final returns reverse the exact recorded
funded share, which becomes reusable without reversing unrelated source cash/VAT.

The effective immutable observation also binds the saved declaration. Posted
verification reloads it and rejects drift even when fiscal release vectors stay
the same. Observations are internal evidence, not payment authorizations.

Pay references can use native negative credit-balance amounts; native GL toggling
determines their actual positive AR/refund legs. The reader also preserves
recorded positive Pay references, but never changes their signs in a saved
document. Mixed positive/negative invoice offsets remain held because cash alone
cannot classify their noncash offset portion. Monetary-builder qualification does
not assert that a full installed lifecycle admits a particular saved refund.

## Currency boundaries

PaymentEntry's transaction-currency fields are runtime-derived rather than saved
header fields. The reader follows its saved-account currency precedence and
requires the existing GL transaction currency to equal the advance invoice's.
It performs no monetary rate calculation and never divides a local amount to
invent a missing foreign-currency amount. Base/account identities and recorded
currencies must agree on every leg. The existing final AR bridge can independently
use a different account/company-or-invoice currency.

Current qualification includes ordinary SAR/SAR and USD/USD party receivables
with SAR bank counterlegs, plus USD invoices with local AR and a USD bank when
their existing GL genuinely retains USD transaction amounts. Local/local receipts
against USD originals remain held instead of deriving USD by division. Tests cover
full/partial original allocations, unallocated money,
other invoice references, native refunds, final returns and cumulative releases.
The last USD collection share retains the exact recorded base cent, e.g.
359.20 followed by359.19 from a718.39 original receipt.

## Qualification and remaining requirements

The fixture runs pinned ERP15/16 receipt monetary builders, native GL/PLES
mapping/creation, outer final posting and full outstanding CTE over owned DECIMAL
tables. Saved receipt headers/references use an explicit ORM seam with actual
private SQL current reads. Master metadata, insertion and native
status/dunning/notifications remain seams. Tables are created before any voucher;
MariaDB has a private Unix socket, TCP disabled and no configured tenant access.
The mandatory guard denies external network and site initialization.

This is not complete installed PaymentEntry/reconciliation/cancellation acceptance.
Separate advance-account movements, taxes/deductions/write-offs on external
payments, nonzero exchange journals, payment transaction currencies lacking the
original's invoice-currency vector, direct-original self credits and native final
FX disposition remain explicit engineering requirements. Full report semantics,
custom/legacy advance adapters, other Workstream3 financial requirements and later
installed/SDK/fictional-company/adoption gates remain open.

## Verification evidence

| Check | Result | Exact log |
| --- | --- | --- |
| Seven affected local financial/compatibility suites |436 passed /91.56s |`/tmp/zatca-axis3-external-receipt-local-final.log` |
| Nine affected private native SQL/posting suites |527 passed,1 missing-receipt fixture failure /257.95s |`/tmp/zatca-axis3-external-receipt-private-final.log` |
| Complete affected orphan/funding suite after fixture correction |38 passed /19.12s |`/tmp/zatca-axis3-external-receipt-orphan-final.log` |

The one failed old test represented a missing Payment Entry with a dictionary
`KeyError`. The new reader opens that receipt, so its fixture now models Frappe's
actual `DoesNotExistError` and asserts `for_update=True`. The unchanged production
reader translates that exception to the same review/hold before extending GL;
its guard is not relaxed. Only this test boundary changed after the broad run.
The whole38-case suite then passed. Counts overlap:528 distinct private cases
are qualified across these runs, comprising125 new receipt cases and403 earlier
cases; the38 recheck is not another38 distinct cases.

The125 cover32 ordinary currency/allocation/target combinations,4 other-reference
cases,24 refund/sign combinations,4 final-return/reuse cases,25 conflicting
document/ledger/role/offset cases,2 posted declaration checks,4 cumulative
last-cent closures,4 fully cancelled receipts,4 real RR/RC old-snapshot cases,
8 local-AR/foreign-bank combinations,2 absent foreign-vector holds,4 own-POS plus
external-receipt compositions,2 overdrawn-history holds,2 byte-identical financial
XML/original-reference checks and4 shared custom-dimension cases.

The pinned native PaymentEntry transaction-currency selector is also executed
unchanged in15/16; its shared function SHA256 is
`86c931282bb5d513de980b86784ee3191a0b2354bb0511253b3b70a268768574`.
Existing file pins and original financial/FX/principal plus both240-review hashes
remain unchanged. Manifest:299 local/150 private/the unchanged fixed81 suites;
the fixed profile was not rerun here. No installed, authority, release/adoption
approval or Workstream4 transition is inferred.
