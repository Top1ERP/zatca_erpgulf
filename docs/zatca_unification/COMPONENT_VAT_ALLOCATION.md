# Native-basis document adjustment allocation — DEV, 2027-01-01

The later [compound basis increment](COMPOUND_COMPONENT_BASES.md) qualifies
cent-exact native previous-amount/previous-total dependencies under this same
explicit allocation policy. [Native discount windows](NATIVE_COMPONENT_DISCOUNTS.md)
also supersede the blanket included/Grand Total price-presentation limits in
the historical remaining-work section below. Wider obligations remain active.

Workstream3 remains active. This extends d3bd2bf's single classified adjustment
into separately reconciled item VAT groups without changing recorded ERP money.
No live source/site, authority API, installed/dummy Company or adoption action.

## Explicit policy and source ownership

An optional tax-row `custom_zatca_vat_allocation` declaration selects:

| Stored option | Financial source |
| --- | --- |
| absent/blank or `Single VAT Group` | Previous d3bd2bf category/rate/account/reason contract |
| `Item VAT Groups` | Bound item VAT sources and the native component calculation basis |

The explicit second option makes retained single-group fields inactive; it does
not read a stale category/rate/account as a fallback. Unknown choices hold. No
Custom Field, form control, default, site flag or data migration is installed.
Mode and consumed withholding eligibility are bound by execution observations.

With item templates, the existing owned template VAT selection stays primary.
In invoice-source mode, an explicit item `custom_zatca_vat_account` can bind a
line across several declared invoice VAT accounts. A row's explicit category
then selects its complete category/reason source; otherwise the invoice source
retains its own reason. Other active VAT accounts cannot be ignored. These new
per-item declarations apply only when the new allocation mode is selected;
the previous single-group route does not activate retained per-item fields.
Native document observations already cover the complete stored rows; fallback
execution observations additionally bind the item VAT account. Durable partial
financial-v1 observations are unchanged and do not become authenticity tokens.

The initial test incorrectly expected mixed per-item rates without item
templates while setting invoice defaults to zero. The complete native15/16
controller rebuilds those maps: it did not retain the imagined mixed rates.
The fixture now qualifies actual uniform invoice defaults and mixed item
templates separately. A deliberate invoice-source negative control proves that
two simultaneously active VAT accounts cannot be relabelled as one per item.
No computed tax amount is patched to manufacture a passing source.

## Calculation basis and currency

The existing immutable native controller/body pins remain mandatory. In both
versions, legacy JSON/v16 physical detail `amount` is COMPANY currency, not DOC
money. Native16 records those details before the Actual last-item residual.
Neither stream is divided by FX or treated as a saved DOC allocation.

The declared fiscal policy uses the recorded DOC component budget once:

| Native component type | Weights from the current source |
| --- | --- |
| Actual | Final item net amounts; original Actual amount must explain the budget |
| On Net Total | Each consumed signed component rate times final item net /100 |
| On Item Quantity | Each consumed signed component rate times normalized quantity |

Rates/applicability are bound by the strict physical/account reader. Signed
rates require their own explicit consumed projection; default VAT readers stay
nonnegative. One immutable projection is shared by VAT and all consumed fee
rates instead of rebuilding the entire item/tax graph per fee. Unsupported
withholding or component bases hold; no resolver/hook is guessed.

Percent/quantity budgets must agree with the supported native row/whole cent
rounding outcomes under Commercial/Banker's rounding. The saved budget is never
replaced. Weights are combined by actual account/category/rate/reason before
cent allocation. Original item codes are not identities. The same key feeds
independent per-account VAT and combined fiscal category/rate VAT checks.

Largest remainders preserve the whole DOC budget. Preferred source order wins
when it reconciles. Only equal-remainder cent ties may choose another allocation
that also matches the recorded account VAT and document VAT exactly. No worse
proportion is substituted, no money is borrowed between source components and
no VAT tolerance or tax repair is added. Search is bounded to64 options per
allocated row, at most16 rows and256 complete checks after a conflict. An
unresolved frame holds instead of asserting that an allocation exists.

The native zero-net Actual residual is a distinct source rule: when every
item net is zero, the controller carries that Actual amount to the last physical
item. The corresponding bound VAT group receives it; a COMPANY detail recorded
as zero before that carry cannot override the recorded DOC header. Actual/N/A
omitted-pair interactions retain a hold until separately qualified.

## Concrete representation and accounting evidence

For native item nets100/100, rates5%/15% and Actual charge20, current output has
two charges10/10, taxable bases110/110, VAT5.50/16.50 and due242. An Actual
allowance20 has two allowances10/10, bases90/90, VAT4.50/13.50 and due198. This
replaces the old explicit-scope hold, not a customer's saved amount.

A DOC fee0.01 across equal0.03 nets must retain native VAT0.01. The equal
remainder can put the cent in the15% group, leaving the5% component at0.00;
due stays0.08. Selecting a different VAT amount would be a source violation.
Separate tests prove that a worse remainder is not used as a balancing device.

Native joined GL/PLE controls retain complete source AR, fee and VAT units.
With two VAT accounts and USD/SAR3.75, the native base VAT rows sum82.51 for
the charge example and67.51 for the allowance example. Those are the actual
ledger amounts, not a new whole-header conversion to82.50/67.50. The accounting
TaxTotal reads those VAT rows only; the mixed base header includes the fee and
is not VAT. Detailed DOC VAT, QR due/VAT and native outstanding stay distinct.
No invoice, GL/PLE or historical artifact is rewritten. This source policy and
its new fiscal allocations still require adoption review; no approval is inferred.

## Runtime and qualification

Sales/POS ordinary, committed worker, Debug and single/all Compliance reuse the
common source frame and emitter. The old runtime assertions are extracted into
one shared test helper; their actual operations/custody checks remain intact.
New and previous cases run side by side. All HTTP is intercepted and any SQL is
fixture-owned Unix only under the mandatory offline guard. Fake accepted replies
are neither authority acceptance nor installed posting evidence.

Final counts/logs are in STATUS.md. Tests include raw mixed and uniform native
inputs, returns, both currencies, template/invoice sources, multiple accounts,
Net Total discounts, fractional fee budgets, both rounding modes, quantities,
per-item fee rates, zero-net carry, scoped declaration drift, prior single-group
compatibility and actual native GL/PLE. Selections overlap. Currency and account
roles are not guessed from a test result.

The final affected financial/source selection passes4373, private runtime and
unchanged onboarding selection448, fixed81 profile20834 and native/legacy
selection4144. Fresh3072 monetary observations and their reviewed12-outcome CSV
remain unchanged. All820 allocation cases are included in the4373 selection;
the21-case native accounting subset is overlapping evidence. No installed,
SDK/scanner, authority or adoption acceptance is claimed.

## Remaining workstream obligations

The existing Company line-discount setting now has an exclusive native price
source contract with item/Net discounts, described in
[COMPONENT_PRICE_PRESENTATION.md](COMPONENT_PRICE_PRESENTATION.md). Included/
Grand Total and broader gross-presentation obligations remain engineering work.

Declared-component metadata now has an explicit native16 pending-to-physical
source boundary, qualified separately in
[NATIVE_COMPONENT_PREFLIGHT.md](NATIVE_COMPONENT_PREFLIGHT.md). Rendering and
final admission still require physical details; this narrows only that specific
preflight obligation below and does not close wider lifecycle engineering.

Compound/custom component bases, repeated-account ownership, wider multiple-row
allocation/rounding dispositions, gross-price presentation, native16 draft
transient-versus-saved detail lifecycle, remaining Grand Total/VAT conflicts,
initial-advance original resource and settlement/reference composition, nominal/
nontrade/VAT-report and all broader financial/history/retry requirements remain
engineering work. Not every valid native invoice has a fiscal representation
under this declared policy; unresolved cases stay visible. The new fields are
not exposed as a finished feature. Existing240/nominal/rounding/payable reviews
stay immutable and unapproved. Installed15/16, SDK/scanner and fictional Company
restore/adoption remain later separately gated acceptance. No Workstream4 move.
