# Native compound component allocation — development only

## Source contract

The explicit `Item VAT Groups` policy now admits a bounded previous-row charge
or allowance when its complete consumed native basis is proved. `On Previous
Row Amount` consumes the referenced row's per-item amount. `On Previous Row
Total` consumes every physical row through its reference plus the item net.
Neither is replaced by one document net ratio. References must be typed,
strictly backward and in the current physical graph, with at most64 tax rows.

The pure observer supports Actual, net-percent, quantity and nested previous-row
dependencies. Actual uses its recorded DOC budget, proportional native nets
and the known last-item zero-net residual. Native16 missing Actual pairs remain
review. Every dependency must reproduce its retained/current DOC row budget;
its per-item contributions must be exact at cents in this initial scope. Thus
row-versus-whole rounding cannot change the dependency weights. Fractional
contributions remain explicit review; they are not rounded until they fit.
Unknown/custom bases, withholding, recomputation suppression, consolidated
sources and inclusive compound prices are outside this first qualification.

One scoped native rate projection includes exactly the consumed dependency
accounts. Signed non-VAT rates remain explicitly separated from strict VAT
rates. Native COMPANY item-tax amounts and FX division never supply DOC shares.
The existing fiscal grouping/largest-remainder policy retains the whole saved
component budget, then independently reconciles every account and fiscal VAT
group. A whole header match cannot excuse a group-VAT disagreement.

Grand Total's retained original views feed the same dependency observer with
original line nets. Two native cent-exact10% Grand Total examples qualify with
the retained/current fiscal proof: discount23.69 on gross236.90 for a50%
previous-amount fee, and35.19 on gross351.90 for a50% previous-total fee.
Both finish with90 net per item and VAT15%; invoice-level rates are explicitly
configured to their actual15% source. No customer setting is auto-filled.
This is not a claim that arbitrary Grand Total compound rounding is qualified.
No original source value, GL/PLE row, invoice or historical XML is rewritten.

## Monetary examples and negative boundary

With two100 net items at5%/15%, a2% first fee is2 per item. A second fee at20%
of that previous amount is0.40 per item. Taxable totals are102.40/102.40,
VAT5.12/15.36, and payable225.28. At20% of the previous total, the second
fee is20.40 per item instead; taxable totals122.40/122.40, VAT6.12/18.36,
and payable269.28. These are native-calculated source amounts, not tax repair.

Quantity remains significant: with equal100 net items at quantities1/3 and a
3-per-unit first fee, the first row is3/9. A20% previous-amount fee is0.60/1.80;
a previous-total fee is20.60/21.80. A single net-ratio split would be wrong.

The original50% quantity-fee example deliberately remains held. Native shared-
account VAT can sum to20.90 where independent group half-up sums to20.91.
The new basis model must not change VAT or borrow cents between fee groups to
make that disagreement pass. This is separate from proving the fee budget.

## Qualification and remaining scope

Raw source configuration precedes unchanged pinned native15/16 controller
bodies and tax validators. Source cases cover Sales/POS, SAR/USD, one/two VAT
accounts, Actual/net/quantity dependencies, both previous-row kinds, returns,
Net discounts, charges/allowances and both Company price-display settings.
Nested amount/total dependencies also execute through the original native
controller, with independent literal fee allocations. Native GL/PLE probes
compare VAT, each fee and receivable in their original
Company/DOC units. Private ordinary/committed worker/Debug/single/all Compliance
compositions check both successful custody and rejection before transport,
retained original or Production counter movement. HTTP is intercepted and SQL
is fixture-owned Unix only under the mandatory offline guard.

Exact final counts and logs are recorded in STATUS.md. Fractional dependency
rounding, included/custom compound bases, deeper native combinations, repeated
account ownership, wider Grand Total/source precision, advance/nominal/history
and full Workstream3 accounting duties remain engineering work. No schema,
site/service/live change, authority API operation, installed acceptance or
adoption. SDK/scanner and fictional Company restore remain separately gated.
