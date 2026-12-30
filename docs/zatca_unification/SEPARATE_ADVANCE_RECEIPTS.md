# Separate advance-account receipts — 2026-12-21

The subsequent [SEPARATE_NATIVE_RECEIPT_UNITS.md](SEPARATE_NATIVE_RECEIPT_UNITS.md)
adopts the shared native nonfunding precision and independent Dunning/receipt-FX
roles for qualified separate-account receipts/refunds. The original source and
clearing checks remain; the later proof narrows the initial fee/FX boundaries
described here. Workstream3 remains active.

Workstream3 remains active. This package joins qualified separate-account
receipts to the existing advance funding budget. It adds a narrowly checked
native PaymentEntry currency compatibility override in DEV. No live source,
site/schema, Company, worker, installed rehearsal or authority call is changed.
Adoption and the later installed/SDK/fictional-company gates remain separate.

The later qualified Receive-reference FX journal reader and native journal
currency work are documented in
[ADVANCE_REALIZED_EXCHANGE.md](ADVANCE_REALIZED_EXCHANGE.md). They narrow the
exchange-journal boundary below; other modes and signed dimension reclassifications
remain open.

## Native boundary findings and intended financial change

Qualification now executes the pinned native AccountsController.get_gl_dict,
PaymentEntry.build_gl_map, separate reference-clearing builder, toggle/rounding
and GL currency validation. Earlier receipt tests declared GL metadata as a seam;
their synthetic transaction headers alone did not prove native metadata output.

The complete native15 build leaves transaction headers absent on its own
receipt rows. Native16 fills the main build's headers, but its later separate
clearing follows another batch and does not use that finalizer. The new
`ZatcaPaymentEntry` override retains the native runtime selector's currency/rate
on newly built rows when missing. Explicit positive native rate fields are
preserved, including16's party-row target rate. Conflicting currencies or invalid
explicit rates hold. No monetary amount or exchange rate is recomputed.

Both pinned versions reuse a dictionary while reversing a Sales Invoice credit
into a separate advance-account debit. They clear base/account credit but leave
the credit transaction field. For a115 allocation, its counterpart has debit115
and credit115 in transaction currency, although base/account have debit only.
The separate batch therefore has a-115 transaction imbalance despite balanced
base/account amounts. The native base balancer does not reject that imbalance.

`clear_copied_advance_transaction_side` removes only this proven inactive copied
credit field on a newly built Customer/SalesInvoice separate clearing pair.
It requires the exact source/destination identities/references/detail, equal
native credit/debit vectors and zero inactive base/account sides. Already fixed
native pairs pass unchanged. Unknown shapes hold and half-built new pairs are
removed from the caller's map on failure. Native insertion/rollback remain with
the caller; no transaction ends in this adapter.

This is an intentional **transaction-currency GL correction**, requiring
adoption review. Native bank, base/account amounts, fiscal net/VAT and invoice
financial XML are unchanged. Historical GL is never repaired by the reader.
Old records without usable currency/date/pair evidence remain review cases.

Native Round Off is a separate boundary: it can add a base-only row after the
PaymentEntry currency finalizer. GL.validate_currency supplies that account's
company currency, while transaction currency remains empty and transaction
amounts are zero. The reader accepts this exact configured Round Off role with
zero transaction sides (also labelled company/invoice currency), retaining its
recorded base/account cent. It does not infer nonzero foreign money from a
missing currency or recalculate a foreign amount.

## Actual payable and receivable evidence

`advance_separate_collection` handles saved Receive receipts whose separate
Customer account is Payable. Original/other invoice AR accounts must be
Receivable and have the same recorded account currency as the native separate
account. The existing external reader locks saved receipt/children, complete
active GL and active PLE after the ordered original locks.

Every saved reference owns an exact AR credit/separate-account debit pair,
including actual accounts, detail name, customer/company, all GL dimensions and
base/account/transaction amounts. Its GL dates must match the saved reconciliation
effect date; initial separate-account credits match the saved receipt date.
The native fallback that writes a missing reconciliation date is never called
from this read-only path. Unknown/missing dates require legacy review.

Actual GL and actual PLE are compared independently per account, reference,
detail, shared dimensions and posting date. Payable uses the native credit-minus-debit sign;
Receivable uses debit-minus-credit. A customer aggregate cannot conceal swapped
accounts, missing sides or a payable sign error.

Only after that proof, an ephemeral ordinary-receipt view projects invoice AR
legs to the source funding units and nets the separate account's residual.
The same ordinary bank/header/cash contract validates that view. No projected
GL/PLE is inserted, and the original saved separate-account declaration stays
in the immutable collection observation for posted rechecks.

For receipt230 with only50 cleared to the original, source funding is50 and the
remaining180 stays the receipt's payable credit. A final using fiscal115
transfers50; original outstanding is115 and the unpaid final180. If65 was also
cleared directly to that final and115 remains unallocated, final outstanding
is115. Its independent65 is not transferred again. A linked but wholly
unallocated receipt supplies no original funding.

Source/final account bridging, conserved funding history, exact last base cents,
current outstanding finalization and final-return reversals reuse the existing
shared writer/budgets. No separate invoice tax/discount path is introduced.

## Qualified boundaries and remaining scope

Private qualification covers SAR/USD receipts, same/different final AR, partial
and full original funding, other invoice references, unallocated liability,
local AR/separate accounts with a real USD bank vector, repeated allocations,
both final-return targets, current RR/RC reconciliation reads and byte-identical
financial XML. Native15/16 monetary/metadata/PLE/outstanding bodies execute over
owned DECIMAL tables. Master metadata, ORM/insertion, regional/app fields,
status/dunning/notifications and the installed lifecycle remain explicit seams.

The fixture follows native posting's two batches: own receipt first and separate
clearing second. Combining them before balancing could incorrectly feed the
copied transaction imbalance into a new Round Off row. Empty clearing batches
are skipped like native make_gl_entries. The loader exports16's PaymentEntry
mapper under a distinct alias, preserving the Sales Invoice mapper's overwrite
semantics; a specific test proves this namespace boundary.

Separate-account Pay/refund, reverse-payment and order/Advance Payment Ledger
references, external invoice/credit offsets, receipt taxes/deductions/write-offs, exchange journals, third-
currency accounts and missing transaction vectors still require their own
provenance/compatibility work. Complete cancellation/repost/reconciliation/report
and custom/legacy lifecycles, native final FX disposition and the remaining
WORKSTREAM_3 requirements remain active. Hook ownership/coexistence also needs
the later installed ERP15/16 gate. Nothing here approves the original240 or
nominal80 financial differences, release adoption or a Workstream4 transition.

The mandatory guard denies network/site initialization. Private MariaDB has
TCP disabled and a fixture-owned Unix socket; DDL precedes every voucher.

## Verification evidence

| Check | Result | Exact log |
| --- | --- | --- |
| Native compatibility characterization/correction plus seven affected local suites |487 passed /143.79s |`/tmp/zatca-axis3-separate-local-final.log` |
| Ten affected private native SQL/posting suites |627 passed /361.35s |`/tmp/zatca-axis3-separate-private-final.log` |
| Ordinary/separate receipt suites after the final posting-date proof |225 passed /128.99s |`/tmp/zatca-axis3-separate-current-date-final.log` |

The final225 includes100 new separate/native-boundary cases and125 existing
ordinary receipt cases. It adds one posting-date corruption case to the broad
627 set; the other403 broad cases are unchanged. Counts overlap:628 distinct
private cases are qualified, not627+225. The51 new local cases include12 exact
native before-correction characterizations,24 base/account preservation/currency
combinations and15 conflict, atomicity, already-fixed and mapper-alias checks.

The100 private cases comprise40 allocation/currency/final-account combinations,
4 exact last-cent closures,4 other-reference cases,8 local-party/foreign-bank
combinations,22 document/GL/PLE/role/date corruption holds,4 actual ordinary
native-metadata cases,4 unallocated linked receipts,8 final-return target cases,
4 current RR/RC reconciliation cases and2 byte-identical financial XML checks.

Original financial baseline2e97708, the FX/principal fixtures and both240-review
hashes were rechecked unchanged. Existing upstream file pins remain unchanged;
additional whole native method closures are pinned in the same manifest.
Selection:300 local/151 private/the unchanged fixed81 suites. The fixed profile
was not rerun here. These are engineering proofs with the declared seams,
not installed ERP15/16, authority, SDK/scanner or adoption acceptance.
