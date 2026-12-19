# Collected advance cash planning — 2026-12-19

Workstream3 remains active. This package joins native receipt monetary builders
to the private ledger qualifications and adds the pure collected-cash planning
kernel. It is a dependency for the runtime settlement change, **not adoption**
of a new posting policy. Actual posting and final admission still need the
attributed cash reader, paired-leg verification and final cash/rounding contract.
No live source/site, Company, receipt, schema, worker or authority API is changed.

## Native linked receipt is separate from original POS collection

Both native versions now execute their actual PaymentEntry party/bank builders,
base reference calculation and exchange-rate selector at the already pinned
commits. They then execute native pre-insertion balancing, native Payment Ledger
mapping and native outstanding SQL over fixture-owned GL/header tables.

The receipt is230, original advance230, final230 and fiscal prepayment115:

| Actual native receipt allocation to final | Current original / final outstanding, in invoice/party currency | Still-unallocated receipt credit |
| --- | --- | --- |
|0 |115 /230 |230 |
|115 |115 /115 |115 |
|230 |115 /0 |0 |

This verifies the separate cash allocation semantics. It does not approve every
fiscal/receipt combination or duplicate an already allocated native payment.
Company/SAR and USD/USD party-account cases run in15 and16; separate advance
party accounts, actual receipt creation, installed permissions/reconciliation,
fees, taxes, bank-account changes and native exchange-journal insertion remain
outside this12-case qualification.

At3.123456 the partially allocated USD receipt needs an actual native0.01SAR
Round Off debit during `save_entries` balancing. Tests execute that body, rather
than persisting its earlier unrounded unallocated multiplication as a completed
ledger. This rounding is owned by the native receipt; the planner does not alter
VAT, fiscal allocation or earlier receipt fields.

Public pinned native source:
[v15 PaymentEntry](https://github.com/frappe/erpnext/blob/572d8530b6258231e31f294474cc1818f693d10b/erpnext/accounts/doctype/payment_entry/payment_entry.py),
[v16 PaymentEntry](https://github.com/frappe/erpnext/blob/ade850bbd6a7412e9994a9637d2c5c713771632a/erpnext/accounts/doctype/payment_entry/payment_entry.py).
The source manifest retains both full-file and individual method hashes. ERP16
is public source under `/tmp`, never an installed package or network test fixture.
Qualification must prepare the pinned files before invoking the offline guard.

## Pure cash budget and partial reversal

`advance_ledger_budget.plan_collected_cash_transfer` accepts only attributed
recorded receivable vectors, prior recorded transfers and an exact Decimal cash
target. The calling service must establish provenance and collection mode; a
saved status, linked receipt name or fiscal PrepaidAmount cannot supply this
pool. In particular an unallocated linked Payment Entry is not cash settled
against the original invoice.

The plan caps a new transfer at actual remaining collected cash. It preserves
base, account and transaction currencies and dimension keys. The same shared
recorded-vector apportionment now serves fiscal components and cash, retaining
the existing component results. No historical rate is recomputed. For230USD
recorded as718.39SAR, two115 transfers use359.20 then359.19. A fiscal115 request
with only50 collected transfers at most50; missing cash is never invented.

`plan_collected_cash_reversal` uses actual original/prior cash vectors and the
remaining fiscal return budget. For50 funded within a115 fiscal allocation,
a57.50 fiscal return reverses25 cash, not all50. Reversing the other half takes
the exact remaining78.08SAR after the first78.09 of the original156.17. A final
return closes all recorded cash/base cents. Unknown keys, wrong currencies,
overdrawn/mis-signed components, unbound base-only cash tails and inconsistent
fiscal targets hold with static English codes.

These pure helpers neither read ERP, authenticate evidence, select credentials,
claim acceptance nor authorize a voucher. Their low-level negative-direction
target is a cash amount; partial fiscal returns use the proportional reversal
helper. Runtime adoption is still required, not deferred for user permission.

## Paired settlement proof and required runtime integration

An additional24 private cases join the kernel to recorded native POS cash and
the actual fiscal component release, keeping that release against its original
advance. Two **test-local** receivable legs represent the proposed transfer:
debit the original and credit the final by the same recorded vectors. Total
receivables and every fiscal income/VAT/release vector stay unchanged.

For50 collected and115 fiscally allocated from230, the proposal changes original/
final outstanding from65/230 to115/180. For230 collected it changes-115/230 to
0/115. Fully settling a foreign final with local receivable still reproduces
the distinct final-0.01SAR counterexample; this package does not fix that final
settlement rounding by borrowing a tax cent.

The existing posted-component guard **rejects** those test-local extra legs.
Tests assert that rejection. No callback, bypass or relaxed guard makes the
prototype an authorized posting. Required next implementation:

1. Read and attribute original cash and prior paired transfers with current
   source/child/receipt locks and normal access, separating direct POS and
   linked-receipt modes. Preserve unknown historical attribution as explicit
   review; never reconstruct it from remarks or operational Paid status.
2. Keep the fiscal receivable against the original. Give both cash legs an
   execution-independent Data attribution bound to the saved allocation. The
   existing against-original orphan check can then remain effective without
   a new Company counter field or an unconditional retarget of old GL.
3. Independently validate the pair, its final/return target, every currency/
   dimension and prior consumption before extending the GL map. The original
   fiscal-component comparator must exclude only a separately verified pair,
   never ignore arbitrary additional receivable rows.
4. Reverse the actual funded portion on partial returns and preserve native
   cancel/repost transaction ownership. Qualify final native cash/FX/rounding,
   report and receipt-allocation consumers before announcing accounting closure.

Successful verification (counts overlap):

| Run | Result | Log |
| --- | --- | --- |
| Cash/fiscal kernels, native financial pipeline, reference groups, reversal and balances |320 passed /83.63s |`/tmp/zatca-axis3-cash-foundation-local-final.log` |
| Final kernel including two additional fiscal/cash consistency guards |67 passed /0.36s |`/tmp/zatca-axis3-cash-kernel-final.log` |
| Receipt collection, receivable projection, component SQL and native posting |124 passed /53.06s |`/tmp/zatca-axis3-cash-foundation-private-final.log` |

The private124 comprises12 new receipt cases,24 new paired-leg/kernel cases,
24 earlier discrepancy characterizations and64 existing release/posting cases.
The local320 includes65 earlier kernel cases; only the later67-kernel run adds
the two final guard cases. No larger total or new installed/fixed-profile pass
is inferred. Tests remain synthetic at
master/ORM insertion/status boundaries; no installed lifecycle or official SDK
acceptance is asserted. The original240 review matrices and frozen function/FX
oracles remain unchanged. Other workstream3 obligations remain in WORKSTREAM_3.md.
