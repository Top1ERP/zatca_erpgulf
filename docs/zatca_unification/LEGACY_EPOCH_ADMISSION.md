# Same-certificate positive-head admission — 2026-12-05

Subsequent source work adds the actual internal owned writer and refresh/replay
qualification: [LEGACY_EPOCH_ACTIVATION.md](LEGACY_EPOCH_ACTIVATION.md). The reader
increment's synthetic-fixture evidence below remains separate; its references
to the missing writer describe that earlier stage, not the current source.

This increment implements the common native **reader** for a reviewed legacy
epoch. It does not implement its activation writer, expose an action or permit
an installed handoff. Workstream2 remains active. All qualification is offline;
no installed source, site, schema, counter or authority endpoint is changed.

## Counter policy and scope

A genuinely new or renewed CSID starts its first generated document at ICV1,
as explicitly clarified by the [Fatoora developer community](https://zatca1.discourse.group/t/invoice-counter-value-reset/659/5).
The [per-CSID sequence clarification](https://zatca1.discourse.group/t/onboarding-an-egs-multiple-times/6151)
also distinguishes this counter from an invoice number. This was rechecked on
2026-12-05. Initial/new-CSID activation retains an internal pre-issuance head0;
this increment does not change it or the separate renewal policy.

Continuing the **same certificate** from an older writer is a different case.
`PRESERVE_REVIEWED_HEAD_V1` binds a positive reviewed ICV/PIH to the exact same
certificate/key/owner/environment. The next local document is head+1, rather
than silently creating another ICV1 sequence under that certificate. This is
the implementation's continuity policy; it is not a new-CSID reset exception.
No editable first-counter field or caller seed is introduced.

## Common admission reader

`active_epoch_proof` now dispatches `LEGACY_REVIEWED` to `legacy_epoch_proof`.
That module authenticates the distinct `LEGACY_REVIEW_V1` Unit origin and a
separate `egs-legacy-activation` envelope. It cannot consume an initial Final
receipt proof or a renewed-CSID proof as legacy activation. Unit and current
review identifiers may differ; their retained identity/selector bindings must
still match. No initial enrollment or authority receipt is synthesized.

The activation header binds the positive seed and the exact registration,
capture head, completed V2 integrity audit and allocation-pause header digests.
The reader checks their encrypted custody, current Unit selector, certificate
epoch, owner slot and chain version. It authenticates the pause's indexed state
and verifies that the historical counter remains inactive at its frozen ICV,
tail source, Company, raw issuing unit and Production environment. A resumed,
advanced, missing or tampered historical counter cannot admit new work.

The completed-audit contract is shared with the existing audit validator.
Declaration-only V1, partial traversal, wrong review/capture, gaps, changed
sources, invalid digest/signature observations and unavailable XML cannot
support this proof. Existing application-compatible rehashed ECDSA observations
remain explicitly identified. This does not certify XAdES, QR, a trusted CA,
revocation status, the official SDK or remote delivery.

After native generation advances the new chain, the proof's original positive
seed stays immutable. Existing atomic preparation already increments the current
head and retains the exact artifact; no allocator arithmetic is replaced. Reads
of accepted historical artifacts remain separate from issuing admission. The
reader introduces no SQL writes, commits, imports, transport or credential change.

## Qualification and limits

The private fixture uses actual legacy review, inactive Unit observation,
immutable history capture, backward V2 audit and allocation pause services on
a fixture-owned TCP-disabled MariaDB with a private Unix socket. It then supplies
an explicitly **synthetic activation capsule** using fixture SQL. There is no
application coordinator that currently produces that activation.

Positive cases cross Company/device/linked owners, Sales/POS and prefix lengths
1/27. Actual native preparation continues at2/28 then3/29 with the corresponding
PIH. Exact replay preserves the head. Actual attempt reservation can reserve the
earlier retained original after a later original was prepared. Neither operation
is treated as accepted, and no transport is invoked. The frozen old counter and
old source UUID/ICV/unit slots remain unchanged. Negative cases alter actual
pause/counter/audit/capture/Unit/proof/review storage and require typed refusal
without an original or commit. Private superseded-review activation is not
claimed; only its distinct-ID header syntax is locally qualified here.

The generic native test builder's compact XML expanded namespaces after its
declared digest was computed. The actual integrity audit correctly refused it.
The synthetic prefix now uses the existing automatic signer's established hash
stabilization, explicitly bound to the current Production credential snapshot.
No production signing algorithm or audit guard was relaxed. This synthetic
metadata/amount builder does not qualify ordinary ERP financial builders. A
later test failure was an expected-error assertion: empty headers are rejected
by the canonical decoder before the higher-level binding checks. Expectations
now assert that earlier typed refusal.

Local complete-audit negatives separately verify V1/partial/broken/rotated/
genesis/digest/signature/unavailable/profile/time/review/head/count refusal.
Their pure check returns no acceptance or activation capability and writes
nothing. Exact final regression counts and log paths are in STATUS.md.

## Remaining actual handoff

The reader is not a cutover capability. The owned activation writer must still
refresh current source/File/credential/inventory permissions and evidence,
authenticate the paused counter and complete saved prefix, account for pending
legacy deliveries/unknown results and scheduling work, and atomically retain
the real proof plus Unit/chain/owner selectors with replay/uncertain-commit
recovery. Saved integrity reports and `zatca_native_only` configuration do not
establish that every old or external worker stopped or that in-flight HTTP ended.
Controlled fleet adoption and installed/dummy-company acceptance remain gates.

Legacy-origin renewal remains held by the existing counter/history census and
its distinct Unit-origin contract. This increment does not subtract the seed
from a native count to declare old history delivered, or enable renewal through
an unverified prefix. The writer, renewal adoption, linked-owner SourceCompany
routing and whole publication/runtime matrix remain workstream2 work. Installed
ERP15/16, SDK and fictional-company rehearsals are not supplied by these tests.
