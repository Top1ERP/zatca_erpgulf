# Financial admission and native error ownership — 2026-12-13

Historical qualification at c342b33. New generated admission now holds the Sales
cases documented below; current contracts/evidence are in FINAL_FINANCIAL_ADMISSION.md
and STATUS.md. Temporary report paths can be superseded by later executions;
the cited old hash belongs to this producing revision, not the current report.

Workstream3 remains active. This joins the prior unsigned-fragment findings to
actual generators, protected native custody and committed workers. It identifies
a concrete unresolved fiscal gate; it does not claim that messaging fixes the
financial discrepancy. No authority was contacted and no working application,
invoice, setting or accounting value changed.

## Actual runtime evidence

`test_financial_runtime_admission_mariadb.py` executes120 cases over five inputs,
Sales/POS and v15/v16 row shapes, with Company ownership, SAR and no discount.
It uses the canonical ordinary metadata/parties/money/signing/QR path, real native
SQL/attempt/receipt services and the existing fixed worker orchestration. Sources,
masters/framework/File/CA and replies are synthetic; private Unix SQL is fixture
owned and network/site initialization is denied. A simulated accepted receipt is
not a ZATCA fiscal validation or installed ERP accounting result.

| Cases | Actual entry and observed result |
| ---: | --- |
| 20 | Direct ordinary generation:12 reach retained originals plus intercepted accepted receipts;8 POS fiscal holds leave head0, no original and no invocation |
| 40 | Actual tax-table preflight with the Company setting enabled/disabled:12 enabled cases return,8 enabled mixed-zero cases hold,20 disabled cases return |
| 40 | The actual phase-aware tax-metadata sequence used by save/before-submit, including enforced category-source consistency: same12/8/20 results |
| 20 | Committed manual command and fixed worker with its real submitted-invoice processor:12 COMPLETE and8 POS REVIEW, with the same head1/0 and invocation1/0 split |

The five financial inputs are uniform15 control, invoice-template-two-taxes,
item-template-two-taxes, zero-then-fifteen and fifteen-then-zero. Both control
Source types generate normally in both shapes. The8 non-control Sales cases
also reach actual signed originals and intercepted replies:

- Invoice-template-two-taxes/v15 and item-template-two-taxes/v15-v16 emit VAT30
  and gross230 against supplied VAT40/gross240. These are three concrete runtime
  reproductions from the prior12-case broader currency/discount inventory.
- Invoice-template-two-taxes/v16 emits rate20/VAT40/gross240, matching that
  supplied header while still requiring an explicit two-component VAT-role
  decision. Matching amounts alone do not declare a valid fiscal scope.
- Four mixed-zero Sales cases emit S0 lines. The enabled table check and full
  tax-metadata sequence hold those inputs because their invoice-template source
  does not agree with the recorded row amounts. Turning off that existing table
  check permits this sequence to return; direct/worker entries for an already
  submitted invoice do not substitute that earlier submit-time check.

For two-component inputs, the actual template/account rows and recorded ERP
amounts agree with each other, so the existing table check correctly performs its
declared comparison. It is not a final-XML check. Every Account in this probe has
explicit synthetic Tax/Liability metadata; missing-account fallback is not the
reason for the observed result. General charge/deduction roles are not inferred.

ERP submit/accounting itself is not installed/executed here. The tax-metadata
entry is the actual component sequence from the hooks, not a claim that the
entire ERP/customization lifecycle has been qualified. Parent submit/rollback
ownership remains separately source-qualified by workstream2.

## Fixed: retain the fiscal error and one visible review

`native_provider.reviewed_native_operation` previously caught actual
DeclaredVatError/PosFinancialError as a generic unknown exception. It replaced
the reason with native_provider_operation_review and appended a second generic
diagnostic/throw. The native operation also mutes child popups while it owns the
request, so simply re-raising an already logged child error would lose its
visible message.

The provider now preserves the original typed financial exception/code. At the
muted child boundary it marks that exception's display as deferred; after exact
flag restoration, the outer boundary presents its existing translated template.
An existing English diagnostic is reused. A financial error not previously
logged gets one canonical English diagnostic and one display. An already logged
error outside that deferred scope is propagated without a second popup/log.
The deferred-display marker is consumed before that throw, so another enclosing
review does not append another popup. An enclosing parent's mute setting remains
authoritative. No global language or
message log is modified, and no new translation key or persisted error field is
introduced. The transient exception marker grants no financial or issuance right.

Twenty new local cases cover Sales/POS error families, logged/unlogged and
English/actual Arabic catalog display, plus actual native mute ownership with
absent/false/true parent flags and an additional enclosing review boundary. They require the same exception object, original
code, exact flag restoration, one English diagnostic and at most one visible
popup. A muted child throw and its outer display are distinguished explicitly.
The private fiscal holds now propagate their original PosFinancialError rather
than an unexplained generic native exception. No generation formula changes.

## Execution and next implementation

Final five-suite local selection:1,055 passed in15.85s. Final three-suite
private selection:427 passed in49.29s, including120 new admission cases and307
existing canonical-generator/provider cases. Logs:
`/tmp/zatca-axis3-financial-admission-local-final.log` and
`/tmp/zatca-axis3-financial-admission-private-final.log`.
Fixed81 issuer-binding profile:20,760 passed in138.17s. Log:
`/tmp/zatca-axis3-financial-admission-contract81-final.log`.
The earlier20,760/117.25s run predates final deferred-display consumption and is
not a separate accomplishment. The new120
private cases and20 local cases overlap earlier focused selections and are not
additive with them. Earlier36-pass/24-failure qualification exposed the generic
financial exception replacement and incomplete fixture template-existence reads;
those public exception and fixture boundaries were corrected, without weakening
any fiscal guard. The103/120 focused and initial1,049/427 broad passes precede
final deferred-display consumption/nested-review checks and are not additional
evidence. An invalid test filename was rejected by the offline guard before any
test ran; the actual explicit reviewed selection is the one above.
Manifest290 local/136 private/81 fixed is inventory only, not a full-manifest run.
The original financial240 classification91/117/32 and per-case CSV remain unchanged.
The actual runtime report is
`/tmp/zatca-axis3-financial-runtime-admission.json` (120 cases;
SHA2567d25a9f62e6eebef12bf67d7d8bb189d70235d66d1de60fd91975cb7b5d9a203).
The final corpus still contains the unresolved Sales behavior;
its green characterization is evidence of that gap, not release approval.

Next implement a common final financial admission that joins the already bound
source to the **actual generated financial section**, before committed issuance
or transport. It must compare source/header/line/group/document-currency/SAR
amounts, classify invalid category/rate and ambiguous roles, and use current
canonical net/rounding/advance policies. It must not infer VAT roles by summing
every account, recalculate/repair ERP totals, silently change settings, normalize
the old oracle or mistake the optional source-template check for this admission.
Qualify ordinary Sales/POS, workers, Debug and Compliance together. Nominal,
returns, charges/deductions and advance/final policies remain explicit workstream3
obligations, not exceptions to be hidden to make a smaller gate pass.

Installed15/16/GL, official SDK/scanner, physical fleet/drain and fictional-company
rehearsal/adoption remain later separately gated acceptance. No workstream4
transition, live deployment, worker restart or authority call is authorized here.
