# Saved legacy-correction approval and fixed worker — 2026-12-05

Workstream2 remains active. The verified legacy-rejection correction engine now
has a real saved-review Desk action and a distinct durable prepare-only command
consumed by the existing fixed worker. Registration borrows its parent transaction;
it never commits, generates or sends. Qualification uses only private Unix SQL,
synthetic framework/CA data and denied/intercepted transport. No installed ERP,
dummy Company, queue service, authority endpoint or live source was operated.

## Explicit different-origin command

`legacy-correction-v1` binds the saved delivery-review ID, rejected attempt/fence,
actual source/Company/epoch, original actor and approved fiscal projection. Its
`expected_issuance_id` is explicitly NULL: the old original is not a fabricated
native issuance. Other recovery/retry/native-correction kinds retain their exact
existing non-NULL expectations and header contracts. A new explicit cipher domain
and body distinguish this command from ordinary native correction. Existing
cipher formats/bodies are unchanged. The shared nullable journal field
`legacy_delivery_review_id` is checked against the sealed header; all unrelated
attempt/origin index fields must be NULL. Shared index validation handles the
overlapping native/legacy rejection fields without treating them as two aliases.

The saved-action entry accepts only record/attempt/fence IDs. It reopens current
System Manager, Source READ+WRITE, captured page/File/Unit/owner permissions,
verified complete rejection history and the current same-certificate production
epoch before staging. The borrowed parent snapshot repeats admission, and its
before-commit callback checks unchanged fiscal data, chain, policy and current
rights before READY. The queue callback receives only the committed request ID
after parent commit. Rollback removes the staged request and suppresses queueing.
No document, credential, XML, URL, actor override or sending permission is queued.

An identical staged/ready/waiting approval may coalesce through the unique
purpose/source/actor/epoch/fiscal/rejection slot without replacing its header.
Any other open source request, including failed or running work, holds a new
approval. Explicitly retire an unissued failed approval before changing the
approved data. Releasing a failed slot must not strand an older unresolvable
request behind a newly generated original. No automatic retirement/reclaim,
counter reset or status repair occurs.

## Fixed prepare-only execution

The existing worker authenticates committed custody, enabled original actor,
claim/fence and current fiscal source. Its new explicit branch repeats current
preparation policy and calls the same linked correction engine described in
[LEGACY_CORRECTION_LINK.md](LEGACY_CORRECTION_LINK.md). The canonical Sales/POS
builder supplies native preparation; no provider dispatch/sender is called by
this command. Original/head/source-output/link custody retains its atomic commit.
The worker marks `prepared`/COMPLETE and releases the active command slot only
after retained native custody exists. Acceptance stays false. Sending remains
the separate existing native operation with fresh admission.

Duplicate COMPLETE delivery never rebuilds. An interrupted RUNNING worker is
not automatically reclaimed; explicit saved-result reconciliation reopens the
exact legacy rejection/link/native family and current fiscal source. The generic
expected-native-NULL path alone cannot complete this origin if the link is
missing. Only request/audit custody changes during reconciliation. This retained-
evidence check needs no current signing key, phase or rollout grant; the worker's
generation policy is checked separately before any preparation. Source/Company/
capture/link permissions and System Manager are still required. Unissued stopped
requests use the existing explicit fenced retirement, without touching originals,
source outputs, counters or credentials.

## Saved-review interaction and language

**Prepare Legacy Correction Locally** starts an explicit read-only history check.
Only a current verified final rejection without recorded unknown calls reaches
confirmation. The server independently checks the complete conservative history;
the UI result is not a capability. A linked correction is reported explicitly
instead of prompting another approval; this presence is derived only after the
canonical loader authenticates its source/link/native family. It is not inferred
from an unverified UUID and does not change the old rejection into acceptance.

Confirmation states that current saved data will prepare XML in the background
and that nothing is sent. The POST contains only the three saved IDs. One
translated result includes an optional link to the protected request form; only
a canonical UUID may become that fixed local URL. There is no automatic page
refresh, navigation, polling or sending. Busy/stale/dirty/new/changed-route/role
and mismatched-response guards preserve the selected record across GET, dialog
and POST. Arabic applies to display, with English static diagnostic codes in the
system. No raw authority body, private XML or nested error context is echoed.

## Qualification evidence and boundaries

New14 local cases qualify distinct origin/purpose/header/active-slot binding,
native-alias refusal and one translated RPC success/failure. New24 private cases
exercise actual legacy custody/activation, saved approval, real parent callbacks,
fixed worker and linked native engine, with no census/preparation substitute:
Company/device/shared and Sales/POS, rollback, repeated approval, parent and
worker fiscal/policy/role/permission drift, disabled actor, interrupted completion,
explicit linked result reconciliation, missing-link refusal, unissued retirement
before reapproval, and saved reconciliation with disabled rollout/Phase1/invalid
signing key. The new Desk suite has44 English/Arabic synthetic cases, including
cancel, late callbacks, duplicate clicks, existing correction and safe local
request links. Existing native correction, exact retry, submit/collection,
reconciliation/retirement and legacy paths were exercised in broader selections.

The fixture initially lacked an actual `as_dict`-shaped source and declared
source-history search indexes. It now supplies the established native-shaped
adapter and creates those indexes only on its own temporary server. No source,
schema or permission guard was weakened. One initial UI command referenced a
nonexistent filename; the actual combined retirement/reconciliation suite was
located and passed. Final counts/logs and the targeted final retained-policy
recheck are recorded in STATUS.md; scopes overlap and are not unique totals.

Only one nullable journal metadata field and a new explicit command domain were
added. No money/tax/discount/currency/XML/signing/QR algorithm or original
financial240-case91/117/32 golden changed. No installed schema/configuration/
source/service/credentials/invoice/counter or authority endpoint changed.
Independent historical receipts, normal historical fiscal publication/cancellation,
controlled fleet/in-flight adoption and whole runtime closure remain open.
Installed ERP15/16, SDK and fictional-company acceptance retain their separate
authorization gates. Workstream3 is not announced.
