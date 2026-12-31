# Recorded discount rounding and amount due — DEV contract

Workstream3 remains active. A qualified one-cent native Grand Total discount
residual now has an explicit payable representation. Recorded ERP amounts,
VAT, GL/PLE, collection units and accepted historical originals are preserved.
No live source/site, configuration/service, authority API, installed/dummy Company,
SDK/scanner or adoption action occurs.

## Standard and source evidence

The official [specification page](https://zatca.gov.sa/en/E-Invoicing/SystemsDevelopers/Pages/E-Invoice-specifications.aspx)
was checked read-only on2026-12-31. It still links the19May2023 standard. The
[direct primary PDF, page39](https://zatca.gov.sa/ar/E-Invoicing/SystemsDevelopers/Documents/20230519_ZATCA_Electronic_Invoice_XML_Implementation_Standard_%20vTrack.pdf#page=39)
was available in this review: BR-CO-15 separates net-plus-VAT gross from the
BR-CO-16 payable equation, and BR-CO-17 retains category VAT rounding. A payable
adjustment cannot repair a VAT disagreement. The [developer-community example](https://zatca1.discourse.group/t/any-solution-for-rounding-issues/3774)
shows a negative cent applied to payable separately. These readings do not
establish current SDK severity, scanner behavior or authority acceptance.

The existing immutable ERPNext15/16 native source/body pins remain unchanged.
`calculate_taxes_and_totals` records each original tax amount, after-discount
tax amount and cumulative total. Its Grand Total discount preserves the original
gross less the entered discount through `grand_total_diff`; this differs from
the separately saved `rounding_adjustment` control. Native Sales GL retains the
recorded customer amount, actual net income and tax. Its General Ledger balancing
method books the resulting cent in the configured Round Off account. Actual
native PLE mapping retains that customer amount. No new GL writer is introduced.

## Deliberate fiscal representation

For native final nets90.91/90.91 and VAT18.19, recorded grand total is200.00 while
net plus VAT is200.01. The old final gate held this disagreement; the ordinary
financial fragment had payable200.01 and no separate discount rounding. Current
eligible output is:

| Field | Current value |
| --- | ---: |
| TaxExclusiveAmount |181.82|
| Detailed document TaxAmount |18.19|
| TaxInclusiveAmount |200.01|
| Additional PayableRoundingAmount |−0.01|
| PayableAmount before prepayment |200.00|
| Phase2 QR document due/VAT |200.00 /18.19|

This changes generated BT-114/BT-115 and new admission, not saved source money
or a tax amount. Existing QR extraction still reads document-currency BT-115
and detailed VAT. The native source observations in all3072 matrix members are
byte-for-byte equivalent by field; only256 prior held outcomes become admitted.
All512 remaining VAT-conflict outcomes stay held, including matching-gross cases
that hide a compensating VAT discrepancy. No VAT tolerance is added.

`ksa_compliance.discount_payable_rounding` owns the pure observation. A nonzero
result requires an exact cent, positive actually distributed Grand Total discount,
coherent return signs, no nominal/cash-nontrade flag, final item-net/header match,
original item-price/header match, supported additive net-tax rows, exact native
after-discount VAT/header match, cumulative net-plus-VAT, and original price gross
less the saved discount equal to saved grand total. Category/group VAT ownership
and per-account amounts remain caller responsibilities. A missing, malformed,
non-cent, larger or otherwise unproved frame returns no adjustment; the original
strict gross check then retains its hold. It never balances arbitrary source
corruption by assigning the difference to BT-114.

Zero residuals retain lazy legacy behavior. A partial formatter is still only a
formatter; final scoped admission remains mandatory. The same observer is used
by Sales totals, POS preparation, full template proof and the final financial
gate. Existing configured/consolidated rounding composes once with this extra
cent; prepayment remains a separate subtraction. Native rounded-total controls,
Global Defaults ownership, SAR VAT/header policy and source clocks/IDs are not
replaced. The cash-discount flag is additionally observed in the non-native
execution adapter so it cannot change unnoticed during preparation. Native
complete-document observations already include it; partial financial v1 digests
are still explicitly not source-authentication or issuance tokens.

Included-price worker preflight also exposed an unnecessary declaration-only
restriction. An unambiguous same-Company one-row item template now passes the
same full account/rate/money proof without adding a selector. Ambiguous multirow
templates still need their explicit VAT account. Missing legacy Company metadata
does not acquire an included-price exception. The existing helper name remains
for integration compatibility and does not change legacy row selection itself.

## Qualification and preserved reviews

The original80-case source/GL probe passes before admission integration. Its
first post-integration run has32 newly admitted payable controls and48 previous
outcomes; expected prior holds are then updated to require actual validated XML,
native AR/income/VAT/Round Off, PLE and QR due agreement. Current source/native
selection passes4037 in138.44s across the complete producer, applicability,
accounting and pure guards. Source snapshot/save checks prove no invoice rewrite.
Subsequent source-adapter/helper changes are separately exercised by actual
private runtime and the fixed profile below; runs overlap.

Final private selection passes448 in28.04s, including96 new Sales/POS15/16,
SAR/USD ordinary/worker/Debug/single/all Compliance compositions. Positive paths
retain source grand200 and the new XML due200. Invalid original-total/VAT inputs
hold before Production original/head/transport. All HTTP is intercepted inside
the mandatory offline guard; SQL is a fixture-owned Unix server only. Compliance
keeps its dedicated attempted-test counter, including rejected attempts; its
parent transaction is not entered by a nested worker inspection. Temporary
payloads disappear. No authority receipt is asserted. The named fixed81 profile
passes20805 in113.73s. Final affected follow-up and witnesses are in STATUS.md.

The final affected six-file local selection passes2593 in105.67s, including the
corrected larger-offset negative control,112 native-accounting/saved-consolidated
controls, existing advance pipeline, full final XML gate, independent review and
offline guard. New execution-scope cash-flag drift is covered by the fixed
profile. Registration is323 local/175 private/1 UI. Five immutable financial
witnesses, historical12-outcome CSV/metadata and read-only live source witnesses
match. Changed/new Python syntax and the diff check pass. Unchanged UI and
unrelated private accounting families are not rerun.

| Selection | Local log under `/tmp` |
| --- | --- |
| Source/accounting4037 | `zatca-axis3-native-payable-qualification.log` |
| Fixed81/20805 | `zatca-axis3-native-payable-fixed81.log` |
| Final affected2593 | `zatca-axis3-native-payable-local-final.log` |
| Final private448 | `zatca-axis3-native-payable-runtime-qualified.log` |

[NATIVE_PAYABLE_REVIEW_12.csv](NATIVE_PAYABLE_REVIEW_12.csv) and
[its metadata](NATIVE_PAYABLE_REVIEW_12.json) retain the new complete matrix
separately. Historical NATIVE_ROUNDING_REVIEW_12 and original240/nominal CSVs are
unchanged. No observed source amount changes; all approvals stay false. A passing
comparison is not financial adoption, historical source authenticity or installed
accounting acceptance.

## Remaining work

Larger/non-discount/inclusive-only residuals, VAT-disagreement dispositions,
multiple active tax components and generic charge/deduction roles need their own
source and accounting proof. Complete advance/final/cumulative/legacy/retry and
VAT-report consumers remain under WORKSTREAM_3; the scoped native Sales monetary
GL/PLE proof here is not a full installed Sales/POS posting lifecycle. No claim
that all cash/charge/rounding modes or the full financial workstream are closed.
Installed15/16, SDK/scanner and fictional-company/adoption acceptance are later,
separately gated work. No Workstream4 transition.
