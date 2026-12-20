# Recorded source/final receivable account bridge — 2026-12-20

Workstream3 remains active. This package implements the source-to-final account
dependency identified in ADVANCE_CURRENT_OUTSTANDING; it is not release/adoption
approval. No live source/site, Company, schema, worker, installed rehearsal or
authority call changes. Qualifications remain offline and fixture-owned.

## Real accounts and recorded currencies

The fiscal receivable release remains against the original advance and its
original account. Settlement funding budgets also remain in that source account.
Only the separate settlement pair maps its destination to the final's actual AR.

For115USD recorded as359.20SAR, the original USD receivable leg has account115,
base359.20 and transaction115. The final SAR receivable leg has account359.20,
base359.20 and transaction115. The pair balances in base and transaction currency;
its different account-currency numbers must not be added as one unit. No rate
is fetched/recomputed and no source bank, expense, income or VAT amount changes.

`bridge_receivable` is the shared pure currency-identity projection. It also
serves own-voucher cash observation and normalizes verified target vectors back
to the source account for resource budget comparison. It requires the source's
account amount to agree with its recorded currency, supports company/invoice
currencies only and preserves every dimension key. It neither proves access nor
authorizes a payment/posting. Third-currency accounts remain explicit review.

The immutable request-local SettlementTarget records actual name/account/currency.
The existing current allocation-header query now also reads each submitted
parent's customer, invoice currency and debit account. Historical targets use
their own headers, not the current final's account. Current request/header drift
holds. Both actual pair legs must match their respective account/currency,
references, party/company and negated base/transaction/dimension vectors before
the independent source funding budget is checked. The posted guard rechecks the
target descriptor as well as fiscal vectors, collection observations and funding.

This permits history containing finals in different AR accounts/currencies and
several source AR accounts feeding one final without merging their budgets.
Unrecognized extra source legs still fail fiscal/orphan validation; account
projection does not relax the source collection or fiscal caps. The current
stored-outstanding finalizer checks the actual destination descriptor and its
matching GL/PLE instead of rejecting every different-account transfer.

Final credits follow their actual native target. A self-outstanding credit may
use its own new AR account. A credit targeting its original final must keep that
final's native AR account: moving only a settlement pair cannot repair an
unrelated change in its native principal/refund account. This last conflicting
mode is explicitly held before extending/posting the custom map.

## Intended base-cent allocation correction

New cross-account return qualification exposed a pre-existing independent
rounding defect. An allocation funded by112.50 cash recorded as351.39SAR and
2.50 write-off recorded as7.81SAR reverses57.50 on a half return. Previously,
rounding each base share separately produced175.70+3.91=179.61SAR, while their
exact combined half is179.60. It moved an extra cent between original/final
accounts; e.g. a source SAR credit could change from-0.01 to-0.02 and a self credit
could incorrectly acquire0.01 despite the combined share.

The shared settlement planner now selects transaction shares first, then rounds
their exact recorded base fractions together by largest remainder. The new
`round_cent_shares` uses rational cent shares; it never rescales whole recorded
amounts or uses a current FX rate. Cash precedes write-off in an exact tie, then
the existing component key order determines dimension ties.

For the example, the new first half is175.70 cash and3.90 write-off; the last half
is175.69 and3.91. Both totals are179.60, each resource closes its original base
exactly and transaction shares remain56.25/1.25. Cash-only and multi-resource
APIs share this rule, including multiple dimension keys. This is an intentional
**base/account-cent distribution change** for new settlements, requiring adoption
review; it changes no original source payment/write-off or fiscal/VAT amount.

Recorded history is reused. An old accepted first half175.70+3.91 is preserved;
its new exact last half totals179.59 and closes both resources. The exact prior
933b943 single-resource and multi-resource function closures are retained in
`tests/fixtures/advance_settlement_base_933b943.py`, SHA256
`d18891ef53ab6896a711622f05bf1680dfece5fbc2cacc5c0f698fc4c8edf580`.
The counterexample test proves the old179.61 and new179.60 without rewriting
the original financial/FX/principal fixtures or either240-case review.

## Qualification and remaining scope

Native15/16 monetary, PLE creation/update and the full outstanding CTE execute on
owned DECIMAL tables. Source/master ORM, some account validations,
status/dunning/notifications and exchange-journal services remain explicit seams.
This is not installed ERP15/16, full reconciliation or official tax acceptance.
The mandatory offline guard denies network/site initialization; only a new
Unix-socket-only, TCP-disabled MariaDB is used. DDL precedes all fixture vouchers.

The new matrix covers SAR and USD invoices, all four USD-invoice source/target
company/invoice account-currency combinations, separate AR names, partial/full
cash, distinct write-off, paid/unpaid finals and both return targets. Actual
stored balances agree with the native CTE. Exact replay, changed historical
targets, several source accounts and mixed-destination histories are exercised.
Corrupt target account/currency/amount/dimensions/reference/header metadata hold.

The existing fully paid foreign-final/local-AR cent remains open: principal
718.39 less funding359.20 less actual final cash359.20 still produces-0.01SAR.
The bridge retains that actual result and existing source overpayment cents;
the corrected mixed-resource cent does not constitute a native FX disposition.
Original-allocated external/separate-account receipt/reconciliation readers,
complete cancellation/repost recovery, nonzero change/loyalty/charge workflows,
direct-original self-credit handling, cumulative fiscal group/legacy/custom
adapters, full report semantics and other WORKSTREAM_3 requirements remain.
Installed, SDK/scanner, fictional-company and adoption acceptance stay separately
gated. No next-workstream transition is claimed.

## Evidence

The focused bridge kernel passed106 cases before the cent extension. The coupled
kernel/funding suites passed148 cases, including exact prior-function, rational
half-up boundary, whole-share cap and cash-only/multi-dimension consistency
proofs. The corrected native account/currency/return matrix passed84 cases, then
16 initial target/history/multiple-source cases passed. These counts overlap.
Final broad verification is recorded after the complete source change below.

| Check | Result | Exact log |
| --- | --- | --- |
| Focused kernel/funding after coupling |148 passed /0.56s |`/tmp/zatca-axis3-ar-bridge-coupled-kernel.log` |
| Native account/currency/return matrix after coupling |84 passed /38.68s |`/tmp/zatca-axis3-ar-bridge-native-coupled.log` |
| Initial header/history/multiple-source cases |16 passed /9.67s |`/tmp/zatca-axis3-ar-bridge-history.log` |
| Seven affected local financial/compatibility suites |436 passed /91.05s |`/tmp/zatca-axis3-ar-bridge-local-final.log` |
| Eight affected private native SQL/posting suites |403 passed /189.44s |`/tmp/zatca-axis3-ar-bridge-private-final.log` |

The final403 includes105 new bridge cases and298 existing private cases. The new
cases comprise60 native currency/funding/final-payment combinations,24 partial
return combinations,9 corrupted target/header cases,4 mixed-target history cases,
4 multiple-source cases and4 explicit return-account/self-target cases. The
local436 includes29 new bridge/base-cent cases. All counts overlap across runs.
Manifest:299 local/149 private/the unchanged fixed81 suites. The fixed81 profile
was not rerun here. Original financial/FX/principal and240 review hashes remain
unchanged; no broad release/installed/authority acceptance is inferred.
