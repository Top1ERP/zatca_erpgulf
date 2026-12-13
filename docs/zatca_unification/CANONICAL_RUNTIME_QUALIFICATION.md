# Canonical builders through native runtime — 2026-12-13

Follow-up: actual canonical artifacts now reach all eight attached-XML entries
with the compound byte/permission/policy checks documented in
[CANONICAL_XML_CONSUMERS.md](CANONICAL_XML_CONSUMERS.md). That specific remaining
gap at the end of this earlier qualification is superseded by the follow-up.

Workstream2 remains active. This qualification joins the ordinary metadata,
party, financial, signing and QR builders to actual native preparation,
encrypted SQL custody, transport reservation, receipt assessment and publication.
Earlier provider tests supplied a prepared onboarding XML inside a metadata
stub. The new suite restores `prepare_invoice_generation` and executes the real
ordinary generators. The unused old metadata stub is explicitly observed.

No production Python/JS, financial expectation, schema or runtime setting changes
in this bundle. Two shared **test** fixtures now accept an explicit synthetic
seller VAT identity and copy that saved identity into their synthetic chain.
Their old TEST-VAT default is preserved. Each new case gets distinct ephemeral
certificate/key material with a numeric SAN taxpayer matching the saved Company.
Activation envelopes remain synthetic setup, not actual enrollment evidence.

## The 260 new cases

| Scope | Cases | What executes |
| --- | ---: | --- |
| Simplified ordinary generation | 128 | Six real generators, Company/device/shared owner, invoice-level or mixed-rate item templates, SAR/USD, v15/v16-shaped tax rows |
| Primary Standard generation | 48 | Real Sales/POS generators and retained cleared-XML publication, the same owner/tax/currency/shape combinations |
| Submitted collectors and worker | 12 | Actual manual collectors and scheduled background selection, parent callbacks, committed ID-only handoff, fixed worker orchestration with the queue target's real submitted-invoice validator/dispatcher |
| Debug after native issuance | 48 | Real Sales/POS Debug builders, ordinary signing/formatting and normally permissioned private-File save contract; exact financial comparison and unchanged Source/ledger |
| Received technical failure and exact retry | 18 | Real generated XML, synthetic401/500/503 custody, ordinary no-resend review, explicit exact attempt/fence approval, committed worker retry with a builder that must not run |
| Rejection and corrected generation | 6 | Real generated rejected original, explicit server-clock correction, real ordinary builder, version link, current PIH and next ICV, then delivery of the retained replacement |

The six generator entries are `sign_invoice.zatca_call`, `pos_sign.zatca_call`,
`sales_invoice_withoutxml.zatca_call_withoutxml`,
`zatca_background_sched.zatca_call_scheduler_background`,
`pos_submit__without_xml.zatca_call_pos_without_xml`, and
`pos_schedule_background.zatca_call_pos_without_xml_background`. The two
unit-specific non-background generators retain their saved-device requirement;
unsupported Company-only combinations are not relabeled as supported. Standard
coverage uses the two primary entries, without expanding Simplified-only APIs.

The current independent financial renderer composes the canonical financial
functions without metadata/signing. Its fragments are compared with the actual
generated/retained XML, and with actual Debug XML. This proves route consistency
for these supplied rows, not equivalence to the old deployed financial oracle.
The original240 classification91 identical/117 review/32 blocked is unchanged;
none of its expectations is replaced or approved by these new comparisons.

## Transaction and identity evidence

Every intercepted exchange opens a separate private SQL connection. It observes
the committed exact ICV and one STARTED attempt, and can lock the issuing chain
NOWAIT. The caller has no owned transaction or tracked database writes during
that exchange. The recorded request bytes contain the exact encrypted original
read back through the normal retained reader. First issuance starts at ICV1.

Accepted ordinary replay survives current key loss without another build or
exchange. A received technical failure retains its raw receipt and lease;
ordinary entry does not retry it. Explicit exact retry preserves XML, UUID, hash
and ICV1 while retaining the previous fenced receipt. Verified400 correction
preserves the old original/hash, uses a new UUID/ICV2/current PIH and links version2.
Only XML issue time uses the existing explicit server-clock correction policy;
ERP posting date/time and financial sections stay unchanged. No counter rewind
or automatic replacement is introduced.

Manual/scheduled collector tests execute the ordinary validator/dispatcher
through the worker's injectable runtime seam. They do not claim an installed
queue process. Source and Company/issuer access remains enforced, including
Customer READ needed by delivery. Explicit recovery/correction supplies its
required manager role. Parent staging performs no generation or transport;
only the parent commit exposes READY and queues its saved identifier.

Debug creates one separate DEBUG_INVOICE attachment through its normal File
contract. It does not modify the source, native ledger, accepted response or
counter, commit, or invoke transport. File storage/hooks are synthetic test I/O,
not an installed File lifecycle or physical-storage qualification.

## Fixtures, failures and limits

Source/ledger/attempt SQL uses fixture-owned TCP-disabled MariaDB and a private
Unix socket. All application transport is intercepted; the mandatory rehearsal
guard denies external network and site initialization. Replies labeled accepted
are synthetic structured matched outcomes, not ZATCA acceptance. Certificate
trust, full XAdES verification, official SDK/scanner results, GL and installed
ERP15/16 remain their separate gates. Version labels here describe supplied
tax/child-row shapes, not running installed versions.

Initial failures exposed incomplete test records: unnamed template child rows,
an unbound POS address-reader runtime, absent buyer identification, a module-wide
certificate reused across unique issuing epochs, missing Customer READ/File
lookup support, and a string passed to a bytes-only financial comparator. The
fixtures now model those contracts explicitly. No production guard was relaxed.
Master child types follow the local ERP schema: Item Tax Template Detail and
Sales Taxes and Charges. Master data is otherwise synthetic framework I/O;
these cases do not prove installed master locking or hooks.

Final scopes/logs are in [STATUS.md](STATUS.md). Full compound coverage still
needs actual canonical artifacts through the attached-XML entries, cold Debug
and no-send Compliance isolation, and the original full-workstream concurrency/
transition audit. External fleet drain and independently authenticated old
receipt provenance cannot be inferred from this suite. Installed/SDK/fictional-
company rehearsals remain separately gated. This bundle does not close workstream2.
