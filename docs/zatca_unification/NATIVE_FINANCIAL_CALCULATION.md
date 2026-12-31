# Native financial calculation — 2026-12-14

The current producer/review follow-up reruns3120 controls and condenses the
3072-member matrix into12 distinct monetary outcomes without changing admission
or approving money. Independent VAT/total-equation decisions and exact source
hashes are in [NATIVE_ROUNDING_DISPOSITIONS.md](NATIVE_ROUNDING_DISPOSITIONS.md).

Followup: [NOMINAL_SOURCE_VALUATION.md](NOMINAL_SOURCE_VALUATION.md) adopts the
coordinated nominal saved-source/preflight model. The nominal investigation and
counts below describe the preceding5d8829d increment, not current monetary policy.

Workstream3 remains active. This increment executes the real pinned tax and
discount recomputation chain instead of supplying a matching tax header after
allocation. It also fixes a native Boolean rounding decision rejected by POS.
It changes no monetary formula, stored amount, setting, schema or authority route.
The original240 comparison and tracked CSV remain historical, unmodified evidence.

## Executed native source and explicit boundaries

`test_native_financial_calculation.py` verifies the complete source-file hashes
already pinned in `fixtures/discount_controller_sources.json`:

| ERPNext source | Commit | Full tax-controller SHA256 |
| --- | --- | --- |
| v15 | `572d8530b6258231e31f294474cc1818f693d10b` | `9ee39618ab4407de8b6222dfd531f7ab29ca6a14f7ce159dd12c6a12eb2da4f8` |
| v16 | `ade850bbd6a7412e9994a9637d2c5c713771632a` | `b50607b8b7891a5e82542fe36bd61a3342d2995a1faf103a21cae8554056f5aa` |

The test compiles the complete controller class with its method bodies and
decorators intact, plus the small native price helpers. It invokes `_calculate`,
`set_discount_amount` and `apply_discount_amount`. The latter calls the real
`_calculate` again. Item pricing/margins, inclusive-rate extraction, native tax
calculation, group/cumulative totals, Company conversion and discount diffusion
execute. Native16 generates and adjusts its physical item/tax detail observations;
the fixture projects those observations into their saved child-row shape.
No VAT amount is supplied by the test after native calculation.

Framework/master boundaries are explicit: synthetic document/field metadata,
fixed numeric precisions, Company SAR, declared tax-template maps, tax-row
structural validators, currency-fraction lookup and deprecation decorators.
Numeric rounding uses the actual15 or pinned16 framework helper with the selected
setting. No site/global setting is read. Initial controller settings are explicit;
the constructor's setting acquisition is not exercised by this probe.
Shipping, native master-template revalidation, the outer `calculate` tail,
advance/outstanding consumers, posting, GL and VAT reporting are not certified.
These are full **tax recomputation** observations, not an installed ERP lifecycle.

## Concrete results and unresolved source/XML disagreements

The3,072-case matrix covers both versions, Sales/POS, SAR/USD, invoice/item tax
sources, uniform15%, mixed5/15% and Z0/S15%, Net/Grand/no discount, inclusive/
exclusive prices, quantities1/3, returns, row-wise rounding on/off and Commercial/
Banker's Rounding. Invoice-level source covers the uniform-rate case; mixed
categories use their declared item templates. It is not a claim that every
permutation of those source representations is supported.

Independent literal native amounts and exact expected admission reasons are
asserted.2,304 cases match current XML/source admission;768 are deliberately held
(384 Sales,384 POS). These are synthetic inputs, not customer failures or remote
rejections. Controls cannot silently become holds and held cases cannot acquire
an unrelated failure code. Examples below use SAR, positive quantities and an
actual Grand Total discount20 on two100 net lines:

| Native input/settings | Saved final line nets | Native VAT / grand total | Current XML VAT / gross | Local disposition |
| --- | --- | --- | --- | --- |
| S15/S15, row rounding off |91.30 /91.31 |27.39 /210.00 |27.39 /210.00 | Matches |
| S15/S15, row rounding on |91.30 /91.31 |27.40 /210.00 |27.39 /210.00 | VAT disagreement |
| S5/S15, row rounding off |90.91 /90.91 |18.18 /200.00 |18.19 /200.01 | VAT and gross disagreement |
| S5/S15, row rounding on |90.91 /90.91 |18.19 /200.00 |18.19 /200.01 | Gross disagreement |
| Z0/S15, Commercial |90.70 /90.70 |13.61 /195.00 |13.61 /195.01 | Gross disagreement |
| Z0/S15, Banker's |90.70 /90.70 |13.60 /195.00 |13.61 /195.01 | VAT and gross disagreement |

Native Grand Total diffusion can preserve the requested payable while saved net
and VAT sums differ by one cent. Different framework rounding methods also matter.
No epsilon, invented allowance, altered group rate/base, extra rounding or source
rewrite was added to make these cases pass. The local strict admission rule is
not a claim that the authority would reject every such input.

Sixteen additional small-value cases execute three0.03 lines at15%. Native VAT
is0.01 with row rounding off and0.00 with it on; the source is preserved, matching
cases pass and disagreements remain held in Sales/POS and SAR/USD.

## POS Boolean control repair

The first actual POS composition failed before finance reconciliation because
`is_rounded_total_disabled()` returned Boolean `True`. POS passed that decision
through its monetary Decimal reader, which rejects Boolean money. A dedicated
flag reader now accepts native Boolean Check/controller values while retaining
the previous numeric flag semantics. Monetary readers remain unchanged and still
reject both Boolean values. No rounded-total, Global Defaults or POS Profile
precedence changes.

Eight additional tests use the actual15/pinned16 AccountsController rounding
method with Boolean local/global decisions and present/absent source fields;
two prove that Boolean money is still rejected. The tax recomputation matrix
also composes actual POS financial XML with a native Boolean disabled decision.
This changes admission of a valid control representation, not invoice money.

## Nominal policy finding: do not repair the missing allowance in isolation

The prior admission increment exposed a missing allowance in distributed-discount
nominal fragments. Source research shows that simply inserting it would preserve
an unverified fiscal assumption. The developer-community
[nominal/related-party clarification](https://zatca1.discourse.group/t/nominal-supply-and-related-party-xml-clarification/1110)
describes nominal supply as an ordinary tax invoice with the Nominal transaction
flag; its Out of Scope allowance example concerns related parties. The separate
[free-supply answer](https://zatca1.discourse.group/t/tax-invoice-for-samples-and-free-of-charge/787)
also identifies the nominal flag and standard/simplified recipient distinction.
These are community implementation answers, not a quoted statutory obligation
or local SDK acceptance.

Sixteen native cases now demonstrate that the app's nominal flag by itself leaves
net200/VAT30/gross230 unchanged, whereas its existing100% Net Total discount
prerequisite produces net0/VAT0/gross0 in both native versions, currencies,
inclusive modes and invoice/item sources. That prerequisite cannot establish a
missing deemed-supply valuation. The current special nominal writer instead
adds an OOS offset and reports VAT-only gross/payable. Its own mathematical
consistency, or the absence of a local gate finding, is not policy approval.

Next establish a source-owned nominal taxable valuation/accounting contract,
then align the nominal generation and preflight restrictions together. Do not
silently convert existing100%-discount documents, infer a valuation from old list
prices, invent payment/advance entries or change receivable/GL balances. The
previous instruction to repair the missing nominal allowance alone is superseded
by this finding; no nominal amount or guard is changed in this increment.

## Primary rounding guidance and next obligations

The published XML standard's BR-CO-17/group arithmetic remains the exact-formula
reference documented in TAX_STANDARD_AUDIT.md. Community guidance on
[line-level rounding](https://zatca1.discourse.group/t/line-level-vat-amount-computation-logic-clarification/5340)
recommends retaining ERP values and describes a one-halala line allowance.
An earlier [ERP/QR rounding answer](https://zatca1.discourse.group/t/minor-amount-difference-when-rounding-to-2-decimals/594)
also describes accepted-with-warning behavior. Neither statement supplies a
blanket document-VAT/group tolerance, a current SDK result for these exact
outputs, or authorization to mutate accounting amounts. Preserve recorded source
values while developing an explicit rounding representation/review contract.

The next work remains nominal valuation, native rounding/cash/charge handling,
GL/VAT/advance/outstanding reconciliation and older prepared/retry/existing-file
financial admission. The installed15/16, SDK/scanner and fictional-company
acceptance gates remain separate. No working source/site, database/schema,
configuration, service or authority API is changed or exercised.

Final execution records and overlap limits are in STATUS.md. Report:
`/tmp/zatca-axis3-native-financial-calculation.json` (the3,072-case matrix only).
