# Recorded principal after native merging — 2026-12-19

Workstream3 remains active. The recorded-component reader now distinguishes
principal and settlement sides within a merged receivable row. This is adopted
in the existing GL planner/readback path in DEV. It does not activate the staged
collected-cash transfer policy. No live site/source, receipt, schema, worker or
authority API is changed.

## Reproduced admission defect and resulting behavior

Native Sales Invoice merging can combine ordinary principal debit and POS cash/
write-off credits in the same AR row because those entries share its accounting
merge key. A fully paid230 invoice can therefore retain debit230 **and** credit230
in one recorded row, with net0. Multiple bank modes and a write-off can merge
there too. The retained `against` display text can be `DEFERRED`, inherited from
the first ordinary row; it does not identify a cash account or prove collection.

The previous `_principal` selected a row by the sign of debit minus credit. It
lost a valid paid invoice's principal at net0, or interpreted a rounding residual
as the row's entire principal. That produced a false recorded-ledger review even
when all original amounts existed and reconciled. The12 positive SQL cases
reproduce the old hold with an exact frozen prior function closure.

The current reader selects the actual recorded debit side for ordinary principal
and the recorded credit side for an original advance credit note. Each side
retains its own base/account/transaction amounts and dimension key. The opposite
settlement side remains with other bank/cash/write-off/stock movements and must
still balance in base and transaction currencies. The independent source gross,
net and VAT checks, component capacity, account currency, current locks, orphan
checks and before-commit posting verification remain active.

No side is reconstructed from source grand total, current exchange rate, a Paid
status, QR, a receipt name or display text. A genuinely missing or conflicting
side still holds. There is no new rounding tolerance, GL mutation, receipt
allocation or automatic history repair.

**Admission difference:** the qualified merged paid originals and merged
credit-note/refund principals become usable instead of being falsely held.
Already-supported release money remains unchanged; two115USD fiscal releases
still consume359.20 then359.19SAR and close the recorded718.39. The actual bank
and write-off rows are not consumed as fiscal income/VAT/principal.

## Qualification and boundaries

The positive12 cover15/16, SAR/SAR and USD with USD/SAR receivables, two bank
modes, with/without a write-off. Actual pinned ordinary/cash/write-off builders,
native balancing, native merger and toggle execute before fixture-owned SQL
insertion. The actual application reader, allocation planner, merger and posted
readback then process two releases. This supersedes the earlier unmerged-source
boundary for these scenarios; it is not installed ERP acceptance.

Eight negative cases retain review before extending the caller's map for a
missing principal, incorrect transaction side, negative saved side or an unpaired
cash credit. Credit-note cases also execute native cash refund and merging,
covering both directions of principal selection. Those cash/refund cases verify
the fiscal budget, not the complete business receipt/refund workflow.

The prior function is retained as `fixtures/advance_principal_f89da88.py`, exact
closure from `f89da88dcf3ca3c01b41c5e4634e3ec5f22190d2`, SHA256
`4584f9e6467147021fa9ab45bbf7cdeb98f05d83ff68a4696f6004821239c4c2`.
Comparison uses actual stored DECIMAL(21,9) rows, not transient binary-float
addition noise. This frozen closure characterizes an admission defect; it is
not a financial approval oracle. The original six financial closures, old FX
oracle and both240-case review matrices are unchanged.

Successful verification (counts overlap):

| Run | Result | Log |
| --- | --- | --- |
| Merged/principal source, receipt, projection and posting private suites |148 passed /65.65s |`/tmp/zatca-axis3-pos-merged-principal-private-final.log` |
| Cash/fiscal kernels, native financial pipeline, reference groups, reversal and balances |322 passed /84.68s |`/tmp/zatca-axis3-pos-merged-principal-local-final.log` |

The private148 includes12 merged positive cases,8 new negative cases and4 new
credit/refund variants; these add24 to the earlier124. The prior four ordinary
credit-note cases still run. No fixed-profile/browser/installed repeat is claimed
for this reader-only change. Tests use the mandatory offline
guard and new TCP-disabled Unix SQL. Business ORM, account metadata and insertion
remain declared seams. No real Company/site, installed posting or official SDK
qualification is asserted.

## Required followup within the same workstream

The collected-cash reader must not classify actual cash from the merged AR net,
its whole credit side, or `against` display. A write-off is not a bank receipt.
Attribute declared payment modes to actual recorded bank/cash counterlegs and
match their currencies/dimensions to settlement, including native merging and
partial/returned collection. Credit-note cash refunds must reduce the available
collection pool; they are not merely fiscal principal consumption.

Native change/refund adjustments that merge into the **principal direction**
still need separate attribution. The exact source/principal checks keep ambiguous
data on review; this increment does not reconstruct missing sides or declare
every old netted/merged history supportable. Keep the existing orphan check when
adding the separately bound pair and complete final cash/FX/rounding/report
reconciliation described in ADVANCE_COLLECTED_CASH_PLAN.md. All other
WORKSTREAM_3.md obligations remain; no workstream4 transition.
