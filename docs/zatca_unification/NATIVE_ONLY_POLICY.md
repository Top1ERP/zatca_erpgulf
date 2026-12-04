# Explicit closure of legacy production invoice paths

Workstream2 development, 2026-12-05. This is a source/runtime barrier for a
controlled transition, not operational fleet attestation or legacy activation.
No installed configuration was changed and no authority API was invoked.

## Configuration and compatibility

`zatca_native_only` is a server configuration key, separate from the existing
`zatca_native_dispatch` enablement. It is not a Company field, request argument,
invoice flag, CSR/CSID identity or counter seed. Absence, false and integer0 mean
off. True and integer1 mean on. Explicit strings, empty strings, floats and other
values are invalid; Python truthiness cannot reopen the legacy path. A loader
failure produces a static typed review without private exception context.

The default is off, preserving unmarked owners' current legacy behavior. Native
markers/custody remain persistent and turning either configuration off does not
authorize native documents to fall back to legacy UUID/ICV/HTTP handling.

| Policy | Unmarked enabled Phase2 processing | Registered native processing |
| --- | --- | --- |
| native-only off | Existing legacy selection retained | Existing owned path; native dispatch enablement still required for new work |
| native-only on, native dispatch on | Review required before legacy generation/transport | Existing artifact/activation/attempt/receipt path |
| native-only on, native dispatch off | Review required; no legacy fallback | Unaccepted work holds; verified accepted history remains readable |

The policy applies to **production invoice purpose** in the selected gateway.
It does not select Production/Core instead of Simulation/Sandbox, choose
credentials, disable Compliance samples, or authorize any authority endpoint.
CSID/OTP/Compliance operations retain their separate purpose/route contracts.

## Adopted runtime boundaries

The saved-source provider no longer returns legacy selection for an unmarked,
enabled Phase2 issuer when the explicit policy is on. It reloads/authorizes the
saved source and Company before deciding. Missing native metadata also holds;
the previous missing-schema fast path cannot bypass the policy. There is no
automatic enrollment, genesis inference, import or credential replacement.

All six fixed generators therefore stop before their metadata/identity writers.
The four pre-signed adapters and their four wrappers use the same selection
before private attachment/body reads. A retained/uploaded XML, UUID or ICV does
not substitute for native ownership. Submitted caller objects remain hints;
the actual saved source controls selection.

The shared production guard also covers UUID/ICV preparation, the recorded-ICV
shortcut, payload capture before legacy File/batch/queue side effects, and the
last pre-HTTP confirmation. It is checked against the current runtime's loaded
configuration, including when enabled after an execution scope began. The four
primary reporting/clearance functions and four secondary reporting functions
cannot skip the capture boundary to obtain legacy sending permission. No new
SQL query, transaction/commit, lock, timer or lease is introduced by this policy.

An actual owned preparation ticket continues only to the existing bound-payload
handoff. Its dispatcher still needs the durable original, authenticated active
epoch, current access, delivery policy and committed fenced attempt before its
native transport. The setting is not a replacement for any of those checks.

Phase1/disabled unmarked Company selection keeps its local path. Read-only legacy
publication does not require migration. Debug metadata/ICV reads remain local,
and explicit generator Compliance dispatch/purpose is separate from production.
The existing fiscal validators and source permissions still apply in those paths.
The public review uses one translated display and static English diagnostic;
its actual Arabic catalog entry is verified. Low-level internal errors retain
the typed English contract and do not expose configuration exceptions.

## What remains necessary for actual handoff

This setting must not be used as evidence that all old processes loaded this
code/configuration, that an earlier HTTP call completed, or that external signers
stopped. A request already beyond its last check is not revoked. It does not
change or authenticate legacy delivery history, generic counter edits, unknown
outcomes, retirement, positive-seed activation or a renewal drain. No readiness
or activation code consumes this flag as `drain_verified` or caller approval.

Future installed adoption must separately verify the controlled worker/code/
configuration fleet and pending deliveries, retain the exact reviewed historical
head, then use an owned transition. The legacy allocator pause/resume service
remains usable for local review/control while these production paths are closed;
that does not make its allocation pause a transport/drain capability.

Source proof is not installed ERP15/16, actual dummy-company or operational
acceptance. Those rehearsals remain separately authorized gates. No working
site/schema/configuration/service/credential/counter/invoice was changed here.
There is deliberately no deployment or configuration-changing command in this
increment, and no new form/RPC/hook or UI button was added.

## Qualification scope

The local source selection covers explicit/default/invalid/unavailable config,
missing schema and registration, all six generator facades, all eight pre-signed
entrypoints, primary reporting/clearance and secondary reporting boundaries,
recorded UUID/ICV, actual Debug metadata, separate Compliance dispatch/ICV,
late policy enablement, read-only publication and actual Arabic aggregation.

Private fixture-owned Unix-only MariaDB tests exercise all six entries across
their supported Company/device/linked owners. Positive22 cases cover simplified
documents across those entries and standard/303 fallback through the two primary
generators. The four secondary generators are B2C-specific; this component does
not add standard-invoice support to them. Negative32 cases remove the fixture's
synthetic registration/Unit and test truly unregistered saved owners both with
and without previously recorded UUID/ICV, without build/HTTP/source writes.

Additional32 cases prepare under Batches/Background then dispatch the exact
retained XML/UUID/hash manually or on schedule, without rebuilding or advancing
the head again. Synthetic metadata, framework/CA/activation and intercepted
transport inputs do not certify ERP financial builders or SDK acceptance.
Another private case rechecks legacy history/Unit binding and allocator pause/
resume while native-only mode is on, with no production invoice send.

The first tests assumed a nonexistent fixture `kind` attribute and secondary
clearance functions, and reused unresolved QR links in primary-API cases. They
now use the actual selected owner, supported routes and a valid synthetic QR
state. The initial fixed81 run exposed an old branch fixture with unbound Frappe
configuration; it now explicitly supplies an empty configuration. No application
guard was weakened and no Frappe site was initialized to satisfy these tests.
Final counts/logs and overlap limits are recorded in STATUS.md.

Final local selection:2844 cases/24 suites in14.73s;fixed81 profile20,751 cases
in124.93s. The30-suite private selection passed1977 cases in222.07s before the
static loader-error wrapper and additional32 retained-policy cases. The final
native-only/legacy-control selection passed128 cases in40.76s on the complete
source. These private selections overlap and are not additive unique counts.

No amount, tax selection, currency, XML/QR/signature algorithm or golden reference
changed. Original financial240 classification91/117/32 remains unchanged. Complete
legacy/fleet/publication/runtime closure is open; workstream2 is still active.
