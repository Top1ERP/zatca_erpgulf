# Captured financial XML comparison — 2026-12-07

Subsequent ordinary print/PDF admission now consumes this internal comparison
again inside explicit historical Source reconciliation:
[HISTORICAL_PUBLICATION.md](HISTORICAL_PUBLICATION.md). The standalone inspector
described below still grants no publication or acceptance capability.

Workstream2 remains active. This bundle implements a necessary financial
comparison for historical fiscal publication, together with a real saved-chain
inspection consumer. It does not substitute that inspection for the remaining
ordinary print/PDF integration, independent receipt custody or full runtime
adoption. No live installation, tenant data, authority call or separately gated
ERP/dummy-company rehearsal was used.

## Shared comparison and canonical replay

`historical_financial_xml.py` selects currency codes, document allowances,
tax/withholding totals, monetary totals, invoice lines, prepayments and exchange
rate sections from exact bounded XML bytes. The existing diagnostic parser
rejects external resources, DTD/entity input, malformed XML and non-Invoice roots.
Unknown top-level sections/namespaces or incomplete financial sections hold
rather than disappearing from a purported match. Selected subtrees retain every
expanded name, attribute, child/group/line order and nonnumeric text. Party,
metadata, signature and QR context is explicitly outside financial equality.

Each input is parsed once. One traversal constructs lexical and exact-value
projections together. The status distinguishes:

- IDENTICAL financial structure/text, ignoring namespace prefix and indentation;
- VALUE_EQUIVALENT when only known decimal leaf formatting differs;
- DIFFERENT financial structure, values, units/currencies, descriptions,
  allowances, rate groups or advance references.

Decimal parsing uses bounded lexical decimal tuples, without float conversion,
rounding or Decimal.normalize/context rounding. Very small differences remain
visible even with a process precision of3. Numeric child/mixed text, including
text after an XML comment, cannot hide part of a value. The comparison preserves
monetary sign except mathematically equal zero. Four explicitly named section/
value digests are comparison observations, not the signed ZATCA invoice digest
or raw captured-file SHA. They grant no issuance/publication capability.

The current candidate is a temporary unsigned financial fragment. Sales uses
the existing DocumentTaxTools/populate_document_tax and populate_sales_items,
including the current nominal/direct/legacy advance choices. POS calls the
existing canonical immutable financial preparation/rendering path. These are
the same current arithmetic functions, with a matching runtime binding; there
is no copy of VAT math or a new discount allocator. The replay uses final saved
native item nets and current templates/settings. It never invokes invoice
metadata allocation, issuer/credential selection, signing, QR, structuring,
attachment or an API adapter. Custom integration overrides of whole ordinary
entry adapters are not cross-qualified by this canonical-only diagnostic.

## Saved custody and actual consumer

The internal `compare_captured_in_transaction` entry reuses the archive reader
for saved review, Source, Company, File and page permissions and exact encrypted
XML custody. It refuses nesting in an issuance/signing preparation. Current
financial builders run in the existing owned read-only preparation database
view, with Source observations checked for mutation and no observed DB writes.
The service owns a clean transaction, never commits it and restores its database
view on success/failure. No source output or history is rewritten.

**Compare Captured Financial XML** on the saved legacy Issuing Chain selects
Sales/POS source and its private captured attachment. One explicit POST sends
only saved identifiers. It does not run on refresh. The translated response
lists differing financial sections and explicitly carries accepted=false and
print_ready=false. Invalid tax/settings/builds produce one review outcome,
not an invented match. Static English error codes remain in the application
diagnostic; display is localized and contains no raw XML/key/SQL exception.
Busy/stale/dirty/new/changed-role/changed-route actions and mismatched or
acceptance/publication-shaped replies cannot produce a success display.

The standalone inspector uses the existing owned transaction contract. A future
ordinary publication caller must repeat the internal comparison in its own
locked admission transaction. Browser results/digests, a status/approved flag,
UUID presence or an uploaded historical JSON response are not that admission.
Financial equality does not prove complete historical ERP-field provenance,
issued parties/classification/clock, certificate/QR/signature validity, SDK
acceptance or an authority receipt. Actual historical print/PDF admission and
frozen full-source/render context remain required.

## Qualification

Final six-file local selection: **704 passed in9.52s**. It includes both the
original independent frozen-builder comparison and the new replay comparison
of all240 cases. Both independently retain **91 identical /117 different /
32 blocked**. No fixture, financial baseline or approval classification changed.
The new comparison also matches the existing current financial composition for
every nonblocked case, so a wholesale false DIFF result would fail the tests.

The additional64 cases execute the pinned v15/v16 native discount-allocation
methods for Net Total/Grand Total, Sales/POS, invoice/item template and SAR/USD
inputs. Current monetary totals agree with their final allocated rows, with no
second document allowance; a one-cent line difference remains visible while
the header total stays unchanged. Two component cases use the actual386
reference-line builder for two advances and negative return allocations. They
verify original identities and positive XML amounts; this is not full advance
GL/outstanding/cancellation acceptance.

Final three-file fixture-owned SQL selection: **101 passed in65.15s**, including
33 new actual cipher/SQL/read-only-replay cases and the existing archive/capture
regressions. Six Company/device/shared owner and Sales/POS combinations cover
invoice/item mixed-rate templates and both currencies. Synthetic originals are
signed locally before capture with the existing stabilizing fixture signer;
no retained hash/audit or production signer is repaired. Positive and changed
line-content comparisons, saved Source/File/page/manager denials, read-only
Source access without WRITE, builder-write/mutation refusal, missing disk XML,
phase changes and invalid current keys are exercised. Minimal ERP/template
loaders remain explicit synthetic adapters, not installed native financial SQL
or full controller lifecycle proof.

Seven JS VM suites exercise the actual saved-chain asset: **262 synthetic cases**
(new comparison56, history actions36, reference restoration50, archive28,
delivery review30, renewal30, initial activation32). Asset syntax and diff checks
passed. The reviewed manifest is285 local/124 private/81 fixed files; this is
not a whole-manifest run. The unchanged fixed81 profile was not rerun for this
isolated diagnostic addition; its last recorded evidence remains the preceding
bundle's20,751 passing cases.

Logs:

- `/tmp/zatca-axis2-historical-financial-local-final.log`
- `/tmp/zatca-axis2-historical-financial-private-final.log`
- `/tmp/zatca-historical-financial-comparison/results.json`
- `/tmp/zatca-baseline-tax-compatibility-213/results.json`

The live source witness remains HEAD56e27b97dd5b309205a09bfb2b05268e02632f12,
only the previously dirty tooltip with git hash9dd987bdbfab9901cb24bff311af4822dfe4df85,
and customer_address.py SHA256
d4360df7195ac4e3e63d74f005c000a3adadaa55caa7681cd1de1b058d4f7f01.
No Bench, worker, installed schema, live invoice or authority state changed.
