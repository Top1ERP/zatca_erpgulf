# Native later reconciliation of separately booked advances

Workstream3 remains active. A separately booked Receive advance now retains its
original credit units while the real current native header is independently
validated. Only actual original AR clearing contributes funding. No historical
GL, PLE, saved quantity, rate or invoice monetary XML is repaired or rewritten.

## Reproduced source behavior

The pinned native15/16 reconciliation caller appends new separate-account GL
through `make_advance_gl_entries`, rather than rebuilding the original receipt.
It also recalculates the saved unallocated amount from current rounded base.
The new source controls retain complete original GL rows and add exactly the
new reference's two clearing rows. SAR controls already match. Foreign controls
expose a scale9 difference between the retained credit minus clearing quantities
and the freshly recalculated header. The earlier ordinary normalization held
with `advance_payment_reference_ledger` despite valid current separate GL/PLE.

The initial selection therefore passes8 SAR and fails8 USD in21.78s. The
corrected shared-unit contract passes all16 in21.72s without changing actual
ledger quantities or the saved header. This is a new admission of coherent
native retained-credit data, not a financial policy change or adoption action.

## Two monetary frames, one actual current ledger

The separate reader first validates complete real current Payable/Receivable
GL/PLE signs, ownership, dates, dimensions and every saved reference clearing
pair. For a foreign Receive remainder disagreement only, a proper ordered
reference prefix must explain an earlier coherent credit frame using actual
retained own-credit and prefix-clearing vectors. The same ordinary receipt
observer proves that monetary frame, including bank, fee/receipt-FX roles,
base/account/transaction amounts and whole-voucher balance. Its PLE mirror is
explicitly a shape input; it is not claimed to be a retained historical PLE or
an authenticated old saved header.

One supported pinned rounding kernel must reproduce every child's actual base,
including two children naming the same invoice. A cent moved between balanced
clearing pairs cannot hide behind an unchanged invoice/receipt aggregate. Actual
parent dimensions remain present in normalization. Positive bounded ascending
child indices retain their real identities and may contain gaps.

`RetainedUnallocated` is internal nonfunding evidence tied to this exact monetary
header. The ordinary observer still validates the real current header's native
unallocated equation before binding it. Its checked remaining base must equal
actual retained base; only the separately proved raw account quantity is kept
for the current physical ledger comparison. Bank/own transaction checks and
whole-voucher balance still run. The quantity is never converted into a fiscal
`LedgerMovement`, tolerance or extra original cash.

Matching direct Receive and Pay quantities return to the existing reader
without another declaration. A mismatching Pay, missing/unsupported unit,
changed scope or unproved prefix still holds. Raw saved headers, actual retained
vectors and index evidence remain part of current observation identity, so
posted releases cannot silently reuse changed dependencies.

## Native execution and explicit services

The source oracle appends the complete native `make_advance_gl_entries` body hash
for each existing pinned15/16 file; all previous file/body hashes remain exact.
The caller now receives the actual original receivable account for its new
reference. Existing Company reconciliation policy is explicitly Advance Payment
Date in these controls. Native caller/guards, reference/amount update, separate
outer builder, actual application clearing override, GL processing/merging,
currency validation, PLE and outstanding bodies execute unchanged.

The fixture's insertion service can assign a new batch name prefix while keeping
the real voucher identity, per-row native currency/date and every earlier row.
Current optional dimension fields remain explicit owned ORM/metadata services.
No installed save/submit/reconcile/cancel lifecycle is inferred. All SQL is on a
fixture-owned TCP-disabled server/private Unix socket under the mandatory
offline guard; no external network or site initialization is allowed.

## Qualification

Twelve local unit controls pass in0.12s. They separate current native base from
actual retained quantity, reject another header/base, unproved native base,
negative/Boolean/sub-nanounit or untyped evidence, and preserve matching direct
Receive/Pay scale9 data.

The expanded158-case selection passes152 with six mutation-target assertions:
native separate credit has two own rows, whereas the new negative test assumed
one. The mutations now select an actual row by primary key and verify one row
was touched; no runtime math changed to satisfy that assertion. The corrected
focused selection, with eight additional nonintegral-rate FX compositions,
passes82 in104.61s. It includes both native versions, empty/partly allocated
prefixes, optional fees, both receipt-FX sides, separate reference-FX creation,
cumulative partial finals,24 deliberate conflicts and two posted checks.

The second final transfers only the new3 units (9.37SAR for USD), leaves225 due
on the first and227 on the second, and closes original outstanding to0. Old
receipt/earlier clearing rows and financial XML stay exact. Conflict controls
include one-nanounit old/current/header drift, compensated per-child base edits,
reference order/date, saved rate, bank transaction, parent dimension, original
date and current PLE status; readers reject without writes.

The next complete86-case run preserves all82 controls and stops four new regional
controls at a missing field in the owned PLE schema. That fixture field is now
created before source vouchers; no monetary or runtime formula changed for that
schema repair. The targeted four controls pass in7.55s. They retain source and
current region through native clearing, PLE and final posting and reject a
changed regional PLE. Historical regional source rows are explicit owned setup;
subsequent native dimension propagation is exercised, not supplied by a matching
post-calculation amount.

Normalization retains all declared accounting dimensions. The fixture's saved-
receipt and PLE insertion services forward their explicitly configured optional
fields; they do not initialize or alter a real schema. The final affected local
selection passes714 in79.04s, including12 new unit controls. The final broad
private selection passes985 in867.88s: all86 new controls plus the previous899
receipt/reconciliation/fee/FX/separate/outstanding/native persistence controls.
Runs overlap and must not be added.

Registration is320 local/173 private/1 UI. Changed/new Python syntax and diff
checks pass. Previous native file/body pins, five immutable financial and
read-only live HEAD/dirty/address/signature witnesses match. Unchanged fixed81
and UI VM were not rerun. No installed, external or adoption acceptance follows
from this source/owned-SQL evidence.

## Remaining requirements and gates

This narrows the ordinary/separate later-reconciliation boundary only for its
proved source units and Company policy. Pay/reverse/removed or reordered history,
changed reconciliation policies/scopes, mixed-unit and write-off flows, wider
tax/discount/native rounding, historical/retry/runtime/report and every other
WORKSTREAM_3 requirement remain open. No Workstream4 transition is announced.
Installed15/16, SDK/scanner and fictional-company restore/adoption remain
separately gated. No working source/site/schema/configuration/service, authority
request, deployment or adoption action occurs.
