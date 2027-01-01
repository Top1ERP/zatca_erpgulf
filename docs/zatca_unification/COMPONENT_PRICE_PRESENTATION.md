# Native exclusive pricing for declared document components

This records the original exclusive-price increment and its historical
qualification. [NATIVE_COMPONENT_DISCOUNTS.md](NATIVE_COMPONENT_DISCOUNTS.md)
supersedes the stored-share equation and blanket included/Grand Total holds
below with a complete original/current native budget and independent VAT proof.
Other monetary and lifecycle boundaries remain active.

## Source policy and previous behavior

Declared component preparation previously held every Company with
`custom_submit_line_item_discount_to_zatca` enabled. It now supports that
existing setting for an exclusive-price, ordinary/Net Total discount contract.
Setting-off behavior and all-VAT/legacy pricing remain unchanged. No new field
or site setting is installed or enabled by this work.

The new pure reader uses the saved native `net_rate` as the final unit price.
Original item amount must match original rate times quantity at document
precision; original amount minus its recorded distributed discount must equal
the final item net. Final net rate times quantity must independently reproduce
that net. Rates, original amount and distributed share must have the proper
direction. Shares must sum to the normalized document discount, and original
amounts must sum to native `total`.

Gross unit price follows existing POS source precedence:
`rate_with_margin`, then `price_list_rate`, then `rate`; the first nonzero source
owns its value. An active malformed/negative value is not skipped to another
alias. Gross cannot be below the original or final unit price. Inactive later
aliases are not consumed, and the complete feature is inactive when its
Company setting is off. No tax percentage, COMPANY amount or FX division is
used to manufacture gross price.

Any included-price tax row or active Grand Total discount keeps the existing
presentation hold. Those modes need their separate native extraction/discount
contract. Nominal, nontrade and advance modes retain their existing component
boundaries. This is not a blanket claim that those invoices are invalid.

## Rendering and independent final admission

Shared Sales/POS emission adds price base quantity1. When gross exceeds final
native net rate it adds one price discount equal to their exact difference,
with the recorded gross as base. This display does not reduce line net, VAT,
document allowance/charge, payable or QR again. Existing final line nets already
contain the distributed invoice discount.

One common unit-price presentation emitter also serves existing POS lines;
its duplicate base-quantity/discount serialization is removed. Legacy POS source
eligibility and formatting/evaluation order stay unchanged. Source preparation
remains separate because the new component profile has stricter ownership
and eligibility requirements than the older POS route.

Final financial admission separately anchors the emitted net unit price, base
quantity and optional gross/discount to this source projection. A formatter
that increases gross and discount together cannot pass merely because its
price equation still balances. Removing the required discount or adding a
zero discount also holds when it disagrees with the source policy.

For two goods originally100 each with a10% item discount, native original
amounts are90 each. A20 Net Total discount leaves80 each. With a mixed5%/15%
Actual20 charge, the final line net160, component charge20, VAT18 and due198
remain unchanged. Unit gross100 and final net80 display a20 unit discount;
the invoice discount is not subtracted a second time.

There is a deliberate unit-price presentation difference in this newly admitted
setting-on profile: native net rate can use six decimals where the setting-off
component profile derives twelve decimals from final net divided by quantity.
For net100 and quantity3 these may be33.333333 and33.333333333333. Both reproduce
the same100.00 line net. This does not change any original accepted artifact or
the setting-off XML. It remains a development/adoption review item.

## Execution ownership and evidence

The execution-local partial fallback now binds `rate_with_margin`; other price,
amount and distributed-discount fields were already bound. Complete native
document observations already include every persisted item field. The durable
partial financial-v1 observation schema and historical digests stay unchanged.
Company setting drift remains separately bound by the existing settings reader.

Raw price/list/discount inputs precede complete pinned native15/16 calculation.
The local matrix compares setting-off versus setting-on monetary XML, VAT and
QR for Sales/POS, SAR/USD, charges/allowances, mixed item-template/invoice
defaults, single/item-group component policy, quantities, returns and line/
Net Total discounts. Source corruption and self-consistent XML tampering are
negative controls. Runtime composition covers ordinary, committed worker,
Debug and single/all Compliance with the setting and Net discount both on/off.
Only fixture-owned Unix SQL and intercepted HTTP are used under the mandatory
offline guard.

Final evidence:1753 source/previous-component/issuing cases in169.85s,836
private runtime cases in94.82s and20835 fixed81 cases in118.08s. The financial/
pending-price follow-up passes3587 in117.05s, including all451 lifecycle cases
and32 setting-on pending-price controls. After serializer deduplication, the
final shared emitter/POS/frozen Sales read-order selection passes1946 in92.85s,
including all1049 new price cases, and all512 affected private compositions
pass in71.56s. Earlier8-case and14-case subsets overlap these results. Logs,
unchanged retained monetary reviews/producer and exact witness checks are in
STATUS.md. No distinct-invoice total is inferred from overlapping selections.

Native posting/pricing-master discovery, full installed15/16, SDK/scanner,
authority acceptance and fictional Company restore/adoption are not inferred.
The wider included/Grand Total/gross-price, component/rounding, advance,
history/retry and all other Workstream3 obligations remain engineering work.
No live source/site/service change or authority API operation. No Workstream4
transition and no financial adoption approval.
