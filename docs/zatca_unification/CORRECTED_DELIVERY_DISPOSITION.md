# Delivery closure for accepted correction families

Workstream 2 development, 2026-11-30. A rejected native original may now have a separate
closed-delivery disposition when its exact linked correction family ends in
matching acceptance. Both the saved native readiness report and the local renewal
activation census consume this policy. No original is relabelled as accepted,
and no invoice, response, counter, credential or authority request is changed
by the disposition reader. No working site or actual dummy Company was used.

## Meaning of the report

| Retained family | Original acceptance | Delivery closure |
| --- | --- | --- |
| v1 rejected; v2 accepted | v1 remains unaccepted; v2 accepted | v1 rejection is closed by its exact accepted correction |
| v1 rejected; v2 rejected; v3 accepted | v1/v2 remain unaccepted | Both verified rejections close through the accepted final link |
| v1 rejected; v2 unsent, rejected, technical or unknown | Neither rejection is inferred complete | Review remains required |
| v1 accepted, technical or unknown; a child claims to replace it | Acceptance/uncertainty cannot become a verified rejection | The inconsistent family is held |
| Any fork, gap, missing parent or corrupt custody | No partial/truncated claim | Review fails rather than granting closure |

`originals_without_acceptance` retains its historical meaning. The new
`corrected_rejections_closed` count explains which verified rejections no longer
need delivery, and `originals_requiring_review` is the remaining unaccepted count.
Unknown attempts still hold even if some receipt accepted the same original.
`native_delivery_closed` is limited to the current native custody census;
`drain_verified` remains false. No caller may use this report as an activation,
fleet-drain or Root PATCH grant.

The English/Arabic aggregate includes the closed-correction count. It is one
display message, while diagnostics remain bounded static English codes. Stored
invoice and attempt labels are never the acceptance/rejection evidence source.

## Exact family and receipt evidence

Current saved source/Company permissions precede private family reads. The
`delivery_disposition.py` reader locks every version of that source in the same
certificate epoch. Versions start at 1 and are consecutive; each correction's
encrypted `replaces_issuance` must identify its immediate predecessor. Company,
doctype/name, environment, chain and certificate/public-key fingerprints bind
each original. UUID/hash must change and ICV must increase; intervening documents
of other sources are legitimate, so adjacent ICV numbers are not required.

Global child locator reads also reject foreign references or forks outside the
source family. Foreign private originals are not opened. Credit/debit-note
billing references are different from this version link: an ordinary new note
is its own saved source and is not rejected merely for referencing an accepted
invoice in its XML.

Every retained attempt is assessed against its exact original, response and
endpoint/environment. Clearance303 fallback requires its existing bound proof.
The shared `is_verified_rejection_sequence` policy is also used by correction
preparation: all responses must be known, the final response must be a verified
validation rejection, and an earlier acceptance or uncertainty cannot be erased
by a later400. An inconsistent late-acceptance proof on a replaced original holds.
No mutable status, generic HTTP200, UUID or local PASS marker can substitute for
that evidence.

The final accepted member closes preceding verified rejections backwards.
An accepted member remains accepted on its own evidence; predecessors remain
unaccepted. No status/ciphertext repair or new version is produced by this read.
The canonical correction worker and retained dispatcher keep their existing
separate generation/transport authorization and exact-byte contracts.

## Bounds, digests and activation compatibility

One family is bounded at 64 versions, 64MiB total original/response bytes and the
existing 100 attempts/16MiB response budget per original. Overflow is review,
never a completed truncated family. Each family is opened once within one
32-row page, with only small metadata/disposition digests retained. Cache entries
do not survive their caller's locked transaction. Readiness still releases locks
between pages and requires an unchanged chain anchor; activation keeps the
current census locked through its existing five checked writes.

Each disposition digest binds the exact header and all receipt assessments plus
the linked descendant disposition. The sorted page/census digest binds every
reviewed original. This is a local custody fingerprint, not a new invoice hash,
SDK result, remote acknowledgment or signature algorithm.

New renewal activation bodies use `LOCKED_NATIVE_CUSTODY_V2`, adding the closed
correction count and disposition digest to the existing review body. The outer
27-field proof, cipher domain, registration and initial activation formats are
unchanged. V1 bodies keep their exact old field set and remain readable; no old
activation record is rewritten or reconstructed. Unknown versions, excess
closed counts, invalid fingerprints or mixed V1/V2 shapes hold.

## Qualification and remaining work

Exact final counts/logs are in STATUS.md. Private tests use fixture-owned
TCP-off Unix SQL, synthetic CA/framework data, metadata XML and intercepted HTTP.
They cover Company/device owners, Sales/POS, interleaving, several corrections,
page boundaries, wrong mutable labels, earlier unknown plus latest400, forks,
foreign children, missing/corrupt custody, incomplete correction outcomes,
explicit budget refusal, activation/replay and a sealed historical V1 fixture.
The actual corrected-command worker plus retained dispatcher also feed the same
reader, including a Standard303/reporting fallback case and a separate physical
connection observing the committed corrected head/body before mock transport.

These observations do not prove SDK, CA-trust, authority acceptance, installed
ERPNext15/16 or complete publication/financial compatibility. Original financial/
golden references remain unchanged. Full legacy/linked-owner/fleet continuity,
Root PATCH coordination, expired-old-certificate/unknown-delivery disposition
and whole-runtime closure remain open in workstream 2. Installed and actual
dummy-company rehearsals retain their separate authorization gates; authority
API calls and live-site changes remain prohibited.
