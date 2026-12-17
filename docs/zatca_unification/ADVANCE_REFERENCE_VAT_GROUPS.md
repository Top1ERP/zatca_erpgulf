# Advance reference VAT groups and cent apportionment — 2026-12-17

Followup: [ADVANCE_RECORDED_LEDGER.md](ADVANCE_RECORDED_LEDGER.md) now adopts
recorded GL component budgets and closes the specific repeated-partial base
finding. Fiscal reference grouping below is unchanged; its issued-original
classification/provenance and remaining fiscal allocation obligations stay open.

Workstream 3 remains active. Direct Sales Invoice advance references now use the
saved advance's reconciled VAT declarations. The reference builder and final
financial admission share the same source/group reader and allocation policy.
This resolves the concrete derived-rate finding in ADVANCE_REVERSAL_BUDGET.md.
It does not close cumulative recorded-base/component conservation or establish
complete issued-original financial provenance.

## Corrected outputs and explicit financial differences

| Saved source/allocation | Prior reference | Current development reference |
| --- | --- | --- |
| 15% source, allocated net0.04/VAT0.01/gross0.05 | Derived25% from rounded VAT/net | Declared15%; the same0.04/0.01/0.05 amounts |
| Original net100 at5% and100 at15%, half allocation net100/VAT10/gross110 | One averaged10% reference | Separate5% reference50/2.50 and15% reference50/7.50; total110 unchanged |
| Zero/exempt/outside-scope source group beside a standard group | Invoice-level classification and a derived blended rate | Original declared category/rate/reason for each group; OOS text uses the saved transaction reason |

A zero-money reference line is emitted per allocated category/rate/reason group.
Its document reference still points to the same advance; its line ID is unique.
The original advance ID, UUID, date/time conversion behavior and the parent
invoice's ordinary lines, totals and QR source amounts are not rewritten.
Multiple groups can legitimately repeat the same advance ID; duplicate copies
of the same advance/group remain an admission error.

The shared source reader checks saved name, submitted/non-return state, Company,
customer and invoice currency. It uses the existing per-item/per-account VAT
selection and reconciliation, including native15/16 observations, invoice tax
sources, declared item template roles, actual rates and exemption codes. It does
not infer roles from the Account type, add rates, or divide rounded VAT by net.
Normal native admission also independently checks the advance marker through
its observed saved-source reader.

Allocated net is apportioned in original source order by largest remainders.
Group VAT is calculated with the declared rate and half-up rounding. Both the
resulting VAT sum and the group net sum must match the saved allocation. Source
or allocation disagreement produces one canonical English review with translated
Arabic display. No rate, allowance or saved amount is fabricated to make it fit.

This policy currently derives group shares proportionally because the existing
custom allocation row stores aggregate net/VAT/gross, not a user-selected group
split. A conflicting aggregate is held for review. It is not approval of every
mixed-group partial allocation or authority tolerance for a rounding difference.

## One cent allocation policy for fiscal and accounting components

The new framework-independent `money_apportionment.apportion_money` is shared
by the reference group planner and the existing advance income/VAT component
allocator. It floors each nonnegative proportional share to cents and assigns
remaining cents to the largest remainders, with source-order tie breaking.
Only Decimal values are accepted; a local precision context protects the kernel.
The saved target is preserved exactly and no last component can become negative.

This is an intentional component distribution change:

| Target and equal weights | Prior per-component allocation | Current allocation |
| --- | --- | --- |
| 0.02 across four components |0.01/0.01/0.01/-0.01 |0.01/0.01/0.00/0.00 |
| 0.01 across three components |0.00/0.00/0.01 |0.01/0.00/0.00 |

The previous GL writer takes component absolute values: the first pattern could
release0.04 transaction-currency income for a0.02 target and balance only base
money through Round Off. The actual joined test now releases0.02, balances and
needs no artificial residual in this SAR case.

Partial reversals now apportion their target over the original component amounts,
rather than independently rounding each original component times a ratio. In
both native versions a0.01 partial reversal of an original0.02 allocation with
two0.01 income components now reverses0.01 in total, instead of rounding both
halves up to0.01 each. Rates, account selection and reversal sides are unchanged.
Tie distribution can move a cent between item/cost-center components. This
change must be reviewed during the separately authorized accounting rehearsal.
It is not a ZATCA-mandated cent distribution algorithm.

## Independent final admission

New reference XML requires the original advance reader even at the pure
financial admission boundary. Runtime supplies an observed saved read and
validates the advance marker. The gate reconstructs expected source groups and
compares their exact code/rate/reason/net/VAT keys. It also checks the item
classification and VAT scheme against the reference subtotal.

An internally balanced forged10% line for the5%/15% example is rejected before
native original/head/transport, as are altered reasons, item classifications,
missing groups, duplicate groups and absent original-source binding. A separate
reference group no longer overwrites or double-counts its companion merely
because both point to the same advance invoice.

## Source guidance and limits

The official [May2023 XML standard, sections9.5 and rules BR-KSA-75/79/80](https://www.zatca.gov.sa/ar/E-Invoicing/SystemsDevelopers/Documents/20230519_ZATCA_Electronic_Invoice_XML_Implementation_Standard_%20vF.pdf)
identifies the prepayment category/rate as belonging to the associated prepayment
and relates the taxable/VAT sums to the prepaid amount. The one-group-per-zero-
line representation is the development layout chosen to keep each line's item
classification unambiguous. The local qualifications do not replace the separately
gated official SDK/scanner or installed ERP acceptance.

Current source binding uses the saved invoice and its reconciled tax records.
It does not by itself prove the historical issued classification when a mutable
Item Tax Template later changes a zero-rate category/reason without changing its
numeric rate. Authentic retained-original financial groups or an explicit legacy
review/snapshot contract must resolve that provenance obligation. Already accepted
original XML is not regenerated or modified by this increment.

The legacy `Advance Sales Invoice`/`custom_advances_copy` adapter remains separate;
its archived lookup, date/time and financial admission policy remain workstream3
obligations. Cumulative transaction/base pools, repeated partial releases and
advance credit notes still need recorded component budgets. The four-case
0.01 receivable/0.02 deferred-income characterization remains open; a balanced
individual GL map does not prove that the original balances close.

## Verification

The primary matrix executes complete pinned native15/16 tax calculation, actual
application enrichment/reference generation and independent final admission for
SAR/USD, full/half use, uniform15%, mixed5/15%, Z/E/O plus standard, four groups,
tiny shares and partial reversal GL. Schema/master/default services are explicit
synthetic seams. All diagnostics/browser tests are offline and use the real Arabic
catalog with canonical English technical details.

The canonical private suite adds48 source-bound reference generations across
Company/device/linked owners, SAR/USD,15/16, standard/simplified and invoice/item
sources, plus24 allocation/forged-reference holds. Actual builders, reference
admission, signing and native custody execute. The already-submitted allocation
amount reader/schema and framework source rows are explicit fixture boundaries;
the CA/HTTP replies are intercepted. No invoice or customer is created on a site.

Historical line-wrapper oracles intentionally lack billing-party context. Their
reference resolver now receives an explicit synthetic party context and a fully
specified saved advance, while regular line inputs/read traces remain unchanged.
The production guard is used. Frozen oracles and the original240 review evidence
are unchanged; the wrapper tests do not certify reference source authenticity.

| Selection | Final result | Log |
| --- | --- | --- |
| Native groups/pipeline/reversal/final financial admission |2,450 passed /61.62s |`/tmp/zatca-axis3-advance-reference-local-final.log` |
| Five canonical private suites, including new advance references |986 passed /94.50s |`/tmp/zatca-axis3-advance-reference-canonical-final.log` |
| Fixed81 issuer-binding profile |20,770 passed /124.00s |`/tmp/zatca-axis3-advance-reference-contract81-final.log` |
| Five affected frozen-wrapper/reader suites |2,176 passed /9.55s |`/tmp/zatca-axis3-advance-reference-wrapper-final.log` |
| Browser aggregate presenter |148 synthetic cases passed |`/tmp/zatca-axis3-advance-reference-browser.log` |

Counts overlap. Local grouping adds66 cases; canonical grouping adds72 cases
(48 generation,24 early holds). The manifest contains295 local/139 private suites
and the fixed81 selection, not a claim that the full private manifest was rerun.
The original six-module baseline, two financial review CSV files and prior-function
oracles are unchanged. The low-precision tests cover the pure planner/validator;
they do not assert that every inherited full builder is ambient-context independent.

Read-only live-source witness: HEAD56e27b97dd5b309205a09bfb2b05268e02632f12,
only the previously present `customer_zatca_tooltips.js` modification, and
`customer_address.py` SHA256
`d4360df7195ac4e3e63d74f005c000a3adadaa55caa7681cd1de1b058d4f7f01`.
 No working source/site,
tenant schema, Bench/worker/service, live invoice, credentials or authority API
is changed or contacted. All SQL belongs to new TCP-disabled, private-socket
fixture servers. The goal remains active in workstream3.
