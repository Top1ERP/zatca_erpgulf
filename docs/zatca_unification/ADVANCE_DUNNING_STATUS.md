# Native linked-Dunning status, historical money and fee semantics

The subsequent current-payment implementation and remaining foreign-cash
boundaries are documented in
[ADVANCE_DUNNING_PAYMENTS.md](ADVANCE_DUNNING_PAYMENTS.md). The constructor
finding below is retained as its original diagnostic evidence.

Workstream3 remains active. This package qualifies the existing application
Dunning guard against the actual version-specific linked-status consumers.
It introduces no new runtime writer or validation bypass. Invoice/account unit
conversion, arbitrary legacy schedule repair and installed lifecycle acceptance
remain separate requirements.

## Submitted history does not become a new current claim

New Dunning mapping/validation still checks selected invoice access, current
recorded debt, native account/invoice currency agreement, due dates and the
saved payment schedule. Those creation checks are appropriate for a new claim;
they must not be added to a historical status-only transition.

Native15 changes a linked Dunning's status using `save()`. The actual Frappe15
before-save dispatcher selects `before_update_after_submit` for a submitted
document. It does not call `validate` or recalculate the historical overdue rows
against the newly paid invoice. Native metadata permits status updates after
submission. Native16's status helper uses `db_set('status', ..., notify=True)`.
Both paths therefore preserve the original Dunning principal, interest, fees,
base amount and child rows. No supplemental skip flag or replacement status
engine is needed for the qualified submitted path.

The original suspicion that every such status update would hit the new-claim
guard was rejected after tracing actual lifecycle dispatch. Tests retain that
distinction rather than adding an unnecessary validation exception.

## Preserve the version-specific fee policy

| Native consumer | Qualified behavior |
| --- | --- |
| ERP15 linked invoice status | Resolves when the referenced principal/schedule no longer has debt; it does not acquire ERP16's separate fee-payment policy |
| ERP16 linked invoice status | Keeps a Dunning unresolved while principal or its interest/fee remains unpaid |
| ERP16 paid fee reader | Sums only submitted Payment Entry deductions for this Dunning in Company currency; the negative native deduction settles the fee |
| ERP16 fee payment/cancellation callback | Draft deductions do not settle fees; submitted deductions can resolve the Dunning; cancellation restores the unpaid fee and unresolved status |
| ERP16 manual resolution | Respects an existing manual resolution while no principal is owed, and can reopen when principal becomes outstanding again |

The native unpaid-fee helpers perform the saved base-to-Dunning currency
conversion using the saved conversion rate and native field precision. These
are fee semantics, not an implementation of arbitrary invoice/AR-currency
conversion for a new Dunning. The existing differing-unit review remains.
Return/no-change/noninvoice short circuits and cancelled/unrelated link scope
also remain native.

## Executed evidence and declared boundaries

`receivable_dunning_status_oracle.json` pins full native Dunning code/metadata
files and unchanged function/method excerpts at the existing ERP15/16 commits.
It separately pins the Frappe15 Document file and actual before-save dispatcher.
The ERP16 metadata comes from its fixed public GitHub commit, not a working
site or a mutable branch. The native status/link queries, unpaid-fee SQL,
currency arithmetic and callback bodies execute on fixture-owned MariaDB.

Saved-state controls close/reopen/close one/two-term SAR/USD Dunning references
without changing saved historical amounts or GL/PLE. Their balance transitions
are explicitly declared later stored observations; those controls do not post
payments or prove payment-schedule maintenance.

The joined SAR controls instead build an actual pinned native receipt, store
its GL through the explicit insertion seam, then execute real native PLE
mapping/on_update/outstanding and the real Dunning callback. They close the
original advance reference while its original GL/tax and historical Dunning
money/children remain unchanged. A late status/notification failure propagates;
the caller's actual SQL savepoint rollback restores receipt GL, PLE, invoice
headers and Dunning state together. No adapter takes transaction ownership.
The synthetic ORM save/db_set, metadata, permission/policy and notification
services remain explicit seams. Only v15 uses the available Frappe15 dispatch;
there is no installed Frappe16 lifecycle claim.

The complete affected run passes151 private cases in96.59s:20 new status/
receipt/rollback controls,58 existing Dunning validation cases and73 current
advance-outstanding cases. After adding the actual Payment Entry amount-helper
comparison below, the final focused suite passes24 cases in19.38s;20 overlap that broad
run. Local Dunning/offline selection passes90 cases in0.92s. Registration is312
local/163 private/1 UI; fixed81 and the unchanged UI VM were not rerun. Earlier
focused runs overlap and must not be added. The mandatory offline guard denies
site initialization and external network; SQL exists only on a fixture-owned
TCP-disabled server/private Unix socket. No working source/site/schema/config,
Bench/service, installed/dummy Company, authority request or deployment occurs.
All five immutable financial witnesses and readonly live HEAD/dirty/address/
signature witnesses match. Changed Python/JSON artifacts parse; diff check passes.

## Remaining Workstream3 scope

The constructor-stage comparison exposes a separate native15 discrepancy.
After the original claim's principal has fallen to10, its Payment Entry amount
helper still returns the historical Dunning `grand_total` (115 in the fee-free
control); native16 returns10 through its current unpaid-row helper. The SAR and
USD controls run the unchanged native helper bodies against the same saved
state, without rewriting the Dunning. This is not a claim that an oversized
payment would pass later native submit validation. A complete current-claim
Payment Entry constructor, fee/base-unit ownership and historical paid-fee
attribution are required before the Dunning payment workflow is complete. A
correct status callback must not be presented as closure of that constructor.

These controls narrow the ordinary linked-Dunning state requirement. They do
not implement mixed invoice/AR units, fix stale multi-term allocations, qualify
foreign receipt/FX-cent cancellation, reconstruct legacy history or prove
installed permissions/custom hook coexistence. Full financial/VAT/advance and
older-artifact obligations in WORKSTREAM_3 remain active. This package does not
transition to Workstream4 or approve adoption.
