# Captured legacy delivery review — 2026-12-05

The subsequent internal attempt/receipt/settlement implementation is documented
in [LEGACY_RECOVERY_PROTOCOL.md](LEGACY_RECOVERY_PROTOCOL.md). The original
review-only increment's scope is retained below; full prefix/fleet adoption and
authority sending remain separate and the sender has no public entrypoint.

Workstream2 remains active. A real chain-form action now prepares a durable local
recovery review from captured legacy XML. **There is no sender or acceptance
writer in this increment.** The previous HTTP outcome stays UNCONFIRMED and the
real renewal gate still refuses unresolved legacy history.

## Distinct evidence and intent

| Record | What it establishes | What it does not establish |
| --- | --- | --- |
| Existing captured history | Exact retained XML and saved Source/File/Unit bindings | An old HTTP request or response, authority acceptance, complete fiscal reconciliation |
| New local delivery review | One immutable recovery JSON envelope preserving those XML bytes, UUID, hash and ICV | That the old envelope had these exact JSON bytes, that a request was sent, or permission to send |
| Future recovery attempts/receipts | Not implemented here | Cannot be inferred from this review, a mutable ERP success label or an approval flag |

`RECOVERY_FROM_CAPTURE_V1` identifies a **newly constructed local JSON envelope**.
Its XML is the exact captured original. The old transport's byte envelope and
outcome are unknown; this implementation does not invent them. Subsequent reads
return the frozen envelope bytes rather than constructing another request.

## Adopted path and permissions

**Prepare Legacy Delivery Review** is available on saved LEGACY_REVIEWED chain
forms. An explicit dialog selects Sales/POS, its private captured File and an
operator reason. Refresh does nothing. Dirty/stale forms, route/document/version/
kind changes and mismatched returned source/File/review IDs cannot show a result
for another request. Busy/retry handling shows one translated result and opens
the read-only saved review; it does not save/reload an invoice or send HTTP.
The archive download and this action share their source/File field definitions.

The fixed authenticated POST accepts identifiers/reason only. Under one clean
owned transaction it requires System Manager, Source READ+WRITE and existing
Chain/Company/root Source/root private File/selected File/page permissions.
`legacy_archive.load_captured_source` shares the actual archive reader's exact
capture contract; no second XML locator or after-read lease is introduced.
Target WRITE precedes registration root XML decryption. As before, every sibling
Source/File in the encrypted page needs current READ before grouped XML opens.
Ordinary archive downloads still require READ only.

The producer checks current Unit and recorded credential-owner READ before Unit
cipher opening, validates its distinct legacy identity/index/domain and binds
the exact captured certificate DER/key/declared Unit identity. Current private
keys/tokens are neither interpreted nor written. Local digest/signature
observations must match the existing profile, including its explicitly recorded
legacy rehash observation; this does not establish XAdES, QR, SDK or CA trust.
No current owner/device link substitutes the retained Source Company.

The frozen XML classification supplies Reporting/Clearance, including ordinary,
credit/debit and386 metadata contracts. The codec repeats this operation binding
on read; a current setting cannot relabel a captured Standard XML as Reporting.
Current saved Company routing must still match the review's frozen environment/
base hash when preparing. This is a local intended recovery route, not evidence
of the old HTTP destination or current API authorization.

## Custody and recovery

`ZATCA Legacy Delivery Review` is a new service-owned DocType. All fields are
read-only, generic edits/import/rename/delete are refused and System Manager has
READ only. Authenticated header and encrypted request/reason are hidden/no-copy/
print-hidden. Identity fields use Data rather than renameable ERP links. The
visible **Previous Submission Outcome** has only UNCONFIRMED and is also bound
to the authenticated header/index; a SQL status-label change cannot grant trust.

Unique record, Unit/UUID/ICV review key and environment/UUID identity key prevent
replacement reviews for the same original. The exact capture/review/page/File/
Unit/certificate/Source binding, observed source status, local integrity profile,
creator/UTC time and reason hash are retained. The payload uses the new explicit
`legacy-delivery-review` AES domain; existing envelope formats/algorithms/domains
are unchanged. Existing row/index/header/body evidence is checked, not rebuilt.

Insert and authenticated readback precede one owned commit. A lost commit
acknowledgment is uncertain; replay of the same locator/reason recovers the same
record without a new commit, request or UUID. Changed reason, route, captured
variant or review/page locator holds instead of overwriting history. A later
superseding proposal cannot silently rebase an earlier saved delivery review;
its original review remains the explicit locator for reading retained custody.

`read_delivery_review` checks review-record READ and authorizes current captured
Source/File/Unit bindings before opening request/reason ciphertext. It needs no
source WRITE or current signing material. Original and registration-root XML
files may be absent from disk while their saved File records/bindings/READ remain
valid. Source/File removal or identity drift holds. Source cancellation after
preparation does not erase the stored request or change its observed original
status; inspection still grants no permission to submit a cancelled document.
Mutable REPORTED/response fields never relabel the retained UNCONFIRMED outcome.

No existing invoice/counter/PIH/credential is written. No File, key, CSR, signature
or fiscal XML is generated. The only persisted change is the protected local
review. Foreign pending writes/callbacks are rejected before ownership and stay
intact. Table/column capacities, InnoDB/range semantics and all three unique
indexes are required; missing schema is never installed or repaired by the API.

English diagnostics contain static codes; display messages/labels have Arabic
entries and prior nested messages are muted. Unknown commit status is preserved
in the one public error. Request/response/credential/private reason content is
not copied into diagnostic messages.

## Qualification and remaining engineering

New29 local cases cover8 Standard/Simplified ordinary/credit/debit/386 envelopes,
exact bytes/domain isolation, endpoint mismatch, invalid/mixed/acceptance-shaped
headers, request/reason binding and translated uncertain-error ownership. New40
private cases exercise actual signed/captured prefix custody and actual owned
legacy activation with synthetic CA/framework/metadata/amount inputs:12 Company/
device/shared and Sales/POS inactive/active cases, missing XML paths, invalid
current keys, idempotency, current READ refusal, missing
unique indexes, rollback/readback, uncertain commit, two physical connections and
the actual native renewal history refusal. No HTTP is invoked or receipt created.
The new synthetic Desk suite has30 English/Arabic cases. Final broader local/
private/fixed81 results and log paths are in STATUS.md.

Initial tests caught a mismatched synthetic seller in the codec fixture and an
omitted explicit AES-domain registration. The fixture now matches its XML and
the new domain is allowlisted explicitly; unknown/cross-purpose domains remain
refused. These corrections did not relax taxpayer or encryption checks.

This completes local recovery-request review custody, not the recovery protocol.
Still implement separate append-only attempt/receipt custody, explicit unknown
retry fences, current credential/route/actor preflight, raw response retention
before interpretation and endpoint-aware303/208/409 assessment over the frozen
bytes. Full legacy-prefix delivery reconciliation must then be adopted by renewal
without treating a review/status flag as acceptance or forgetting another
unknown call. Normal historical fiscal publication, controlled fleet/in-flight
adoption and whole runtime closure remain open. No old invoice/receipt is imported
as a native generated original, and no positive prefix is reset or renumbered.

Only isolated source/private Unix-only SQL tests ran. The new DocType was created
solely by fixture-owned DDL with `--no-defaults`, TCP disabled and a private Unix
socket under mandatory offline network/site-init denial. No installed migration,
ERP15/16/dummy Company, SDK or authority acceptance is claimed. The live Bench
and all financial/signing/QR outputs/goldens remain unchanged.
