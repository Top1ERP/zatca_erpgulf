# Unit-bound renewal settings Company — 2026-12-05

Renewal now resolves its settings Company from authenticated logical-Unit
custody. Current credential ownership is a separate identity. This closes the
local renewal Company-selection and shared-owner custody defects described
below; it does not close workstream2 or enable a legacy renewal request.
Only isolated source/private SQL qualification was performed.

## Before and after

Consider a reviewed Unit whose settings Company is A and whose certificate
owner is Company B, with the same declared VAT. Previously `_load_current`
selected B as its settings Company. A device owner instead supplied its current
`custom_linked_doctype`. Either could silently replace retained A with another
Company's gateway/environment and renewal context. The old encrypted-payload
reader also classified every Company owner as `company`, making the valid
A/B shared binding fail `snapshot_owner` and surface `renewal_material_binding`.

The new `epoch_company.load_epoch_company` first authorizes the current Chain
and Unit, validates the selected Unit/index/owner/environment/epoch relationship,
and opens the exact existing initial or legacy Unit envelope. Company READ
precedes that opening. The retained Company supplies current API settings and
the renewal binding's Company; the actual current owner still supplies its
key, Production authorization and CSR configuration. No Company argument from
the caller, missing-Unit fallback or arbitrary same-VAT substitution is accepted.

`native_renewal._load_current` adopts this resolver for preparation and all
existing pause/review/readiness/exchange/follow-up/activation callers. A local
pause permits inspecting a held chain, but now authenticates its active epoch
directly before opening old material; it does not bypass activation custody.
The resolved API environment must equal the Unit's retained environment.

| Current change | Result |
| --- | --- |
| Shared owner B has another default environment or URL | Continue using settings Company A, with B's exact credential material |
| Device D uses its own credentials and its link changes to another same-VAT Company | The retained A remains the settings Company; ordinary saved device/owner policy is still checked |
| Device D switches to Company credentials | Hold D's old Unit for review rather than silently choose another owner |
| An old delegating device or invoice disappears from a Company-owned Unit | Its authenticated A/B identity can still prepare/pause locally; no old delivery or publication approval follows |
| A's environment no longer matches the Unit | Hold before generating a new key |
| A's settings change during key generation or differ from saved pending custody | Hold; do not rewrite an existing preparation or generate replacement custody |
| Source/owner tax, permission, Unit selector/header/cipher or activation changes | Hold without falling back to owner settings |

For a Company-owned Unit, its managed authenticated Company/owner binding is
the durable lifecycle declaration. Renewal need not depend forever on whichever
old invoice or delegating device first observed it. The source and owner still
need current ordinary permissions and the existing equal-nonempty declared-VAT
check. That declaration is not certificate/CA trust. Device-owned Units retain
the current saved selector checks, so a flag choosing another owner holds.

Current URLs/settings are not archived layout or immutable endpoint policy.
The same retained Company is reloaded for current settings, and the already
existing preparation/preflight binding checks still detect subsequent changes.
Old preparations with a different Company or settings remain review conditions;
this increment does not silently migrate their keys, headers or requests.

## Shared-owner classification

`credential_material.owner_kind_for_binding` centralizes classification from
already validated Company/owner IDs: Company A/A, shared Company A/B, or device.
It supplies no saved-link authorization. Encrypted renewal payload validation,
pending Compliance manifests, pending sample snapshots and root authorization
now use that same classification. The old incorrect Company-only classification
is corrected without relaxing certificate/key/CSR/identity checks. The duplicate
follow-up/sample classifiers are replaced; the root's arbitrary `renewal` kind
becomes the ordinary bound credential kind. Purpose-specific field precedence,
request encoding, signature algorithms and existing envelope formats are not
changed. Affected contexts intentionally use A's settings; incompatible old
pending contexts hold rather than have their bytes rewritten.

The Unit formats/domains are unchanged. Initial and legacy bodies keep their
distinct validators and payloads; the new reader does not invent initial
enrollment evidence for legacy observation. There is no new stored Company
field, caller seed, alias, epoch reset, UI action or configuration mutation.
All prior ledgers, credential aliases and source documents remain intact.

## Qualification and limits

New local cases use real Unit cipher envelopes and synthetic saved-record/
permission/SQL adapters. They exercise both origins, current epoch1/3 selectors,
identity/index/environment/tax/header/cipher drift, permission-before-decryption
and the three owner kinds. They establish the reader/classification contract,
not real successive legacy renewal or installed framework behavior.

New private cases use actual legacy review/Unit/capture/audit/pause/activation
followed by actual local renewal preparation/pause/cancel on fixture-owned
TCP-disabled MariaDB with a private Unix socket. They cover Company/device/
shared owners and Sales/POS, source-vs-owner settings, changed device links,
removed old invoices, current source/owner/Unit/Chain ACL, same-VAT/selector/
environment/cipher drift, pre-key refusal, source change during key creation and
activation authentication before local pause. CA/framework/settings projection
and metadata/amount inputs remain synthetic; no installed tenant is used.

The explicit root-coordinator negative supplies a synthetic saved OTP and then
requires `renewal_activation_legacy_history` before request reservation or the
intercepted transport. No request is sent, and local preparation is not reported
as full renewal. Broader regression separately exercises existing native root,
200/428/follow-up, repeated activation, historical registry and legacy activation
services with intercepted transport only. Final counts/logs are in STATUS.md.

The first private selection exposed five shared-owner `renewal_material_binding`
failures. The retained payload reader's incorrect kind was the cause, not a
missing permission or a reason to weaken cryptographic binding. After adopting
the canonical classifier, the same ten focused cases passed, followed by the
expanded drift/closure cases and final regression. All authority network/site
initialization remains denied by the mandatory offline guard.

Legacy-origin full renewal, old deliveries/unknown results, historical
publication/recovery and controlled fleet/in-flight adoption remain separate
workstream2 work. Existing legacy counter/history closure holds stay in place;
the new resolver does not subtract the seed or fabricate old accepted receipts.
The initial onboarding selector and initial-activation policy are not broadened
into shared-owner renewal shortcuts. Installed ERP15/16, SDK and fictional-
company acceptance still require their separate authorized rehearsals.
No live source/site/database/schema/configuration/service/invoice/counter/
credential or authority endpoint was changed, and no financial/QR/XML/signature
algorithm or golden reference was changed by this increment.
