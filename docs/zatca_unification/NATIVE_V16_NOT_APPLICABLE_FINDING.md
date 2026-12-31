# Native16 not-applicable tax observations — source finding

This document preserves the original source finding in Workstream3. Its
required follow-up is now implemented and qualified in DEV under
[NATIVE_TAX_APPLICABILITY.md](NATIVE_TAX_APPLICABILITY.md). The historical current/
required sections below describe the finding before that increment, not a
remaining blanket omission hold. Neither document is installed/regulatory or
adoption acceptance; existing rounding disagreements remain held.

## Pinned source evidence

The immutable public ERPNext16 commit is
`ade850bbd6a7412e9994a9637d2c5c713771632a`.
[Its stock source](https://github.com/frappe/erpnext/blob/ade850bbd6a7412e9994a9637d2c5c713771632a/erpnext/stock/get_item_details.py)
has full-file SHA256
`17a9408bc39552c3e5f6f1058e075ac607cd7678ee133467f455a854bb781f46`.
It was fetched read-only into the existing pinned `/tmp` source cache; no working
application, fixture source body or site was replaced. Upstream license is GPLv3.

- The actual `NOT_APPLICABLE_TAX` constant is `"N/A"`.
- `get_item_tax_map` starts with invoice tax rows not marked as added by an item
  template, then applies same-Company Item Tax Template rows.
- A template child's `not_applicable` flag emits that sentinel instead of its
  numeric `tax_rate`. The numeric field alone therefore cannot establish whether
  that component applies.

The already pinned native16 tax controller has full-file SHA256
`b50607b8b7891a5e82542fe36bd61a3342d2995a1faf103a21cae8554056f5aa`.
Its complete `get_current_tax_and_net_amount` body returns before
`set_item_wise_tax` for the sentinel. Numeric zero takes the normal path and
records a physical item/tax detail. An absent pair can therefore have a specific
native explanation; it cannot generally be equated to an observed zero rate.

## Current application boundary

`account_tax_rates.index_item_account_rates` requires every numeric v16 physical
item/tax pair and holds a partial table. `select_declared_vat` currently reads
numeric template rates without qualifying the upstream `not_applicable` flag.
These strict rules need a distinct native16 applicability contract before
admitting the explained omission. No customer invoice or installed failure is
inferred from source inspection alone.

The numeric native calculation fixture currently supplies the different string
`"Not Applicable"` as an unused dependency. All its existing numeric controls
remain evidence for numeric behavior; they do not qualify the actual native
sentinel or omitted-pair semantics. The next qualification must bind the real
constant and original map producer, retaining every existing source/body pin.

## Required implementation and evidence

1. Keep applicability distinct from VAT rate/category. An unused component can
   be explicitly not applicable; a missing selected VAT observation must not
   become a zero/exempt classification.
2. Admit an omitted other-account pair only from the precise saved native
   applicability declaration and declared fiscal ownership. Missing, stale,
   dangling, duplicate or unmarked partial data retains its hold; complete
   numeric v16 detail ownership must not fall back to stale v15 maps.
3. Qualify the actual template flag, native map builder, full native calculation
   and persisted physical detail shape. Preserve native zero as an observed
   numeric zero. Keep v15 source behavior and legacy APIs unchanged.
4. Join explicit one-VAT-component ownership, per-account totals, Sales/POS
   generation and the final admission gate. Cover selected/other components,
   both currencies, returns and distributed Net/Grand discounts without a
   second deduction or inclusive-tax division.
5. Recheck the existing numeric producer/3072-member review and immutable240
   artifacts. Update producer identity only with fresh evidence; no financial
   approval or adoption is implied by another passing test count.

This does not resolve generic freight/retention/other-tax roles, multiple active
components, native rounding conflicts or the wider WORKSTREAM_3 requirements.
No live source/site/schema/configuration/service, authority request, installed/
dummy Company rehearsal, SDK/scanner or adoption action occurs in this finding.
