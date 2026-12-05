# Captured legacy source retention and explicit reference restoration

Workstream2 remains active. Development-only source changes, private temporary
SQL and intercepted transport; no installed migration, tenant connection,
authority request, certificate replacement or production deployment occurred.

## Behavior and evidence boundaries

The ordinary Sales/POS cancellation, deletion and rename/merge hook previously
checked native originals, saved native markers and protected queued requests.
It could miss an older source retained only inside a legacy capture page after
its mutable unit/UUID/ICV outputs were cleared. A retained generated position is
distinct from authority acceptance: neither cancelling it nor resetting its
counter is authorized simply because its display status says Not Submitted.

The same hook now checks an indexed **ZATCA Legacy Source Reference**. ROOT
references are written from a validated registration header/payload in the root
insertion transaction. PAGE references are written for every freshly captured
source in the page/head transaction. The repeated page boundary is not indexed
twice. Unresolved captured sources still retain their identities. This adds no
authority receipt, accepted flag, XML copy or new issuance position.

References contain fixed Data identities, not ERP Links that a rename can
silently rewrite. A source_name-leading index makes Source lookups explicit;
capture_id indexes support coverage checks. Unique reference keys distinguish
the capture kind/ID and Source DocType/name. The shared service-owned controller
denies generic insert/edit/delete/rename/import; privileged raw SQL is not
sandboxed by a DocType controller. These are conservative retention projections,
not authenticated provider evidence or permission to publish a fiscal invoice.

The destructive guard stays in the caller's pinned current ERP transaction. It
keeps source row locks, checks merge targets, uses current locking reads even
behind an older repeatable-read view, and performs no commit/rollback or DDL.
Metadata locks precede InnoDB/index checks. NOWAIT prevents waiting on a competing
capture/preparation. It neither decrypts a site's XML nor reads current keys,
Company phase or submission status to excuse retained history. Unrelated sources
with complete coverage, including the same name in the other Source DocType,
keep normal ERP lifecycle behavior. UUID presence alone still grants no hold.

Each parent root/page records its actual reference count, outside its unchanged
original encrypted header. A missing pre-upgrade count, partial reference loss,
missing index/storage or uncertain read is held for review. Incomplete coverage
can therefore hold an otherwise unrelated source on that site. Before any future
installed rollout, every retained root/page must have verified complete coverage;
do not bypass this gate or assume installing a new field indexes old captures.

## Explicit upgrade/recovery operation

**Restore Captured Source References** is a System Manager action on the saved
legacy Issuing Chain, available independently of its active/superseded state.
The optional captured-page Link is filtered to that review. Blank selects the
root, including a root created before any page. One POST carries only review ID
and optional page ID. Refresh does not query, restore, generate or send.

The owned service reuses the archive reader's split root-location/authentication
boundary. Current root Source/Company/File READ precedes protected root opening;
root Source WRITE is also required. A selected page must be reachable through
the header hashes from the authenticated current capture head, with contiguous
page number/cursor bindings and current page READ. Its existing capture reader
checks every Source/File permission before opening page XML. Every selected
fresh source also needs WRITE before references are staged. The bounded walk
supports at most4096 header pages and at most1024 selected sources; ordinary
capture pages currently contain at most64 fresh positions. Larger or invalid
selections hold rather than granting partial coverage.

The operation derives locators from retained bytes, never from current disk XML
or a newly generated invoice. It appends only absent exact references and CASes
the derived count. Unknown/misbound existing references are not replaced or
deleted. Source identities must still match the archive or an authenticated
legacy-to-native correction link; the operation cannot repair edited Source
outputs to make them fit. The whole update commits atomically. An uncertain
commit retry authenticates existing custody and reuses the exact saved reference
IDs. An already complete selection performs no write/commit.

No invoice, QR, monetary value, original XML/header, old receipt, counter, PIH,
current credential or acceptance outcome changes. Missing original File bytes
are tolerated only when its saved private File record/binding and current ACL
remain valid. Current signing-key validity and generation flags do not govern
this historical operation. An authentic native correction bridge, including a
retired original epoch after renewal, remains readable without rewinding either
ledger. Restoring one page does not claim that all pages are covered.

The UI validates response identity, bounded count and explicit accepted=false,
then displays one summary using the user's language. Dirty/new/stale/changed-
role/changed-route and duplicate busy actions do not issue a request. Service
failures log a static English code and display one translated message without
raw SQL/XML/key/exception context. The obsolete native-only lifecycle message
translation was removed when its sole consumer adopted the general wording.

## Qualification and remaining scope

Qualification records are listed in STATUS.md for this bundle. The fixtures
exercise actual InnoDB capture/index/owned restoration/lifecycle code, real
encrypted custody and the existing synthetic signed correction/renewal flow.
They are not installed Frappe/ERPNext acceptance, authority acceptance, full SDK
validation or fiscal printing qualification. No financial baseline was changed.

Independent historical provider receipt reconciliation/import, normal historical
fiscal publication, controlled sender/fleet/drain adoption and complete installed
runtime qualification remain open in workstream2. The reference does not replace
those requirements with a status/approval flag. The other workstreams and their
separate installed/dummy-company gates remain unchanged.
