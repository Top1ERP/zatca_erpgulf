# Reconciled historical fiscal publication — 2026-12-07

Workstream2 remains active. Captured legacy invoices can now enter the ordinary
Sales/POS preview, before-print hook, XML download and PDF export after explicit
Source reconciliation. This implements the actual publication consumers; the
financial inspector alone remains nonpublishing. No installed schema, tenant,
service or authority endpoint was changed or contacted.

## Explicit local review and retained copy

**Review Historical Print Source** on a saved Legacy Delivery Review accepts
only its identifier and an operator reason. Admission requires System Manager,
current Source READ/WRITE, Company, archive root/page/File and Unit/owner access,
the actual authenticated capture and existing local-integrity checks. Financial
comparison runs again in the same owned, locked transaction using the canonical
Sales/POS builders; an earlier browser comparison cannot authorize publication.
Only IDENTICAL or VALUE_EQUIVALENT is admitted. Changed amounts, line structure,
tax groups, currency, allowances or advance references remain held.

The new protected **ZATCA Legacy Publication** stores an independent exact XML
copy and reason in authenticated private custody. Its header binds the original
delivery/capture identity, raw legacy unit, UUID/ICV, exact XML digest, current
full Source profile and financial-value digest. It does not assert acceptance.
The profile is explicitly `CURRENT_RECONCILED_LEGACY_SOURCE_V1`, not evidence of
the complete Source as it existed when the old XML was originally generated.
No partial-source projection, approved flag or forged Source status substitutes
for this admission.

The operator prompt explains that the retained copy becomes available through
ordinary invoice readers. Operator reasons, archive groups and raw response logs
are not exposed. The independent copy survives loss of the old attachment bytes,
changed current credentials and changed phase settings. Before the initial
review, current archive permissions remain mandatory.

Each explicit change of reviewed Source/reason appends a version, preserving
prior reviews. The parent head is updated by compare-and-swap in the same owned
transaction. The authenticated tip commits the predecessor-header digest chain,
bounded to64 revisions. Identical replay reuses the saved version, including
after a lost commit acknowledgment. A failed head update rolls back the copy;
the service never commits or rolls back another caller's pending transaction.

## Ordinary consumers and current permissions

The existing publication adapter selects either native issuance custody or the
reviewed historical copy and returns the same artifact contract. There is no
second QR generator, financial calculator, signing flow or PDF implementation.
The retained QR is rendered verbatim. Source/Company READ is checked before
private publication custody; PDF additionally requires actual Source PRINT.
Archive/operator-record privileges are not required for an authorized invoice
reader after the operator has explicitly retained the independent print copy.

The existing frozen-party overlay is transient: issued seller/buyer values and
QR affect only the print document, never saved Source fields or master records.
Current full Source fiscal/custom-field changes hold publication until explicit
reconciliation creates another review. The established native collection-state
exceptions remain unchanged; fabricated render balances still fail. Original
XML diagnosis remains accessible with the current review identifier after a
financial edit or rejection, without granting normal fiscal printing.

The normal form checks the raw unit, invoice UUID/ICV and saved modified value
before placing the historical QR beside its current fields. Dirty, stale or
mismatched forms request save/reload instead. Existing XML/PDF actions reuse the
same protected endpoints and current publication identifier. XML download does
not construct a QR image. PDF rechecks Source, permissions, review identifier,
render profile and selected XML after rendering, then embeds exactly those bytes
in memory. No File is written. PDF/A and installed print-engine/template
acceptance are separate gates; a synthetic renderer is not that acceptance.

## Receipt-derived publication, never an acceptance toggle

Every normal read reassesses the exact saved recovery attempts and receipts with
their parent/fence/fallback/endpoint bindings. Current invoice status, UUID,
HTTP200 alone or a historical review result is insufficient. The explicit local
review always returns `accepted=false` because the action itself is no receipt.

- Simplified originals with no attempt remain generated/pending. Technical or
  unresolved delivery does not invent acceptance or regenerate the XML.
- Matched Reporting200/202 or the recognized Production409 diagnostic can
  establish derived Reporting acceptance only with closed matching history.
- Standard invoices require retained matching Clearance200/208 returned XML, or
  the exact bound303-to-Reporting fallback. Returned document time, parties and
  financial values/structure must match the original before publication.
- Validation rejection, unconfirmed or review-required responses hold normal
  publication. A later nonmatching response cannot erase an earlier match.
  Diagnostic original download remains distinct from fiscal print admission.

No old mutable log is imported as trustworthy receipt evidence. This bundle
does not add a public recovery sender, project historical acceptance to Source
status, attest a stopped fleet or solve pending in-flight provider calls.

## Qualification and remaining scope

Qualification uses mandatory external-network/site-init denial and temporary
fixture-owned MariaDB with TCP disabled. Request/response calls are intercepted
inside the actual recovery coordinator after committed reservation and before
raw receipt custody/settlement. Source/metadata/framework financial adapters are
synthetic, including the full native-shaped Source profile; they are not an
installed ERP15/16 lifecycle claim. PDF attachment uses real pikepdf with a
synthetic renderer. Final evidence is recorded in [STATUS.md](STATUS.md).

Final qualification: ten local suites440 passes, the fixed81-file profile20,751
passes, and two affected private-SQL files114 passes (74 new publication cases
and40 existing delivery-review cases). The preceding broad private selection
also passed253 cases in six unchanged native publication/PDF, recovery,
financial comparison, correction and census suites. Its three misplaced new
mock assertions and one stale existing refusal-code assertion were corrected
in the affected selection; the broad run itself is not relabelled all-green.
Four actual-asset JS VM suites passed290 synthetic cases. Counts overlap and
are not unique totals. Earlier57/64-case focused passes are superseded by the
expanded74-case publication selection.

The original financial240 classification remains91 identical/117 review/32
blocked; no financial golden or arithmetic was changed. A historical invoice
whose current canonical finances fall in the different/blocked group is held,
even if its old receipt accepted it. Resolving those differences is explicit
financial-policy work, not permission to approve them with a reason or status.

Independent historical receipt reconciliation, controlled legacy sender/status
projection/fleet adoption and whole runtime closure remain open. Installed ERP,
official SDK and fictional-company rehearsals keep their separate authorization
gates. This bundle does not close workstream2 or announce workstream3.
