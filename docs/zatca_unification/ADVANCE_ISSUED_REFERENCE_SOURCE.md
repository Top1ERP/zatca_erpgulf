# Issued advance reference source — 2026-12-19

Workstream3 remains active. Direct prepayment references in canonical scoped
generation now use retained issued classifications and clocks. A current Item
Tax Template must not redefine an earlier prepayment. This package changes no
live source/site, tenant schema, configuration, worker or authority API.

## Selection contract

| Saved advance | Reference source | Admission |
| --- | --- | --- |
| Native `egs:` marker | Exact retained original, authenticated through the existing custody reader, with accepted retained receipt | Current saved source, identities, Company, seller VAT ID, currency and totals must match. A returned cleared copy must agree on reference facts |
| Managed historical source | Existing reviewed historical publication and retained recovery receipt | Same current source/READ and reviewed custody checks as ordinary historical publication. Prepared print review alone is insufficient |
| Unmanaged Phase1 source | Explicit saved invoice category/exemption declaration and native item/account tax records | Single VAT account, unambiguous reconciled classification/rates and valid saved posting clock; no present-day master fallback |
| Other or ambiguous source | None | One canonical advance-reference review; no fallback to status, QR, a loosely selected File or a current template |

`advance_reference_source` supplies immutable observations, not a permission or
acceptance capability. Runtime selection owns custody/receipt admission; its
bounded financial parser does not authenticate arbitrary supplied XML, verify a
signature/XSD or claim authority approval. It uses established readers unchanged
in purpose, with no new cryptographic algorithm.

The reference preserves the original category/rate/exemption code and text,
UUID, date and lexical time including an original offset or `Z`. Original group
order controls the existing deterministic cent distribution. Current final
invoice lines still use their own current tax sources. Current timezone settings
cannot reinterpret a past reference. The scoped Phase1 parser accepts a valid
zero-duration midnight and rejects missing/invalid clocks; it does not invent a
midnight. Existing unscoped legacy helper defects remain characterized separately.

The [ZATCA XML standard v1.2](https://www.zatca.gov.sa/ar/E-Invoicing/SystemsDevelopers/Documents/20230519_ZATCA_Electronic_Invoice_XML_Implementation_Standard_%20vF.pdf)
describes the associated prepayment references in section9.5, their VAT equation
in BR-KSA-79 and their relation to the prepaid amount in BR-KSA-80. Custody
selection, exact lexical retention, caching and historical review are application
integrity policies, not claims that the standard mandates this storage design.

## Before/after and intended admission changes

Before this package, a source-bound reference could still resolve the advance's
Item Tax Template today, derive exemption text from today's mapping and format
its saved posting fields without reading the actual issued original. A later
master or timezone change could rewrite reference facts.

The new runtime reads the original. In the qualified zero-rate case, changing a
current template from `Z / VATEX-SA-32` to `E / VATEX-SA-29` changes the final's
ordinary classification to E but leaves its advance reference at original Z.
Mixed5/15% source references remain distinct. Net, VAT, gross, allocated/prepaid
amounts and GL are unchanged by this package in the qualified cases. The original
document/XML is never rewritten. The six frozen financial closures, original
FX oracle and both240-case review matrices remain unchanged.

**Admission difference requiring adoption review:** an old Phase2 advance with
only a saved status/QR but no native accepted original or reviewed historical
receipt now holds. An ambiguous Phase1 source without a sufficiently explicit
saved declaration also holds. This is not a finding that every held historical
invoice is fiscally invalid; it requires evidence/review rather than inventing
past data. This package does not migrate or automatically approve such history.

## Transaction and shared-route integration

The execution-local issuing scope keeps one reference observation per advance,
bound to its source identity. Each reuse rechecks READ permission and identity;
existing whole-source observation checks remain active. Nothing is cached across
requests or persisted as an acceptance flag.

Native preparation reuses a subset of its existing protected business-read view.
`WorkerTransaction.reading_business` cannot enlarge that table set, nest a writer
preparation, expose a connection or end the transaction. Historical classification
uses only fixed custody-index queries on the existing verified owner; business
builders receive no additional SQL/write rights.

Compliance preloads references before writing its separate sample counter.
All six checks share that scoped cache. This ordering fixes a reproduced parent
transaction rejection without committing or discarding a caller's writes. Debug
uses the same reference resolver and produces only its ordinary private attachment.
Final financial admission independently checks groups, money, UUID, date/time
and exemption text; substituted reference metadata holds before native issuance.

## Qualification and remaining scope

All results use the mandatory offline guard, new fixture-owned TCP-disabled Unix
SQL where needed, synthetic business ORM/masters and intercepted CA/HTTP replies.
No installed ERP lifecycle, actual Company, official SDK/scanner or authority
acceptance is asserted. The private tests call actual builders, financial gate,
custody readers and receipt services; a parser-only fixture is not custody proof.

Final successful runs (counts overlap; no combined acceptance percentage):

| Run | Result | Log |
| --- | --- | --- |
| Worker/read-view, financial validation/groups/source and issuing scope, six suites |2,498 passed /25.88s |`/tmp/zatca-axis3-original-local-final.log` |
| Canonical original, saved Phase1 reference and nonproduction, three suites |382 passed /35.61s |`/tmp/zatca-axis3-original-canonical-final.log` |
| Historical publication, financial review and registration, three suites |189 passed /250.78s |`/tmp/zatca-axis3-original-historical-final.log` |
| Additional historical missing-review/receipt/READ cases |3 passed /3.32s |`/tmp/zatca-axis3-original-historical-negative.log` |
| Fixed issuer-binding closure profile,81 suites |20,770 passed /118.38s |`/tmp/zatca-axis3-original-contract81-final.log` |

The focused historical source matrix also passed36 cases standalone/owned/inside
preparation; it is included in the189 above. The manifest now registers298 local
and143 private suites, with the fixed81 unchanged. No browser code changed.
The old legacy-clock characterization now explicitly isolates its time seam
from advance-marker/group validation; its defective unscoped behavior remains
visible rather than being relabeled as supported runtime behavior.

The native matrix covers Company/device/linked ownership, standard/simplified,
SAR/USD, v15/v16 native tax shapes, invoice/item sources, old/current template
drift and timezone changes. Debug/single/all checks preserve the production head
and invoice. Negative cases cover missing accepted receipt, source/permission
drift and altered final reference clock/UUID/exemption text. Historical originals
are read standalone, already owned and within protected preparation.

Still required in workstream3: complete legacy/custom-advance adapters; historical
review/adoption of missing declarations; cumulative fiscal group allocation and
rounding; full cash/outstanding/VAT-report reconciliation; other financial source,
charge and nominal scenarios; older prepared/retry/history admission. Installed
v15/v16 and official SDK/scanner acceptance remain separately gated. No transition
to workstream4 or rollout approval follows from these local results.
