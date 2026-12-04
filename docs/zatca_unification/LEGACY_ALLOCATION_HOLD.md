# Owned legacy allocator pause and resume

Workstream2 development, 2026-12-02. This is a preparatory allocator control,
not an activated legacy-to-native transition or a stopped-fleet attestation.
It exists only in isolated development source and private fixture qualification.

## Scope and prerequisites

The legacy allocator already checks the current locked counter's active flag
before publishing a new ICV. An inactive bit alone, however, cannot establish
who paused the counter, which exact reviewed head was observed, or whether a
later resume is legitimate. In particular, missing pause evidence must not
authorize reactivation, reconstruction or a guessed counter value.

The internal saved-review service now accepts one fixed operation:
`legacy_allocation_operation='pause'` or `'resume'`. It requires an explicitly
identified unchanged review at cursor0 and an already retained, authenticated
legacy Unit observation. It cannot create that observation, supersede the review,
capture/audit history, activate an issuer or accept a caller-approved/drained flag.
There is no new whitelist, form action, worker or transport entry.

The owned service rechecks System Manager, source/Company/counter/File read,
selected credential-owner read/write, exact original XML, current material/route,
source/tail and known counter uniqueness. Counter **write** permission is also
required, and existing hold read permission precedes private hold decryption.
The actual source Company remains separate from a delegated credential Company.
Current material/file/permission problems hold rather than automatically unlock.

For this fixed operation only, the review may inspect a counter with active0.
That inspection grants nothing: the hold store must authenticate the saved pause
and exact current counter/head before any resume. Ordinary legacy review/capture/
audit still requires active1. An orphan inactive row cannot be paused or resumed
as though its missing history were known.

## Durable state and atomic writes

The new development DocType `ZATCA Legacy Allocation Hold` is service-owned,
System Manager read-only, with generic create/edit/delete/rename/import denied.
Record ID and review ID are unique. A nullable unique active-owner slot admits
one current pause per owner/environment. Header and ciphertext fields are hidden,
no-copy, print-hidden Long Text. No keys, tokens or XML are copied into a hold.

The pause header binds the Unit and current review, owner/environment, operational
Company/taxpayer, certificate/key fingerprints, literal legacy unit/counter,
exact positive ICV/PIH, review evidence hash, Unit header hash, actor and UTC time.
`legacy-allocation-pause` and `legacy-allocation-resume` use separate cipher
domains and a fixed body discriminator. Neither format asserts HTTP acceptance,
worker shutdown, complete history, counter retirement or native activation.

A root-only `legacy_allocation_hold_id` reference is added to the development
review Chain as nullable unique hidden read-only Data. It is not a native Unit
link or epoch selector. Its null-to-ID write, pause insert and counter active1
to0 change commit together, with exactly-one-row checks. The review remains
inactive/version0; its immutable reviewed XML/head and Unit origin do not change.
The reference survives explicit supersession in the old closed review.

| Operation | Exact retained state | Counter change |
| --- | --- | --- |
| First pause | PAUSED/version0, unique active-owner slot, immutable pause proof and root reference | active1 to0; position/tail unchanged |
| Pause replay | Authenticate same proof/reference/current head | None; no additional commit |
| First resume | RESUMED/version1, active-owner slot cleared, separate resume proof binding pause header hash | active0 to1; position/tail unchanged |
| Resume replay | Authenticate both proofs and unchanged current reviewed head | None; no additional commit |

The actual counter row is locked and checked for exact type/state/value/company/
unit/purpose/key/tail. No float, maximum inference, source identity rewrite or
zero/genesis initialization is used. Physical table engines, owned range isolation,
nullable reference/storage capacities and unprefixed single-column unique indexes
are checked under transaction metadata locks. Missing schema is a hold; no runtime
DDL or installed migration is attempted.

The same review cannot be paused again after its resume. An explicit fresh review
can later create another hold while the earlier sealed pause/resume remains
immutable. Older-review commands cannot release that later hold. Missing rows,
references, inconsistent active flags/selectors/version, partial resume fields
or invalid custody stop instead of being repaired. The persistent reference also
detects a lost **closed** hold when its counter is legitimately active again.

The owned commit handles uncertain acknowledgment by replaying the exact saved
state. An insert/reference/counter/closure failure rolls back the transaction.
Competing counter or custody locks use the existing NOWAIT review admission.
There is no wait timer, lease timeout, implicit resume or new counter value.

## Deliberate limits before handoff adoption

This changes **allocation availability**, not certificate identity. The current
certificate's counter resumes at the same value; no new CSID is created and the
separate new-CSID ICV1 policy is untouched. No editable first-counter field exists.

The control does not intercept an already generated legacy document or an HTTP
call that passed its checks earlier. Existing recorded-ICV/Debug reads keep their
contract. It does not fence unmanaged signers, old installed workers or generic
administrative/SQL counter changes outside this service. A changed counter is
detected on subsequent control review; this is not a guarantee against such
external mutation. In particular, PAUSED must never be treated as `drain_verified`.

Legacy delivery census/unknown-result treatment, transport/worker fencing, generic
counter lifecycle protection and positive-seed native activation still require
completion. The native readiness report, Root request coordinator and epoch
activation have not been taught to consume this hold as authority to transition.
Complete handoff must authenticate this retained state plus independent current
delivery/fleet evidence; a status string or caller boolean cannot supply it.

The later [native-only runtime policy](NATIVE_ONLY_POLICY.md) can close legacy
production paths explicitly without blocking this owned history/allocator
service. It does not convert an allocation pause into transport/fleet evidence
or change this operation's positive ICV/PIH contract.

The service is intentionally internal while that integration remains incomplete.
No live counter was paused or resumed. Installed ERP15/16, actual dummy-company,
File/PDF/GL/SDK and operational acceptance are separate gates, not fixture passes.

## Qualification

Actual owned SQL/cipher/control tests use synthetic Company/device/linked owners,
Sales/POS tails and exact ICV27 and9007199254740993 on fixture-owned Unix-only
MariaDB. They cover immutable position/origin/head, pause/resume/replay, lost
acknowledgment, rollback, missing or tampered state, current permissions before
private hold access, orphan inactive counters, competing physical counter locks,
closed-proof authentication and a subsequent explicit-review pause. The existing
allocator lock rejects the paused counter and reads the exact restored value.
These are source/fixture tests, not actual installed customers or authority calls.

Final qualification:521 local cases across18 suites in2.33s;677 private cases
across26 suites in194.35s;fixed81 issuer-binding profile20,751 cases in118.46s.
Release log paths are recorded in STATUS.md. An early
private fixture failed to pin `icv._` and reached the framework translation
loader; the compulsory offline guard denied that access. The fixture now uses
an explicit translation double; the application guard was not weakened.
All new field labels and state keys have Arabic catalog entries; retained values
and diagnostic codes remain English. There is no new user-facing flow or JS asset.

No financial arithmetic, XML/signing/QR algorithm, golden reference, service,
working-site schema/configuration/credential, invoice or authority API changed.
The original financial240 classification91/117/32 is preserved. Workstream2
remains active; this component does not announce a transition to workstream3.
