# Local integrity observations in retained legacy history audits

Workstream2 development,2026-12-02. The saved history audit now records local
computed-hash and ECDSA observations alongside its existing declared PIH/link
inventory. It remains a diagnostic report, not issuer activation, a cutover
permission, an authority receipt or certificate trust. No live source/site/
configuration/service/credential was changed and no authority API was called.

## Why matching declarations are insufficient

The original captured-history audit compared UUID/ICV, declared invoice hashes,
PIH links and embedded public keys. A modified body can retain the original
declared hash and signature. A copied signature can also fail mathematically
despite apparently consistent declared chain links. Those observations must not
be presented as cryptographically verified history.

`local_integrity_evidence.inspect_local_integrity` consumes only the exact retained
XML. It uses the existing bounded no-DTD/external-resource parser and structurally
unique embedded certificate/signature reader. It returns an immutable small
projection: exact XML SHA256, whether the computed application-profile invoice
digest matches the declaration, and a mathematical signature profile.
It reads no current key, Company, File, path or credentials and performs no signing,
database operation, repair or HTTP. Parser exceptions cross a static-code boundary.

The digest profile is explicitly `APP_C14N1_WITH_COMMENTS_ECDSA_V1`. It uses the
application's current stylesheet and inclusive C14N1 with comments, as the existing
writer does. `invoice_hash_transform` contains that stylesheet extracted verbatim
from `sign_invoice_first.removetags`; the writer delegates only this transformation.
Its parsing, canonicalization, hashing, signature generation, callbacks and public
return contract are otherwise unchanged. The stylesheet bytes compare equal to
the tested parent59f3ad7, SHA256
`1871175968375ab5755a89ea018486bf6fc5b1ce34d9c7664bad7713d30ff6c0`.
The constant transform has no external access; no user-supplied stylesheet runs.

The ECDSA check requires the declared ECDSA-SHA256 method, bounded Base64/DER
signature, secp256k1 embedded public key and 32-byte declared invoice digest.
It distinguishes `ECDSA_PREHASHED_SHA256`, `ECDSA_SHA256_OF_DIGEST` and `UNVERIFIED`.
The second profile describes existing producer behavior only. Neither label is
a normative ZATCA compliance decision. The signature is checked against its
declared digest, separately from the computed-body comparison; therefore a
changed body can report a hash mismatch even when that declared-digest signature
still verifies mathematically. No aggregate accepted/valid/safe-to-activate flag
is introduced. Unsupported or incomplete observations remain explicit.

The [ZATCA security implementation standard v1.2, section2.2.1](https://www.zatca.gov.sa/ar/E-Invoicing/SystemsDevelopers/Documents/20230519_ZATCA_Electronic_Invoice_Security_Features_Implementation_Standards_vF.pdf)
requires broader signature and certificate verification. This local profile does
not implement a complete ETSI/XMLDSig/XAdES verifier or assert that a historical
invoice complied with it. SignedProperties/certificate digest/QR/XSD/financial
checks, certificate validity at signing, path/revocation/taxpayer trust, authentic
SDK qualification and authority acceptance are separate. Public discussion of
digest/signature conventions is not used to change the stable producer.

## Resumable authenticated checkpoint compatibility

New audits use a V2 header extension on the existing authenticated checkpoint,
without a new column, DocType or encryption domain. The added profile and five
decimal-string counters record sources considered, computed-hash mismatches,
unverified signatures, legacy rehash observations and unavailable integrity
evidence. Every fresh source is considered once; page boundary rows are not
recounted. Every retained candidate XML is checked, so a valid first copy cannot
hide a tampered second copy. Problem counters may overlap for a source.

Unresolved/missing/invalid XML remains reported rather than silently discarded.
Existing declared PIH/link/genesis/key observations retain their own meanings.
Page and response custody are not regenerated. Eight-page/32MiB segment budgets,
per-file/capture bounds, current Source/File permissions, exact capture-head
binding, restart rules, checkpoint CAS and lost-ack behavior remain enforced.

Authenticated V1 checkpoints still replay or resume as declaration-only reports;
their new integrity fields return null. They are never upgraded on read or
credited with unperformed checks. Explicit restart opens a new V2 audit from the
current retained head, preserving captured pages. Partial/unknown profiles,
contradictory counters and tampered ciphertext cannot be replayed or reset as a
successful report. The shared encrypted payload/domain remains unchanged;
the complete version-specific header is authenticated as associated data.

The existing saved audit action adds these counts to its one summary. Display
uses the user's Arabic/English translation, result keys/profile remain English,
and diagnostics retain static English codes. No new button, sender, callback
path, caller approval flag, invoice/counter reset or activation permission exists.

## Verification and release limits

New pure cases cover both mathematical signature profiles, changed body versus
valid declared-hash signature, malformed/unknown signatures, excluded publication
nodes, wrapped Base64, unchanged stylesheet output and unsafe XML. Checkpoint
cases cover continuation, one-time boundaries, all retained candidates, V1 replay/
resume/restart and malformed V2 profiles/counts. Display cases verify one translated
aggregate and no acceptance/activation claim. A real private-SQL V1 envelope is
replayed unchanged and upgraded only by explicit restart.

The existing pending-Compliance coordinator tests now feed their actual signed
temporary documents into this read-only observer. They independently check the
existing signature/QR/hash and establish the current producer's observed profile
without changing its output. Deliberately tampered legacy fixtures can have
matching declared links while the new observations correctly expose problems.

Final verification:400 local cases across14 suites in1.57s;1163 private cases
across39 suites in197.69s;20,751 cases in the fixed81 issuer-binding profile in
119.89s;36 saved-history Desk VM cases. Log paths and overlapping selections are
recorded in STATUS.md. The new cases are29 local and1 private; existing private
cases additionally assert the computed observations. The first39-suite run exposed
an unordered existing test lookup of a cancelled renewal instead of the current
pending ID. The test now uses that exact ID and the whole selection passed; no
runtime guard was relaxed. Tests use synthetic CA/framework/
XML/receipt inputs, fixture-owned `/tmp` Unix-only SQL, intercepted HTTP and the
mandatory offline plugin. This is not SDK/CA, installed ERPNext15/16, GL/File/PDF,
physical fleet or actual dummy-company acceptance. Original financial240
91 identical/117 review/32 blocked and golden references remain unchanged.
Complete legacy continuity/activation, archived/rotated/unattributed history,
fleet fencing, publication and whole-runtime adoption remain workstream2 work.
