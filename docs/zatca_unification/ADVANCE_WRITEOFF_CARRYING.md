# Full write-off at recorded carrying amounts

Follow-up: [ADVANCE_PARTIAL_WRITEOFF.md](ADVANCE_PARTIAL_WRITEOFF.md) extends this
same planner to requested partial quantities and the native explicit balance
action. It preserves current native displayed shares and consumes the exact
remaining last base. The full-only restriction below records package345cddd;
the recorded-history follow-up in
[ADVANCE_WRITEOFF_HISTORY.md](ADVANCE_WRITEOFF_HISTORY.md) qualifies stored-GL
cancellation and nondeleting native repost/preview. Deletion-mode capture,
complete history/settings/worker lifecycle, funding attribution and the other
listed release requirements remain unfinished.

Workstream3 remains active. This follow-up replaces the preceding foreign-account
bulk-write-off hold with a qualified full-debt draft and currency handoff. It
does not close Dunning conversion, partial/manual write-off editing, original
advance funding attribution, all native lifecycle or other financial release
requirements. Adoption of the deliberate journal-field changes below still needs
financial review and the separately authorized installed rehearsal.

## Native settings determine the route

ERPNext15 and16 define `write_off_based_on` with default `Accounts Receivable`,
even on an ordinary Journal Entry. Its visibility condition is specifically
`doc.voucher_type == 'Write Off Entry'`. The custom draft/rate/GL route therefore
requires **Write Off Entry + Accounts Receivable + complete optional schema**.
An ordinary Journal Entry with the native default must not enter this route.
Accounts Payable, ordinary/manual journals, system FX journals and absent-schema
cases retain their native draft/rate/GL behavior.

Both parent metadata files and child amount/rate metadata files are pinned in
`receivable_writeoff_native_oracle.json`. Child exchange-rate precision is9 in
both source versions. Default Currency precision2 is an explicit test service;
installed settings/custom fields and other precision modes remain acceptance
requirements, not values guessed by the runtime.

The parent `write_off_amount` field is explicitly denominated in Company
currency. Its native **per-invoice** ceiling therefore compares with current
recorded base, not foreign account quantity. A150 SAR ceiling excludes a115 USD
debt carried at359.19 SAR;359.19 SAR includes that original, and562.22 SAR includes
both it and the562.22 SAR final. The selected total may exceed the per-invoice
ceiling, preserving the native per-invoice meaning. Company-account native
ceiling behavior remains unchanged. This foreign eligibility correction is a
deliberate difference from the original native account-quantity SQL condition.

## Actual ledger vectors, not reconstructed invoice rates

The shared read-only query now exposes `(base, account_quantity)` through
`read_invoice_reference_vectors`. Its earlier quantity API is a projection of
that same read, so negative payment references and Dunning keep their shape.
The reader still binds known advance roles to complete saved allocation/GL/PLE
packets. Candidate visibility, current account/company/customer ownership and
saved-header consistency remain the preceding write-off checks.

The pure planner in `receivable_writeoff_currency.py` takes the current recorded
vector for each full selected debt. Company-account base must equal quantity.
For a foreign account, its effective closing rate is `recorded_base / quantity`,
rounded through the installed journal field precision. Native quantity/base
rounding and multiplication must reproduce **both saved amounts exactly**.
Unrepresentable, nonpositive, non-cent, duplicate or mixed-company-currency
vectors require review. No tolerance, new market rate or VAT amount fills a gap.

| Recorded debt | Native invoice-rate/bulk risk | Qualified full write-off |
| --- | --- | --- |
| Original115 USD /359.19 SAR after fiscal/settlement allocation | Reapplying invoice rate3.123456 produces359.20 SAR | Quantity115 USD, base359.19 SAR, closing rate3.123391304 |
| Final180 USD /562.22 SAR | Adding source/final quantities supplies295 to a blank counterleg | Quantity180 USD, base562.22 SAR; total counterleg921.41 SAR |
| Ceiling150 SAR and debt115 USD /359.19 SAR | Comparing115 to150 admits the foreign debt | Compare359.19 to150; exclude it |
| Several foreign debts with different effective rates | Native first-foreign transaction unit can leave an inconsistent transaction total | Each account quantity stays separate; every transaction amount uses the proved company base |

The effective closing rate belongs to this write-off journal. It does not replace
the Sales Invoice conversion rate, original posting, tax rate, authority XML or
certificate. The counter-account remains unassigned in the generated draft, as
in the native tool; the user selects it. No expense/bank account is invented and
the draft is not saved or submitted by selection.

## Draft, rate and GL ownership

The existing Journal Entry RPC name/signature is retained. Its qualified route
prepares all rows before replacing the draft accounts: Customer/Sales Invoice
credit legs retain each account's quantity and actual company base; the one
counterleg is in company currency. Foreign rows enable native Multi Currency.
Totals and balance validation still run through pinned native monetary methods.

Native rate lookup executes, then the write-off guard rebinds its closing rates
from current debt. Native `set_amounts_in_company_currency` still performs field
conversion. Before rates or GL are accepted, the guard rechecks actual selected
invoices, identities, quantities and the full counterleg. A late real receipt,
changed saved header, another party/account or edited amount invalidates the
old draft. Historical selections and hidden flags cannot authorize stale money.

Native `build_gl_map` still generates references and all base/account amounts.
The new handoff checks every row/key/quantity/base against a fresh full-debt plan
before changing any transaction fields. Extra/missing/changed GL is rejected
without partial relabelling. Only then are transaction currency/rate set to actual
Company currency/1 and transaction debit/credit to their proved base amounts.
The journal header matches. This preserves each foreign account quantity while
avoiding the native first-foreign-currency aggregation problem. Ordinary/system
journal GL remains unchanged.

Candidate/header and ledger verification remain separate statements; the role
packet inside the ledger statement is coherent. No whole-submit isolation/locking
claim is made. Native transaction/permission/reference/posting ownership remains
in place; this code adds no commits, source repair or new authority transport.

## Qualification scope and remaining requirements

Owned native original/final fixtures provide actual GL/PLE/current headers for
both source pins, four collection levels and same/distinct final AR accounts.
Native rate/conversion/total/GL/currency and PLE creation/update bodies execute;
ORM insertion, master services and status/notifications are explicit seams. The
physical controls verify that reference GL, PLE base/account quantities and saved
outstanding close to zero. Original tax/non-AR postings remain unchanged. This
is stronger than a balanced draft, but is not an installed ERP submit/cancel or
complete custom-hook/permission/coexistence acceptance test.

Write Off Entry edits that cease to represent a full selected debt require
review; partial/manual editing needs a separate allocation/counterleg contract.
Ordinary journals continue native behavior. Base-only residuals with zero foreign
quantity and rates that cannot reproduce saved cents remain unresolved cases.
Historical/reposted/cancelled/reconciled journals and installed rate/precision
overrides remain required. External write-off resource attribution for a later
advance deduction is also unfinished: a write-off label cannot prove bank cash
or let unknown Journal Entry movements join the original funding budget.

Dunning with different invoice/account units still requires its own historical
conversion proof. The broader Workstream3 financial/legacy/runtime requirements
are retained. No Workstream4 transition or installed/SDK/scanner/adoption/authority
acceptance follows from this follow-up.

## Verification — 2026-12-28

The broad corrected-route run passed **437 cases in330.52 seconds**:76 write-off,
58 Dunning,138 payment/reconciliation selectors and165 native receipt/system-FX
regressions. The subsequent complete write-off rerun, after Company-currency
ceiling correction and final route narrowing, passed **90 cases in77.21 seconds**.
It replaces the earlier76-case subset and adds14 explicit ceiling controls,
qualifying451 distinct private cases across those runs. This is not a single
451-case combined run. The last unaffected consumer tests were not repeated just
for a larger count. The final affected local run passed **262 cases in44.22
seconds**. Registration is307 local /158 private /fixed81; fixed81 was not rerun.

The16 physical closure controls use both pins, four collection levels and
same/distinct AR accounts. Native GL/currency and PLE creation/update close base,
account and saved outstanding to zero while original tax/non-AR postings remain
unchanged. Late actual receipts, stale headers, edited quantity/party/counterleg
and changed native GL require review. Bad GL is not partially relabelled. Native
ordinary/AP/old-schema/system-FX routes retain argument/result/GL behavior.
Pure vector controls also keep unlike quantities separate and reject a rate
precision that cannot reproduce saved cents. No new fiscal/XML calculation is
claimed by these accounting controls.

Initial private failures identified missing child-precision metadata in the ORM
seam, then two assertions comparing a raw binary sum921.4100000000001 with the
exact currency total921.41. The seam now supplies native child precision; totals
are checked as exact saved decimal amounts, without tolerance or changed debt.
Native metadata review separately corrected actual runtime routing to Write Off
Entry and the Company-currency ceiling; the final runs above include those
corrections. They are implementation fixes, not fixture-only explanations.

All five immutable baseline/review/FX/principal witnesses match, native file/body/
parent/child metadata pins match, changed Python/JSON artifacts parse and diff
checks pass. The readonly live witness retains HEAD56e27b9, address hashd4360df7,
signature hashcf0729ae and the same earlier tooltip/sign_invoice dirty paths.
No live source/site/database/schema, Bench/worker, installed Company rehearsal,
SDK/scanner/adoption or authority API operation occurred. SQL belongs only to
fixture-owned TCP-disabled MariaDB with its registered private Unix socket;
mandatory guards deny site initialization and external network.
