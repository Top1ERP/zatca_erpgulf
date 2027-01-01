# Original advance fiscal components and execution binding — development only

## Why the original header pair differs

An ERP invoice's `net_total` is its final item-net sum. Its
`total_taxes_and_charges` can mix VAT with document charges/allowances. An issued
advance's fiscal group bases and BT-109 instead include those adjustments;
its VAT stream excludes them. The original reference reader previously compared
both directly to the mixed ERP pair and rejected a coherent adjusted original.

A pure `observe_fiscal_component_totals` projection now reuses the complete
declared native row/cumulative/header proof. It derives fiscal net as line net
plus charges minus allowances, and reads only declared VAT as tax. All arithmetic
uses its own160-digit Decimal context; low process precision cannot round saved
money. Negative taxable net holds. No categories, current templates, receipt,
GL account roles, collection or payable rounding are inferred. Absent explicit
roles leaves the legacy policy lazy and unchanged.

For line net200 and charge20, fiscal net220 plus VAT33 equals253, while the
ERP mixed header is53. For allowance20, fiscal net180 plus VAT27 equals207,
while the ERP mixed header is7. The old pair200/53 or200/7 is not used as the
original reference's fiscal net/VAT. No saved field is changed.

## Original classification and group VAT

The reference parser binds the retained original's fiscal group sum and VAT to
that explicit source projection. A full allocation joins those original groups
without consulting today's Item Tax Template. Missing retained groups cannot
fall back to current item nets for an adjusted original: item nets omit its
document adjustments and mutable masters cannot prove a historical category.
Phase1 without XML retains its existing bounded saved-declaration policy;
this increment does not infer a past multirow classification from today's data.

Each retained group must also satisfy the existing group half-up VAT equation.
Opposite one-cent group errors cannot hide behind an unchanged whole tax/header
sum. This is financial consistency only: the parser does not verify signature,
SDK, acceptance or custody. Actual runtime callers still require their existing
accepted native/reviewed-original custody, current source binding, owner/read
access and transaction rules. UUID, status or a QR is never substituted for them.
Original bytes, identity and lexical issue clock remain unchanged.

## One execution-local invoice observation

The reference cache previously rebound identity/status/read permission while
reusing its first financial observation. It now also binds the exact owned
invoice data on every use. Changed nets, native tax/details, classification or
allocation declarations, prices/maps and clocks require review. Permission is
still checked before cache access. A fresh template/category change does not
rewrite the original's groups or force a historical rerender.

The source projection is extracted from IssuingAttempt into the existing pure
`issuing_observation.invoice_source_observation`; IssuingAttempt uses that same
function as its existing private alias. Native15/16 documents retain their full
saved-field projection; minimal adapters keep the same existing typed fallback
and field order. The durable partial financial-v1 schema/digests are unchanged.
This is a preparation-local change detector, not a custody/permission token.

## Qualification and deliberate remaining guard

The native source matrix covers15/16, SAR/USD, charges/allowances, Actual/net/
quantity fees, one/two VAT accounts, Net discounts and both price-display
settings. Current masters are deliberately changed after building the synthetic
original. Original groups/clock and full allocation remain exact without master
reads. These assembled samples are parser observations, not signed or accepted
invoices. Additional controls cover offsetting VAT errors, cached source drift,
legacy laziness, negative fiscal net and process Decimal precision.

Private SQL tests use real local native custody and receipt readers for ordinary
advances under Company/device/linked owners, Sales modes and both currencies/
versions. Cache reuse preserves original groups after master changes, rejects
owned financial drift, and leaves original bytes/counter/request count intact.
Separate ordinary/worker/Debug/single/all Compliance controls prove that this
read-only work does not enable initial charge/allowance advance issuance. Every
HTTP/CA reply is intercepted; SQL is fixture-owned Unix only under the mandatory
offline guard. Exact final counts/logs are in STATUS.md.

Both initial-component-advance guards remain in place. UI amount adapters,
recorded ledger principal-versus-VAT partition, signed allowance components,
partial/full funding/release, returns, collection and resource rounding must
join this fiscal projection before that issuance mode can be enabled. Existing
balanced GL alone is insufficient. Repeated-account roles and wider legacy/
settlement/provenance duties remain Workstream3 engineering. No source invoice,
GL/PLE, live site/service, field migration or authority API operation. Installed
15/16, SDK/scanner and fictional Company restore/adoption remain separately gated.
