# Native advance financial pipeline — 2026-12-14

Followup: [ADVANCE_RECORDED_LEDGER.md](ADVANCE_RECORDED_LEDGER.md) adopts actual
recorded-component release and closes the repeated-partial residual below in the
qualified contract. This document's literals/counts describe the preceding
investigation; they are not current residual assertions or adoption acceptance.

Workstream3 remains active. This development increment joins actual pinned native
calculation to the application's direct advance enrichment, financial XML/gate,
GL release and native payment-ledger projection. It does not initialize an ERP
site, post a ledger, change a live invoice or contact any authority endpoint.

```mermaid
flowchart TD
  Prices[Raw synthetic prices and tax sources] --> Native[Pinned native tax calculation]
  Native --> Source[Calculated final and advance sources]
  Source --> Enrich[Application allocation validation and enrichment]
  Enrich --> XML[Actual fiscal builders and final source gate]
  Enrich --> Release[Application advance GL release]
  Source --> Original[Native advance GL components and balancing]
  Release --> Ledger[Native payment ledger projection]
  Original --> Ledger
  Source --> Outer[Native outer cash and advance calculation]
  Outer --> Outstanding[Native outstanding amount]
```

The arrows show separate qualified consumers, not installed posting or automatic
cash reconciliation. Fiscal prepayment never supplies a fabricated cash row.

## Corrected behavior and explicit monetary changes

The frozen f60c85c functions in `tests/fixtures/advance_fx_f60c85c.py` are an
independent prior-implementation witness (SHA256
`338c93b86e7927ce2425859c547ad5fcc3b65fd8f59a30c883ac99f7f744359d`).
The historical six-module comparison and both review CSV files are unchanged.

| Input | Previous result | Current development result |
| --- | --- | --- |
| USD115 allocated at3.123456 | Rate rounded to3.12; base receivable release358.80 | Stored rate preserved; release359.20. Transaction VAT15 unchanged |
| USD advance/final rates3.123455/3.123456 | Both compared as3.12; the automatic selector could choose the different-rate invoice | Manual mismatch rejected; automatic selection skips that candidate |
| Reversal of USD115, receivable account in USD | Negative115 in `debit_in_account_currency` | Positive115 on the debit side, reversing the original credit |
| Actual1.15 allocation at3.75: native taxable1/VAT0.15, split income0.50/0.50 | The residual branch attempts float+Decimal on the last debit and raises TypeError; no map is returned | VAT debit0.56 retained, separate Company Round Off credit0.01; balanced base entries |

Only converted **money** uses two-decimal half-up rounding; the exchange rate
retains its stored precision. Invalid/missing foreign rates do not default to1.
The legacy local-SAR helper shape may still omit a unit rate. No cross-rate,
account or source value is guessed or persisted by the reader. Both automatic
selection and validation/GL use the same rate reader.

Base residuals use the Company's configured Round Off Account in Company
Currency, with zero transaction-currency amount. VAT/income components are not
adjusted to force balance. Missing/incompatible round-off metadata rejects before
extending the caller's GL map. The new persistent rounding remark remains English.
The rate review has a canonical English diagnostic and Arabic display translation,
including the shared aggregate Debug presenter. No message is sent to another user.

## Native source and boundaries

`fixtures/advance_native_ledger_sources.json` records complete-file and individual
method hashes for pinned ERPNext15 `572d8530b6258231e31f294474cc1818f693d10b`
and16 `ade850bbd6a7412e9994a9637d2c5c713771632a`. Version16 is public source
staged under `/tmp`, not an installed ERP rehearsal. Version15 files are read only.

The existing complete native tax/discount recomputation helper accepts an optional
conversion rate before calculation. The native financial body calculates line,
VAT and base amounts; no matching VAT header is inserted after calculation.
The new test executes original native SalesInvoice customer/tax/item GL methods,
AccountsController amount/tax/transaction conversion and precision-loss methods,
then the original general-ledger difference/round-off chain. Merely summing the
component methods is insufficient: a nine-digit rate exposed a cent that the
native balancing stage handles. Native `get_payment_ledger_entries` projects the
application's final advance release and cancellation signs.

Explicit synthetic boundaries: schema availability, document/field precisions,
Company/account/customer/template metadata, source and historical allocation
queries, `get_gl_dict` defaults, dimensions, and the query-builder account-type
lookup. Advance eligibility uses a fixture Phase1 accepted status, not claimed
remote acceptance. No SQL, GL posting, source save or authority transport is used
by the new121-case joined suite. Installed transaction, permissions, GL/VAT-report
and complete outer controller workflows remain separate obligations. The selected
outer calculation cases below do not qualify constructor/master validation or posting.

The positive matrix covers both versions, SAR1 and USD3.75/3.123456/3.123456789,
local/foreign receivable currency, invoice/item template sources and115/230
partial/full allocation. It joins actual enrichment to386 reference lines,
PrepaidAmount and PayableAmount, source validation, GL balance, exact VAT base
and native payment-ledger target. Returns reverse the actual enriched allocation
and verify account/base amounts and cancellation signs; source documents are not
saved. The other cases qualify prior failures, rate validation, candidate selection,
round-off metadata rejection and the remaining repeated-partial finding below.

## Outer native cash/outstanding calculation

Sixteen further cases execute the original full `calculate` entry with its native
advance, payment, change, write-off and outstanding tail. Tax-template master
revalidation is explicitly disabled, constructor settings remain supplied and
shipping/HTML are absent. They use the same actual115 fiscal allocation and
unchanged230USD/VAT30 source at3.123456, with local/foreign party currency.
The custom field starts at0 and is populated by the actual allocation validator.
The separate Payment Entry child is in receivable-account currency.

| Cash input | Native outstanding USD account | Native outstanding SAR account | XML Prepaid / Payable USD |
| --- | --- | --- | --- |
| No cash |230 |718.39 |115 /115 |
| Sales `is_pos`,92USD cash |138 |431.03 |115 /115 |
| Separate Payment Entry allocation69 in account currency |161 |649.39 |115 /115 |
| Manual write-off5USD |225 |702.77 |115 /115 |

Both pinned versions calculate these literal results. No cash amount is invented
from the fiscal allocation and no final outstanding is forced to zero. This does
not qualify linked Payment Entry posting/reconciliation or decide whether a
particular business cash/write-off policy is acceptable. Actual source eligibility,
complete workflows and reporting remain necessary.

## Unclosed repeated-partial base conservation

Four cases deliberately retain a concrete release finding across15/16 and
SAR/USD receivable accounts. An advance230USD at3.123456 has native receivable
718.39SAR. Two independently rounded115USD releases each credit359.20SAR.
Transaction availability becomes0, but native ledger projection leaves **-0.01SAR**.
With a USD receivable the foreign balance is0; with a SAR receivable its balance
also retains-0.01. A balanced allocation GL map does not prove conservation of
the original advance's base balance.

The same tests now compose the complete selected native original GL and its
balancing stage, not only the receivable entry. Signed base movements are:

| Account | Original advance | First115 release | Second115 release | Remaining |
| --- | --- | --- | --- | --- |
| Receivable |718.39 |-359.20 |-359.20 |-0.01 |
| Deferred income |-624.70 |312.34 |312.34 |-0.02 |
| VAT |-93.70 |46.85 |46.85 |0.00 |
| Round Off |0.01 |0.01 |0.01 |0.03 |

Every map balances and the net of all accounts is0. The individual balances
still do not close; adjusting only the receivable cent would be insufficient.

The test asserts this unresolved observation; it is not an approved closing
balance, a passing installed settlement, or permission to write off VAT. The next
allocation contract must conserve the original and prior **recorded** base/account
amounts, including partial reversals, with reliable account/provenance and locking.
Converting each new request alone or changing the last VAT line cannot establish
that proof. Do not silently recompute accepted historical originals.

Other workstream3 obligations remain in WORKSTREAM_3.md: native cash/charges and
rounding representation, outer calculation/settlement/GL/VAT/outstanding,
return budgets/concurrency and older prepared/retry/existing-file financial
admission. Fiscal PrepaidAmount is not a Payment Entry and does not by itself
prove that the final invoice's actual receivable is paid.

## Verification

| Selection | Final result | Log |
| --- | --- | --- |
| Joined native advance pipeline |121 passed /23.53s |`/tmp/zatca-axis3-advance-financial-pipeline-final.log` |
| Complete native calculation + financial XML validation |5,334 passed /55.53s |`/tmp/zatca-axis3-advance-financial-regressions.log` |
| Fixed81 issuer-binding profile |20,770 passed /133.78s |`/tmp/zatca-axis3-advance-contract81.log` |
| Seven selected private SQL suites |999 passed /1,080.00s |`/tmp/zatca-axis3-advance-private-regressions.log` |
| Debug aggregate browser presenter |136 synthetic cases passed |`/tmp/zatca-axis3-advance-display-browser.log` |

The private selection comprises canonical runtime/consumers/nonproduction/nominal
and advance-settlement/saved-advance/advance-rounding inspection suites. It includes
slow existing inspection-graph qualifications; its duration does not measure live
submission latency. Counts overlap and are not additive unique coverage.
The manifest contains293 local/137 private suites, with81 in the fixed profile;
this increment does not claim that the entire private manifest was rerun.

All checks use the mandatory offline guard. SQL regressions create their own
`--no-defaults`, TCP-disabled temporary server and private Unix socket. No tenant
database or working Bench configuration is consulted. The three frozen prior
functions were also compared directly to f60c85c and are identical. Both financial
review CSV files remain unchanged.

Read-only live-source witness: HEAD56e27b97dd5b309205a09bfb2b05268e02632f12,
only the previously present `customer_zatca_tooltips.js` modification, and
`customer_address.py` SHA256
`d4360df7195ac4e3e63d74f005c000a3adadaa55caa7681cd1de1b058d4f7f01`.
No deployment, migration, Bench/worker restart, installed/dummy Company rehearsal
or authority API call was performed. Workstream3 remains open.
