# Retained legacy recovery protocol — 2026-12-05

Subsequent full-prefix adoption by the actual internal renewal census and local
successor writer is qualified separately in
[LEGACY_PREFIX_DELIVERY_CLOSURE.md](LEGACY_PREFIX_DELIVERY_CLOSURE.md). The scope
below describes this earlier coordinator increment; no public sender was added.

Workstream2 remains active. Internal recovery now adopts the frozen local review
in a complete reserve/preflight/intercepted-transport/raw-retain/settle/inspect
cycle. **No RPC, form, scheduler or worker calls the sender.** Public access is
limited to an explicit read-only history inspector. Authority sending and
controlled installed/fleet adoption remain separately gated and were not done.

## Exact original, separate records

The immutable recovery-review JSON from
[LEGACY_DELIVERY_REVIEW.md](LEGACY_DELIVERY_REVIEW.md) is reused byte-for-byte.
Its XML/UUID/hash/ICV and original certificate remain unchanged. Recovery attempt
numbers are separate local ordinals, not invoice ICVs. No recovery record is
imported into `ZATCA Issuance` or its generated-count/PIH progression. The review's
historical `initial_outcome=UNCONFIRMED` remains immutable; current response
disposition is derived from retained evidence instead of rewriting that field.

New service-owned `ZATCA Legacy Delivery Attempt` stores authenticated request
metadata/reason and an optional immutable raw response. Separate explicit
`legacy-recovery-attempt`/`legacy-recovery-response` domains retain the existing
AES format. A framing byte preserves an empty HTTP body, including303. Generic
insert/edit/import/rename/delete is denied; all fields are read-only and private
ciphertext/header fields are hidden/no-copy/print-hidden. Identity references are
Data, not mutable ERP links. Unique record/attempt/predecessor/active-owner slots
prevent forks and concurrent owner reservations.

## Current admission and reservation

`load_delivery_review` now shares a single caller-owned transaction with the
recovery store. Source WRITE and current captured-page/Source/File/Unit/owner
permissions precede private original opening. Current System Manager and saved
credential-owner WRITE are also required. The source must still be submitted;
cancelled-source inspection remains available but cannot start recovery sending.

The internal sender requires both explicit native and native-only policies,
current enabled Phase2 settings, the selected LEGACY_REVIEWED Unit/epoch and an
authenticated positive prefix. A review predating a superseding active proposal
must match that proposal's current exact captured XML too. Current settings come
from the retained Unit's Company; its actual credential owner remains separate.
The new interface never chooses another same-VAT Company or current device link
as a fallback. A local renewal hold must be cancelled before starting another
recovery request; late raw response retention remains independent of that hold.

Only current Production-purpose Basic authentication whose leaf DER exactly
matches the recorded original is presented. Local leaf validity/current route/
environment/base hash and current owner marker are rechecked. The old private
signing key is not parsed or needed to resend an already signed original. An
expired, replaced or unrelated current certificate holds; no new signing/CSR,
token mutation or Sandbox fallback is attempted. Local checks do not prove CA
trust, revocation status or API authorization.

Reservation holds the recorded review and chain, checks the current owner slot,
then atomically writes the new attempt, review last/active pointer and chain
hold. Authenticated readback precedes one commit. No invocation escapes an
uncertain commit, and replay cannot automatically send such a reservation.
Current saved evidence/rights/policy/authentication/route/actor/site/bytes and
lease are checked again in a separate owned preflight. All owned locks are
released before transport; the adapter rejects an owned scope, pending foreign
writes or callbacks without committing/rolling them back. It reuses the bounded
TLS/no-netrc/no-redirect/no-automatic-retry native exchange.

## Native serialization and durable observations

The common native generation/reservation floor now checks both the chain's
`legacy_recovery_attempt` and the attempt's unique `active_owner_key`. A missing
one-sided pointer cannot conceal the other reservation. Ordinary native work
holds while recovery is outstanding; successful response settlement releases
the recovery slots without changing generated head, native originals or PIH.
Renewal/epoch activation's delivery floor checks those slots too. These are local
serialization invariants, not proof that external/older processes stopped.

Raw response retention has its **own commit before** settlement or parsing.
HTTP status, bounded request ID and exact application-body bytes are sealed
against the committed attempt/fence/request hash. A settlement/readback/source-
permission failure cannot erase this committed observation. Current source
rights may be revoked after HTTP; the original transient site/actor/ticket still
permits retaining its response, without projecting a source status or reopening
current signing material. A different second response cannot overwrite the first.

Settlement releases only this attempt's active slots in a second atomic commit.
A late parent response is retained but cannot release a replacement child's
reservation. Partial/tampered slot state holds; no automatic pointer repair or
receipt replacement occurs. A lost raw-response commit acknowledgment can be
recovered and settled without another HTTP call.

## Retry, fallback and time

The default initial call never automatically repeats an attempt lacking a raw
response. An explicit retry needs the exact latest attempt ID/fence and reason.
Unknown calls must outlive the local120-second reservation; this is a lease,
not evidence that the remote request ended. Known authenticated raw technical/
authorization/unconfirmed outcomes allow explicit unchanged retry. A verified
semantic rejection requires a separate correction process and cannot be retried
unchanged here. Any matching response prevents another reservation for that
review. Every retry preserves original JSON/XML/UUID/hash/ICV.

Request headers authenticate **the prior receipt hash actually observed under
lock at reservation**, or its explicit absence. A later receipt cannot rewrite
that snapshot. UTC receipt timestamps are canonical observations, not proof of
ordering: a backward clock adjustment must never discard a complete raw response
or make a previously unknown parent appear known before its child's reservation.
Lease eligibility remains a current local-clock check. Tests reproduce the
former rejection on a backward clock and verify retained late-parent/child
evidence after the fix.

Clearance303 is retained with its exact body and requires an explicit fallback
request before Reporting. The same envelope is sent; no caller URL/endpoint or
automatic fallback is accepted. Reporting retries retain their original303
anchor. Endpoint-aware assessment reuses `native_response`: generic200/208/409
is insufficient;208 needs matching returned clearance XML and409 needs the
documented diagnostic on the frozen standard Production Reporting base.
Returned XML checks are metadata/type checks, not SDK/XAdES/CA verification.

History walks contiguous ordered32-row pages, authenticates parent/fence/
observed-receipt/fallback bindings and checks current attempt READ before reason
and raw-response opening. It is bounded to128 attempts per review; overflow
holds rather than reporting a partial traversal as complete. A matching later
response cannot erase another recorded call without a retained response.
`recorded_delivery_closed` requires a matching contract, no missing recorded
responses and no active review reservation. It establishes neither complete
physical EGS/fleet history nor workstream/renewal readiness.

## Operator display and qualification

Saved delivery-review forms expose only **Inspect Recovery History**. It uses
authenticated GET, current Source/File/page/Unit/attempt READ and one aggregate
translated summary. Refresh does not query/send; stale/dirty/changed routes and
responses cannot show another record's result. English static diagnostics never
echo authorization, XML, private reason or raw authority messages. No cache
status, caller approval flag or UUID alone is interpreted as acceptance.

New24 local cases cover request/receipt shape, purpose domains, empty response,
read-only RPC exposure, translated errors and backward-clock retention. New39
private cases exercise actual reviewed-prefix activation, recovery-review
custody, reservation/final preflight, actual native adapter with intercepted
exchange, raw custody/settlement/assessment and ordinary native generation holds.
They cover Company/device/shared and Sales/POS, official-base409, Standard303/
208 and wrong returned identity, explicit401/503 retry, unknown/late responses,
lost reservation/receipt acknowledgments, settlement failure, current permission/
policy/route/authentication/phase drift, invalid signing key, parent pending work,
semantic rejection, tampered evidence/pointers and conflicting raw responses.
Six synthetic Desk suites include the new20-case English/Arabic inspector.
Final broader selection results and log paths are in STATUS.md.

Initial failures were understood: the fixture needed its metadata adapter rather
than an unbound Frappe proxy; the driver returns an empty tuple as well as a list;
a literal XML-tag substitution had not changed a namespaced fixture. The fixtures
now use explicit metadata/parsed XML and the owner-slot check tests row cardinality
and identity. No admission/privacy guard was relaxed. The later clock test failed
against the first implementation and drove the prior-receipt snapshot correction.

Only fixture-owned temporary MariaDB with `--no-defaults`, TCP disabled and a
private Unix socket ran under mandatory network/site-init denial. No installed
ERP15/16, SDK, dummy Company or authority acceptance is claimed. No live schema,
configuration, source, worker, invoice, counter or credentials were changed.

Remaining work includes adoption by complete legacy-prefix delivery/renewal
reconciliation, correction-family treatment for rejected legacy originals,
normal historical fiscal publication/cancellation, controlled fleet/in-flight
adoption and whole runtime closure. The sender remains internal until those
adoption/operational gates are satisfied. Source financial/signing/QR algorithms
and the original240-case91/117/32 golden remain unchanged.
