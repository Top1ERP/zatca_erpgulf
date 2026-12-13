# Issuance lifecycle closure audit — 2026-12-13

This audits the ten original WORKSTREAM_2 checklist requirements. It does not
check them off from accumulated counts or infer installed/authority acceptance.
Workstream2 remains active. Development and execution remain in the isolated
worktree, with external network/site initialization denied and fixture-owned
Unix SQL only. The actual live source is not replaced.

## Evidence needed and current coverage

File names below identify application services and explicit test suites, not
merely planning documents. Final executed selections/logs are in STATUS.md.

| Requirement | Authoritative evidence needed | Inspected implementation and exercised evidence | Closure limits |
| --- | --- | --- | --- |
| 1. ERP submit transaction and Phase1 isolation | Physical ERP parent writes/callbacks remain uncommitted; rollback removes only that transaction; no signer/transport starts before successful finalization; queue payload is IDs only | `hooks.py` binds the actual Sales/POS submit entries. `deferred_submission.py` stages/finalizes the native command; `native_draft_transaction.py` owns only its savepoint/callback suffix. New `test_canonical_draft_mariadb.py` joins actual manual/scheduled collectors, submit-hook validators, parent callbacks and full canonical workers. `test_phase1_qr_transaction_mariadb.py` checks physical File/reference/parent visibility and rollback | ERP accounting/submit and File lifecycle are explicit doubles, not an installed ERP proof. Unmarked legacy hooks retain identifier callbacks, rather than native durable commands |
| 2. Exact original and durable identity before transport | Authenticate one original with UUID/ICV/PIH/issuer/environment/version; another session sees committed custody and a STARTED attempt before invocation; storage uncertainty cannot regenerate | `native_dispatch.prepare_saved_invoice`, `dispatch_store.stage_issuance`, `native_preparation` and the payload handoff. Canonical runtime and new draft workers build real XML; the intercepted exchange opens another connection and locks the issuer while checking the committed ICV/attempt. Dispatch-store rollback/unknown-commit tests preserve the same original | Preseeded canonical activation is synthetic. Known native/managed historical paths are protected; arbitrary unreviewed legacy history is not upgraded into native custody |
| 3. Stable EGS and separate CSID epochs | Real local initial/renewal transitions authenticate unit/epoch/owner/VAT/key/receipt bindings, preserve old ledgers and issue first new-CSID ICV1; same-certificate replay cannot reset | `egs_unit_store.py`, `epoch_activation.py`, `initial_epoch_activation.py`, `renewal_activation.py`, `epoch_company.py`, legacy registration/proof services. Executed renewal activation/followup and full legacy-prefix census tests exercise actual local writers, old-ledger retention, fresh first counter and historical shared-owner routing | These transition suites use synthetic originals/CA/receipt input. A complete ordinary canonical builder through a genuine local activation transition still needs one assembled qualification; independent historical receipt and fleet proof are not implied |
| 4. Local advancement independent of remote outcome | One atomic original/head/source update at generation; no receipt-driven counter allocation or rejection rewind | `native_dispatch._prepare_saved_invoice` stages the packet, advances the chain, writes Source identity and owner PIH in one owned transaction. Dispatch-store rollback/CAS tests and actual canonical/draft unknown-response cases preserve ICV1 and original bytes after rejection/uncertainty | No counter reset or historical repair was added. This is native/explicit reviewed-history behavior, not a guarantee about older processes running unmodified code |
| 5. Concurrency, fencing and restart | Competing physical sessions cannot reserve/claim twice; current actor/source/fence survives each write; no row lock spans HTTP; unknown parent/worker state is not silently reset | Native store NOWAIT/owner checks, `submission_intent_worker._claim/_finish`, `require_bound_source`, retirement/reconciliation. New actual draft test interleaves a fresh Context and another SQL session during the intercepted invocation: RUNNING cannot be reclaimed. Lost parent ACK at the physical commit boundary leaves the old context inadmissible; a fresh session completes only the committed READY command | Deterministic interleaving is not an OS queue/process test. Installed worker/restart and external fleet/drain acceptance remain gated |
| 6. Raw receipt before status/QR/acceptance | Exact captured body commits before independent assessment/projection; missing/late/local-failure evidence cannot become acceptance | `retain_dispatch_observation`, `assess_retained_dispatch`, `native_projection`, late-acceptance and saved-result reconciliation. Store tests retain late/raw receipts; reconciliation tests cover crashes after custody. Actual canonical lost-response draft keeps OUTCOME_UNKNOWN and the original, with no ordinary resend | Some stopped-result/late-response tests use synthetic retained originals. The complete actual-canonical builder through interrupted receipt assessment/projection is still an assembled coverage gap; cryptographic/SDK acceptance is separate |
| 7. Operation-aware 208/409/303 | Bound exact operation/environment/request/receipt, matched cleared XML for208 and explicit prior303 before Standard Reporting | `native_response.assess_native_receipt` and the dispatch loop. Local response tests reject generic status/shape and wrong route/environment; SQL tests preserve exact303 fallback and retries. The legacy-prefix tests exercise explicit303/Production409 evidence in actual recovery/census | Metadata/receipt matching is not a full returned-XML trust/signature/SDK assertion. The full actual-canonical worker response matrix remains part of the assembly item below |
| 8. Exact unknown retries and linked corrections | Explicit approval/fence preserves original request identity for retry; verified correction gets new UUID/next ICV/current PIH and a retained link | `exact_retry.py`, `corrected_preparation.py`, native dispatch/store and correction lineage. Executed private exact-retry/correction tests plus prior real-canonical retry/correction cases preserve old bytes, current chain and ERP posting fields. The new draft unknown-response test refuses both job restart and ordinary manual reapproval sending | Manager-approved retry/correction remains explicit. Full interrupted canonical response assembly below must retain these properties rather than replacing them with automatic recovery |
| 9. Lifecycle/publication from evidence | UUID alone never proves acceptance; destructive actions retain issued/queued identity; publication/recovery reopens authenticated original and exact receipts | `native_invoice_lifecycle.inspect_source_lifecycle`, ordinary publication/print/PDF and legacy reviewed publication/projection. Executed lifecycle tests include UUID-only admission, erased markers with retained custody, old RR snapshots and cancellation/rename/merge locks; earlier actual canonical consumers preserve accepted originals | The guard is retention, not proof of acceptance. Unreviewed legacy status-only behavior is still a compatibility lane; its generic wording and final compatibility/deprecation decision belong in workstream4. Do not silently unblock or repair old invoices |
| 10. Whole runtime and readable outcomes | Cover actual Sales/POS/manual/scheduled/worker/Debug/Compliance and state boundaries, with normal permissions, one localized display and English diagnostics | Real canonical generator/attached-file/nonproduction bundles and this new full draft assembly use actual validators/builders; local deferred/draft/response/lifecycle and the offline manifest are exercised. New queue assertions permit only the fixed method, job options and durable record ID | Installed ERP/queue/File and SDK acceptance are separate gates. Canonical activation and interrupted-response assemblies below remain; generic legacy catch/translation cleanup is workstream4, not a passing count |

## New draft assembly

`test_canonical_draft_mariadb.py` contains132 new cases:

| Cases | Scope |
| ---: | --- |
| 96 | Actual manual/scheduled draft collectors, Sales/POS, Company/device/shared owners, invoice VAT/mixed-rate item templates, SAR/USD and v15/v16 row shapes; actual on_submit validators, STAGED/READY callbacks, ID-only queue and canonical worker |
| 12 | Parent rollback removes submitted row state, synthetic accounting row and staged command, without signing, queue publication or ICV allocation |
| 6 | A late ERP exception after the real hook rolls back its command and synthetic ledger through the real draft savepoint |
| 6 | Physical commit succeeds but ACK is lost before after_commit; old dirty context stays inadmissible, a fresh SQL session reads READY and completes one actual original |
| 6 | A second physical session/fresh Context during intercepted HTTP sees RUNNING and cannot claim/build/send; completed replay also cannot rebuild |
| 6 | Lost HTTP reply retains one exact canonical original as OUTCOME_UNKNOWN; a fresh worker and ordinary manual action cannot restart delivery |

The framework reload seam now refreshes the synthetic Source from SQL. A new
physical-session helper supplies its own real SQL `exists` and scalar/File
readers; it does not borrow reads from the old transaction. Initial failures
exposed missing fixture methods and incomplete new-session readers, not a reason
to relax production storage/transaction guards. The lost-ACK scenario fails at
the connection's commit boundary, not after a manually reset write counter.

The broad audit also exposed an older test selecting a Delivery Review by ICV2
alone. Multiple retained CSIDs legitimately each have ICV2; the lookup now binds
the exact review and requires one result. Once that test reached its own record,
the actual common recovery hold rejected renewal *before* pending creation.
The test now checks that exact earlier hold and absence of pending/root work;
no application guard was weakened to force execution into the later census.

## Finite next engineering work

1. Join actual canonical ordinary Sales/POS generation to actual local initial/
   renewal activation (rather than preseeded activation), including preserved old
   custody and the first new-CSID ICV1. Use real proof readers/writers and existing
   synthetic CA/transport boundaries. Do not fabricate a new ledger or bypass
   an activation proof to make the fixture pass.
2. Join actual canonical workers to interrupted receipt assessment/projection
   and their explicit saved-result recovery, including operation-bound208/409/303.
   Require retained original identity, no builder on replay and no blind unknown
   retry. Existing component evidence is necessary but not a substitute for that
   final assembly.
3. Reconcile this table/checklist against those two executed assemblies, record
   the intended compatibility/native-only release conditions and close only the
   proven engineering scope. Then announce workstream3, keeping installed/SDK/
   fictional-company and actual adoption acceptance separately gated.

`zatca_native_only` remains default off in the source; no site flag was changed.
Unmarked legacy compatibility does not inherit durable native guarantees. The
negative native-only fences and explicit reviewed-history transition already
exist; release adoption must deliberately select the intended policy after the
fictional-company trial. No local flag or empty SQL census attests that every
older process or external HTTP invocation has stopped (`drain_verified` remains
false). No actual customer receipt is invented from mutable status/UUID/old logs.

No production Python/JS, financial expectation, schema or runtime setting changed
in this audit bundle. The original financial240 classification remains91
identical/117 review/32 blocked. This record supplies specific remaining work;
it does not reopen a financial oracle or substitute extra guard tests for the
remaining assemblies and separately gated application acceptance.
