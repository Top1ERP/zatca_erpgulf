# Historical native material and renewal consumer holds

Workstream2 development,2026-12-02. The native material registry now retains the
negative ownership guard for inactive renewed candidates and superseded renewed
epochs. No working source/site/configuration/service/credential was changed and
no authority API was called. Workstream2 remains active.

## Concrete defect and correction

The former lookup required a matching public key or declared EGS identity and
either an initial `onboarding_header` or `active=1`. A new renewal candidate has
neither: its registration belongs to the renewal domain and it is inactive until
the explicit reviewed transition. After a later renewal, its old epoch is also
inactive, with no initial onboarding header. A copied key/certificate/auth field
without the full serial configuration could therefore appear unregistered.

`native_owner_registry.has_registered_native_material` now also recognizes a
matching chain with `native_unit_id` or `registration_kind='RENEWED_CSID'`.
Either locator is enough for this negative guard, so losing one cannot authorize
legacy fallback. This does not authenticate incomplete lineage, admit a candidate,
activate a certificate or grant dispatch: those services keep their existing
complete proof checks. The protected historical row itself is not changed.

The same predicate serves existing ordinary form import protection, legacy
credential writers, UUID/ICV preparation and Production request guards. It is not
a second registry/cache or another certificate parser. Existing alias parsing,
metadata gates and static failure messages remain unchanged. After the marker
schema exists, an unavailable registry remains review. Unregistered legacy
material and an inactive flat legacy proposal without native lineage keep their
prior classification. Debug/Compliance purpose rules and financial/signature
algorithms are unchanged.

## Actual qualification scope

The private registry suite creates a candidate with the actual retained renewal
and reviewed local activation services. Its historical case activates that CSID,
renews again and activates the successor. Each retained target is inactive and
lacks an initial onboarding header. A direct read of the former predicate proves
the original false negative before testing the corrected lookup.

Company/device coverage checks all eight private/public key, CSR, certificate
spelling and authentication aliases, without an owner marker or serial config.
Legacy credential writing and the direct Production preparation guard refuse the
copy. Other cases cover one damaged lineage locator and a fresh-key inactive
flat legacy proposal. These37 cases use actual private SQL; framework, CA,
receipt and metadata XML inputs are synthetic.

A separate48-case matrix runs all six fixed production generator entries with
Company/device/delegated owners where the entry supports them. It verifies:

- A persisted renewal hold prevents building, transport, new custody and counter
  allocation, without committing ERP work.
- Explicit manual dispatch of an already prepared original also holds, retaining
  exactly the same protected header columns and encrypted bytes.
- A previously accepted original remains readable/recoverable during the hold,
  without another build or HTTP request and without changing its counter.

The borrowed ERP submit-finalizer test now covers Sales/POS and delegated owners
in four cases, proving the parent transaction cannot commit or enqueue under a
hold. The new matrix intentionally uses a synthetic nonempty hold locator:
unavailable private pause proof cannot grant new work. It does not claim that
this marker alone proves a valid pause, stopped external workers or a drained
fleet. Actual authenticated pause/cancel and the owned native census retain their
separate existing service tests.

The initial matrix run used a nonexistent `artifact_header` test column. Native
custody stores the protected header as individual columns; the test now reads
the actual `ARTIFACT_FIELDS` and ciphertext. All48 failures came from that test
query. Runtime hold, acceptance and counter guards were not relaxed.

Release qualification:1381 local cases across28 suites in5.11s and972 private
cases across32 suites in157.14s. Logs:
`/tmp/zatca-axis2-renewal-registry-local-release.log` and
`/tmp/zatca-axis2-renewal-registry-private-release.log`. The private selection
includes85 cases in the two new suites and3 added finalizer cases. Focused36/89
runs overlap. Manifest267 local/107 private, not run in full; fixed81 and the
previous124 UI VM cases were not rerun. See STATUS.md for context. Tests run only on
fixture-owned `/tmp` MariaDB with TCP disabled and a private Unix socket, with the
compulsory offline plugin and intercepted HTTP. No installed ERP15/16, SDK/CA
trust, financial/GL/File/PDF or actual dummy-company acceptance is implied.
Original financial24091 identical/117 review/32 blocked and golden references
are unchanged. Full legacy/fleet/linked-owner/publication/runtime closure remains
open; the root PATCH coordinator still has no public sender adoption.
