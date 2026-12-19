# Advance receivable consumers — 2026-12-19

Workstream3 remains active. This increment adds diagnostic qualifications, not a
change to accounting policy. It joins actual application component releases and
pinned ERP15/16 monetary/cash builders to native Payment Ledger mapping and the
native `update_outstanding_amt` SQL consumer. Only fixture-owned temporary SQL
is changed. No installed lifecycle, real Payment Entry, site, report execution,
authority request, user balance correction or rollout is performed.

## Concrete outstanding findings

Both advance and final have230 transaction-currency gross. The final consumes115
of the advance. These are native consumer results, after ordinary final entries,
the actual recorded-component release, and optional native POS cash legs:

| Source cash / final cash | Current against-advance release: advance / final outstanding | Test-local candidate against-final: advance / final outstanding |
| --- | --- | --- |
|0 /0 |115 /230 |230 /115 |
|230 /0 | -115 /230 |0 /115 |
|230 /115 | -115 /115 |0 /0 |

Amounts above apply to SAR/SAR and USD/USD. The24-case matrix also covers USD
invoices with a SAR receivable at3.123456, both native versions, and both cash
states on each invoice. The native SQL updater and native Payment Ledger mapping
agree for every voucher. Total party receivable stays unchanged by the candidate;
its assignment between vouchers changes. A whole-map balance alone therefore
cannot prove the final invoice has the right outstanding amount.

The paid-in-POS/no-separate-Payment-Entry scenario now has a concrete unmatched
per-voucher result to resolve. The unpaid-source row alone does **not** prove that
the existing policy is wrong: the separate linked-Payment-Entry workflow must be
joined before choosing a rule for that source.

The FX case also proves that simple retargeting is incomplete. Native principal
is718.39SAR. The first recorded release credits359.20SAR, leaving359.19SAR on
the candidate final. Native POS cash115USD converts independently to359.20SAR.
The candidate final therefore retains **-0.01SAR**, although its USD transaction
balance is zero. This does not justify changing VAT, fiscal allocation, the
original FX rate or historical posted cents. Native settlement/FX/rounding policy
still needs to own the remaining cent.

## Existing source contract prevents an unconditional fix

Source inspection identifies several different consumers:

- `advance_deduction.populate_zatca_advance_deductions` explicitly keeps fiscal
  advance allocation independent of native cash allocation.
- `advance_payment_entry._validate_payment_entry_source` requires a receipt used
  to create an advance invoice to be fully unallocated initially.
- Its linked-receipt validator permits subsequent allocation to submitted final
  invoices consuming that advance, and prohibits allocating the linked receipt
  directly to the original advance or an unrelated invoice.
- `ZatcaSalesInvoice.set_status` closes the operational advance status without
  changing its ledger outstanding. Advance receivable/report/reconciliation
  adapters filter the marked originals; they do not mathematically transfer the
  release credit to the final invoice.

Thus `Paid`, QR, accepted ZATCA status, fiscal PrepaidAmount and a linked receipt
name do not by themselves establish where actual cash was posted. Globally
retargeting all release credits to the final could count an independently
allocated native receipt again. This increment deliberately does not implement
that unsupported rule. The24-case proof contains no native Payment Entry
creation/posting or full report runner, and cannot qualify that workflow.

## Required implementation sequence within workstream3

1. Classify actual collection from current recorded settlement rows and a
   verified linked-receipt identity/allocation history, under the existing
   deterministic source locks. Separate POS-settled, linked-unallocated,
   subsequently allocated, partially settled and historical unknown cases.
   Never classify collection from operational status or a current template.
2. Join the full native linked-Payment-Entry posting/reconciliation path and
   native final payments/write-off/outstanding. Specify one assignment policy
   for each proven collection mode; fiscal and actual cash budgets must remain
   distinct and must not consume the same receipt twice.
3. If a new mode retargets the release to the final, retain an explicit original
   advance/allocation provenance for every posted component. The current reader
   uses the against-advance receivable to detect orphaned active postings; that
   check cannot simply be deleted. A removed child/changed parent must not make
   a still-active release disappear from its source budget. Review schema and
   compatibility before adding a new posting representation.
4. Reconcile local-account versus transaction-currency cash cents using the
   native FX/rounding mechanism, without moving a VAT cent or rewriting earlier
   GL. Preserve current recorded pools and all original posted components.
5. Execute all modes through actual native consumers, partial/multiple advances,
   linked receipts, returns/cancel/repost, reports and rollback. Preserve old
   posted representations or hold explicit legacy review; do not silently
   rebuild financial history or transfer existing credits during upgrade.

These are engineering requirements, not a request for permission or an external
acceptance gate. Installed ERP/fictional Company qualification remains separately
gated after authorized source development. No workstream4 transition.

## Evidence and bounds

`test_advance_receivable_projection_mariadb` is registered in the private manifest.
It executes pinned full native outstanding updater bodies in addition to the
previous native GL/Payment Ledger functions; each native file/function hash is
checked at the existing v15/v16 commits. The v16 outstanding-DocType constant is
read from that pinned source, not imported from the installed v15 package.

SQL uses the test's own GL/header tables. Master/account/ORM insertion and status
updates are explicit seams; status calls are observed, not an installed lifecycle.
The candidate changes only a reference in that same private test database; it
does not alter application source or imply that existing data should be relinked.
The tests assert **characterized discrepancies**, not fiscal acceptance. Passing
them proves the finding is reproduced consistently, not that it is fixed.

Final compatibility runs:

| Run | Result | Log |
| --- | --- | --- |
| Native consumers, recorded-release SQL and posting, three suites |88 passed /31.61s |`/tmp/zatca-axis3-receivable-consumers-final.log` |
| Existing native financial pipeline with the extended pins |125 passed /31.47s |`/tmp/zatca-axis3-receivable-pins-local.log` |

The88 includes24 explicit discrepancy characterizations and64 existing
release/posting cases. It is not88 approved reconciliation scenarios. No fixed
profile/browser repeat is claimed for this test-only increment. The six baseline function
closures, original financial review matrices, recorded component policy and all
application production modules are unchanged by this diagnostic increment.
