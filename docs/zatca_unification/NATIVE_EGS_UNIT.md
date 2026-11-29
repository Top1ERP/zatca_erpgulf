# Stable logical EGS and the first CSID ledger

Workstream2 development,2026-11-29. The actual native initial-enrollment service
now retains a stable logical unit and its first CSID epoch in the same transaction
as Final credential projection. Both remain inactive at FINAL_READY. This is the
first concrete parent/epoch relationship, not renewal activation or a complete
implementation of successive CSID epochs. No working site/schema, worker,
invoice/counter or authority API was touched.
The later reviewed first-epoch activation is described in
[INITIAL_EPOCH_ACTIVATION.md](INITIAL_EPOCH_ACTIVATION.md). Final admission itself
continues to leave the mapped unit inactive.
The first inactive successor from a verified renewal200 is now retained by
[NATIVE_RENEWAL_EPOCH.md](NATIVE_RENEWAL_EPOCH.md), using the same logical unit.
This does not switch the selector, seed a renewal PIH or activate that successor.

## Identity and ownership

`ZATCA EGS Unit` is a separate service-owned record. Its opaque ID initially
equals the first chain's UUID, but these are different entities/tables: later
epochs must retain the unit ID while receiving their own chain identity. The
unit does not derive its ID from a certificate, secret, auth spelling or human
invoice number. Owner/environment and declared environment/VAT/full EGS serial
have unique slots. Company-key delegates retain their actual selected owner;
they do not create an independent unit by copying the same credentials.

The initial authenticated unit header binds owner/type/name, routing Company,
environment, taxpayer, declared identity hash, first chain, certificate/public-key
fingerprints, CSR-intent digest, exact Final attempt/receipt-header digest and
registrar/UTC. A separate `egs-unit` cipher domain seals a typed constant body.
No private key, OTP, auth, raw certificate or remote requestID is copied into this
record. Existing encrypted request/response custody remains the source of truth.
The unit's generic insert/save/delete/rename/import paths are denied by the common
service-owned controller; all declared fields are read-only.

The chain now has four optional metadata fields:

| Field | Meaning |
| --- | --- |
| native_unit_id | Stable logical parent; several future CSID epochs can reference it |
| epoch_number | CSID ledger ordinal, currently1; independent of invoice ICV |
| previous_epoch_chain | NULL for this first epoch; a later transition must retain its predecessor |
| epoch_certificate_key | Unique hash of environment and certificate DER fingerprint; independent of auth/secret spelling |

The certificate slot is independent of owner names, preventing one certificate
from silently becoming two separately numbered native ledgers. Original v1
chain/artifact/receipt header formats and CHAIN_FIELDS are unchanged. Neither
the old chain's declared-EGS uniqueness constraint nor its initial-onboarding
owner slot was relaxed; renewal must deliberately handle them in its own future
epoch transition instead of reusing initial enrollment as a shortcut.

## Atomic Final admission and recovery

The existing coordinator first verifies its retained Compliance and Final
responses, CSR/key/taxpayer/serial, current saved owner/Company permissions,
configuration and route. After staging Final projection and FINAL_READY, the
same owned transaction retains the unit and chain relationship. The unit store
rechecks the exact saved Final attempt/receipt and the inactive zero-generated
chain before linking it. A failure rolls back owner projection, Final admission,
unit insertion and both linkage fields together. The previously committed exact
response stays available; recovery does not issue another certificate.

Replay authenticates the saved unit, indexed fields and every chain link. A lost
commit acknowledgment recovers the same unit/epoch. Missing unit, erased links,
wrong ordinal/certificate slot, orphan predecessor or corrupt envelope holds;
pressing Final again cannot rebuild missing history. All tables must be InnoDB,
with metadata locks before engine checks; required exact unique indexes and
physical column types/capacities are checked. The epoch field accepts a fresh
SQL NULL or Frappe's optional-Int zero before setting1. ICV remains text0 and
PIH/genesis/tail remain untouched. Linking advances the chain revision.

Owner/Company storage is checked on every initial source load, and the shared
certificate store checks chain/request engines before request or receipt writes.
Before a new Final reservation, unit storage/indexes are also checked. All
participating engines are checked again before owner projection; detecting a
MyISAM owner only after an UPDATE could not roll that write back. A unit-engine
change during the synthetic transport is separately tested: the exact response
remains retained and owner projection holds until storage is restored.

```mermaid
flowchart LR
  A[Retained verified Final response] --> B[One owned admission transaction]
  B --> C[Final credentials on saved owner]
  B --> D[Stable EGS Unit plus first epoch mapping]
  C --> E[FINAL_READY, inactive, last ICV 0]
  D --> E
  E -. Separate reviewed activation .-> F[Active first epoch]
  F -. Normal existing allocator .-> G[First generated document ICV 1]
```

This mapping bundle added no activation action, current-unit epoch selector,
renewal credential switch or invoice generation. The subsequent activation
service is linked above. A first mapping is not whole-worker drain, remote
CA/revocation trust or permission to restart an old sequence. The policy remains
[CSID_COUNTER_EPOCHS.md](CSID_COUNTER_EPOCHS.md); renewal's first-PIH rule is still
an explicit unresolved requirement.

## Source metadata and qualification

This is the ninth service DocType/eighth custody table. Cold namespace setup now
includes unit records in its orphan census. Metadata/controller/private fixture
DDL and Arabic field labels were updated; no install, migrate, site key/config,
service or live source change was performed.

- 162 local cases across7 suites passed in0.94s:
  `/tmp/zatca-axis2-egs-unit-local-release.log`.
- 221 private SQL cases across8 suites passed in26.96s:
  `/tmp/zatca-axis2-egs-unit-private-release.log`.

New suites contain9 local/23 private cases. Company/device enrollment, exact
replay, lost commit acknowledgment, atomic mapping failure/recovery, partial
mapping loss, optional-Int zero and nontransactional storage are covered. The
existing enrollment, initial CSR, storage setup, renewal, pause, exchange and
readiness selections also passed. Earlier109 local/46 focused private cases
overlap; they are not additive release totals. Manifest262 local/97 private,
not run in full; fixed81 was not rerun. Financial/golden references and original
240 characterization91 identical/117 review/32 blocked are unchanged.
Two older engine-fault expectations were adjusted for the shared store's new
earlier refusal code. Exact refusal and no-write assertions remain required.

CA/HTTP and framework inputs are synthetic; the mapping does not qualify an
installed ERP15/16 migration, trusted SDK/CA, activation, GL/File/PDF or an actual
dummy-company rehearsal. Complete native/legacy fleet fencing, renewal sending/
Compliance/Final adoption, subsequent immutable epochs, reviewed activation and
the whole runtime matrix remain workstream2 tasks. Later acceptance gates keep
their separate authorization; this bundle does not open workstream3.
