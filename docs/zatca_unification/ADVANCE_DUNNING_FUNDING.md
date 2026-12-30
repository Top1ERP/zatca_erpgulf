# Recorded Dunning fees beside original-advance cash

The subsequent [SEPARATE_NATIVE_RECEIPT_UNITS.md](SEPARATE_NATIVE_RECEIPT_UNITS.md)
extends independent fee/FX role proof to native separate-account receipts/refunds.
It also preserves their base-derived scale9 own credit; it narrows the initial
separate-fee boundary below without changing issued financial money.

Workstream3 remains active. Current ordinary Payment Entries with declared
Dunning fee ownership can now contribute their actual original-invoice AR
collection to the advance settlement budget. Previously their nonempty
deduction table caused the blanket `advance_payment_accounting_adapter` hold.
Unknown deductions/taxes and separate-account fee combinations still require
their own adapters; they are not inferred from descriptions or Account type.

## The actual allocated principal owns the funding

In the qualified receipt, the Customer quote is 20: 10 settles the original
invoice and 10 pays a Dunning fee. Only the original AR movement contributes
10 to advance funding. Bank gross money, Dunning income and the Payment Entry's
own unallocated credit never become extra original-invoice collection.

For USD at 3.123456 the actual native constructor/amount methods retain:

- 20 USD Customer quote and 62.46912 SAR received-account quantity;
- 62.47 SAR Company bank/base movement;
- 10 USD / 31.23 SAR against the original invoice;
- 31.23 SAR Dunning income, and the native 0.01 SAR own-reference AR credit.

The latter's stored account quantity retains nine decimals. The bank's account
quantity can also retain more than two decimals even though its Company base
and processed transaction amounts are rounded. These are independently checked
nonfunding witnesses. They are never coerced into the cent-based original fiscal
resource vectors. Native storage evidence:
[NATIVE_LEDGER_CURRENCY_PRECISION.md](NATIVE_LEDGER_CURRENCY_PRECISION.md).

## Saved ownership and complete accounting proof

Discovery still locks active original-reference GL, saved Payment Entry,
complete voucher GL and active PLE. For declared fee receipts it additionally
locks each named Dunning in sorted order and reads the current Company-unit
fee capacity using the shared native/custom aliases. Company/customer, active
source identity, declared income account, saved fee valuation, deduction
direction and capacity must agree. Conflicting/unavailable aliases and unknown
nonzero deduction roles require review. Another valid fee payment can coexist:
global paid totals validate capacity but do not enter this receipt's immutable
declaration.

The recorded fee declaration and source identity/valuation do enter the
collection observation. Posted verification reloads them; changing the fee
source cannot silently reuse the original cash observation even when fiscal
release vectors and receipt GL have not changed.

The observer independently verifies saved references, original allocated base,
bank base/account quantities, Company fee counterlegs, native own-credit
base/account quantities and every transaction side. Supported pinned native
rounding kernels must reproduce the saved valuation and transaction fields;
no historical global setting is guessed or chosen to rewrite money. Complete
GL base/transaction balance and GL-to-PLE reference/detail/dimension/base/account
equality are also required. A one-nanounit PLE difference is rejected, as is
compensated bank/own-credit transaction drift that leaves the voucher balanced.

Native rate arithmetic here only checks existing recorded fields. It never
produces a missing original-invoice currency vector, fetches an exchange rate,
changes a receipt or creates a GL/FX/Round Off entry. Only actual original AR
legs become the existing typed fiscal-currency cash movements. Other invoice
allocations and own credits remain outside that original's resource budget.

## Joined native settlement and refund

The joined control starts with the existing qualified first final and its
previous own-POS collection. A native Dunning draft is edited to allocate 10
of its selected principal and pay its full fee; original native amount/GL/PLE
bodies calculate and store that receipt. The next final consumes 115 fiscal
advance but transfers only the newly collected 10. Its outstanding is 220;
the original closes to 0. Original advance, earlier-final and receipt GL remain
byte-for-byte unchanged, and the new final's financial XML fragment is identical
before and after posting. Both SAR and USD source controls execute in 15/16.

An actual signed native Pay refund reverses the original 10 collection and
the fee separately. Its recorded bank/own-credit sides stay native. The net
external original collection is then zero, the next final transfers no cash
from those two receipts, its outstanding remains 230 and the original closes
to 0. Income/fee refund money is not reclassified as original advance cash.

## Exact boundaries

Source-specific global/current receipt, full actual ledger and native metadata/
monetary bodies run with explicit private ORM naming/load/insertion and master
policy services. This is not installed save/submit/reconciliation/cancel
acceptance. The receipt source uses actual native constructors and amount
recalculation, not an injected matching VAT/GL map.

The follow-up [ORDINARY_RECEIPT_UNITS.md](ORDINARY_RECEIPT_UNITS.md) extracts the
shared recorded-unit contract and adopts it for ordinary receipts without fees,
including native raw bank quantities, own credits and coherent legacy records.
It does not turn those counterlegs into original-invoice funding. The later
[PAYMENT_EXCHANGE_FUNDING.md](PAYMENT_EXCHANGE_FUNDING.md) adds an independent
native PE exchange-role proof for ordinary receipts/refunds; it keeps FX outside
original funding. Separate-account fees/FX, generic charges/discounts/taxes,
source currencies without recorded foreign vectors,
mixed-unit Dunning, native final carrying cents, custom/legacy adapters and all
other WORKSTREAM_3 requirements remain active.

All SQL is fixture-owned, TCP-disabled and uses registered private Unix sockets
under the mandatory offline guard. No live code/site/schema/configuration,
service, installed/dummy Company, authority request, SDK/scanner, deployment or
adoption action occurs. Workstream3 is not closed by this package.

## Verification

- Affected local selection: 336 passed in 34.90s.
- Broad private receipt/regression selection: 474 passed in 322.80s, comprising
  42 then-current Dunning funding controls, 125 ordinary receipts, 165 recorded
  exchange/refund receipts, 134 separate-account receipts and eight native
  persistence controls.
- Final complete Dunning funding selection: 46 passed in 38.01s after binding
  the consumed source date/reference scope. These 46 replace/extend the earlier
  42; they are not added as 46 distinct cases. The other 432 broad controls are
  unchanged by that Dunning-only declaration extension.

The final 46 cover four original-only observations, four joined second finals
with identical financial XML, 28 conflicting header/role/GL/PLE/source controls,
four signed refund/final controls and six exact posted-declaration drift checks.
Fixture corrections supplied normal NULL child defaults, preserved dictionary
PLE construction and matched native child-precision method signatures; no
expected monetary field or native method was altered to make a case pass.

Registration is 315 local suites, 166 private suites and one UI suite. Unchanged
fixed81 and UI VM were not rerun. Changed Python parses, diff checks, five
immutable financial witnesses and read-only live HEAD/dirty/address/signature
witnesses pass. No installed lifecycle or overall workstream acceptance follows
from these source/SQL qualifications.
