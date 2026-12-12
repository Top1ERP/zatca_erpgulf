# Historical acceptance in ordinary runtime consumers — 2026-12-12

Follow-up: routing-independent parent admission, queue recovery and atomic
stopped-result completion are now implemented by the distinct local-only
[historical cache-request lifecycle](LEGACY_CACHED_REQUEST.md). The generic
collection limitation described below records the earlier bundle's scope.

Workstream2 remains active. Ordinary Sales/POS generated entries and all eight
attached-XML API/wrapper entries now recognize a managed, reviewed historical
original before falling back to current issuer routing. A verified saved
acceptance is reused locally, without a new native original, signing operation,
request, customer, counter or File. No installed site or authority was used.

## Shared Source-authorized operation

`maybe_reuse_reviewed_legacy` in `legacy_projection.py` first performs the existing
indexed managed-source classification. A source with no captured reference or
delivery review returns None to its existing path without starting owned storage
or requiring its keys. Native `egs:` sources remain on the native reader. Known
managed history cannot silently select a legacy signer after an owner selector,
rollout flag or signing key changes. Company policy still applies: disabled or
Phase1 submission returns SKIPPED, with no Phase2 financial/address validation.

A clean owned operation requires current Source READ/WRITE and Company READ.
It loads the independent reviewed XML copy, full current reconciled Source
profile, exact original UUID/ICV/raw unit and authenticated recovery history.
Only closed matching current receipt evidence can return SUCCESS. Raw source
status, UUID, generic HTTP200 or a changed attachment cannot grant acceptance.
Corrupt/mismatched custody and permissions stop the operation; valid pending,
rejected, unknown or unreviewed historical state returns a translated REVIEW.
Neither case enters a generator or automatically registers a recovery retry.

The operator API and ordinary runtime now share `project_loaded_acceptance` and
the existing common native/historical fixed bookkeeping writer. The operator
API retains its System Manager/Review access and exact explicit attempt/fence.
Ordinary processing relies on the manager-reviewed independent Source copy and
current invoice permissions, not private operator-record access. The accepted
response is reassessed before the same two bookkeeping fields are written.
Full Source/readback, capacity/conflict checks, exact raw response text and
no-op replay remain. No current Production key is parsed. These permissions do
not create past full-source generation provenance or full signature/SDK trust.

The result has `origin=RECONCILED_LEGACY`, `legacy_delivery_review_id`, separate
`publication_id`, exact attempt/outcome and derived status. It never labels a
legacy review UUID as a native `issuance_id`. English states and saved response
text remain unchanged; only the held-operation message is translated. That
message is constructed only when needed, including no Phase2 message rendering
for a Phase1 policy skip.

## Actual entry adoption

The common generated facade checks managed history before current owner/native
selection. Both actual Sales/POS `zatca_call` production entries reach it. A
saved historical acceptance therefore remains reusable after current key/rollout/
owner-marker changes or loss of the original disk attachment. The protected
retained copy, not a guessed File or new signer, supplies its evidence.

The attached-XML facade does the same classification before issuer fallback.
Its fixed server admission still requires a private Source-bound attachment,
File READ, exact original bytes and any supplied UUID/invoice-hash pair. Device
entries retain their saved-device check. Caller paths are normalized only within
the existing local attachment contract; arbitrary external paths are never
fetched. Even an already accepted invoice cannot use an unrelated or modified
attachment to obtain a successful result. Its normal generated/cache view can
work without the old file; explicit attachment APIs still require that file.

The existing registered ordinary collection worker can consume this accepted
result without invoking its builder. It repeats its full approved Source/chain
binding and current durable claim under the projection transaction. A revoked
claim cannot project. This qualifies the current registered collection route;
its parent admission still uses current native issuer selection. Dedicated
routing-independent historical cache-request admission and stopped-result
reconciliation remain release work, rather than relabelling a legacy review as
the generic worker's expected native original.

## Offline evidence and remaining scope

Private tests use real captured/encrypted review, response, publication and
bookkeeping services over fixture-owned Unix-only MariaDB. External network and
site initialization are denied. Synthetic Source/framework/CA/clock data and
intercepted historical recovery replies are not installed ERP/authority proof.
Cases cover Company/device/shared and Sales/POS, simplified/standard invoices,
invoice/item mixed-rate templates and both currencies; ordinary Source writers
without operator-record access; actual generated and eight attached-XML entries;
file/identity/permission/cipher/profile failures; current-policy/issuer drift;
pending/rejected/unknown holds; parent commit, worker and revoked claim.

The orchestration-only native unit fixture now explicitly supplies no historical
store, consistent with its pre-existing mocked native reader/dispatch and absent
SQL. Actual classification remains exercised in the private suites. No storage,
permission or acceptance guard is bypassed by production code. Final scopes and
logs are recorded in [STATUS.md](STATUS.md).

Final four-suite local selection:116 passed in1.30s. Final six-suite fixture-
owned SQL selection:277 passed in230.61s, including65 new runtime cases and the
existing native provider/attached-XML, projection, collection and recovery-command
regressions. Fixed81 reference profile:20,751 passed in117.64s. Earlier58/65
focused private passes overlap the final selection. The initial local and fixed
reference failures exposed broad legacy-fixture metadata claiming publication
schema without modelling its SQL; those fixtures now explicitly declare their
absent historical store. A synthetic POS entry translation binding was also
completed. No production storage/permission/acceptance check was relaxed, and no
financial baseline was changed. No executable change followed qualification.

No financial arithmetic, QR/signing/XML generation, schema or counter logic was
changed. The original financial240 classification91 identical/117 review/32
blocked remains unchanged. Complete legacy cache-command lifecycle, direct-
adapter/fleet/in-flight adoption and independently attested historical receipts
remain open. Installed ERP/SDK/fictional-company acceptance remains separately
gated. Workstream2 is not closed; workstream3 is not announced.
