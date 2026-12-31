# Declared native VAT, charge and allowance streams — DEV foundation

This records the original30c4248 foundation. The later qualified Phase2
integration, declaration requirements and remaining mode boundaries are in
[DECLARED_DOCUMENT_ADJUSTMENTS.md](DECLARED_DOCUMENT_ADJUSTMENTS.md). That
integration supersedes the blanket mixed-component hold only for its complete
classified/reconciled scope; incomplete declarations still hold.

Workstream3 remains active. This increment separates saved native component
amounts for Phase1 QR and prevents incomplete Phase2 representation from passing
final financial admission. It does not install a field, infer account roles,
render Phase2 document adjustments or authorize deployment/adoption.

## Native source findings

ERPNext15 `572d8530b6258231e31f294474cc1818f693d10b` and16
`ade850bbd6a7412e9994a9637d2c5c713771632a` retain the existing complete
tax-controller and accounting source pins. New independent full-file/body pins
in `native_tax_component_oracle.json` cover both native structural validators.
They execute before the actual complete tax recomputation in this probe.

Native Sales `total_taxes_and_charges` is a combined monetary stream. A raw
net200, Actual charge20 and subsequent15% VAT produce VAT33, mixed header53
and grand253. A native negative Actual20 allowance instead produces VAT27,
mixed header7 and grand207. A Purchase-style `Deduct` flag on a positive Sales
row does not itself subtract money. The saved cumulative tax-row totals prove
the actual effect. The original incorrectly additive allowance simulation was
rejected and replaced with raw negative native inputs, not repaired outputs.

The structural validator rejects an Actual row included in the item price.
Those combinations are rejection controls; valid inclusive positive controls
use an On Net Total component. Positive and negative Actual/On Net Total/On
Item Quantity controls also execute native Sales AR, item income, component tax
GL, precision/balance logic, transaction units and PLE mapping. This is native
monetary evidence, not complete installed POS/Sales posting or VAT reporting.

## Source contract and deliberate amount difference

The pure `ksa_compliance.tax_components` observer reads the future/explicit raw
`custom_zatca_component_role` declaration: `VAT`, `Charge` or `Allowance`.
Once any row declares one, every tax row must declare one. Each physical row
needs its own identity and account, exact saved cent amounts, an allowed native
category, a matching cumulative monetary effect, and a matching combined header.
At least one VAT row is required, including an explicit zero VAT row. Distinct
physical rows may share an account; this does not prove GL role attribution.

Amounts are immutable observations. Return signs normalize once; allowances
subtract by their proved effect. Partial/unknown declarations, duplicate row
identities and source disagreements hold with static English codes. Base VAT is
read only when requested and sums only declared VAT-row base amounts. No FX
conversion, metadata/master read, tax recomputation, invoice mutation or source
provenance claim is introduced. This frame does not attest the complete gross
equation, VAT categories/rates or regulatory acceptance.

With complete declarations the ordinary Sales/POS and initial-advance Phase1
adapters use this VAT stream. The charge example's QR Tag4 stays253.00; Tag5
becomes33.00 instead of mixed53.00. The allowance example is207.00/27.00 instead
of207.00/7.00. The same document-currency pair applies to foreign invoices and
returns. A zero-VAT allowance can have a negative combined header without
inventing a negative VAT amount. No saved tax, grand total, account or ledger
entry changes. This deliberate output difference requires financial adoption
review; none is approved here.

All-absent declarations retain the existing scalar Phase1 policy without
reading child amounts/identity/base values. Already-owned stored QR references
retain their prior preservation policy, including when current declarations
would fail a fresh generation. No historical artifact is regenerated.

Execution-local fallback observations bind component role and physical row
identity, so a changed declaration during preparation blocks authorization
selection. Complete native document observations already bind all child fields.
The durable financial-v1 observation schema is not changed by this increment;
its earlier partial-observation/provenance limits remain explicit.

## Phase2 boundary and standard

The [official XML standard, sections8.3–8.5, page15](https://zatca.gov.sa/ar/E-Invoicing/SystemsDevelopers/Documents/20230519_ZATCA_Electronic_Invoice_XML_Implementation_Standard_%20vTrack.pdf#page=15)
was read as a public static document on2026-12-31. Document adjustments require
their own VAT category/rate and participate in the corresponding breakdown.
A monetary role declaration alone cannot supply that classification. A final
Phase2 gate therefore holds mixed explicit components and invalid declarations
before original/head/transport admission. An all-VAT declaration still needs
all existing independent line/group/native monetary proofs. The rejection is
one translated aggregate display message with English logged diagnostics.

No Custom Field migration, form controls, Company defaults or user site flags
are installed. Full component classification, native line/group ownership,
Phase2 allowance/charge XML, totals/lines/preflight/Debug/Compliance and advance/
accounting/report composition remain mandatory engineering before exposing the
declarations as a complete feature. Do not silently relabel a charge as VAT,
capitalize it into line net or relax a VAT difference to pass an equation.

## Verification

Final case counts and local log paths are recorded in STATUS.md. Tests use the
mandatory offline guard: network/site initialization denied, any private SQL
is fixture-owned Unix only. Native amounts are not edited after calculation.
Phase1 adapter evidence checks decoded TLV, not actual optical scanning. Real
application admission checks intercept HTTP and never call an authority API.
Tests are overlapping evidence selections, not distinct customer scenarios.

The complete3072-member numeric producer remains monetary-input-identical.
Only its optional structural-validator dependency injection changes; the fresh
producer hash is updated in the separate payable-review metadata after the full
producer passes. Historical12-outcome CSV/metadata and original240/nominal
reviews stay byte-exact and every adoption approval stays false.

Installed15/16 lifecycle, SDK/scanner and fictional Company restore/adoption are
later separately gated acceptance. No live code/site/schema/configuration/
services or authority API is changed or invoked. No Workstream4 transition.
