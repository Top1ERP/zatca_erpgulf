# Recorded foreign units across native later reconciliation

The separate-account retained-credit follow-up is qualified in
[SEPARATE_RECONCILED_CREDIT.md](SEPARATE_RECONCILED_CREDIT.md), with independent
real-current-header and retained-unit proof. Its source/policy limits remain
explicit; broader mixed-unit/reverse/history requirements are not retired.

Workstream3 remains active. Ordinary foreign-AR Receive reconciliation now
proves its retained GL frame and recalculated current saved/PLE frame separately.
It reuses the ordinary receipt monetary validator, role ownership and native
rounding helpers; it does not repair either ledger or fetch a rate.

## Native discrepancy and intended admission

Both pinned native15/16 callers retain the original GL, recalculate unallocated
credit from rounded base minus current allocations and rebuild PLE. Account
quantities retain SQL scale9. Therefore the whole party-account quantity in old
GL can differ from current PLE even when Company base and fiscal cash are
conserved. The original source probe proves that difference before requiring
the new attribution. Eight initial source cases reproduce the old ordinary
reader's `advance_payment_reference_ledger` hold.

The new admission preserves the added allocation as original-only cash. It does
not equate raw bank/own-credit quantity with a fiscal or Company amount, and
never coerces internal account quantity to cents. Original invoice allocations
retain their existing fiscal-cent contract.

## Two independently checked frames

`reconciled_foreign_units` requires the recorded invoice currency to be the AR
account/transaction unit, a supported Company/invoice bank unit, ordinary Receive,
and the unchanged date/dimension scope. Matching direct GL/PLE returns to the
existing observer without another attribution. An allocated-total increment
and proper ordered saved reference prefix must explain older GL invoice Q.

One supported pinned native rounding kernel must reproduce every recorded base
group from the actual prefix/reference quantities and saved party rate. An equal
whole receipt base cannot hide a cent moved between invoices. Candidate values
are checked only; they are not emitted as replacement ledger amounts.

The old view uses real retained GL, its exact own-credit Q/base and the actual
saved reference prefix. The same ordinary monetary validator checks bank,
old unallocated formula, fee/receipt-FX roles, all base/account/transaction sides
and voucher balance. Its old PLE mirror is explicitly only a shape input for
that monetary check; it is not represented as a retained historical PLE.
An internal validation-only option permits the old prefix to predate this
original's first allocation. Actual current funding still requires the source
reference through the unchanged ordinary default.

Real current PLE identity is separately proved. Current original transaction
amount is its recorded same account/invoice unit. The residual own transaction
budget is retained from the old explicit party transaction vector after those
allocations, and must reproduce native rounding of the real current own Q.
This checks a retained vector budget; it does not create an unknown foreign
vector or convert a missing amount from a new rate. Current base groups,
whole party base, saved header and native own-credit equation must all agree.

Current attribution then passes through the ordinary observer again with real
current PLE. Dunning fees and receipt-local exchange remain nonfunding roles.
Reference-specific exchange evidence retains its existing independent custody
and is applied once. The later ordinary native caller/creator follow-up is
qualified in [RECONCILED_REFERENCE_EXCHANGE.md](RECONCILED_REFERENCE_EXCHANGE.md);
it distinguishes funding correction from physical-voucher outstanding totals.
The outstanding comparison uses only complete qualified current attribution
for those receipt keys. Historical GL is never retargeted.

## Joined native evidence

Current controls cover both versions, initially unallocated/partly allocated
receipts, optional Dunning fees and bank amounts producing either receipt-FX
side. A115 fiscal deduction transfers only the original's current allocation;
the original closes to0 and final outstanding retains230 minus actual cash.
Original receipt GL and final financial XML remain exact.

Native reconciliation after a partial final adds3 to the earlier5. The next
final transfers3USD /9.37SAR, retains the earlier225 due and leaves227 due on
the new final. Current original outstanding closes to0 without a hidden carrying
cent. The original receipt GL and financial XML stay unchanged.

Conflict controls reject old/current own Q drift, even when both current header
and PLE are edited by one nanounit; compensated old/current base edits; compensated
old invoice/own transaction edits; missing transaction currency; changed rate;
reordered references; bank/fee transaction and current date drift. No reader
write occurs. Actual native own GL uses NULL reference fields while current PLE
explicitly references the Payment Entry; mutation controls target those actual
different storage forms and verify that the intended historical row is touched.

## Remaining contracts and gates

Company-unit AR against a foreign invoice, Pay/reverse/removed or reordered
history, changed reconciliation dimensions/date/settings, separate-account later
reconciliation, remaining linked-FX lifecycle variants, full write-off reconciliation,
unsupported residual vectors and all wider WORKSTREAM_3 requirements remain open.
This package does not treat arbitrary GL/PLE disagreement as native history.

The pinned native caller/amount/GL/PLE/final bodies execute with existing explicit
ORM naming/loading/save, contact/default, metadata/precision and master-policy
services on fixture-owned TCP-disabled MariaDB/private Unix sockets. Mandatory
offline guard denies external network and site initialization. Installed lifecycle,
SDK/scanner, fictional-company restore/adoption and authority acceptance remain
separate gates. No live source/site/schema/configuration/service or authority
request occurs.

## Verification

The initial foreign observation selection passes eight in10.75s. Joined foreign
and earlier same-unit controls pass62 in66.22s. After corrected test-block
placement and native NULL own-GL reference targeting, the expanded selection
passes86 in89.45s. Receipt-FX and cumulative native additions bring the focused
selection to106, passing in112.23s:52 foreign and54 earlier same-unit controls.
These runs overlap and must not be added.

The final affected local selection passes542 in90.57s. The final broad private
selection passes841 in647.28s:52 foreign,54 same-unit reconciliation,73
outstanding-refresh,84 separate-native-unit,70 receipt-FX,18 shared-unit,46
Dunning,125 ordinary external,165 reference-exchange,134 separate-account,
8 native numeric persistence and12 ordinary collection controls. Counts overlap
the focused runs and must not be added.

Registration is318 local/171 private/1 UI. Changed Python syntax/diff checks
pass. The five immutable baseline/review/legacy witnesses and read-only live
HEAD/dirty/address/signature witnesses match. Unchanged fixed81 and UI VM were
not rerun. Workstream3 remains active; no installed or external acceptance is
inferred from this local source/SQL evidence.
