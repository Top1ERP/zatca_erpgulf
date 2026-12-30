# Shared native bank and unallocated-credit units

Workstream3 remains active. Ordinary receipts/refunds now use the same recorded
unit contract as qualified Dunning receipts. The unit helpers move from the
fee-specific module to `payment_collection_units`; fee ownership and capacity
remain in `advance_dunning_collection`. No native amount or source record is
rewritten by this extraction/integration.

## Two coherent recorded allocation forms

The original reader admitted a cent-based party-quantity equation and required
every bank/account quantity to equal a cent base or transaction amount. Actual
native calculation and SQL storage retain additional account precision. The
shared reader now verifies both these forms against complete GL/PLE:

1. A coherent recorded legacy receipt whose selected plus unallocated account
   quantities equal its saved party quote. Native per-leg base/transaction
   checks still apply; it is not rewritten into today's constructor formula.
2. A native base-derived unallocated credit. Its saved Company remainder is
   divided using the saved party rate and stored at native scale9. Its account
   quantity can differ from the simple quote-minus-allocation expression.

Both forms require saved valuation, actual reference allocations, bank base/
account/transaction fields, own-credit base/account/transaction fields, complete
GL balance and exact GL-to-PLE equality. Supported pinned native kernels must
reproduce the saved arithmetic. The reader does not guess a historical setting,
fetch a rate, invent a missing foreign vector, apply an epsilon or normalize a
ledger amount to make the source pass.

Bank/own-credit account quantities retain nine decimals as nonfunding evidence.
The typed original-invoice resource vectors keep their existing cent contract;
only actual invoice AR legs contribute funding. `NonfundingLeg` is deliberately
not a `LedgerMovement`, so it cannot enter a fiscal settlement part by accident.

## Native observations and joined behavior

The original shared native amount helper is executed for Sales Invoice and
Dunning callers, Receive and Pay, in both pinned versions. Its float product is
retained until SQL storage. For example, 10USD at3.123456 can retain
31.234560000000002 before SQL and31.234560000 after physical scale9, while its
Company base is31.23. A Decimal equality assertion on the pre-storage float
would be incorrect; neither the helper nor its output is changed to satisfy it.
The16 rate-provider boundary is explicitly supplied; the15 saved conversion
field remains native. No external quote service or working site is contacted.

A20USD ordinary receipt allocating10USD retains its raw SAR bank quantity and
the native own-reference credit. Only10USD enters original-advance funding.
The joined second final consumes115 fiscal advance, transfers10 cash, closes
the original to0 and leaves220 due on the new final. Its financial XML fragment
is identical before/after posting. SAR and USD and native signed refunds are
qualified; the refund restores the original resource without creating a fee role.

The existing Dunning fee, capacity, declaration-drift and refund qualifications
remain in force. This generalization does not classify an unknown deduction as
cash or grant its own credit to an original invoice.

## Remaining boundaries

Original invoice allocations below a cent need a separate fiscal-resource
contract; internal account precision alone cannot authorize their conversion.
Generic charges/discounts/taxes, complete
legacy/custom recovery, unsupported currency vectors, all native distribution/
final-carrying requirements and the rest of WORKSTREAM_3 remain active.
The later [PAYMENT_EXCHANGE_FUNDING.md](PAYMENT_EXCHANGE_FUNDING.md) adds explicit
native receipt-local FX ownership without widening original fiscal money or
reclassifying the bank/own-credit counterlegs.
The subsequent [SEPARATE_NATIVE_RECEIPT_UNITS.md](SEPARATE_NATIVE_RECEIPT_UNITS.md)
extends that same contract to native separate-account fee/FX combinations while
keeping each real clearing pair and Payable PLE independently proved.

All native bodies run with the existing explicit metadata, load/naming/insertion
and master-policy services on fixture-owned TCP-disabled MariaDB/private Unix
sockets. No installed save/submit/cancel/reconciliation acceptance is inferred.
The mandatory guard denies external network and site initialization. No live
source/site/schema/configuration/service, authority request, installed/dummy
Company, SDK/scanner, deployment or adoption action occurs.

## Verification

The final affected local selection passes 344 cases in34.80s. The final private
selection passes 494 in338.02s: 16 new ordinary unit/posting/refund controls,
46 Dunning funding controls,125 earlier ordinary receipts,165 exchange/refund
receipts,134 separate-account receipts and eight native persistence controls.
Earlier focused runs overlap and must not be added.

The first new assertion compared a native pre-storage float directly with an
exact Decimal product; it was corrected to assert the unchanged float result
and separately verify SQL scale9. The16 pure-helper probe also needed its
declared rate-provider dependency. No native method, bank amount or desired
financial output was changed to satisfy either test.

The 13 old unit controls move to the common module's suite, and eight actual
native amount-helper controls cover both versions/callers/directions. The new
private cases cover receipt-only/overpayment, joined second-final XML stability
and signed refunds. Existing Dunning conflict/drift and legacy receipt controls
remain green. Registration is315 local/167 private/1 UI; unchanged fixed81 and
UI VM were not rerun. Changed Python parsing/diff checks, five immutable
financial and read-only live witnesses pass. Workstream3 remains active.
