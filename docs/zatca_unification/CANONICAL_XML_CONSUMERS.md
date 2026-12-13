# Canonical originals through attached-XML consumers — 2026-12-13

Workstream2 remains active. This follows the real ordinary-builder qualification
in [CANONICAL_RUNTIME_QUALIFICATION.md](CANONICAL_RUNTIME_QUALIFICATION.md).
The new250 cases generate the real financial/signed/QR original first, retain it
through native SQL custody, attach those exact bytes as a private local test File,
and exercise the actual existing-XML APIs/wrappers. No production code, monetary
expectation, schema or runtime setting changes in this bundle.

## The eight entry points

| Module | Raw API | Wrapper | Saved device required |
| --- | --- | --- | --- |
| submit_xml_qr_notmultiple | reporting_api_xml_sales_invoice_simplified | submit_sales_invoice_simplifeid | No |
| submit_poswithqr_notmultiple | reporting_api_xml_sales_invoice_simplified | submit_pos_invoice_simplifeid | No |
| sales_invoice_with_xmlqr | reporting_api_xml_sales_invoice | submit_sales_invoice_withxmlqr | Yes |
| pos_submit_with_xml_qr | reporting_api_machine | submit_pos_withxmlqr | Yes |

Existing names and device restrictions are preserved. Company/device/shared
owner cases cover each supported entry; device-only APIs are not made Company-
capable for the matrix. Raw APIs receive the original UUID/hash and actual local
file path; wrappers receive the saved private URL. Normal Source/Company/File
permissions and retained current-source binding remain active.

## Qualification matrix

| Cases | Scope |
| ---: | --- |
| 160 | All eight Simplified entries with Live/Batches, invoice-level or mixed-rate item templates, SAR/USD and v16-shaped rows |
| 30 | All four raw APIs reject changed bytes, denied File READ and another Source's attachment before any exchange |
| 40 | All eight entries reuse actual primary-generated Standard clearance and its matching original, in SAR/USD, without sending Reporting again |
| 20 | All four raw APIs retain a synthetic401 unknown or400 verified rejection and refuse ordinary blind retry |

The original is generated in prepare-only Batches for Simplified cases. The
current Company policy then selects either exact delivery or continued PREPARED
state; neither path can invoke metadata or signing callbacks. Standard generation
retains its immediate clearance behavior even when its B2C method is Batches.
Its subsequent existing-XML action returns the matched cached clearance result.

Every successful Live exchange carries the original bytes. Accepted replay also
works with an invalid current private key, removed current owner marker and
disabled native rollout, using the Source's retained native identity. No stale
selector can manufacture a new original. The ledger stays at ICV1, the file
remains byte-identical and the Source has exactly one attachment. Both metadata
and signing callbacks are replaced with fail-if-called witnesses only **after**
real generation. Source save/db_set hooks are likewise observed and unused.

Appending even whitespace fails exact attachment admission. Missing File rights
or mismatched attachment ownership cannot borrow the native original's authority.
Technical/rejected responses remain on their exact retained original and do not
authorize another send or a new identity. No pre-signed file is imported as new
issuance, and no caller-provided identity overrides the retained one.

## Evidence and limits

SQL and private files belong to isolated fixtures; TCP, external network and site
initialization are denied. Framework/CA/activation inputs and responses are
synthetic. Reusing the actual financial/metadata/signing code and file reader
does not establish installed ERP/File behavior, certificate trust, full SDK/
scanner acceptance or ZATCA acceptance. The returned Standard XML is an explicit
synthetic clearance reply, not an authority-signed document. Ordinary generator
v15/v16 row coverage remains in the previous bundle; this consumer matrix uses
the stated v16-shaped rows and does not claim an installed version.

Final counts/logs are in [STATUS.md](STATUS.md). The earlier190-case focused pass
overlaps the final250 new cases. No previous financial oracle is rebaselined:
the original24091 identical/117 review/32 blocked remains unchanged. This closes
the canonical-artifact/attached-XML compound gap described in the previous
qualification. Cold Debug/no-send Compliance isolation and the full concurrent/
transition audit still remain, alongside independent historical receipt and
external fleet/drain limitations. Installed ERP/SDK/fictional-company acceptance
remains separately gated. This bundle does not close workstream2.
