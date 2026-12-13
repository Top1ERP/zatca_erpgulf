# Original/current financial release review — 2026-12-13

Workstream3 is active. This first increment supplies a complete per-case review
inventory and specific next runtime investigations. It changes no financial
implementation, fixture/golden, stored invoice, setting, schema or authority state.
There is no blanket approval of any changed amount or blocked case.

## Preserved baseline and inspected results

The existing baseline suite independently executes the frozen original six-module
financial import graph from2e97708 and the current builders on identical inputs.
The separate canonical-replay suite repeats all240 and compares current financial
composition without using that composition as the old-output oracle. Both retain
**91 identical /117 review /32 blocked**. These are synthetic unsigned fragments,
not customer invoices or authority rejection counts.

`tools/review_financial_baseline.py` consumes the producing suite's full report,
requires all240 named case/version/currency/discount combinations, rejects missing/
duplicate/rebound entries and preserves blocked outcomes. It keeps exact decimal
comparisons, source net/VAT/gross, old/current monetary values, line/group changes
and separate findings. The summary format does not carry all XML attributes,
prices/allowance nodes or cryptographic/party context; it cannot assert full XML
equivalence. It imports no ERP/site/database/signer/HTTP code. Its only writes
are explicitly selected local review artifacts.

The tracked [FINANCIAL_REVIEW_240.csv](FINANCIAL_REVIEW_240.csv) contains all240
identities and an explicit false approval column. Among117 changed cases,91
change at least one summarized monetary amount and26 do not. That separate91
must not be confused with the91 byte-identical cases. Findings overlap:

| Finding | Cases | Implication |
| --- | ---: | --- |
| Unresolved ownership of two tax components | 48 | Several Account Heads are not a declaration that both are VAT components; first/summed native rates cannot prove ownership |
| Current XML VAT/gross/payable disagree with supplied source | 12 | All are unchanged ordinary Sales two-component examples. Preservation alone does not establish accounting agreement |
| Standard category with a zero rate | 32 | Sales/nominal fragment builders retain S0 in these inputs; POS separately blocks its16 counterparts. Actual preflight/settings behavior must be checked before inferring runtime exposure |
| Nominal accounting policy still required | 80 | Nominal offsets/payable cannot be compared to ordinary ERP net/gross as if they were the same fiscal document |
| POS blocked classification / ambiguous roles | 16 /16 | Rejections remain retained, without a fabricated new XML or an automatic source repair |

The twelve source disagreements are the invoice-template-two-taxes v15 examples
and item-template-two-taxes v15/v16 examples, each across SAR/USD and distributed/
no discount. Without discount the supplied source is net200/VAT40/gross240, while
both original and current Sales fragments emit VAT30/gross230. With allocated
discount it is net180/VAT36/gross216 versus VAT27/gross207. These demonstrate the
need to resolve tax roles and compare actual amounts; they do not justify simply
changing VAT to40 or summing every tax row. The v16 invoice-template counterpart
currently sums the two rates to20 and matches that synthetic header, but still
lacks an explicit VAT-role decision.

## Ten POS differences outside monetary-summary changes

Ten no-discount POS cases have no summarized amount/group change. An additional
actual frozen/current XML test matrix proves their **entire financial sections**
differ only by these explicitly bounded transformations:

1. Omission of the original zero-valued document AllowanceCharge.
2. Decimal lexical formatting, including price/line rounding fields.
3. In four foreign-currency zero-tax cases, the non-breakdown accounting summary
   currency label changes from USD to SAR. A zero value does not make the old
   currency label semantically correct or the change merely formatting.

The ten are invoice-template-15/SAR/v15-v16 and invoice-template-zero or
item-template-zero/SAR-USD/v15-v16. The test removes exactly one proven zero
allowance and corrects only the old non-breakdown summary currency; the existing
exact financial comparator then requires VALUE_EQUIVALENT across all remaining
subtrees. It cannot hide a new amount/price/category/group change. This is a
test-only comparison, never a historical publication/repair normalization.

## Executed evidence and reproduction

Four reviewed local suites passed **692 cases in9.84s**, including the new
review-tool diagnostics and ten real-builder XML comparisons, both independent
240-case comparisons, earlier canonical discount/advance comparisons and offline
guard tests. Log: `/tmp/zatca-axis3-financial-review-local-final.log`.
The earlier682-case run precedes the ten XML cases and overlaps, not extra proof.
No private SQL, installed ERP, SDK or full-manifest run was needed for this
test/tool/report-only bundle. Manifest290 local/135 private/81 fixed is inventory,
not another executed selection. The last fixed81 reference remains20,760 cases
in123.83s; application source/shared fixtures are unchanged.

After running the producing suite with the mandatory offline plugin:

```bash
PYTHONDONTWRITEBYTECODE=1 ../../env/bin/python tools/review_financial_baseline.py \
  --report /tmp/zatca-baseline-tax-compatibility-213/results.json \
  --output /tmp/zatca-axis3-financial-review-240
```

The supplied-report SHA256 is
`a5b5fac7b3eb8c4c9da094c337426f21bb2505941d32cfe9bc5564cb49004007`;
the tracked CSV SHA256 is
`e0358293c7a0e18bc5809b91dc0ec50a81e44d33a5b18da5aca406d5cd50593d`.
Full generated diagnostics remain at
`/tmp/zatca-axis3-financial-review-240/review.json`. A hash binds this input/output;
it is not fiscal provenance, signature authentication or user approval.

The independent group formula/sum and Standard-positive-rate diagnostics are
bounded review checks, not a complete Schematron or SDK implementation. Their
earlier primary-standard review is in TAX_STANDARD_AUDIT.md. The public official
PDF could not be fetched in this turn; no new SDK severity, tolerance or legal
interpretation is inferred from secondary search results.

Next: inspect actual preflight/runtime admission for the concrete findings, then
qualify native recalculation, FX/group/row rounding and advance/final accounting
under WORKSTREAM_3.md. All approval/adoption and installed/SDK gates remain open.
No live source/site/database/Bench/worker or authority endpoint was changed.
