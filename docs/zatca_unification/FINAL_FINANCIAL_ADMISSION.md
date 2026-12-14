# Generated financial admission — 2026-12-13

Followup: [NATIVE_FINANCIAL_CALCULATION.md](NATIVE_FINANCIAL_CALCULATION.md) qualifies
real native tax recomputation and distinguishes strict local holds from an
authority verdict. Its primary-source nominal finding supersedes the proposed
allowance-only repair below; legacy nominal arithmetic is not policy approval.
The later [nominal saved-source change](NOMINAL_SOURCE_VALUATION.md) replaces that
old nominal model in current generation; the amounts/counts below are historical.

Workstream3 development only; the workstream/release is not complete. New
canonical generation now checks the actual financial XML against its bound
source before signing/formatting can proceed, and native handoff independently
checks the exact final signed bytes before committing an original/head. The
validator never repairs XML or recorded ERP amounts. Invalid/ambiguous inputs
receive one translated review with canonical English diagnostics. No working
site, invoice, schema, setting, worker or authority endpoint changed.

## Runtime adoption and scope

| Consumer | Admission boundary |
| --- | --- |
| Default Sales/POS generators, secondary/manual/scheduled generators, Debug and saved-invoice Compliance | Both canonical `xml_structuring` adapters call the scoped gate before returning XML. The current prepared source, Company currency and observed templates belong to that same issuance execution |
| Native generation, including replaced formatter/signing integrations | `NativePreparation.handoff` independently requires financial admission of the captured final XML, after identity/certificate binding and before request/original/head staging |
| Standalone generic XML formatting outside an issuance scope | Retains its formatting-only contract; it grants no issuance or transport right |
| Automatic Company onboarding samples | Retain their separate fixed sample/signing path, with no Customer/invoice creation or Production allocation; actual intercepted single/all/automatic Compliance regressions remain exercised |
| Already retained originals, cached acceptance and explicit historical/unknown recovery | Existing immutable custody/retry/publication rules remain. This increment does not retroactively grant a financial proof to older custody, rerender accepted history against current templates, or certify every existing-file/legacy transport path |

`financial_xml_validation.py` is a framework-free reader. The small
`financial_xml_gate.py` binds it to the authorized current execution, repeats
source/dependency consistency checks and reuses DeclaredVatError presentation.
It introduces no public RPC, field, bypass flag, schema, transaction, ICV seed,
credential or transport operation. No shared cross-request/site financial cache
is created. The canonical function identity retained for integration tests is
code only; it is not an invoice, source or authorization token.

## Compared values and deliberate policies

- Require document currency and the SAR accounting stream to agree with the
  already bound Company/source. Invoice category/reason precedence and the POS Profile tax-template fallback
  remain independent and source-owned. No exchange rate or accounting VAT is inferred
  from a newly converted account-row sum. The current supported accounting
  context is Company SAR; a conflicting override remains review.
- Bind normal XML lines to saved physical item indices, final native net amounts,
  quantities, units and declared category/rate. Check unit price/base quantity,
  line adjustments, line VAT and line gross, separately from final group rounding.
  A correct header cannot hide a changed price, quantity, unit or line base.
- Partition source/document groups by category/rate/reason, including document
  allowances/charges; require group bases, final half-up VAT and summed document
  VAT to agree. No sum of rounded line VAT replaces group VAT.
- Reuse existing strict item/account indexing, VAT selection and per-account
  reconciliation. Do not add two rates to guess a VAT role or infer a role from
  Account type. Several accounts are supported through their unambiguous item
  declarations and native zero observations for companions. Other charge/role
  scopes remain review until their fiscal representation is implemented.
- Preserve the canonical v16 empty-detail/default branch for exactly one account
  without item overrides. A local read view supplies that explicit branch to the
  existing index; it changes no source. Partial/dangling tables and stale maps
  cannot use it. The account reconciler can consume this already prepared index;
  existing callers retain their default acquisition behavior.
- Compare document net/VAT/gross and recorded SAR VAT to the native source, plus
  existing rounded-total controls and payable/prepaid equations. Native Boolean
  checkbox/controller results have explicit flag semantics; monetary NULL/Boolean/
  nonfinite inputs are not coerced into zero. Exact Decimal inputs never pass
  through a new float conversion.
- Keep the existing nominal free-supply model explicit: saved line extension,
  zero tax-exclusive base, VAT-only gross and an actual offset allowance. The
  nominal source flag is not an exception to group/allowance/source reconciliation.
- Separate actual386 zero-money reference lines from normal sales items. Require
  zero quantity/net/price/VAT/gross, distinct source references, matching taxable/
  VAT/total allocations, correct sale/return signs and consistent prepaid/payable.
  Matching allocated grand totals cannot hide a changed net/VAT split. This does
  not replace existing original-advance access/eligibility checks or prove GL.

All comparisons operate at the current fiscal currency/price boundaries without
changing saved values. The XML parser is the existing bounded no-DTD/no-external-
resource reader; the parsed tree is never serialized back into a request. This
is not a full Schematron, signature/CA validation, SDK or authority verdict.

## Concrete behavior changes, preserving the old oracle

The earlier direct/worker matrix admitted eight non-control Sales inputs. It
now holds them before an original/ICV/request exists, alongside the existing POS
holds. Controls still generate once. For the source net200/VAT40/gross240 case,
the old generated VAT30/gross230 is **blocked**, not silently rewritten to40/240.
The matched20% two-component case also needs a declared role rather than being
accepted merely because its header matches. The optional ERP source-template
check and its Company setting retain their existing behavior; final generated
admission is an independent responsibility.

The original raw financial240 comparison and tracked CSV remain exactly91
identical/117 review/32 blocked. A **separate** admission report over those current
fragments records120 SOURCE_MATCHED,88 FINAL_GATE_HELD and32 BUILDER_HELD. Of the
88 new gate holds,64 concern ambiguous roles/S0; the additional24 are nominal
distributed-discount inputs whose existing builder omits the document allowance
while reporting it in monetary totals. Four of those also retain the observed
USD/SAR VAT rounding disagreement. These are explicit remaining fiscal defects,
not approved output changes or failures to be hidden with tolerance. No financial
builder, golden, amount or allowance has been rewritten in this increment.

The pure suite covers the complete240 inputs and1,280 further actual Sales/POS
multi-account combinations across v15/v16 row shapes, SAR/USD, discounts,
inclusion, returns, quantities1/3, duplicate item codes and enabled/disabled
line-discount display. Actual386 appender
tests cover two advances/returns plus changed splits, reference identity,
duplicates, nonzero reference fields and reversed signs. These are synthetic
controller/framework inputs, not installed ERP/GL/outstanding acceptance.

## Qualification integrity and remaining work

Existing issuer/crypto boundary fixtures contain no complete financial invoice
and deliberately use prepared onboarding XML. They now mock the financial
admission seam, just as their metadata/crypto boundaries were already explicit.
Their counts cannot be promoted to financial-source evidence. The actual
canonical-runtime fixture explicitly restores the real financial gate; the new
pure suite does not use that boundary. Actual generation, worker, Debug,
Compliance and activation/renewal qualifications therefore execute the real gate.

The first full epoch qualification exposed24 v16 fixture failures: cloning new
physical item/tax child names retained the old item_row/tax_row references.
The clone helper now remaps both known references to the new child rows and
leaves unknown references invalid. No production dereference guard was relaxed.
An earlier one-account empty-table failure led to the explicit default read view,
not a blanket exemption for incomplete native details. The first advance fixture
also generated duplicate line IDs by appending to an empty root; it now uses the
real existing-line context before invoking the actual appender.

Final seven-suite local selection:3,602 passed in25.82s, including1,572 new
financial cases. Fixed81 profile:20,760 passed in120.64s after the POS fallback
and semantic empty-map handling, before the final advance-reference VAT formula
check. That last runtime check is covered by the final local selection and
affected private followup. Actual four-suite canonical/private selection:780
passed in283.37s before those final branch additions; final affected128-case
private followup passed in6.17s. These overlap. The followup proves actual profile
fallback in both currencies/v15-v16 shapes and the final admission implementation.
Logs and precise execution/overlap limits are in STATUS.md. No installed
ERP/site, SDK/scanner or authority API is used. Workstream3 remains active:
repair the nominal allowance/SAR discrepancies, complete native calculation/
GL/VAT/advance/outstanding reconciliation, and resolve older prepared/retry/
existing-file/historical admission without applying current master changes to
already accepted immutable originals. Qualify those runtime obligations before
declaring the whole financial workstream closed. Installed15/16, SDK and the
fictional-company/adoption rehearsals remain later separately gated acceptance.
