# Native component discount windows and inclusive unit pricing

## Source ownership

Declared components now use an explicit original/current monetary window for
Grand Total discounts and included prices. Final saved item nets remain the
invoice's money. Original nets come from original item amounts and the bound
native inclusive price basis, not from overwriting nets or reapplying a saved
discount-share field.

The pure basis models the included percentage slope and quantity intercept,
including earlier-row references, signed declared components and explicit
native not-applicability. Native16 propagates quantity intercepts through
previous-row dependencies; native15 does not. The strict physical/pending
detail observation identifies the native16 schema. These are pinned source
models, not a claim that arbitrary custom backports use the same semantics.
Unknown included charge types, invalid references, nonpositive factors or
more than64 inclusive tax rows retain an explicit review.

Original prices have the two qualified native money rounding images. A
document-wide original rounding window must explain the complete monetary
budget; no individual item receives a free balancing-cent choice. Original
amounts must sum to native `total`, final nets to native `net_total`. A Net
Total discount must equal the actual net reduction. Grand Total additionally
requires the retained original component amounts and original cash budget to
explain the requested discount and saved payable.

`distributed_discount_amount` is not used as final net reduction. The original
native15 body can retain a different share after cumulative rounding, so
`final_net + stored_share` need not recover the original net. This is a known
source behavior, not permission to repair that field. Numeric stale shares
leave the qualified financial XML unchanged. Execution observations still bind
all saved fields; no mid-attempt mutation or historical digest bypass is added.

## Independent VAT and payable proof

For Grand Total, `tax_amount` is the retained original tax window and
`tax_amount_after_discount_amount` is current. The same extracted fiscal-frame
function verifies allocation, category/rate and per-account/group VAT in both
windows. A swap between original VAT accounts fails even if the original and
current header sums still match. Net Total does not retain original tax amounts,
so this code does not pretend to have an original VAT window for that mode.

Native inclusive grand-total adjustment is checked against its raw printed
total/excluded-tax equation. The pinned source has a five-quantum cap in the
default two-decimal native money scope. This development policy still admits
only an independently explained one-cent payable adjustment. Larger or unproved
differences remain review; the native cap is not adopted as a VAT tolerance.
Custom higher native field precision requires its own bound acquisition/proof.

The adjustment is `source_payable_adjustment`; configured invoice rounding
composes once with it. TaxExclusiveAmount, TaxInclusiveAmount and VAT retain
their separate meanings. Final XML admission independently checks the saved
gross/payable and the shared source proof. No source amount or VAT is repaired.
This follows the separation in ZATCA v1.2 section9.2, BR-CO-16 and BR-DEC-17:
payable combines tax-inclusive total, prepayment and rounding, with rounding
expressed at two decimals. The one-cent qualification is our engineering bound,
not an authority prohibition on other rounding values. [Official clean XML standard](https://www.zatca.gov.sa/ar/E-Invoicing/SystemsDevelopers/Documents/20230519_ZATCA_Electronic_Invoice_XML_Implementation_Standard_%20vF.pdf).

## Unit-price presentation

Exclusive prices retain the previously qualified native net unit rate. Included
prices use final net divided by quantity, at the existing12-decimal unit-price
precision. Only the original inclusive unit discount is normalized through the
bound factor; final nets are never divided by VAT again. Native quantity
intercepts and compound included fees are therefore not replaced by a single
`1 + VAT rate` guess. Gross source precedence remains rate-with-margin,
price-list rate, then rate. Gross/discount is still anchored to source at final
financial admission.

For an original net100 and final net91.31, a stale saved share can disagree
with8.69. The financial net stays91.31. Price presentation and document budget
use the actual reduction; the stored share itself is not changed. Default
legacy/all-VAT formatting and its existing selectors remain unchanged.

## Runtime alignment

An actual worker rehearsal exposed a second legacy guard: the Item Tax Template
VAT-only selector rejected an active declared fee companion before the shared
financial builder ran. Foreground/background Sales/POS now prepare one component
template projection for that metadata loop. It is built from the complete
financial proof and returns only owned VAT rows. It is preparation-local, not
a credential or permission token. Included-price eligibility delegates to that
same full proof. Missing/unowned projection rows still fail; active companions
are neither inferred from account type nor silently discarded.

Actual ordinary issuance, committed workers, Debug and single/all Compliance
execute the original/current proof. Failures precede HTTP, retained original or
Production ICV advance. HTTP is intercepted and SQL is owned Unix only under
the mandatory offline guard. No real authority receipt is inferred.

## Concrete accounting boundary

The invoice-level VAT default remains relevant to native Grand Total discount
distribution even when item templates own the active rate. With two100 goods,
Actual20 charge and item VAT15%, original gross is253. A20 Grand Total discount
with the invoice VAT default0 can yield saved net182.83, VAT30.42 and requested
payable233, while fiscal net plus charge plus VAT is233.25. We do not set that
default to15 or turn the0.25 difference into arbitrary XML rounding.

Pinned native SAR GL can balance that case using0.25 on Round Off while
preserving VAT and AR233. That balance alone does not authorize fiscal adoption.
At USD/SAR3.75 the native base difference exceeds its own Sales allowance and
the GL body rejects it. Both cases retain application review. The corresponding
raw input with default15 has a coherent original/current budget and qualifies.
No customer setting or invoice is edited to select the easier configuration.

## Evidence and remaining work

Read-only wrappers capture the actual native controller at entry to its original
`apply_discount_amount` body. Calculation and physical source oracles remain
unchanged. The source configurations include both invoice defaults0/15,
Actual/net/quantity fees, charges/allowances, Net/Grand/no discounts, inclusion,
mixed5%/15% accounts, currencies, returns and line discounts. Previous source,
price, financial-gate and pending-detail contracts also execute.

The GL/PLE probe executes pinned native monetary functions, not manufactured
balanced maps. It preserves tax/AR/receipt amounts while independently checking
review of larger differences. Final counts/logs and unchanged witness checks
are in STATUS.md. Runs overlap; green results are not accepted customer invoices.

Larger cash differences, unproved VAT disagreement, custom/higher-precision
price bases, nominal/nontrade, initial advances/settlement/legacy, old prepared/
retry/history and the wider Workstream3 obligations remain engineering work.
Native pricing-master discovery and installed15/16 posting are not inferred.
SDK/scanner and fictional Company restore/adoption remain separately gated.
No live source/site/service change, field migration or authority API operation.
No Workstream4 transition or financial adoption approval.
