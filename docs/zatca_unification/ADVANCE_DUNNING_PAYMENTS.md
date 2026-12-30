# Current Dunning payment construction and recorded fee ownership

Workstream3 remains active. This DEV package connects the saved Dunning to a
current principal/fee claim through the original Payment Entry constructor.
It does not change historical Dunning money, invoice tax, fiscal XML or the
version-specific status policy qualified in
[ADVANCE_DUNNING_STATUS.md](ADVANCE_DUNNING_STATUS.md).

## Deliberate differences from native controls

| Source/control | Previous native behavior | DEV behavior |
| --- | --- | --- |
| ERP15 historical principal115, current reference balance10 | Constructor uses saved historical grand total115 | Customer amount and selected invoice allocation use current10 |
| ERP16 same current claim | Current unpaid-row constructor uses10 | Monetary fields remain identical to the pinned native control |
| USD Dunning fee10, saved Company value31.23SAR | ERP15 passes10 directly into a Company-unit deduction | Deduction is31.23SAR; the Customer quote remains10USD |
| Customer default AR changed after original invoice | Constructor can select today's default instead of the original reference account | Select the actual original invoice AR account after uncached Company/unit custody checks |
| Historical Dunning fields/children | Saved principal, fees and selected overdue rows | Unchanged; a transient read view supplies the new draft only |

For fee-free whole-principal controls, amounts remain unchanged. The native16
full-constructor monetary controls also remain unchanged. These comparisons do
not approve every historical financial difference or replace the frozen
original240 review.

## One bounded current claim

```mermaid
flowchart LR
    A[Authorized submitted Dunning] --> B[Current invoice GL and PLE balance]
    A --> C[Saved terms and original account]
    A --> D[Saved fee valuation and attributed payments]
    B --> E[Current selected claim]
    C --> E
    D --> E
    E --> F[Privately bound native Payment Entry constructor]
    F --> G[Verify party account units amount and references]
    G --> H[Unsaved draft]
    H --> I[Native validation and locked fee budget recheck]
```

The public standard Dunning button uses the overridden native RPC. Other
doctypes, and sites without the optional advance schema, delegate unchanged.
This does not globally replace internal vendor imports or custom callers.
Payment Entry create permission precedes supplemental source reads. Dunning,
Customer and each invoice retain read checks; native lifecycle permissions and
argument validation remain in force.

Selected historical amounts cap today's selected debt. Single-term native
semantics use the current invoice balance. Multiple terms require consistent
saved per-term balances; aggregate debt cannot identify which stale term was
paid. Mixed invoice/AR units and several party accounts require review rather
than an invented conversion or merged account. A resolved/waived Dunning is
not a new collectible claim. A waiver after draft creation is rechecked before
fee collection; refunds can restore only fees actually paid.

The installed constructor and its banking, reference, exchange-rate, allocation,
unallocated and difference calculations remain native. A private dependency
binding supplies the current source, exact original AR account and current
Customer total. It changes no shared module, native file or process-wide state.
Postconditions refuse changed Company, Customer/type/direction, AR account/unit,
Customer amount and grouped invoice/term allocations, including changes introduced
by a custom native service. Native Payment Request splitting can retain several
rows for one invoice/term provided their grouped allocation is unchanged.
The subsequent actual native request-query/splitting qualification, including
foreign recalculation differences, is in
[ADVANCE_DUNNING_PAYMENT_REQUESTS.md](ADVANCE_DUNNING_PAYMENT_REQUESTS.md).

Full native controls establish that both versions already append the fee
outside the overdue-row loop. Several selected terms and unresolved fee-only
claims therefore need no replacement fee builder or deduction normalizer. The
constructor retains one fee after the transient source supplies its correct
Company value. The initial indentation-based suspicion of duplicate/missing
native15 fees was rejected by the actual full-body controls; no such repair is
included. Native15's principal-based automatic resolution policy remains
unchanged; a resolved claim is still refused, including a fee-only claim.

## Fee ownership, amendments and concurrency

Fee capacity is in Company currency at the saved valuation. Submitted attributed
negative Receive deductions consume it; positive Pay deductions refund it.
Draft/cancelled parents do not consume it. A native-rounded document-currency
quote is not a second paid budget and cannot discard a saved base cent.
Matching native/custom aliases count once; conflicting aliases, wrong Company,
Customer/account/direction or ambiguous old unlinked income deductions require
review. Descriptions never prove ownership or payment. Submitted deduction
attribution alone is not independent proof of a historical bank/GL receipt.

ERP16's native `Payment Entry Deduction.dunning` is preferred. A definition for
the ERP15 fallback `custom_zatca_dunning` is added to the existing customization
initializer with standard-equivalent preservation, read-only/no-copy semantics
and an index. Existing native/manual fields are preserved. No site migration,
custom-field synchronization or live schema change was performed.

Native16's no-copy link is restored only for an authorized amendment of a
cancelled original with matching Company/party, deduction index/account and
unambiguous source identity. General document copies acquire no fee claim.
Several original owners sharing one account cannot be reconstructed from row
order after no-copy erases the links. Restore stages all assignments before
applying them; the current budget is checked independently afterwards.

Before submit, sources are locked in deterministic order and submitted fee
movements are read with current locking semantics. Old REPEATABLE READ snapshots
cannot hide a recently committed collection. Concurrent readers can share the
uncached Account/Company identity locks. The helper is shared with the existing
write-off admission instead of duplicating that query. Transaction commit,
rollback, source status and cancellation remain native/caller-owned.

## Evidence and limits

The fixed native15/16 full Payment Entry sources, selected complete monetary
methods and deduction metadata are hashed in
`tests/fixtures/dunning_payment_native_oracle.json`. Source-only native16 bodies
run with declared metadata/new-document/contact/bank services and the available
Frappe15 whitelist wrapper. They do not prove an installed Frappe16 lifecycle.

Joined SAR controls take the actual constructor result into pinned native GL
methods without recomputing its amounts: AR−10, BANK+20 and fee income−10.
Actual native PLE/outstanding/status callbacks close the selected principal and
fee while original advance/final GL and historical Dunning money stay unchanged.
A late callback failure rolls back the new parent, owned deduction, GL, PLE,
invoice and Dunning changes together under the caller's savepoint.

An unresolved foreign conversion observation remains explicit: a20USD draft
at saved rate3.123456 has62.47SAR bank/base money,31.23SAR allocated principal
and31.23SAR fee. Native difference is zero but a0.01 base/unallocated tail remains.
It is not silently rounded away, called settled or treated as complete bank/FX
closure. Partial-fee quotes can likewise fail to round-trip one base cent.
Foreign-cash residue disposition, mixed-unit Dunning, stale multi-term recovery,
unknown legacy fee attribution, broader custom/internal routing and installed
save/submit/amend/cancel coexistence remain engineering/acceptance obligations.
The subsequent actual native GL trace and historical sub-cent admission guard are
documented in [ADVANCE_DUNNING_FOREIGN_TAIL.md](ADVANCE_DUNNING_FOREIGN_TAIL.md).
The cent-only guard was removed after native nine-decimal persistence was
qualified in [NATIVE_LEDGER_CURRENCY_PRECISION.md](NATIVE_LEDGER_CURRENCY_PRECISION.md).
No bank, fee, tax or unallocated quantity is rewritten by that admission change.

All tests use the mandatory offline guard: no external network or site
initialization; private SQL uses only fixture-owned TCP-disabled MariaDB and
registered Unix sockets. No live source/site/schema/config, Bench/service,
installed/dummy-company rehearsal, authority request, SDK/scanner or deployment
is part of this package. Workstream3 and all wider financial/advance requirements
remain active; this is not a Workstream4 transition or adoption approval.

## Verification record

- Final affected local selection:354 passed in41.04s.
- Final current-payment private selection:112 passed in83.10s, including actual
  full native constructors for whole/partial SAR/USD, multiple selected terms,
  unresolved fee-only claims and altered native-service postconditions.
- Earlier broad private selection:401 passed in305.79s (then81 current-payment,
  58 Dunning creation,24 linked status,73 current outstanding and165 native
  receipt/FX cases). The later112 overlap those81; counts are not added.
- Independent shared-account/write-off selection:207 passed in185.00s after
  extracting the unchanged custody reader. These are identity/history/worker/
  distribution controls, not another Dunning receipt run.
- Registration:313 local suites,164 private SQL suites and1 UI suite. The
  unchanged fixed81 workstream1 selection and UI VM were not rerun.
- Changed Python/JSON parse, diff checks and all five immutable financial
  witnesses pass. Read-only live HEAD, dirty-file list, address and signature
  hashes match the pre-package witnesses; no live file was written.

An intermediate hypothesis test expected two native15 fee rows and failed:
the actual constructor produced one. The unsupported normalizer was removed,
the native baseline expectation was corrected and the complete final112 passed.
That diagnostic failure is not counted as successful qualification or hidden
by relabeling the original native control.
