# Recorded collection observations and resource budgets — 2026-12-19

Workstream3 remains active. This dependency adopts collection **rechecking** in
the direct recorded-release plan. It does not activate cash-transfer GL legs.
No live source/site, Company, schema, receipt, worker or authority call changes.

## Current observations, not paid-status inference

`advance_collection_evidence.observe_own_voucher_collection` receives the current
locked original/credit documents and their actual posted GL from the existing
reader. Declared POS payment accounts select recorded bank/cash counterlegs; their
base and transaction amounts must match the saved payment rows. Current account
currency, original company/customer/voucher, return target and recorded AR sides
must agree. Display `against` text is not consulted. The bank/write-off accounts
cannot overlap principal income, VAT, rounding or customer AR roles.

Cash is projected to the original AR account with its actual recorded currency
vectors and dimension keys. No conversion rate is recomputed. The residual AR
settlement is identified as write-off only if the saved write-off declaration,
recorded expense counterleg and whole residual AR aggregate agree. Its actual
AR dimensions are retained even when the expense uses another fallback cost
center. Unknown non-cash amounts remain explicitly unattributed; neither a net0
merged AR row nor an operational Paid status proves cash collection.

Non-POS observations make no claim that external Payment Entries do not exist.
Native change amounts remain unknown pending the separate change/rounding
contract. These observations authenticate no arbitrary input and authorize no
posting. External allocated receipts, loyalty, legacy attribution and complete
refund/source-mode integration remain required before writer adoption.

The direct release now carries these observations for the original and its
submitted direct credit notes. After native insertion, `verify_posted_releases`
reads them again under the existing lock scope and compares the observations,
as well as the fiscal component plan. Self-consistent changes to a saved payment
and its counterleg still hold if they changed during posting. No caller commit,
rollback, source amount, old GL or fiscal allocation is modified by this reader.

## Resource identity and a single cent budget

The framework-neutral `SettlementPart` distinguishes `cash` from `write_off`.
`plan_settlement_resources` shares one target across remaining resource kinds
using largest remainders, then uses the existing recorded-vector apportionment
inside each kind. It preserves actual base/account/transaction amounts and
dimensions and takes the exact last share. For225 cash plus5 write-off, a115
transfer uses112.50 cash and2.50 write-off. Write-off settles a receivable but
does not become received or refundable cash.

`plan_settlement_resources_reversal` first computes the total funded portion of
the remaining fiscal return, then shares that target across kinds. Reversing
each kind independently would refund.02 for a.01 return of an allocation funded
by.01 cash and.01 write-off; the new planner returns only.01 and closes both
separate original vectors across the complete reversal. The cash-only public
compatibility helpers delegate to this same implementation; their technical
codes and existing qualified results are retained.

`observe_settlement_pair` checks an allocation-bound Data marker, both exact AR
references, return target, voucher/company/customer/currencies and every vector
and dimension. Both sides must negate exactly. Its bounded marker is a tracking
identifier, **not an authorization token**. Pair shape alone proves no funding;
the live direct fiscal reader still rejects unbound extra receivable legs. The
funding pool/history verifier and actual paired writer remain to be integrated.

## Qualification and boundaries

- 86 pure kernel cases passed, including19 new resource-kind/return cases:
  `/tmp/zatca-axis3-resource-kernel-first.log`.
- 341 local kernel/native-pipeline/reference/reversal/balance cases passed:
  `/tmp/zatca-axis3-resource-reader-local.log` (includes the86 kernel cases).
- 106 private SQL cases passed (32 new observation/pair/drift cases and74 existing
  recorded-release cases): `/tmp/zatca-axis3-resource-reader-private.log`.
  Both native15/16 monetary builders and merger bodies execute on fixture-owned
  DECIMAL tables; source ORM, master lookup and insertion remain explicit seams.

These are engineering checks, not installed ERP, SDK/scanner, fictional-company
or authority acceptance. The offline guard denies external network/site init;
only an owned temporary TCP-disabled MariaDB is used. Original financial oracles
and both240-case review matrices are unchanged. Cash writer/return funding,
native final settlement rounding and the remaining WORKSTREAM_3 requirements
are still open; no next-workstream transition is claimed.
