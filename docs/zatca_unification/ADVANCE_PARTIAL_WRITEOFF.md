# Partial write-off from current recorded carrying values

Follow-up: [ADVANCE_WRITEOFF_HISTORY.md](ADVANCE_WRITEOFF_HISTORY.md) adds actual
stored-GL cancellation and nondeleting native repost/preview. Deletion-mode
capture and the complete historical/settings/worker lifecycle remain open.

Workstream3 remains active. This package extends the same full-write-off planner
and native Journal Entry balance action to partial quantities. No second posting
engine, stored allocation field, market rate, invoice or authority path is added.
It does not close cancellation/repost/history, external write-off funding
attribution, Dunning conversion or the other financial release requirements.

## Native displayed partial amount and exact last share

`receivable_writeoff_currency.plan` accepts optional requested quantities for the
selected invoice names. Each quantity must be positive, representable under the
native field precision and no greater than current recorded account debt. Base
and account units remain separate. The whole recorded vector must remain
representable by its current carrying rate before a partial share is possible.

For a partial quantity, the base share follows the native displayed calculation:
requested account quantity multiplied by the representable current carrying
rate, rounded through the native amount field. The closing rate for this partial
journal must reproduce that saved base/share exactly. The last share consumes
the actual remaining base without reapplying an invoice or market rate.

| Recorded starting vector | Requested account quantities | Recorded base shares |
| --- | --- | --- |
|115 USD /359.19 SAR |57.50,57.50 USD |179.59,179.60 SAR |
|115 USD /359.19 SAR |38.33,38.33,38.34 USD |119.72,119.72,119.75 SAR |
|115 SAR /115 SAR |57.50,57.50 SAR |57.50,57.50 SAR |

The first foreign half179.59 follows the current9-place carrying rate shown by
the native form. It is not a new tax or exact-fraction allocation policy, and is
not obtained by changing original invoice rate3.123456. A historical posted
first share179.60 is retained: its remaining ledger base179.59 supplies the last
share. New journals use current actual remaining vectors; old postings/XML are
never rewritten to fit this distribution. This deliberate journal-field behavior
still needs financial adoption review.

A partial share that rounds to zero or consumes all base while foreign quantity
remains requires review. It cannot create an ordinary journal's unrepresentable
zero-base remainder. Base-only and other precision/residual modes remain open
requirements. The per-invoice candidate ceiling still applies to the whole
current debt in Company currency; it is not reinterpreted as a partial cap.

## Explicit balance action, preserved counter-account and metadata

The existing `get_balance(difference_account=None)` RPC/name is retained on the
Journal Entry override. Only qualified draft Write Off Entry/Accounts Receivable
documents with complete optional schema use the recorded planner. Ordinary,
payable, system-FX and old-schema paths keep the native method/result/arguments.

The action binds the requested invoice quantities, actual saved/current debt and
the single Company-currency counterleg. It preserves the user's selected account
and existing dimensions. If that leg is absent, it creates exactly one after all
checks, using the native Company default cost center and optional native account
argument. A blank account remains for the user to select. A supplied/selected
account needs read permission and actual matching Company/currency. Wrong owner,
foreign counter, multiple counterlegs, submitted state, amount or identity fails
before changing draft accounts. No bank/expense account is invented.

Success updates only the in-memory draft financial fields, then runs native
totals/balance validation. Save/rate/GL handoffs independently recheck the selected
partial allocation and counter amounts. Native GL/currency and PLE creation/update
bodies still own the financial projection/persistence controls. There is no
automatic balancing on form open, field change or capability lookup.

## Existing UI action and language

Both native parent definitions label `get_balance` as **Make Difference Entry**
and show it only when `difference` is truthy. A balanced browser preview can still
need a carrying-cent refresh. The Journal Entry form script extends only that
native visibility condition for supported draft receivable write-offs. It leaves
custom visibility expressions and other document types/modes intact; no second
financial action/button is introduced. An explicit unsupported capability restores
the condition installed by this script to its native value.

Native server onload and successful draft/balance actions expose a transport-only
support hint. New unsaved forms without onload data make one cached, read-only
capability request when entering the relevant native form mode. The standalone
`receivable_writeoff.get_support` endpoint requires Journal Entry read permission
and returns only a schema boolean. It sends no document/amount arguments, reads
no invoice records and does not balance/save. It deliberately avoids `frm.call`
document synchronization, which could overwrite edits made while waiting for a
metadata reply. Permission and financial enforcement remain server-side.

Counterleg mismatches display one actionable message referring to the native
balance action. One Arabic catalog entry translates it for Arabic users; the
native button label also has the matching Arabic translation. The canonical
diagnostic remains English. No global method patch or new persistent
custom field is used.

## Qualification and retained gates

Owned SQL controls cover both source pins, SAR/SAR, USD/USD and USD/SAR units,
same/distinct final AR accounts and two/three successive partial writes. Actual
native GL/currency and PLE creation/update bodies close the original reference
in both units and stored outstanding; original/final tax and other original GL
stay unchanged. The final's separate balance also stays unchanged. Source data,
master/ORM insertion and status/notifications remain declared fixture boundaries.
This is not installed ERP submit/cancel or complete custom-hook acceptance.

Pinned complete native15/16 JavaScript amount-conversion and balance-action
functions execute in the frontend VM, with declared number parsing/precision and
RPC/refresh services. Python controls execute actual native monetary rounding.
The added form script checks visibility/idempotence, custom conditions, unsupported
schema, pending/invalid capability replies and edits made while waiting. No
browser, site or application connection is opened by those VM contracts.

`tools/run_unification_rehearsal.py --ui` selects the explicit reviewed UI registry
only; it cannot combine SQL or another named profile and clears inherited Node
preload/path options. Existing Python profiles retain their guarded selection.
The new UI registry does not qualify every older standalone JavaScript suite;
their full inventory remains part of later release cleanup.

Cancellation/repost/history must use the recorded original journal, not a new
allocation from a changed outstanding balance. That lifecycle remains unfinished
engineering and a release blocker, alongside later advance funding attribution,
Dunning historical conversion, zero-base residuals, installed precision/custom
settings, permission/hook coexistence and the remaining Workstream3 obligations.
No Workstream4 transition or installed/SDK/scanner/adoption/authority acceptance
is inferred from these local controls.

## Verification — 2026-12-28

The broad private run passed **491 cases in370.34 seconds**:130 write-off,58
Dunning,138 payment/reconciliation selector and165 native receipt/system-FX
controls. The subsequent complete130-case write-off rerun passed in106.83 seconds
after transport-hint completion; six counter-metadata cases then passed after
restoring the native default cost center for newly created legs. These follow-up
runs overlap the491 cases and add no new case count. The final affected local
run passed **280 cases in39.10 seconds**;15 endpoint/translation contracts passed
again after the native button-label translation. The reviewed UI profile passed
**44 VM contracts**, including both pinned native client bodies and edits made
while waiting for capability metadata. Registry307 local /158 private /1 UI;
fixed81 was not rerun.

Twenty-four physical partial controls qualify two/three writes over both pins,
three currency combinations and same/distinct final AR accounts. Source GL/PLE
base/account debt and stored outstanding reach zero; original GL and the final's
separate balance remain unchanged. Other controls cover creation/reuse of one
counterleg, native ordinary balancing, wrong Company/currency, Account read denial
and submitted state without partial draft mutation. Native rounding/output is
not replaced by a synthetic balancing amount.

The initial focused run had22 passes and24 failures in the final test comparison
because a literal SQL percent sign was not escaped for the driver. That control
query is corrected without changing runtime money. Later direct endpoint tests
needed Frappe's explicit in-test request flag for the actual whitelist wrapper;
the corrected final280-case run retains that wrapper and tests denial before
schema lookup. Neither fixture correction is counted as a pass before its rerun.

All five immutable financial/review/FX/principal witnesses and native source/
metadata/UI pins match. Changed Python/JSON artifacts parse and diff checks pass.
The readonly live witness retains HEAD56e27b9, address hashd4360df7, signature
hashcf0729ae and the same earlier tooltip/sign_invoice dirty paths. No live
source/site/schema/DB, Bench/worker, installed Company rehearsal, SDK/scanner,
adoption or authority API operation occurred. Private SQL uses fixture-owned
TCP-disabled MariaDB with registered private Unix sockets and mandatory guards
denying site initialization/external network. Frontend contracts use a local
Node VM with fake services, not a browser or an OS network-sandbox claim.
