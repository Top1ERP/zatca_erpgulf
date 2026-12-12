# CSID counter epochs and retained EGS identity

Decision reviewed2026-11-22 after the user's request. This corrects the earlier
unqualified assumption that an EGS must always continue its ICV across CSID
renewal. It changes the development plan, not installed counters or credentials.

Public-source recheck2026-11-29: the2024-11-06 developer reply still explicitly
requires ICV1 on the new CSID after revocation or renewal. The official guideline
section3.2.2 describes replacement of the old CSID, without an explicit counter
restart sentence. Keep those two evidence levels distinct. Reinstalling software
or reimporting the same CSID does not establish a new certificate epoch and is
not a reason to reset its existing sequence. This recheck changes no counter or
activation code. The renewal-specific initial PIH question was left open at
that review; the subsequent explicit development-policy inference is below.

Public-source recheck2026-12-05 confirms the same explicit new-CSID ICV1 and
per-CSID sequence clarifications. Same-certificate positive-head admission now
has a distinct reader, not a reset policy or actual activation writer:
[LEGACY_EPOCH_ADMISSION.md](LEGACY_EPOCH_ADMISSION.md).

The subsequent actual internal same-certificate local writer now preserves that
reviewed head and qualifies replay/atomicity; it is not a new-CSID reset or an
installed/fleet acceptance grant:
[LEGACY_EPOCH_ACTIVATION.md](LEGACY_EPOCH_ACTIVATION.md).

Renewed admission now also reads the distinct retained legacy Unit origin and
its retired positive-head parent without reclassifying either as initial
enrollment. The new-CSID ICV1 and preserved predecessor policies are unchanged.
Post-transition reader qualification uses a documented fixture-only delivery
substitute; the real unresolved-legacy delivery gate remains intact:
[LEGACY_RENEWAL_READERS.md](LEGACY_RENEWAL_READERS.md).

Public-source recheck2026-12-12, following the user's renewed question: the same
developer reply and the2025-03-13 per-CSID sequence clarification remain available
and explicitly support ICV1 on the new CSID. This confirms the existing separate
epoch policy, not a reset of an existing certificate's ledger. Merely importing
the same certificate again is not new-CSID issuance. No installed counter or
credential was changed, and no authority API was called for this verification.

## Primary developer evidence

- [ZATCA Detailed Technical Guidelines, section3.2.2 and3.3.5](https://zatca.gov.sa/en/E-Invoicing/Introduction/Guidelines/Documents/E-invoicing-Detailed-Technical-Guideline.pdf)
  describe renewal as revocation of the existing CSID and issuance of a new CSID.
  Those sections do not themselves give an explicit ICV restart instruction.
- [Invoice counter value reset, Ankit.K.Tiwari,2024-11-06](https://zatca1.discourse.group/t/invoice-counter-value-reset/659/5)
  explicitly says the new CSID's ICV starts from1 after revocation or renewal.
  This is developer-community clarification; do not misattribute its exact
  instruction to a numbered requirement in the PDF.
- [Onboarding an EGS multiple times,2025-03-13](https://zatca1.discourse.group/t/onboarding-an-egs-multiple-times/6151/5)
  explains that each CSID has a sequence starting1,2,3,...; identical numerical
  counters across different CSIDs are not inherently duplicates. The same thread's
  [2025-05-11 reply](https://zatca1.discourse.group/t/onboarding-an-egs-multiple-times/6151/9)
  requires one ICV/PIH series per CSID, even with several invoice-number series.
- [New software, ICV, EGS,2025-06-01](https://zatca1.discourse.group/t/new-software-icv-egs/7201/2)
  confirms a genuinely new registered EGS has its own counter starting1.
  [The subsequent PIH clarification](https://zatca1.discourse.group/t/new-software-icv-egs/7201/7)
  describes a default initial PIH for a new EGS. Do not copy the old EGS's last
  invoice hash into a genuinely new EGS by inference.

Older community replies emphasize never resetting a sequence within the same
active EGS. Read that together with the explicit later per-new-CSID clarification,
rather than using it to deny the renewal case. Community clarifications are not
proof of remote issuance, current certificate validity or SDK acceptance.

## Renewal PIH development policy — 2026-11-30

`NEW_CSID_FIRST_DOCUMENT_V1` uses the published first-document PIH for the first
document of an admitted renewed Production CSID. This is an implementation
inference, not a verbatim renewal-PIH requirement in a numbered PDF clause:

- The official guideline sections3.2.2/3.3.5 describe revocation and a new CSID.
- The explicit2024-11-06 reply above establishes ICV1 for that new CSID.
- [The2025-08-17 developer clarification](https://zatca1.discourse.group/t/pih-chain-broken/8029)
  scopes generated-document PIH continuity to each CSID, independently of
  document type and acceptance status. The2025-05-11 reply above agrees.
- [XML Implementation Standard v1.2, BR-KSA-26, printed page54](https://www.zatca.gov.sa/ar/E-Invoicing/SystemsDevelopers/Documents/20230519_ZATCA_Electronic_Invoice_XML_Implementation_Standard_%20vF.pdf)
  specifies the first-document constant. Reuse the literal constant already in
  `invoice_xml_core.INITIAL_PREVIOUS_HASH`; do not change its hash encoding.

Together these premises support separate new-CSID genesis instead of carrying
the old CSID's last hash into its first document. The old generated ledger is
retained unchanged. No remote acceptance or directly quoted renewal-reset sentence
is claimed. Local source activation now records this explicit policy in an
authenticated transition: [NATIVE_RENEWAL_ACTIVATION.md](NATIVE_RENEWAL_ACTIVATION.md).
Genuinely new EGS, renewal of a new CSID and reimport of an unchanged certificate
remain distinct. No editable Company reset/first-counter field is added.

## Implementation contract

The following is the application's design derived from that evidence:

1. Preserve a stable logical EGS/owner/environment/taxpayer identity and its
   historical relationships. A credential change does not erase that identity.
2. A positively admitted new Production CSID establishes a separate issuance
   epoch. Its next generated document starts with ICV1. Retain the old epoch's
   last ICV/PIH, originals, requests, receipts and credentials; never UPDATE the
   old generated ledger back to0 or overwrite an old invoice's identity.
3. Renewal and revoke/re-onboard need authenticated old/new linkage and exact
   server-retained issuance/renewal evidence. Re-saving a certificate, a new
   private key/CSR, changed secret/Basic token spelling, an expired certificate,
   Compliance CSID or FINAL_READY projection alone cannot authorize a reset.
4. One selected active epoch serves the intended shared owner/delegates. Normal
   Sales/POS, credit/debit notes and all delivery modes share that epoch's counter.
   Invoice IRN/naming-series policy remains independent of ICV.
5. Freeze/drain/fence the old issuer and inspect outstanding custody before
   switching epochs. Unknown deliveries and unsent old signed originals retain
   their identity/bytes/old epoch; never relabel them with the new CSID or treat a
   later renewal as proof that they were rejected or unreceived.
6. Make the epoch selection/activation and initial head durable and atomic.
   A replay or unknown commit acknowledgment must recover the same epoch, never
   open another sequence. No caller `reset=True`/`approved=True` is sufficient.
7. A genuinely new EGS uses the established default initial PIH. An admitted
   renewed Production CSID uses the explicit per-CSID first-document policy
   derived above. The ICV instruction alone is not the PIH evidence, and the old
   series is never reset or silently overwritten.

## Current source and remaining development

`DispatchStore` already scopes native issuance uniqueness and ICV to an opaque
chain record, with historical readers resolving the original recorded chain.
Its `owner_key` identifies the selected owner/environment; certificate/public-key
fingerprints are separately bound. Native initial and successive renewal epochs
now have retained logical-unit relationships and distinct activation proofs.
Existing flat chain records do not automatically implement this contract;
reviewed legacy continuity and installed/fleet acceptance remain separate.
The first concrete logical-unit/epoch mapping is now retained atomically by
initial Final admission, still inactive: [NATIVE_EGS_UNIT.md](NATIVE_EGS_UNIT.md).
This initial registration is not an existing-counter reset.
The subsequent first-epoch activation is now implemented and privately qualified:
[INITIAL_EPOCH_ACTIVATION.md](INITIAL_EPOCH_ACTIVATION.md). Its stored allocator
case uses ICV1 and replay preserves advancement. No old ledger is reset by this
initial service.
The first inactive renewed-certificate successor is now atomically retained by
[NATIVE_RENEWAL_EPOCH.md](NATIVE_RENEWAL_EPOCH.md). It has a distinct chain under
the same unit, with no active slot and no PIH seed. Registration remains separate
from the later explicit local activation. Successive native activations and
their seed policy are described in NATIVE_RENEWAL_ACTIVATION.md; complete
legacy/fleet/runtime adoption remains open.

Initial `native_onboarding`/`native_enrollment` deliberately reject populated
material/history and remain inactive at FINAL_READY. They must not be loosened
into a renewal shortcut. Legacy `icv._issuing_unit` currently hashes auth text;
that is a historical namespace observation, not a reliable certificate identity
or a renewal proof, and must not define the new native epoch boundary.

Separate owned encrypted pending old/new key/CSR custody is now implemented:
[NATIVE_RENEWAL_PREPARATION.md](NATIVE_RENEWAL_PREPARATION.md). It makes no request,
credential replacement or counter change. Authenticated local renewal request/
response custody is also implemented in
[NATIVE_RENEWAL_EXCHANGE.md](NATIVE_RENEWAL_EXCHANGE.md), and the initial stable
logical-EGS mapping and activation are described above. Next development must
complete remote renewal coordinator adoption, expired/unknown prior-delivery policy,
legacy/fleet closure and full runtime/activation recovery semantics. Qualify
renewal using the same private SQL/offline
runtime matrix; actual installed15/16, authentic SDK and dummy-company rehearsal
remain separately gated. No working-site counter, credential or API was touched
for this decision. Workstream2 stays open.
