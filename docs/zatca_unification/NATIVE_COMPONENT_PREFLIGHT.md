# Native16 component preflight before detail persistence

## Problem and source boundary

The pinned native16 controller clears `item_wise_tax_details`, activates
`update_item_wise_tax_details`, and records `_item_wise_tax_details` rows with
references to the actual item and tax objects. `AccountsController.on_update`
calls `process_item_wise_tax_details` to assign physical references and insert
the detail rows later. Component validation runs earlier. Requiring a nonempty
physical table at that earlier point rejects a coherent freshly recalculated
document. Treating every empty table as a legacy rate-map fallback would also
admit broken saved sources.

Pinned ERPNext16 source is `ade850bbd6a7412e9994a9637d2c5c713771632a`.
The controller and original physical projection execute under the existing
immutable native-tax applicability/component source oracles. Existing native
calculation producer pins and monetary review files are unchanged. Framework
insertion assigns child names before its validation hooks; this projection
does not create names or represent an earlier unnamed construction phase.

## Explicit preflight projection

Only the tax-metadata adapter opts into `allow_pending_details=True` for the
declared-component source proof. The default reader, financial renderers and
final XML admission retain physical-table ownership. The preflight projection
requires all of the following:

- An explicitly present, empty physical detail table.
- Sales Invoice or POS Invoice at native draft/submission status0/1.
- The active native update flag and a nonempty pending row sequence.
- Exact object identity with the current named item and tax objects. Copies
  bearing the same names are rejected.
- Complete, unique item/account pairs, with only the existing explicit native
  `N/A` omission rule. Numeric zero remains an applicable observation.
- The same scoped/signed rate rules and independent account/group/amount proof
  used after persistence.

Nonempty physical tables always own their decision, including partial/broken
ones; temporary objects cannot override them. An inactive update flag, missing
pending source, cancelled document or copied/dangling references cannot select
a legacy map fallback. The projection reads rates and pair presence only.
It does not read pending COMPANY amounts as DOC shares, divide them by FX,
calculate tax, mutate a document, insert children or call an API.

The immutable index also exposes physical pair presence without reading the
rate of an unconsumed Actual component. Actual allocation therefore uses the
same pair completeness proof before and after projection. Omitted Actual/N/A
allocations remain held; a successful VAT index is not evidence that the Actual
component applies to every item.

## Monetary behavior and qualification scope

No financial selection or rounding rule changes. A mixed5%/15% example with
200.00 goods and20.00 Actual charge retains10.00/10.00 charge allocation,
22.00 VAT and242.00 due in both phases. Discounted final item nets, native
accounting VAT and return direction retain their existing source contracts.

The qualification compares pending preflight with the actual pinned physical
projection, then shared financial XML and final financial validation. It covers
Sales/POS, SAR/USD, single-group/item-group policy, Actual/net/quantity fees,
charges/allowances, templates/invoice defaults, returns and Net Total discounts.
Negative controls cover phase/flag/shape, copied and dangling objects, duplicate
or missing pairs, stale physical sources and nonnumeric rates. No document
save/db_set is called by preparation. Runtime qualification retains owned SQL,
mandatory offline guard and intercepted HTTP.

Final evidence:419 passed in39.24s in the new lifecycle module,448 passed
in49.46s in the three private runtime/onboarding files and20834 passed
in117.55s in the fixed81 profile. All1500 prior component/rate cases also pass
in the initial four-file selection; its192 new POS failures were the wrong
expected exception class in a refusal assertion. The corrected test checks the
adapter-specific exception and exact empty-physical-source code. Selections
overlap; logs and unchanged producer/review/witness checks are in STATUS.md.

## Remaining boundaries

This is the declared-component metadata lifecycle. It does not claim that
every legacy or all-VAT preflight reader has adopted pending projection. It
does not permit rendering/issuing from pending rows, alter historical custody,
install the component policy fields or complete broader Workstream3 obligations.
Installed15/16 insertion/posting, SDK/scanner and fictional Company restore/
adoption remain separately gated acceptance. No live source/site/service change
and no authority API call. Workstream3 remains active.
