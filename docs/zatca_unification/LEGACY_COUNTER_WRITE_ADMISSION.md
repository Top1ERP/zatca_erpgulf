# Legacy counter write admission before reviewed handoff

Workstream2 development,2026-12-02. Existing legacy counter allocation and seeding
now require a current active row under the same lock used for their value/write.
The legacy seed helper additionally refuses native ownership/material before
creating a parallel counter. No working source/site/schema/service/credential,
real counter or invoice was changed and no authority API was called.

## Problems found in the actual writers

`icv.get_icv` previously locked only `last_issued_icv`, ignoring `active`, and
published the owner counter pointer before checking that row. Thus an inactive
counter could still allocate another ICV. `seed_company_counter` used an ordinary
unlocked read before writing a larger requested value. An old repeatable-read
snapshot or a concurrent allocator could make that comparison stale and overwrite
a newer position with a lower value, contradicting the helper's existing contract.
Seeding could also create a legacy counter for an already native Company.

## Resulting behavior

Both actual writers now share `_locked_counter`: current `SELECT ... FOR UPDATE`
reads active state and position together. Missing/ambiguous/unavailable rows,
nonactive or unknown flags, and missing/noncanonical/negative positions stop
before owner-pointer, counter-value or invoice-ICV/unit writes. Stored positions
reuse the exact integer/string parser already used by native issuance; no float
conversion or blank-as-zero inference is added. Integer Check values1 and the
inspected legacy string/bool equivalents remain active. Active zero is valid.

Allocation holds this lock through its existing counter/source publication.
Seeding holds it through comparison, optional increase and owner-pointer write;
the helper performs no new commit/rollback or reactivation. A lower seed returns
the actual current position without overwriting it. Counter values above float
precision remain exact. Ordinary active inputs retain their numbers and XML.

Before seed-counter discovery/creation, the saved Company is checked for its
persistent native marker and the existing public-material registry. Native mode
being off does not remove that ownership. An unmarked copy of a historical
renewed key also holds. Registry failure is a typed review, not legacy fallback.
An unrelated unregistered legacy owner retains its existing path; the global
rollout flag alone does not classify it as native.

The typed `LegacyCounterError` uses one translated static message and a static
English diagnostic. A logging failure cannot bypass refusal or expose a private
driver/logging exception. Both messages have Arabic catalog entries. Missing
active/value fields in older test doubles were made explicit as valid active
rows; no financial/golden expectation was rebaselined.

## What this does not establish

- Debug remains a local read, and a recorded Production ICV can still be read
  without allocating. Neither operation grants sending or reactivation.
- The active flag is negative write admission, not an authenticated retirement
  proof, whole-fleet drain or authority receipt. This bundle never turns it off.
- Existing legacy raw-token unit fingerprinting and new-row creation policy are
  unchanged. This protects the selected literal row, not every possible alias or
  a physical EGS. Native epochs retain their separate positive origin proof.
- Earlier UUID writes by a surrounding legacy generator are not rolled back or
  repaired here. Its existing `doc.db_set(...commit=True)` behavior is retained,
  not certified as owned ERP transaction custody. Native ticket-based generation
  continues to bypass this legacy allocator and use its atomic native service.
- Pending legacy sends/old processes, reviewed continuity activation, complete
  alias/history inventory and installed engine/ERP acceptance remain separate.

These are required writer safeguards for a future atomic reviewed handoff; they
do not expose a cutover action or make the legacy proposal an active native epoch.

## Verification

New local cases cover inactive/unknown/malformed state, invalid positions, zero/
large integers, missing/ambiguous/storage failures, locked seed comparisons,
Debug/recorded reads, native/copy/registry seed refusal, Arabic display, English
diagnostics and logging failure. The first focused run's three failures were an
unpinned framework clock in the new fixture; it is now an explicit synthetic
clock. No site/cache initialization or runtime guard relaxation was introduced.

The private suite uses actual InnoDB and the actual legacy functions for Company/
device and Sales/POS, Production/Compliance, stale snapshots, and seeding raced
against two allocations. A seed101 serializes with subsequent102/103, with no
rewind or duplicate. A committed150 hidden behind a prior read of100 is preserved
when asked to seed149. Other cases cover inactive/missing state, null positions
and values above float precision. Masters/source persistence and the existing
Production commit behavior are explicit framework doubles, not installed Frappe.

Actual reviewed renewal fixtures additionally prove that current native owners
and saved copies of a superseded renewed key cannot seed a legacy counter, with
rollout on/off and no parallel counter creation. The new private test rows are
fixture-owned and cleaned up; no actual Company is operated.

Final verification:566 local cases across22 suites in2.71s;1182 private cases
across40 suites in201.08s;20,751 cases in the fixed81 issuer-binding profile in
116.13s. New cases45 local/19 private are included. A separate final45 local
catalog selection passed in0.49s. Earlier focused/broader selections overlap;
see STATUS.md for the logs and exact limits. Manifest269 local/108 private, not
run in full. Tests use synthetic ERP/credential/
XML/receipt inputs, fixture-owned `/tmp` Unix-only SQL, intercepted HTTP and the
compulsory offline plugin. There is no SDK/CA, installed ERP15/16, GL/File/PDF or
actual dummy-company acceptance claim. Financial24091 identical/117 review/32
blocked and golden references remain unchanged. Workstream2 remains active.
