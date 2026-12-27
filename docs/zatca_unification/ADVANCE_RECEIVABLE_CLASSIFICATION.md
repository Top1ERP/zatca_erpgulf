# Advance receivable classification and visibility

Follow-up: the public detail report now implements a separate read-only observer,
coherent snapshot and native framework integration documented in
[ADVANCE_RECEIVABLE_SNAPSHOT.md](ADVANCE_RECEIVABLE_SNAPSHOT.md). The summary adopts
that reader with per-currency aggregation and comparison units in
[ADVANCE_RECEIVABLE_SUMMARY.md](ADVANCE_RECEIVABLE_SUMMARY.md). The diagnosis and
test-local controls below describe this earlier package. Public positive
payment/reconciliation selectors now adopt a separate bounded recorded provider
in [ADVANCE_RECEIVABLE_SELECTION.md](ADVANCE_RECEIVABLE_SELECTION.md); the staged
private-CTE rewrite is not adopted. Other listed consumer/lifecycle/financial
requirements are not closed by these follow-ups.

Workstream 3 remains active. This package adds independent native-consumer
evidence and explicitly test-local correction proposals. It does **not** remove
the application exclusions, replace a public report/selector, change posted
money or finish the reporting requirement. Public acquisition/integration below
is still required before adopting these proposals.

## Native execution and evidence

Whole ERPNext 15/16 ReceivablePayableReport and AccountsReceivableSummary classes,
the actual positive outstanding selector and PaymentEntry caller are pinned by
file/body hashes in `advance_native_receivable_sources.json`. Native query,
classification, ageing, chart and summary monetary bodies execute over actual
owned PLE produced by the current application/native posting path. The original
application report implementation is frozen at789e350 with SHA-256
`c7a57266ecdad0895694c19992f8bf2cebd4580bb782467baa1d9690848e281e`.

SQL uses Frappe's real MariaDB query builder. The owned display execution adapter
converts NEWDECIMAL to float as the existing Frappe15 driver does; it neither
rounds stored money nor changes the independent Decimal SQL oracle. No XML or
ZATCA monetary serialization policy changes. Original/parent GL dates lost by
the earlier minimal persistence fixture are now supplied as the actual native
posting metadata before those dated report queries.

Source/master/CRM/metadata/defaults/Unicode and permission-service outputs are
explicit seams. Payment terms, negative-reference selection and future/revaluation
services are empty in the exercised caller path. No installed ERP15/16,
end-to-end native authorization, SDK/scanner or authority acceptance is claimed.

## Reproduced defects: matching outstanding is insufficient

Use a230 SAR original advance, a230 SAR final invoice and a115 fiscal
allocation. Let the original have50 collected. Actual outstanding is115 on
the original and180 on the final: the customer owes295.

| Consumer | Observed result | Required correction |
| --- | --- | --- |
| Existing app detail/summary exclusion | Removes original115; summary shows180 | Preserve actual outstanding originals; the advance marker alone cannot erase a ledger debt |
| Native detail before removing app exclusion | Original invoiced280, paid50, credit115, outstanding115 | A50 source transfer reverses settlement; it is not another sale. Original should be invoiced230, paid0, credit115, outstanding115 |
| Native full summary | Invoiced510, paid100, credit115, outstanding295 | Invoiced460, paid50, credit115, outstanding295. The original/native net balance already matches; the classified columns do not |
| Native positive selector and actual PE caller | Final invoice_amount115, payment_amount-65, outstanding180 | Keep original-reference PLE in outstanding, but exclude proved other-original legs from the voucher-amount CTE only |

The selector retains its native **net own-voucher** convention, including own
POS settlement. The test-local proposal yields final invoice_amount180,
payment_amount0 and outstanding180; it does not pretend that180 is the fiscal
gross230 or that every native payment_amount is bank cash.

When source and final AR accounts use different currencies, the native voucher
amount can also mix those account quantities or select the wrong account in
its aggregate. Both pins reproduce this. The additional staged selector case
retains final AR2/SAR invoice/outstanding562.22 and paid0 after excluding only
proved other-original entries; no source USD quantity becomes a SAR amount.

Both pins also reproduce a mixed-unit summary: an actual115 USD original balance
and359.19 SAR final balance become474.19 labelled in one of those currencies.
That total is invalid. The test-local proposal retains separate USD and SAR
summary rows without converting or adding the two units. Company-currency
reporting remains a separate native mode.

Cases cover uncollected/partially/fully collected originals, both native pins,
three invoice/party currency combinations, same/distinct final AR accounts,
company/party reporting units, detail/summary and positive PE callers. Company,
party, account, finance-book, cost-center, historical-date, match-condition and
native16 dynamic Customer permission predicates execute on actual owned SQL.
Native16's direct positive-caller Customer denial precedes any receivable query.
The permission resolution itself remains a declared service seam.

## Explicitly staged correction, not a public reader

The proposal first runs the current complete posted fiscal/funding guard on its
test posting frame, then matches actual native PLE to actual AR GL, including
account/currency/reference/shared dimensions/date. Only after that proof do its
known fiscal and settlement markers supply roles. Wrong GL/PLE money, currency,
deleted allocation or an unbound marker fails before classification; no repair
or stored-money mutation follows. Markers alone are not authorization tokens.

The native report then classifies proved signed fiscal movements as credits,
and proved signed transfer movements as settlements. It retains native query,
unit selection, rounding, ageing, chart and summary bodies. The summary native
body is rebound to the explicitly staged detail provider without replacing its
code. The original native comparison classes stay independent and unchanged.
GL/PLE snapshots are byte/value-identical before and after the proposal.

The staged selector adds a bound exclusion only to the native `vouchers` CTE;
its `outstanding` CTE and reference amounts remain untouched. This uses a
test-local copied query; it is not an approved production query-rewrite API.
The staged currency proposal runs native summaries per unit. That proves
the grouping arithmetic, not an acceptable production acquisition/query cost.

## Required public implementation and qualification

1. Extract one shared pure role observer binding actual parent/source/target,
   saved allocation, physical GL pairs and complete active PLE. Preserve both
   directions, actual return targets, all dimensions and each recorded unit.
   Classification proves presentation roles, never a new receipt or posting.
2. Implement a batched **read-only, coherent snapshot** owner scoped to the
   native permission-filtered ledger. The locked test posting-frame guard is
   unsuitable for read-only reports and must not be copied as the public reader.
   No commits, locks, rate reconstruction, per-row SQL or source/credential
   mutation may be hidden in that acquisition. Rebind every observed role to
   actual rows; retain exact caller transaction and historical date semantics.
3. Join the shared result before native classification/payment-term allocation,
   then share it with summary and positive/reconciliation consumers. Preserve
   native net-own-voucher metadata and every outstanding reference. Complete
   negative/refund/order/advance-account selector paths rather than substituting
   the empty test services for their real implementations.
4. Route through the native report execution framework, including roles/user
   permissions, custom columns, prepared results and other report types. Retire
   the broad post-filter/double-summary execution only after consumer proof;
   never patch module globals per request or silently discard user options.
   Preserve optional-schema native fallback and old direct-call compatibility.
5. Group party-currency summaries by actual unit; retain native advance-credit,
   future-payment, account and party semantics. Complete payment terms,
   historical/returned/cancelled/reposted/reconciled vouchers, custom dimensions,
   legacy/unmarked attribution, base-only revaluation cents and native hooks.
6. Prove complete rollback/read-only/permission/translation behavior and
   GL/PLE/XML invariance with original/native controls. Unknown attribution
   requires one localized review with an English diagnostic, not invented paid
   amounts or rewritten accepted history. Installed/framework acceptance remains
   separately gated. This package does not retire any other Workstream3 task.

## Verification

The complete new private suite passed173 cases in126.00 seconds, including
native detail/summary/reference/caller controls and explicitly staged proposals.
Two additional mixed-AR selector cases passed in3.93 seconds, qualifying175
distinct new cases across those runs.
The affected broader run had361 passes and four fixture NameErrors because the
ERP16 empty payment-term service has a different name. Both version-specific
empty-service names were then supplied; the complete173-case rerun passed.
Together this qualifies367 distinct private cases:175 new and192 existing
posting/outstanding/account-bridge regressions, with overlap across runs. The
fixture correction changes no native function body or application runtime code.

The manifest/guard suite passed84 cases in1.06 seconds. Registered selection is
301 local /153 private /fixed81; fixed81 was not rerun. Original financial
baseline manifest, historical/current240 review, frozen FX and principal hashes
match their preceding values. Mandatory guards deny external network and site
initialization; all SQL belongs to a newly fixture-owned TCP-disabled server
with an owned Unix socket. No live source/site/database/schema/worker or
authority operation occurs. Installed/framework/adoption acceptance stays gated.
