# Foreign Dunning: a balanced native draft can contain an unrepresentable tail

This follows [ADVANCE_DUNNING_PAYMENTS.md](ADVANCE_DUNNING_PAYMENTS.md).
Workstream3 remains active. The underlying bank/FX disposition is not solved by
an admission guard, nor does a guard approve the entire financial workflow.

## Native accounting observation

Both pinned native15/16 constructors produce the same foreign control after
the original principal has fallen to10USD and10USD of fees remain. At saved
rate3.123456 the Customer quote is20USD and native Company bank/base money is
62.47SAR. The native GL builder produces these base movements:

| Account/reference | Debit SAR | Credit SAR | Account quantity |
| --- | ---: | ---: | --- |
| Bank | 62.47 | 0 | 62.47SAR |
| Original invoice AR reference | 0 | 31.23 | 10USD |
| Dunning income | 0 | 31.23 | 31.23SAR |
| Unallocated Customer AR | 0 | 0.01 | Positive USD fraction below0.01 |

The Company map balances and `difference_amount` is zero. Nevertheless, the
extra Customer quantity is outside the recorded cent contract. It is not a
second fee, an allocated principal amount or proof of closed cash. These tests
execute the original native GL monetary/metadata bodies up to the declared
insertion boundary. They do not prove installed GL validation, numeric field
precision persistence, account statement reconciliation or an accepted final
cash disposition.

## Scoped admission

For a Payment Entry carrying a nonzero attributed Dunning fee, validation and
the before-submit guard require the unallocated Customer amount to be
representable under the same recorded cent contract. The diagnosed fraction
requires one existing localized review outcome and an English diagnostic
`receivable_dunning_payment_unallocated_precision`.

The unsaved native draft remains available for diagnosis. The guard does not
round its unallocated amount to zero, change bank receipts, invent a fee/FX/tax
or Round Off leg, or mutate posted history. Representable overpayments remain
unchanged. Unattributed ordinary native payments do not acquire this policy.
They also avoid optional-schema and source-ownership discovery entirely. When
the optional advance schema is incomplete/absent, the attributed validation and
amendment adapters return to native handling as the constructor already does.
No fallback custom-field migration or alias repair runs during those calls.
The constructor's original14 ownership/money postcondition fault controls,
fees/capacity/permissions/locks/status and caller rollback controls are retained.

An explicit source-carrying/bank/FX reconciliation policy and corresponding
native save/submit/cancel/repost/account-statement proof remain necessary before
this foreign workflow can be called complete. A zero difference or successful
preview must not be used as substitute evidence.

No live source/site/config/schema, service, installed or dummy Company, SDK or
authority endpoint is used. SQL remains fixture-owned and TCP-disabled under
the mandatory offline guard.

## Verification

Final affected local selection:200 passed in30.27s, including explicit disabled
schema/native-amendment no-discovery controls. Final current-payment private
selection:120 passed in85.25s. Those120 include the preceding112 and must not be
added to them. The two additional native15/16 GL controls reproduce the tail,
then prove the guarded operation emits one review, mutates no draft money and
writes no GL/PLE/Dunning changes. Six additional controls retain representable
unallocated amounts and refuse fractional amounts without normalization.

Changed Python parses and diff checks pass. The five immutable financial
witnesses and read-only live HEAD/dirty/address/signature witnesses are retained.
No installed lifecycle, complete cash/FX disposition, Workstream3 closure or
transition to the next workstream is claimed.
