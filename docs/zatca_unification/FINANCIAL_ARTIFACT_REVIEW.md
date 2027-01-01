# Complete financial-fragment artifact review — development only

## Purpose and exact scope

The original240 comparison already checked whole fragment bytes and monetary
summaries. The summary review could only label other differences as
`LEXICAL_OR_UNREPRESENTED_XML_CHANGE`. The new offline auditor re-reads both
artifacts, verifies that each actually matches its reported summary, and
records every XML element, sibling order, text/tail and attribute difference.
It separately records exact artifact hashes. Namespace-prefix serialization
alone is a byte difference without an XML-event difference; it is not labelled
as a monetary change.

This compares complete **financial fragments**, not complete UBL invoices.
The producer omits identity, parties, tax extension/signature and QR. It is not
SDK, GL, installed lifecycle, authority acceptance, or customer data evidence.
Existing source findings remain visible and every approval remains false.

## Fresh source and ownership

The new registered suite executes the unchanged original240 producing test
through its frozen2e97708 import graph and current financial builders. Only its
artifact directory is redirected to an owned fixture directory. Financial
functions, original assertions, immutable fixture manifest and historical CSVs
are untouched. All240 original artifacts exist;208 current artifacts exist;
the32 blocked current artifacts must be absent. A stale earlier file is an
error, not a successful output. Missing files, incorrect identity flags and
summary/artifact disagreement also stop the audit.

The pure tool imports no ERP/site/database/generator/signing/transport client.
It validates the complete named matrix before requesting any artifact path,
rejects symlinks at its CLI boundary and bounds UTF-8 fragments, nodes and depth.
DTD/entity inputs are outside this review scope. These controls do not turn a
supplied file or hash into evidence of original customer-invoice provenance.

## Findings without a financial change

The fresh result remains48 identical,160 requiring review and32 blocked.
All160 differing current artifacts have actual XML-event differences; none is
merely a namespace-prefix change. Ten cases previously had only the opaque
summary label. Their complete differences now identify the removed zero-value
document allowance, line/price formatting and related structure/attributes.
The detailed event record retains exact original/current presence and values;
the compact240 CSV is its custody/index with a per-case event-record hash.

The old first detailed POS TaxTotal labels DOC tax with `currencyID="SAR"`
in40 USD cases. The auditor diagnoses that separately from amounts, using the
fixture's DOC detailed VAT and separate SAR accounting-VAT contract. Current
available artifacts have zero currency-source findings:24 of those40 old
cases have current output; the other16 are blocked with no current artifact.
No fix is inferred for an absent artifact. This work changes no tax, price,
net, payable, currency choice, XML builder or stored invoice.

Matching bytes are not proof of correct currency. A negative control changes
the same price currency in both old/current files: they remain byte-identical
while the independent source-currency diagnostic remains visible. Other
controls expose changed unit prices, quantities, duplicate monetary elements,
attributes, descriptions, order, comments and tails even when all summarized
money still agrees. They are review diagnostics, not a general UBL validator.

## Reproduction and retained evidence

Run the registered `test_financial_artifact_review.py` with the mandatory
offline rehearsal plugin, using the selection recorded in STATUS.md. Its
owned artifact directory is recorded in
`/tmp/zatca-axis3-artifact-review-directory.txt`. Then, from the isolated DEV
worktree, use the pure read-only auditor:

```text
../../env/bin/python -m tools.review_financial_artifacts \
  --report <owned-directory>/results.json \
  --artifacts <owned-directory> \
  --output /tmp/zatca-axis3-artifact-review-qualified
```

The output contains the detailed `artifacts.json` and compact `artifacts.csv`.
The repository retains `FINANCIAL_ARTIFACT_REVIEW_240.csv` and its metadata/hash
manifest, alongside the original unmodified monetary reviews. The3.3MB detailed
event JSON stays in the owned local output; it can be reproduced from the pinned
producer. This avoids embedding another copy of448 generated XML fragments.
Counts and hashes are evidence of this comparison, never adoption permission.

Workstream3 remains active. Wider current-source/full-cash/charge/VAT-report,
advance/legacy/history and full assembled UBL duties remain open. Installed15/16,
SDK/scanner and fictional Company restore/adoption remain separately gated.
No live source/site/service change, field migration or authority API operation.
