# Saved legacy acceptance reconciliation — 2026-12-07

Workstream2 remains active. **Reconcile Saved Acceptance** on a saved Legacy
Delivery Review now recovers the invoice's existing ZATCA bookkeeping fields from
actual retained recovery response custody. It is an explicit LOCAL operation,
with no sender, scheduler, invoice regeneration or counter transition. This
bundle was developed and tested only in the isolated worktree.

## Evidence and Source admission

The form first inspects current retained history. Only a matching acceptance
with no unresolved attempts or linked native correction offers confirmation.
POST contains only review ID, exact last attempt ID and fence. It accepts no
response body, invoice status, URL, XML, accepted flag or approval declaration.
The server repeats all evidence/permission checks; the browser inspection is
neither an acceptance capability nor a write permission.

The server requires System Manager, current saved Review READ, Source READ/WRITE
and Company READ before opening the independent reviewed original. Existing
[historical publication](HISTORICAL_PUBLICATION.md) must match the full current
reconciled Source profile, original Source/company/unit/UUID/ICV and exact XML.
Its distinct profile does not invent the complete original generation snapshot.
No financial difference or changed unreviewed custom field is approved here.

The current full recovery history is independently authenticated and assessed.
The explicit attempt/fence must still be the latest one. Matched Reporting200/
202 or recognized Production409, Standard Clearance200/208, and the bound303
Reporting fallback follow the existing common response contract. Standard
publication additionally verifies the returned document's time, parties and
financial sections against the original. Unknown, unconfirmed, rejected,
review-required, missing/corrupt, active or incomplete acceptance evidence holds.
No mutable Source label, UUID, generic HTTP200 or old success-log text can replace
the retained receipt. No arbitrary old response is imported into custody.

## One shared fixed bookkeeping write

Native and historical projection use `write_accepted_bookkeeping` in
`native_projection.py`; they do not have separate status SQL implementations.
The primitive grants no acceptance or Source permission: each caller retains
its own authenticated admission. It checks column capacity, conflicting accepted
status and exact already-projected values, then updates only:

- `custom_zatca_status` to the derived English `REPORTED` or `CLEARED`;
- `custom_zatca_full_response` to the exact saved UTF-8 wire body, preserving JSON
  whitespace/order without translation, normalization or truncation.

The fixed update matches name/company/submitted status/UUID/ICV/unit and checks
exact affected-row count. Both the review and Source remain locked until commit;
a competing connection cannot replace either row during the write. No save hook,
accounting operation, financial field, modified timestamp, XML/QR/File, current
credential or counter is written. Historical projection reads back the two
outputs and full reconciled Source profile before commit. A failed comparison,
readback, capacity or permission check rolls back its own write.

The operation requires a clean owned transaction; caller pending work is never
adopted, committed or rolled back. Receipt custody was committed earlier and
cannot be lost when bookkeeping projection fails. Identical explicit local
replay returns updated=false without committing or contacting the authority,
including after a lost commit acknowledgment. It needs no current signing key,
rollout flag, phase setting or old attachment bytes. This recovers bookkeeping
from an existing verified response; it does not authorize another transmission.

## User interaction and qualification limits

The real saved-review form supports English/Arabic, explicit confirmation,
cancel, busy/duplicate confirmation suppression and stale/dirty/changed-role/
changed-route guards. A new accepted response or another attempt cannot silently
change the exact fence approved by the operator. Server errors produce one
translated summary and a static English diagnostic; no XML, raw driver response,
credential or private exception context is displayed. Successful projection
returns the derived status, exact attempt ID and updated boolean.

Qualification uses mandatory external-network/site-init denial and fixture-owned
Unix-only MariaDB. Recovery transport is fully intercepted and the real retained
request/receipt coordinator is used. Synthetic Source/metadata/framework adapters
are not installed ERP15/16 or authentic authority acceptance. A fixture-only
capacity fault temporarily narrows the synthetic column and restores both its
schema and prior bodies; no application migration is performed. Final evidence
and exact test scopes are in [STATUS.md](STATUS.md).

Final five-file local selection:121 passes (12 new input/message boundary cases).
Final four-file private SQL selection:194 passes in218.04s, including59 new actual
reconciliation cases and existing native owned-pipeline/publication/historical
publication regressions. Fixed81 reference profile:20,751 passes in118.71s.
Four actual-asset VM suites:146 synthetic cases, including52 new English/Arabic
confirmation/cancel/duplicate/busy/stale/dirty/role/response cases. Earlier focused
runs overlap; these counts are not additive unique totals. No executable change
followed final qualification.

The original financial240 classification91 identical/117 review/32 blocked is
unchanged. No installed site, schema, credential, service or authority call was
touched. Existing invoices with only mutable historic fields/logs remain
unresolved; this bundle deliberately does not convert them into acceptance.
Independent historical receipt provenance, controlled exact-recovery commands,
fleet/in-flight adoption and whole runtime closure remain open. Installed ERP,
SDK and fictional-company rehearsals keep separate authorization gates. This is
not workstream2 closure or a transition to workstream3.
