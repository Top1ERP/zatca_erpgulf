# Canonical Debug and Compliance isolation — 2026-12-13

Workstream2 remains active. This follows the actual ordinary-builder and
attached-original qualifications. It fixes two application integration defects
reproduced with real builders over fixture-owned SQL. No live application,
tenant, configuration, schema, worker or authority endpoint is changed.

## Native Debug identity

Before this change an unissued source used the legacy token-derived counter in
Debug even when its issuer already used the native ledger. All six primary
Sales/POS Company/device/shared cases reproduced ICV1 after a native ICV1
original already existed. Owner `custom_pih` also remained a separate source of
Debug predecessor data. Correcting only the displayed counter would leave that
pair inconsistent.

`debug_identity.py` now borrows the caller's existing connection/storage binding
and reuses the native repository and activation proofs. For an unissued source,
the pair is `(active last_icv + 1, active previous_hash)`. For a retained issued
source it is the exact original header's `(icv, previous_hash)`, authenticated
against its Source UUID/ICV/chain binding. Both values are frozen in the current
Debug issuing scope. The service requires normal Source READ/WRITE, Company READ
and current credential-owner record READ before opening protected custody.

There is no reservation, counter advancement, outbox staging, source save,
commit/rollback or HTTP. The existing repository uses NOWAIT locks; those locks
last until the caller's normal transaction finalization. A preview is not a
guarantee that a later issuer will obtain the same number. Missing/paused/
inactive/invalid native custody returns the existing Debug error result instead
of guessing a new chain. Unmarked legacy Debug retains its prior behavior.
The pair reader needs no API authorization; the ordinary Debug signer still
owns its existing certificate/key requirements. File save/hooks remain the
normal permissioned framework seam, not an installed-storage qualification.

This changes Debug identity inputs only. Production allocation, first-document
CSID epoch rules, signing, QR construction and financial arithmetic are not
changed. New native genesis still issues its first real document at ICV1.

## Company-selected Compliance references

The individual/all-check buttons deliberately authenticate as the selected
Company and render a bound saved Sales Invoice. The real party builder passed
that invoice to the PIH reader, while its issuing scope accepted only the
Company source identity. The assembled test reproduced `issuing_context_source`
for both buttons before transport. The automatic synthetic test did not have
that specific source mismatch.

`IssuingAttempt.require_reference_source` now permits only the already bound
Compliance invoice to read its fixed owner's PIH. It rechecks the saved invoice
observation and Company abbreviation; other invoices and authorization calls
remain rejected. Authentication/signing selection still requires the original
Company context. There is no generic source alias, credential switch, saved
Company selector mutation or Production counter allocation.

The existing invoice-based dedicated Compliance counter remains separate and
may advance in the caller's transaction. Automatic synthetic samples retain
their existing disposable identities and need no invoice counter. The actual
client uses `/compliance/invoices` in the explicitly selected Production,
Simulation or Sandbox environment, under Compliance credentials. An onboarding
test in Production is distinct from live invoice clearance/reporting; no
automatic environment switch is added.

## Executed qualification

The new private suite contains192 cases:

| Cases | Actual application scope |
| ---: | --- |
| 48 | Cold primary Sales/POS Debug across three issuer owners, two financial/template modes, SAR/USD and v15/v16 row shapes; no native allocation, followed by the real first ICV1 preparation |
| 48 | Next unissued Debug after a retained ICV1 original; ICV2 and that original's hash, unchanged financial sections and no allocation |
| 30 | Source/owner access or missing unit, wrong marker, inactive/paused native chain prevents attachment and allocation |
| 3 | All six automatic local XML/signature/QR samples prepare without transport, invoice creation or native allocation |
| 27 | Real single/all/automatic buttons across three owner configurations and three environments; exact API client/payload, selected Company Compliance authorization and temporary-file cleanup |
| 36 | Same buttons preserve per-check401/rejection/unconfirmed200 failures, recognize explicit already-completed406 and remove temporary XML after every result |

Nine local issuer-scope cases prove that the bound sample may read the Company
PIH while another invoice, another abbreviation and a sample-based authorization
call remain denied. Existing Debug/file/source, credential, API outcome and
canonical generation/attached-original regressions are also exercised.

The shared old credential test fixture deliberately substitutes its payload
reader and route builder. The new suite restores the real functions before
qualifying the actual client. Initial failures from its synthetic non-Base64
payload and a DECIMAL model of a real Long Int counter were fixture defects;
they were corrected without weakening payload or counter validation. The
source-identity mismatch and the native Debug head mismatch were application
defects and were fixed as described above.

All authority exchanges are intercepted after actual application payload and
issuer checks. Temporary private MariaDB has TCP disabled; the offline plugin
denies external networking and site initialization. Framework/master/File/CA/
activation inputs remain synthetic. READY/PASS in these tests is not trusted
certificate enrollment, installed ERP15/16/File lifecycle, official SDK/scanner,
GL/FX or authority acceptance. Full concurrent/transition checklist closure,
independent historical receipt provenance and external fleet/drain evidence
remain distinct. Installed ERP/SDK/fictional-company acceptance is separately
gated. No financial expectation is rebaselined; financial240 remains91 identical,
117 review and32 blocked. Final commands/counts are recorded in STATUS.md.
