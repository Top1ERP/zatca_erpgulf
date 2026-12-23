# Recorded realized exchange and receipt funding — 2026-12-21

Workstream3 remains active. This package joins qualified receipt-reference FX
journals to the same recorded funding budget and corrects newly prepared system
FX journal currency identities in DEV. No live source/site/schema, Company,
worker, installed rehearsal or authority call changes. Adoption remains gated.

Follow-up: [ADVANCE_REFUND_FUNDING.md](ADVANCE_REFUND_FUNDING.md) extends the
qualified signed Pay refund reader and executes the original native journal
caller/duplicate query. Its cumulative refund cent remains required work.

## Native journal findings and deliberate monetary-field changes

The qualification pins native15/16 `create_gain_loss_journal`, JournalEntry rate
lookup, amount validation, totals and GL builder in an isolated namespace. The
creator binds its customer leg to Sales Invoice/reference index and its expense
leg to Payment Entry/the same index. Saved references and actual ledger are
required; neither a linked document field nor the system-generated flag alone
proves that a journal belongs to this collection.

Native base-only system FX journals can retain zero company-currency expense
account amounts even when their recorded base amount is100.80SAR. The native
GL builder then selects the first foreign account as transaction currency. Its
foreign AR quantity remains0, while the local expense acquires a foreign
transaction amount, producing a transaction imbalance despite balanced base.
Exact native positive/negative reproductions are retained as characterization.

The existing ZatcaJournalEntry override now completes local account identities
after native validation and expresses base-only system exchange GL transaction
vectors in company currency at rate1. Foreign account quantities remain0;
native base amounts, profit/loss, bank/cash, references and tax amounts are
preserved. The company-currency expense account amount deliberately changes
from0 to its recorded base amount, and transaction fields/currency deliberately
change from the inconsistent native foreign vector to the balanced company
vector. These changes require adoption review; they are not unchanged-output
claims. Manual/non-system/ordinary journals delegate unchanged.

Native reference subtraction may yield100.80000000000001. The Document adapter
uses the native field precision/rounding callback before validating currency
identity. It preserves the native raw base input, assigns the same native field
value used by the GL builder, and adds no FX lookup/division or rounding policy.
Unknown foreign quantities, mixed sides, local identity conflicts, missing
company currency or unbalanced base hold before partial changes. A GL handoff
cannot silently diverge from unprepared saved account amounts.

The new review is displayed through translation (Arabic CSV entry supplied),
while diagnostics retain their English source and static error code. This work
does not run save/repost/repair on any existing record.

## Current receipt/journal provenance

The external reader discovers active Payment Entry and Journal Entry references
against the locked original. A source-referencing journal must belong to a
discovered receipt. Unknown/manual/orphan references hold. For a receipt with
nonzero saved reference FX, its active expense references discover the complete
FX journal set; missing or duplicate reference attribution holds.

Saved journal headers/accounts are loaded with `for_update=True`; complete active
GL and active PLE use current locking reads. Header company/status/type/system
flags, actual account/currency/customer, both native reference types/names and
the exact saved reference index must agree. Each saved base difference equals
the original-side GL correction. GL matches saved accounts/reference/detail/
dimension/date and all monetary fields. Only coherent company-currency FX GL
at rate1 is admitted. Actual receivable PLE matches its base/zero foreign account
quantity and posting date. Historical incoherent currency vectors are held,
never reconstructed or normalized by the reader.

The proven FX leg carries base value but no foreign AR quantity. Its immutable
observation joins the receipt's original AR movement once, after actual receipt
GL/PLE proof. Ordinary and separate-account receipts share the same funding
contract. Separate payable clearing is independently proved before that view.
Other invoice FX is verified but supplies no original funding. Posted guards
recheck the complete saved receipt/journal observations even if their net
funding/fiscal vectors are unchanged. Consumed Journal Entry reads also join
the generic issuing dependency observation, including native child drift.

For115USD collected as460.00SAR with a100.80SAR realized exchange debit on the
original AR, source funding is359.20SAR/115USD. At a lower receipt rate,
287.50SAR cash plus the71.70SAR AR exchange credit yields the same359.20SAR/
115USD funding basis. Bank and profit/loss remain separately recorded. No cash
or gain is invented and no amount is converted at a current master rate. The
final transfer, outstanding refresh and exact return reversals reuse the
existing paired writer/budgets; current financial XML stays byte-identical.

## Boundaries still open

Qualification currently covers Receive receipts with foreign AR currency equal
to the original invoice currency, ordinary/separate accounts, both signs of
realized FX, same/local final AR, partial/full receipts, multiple opposite-rate
receipts, final returns and current RR/RC reads. An FX correction in a different
AR dimension key is explicitly held instead of collapsing or moving its signed
base-only reclassification. A future signed-component planner must preserve it.

Separate/ordinary FX Pay/refund and reverse references, local/third-currency AR
FX, order/Advance Payment Ledger origins, invoice/credit offsets, receipt-local
FX deductions/taxes/charges, unknown historical currency/date attribution and
full cancellation/repost/report lifecycles remain required. This is not the
separate native fully paid final-cent disposition, nor approval of the original
240/nominal80 differences or a Workstream4 transition.

Only pinned native monetary/metadata bodies and owned SQL consumers execute.
ORM/master/region/app-field/insertion/status services remain explicit seams.
Journal lookup/creator are in a distinct test namespace, avoiding replacement of
receipt/source methods. Private MariaDB has TCP disabled and an owned Unix socket;
DDL precedes every voucher. The mandatory guard denies network/site initialization.
Installed ERP15/16, SDK/scanner, fictional-company and adoption acceptance remain
separately gated.

## Verification evidence

The broad private run passed all703 cases in436.56s, including75 new realized
exchange receipt cases and628 existing cases. The owned SQL fixture exercised
both pinned native versions, complete saved journal/GL/PLE bindings, paired
posting, native outstanding consumers, returns and current-read guards.

The broad local run passed535 cases and exposed one new test assertion that
incorrectly expected an internal error code in the localized display message.
Only that assertion was corrected to inspect the exception's code property;
the complete22-case issuing observation suite then passed. Across these runs,
536 distinct local cases are qualified. No product code changed between them.
The mandatory guard denied external network and site initialization throughout.

The registered manifest is301 local /152 private /fixed81; fixed81 was not
rerun for this package. The original financial, historical/current240 review,
FX and principal fixture hashes remain unchanged. The live checkout remains at
56e27b97dd5b309205a09bfb2b05268e02632f12 with only its pre-existing tooltip change;
its customer-address source witness is unchanged. No installed-site, SDK,
authority, worker or deployment operation was performed.
