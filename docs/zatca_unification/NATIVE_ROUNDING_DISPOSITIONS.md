# Native discount/rounding decisions — 2026-12-31

Historical review at `39a94b150fb3950f0a2217d82af90631cf152307`. Its original
input hash,12-row CSV and producer fingerprint remain unchanged. Current source-
proved payable integration is recorded separately in
[NATIVE_PAYABLE_ROUNDING.md](NATIVE_PAYABLE_ROUNDING.md) and
[NATIVE_PAYABLE_REVIEW_12.csv](NATIVE_PAYABLE_REVIEW_12.csv). The current producer
writes `/tmp/zatca-axis3-native-financial-payable.json`; reproducing the earlier
input below requires the named historical producer, not relabeling new results.

This is a review of the existing3072-case native recomputation report, not a
monetary change or closure of Workstream3. The original240 comparison, its
financial/nominal review CSVs and immutable fixtures remain unchanged.

## Published rules and the decision boundary

The [current official specifications page](https://zatca.gov.sa/en/E-Invoicing/SystemsDevelopers/Pages/E-Invoice-specifications.aspx)
still links the19May2023 XML standard. Its [published rule table, page39](https://zatca.gov.sa/ar/E-Invoicing/SystemsDevelopers/Documents/20230519_ZATCA_Electronic_Invoice_XML_Implementation_Standard_%20vTrack.pdf#page=39)
separates category tax calculation, summed category tax, net-plus-tax gross and
the payable equation (BR-CO-14 through17). BT-114 participates in the payable
equation; it is not a VAT adjustment. The PDF direct fetch was unavailable in
this review; the linked rule table was checked through the indexed primary
document. No current SDK severity or tolerance is established by that check.

The [developer-community payable example](https://zatca1.discourse.group/t/any-solution-for-rounding-issues/3774)
likewise adjusts payable separately from tax-inclusive total. The [category-VAT
discussion](https://zatca1.discourse.group/t/warning-vat-message-br-s-09-br-co-17/1441)
distinguishes category rounding from adding rounded line taxes and records
historical warnings. Community examples and warning severity do not authorize
a blanket VAT tolerance, rewriting recorded tax or treating this matrix as
accepted by the authority.

## Twelve monetary outcomes, complete input coverage

[NATIVE_ROUNDING_REVIEW_12.csv](NATIVE_ROUNDING_REVIEW_12.csv) condenses every
input into a monetary outcome with count, a reproducible context witness and
three independent signed deltas. [The metadata](NATIVE_ROUNDING_REVIEW_12.json)
records input/producer hashes and explicit nonapproval. `nets` and monetary
values are magnitudes; the original returned/positive context is retained.
Currency, version and template provenance must still be inspected in the full
producer; grouping equal transaction amounts never certifies equal FX or GL.

| Decision | Cases | Required next engineering |
| --- | ---: | --- |
| All reviewed equations agree |2304| Preserve current pass behavior while joining full accounting and runtime consumers |
| Group VAT differs; source total equation agrees |256| Resolve recorded native VAT and category valuation together; payable rounding alone cannot reconcile the tax |
| Group VAT agrees; source total equation differs |256| Qualify an explicit payable representation against printed/QR gross, recorded ERP grand total, settlement and accounting; do not silently relabel grand total |
| VAT and source total equation both differ |256| Resolve the tax ownership/rounding decision first, then retain a coherent gross/payable representation |

Thus512 cases have a VAT disagreement and512 have a native total-equation
residual, with256 in both sets. These counts overlap. They explain all768
currently held producer cases; they do not represent customer failures or
regulatory rejections. Every report row remains `approved=False`.

The12 outcomes are seven agreeing and five held monetary patterns. For example,
native S15/S15 nets91.30/91.31, VAT27.40 and gross210 have a+0.01 VAT
difference and-0.01 native-total residual even though the independently grouped
gross is also210. Matching gross therefore cannot prove matching tax.
S5/S15 nets90.91/90.91, VAT18.19 and gross200 have matching group VAT but
a-0.01 native-total residual; that is a different engineering decision.

The current registered native producer was rerun on this worktree:3120 tests
pass in42.30s, including its3072-case matrix and48 smaller/nominal controls.
The regenerated3072-member input hash and resulting12-row CSV match the review
artifacts exactly. This is fresh native-source recomputation evidence, not a
claim that the held cases now pass XML admission or accounting.
The review tool's registered final selection passes21 in0.97s. It checks full
coverage, independent monetary conflicts, exact return direction, invalid money,
duplicate/missing scope, low process precision and input-order/decimal-lexical
independence. Equivalent cent values receive only a two-decimal display format;
sub-cent source money is rejected rather than rounded into the report.

## Reproduction and limits

After running the registered `test_native_financial_calculation.py` producer
under the mandatory offline guard, run from the isolated development worktree:

```sh
PYTHONDONTWRITEBYTECODE=1 ../../env/bin/python tools/review_native_rounding.py \
  --input /tmp/zatca-axis3-native-financial-calculation.json \
  --csv /tmp/zatca-native-rounding-review-12.csv
```

The tool requires the entire3072-member named matrix: duplicate, missing,
additional or differently scoped cases hold. It uses exact bounded Decimal
arithmetic under its own precision, preserves every supplied cent, rejects
invalid money/directions and emits deterministic groups/witnesses. It neither
imports ERP/runtime writers nor repairs amounts. Its CSV reports the producer's
held status separately from the independently calculated deltas. Hashes identify
the supplied evidence; they do not authenticate an arbitrary report.

The full source/GL/VAT-report, invoice/item-template/charge, ordinary/POS/worker/
Debug/Compliance, issued-history and advance requirements in WORKSTREAM_3 remain
open. Separate installed15/16, SDK/scanner and fictional-company/adoption gates
are unchanged. No live source/site, configuration/service, authority request,
deployment or financial adoption occurs in this review.
