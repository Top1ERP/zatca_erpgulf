# Native PDF with retained XML — 2026-12-05

This increment adopts the existing Sales PDF command and a shared Sales/POS
download action into native publication custody. It changes isolated source
only. Workstream2 is still active; no installed site or authority endpoint is
used. PDF/A conformance is a separate acceptance requirement, not established
by attaching XML or adding a metadata label.

## The consumer defect

The legacy `pdf_a3.embed_file_in_pdf` consumer looked up a conventional Cleared/
Reported attachment name and wrote tenant files based on the invoice number.
Native custody does not create those Files and cannot safely use a stale or
unrelated attachment as the issued XML. Missing native custody must not select
the older file-discovery branch.

That compatible Sales RPC now performs saved-source READ and native selection
first. A verified native source returns a relative protected download URL for
the exact issuance UUID. Unissued native or contradictory custody is held with
the existing single translated publication review. Only verified legacy
classification continues to the old adapter. Its implementation and path stay
because a real legacy consumer still uses them; this is not dead-code removal.

The menu/dialog labels now say **PDF with XML**, including the failure message.
They no longer imply automatic PDF/A-3 certification. The native form asset adds
**Download PDF with issued XML** for both saved Sales and POS documents. The
same clean-form, active-route, document-object/signature and current-preview
guards apply as for the XML actions. There is no automatic PDF render, polling,
invoice save, background worker, issuance command or authority operation.
All four new labels have Arabic catalog entries; logs stay English.

## Export contract

`native_pdf.download_pdf` accepts GET identifiers and bounded optional layout/
letterhead/language names. It reads no caller document, XML, PDF, path, status,
credential or counter seed. Every GET independently requires saved source READ
and PRINT, normal Company/custody access, current fiscal/publication matching
and the exact current issuance version. The quiet print ACL helper supports
the explicit inspected Frappe15/16 permission signatures without changing the
existing READ/WRITE helper or treating integer1 as an explicit True grant.

The default action uses Standard and no Letter Head. An explicitly requested
Print Format needs READ, the same doctype and enabled state. An explicitly
requested Letter Head needs its own READ. The ordinary framework engine still
owns its normal template/role rules. The transient document receives the same
frozen XML parties, QR and truthful acceptance projection as before_print.
No saved invoice field is changed. Language is restored in a finally block,
including renderer failure. Source PRINT, actor/site, fiscal/render observation,
selected issuance, publication kind and exact XML hash are rechecked after
rendering and before returning PDF bytes. A version/state/source/context change
holds instead of combining a newer XML with an earlier rendered document.

The in-memory pikepdf writer attaches the exact selected XML, names it with the
validated opaque issuance UUID, sets the Data relationship and associated-file
reference, and returns a private/no-store/nosniff PDF response. It refuses
oversized/invalid/encrypted PDF input and any existing named, associated-only
or FileAttachment-annotation attachment, avoiding ambiguous extra invoice XML.
It neither decodes/re-encodes XML nor uses an invoice number as a filesystem or
response-header filename. No File, private URL, temporary tenant file, source
save, XML build, signing, receipt projection or counter change occurs in this
native application adapter.

Simplified generated originals may export before Reporting, using their actual
pending status. Standard requires matched clearance or the already verified
accepted303 Reporting fallback. Rejected/review documents cannot acquire a tax
PDF through a diagnostic-original switch. Normal diagnostic XML remains on its
separate explicitly named route. Historical export needs no current signing key
or dispatch rollout flag.

## Framework and template boundaries

The supplied render document is a transient native Document, not serialized
print JSON. The local Frappe15 `get_print` source and the public
[Frappe16 implementation](https://raw.githubusercontent.com/frappe/frappe/version-16/frappe/utils/print_utils.py)
were inspected for the `doc`, `as_pdf`, format and letterhead contract. The16
branch has additional renderer branches; inspecting its signature is not an
installed16 acceptance run. The actual engine/HTML/fonts/POS receipt and builder
paths remain installed qualification gates.

The framework may make its normal print Access Log and perform its normal GET
commit; this adapter neither disables that logging nor adds a commit. If a
renderer leaves foreign transaction writes/callbacks pending, the subsequent
owned custody read refuses to start and preserves that work. Tests explicitly
exercise this hold; a fake renderer's zero-write result is not a claim that the
installed framework never writes a log.

Current Print Format/Letter Head content is not an issuance-time layout archive.
Frozen document fields do not intercept arbitrary Jinja/Python/database master
lookups, later overriding hooks or external engines. Such templates and any
Letter Head fiscal text still require separate review. This does not close
all generic File/sidebar/direct print consumers or promise immutable branding.
Broader runtime/publication adoption remains part of workstream2.

The actual embedding API is documented by
[pikepdf](https://pikepdf.readthedocs.io/en/stable/topics/attachments.html).
The offline tests use installed pikepdf10.5.1 to create, reopen and inspect a
real blank-page PDF and extract its attachment. They do not execute an installed
ERP print engine, validate PDF/A, inspect an authentic printed layout or approve
all declared dependency versions. The existing legacy PDF/A metadata helpers
are not reused or upgraded by the native path.

## Qualification evidence

Local cases use actual publication/party/receipt admission with synthetic
framework and custody inputs, plus real pikepdf embedding. They cover document
codes388/381/383/386, Simplified pending/unknown/accepted and Standard cleared/
accepted303, exact selected XML bytes, print/read/format/head ACL, private URL
bridging through the real compatible RPC, unissued-vs-legacy behavior, stale
version/source/render/state/context refusal, language restoration, PDF bounds
and attachment ambiguity. Common permission tests cover15/16 signature shapes.

Private fixture-owned TCP-disabled MariaDB cases use all six actual saved entry
flows with their supported Company/device/linked owners and Batches/Live modes.
Thirty-eight positive cases combine real durable custody with a synthetic print
engine and real PDF attachment extraction. Five negatives cover current PRINT,
corrupt stored ciphertext, renderer failure, a separately committed source change
during rendering and preserved foreign pending writes. They assert no new File,
original, counter movement, application commit, build or authority request. The
registration/CA/metadata/amount/transport inputs remain synthetic.

Final counts and log paths are in STATUS.md. Early local failures exposed an
incorrect attempt to use the READ/WRITE-only ACL helper for PRINT and generic
fixture permission signatures. PRINT now has its own narrowly scoped helper;
the existing READ/WRITE contract was not broadened. No custody or offline guard
was weakened. The financial24091/117/32 reference was not rerun or rebaselined;
no calculation, tax, currency, XML/QR/signature algorithm or money value changed.
