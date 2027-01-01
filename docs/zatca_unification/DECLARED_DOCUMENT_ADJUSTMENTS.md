# Declared document adjustments — Phase2 DEV integration

The subsequent explicit native-basis split policy is in
[COMPONENT_VAT_ALLOCATION.md](COMPONENT_VAT_ALLOCATION.md). It supersedes the
single-group-only boundary below only for its separately reconciled source
scope; the wider financial/advance requirements remain active.

This continues the native source foundation in commit30c4248. Workstream3 stays
active; this is neither full financial closure nor adoption. Nothing is installed
on a working site and no authority API is used.

## Standard and exact monetary representation

The public [XML standard v1.2, sections8.3–8.5 and9.2](https://zatca.gov.sa/ar/E-Invoicing/SystemsDevelopers/Documents/20230519_ZATCA_Electronic_Invoice_XML_Implementation_Standard_%20vF.pdf#page=15)
and [category/reason registry, section11.2.4](https://zatca.gov.sa/ar/E-Invoicing/SystemsDevelopers/Documents/20230519_ZATCA_Electronic_Invoice_XML_Implementation_Standard_%20vF.pdf#page=32)
were read on2026-12-31. Document adjustments join their declared VAT groups;
tax-exclusive total includes them separately from line-extension total. A
reason code belongs to its stated category; outside-scope text is taxpayer
supplied. These are engineering rules, not advice on whether a supply qualifies.

The clean final edition was also checked for BR-O-13 on page43, avoiding an
interpretation from combined deleted/inserted text in the track-changes file.
That rule holds a non-O document allowance when an O breakdown is present;
it is not generalized into a ban on every mixed charge/line. Native positive
and negative controls distinguish these cases. A separately classified untaxed
charge also retains its own E/Z group alongside S goods; it does not inherit
their15% rate. The shared immutable reason registry retains every earlier
English text exactly and the public XML helper still returns a fresh dict.

The raw native example remains net200, charge20, VAT33 and due253. Its Phase2
financial output now has line-extension200, document charge20, taxable/group
net220, VAT33, tax-inclusive/due253. The allowance example is line-extension200,
allowance20, taxable net180, VAT27 and due207. The source mixed headers53/7
remain saved native totals; neither is relabelled as VAT. Negative mixed headers
with an actual zero VAT row retain zero VAT. The document/accounting VAT streams
remain separate, and no new FX conversion or tax repair is performed.

## Explicit configuration contract

No Custom Field migration, form control, default, site flag or Company setting is
installed yet. These declarations are raw owned source inputs in DEV fixtures:

| Physical Sales Taxes and Charges row field | Required meaning |
| --- | --- |
| `custom_zatca_component_role` | Every row declares VAT, Charge or Allowance once any role is used |
| `custom_zatca_tax_category` | Each non-VAT adjustment's own category, separate from its native computational rate |
| `custom_zatca_vat_rate` | The adjustment's explicit VAT rate; a2% fee calculation does not declare2% VAT |
| `custom_zatca_vat_account` | The actual VAT account that owns this adjustment's VAT |
| `custom_exemption_reason_code` | A category-compatible registry reason when applicable |
| Existing `description` | Nonempty document adjustment reason text |

Opt-in discovery inspects physically supplied document/child declarations.
Absent declarations do not consume legacy getters or add master reads. A broad
frozen regular-line comparison exposed the initially added taxes getter; that
extra read is removed instead of loosening the oracle's exact read-order check.
Opaque source views cannot claim this physical declaration contract through
getter fallback. The full source wrapper/adoption inventory remains open.

The complete source stream observer still owns row identity, saved post-discount
cent amounts, cumulative direction and mixed header agreement. The new pure
`component_financials` preparation additionally binds Company currency, Account
Company ownership, native per-item VAT pairs, item-template ownership, explicit
adjustment classification, per-account VAT and combined category/rate VAT.
Mixed item-template modes, unknown/unexplained active sources, account collisions,
different exemption reasons in one category/rate, VAT disagreements and total
residuals retain explicit holds. Recorded final item nets own already-distributed
invoice discounts; no second document allowance is created for that same discount.

One physical adjustment currently declares one complete VAT group. A charge
allocated across several categories needs an additional qualified allocation
contract; this increment does not infer a split from an account name or rate.
Repeated physical tax rows sharing one account retain the strict native rate
reader's ambiguity hold. These remaining modes are financial engineering, not
externally gated acceptance and not permission to discard charges.

The native account-rate reader now has an explicit VAT-account projection.
It still validates the entire physical item/tax identity graph, duplicate pairs,
pair completeness and explicit native N/A omissions. Only consumed VAT rates
are parsed/returned. A signed allowance rate or an Actual companion is neither
converted to zero nor exposed as VAT applicability. Default callers retain the
original complete numeric reader.

## Shared runtime and final source checks

Sales tax/totals and regular item adapters and POS complete/section composition
use the same source preparation and existing UBL emitters. Charges/allowances
emit their own category/rate and reason before the tax totals. The common
monetary-total emitter adds ChargeTotalAmount only when requested. Each requested
component section stages nodes until successful emission. Ordinary legacy
sources keep their prior builders, imported overrides and XML representation.

The phase-aware metadata sequence and its public category/zero/table validators
use complete declared-component proof rather than treating the first fee's
computational rate as VAT. Phase1 wrapper eligibility remains unchanged. Final
financial admission independently compares emitted lines, ordered adjustment
amounts/direction/classification/reason, groups, document/SAR VAT and totals with
the source frame. A dropped/duplicate/changed adjustment cannot be hidden by
balancing another total. Execution-local observations also bind all new
declaration fields; the earlier durable v1 observation schema is unchanged.

Shared source errors retain one existing Arabic/English display key and English
diagnostic codes. Earlier invalid single-row relabelling now fails in the builder
before final admission, so its exact guard/code is checked at that earlier
boundary. Its no-original/head/transport guarantee remains mandatory.

The cash/nontrade flag is consumed only for a nonzero Grand Total discount,
matching the existing native/POS scope. A stale enabled flag on a Net Total
discount or zero discount does not falsely activate that separate mode. The
initial-advance restriction is also enforced at final scoped admission so an
imported builder override cannot bypass the unfinished original-resource contract.

Native preparation does not establish a saved-record/issuer epoch, historical
receipt authenticity or installed posting. The projection is not a permission
or issuance token. The production integration remains default-off under the
existing native-only policy; no site setting is changed.

## Qualification and remaining engineering

Final selections/logs are recorded in STATUS.md. Tests execute pinned complete
native15/16 calculations with structural validation, actual GL/PLE methods,
canonical ordinary/worker/Debug/single/all Compliance compositions, private SQL
custody and intercepted replies. Positive source money is never edited after
native calculation. Deliberate negative/tamper controls are separate. Decoded
QR values are checked, not optical scanning or remote acceptance. Selections
overlap and counts are not distinct customer invoices.

Final complete component/rate selection passes675, including all598 component
cases after the final rule changes. Broad financial7702 and fixed81/20826 retain
the previous unconfigured source contracts. Private regression1564 includes
unchanged automatic onboarding/Phase1 and the new128 runtime compositions;
the final scoped-admission follow-up passes280. Qualification selections overlap.

Gross-price discount presentation, source residuals after Grand Total discounts,
split-category adjustments, repeated-account ownership, initial-advance original
cash and settlement/reference composition, nominal/nontrade modes and full VAT
report/lifecycle proofs remain engineering obligations. Initial advances retain
the central metadata-aware marker policy and are held by the component runtime
until the charge-adjusted original resource contract is implemented. Phase1
initial-advance QR retains its earlier source-only scope. Direct/legacy settlement
copies retain a source hold here; no advance is silently dropped.

All wider financial requirements in WORKSTREAM_3 and RELEASE_REMAINING stay
active. No field setup is exposed as a finished feature. Existing240/nominal and
historical rounding reviews remain immutable and unapproved. Installed15/16,
SDK/scanner and fictional Company restore/adoption remain later separately gated
acceptance. No Workstream4 transition.
