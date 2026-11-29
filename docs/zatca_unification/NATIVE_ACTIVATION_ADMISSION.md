# Required activation at every native issuing admission

Workstream2 development,2026-11-29. This closes the flat-registration exception
left by aca9cfe. Development and qualification remain in the isolated worktree;
no working source/site/schema/service or authority endpoint is changed.

## Runtime contract

The common `DispatchStore._require_active` floor now requires an authenticated
logical unit and its current first-epoch activation. An absent unit always raises
`epoch_activation_unit_missing`, including when all chain mapping/proof fields
are also empty. Erasing both sides of a mapping cannot restore the previous flat
admission path. This applies to NEW_EGS and LEGACY_REVIEWED registrations alike.
A mutable active flag or owner slot is insufficient evidence in either case.

Active lookup, generation and attempt reservation call that same floor. Opening
a recorded chain for historical custody is still permitted, but passing its lock
to generation/reservation does not bypass activation. The initial-activation
service uses the same total proof contract for replay; there is no `None` success.
No automatic unit reconstruction, legacy adoption or counter reset is introduced.

Historical original/receipt readers remain independent of current activation.
They retain the original bytes and chain position for later evidence/review.
Unmarked legacy routing and Phase1 paths are unchanged; a native-marked owner
does not fall back to them when activation is absent. A future installed rollout
must review native registrations created by earlier development versions rather
than activating them through SQL or copying these test fixtures.

## Fixture and integration coverage

The shared private repository fixture now retains authenticated synthetic unit
and activation envelopes using the production codecs. Provider and owned-pipeline
fixtures bind their final saved owner and certificate before sealing. They derive
the same fixture storage key as the real owned worker. Their source builders and
HTTP remain doubles; this does not fabricate a real CA enrollment or installed
activation. The separate initial-activation suite continues to exercise the
actual service with synthetic retained initial requests/responses.

Each simulated issuer now has distinct certificate material. Reusing one module
certificate for independent simulated owners correctly violates the global
certificate-epoch unique index; qualification fixes the fixture rather than
weakening that production constraint. The repository fixture uses distinct opaque
synthetic certificate fingerprints, while signing integration generates distinct
ephemeral certificate/key pairs per case.

New refusal coverage consists of:

- Six repository cases: both registration kinds, each through active lookup,
  recorded-chain generation and recorded-chain attempt reservation. Each first
  stores an original, removes all unit/mapping/proof metadata, and proves refusal
  without a new attempt or changed head. The old exact original remains readable.
- Twenty provider cases: the six existing generator entries, supported Company/
  device routes and Live/Batches modes. Missing unit plus empty mapping metadata
  fails before building XML, allocating ICV, changing source UUID or mocked HTTP.

Positive shared-fixture consumers now exercise the actual proof reader during
generation/reservation, including existing XML and publication/handoff services.
This qualifies those integration boundaries; it does not establish financial
parity of the stub UBL builder or authentic SDK/installed ERP behavior.

## Qualification and remaining scope

The focused private selection passed112 cases across3 suites in10.25s:
`/tmp/zatca-axis2-required-activation-private-focused.log`.
The local selection passed330 cases across11 suites in2.17s:
`/tmp/zatca-axis2-required-activation-local-release.log`.
The affected private release selection passed807 cases across27 suites in104.26s:
`/tmp/zatca-axis2-required-activation-private-release.log`. It covers initial
enrollment/activation, repository and six provider entries, owned Sales/POS,
existing XML, publication/print/preview/parties, submission/draft/collection
handoff, intent reconciliation/retirement, lifecycle/recovery/retry/correction/
late evidence/origin, and renewal preparation/pause/exchange/readiness. The
focused112 and earlier bundle selections overlap; do not sum those totals.
The first focused run exposed fixture certificate reuse, the wrong fixture key,
and two incorrect test expectations/schema references; these were corrected
without relaxing runtime proof validation or production uniqueness.

No new DocType, source field, API sender, queue or translation is required. Existing
provider messages aggregate and translate the refusal. Financial/golden inputs
and the original240 characterization91/117/32 remain unchanged. Fixed81 and the
whole manifest were not run for this bundle. Workstream2 remains open for later
epochs, renewal coordinator/Compliance/Final adoption, broader legacy/fleet and
publication closure, and the complete runtime matrix. Installed15/16, authentic
SDK and real dummy-company/pilot rehearsals retain their separate gates.
