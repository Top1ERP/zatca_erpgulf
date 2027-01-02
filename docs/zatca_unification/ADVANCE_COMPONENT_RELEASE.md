# Declared-charge advance metadata and recorded principal — DEV, 2027-01-02

## Shared fiscal interpretation

Advance selectors, detail enrichment and returned metadata now use the same
explicit fiscal-header observation as original-reference reading. Document
charges join taxable principal; declared VAT is read independently of native
`total_taxes_and_charges`. No invoice header or original tax amount is changed.
Missing component declarations preserve the legacy scalar source policy.

The positive principal metadata budget includes final saved item nets and
recorded Charge rows with their source account/cost centre. Declared mode can
represent several principal accounts; the legacy one-income-account restriction
is retained for its old source policy. A final item net of zero is not replaced
by its undiscounted original amount. VAT metadata includes only declared VAT
row identities and must exactly match their source total. These metadata rows
are neither posting authority nor a substitute for recorded GL.

Both budgets finish before the enrichment helper changes the in-memory child
row. An unsupported signed allowance or unexplained original cash/rounding
budget leaves that row unchanged. The existing advance-accounting review is
shown once in the user's language; its static diagnostic stays English. The
Arabic catalogue entry is reused; no language/site setting is changed.

## Actual ledger ownership

The recorded reader classifies positive declared Charge accounts as principal,
and only positive declared VAT accounts as VAT. It still checks account/party/
rounding-role collisions, actual posted vectors, currencies, dimensions,
attribution, previous allocations, funding and current locks. Account type is
never used to guess a tax role. Source fiscal net/VAT must reconcile with the
original GL pool. Original credit notes use their locked complete saved
declarations with return normalization; query-only legacy headers retain their
prior interpretation when no declarations exist.

The positive-only ledger planner is unchanged. Signed allowance principal is
explicitly held rather than passing negative weights into it. No original GL
or accepted artifact is regenerated. Full release takes each remaining recorded
base/account/transaction amount exactly, including its native cent tails.

## Reviewable monetary differences

With goods200, Actual charge20 and native VAT33, the ERP headers remain
`net_total=200`, `total_taxes_and_charges=53`, gross253. The advance's fiscal
metadata changes from200/53 to220/33. The invoice VAT itself stays33.

The frozen pre-increment caller bodies are from6b1d674 and have their own
source/fixture/function hashes. They execute against the same controlled native
source and unchanged positive ledger primitives. The original2e97708/240
fixture and all historical monetary review files remain untouched. Five
comparisons are retained in ADVANCE_COMPONENT_REVIEW_5.csv/json, all unapproved.

| Applied gross | Earlier allocated net / tax | Current fiscal net / VAT | Actual SAR GL effect |
| --- | --- | --- | --- |
| 0.03 | 0.02 /0.01 | 0.03 /0.00 | Deferred principal0.02→0.03, VAT release0.01→0.00 |
| 1.15 | 0.91 /0.24 | 1.00 /0.15 | Account amounts unchanged; the old tax label included the fee |
| 20.00 | 15.81 /4.19 | 17.39 /2.61 | Account amounts unchanged |
| 126.50 | 100.00 /26.50 | 110.00 /16.50 | Account amounts unchanged |
| 253.00 | 200.00 /53.00 | 220.00 /33.00 | Full original component vectors close unchanged |

The0.03 case is a real partial-release monetary difference, not mere formatting.
Separating the fee from VAT changes which recorded debt component is released
at that small amount. Gross and original VAT remain unchanged. The difference
requires the later financial/adoption review; passing local tests is not approval.

## Fiscal rules remain separate from accounting balance

The unchanged reference gate still checks rate-based prepayment VAT, agreement
between prepaid gross and reference base/VAT, and two-decimal reference money.
These are separate from conserving a recorded ledger pool. See the official
v1.2 BR-KSA-79/80 and BR-KSA-DEC-06 in the
[clean May2023 XML standard](https://zatca.gov.sa/ar/E-Invoicing/SystemsDevelopers/Documents/20230519_ZATCA_Electronic_Invoice_XML_Implementation_Standard_%20vF.pdf).
This increment does not infer a general solution for arbitrary partial/group
rounding or treat a balanced GL map as an accepted XML invoice.

## Qualification and remaining activation work

Raw separate ordinary-final and advance inputs precede unchanged pinned native
15/16 calculation. Source metadata and actual GL/PLE bodies cover SAR/USD,
foreign AR in DOC/Company currency, high-precision FX, Actual/net/quantity fees,
zero/15% VAT, full/half use, zero final goods nets and consecutive partial closure.
Private tests run the real release SQL, native merger, current application outer
posting hook and PLE services on fixture-owned DECIMAL(21,9) tables. They also
exercise a freshly native-calculated half credit note, repost and caller rollback.
The test boundary inserts actual native maps; it is not installed ERP posting.

Final counts/logs are in STATUS.md. All private SQL is registered owned Unix;
mandatory guards deny site initialization/network. No authority or installed
test is invoked. The source remains in the isolated development worktree.

Both initial-component-advance issuance guards remain in place. Complete
original/final financial emission, custody/funding composition, signed allowance
budgets, wider cash/fees/rounding/legacy provenance and Workstream3 accounting
requirements still need completion before activation. No live source/site/
service change, field migration or financial adoption. Installed15/16, SDK/
scanner and fictional Company restore/adoption remain separately gated.
