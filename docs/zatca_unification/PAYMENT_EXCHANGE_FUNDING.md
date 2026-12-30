# Receipt-local exchange deductions and original-only funding

Workstream3 remains active. A saved native Payment Entry exchange deduction can
now coexist with original-advance cash funding in the ordinary party account.
It is a verified nonfunding counterleg, separate from a reference-specific
realized-FX Journal Entry. No invoice, receipt, rate, bank amount, fiscal value,
GL or PLE is repaired by this reader.

## Native role and recorded evidence

Both pinned native versions generate one `is_exchange_gain_loss` deduction for
the rounded difference between `base_paid_amount` and `base_received_amount`.
Their native unallocated-credit calculation excludes this deduction. Their
deduction GL builder posts the signed Company amount, with the transaction
amount converted using the saved receipt transaction rate.

The new `advance_payment_exchange` reader requires exactly one nonzero flagged
row, its exact native header difference, no simultaneous Dunning owner, and an
uncached Account/Company/currency identity under the caller's transaction lock.
Today's Company default FX account does not replace the historical saved
account. Textual truthiness, multiple flags, missing native identity and an
unrelated deduction do not authorize a counterleg. The local observation
rechecks the immutable declaration before using it.

Both paid and received amounts must be positive. The actual pinned native
mandatory validator rejects a zero received amount; a balanced all-FX/zero-bank
map therefore cannot supply cash merely because its monetary builder can be
called directly. The new guard preserves that native boundary without invoking
installed posting. The complete native validator is added to the existing
checked source oracle; every earlier excerpt, hash and metadata witness remains
unchanged.

The common collection observer then proves the actual FX GL direction, Company
and transaction vectors, every bank/own-credit vector, reference allocations,
complete voucher balance and exact GL-to-PLE agreement. Supported pinned native
rounding kernels must reproduce recorded amounts; no rate lookup, epsilon,
extra rounding entry or missing foreign vector is introduced. FX remains outside
the original-invoice `SettlementPart` and resource budget.

The original native constructor, `set_exchange_gain_loss`, amount helpers and
deduction GL builders execute from the checked source bodies already registered
in `dunning_payment_native_oracle.json` and the existing payment native fixture.
Version pins remain ERPNext15 `572d8530b6258231e31f294474cc1818f693d10b`
and16 `ade850bbd6a7412e9994a9637d2c5c713771632a`. No authority or current-rate
service is called.

## Before and after

Previously any receipt-local exchange deduction hit the ordinary receipt's
blanket accounting-adapter hold. The new reader admits only the independently
proved native role; other nonzero deductions and taxes retain their own holds.

For a20USD receipt at3.123456 with10USD allocated to the original:

- Company party base is62.47SAR. Bank50SAR produces a12.47SAR FX debit;
  bank80SAR produces a17.53SAR FX credit.
- Original collection remains10USD /31.23SAR in both cases. Neither the FX
  amount nor the bank gross increases original-advance cash.
- A declared Dunning fee, when present, stays separate. Its Company fee and
  native own-credit remainder keep the existing ownership and unit checks.

The joined second final consumes115 fiscal advance, transfers only the10 cash,
closes the original to0 and leaves220 due on the final. The final's financial
XML fragment is identical before and after posting. Native signed Pay refunds
reverse the original cash only; after their reversal the next final transfers
zero net external cash and retains230 due.

Reference-specific FX Journals are still proved by `advance_exchange_collection`
and adjust the original AR base once. Combined controls use a40USD quote,
60SAR bank amount and saved party rates2.5/4.0, with/without Dunning fees and
with/without native signed refunds in both versions. Receipt-local FX and the
reference Journal have distinct declarations; only the latter corrects the
original carrying base to31.23SAR for10USD. Neither changes fiscal XML.

## Conflicts and historical continuity

Tests reject invalid/missing/duplicate native flags, dual fee ownership, unknown
nonzero deductions, header/FX amount drift, wrong Company/currency/role accounts,
GL base or transaction drift, one-nanounit own-credit PLE drift and unsupported
separate-account mode. A compensated FX/bank transaction edit is rejected even
when the whole voucher stays balanced. These reads leave the owned source,
masters and ledgers unchanged.

Posted verification also rejects changed FX child identity or cost center even
when the amount and existing ledger have not changed. The immutable declaration
is retained with the collection observation; it is not reconstructed from a
current Company default. This is continuity checking, not authenticity or
installed lifecycle acceptance.

## Exact remaining boundaries

The subsequent [SEPARATE_NATIVE_RECEIPT_UNITS.md](SEPARATE_NATIVE_RECEIPT_UNITS.md)
adds native separate-account precision and independent fee/receipt-FX role proof,
including combined reference-FX and signed refund controls. It narrows the
separate-mode boundary of this initial package; the remaining contracts below
and all wider financial obligations still apply.

Shared-account fee/FX role collisions,
generic bank fees/discounts/taxes, source currencies without recorded foreign
vectors and sub-cent original fiscal allocations still require their own
contracts. Native whole-voucher rounding residues are not silently absorbed.
Full installed lifecycle, complete historical/custom recovery, source carrying/
distribution and all other WORKSTREAM_3 requirements remain open. No transition
to Workstream4 or adoption readiness follows from this package.

All SQL runs on fixture-owned TCP-disabled MariaDB/private registered Unix
sockets. Metadata, saved-document loading, naming/insertion and master policy
remain declared services. No live code/site/schema/configuration/service,
installed/dummy Company, authority request, SDK/scanner or deployment occurs.

## Verification

The expanded focused private selection passes68 in61.11s: eight ordinary/fee
receipt observations and joined finals, eight signed refund/final controls,
32 conflicting-evidence controls, four posted-declaration controls and16
combined receipt/reference-FX/refund controls. Focused earlier runs overlap.

The affected local selection passes2988 in57.99s after the zero-cash guard. The
broader private regression before that final guard passes574 in415.80s:68 then-
current FX controls,16 ordinary native-unit controls,46 Dunning funding controls,
125 earlier ordinary receipts,165 reference-exchange/refund receipts,134
separate-account receipts, eight native persistence and12 native payment-builder
controls. After adding the zero-cash guard, the final affected private selection
passes140 in124.72s:70 FX controls,16 ordinary native-unit controls,46 Dunning
funding controls and eight native persistence controls. The other broad lanes
do not use the changed FX-only amount guard. These selections overlap and
their totals must not be added.

The broader local run initially exposed two
stale marker-only historical reference fixtures. Their saved original identity
and VAT sources were completed using the existing baseline fixture; the two
positive115 reference XML expectations and runtime admission code are unchanged.
No immutable original baseline or review witness is edited.

Registration is316 local/168 private/1 UI, with the fixed81 and unchanged UI VM
not rerun. Changed Python parsing/diff checks, all five immutable financial
witnesses and the read-only live HEAD/dirty/address/signature witnesses match.
Workstream3 remains active; installed and all other external acceptance gates
are still unperformed.
