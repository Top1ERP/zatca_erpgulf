# Separate-account native receipt units, fees and exchange roles

Workstream3 remains active. Separate advance-account receipts/refunds now reuse
the common native bank/own-credit contract and independent Dunning/receipt-FX
role readers. The complete payable/receivable clearing pair and actual PLE are
still proved before creating an ephemeral ordinary-receipt view. No source,
bank, fee, fiscal money, GL or PLE is rewritten by the observer.

## Reproduced before behavior

The earlier separate-account reader treated every party-account quantity as a
cent-based fiscal resource and required the original payable credit quantity
to equal the saved party quote. Native base-derived own credit can retain nine
decimals; a declared fee also owns part of the bank quote. Those independent
facts made the simple quote equation unsuitable for these native receipts.

The first current constructor/GL/PLE reproduction produced two passing SAR
ordinary controls and six holds: USD ordinary/fee cases hit the cent reader,
and SAR fee cases hit `advance_separate_payment_own_collection`. Native amounts
were not changed to satisfy the old condition. The cases then pass with exact
original-only funding through the shared contract.

For example, the native20USD quote at3.123456, allocating10USD, can retain
10.001108480USD unallocated without a fee. With the declared31.23SAR Dunning
fee, its remaining own credit is0.003201584USD /0.01SAR. The source bank quote,
its Company base and these own-credit quantities are different witnesses. None
is replaced with the other, and none becomes a second original allocation.

## Shared verification rather than a second money calculation

Only the separate payable's original own-credit legs and their residual view
use `NonfundingLeg`; their Company/processed transaction values retain cents,
and account quantities retain native SQL scale9. `combine_nonfunding` keeps exact
residues and every dimension key. It cannot produce a typed fiscal cash resource.
Original invoice AR and reference clearing movements retain `LedgerMovement`
and their previous cent contract.

Actual GL-to-PLE equality now reads internal account quantities at their stored
precision while preserving native Payable signs, reference/detail/date and
dimension identity. Each saved invoice reference must still own its complete
matched payable/receivable pair. Negative physical currency sides cannot hide
behind a signed aggregate. No quote comparison is removed without replacement:
the common observer independently proves saved header valuation, allocation,
bank, non-FX fee, receipt-local FX, own residual and whole-voucher balance.

Fee and FX role acquisition now precedes ordinary/separate dispatch. Their
proofs are passed through the separate projection to the same ordinary observer;
there is no duplicate fee/rate/rounding calculation in the separate module.
Reference-specific realized-FX Journals remain independent and correct the
original base once. The outer declaration retains the actual saved separate
header/references plus the common fee/FX/source declarations. Existing no-role
and reference-FX-only declaration shapes remain unchanged.

The joined second final still consumes115 fiscal advance, transfers only10
new original cash, closes the original to0 and leaves220 due. Native signed
refunds restore that cash budget to zero; the next final retains230 due.
Earlier source/receipt GL is identical after posting, and the final financial
XML fragment is identical before and after posting.

## Native source and fixture custody

Both pinned native15/16 constructors, amount helpers, party/bank/deduction and
separate clearing builders, signed processing, PLE and final/outstanding bodies
execute. New tests select the actual native separate-account setting on the
draft, using an owned Payable account in its recorded party currency. They do
not inject matching money or replace native monetary methods.

The shared owned receipt insertion seam now retains each native GL row's actual
posting date and transaction currency, including native Company-only rounding
rows, instead of assigning the voucher currency to every row. Account type and
currency services remain explicit, with owned masters. Naming/loading/insertion,
metadata and policy services are not a full installed lifecycle.

## Boundaries still open

Generic charges/discounts/taxes, shared-account fee/FX role collisions, third-
currency or absent foreign-vector history, sub-cent original fiscal allocations,
complete source/Company/settings concurrency custody, custom/legacy recovery,
full carrying/distribution and all other WORKSTREAM_3 requirements remain open.
Scale9 nonfunding evidence does not authorize fiscal sub-cent resources or
automatic historical conversion. No native amount or old ledger is normalized.

All SQL remains fixture-owned, TCP-disabled and uses registered private Unix
sockets under the mandatory offline guard. No live code/site/schema/configuration/
service, installed/dummy Company, authority request, SDK/scanner, deployment or
adoption action occurs. Workstream3 and all separate acceptance gates remain open.

## Verification

The first corrected eight-case source selection passes in9.69s. The expanded
private selection passes62 in57.73s:16 SAR/USD ordinary/fee receipt/refund joined
controls,16 receipt-FX/fee receipt/refund joined controls and30 conflicting
header/role/GL/PLE/date/reference controls. These include compensated nanounit
own-credit edits, so GL/PLE agreement alone cannot authorize false allocation.

The affected local selection passes413 in36.42s, including explicit exclusion
of nonfunding residuals from `SettlementPart` and preservation of nanounit/
dimension residues. The final focused private selection passes84 in86.49s after
adding16 combined receipt/reference-FX/refund controls and six exact posted
fee/FX/source-declaration controls.

The final broad private selection passes660 in506.15s:84 new separate native
controls,70 ordinary receipt-FX controls,16 ordinary native-unit controls,
46 Dunning funding controls,125 earlier ordinary receipts,165 reference-FX/
refund controls,134 earlier separate-account controls, eight native persistence
and12 native payment-builder controls. Focused/broad selections overlap and
must not be added. Existing no-role/ref-FX separate and ordinary behavior remains
green; no native money or historical GL is changed to satisfy these controls.

Registration is316 local/169 private/1 UI. Fixed81 and unchanged UI VM were not
rerun. Changed Python parsing/diff checks, five immutable financial and read-only
live HEAD/dirty/address/signature witnesses match. Workstream3 remains active;
this evidence does not establish installed lifecycle or external acceptance.
