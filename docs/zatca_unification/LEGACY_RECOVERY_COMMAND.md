# Committed exact legacy recovery commands — 2026-12-12

Workstream2 remains active. **Queue Exact Legacy Recovery** now registers an
explicit initial, exact retry or303 fallback command in the existing Submission
Intent outbox. The existing fixed worker adopts the actual legacy reservation,
preflight, exact request transport, raw-response custody and settlement engine.
No parallel queue, table, invoice generator, signer or counter is introduced.
All qualification intercepts transport; no authority endpoint or live site was
used. Installing/activating this code on any site remains separately gated.

## Explicit approval and parent commit

The saved-review form inspects current recovery metadata, then explains that the
background operation sends the saved original once. No request is registered on
refresh, inspection or cancel. POST sends only saved review ID, one fixed command
kind and the exact prior attempt/fence when applicable. It accepts no document,
XML, credentials, URL, actor, method, response or accepted/approved flag.

The three distinct immutable origins are `legacy-recovery-v1`, `legacy-retry-v1`
and `legacy-fallback-v1`. They use a separate authenticated intent domain/body,
the existing legacy-review/prior-attempt index columns, and expected native
issuance=None. They never impersonate a native original. Their actor, Company,
active epoch, full Source fiscal profile, original review and exact chosen prior
attempt/fence participate in the immutable header/active slot.

Registration first authorizes System Manager, Source READ/WRITE, Company,
archive/page/File/Unit and owner access under an owned read. It checks active
same-certificate Phase2 authentication and repeats the existing canonical
Sales/POS financial comparison. Different/blocked current financial data cannot
approve delivery of a different original. The compared full Source digest is
then pinned to the borrowed parent writer. That writer stages no transport and
owns no commit/rollback. Before commit it repeats Source/policy/history/issuer
admission and requires the same reviewed fiscal digest. A changed Source needs
fresh approval; current financial masters never regenerate an issued payload.

Only successful parent commit makes the request READY and enqueues its opaque
ID. Rollback removes the stage and cancels queue registration. Identical current
STAGED/READY/WAITING approval may coalesce; unrelated open work must be reviewed
and explicitly retired if provably unstarted. There is no actor upgrade or
automatic replacement of an unknown command.

## One reserved call per command

The worker claims the authenticated request as its original enabled actor.
Current Source, permissions, policy, selected credential epoch and exact prior
attempt are checked again. The entire command-header digest and ID form the
fixed reason passed to the existing recovery engine. That existing encrypted
reason capsule and its authenticated SHA bind the actual request/receipt to
this command without altering the older recovery header/cipher contracts.
A different successful call cannot complete a command with no matching attempt.

Current worker fence and full Source digest are rechecked under the actual
reservation and preflight locks. Request custody commits before transport and
all DB locks are released before the intercepted exchange. Re-signing,
regeneration, UUID replacement, ICV/PIH advancement and Source status projection
are absent from this command. Raw receipts commit before local settlement.

An initial command requires no prior call. A retry requires the exact last
attempt/fence and the existing retryable-response or expired unknown-lease
policy. A303 requires a separate explicit fallback command. A recorded match
holds further attempts, including a match with other unresolved history. No
lease expiry proves process death and no unknown call is automatically replayed.

An explicit child may refer to a still-RUNNING/REVIEW parent's exact reserved
attempt after the existing eligibility checks. The old command, its active slot,
unknown receipt and fence remain retained. Late old receipts cannot erase the
child or release its hold. The complete historical delivery census remains the
authority for unresolved history, not a command's terminal state.

## Completion, local recovery and retirement

```mermaid
flowchart LR
    A[Explicit approval] --> B[STAGED]
    B -->|Parent commit| C[READY]
    C -->|Saved enabled actor| D[RUNNING]
    D --> E[Committed reservation]
    E --> F[Exact saved request]
    F --> G[Committed raw response]
    G --> H[Local settlement]
    H --> I[Complete: accepted or response recorded]
    D -->|Stopped or uncertain| J[REVIEW or RUNNING]
    J -->|Explicit review of a present response| H
    J -.->|Eligible explicit child; preserve old attempt| A
```

SUCCESS requires a matched latest response and closed recorded history. A
settled exact response such as303/401/503/rejection can instead complete the
transport operation as RECORDED, accepted=false. The request keeps the static
English `legacy_response_recorded` result code. The translated form explicitly
states that completing recovery does not itself confirm invoice acceptance.
This frees the operation slot for an eligible separately approved next action,
without erasing a failed response or manufacturing acceptance.

RUNNING/REVIEW are never automatically reclaimed. The existing **Reconcile Saved
Result** operator action can verify this command's own exact saved response,
settle its remaining local hold and complete the request without HTTP. A
distinct authenticated legacy resolution capsule binds command/header/claim,
legacy review, response attempt/outcome, original XML digest and acceptance.
It is not a fake native issuance ID or the generic expected=None shortcut.
Current Source/permissions and full approved fiscal digest remain mandatory;
current signing keys/phase/rollout are unnecessary for this local evidence read.

**Retire Unstarted Recovery Request** can revoke an unstarted READY or stopped
claim even after the approved Source changes. It grants no new execution or
acceptance and leaves the captured invoice and prior attempts intact. An
authenticated reservation belonging to this command blocks retirement. A
revoked worker cannot resume and reserve; reserve/retire share Source locks and
the persistent claim fence. No invoice or counter is deleted or rewound.

## Qualification and remaining release scope

Tests use the actual owned legacy activation/capture, parent callbacks, intent
worker, reservation, raw custody, local resolution and retirement services over
fixture-owned Unix-only MariaDB. External network/site initialization is denied.
Synthetic Source/framework/CA/clock data and intercepted responses do not prove
installed ERP15/16, SDK, real queue service or authority acceptance. Final test
scopes and logs are recorded in [STATUS.md](STATUS.md).

Final nine-suite local selection:271 passed in0.93s (20 new command-contract
cases). Final seven-suite fixture-owned SQL selection:251 passed in123.82s,
including33 new command cases plus outbox, collection, legacy correction,
retirement, saved-result and recovery regressions. Fixed81 reference profile:
20,751 passed in117.37s. Six actual-asset VM suites:234 synthetic cases, including
48 new queued-recovery cases and four added recovery-retirement/acceptance-note
cases. These selections overlap; counts are not additive unique totals.
No executable change followed final Python/SQL and actual-asset qualification.

The original financial240 classification91 identical/117 review/32 blocked is
unchanged. No old mutable success log is imported as trustworthy receipt
provenance. Direct legacy adapters, complete fleet/in-flight drain, whole runtime
adoption and independently attested historical receipt scope remain open.
Installed ERP, SDK and fictional-company rehearsals keep separate authorization
gates. Workstream2 is not closed; workstream3 is not announced.
