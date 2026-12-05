# Legacy-origin renewal readers — 2026-12-05

This increment removes two structural reader defects in workstream2. **It does
not close legacy delivery or authorize full legacy-origin renewal.** The real
request/activation census still refuses the preserved legacy counter/history.
Only isolated source/private-SQL qualification is performed.

## Structural defects and adopted changes

`epoch_activation.active_epoch_proof` already distinguished a current reviewed
legacy epoch from a current renewed epoch. But the renewed branch unconditionally
applied the initial-enrollment Unit validator and `egs-unit` cipher domain.
An otherwise correctly retained successor whose stable Unit has the explicit
`LEGACY_REVIEW_V1` origin therefore failed before its own activation reader.

`egs_unit_store.unit_envelope_contract` selects the exact existing initial or
legacy header validator, cipher domain and body. It does not open custody or
grant admission. `epoch_company` reuses it after saved identity checks and still
checks Company READ before decryption. The renewed common admission branch now
uses it too. Initial enrollment/initial activation keep their strict initial
validator: no fake Final receipt, renamed legacy envelope or permissive fallback
is introduced. Both origin formats and domains remain unchanged.

The successor activation reader previously handled only initial and already
renewed immediate parents. It tried to apply the initial seed0 proof and domain
to a retired legacy parent's positive-head proof. That correctly failed but
prevented a complete successor reader even after an independently qualified
future legacy delivery transition.

`legacy_epoch_proof.open_activation` now authenticates the existing retained
positive-head activation without requiring its old active-owner/Unit selector.
It shares the current reader's proof/seed/reason, exact registration/capture/
complete-integrity-audit and paused legacy counter checks. Current issuance
still enters `verify_current`, which requires the active selector and exact
Unit identity/body/header digest and Company binding. A historical read cannot
revive the old issuer or write any state.

`renewal_activation_proof.verify_current` explicitly recognizes a legacy parent
and calls that retained reader. Parent header digest, recorded old head, epoch,
renewal hold, inactive state, certificate/public key and exact shared Unit/header
digest remain bound to the successor. The common Unit-ID/header-digest check
also applies to initial and renewed parents. Unknown/mixed origins are refused;
no origin is inferred from a missing field by trying alternate cipher domains.

## Identity and counter behavior

The stable Unit keeps its original legacy origin and first observation. A later
activated legacy review may have a different record ID; the successor keeps the
Unit ID while recording that actual review as its predecessor. Subsequent epoch3
checks the immediate renewed parent under the same retained Unit identity.

The new CSID still has an internal unissued head0 and first generated ICV1 with
the existing new-CSID PIH policy. The legacy predecessor keeps its positive
ICV/PIH, files, captured prefix, audit, allocation pause and old invoice slots.
The predecessor is not reset to0. This implements the already documented
[CSID epoch policy](CSID_COUNTER_EPOCHS.md); no new regulatory interpretation,
financial amount, XML algorithm, QR/signature rule or Company reset field is
introduced.

## Evidence and limits

Seven new local cases exercise both exact cipher domains, cross-domain refusal,
strict enrollment rejection of legacy headers and unknown/missing/mixed origins.
Existing Company-selection, legacy admission and renewal proof cases remain.

The23 new private cases use actual signed/captured legacy review, owned local
legacy activation, pending CSR/pause and exact synthetic200 response custody/
candidate registration. Six Company/device/shared and Sales/POS cases prove that
the actual activation still refuses `renewal_activation_legacy_history`, without
changing credentials, selectors, heads or candidate state.

The other reader cases **first assert the same real refusal**, then replace only
the delivery census inside a scoped test fixture to construct a sealed successor
using the actual atomic writer. This fixture-only substitution is conspicuously
named/documented and is not a production option, caller flag, proof of remote
acceptance or qualification of complete legacy renewal. It allows exercising the
otherwise unreachable post-transition readers without pretending old delivery
was resolved. Those cases prove:

- Six Company/device/shared and Sales/POS readers retain the positive retired
  prefix and generate a real locally signed native first document with ICV1.
- Epoch3 retains the original legacy Unit and authenticates its immediate renewed
  parent; a superseding-review case keeps distinct Unit/predecessor/successor IDs.
- Nine changes to retained parent proof/review/audit/pause/counter or current
  Unit envelope/selector/header and parent header digest refuse new admission.

The initial private run had6 passes and16 reader-fixture failures. The shared
prefix fixture's generic metadata claimed an optional credential field existed
although its SQL table contained only observed fields. The production physical
column guard correctly refused `native_onboarding_owner_schema`. The fixture now
reflects its real temporary owner columns; no schema was added and no production
guard or legacy-delivery condition was weakened. Focused6/22-case reruns passed
before the final broader selection, which also includes the new supersession case.

All CA, response, ERP metadata/amount and transport inputs remain synthetic.
The fixture-owned temporary MariaDB uses `--no-defaults`, TCP disabled and a
private Unix socket under mandatory offline network/site-init denial. No sender
is invoked. Final explicit local/private/fixed81 results are in STATUS.md.
No installed ERP15/16, official SDK, fictional Company or fleet acceptance is
claimed. No stored envelope, schema, public UI/RPC, setting, golden or live site
changes. Pending/unknown legacy delivery, controlled fleet/in-flight adoption,
full legacy renewal and normal historical fiscal publication remain open.
