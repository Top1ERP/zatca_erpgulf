# Final component prepayment representation — issuance remains held

## Representation is separate from collection

A final invoice's own goods, document charges/allowances and VAT remain its
complete fiscal frame. A direct advance allocation is a separate prepaid
amount and zero-value reference line; it must not be subtracted from the VAT
again. The pure component projection can now express this combination without
claiming that a saved allocation proves receipt of money.

For native goods400, charge20 and VAT63, tax-inclusive amount is483. An allocated
advance115 has reference base100 and reference VAT15, with payable368. Document
VAT stays63. This is a local mathematical example, not a received/accepted
customer invoice. Both native amounts and saved allocation money are unchanged.

The pinned [ZATCA XML implementation standard v1.2, 2023-05-19](https://zatca.gov.sa/ar/E-Invoicing/SystemsDevelopers/Documents/20230519_ZATCA_Electronic_Invoice_XML_Implementation_Standard_%20vF.pdf)
defines reference VAT arithmetic and prepaid/reference reconciliation in
BR-KSA-79/80 and zero commercial values for reference lines in BR-KSA-82.
These financial relationships do not establish original custody or actual
available collection. The official SDK/complete signed-invoice checks remain
separate workstream acceptance.

## Responsibilities

| Layer | Current responsibility | Deliberate limit |
| --- | --- | --- |
| Pure component preparation | Observe saved signed cent allocations, unique source identities, net+VAT=gross and payable bounds; preserve original line/VAT/charge budgets | No SQL, schema inference, accepted-status capability or funds proof |
| Component emitter | Stage actual totals/items and existing direct reference lines together; pass prepaid once to the common monetary-total builder | Produces financial sections, not an authorized complete invoice |
| Original reference resolver | Use actual saved single-VAT Phase1 declarations or the existing retained-original readers, independent of today's changed templates | Source permissions, custody and group rules remain mandatory |
| Pure financial validator | Independently reconcile final money, reference groups and prepaid arithmetic | Successful arithmetic is not collection, signature or acceptance evidence |
| Public component preparation | Retain `financial_tax_component_advance_contract` for initial originals and `financial_tax_component_prepayment_contract` for this final combination | The new final representation cannot issue through public totals/lines/complete or canonical generation |
| Final execution-scope gate | Also retain the final-prepayment contract hold | An imported/custom builder cannot enable the mode by emitting plausible XML |

The immutable projection appends a default-zero `prepaid` field. Existing
component invoices with no direct allocation retain their emitted money and
layout. Legacy/all-VAT preparation remains lazy and uses the existing builders.
Copied legacy advances, nominal/nontrade modes and POS Invoice direct advances
retain their separate holds. Public ordinary and advance Sales item routes now
call one shared component selector; existing integration function names remain.

## Local qualification

Raw final adjustments are supplied before unchanged pinned native15/16
calculation. Source advances retain their own ordinary saved Phase1 declaration.
Current final templates deliberately include fee rates that cannot classify
the old source. The actual scoped Phase1 resolver supplies original groups;
unscoped attempts to classify them from changed masters still fail. Runtime
observers/ORM/schema are explicit test seams, not installed issuance evidence.

The local financial-fragment matrix covers SAR/USD, invoice/item-template
sources, Charge/Allowance, Actual/net/quantity fees and half/full allocation.
It checks original ID/UUID/clock, independent final admission, one prepaid and
unchanged full VAT/QR selection, deterministic bytes and no document saves.
Negative controls cover incomplete allocation money, unsupported modes, source
access/party/clock, localization and atomic failed section emission. Separate
public/canonical/imported-override controls must keep the issuance hold even
when the fragment passes pure financial reconciliation.

The first broad representation run and earlier private ledger/funding/reference
selection predate the final explicit contract fence. They are historical
evidence, not activation. Final exact selections, failures/probes and terminal
results belong in STATUS.md. Counts overlap and are not additive release totals.

## Required before activation

Complete the shared contract joining actual received funds, source schema and
permissions, authenticated original custody, original/current issue chronology,
available balances, final GL/PLE/outstanding consumers and public lifecycle
paths. A fiscal principal release can exist without cash: its balanced map alone
cannot authorize a prepaid amount. A write-off is not inferred to be cash;
its treatment needs an explicit accounting/fiscal decision. External receipts,
refunds, historical attribution and arbitrary partial/group rounding retain
their own engineering duties. Never fill gaps using today's FX or masters.

No original financial review, SDK result or adoption is approved by this work.
No fields/site/services are changed, no live source is replaced and no authority
API is called. Workstream3 remains active. Installed15/16 and fictional-company
restore/rehearsal/adoption remain separately gated.
