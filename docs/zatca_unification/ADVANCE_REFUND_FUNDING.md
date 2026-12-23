# Recorded advance refunds and realized exchange

Workstream 3 remains active. This development package extends the current
original-allocated receipt reader to Customer Pay refunds with negative Sales
Invoice allocations. It changes no live source, site, schema, document, worker
or credential. No authority API or installed-company rehearsal is used.

## Shared receipt and refund contract

The saved Pay header selects `paid_to` as its party account and `paid_from` as
its bank. For separate advances, the reader independently proves the actual
Payable account, original Receivable account, saved reference/child, dates,
currencies, dimensions and both clearing sides against current GL and PLE.
The own advance debit and original invoice debit reverse the Receive sides;
the clearing counterpart is a credit. The normalized ordinary view exists only
after that proof. It never writes a replacement GL, PLE or reference.

The signed resource budget is shared with Receive. Original-allocated refunds
reduce original funding once. A 230 receipt followed by a 50 original-allocated
refund leaves 180 available. If the outgoing bank payment is 115 but only 50 is
allocated to this original, the other 65 remains on the payment/advance account;
it cannot be charged against this original's funding as well. Insufficient net
funding and a refund that invalidates recorded transfers still require review.

All six physical debit/credit currency fields must follow the actual native
direction before normalization. Negative or opposite-side fields cannot be
hidden by preserving only debit-minus-credit and a matching aggregate PLE.
English diagnostics and the existing translated aggregate display are reused.

## Realized exchange and native caller proof

The FX reader now selects the Pay party account from `paid_to`, or from the
saved invoice-reference account for separate advances. It retains the same
saved system journal/header/index/account/date, complete GL and active PLE proof
used for Receive. Only the recorded base correction joins the actual receipt
AR; foreign quantity stays zero. No current exchange rate is fetched or used
to reconstruct funding. Positive Pay FX allocations remain explicit review
until their distinct native sign/offset attribution is qualified.

The pinned ERPNext 15/16 `make_exchange_gain_loss_journal` and
`is_payable_account` bodies are now executed as well as the original creator,
Journal Entry validation/GL, Payment Entry metadata/clearing and native final
posting/PLE/outstanding consumers. The caller chooses its own sign, account,
reference and index, then queries actual owned Journal Entry/Account tables to
avoid a second journal. No handcrafted direction substitutes for that proof.
The native 16 project field and actual Payable master lookup are supplied as
metadata seams; they are not monetary corrections or installed lifecycle proof.

For a 230 USD receipt whose recorded invoice basis is 718.39 SAR, a 115 USD
refund has a recorded 359.20 SAR basis; the remaining funding basis is 359.19
SAR. The planner retains that recorded remainder. It does not duplicate the
receipt, reverse the whole realized gain/loss, or rewrite old fiscal values.
Qualified financial XML remains byte-identical. Partial final credits reverse
only the already funded share; receipt and exchange GL stay unchanged.

Both REPEATABLE READ and READ COMMITTED cases change a saved refund/reference
and its actual exchange/GL/PLE after the caller's older ordinary snapshot. The
current locking reader uses the committed refund and preserves transaction
ownership. Missing/conflicting journals, wrong account/base/PLE and inconsistent
reference direction hold before extending the caller's map.

## Required remaining accounting work

Two independently rounded 115 USD native refunds can have a combined basis of
718.40 SAR against the original 718.39 SAR. The recorded external AR then has
zero foreign quantity and a 0.01 SAR debit remainder. The explicit test reproduces
that result on both pins and both account modes; current resource admission
holds it as `advance_cash_overdrawn`. This is a characterization of unfinished
settlement-rounding work, not approval of the residual or a finished refund
lifecycle. Do not mask it as cash, VAT, tolerance or an automatic write-off.

Native invoice eligibility, reconciliation, cancellation/reposting and report
lifecycles still require their complete engineering and separately gated
installed acceptance. Payment Entry reverse references, order/Advance Payment
Ledger origins, local/third-currency FX, local-party separate refunds, mixed
offsets, external taxes/deductions/charges, signed dimension reclassifications,
ambiguous historical vectors and the distinct native final-payment cent remain
open. The original 240 and nominal 80 financial differences are not approved by
these tests. Workstream 4 has not started.

## Verification

The final affected local run passed all 560 cases in 176.95 seconds across the
journal/payment currency, advance reference/component/settlement/reversal budgets,
joined financial pipeline and issuing observation suites. This includes 12 new
native negative-Pay currency cases.

The final private run passed all 827 cases in 589.97 seconds across the exchange,
separate/ordinary external receipt, account bridge, outstanding refresh, ledger
posting/release, paired settlement, collection evidence and native receivable/
payment consumers. It includes 124 new cases: 90 FX refund/caller/current-read/
return/cent cases and 34 separate-account refund/direction cases. The four cent
cases prove the explicit unfinished-rounding hold, not a closed settlement.

The registered selection remains 301 local suites / 152 private suites / fixed
81. The fixed profile was not rerun. Original financial baseline manifest,
historical/current 240 review, frozen FX and principal witnesses match their
prior SHA-256 values. The live checkout stays at
`56e27b97dd5b309205a09bfb2b05268e02632f12` with only its pre-existing tooltip
change; its customer-address source witness is unchanged. No installed ERP,
SDK/scanner, fictional-company, authority or deployment acceptance is claimed.

The mandatory offline guard denies external network and site initialization.
All SQL tables and connections belong to a newly created TCP-disabled fixture
server with its own Unix socket. Source/ORM/master/status/insertion services
remain explicit seams; no tenant database is discovered or opened.
