# Native16 tax applicability — DEV contract

Workstream3 remains active. This increment distinguishes a genuinely zero VAT
rate from an explicitly inactive companion component. It does not change saved
amounts, classify a missing VAT source as exempt, or approve any financial delta.
No installed Company, working application or authority API is used.

## Source and representation

The immutable ERPNext16 commit is
`ade850bbd6a7412e9994a9637d2c5c713771632a`. The pinned source finding and full-file
hashes are retained in [NATIVE_V16_NOT_APPLICABLE_FINDING.md](NATIVE_V16_NOT_APPLICABLE_FINDING.md).
The additional `native_tax_applicability_oracle.json` pins the complete decorated
`get_item_tax_map`, actual `NOT_APPLICABLE_TAX = "N/A"` assignment and physical
detail projection bodies. Existing numeric/body pins remain unchanged.

The original producer applies same-Company template child `not_applicable` to
the item/account map. Its real tax controller omits that component's physical
detail. Numeric zero instead emits a detail. The qualification executes those
bodies, their actual argument validator, full tax/discount recomputation and
the original physical-name projection. ORM registration/naming/insertion and
master/metadata services are explicit fixture boundaries. Source excerpts under
the available framework are not installed ERPNext16 acceptance.

The shared index now stores explicit inactive pairs separately from numeric
rates. `applicable(item, account)` returns false for a qualified inactive pair;
`rate(...)` rejects that pair. It never manufactures a zero. A missing physical
pair requires the exact saved `N/A` declaration for that item/account. Unmarked,
duplicate, dangling, empty and malformed sources retain holds. Complete numeric
tables do not read stale item maps, and v15's numeric indexing is unchanged.

## Fiscal ownership and admission

The existing optional `custom_zatca_vat_account` still selects exactly one
applicable template component. Other components may be numeric zero or have an
explicit valid native checkbox. Their inactive stored numeric percentage does
not become a VAT observation. Selecting an inactive component holds, including
when its stored rate is zero. No category/reason is invented from the flag.

Every selected physical VAT pair still needs its numeric observation. Other
active positive components remain unsupported role conflicts. A fully unused
invoice account is admitted only when inactive for every item and its recorded
tax amounts reconcile to zero. A merely unused numeric-zero account retains its
previous role hold, including its existing diagnostic. Company/classification,
rate, per-account amounts, group VAT, gross and SAR-accounting checks remain.

Sales, POS and the final exact-XML gate share this contract. The positive new
admission is an intentional source-selection change: native16's explained
omission previously held. The same source now yields exactly the financial XML
of its equivalent numeric-zero companion control, or the same financial hold.
No price, discount, tax, gross, GL/PLE or historical original is repaired.

The existing selector description and new review key have Arabic display
translations; diagnostics remain canonical English. Old translation keys stay
available for integrations. No field, default, schema migration or feature flag
is added, and no existing field is migrated on a working site.

## Qualification and concrete limits

- The native comparison covers 768 contexts across Sales/POS, SAR/USD,
  inclusive/exclusive pricing, no/Net/Grand discounts, returns, quantities1/3,
  both native rounding methods and row-rounding modes, and rates15/15,5/15,
  0/15 and0/0. Each computes both native inactive and numeric-zero controls.
  Exact XML or hold diagnostics agree; independent cent equations additionally
  establish required holds. This does not resolve native Grand/row-rounding
  disagreements by accepting both controls indiscriminately.
- Additional native controls cover fully unused accounts and invalid source
  markers, selected inactivity, malformed flags, Company mismatch, duplicate/
  dangling identities, hidden monetary rows and actually active second taxes.
  Unit controls preserve numeric zero, immutable indexing, strict JSON and
  v15 rejection of a native16-only sentinel. Input snapshots and save mocks
  verify that rendering does not rewrite source data.
- New private qualification composes32 cases through actual ordinary/worker,
  Debug and saved-Sales single/all Compliance entries with owned Unix SQL.
  Positive sources retain net180/VAT18/gross198; unexplained omissions hold
  before Production issuance/transport. Cold Debug keeps head0 and creates
  only its private attachment. Compliance requests are intercepted locally,
  retain their dedicated test-attempt counter (also on local failure), and
  never acquire a Production original/head. All temporary payloads disappear.
  Automatic Company samples keep their separate path; existing regressions
  exercise it rather than claiming that this saved-invoice change rewrites it.
- The final private selection passes352 in21.59s, including the32 new cases and
  existing financial admission/nonproduction controls. The numeric producer
  passes3120 in45.34s. Its3072-case input hash and12-outcome CSV remain exact;
  only the producer identity in review metadata is refreshed. Approval remains
  false. Runs are separate and must not be added as unique customer scenarios.

Final22-file local regression passes9876 in118.47s; the separate guard/manifest
selection passes87 in0.70s. Registration is321 local/174 private/1 UI. Five
immutable financial witnesses and read-only live source witnesses match;
changed/new Python syntax and the diff check pass. Unchanged fixed81/UI and
unrelated private accounting families are not rerun. Local logs (not release
artifacts or authority receipts) are:

| Selection | Log under `/tmp` |
| --- | --- |
| Final local9876 | `zatca-axis3-native-applicability-local-final.log` |
| Final private352 | `zatca-axis3-native-applicability-runtime-qualified.log` |
| Numeric3120 | `zatca-axis3-native-applicability-numeric-regression.log` |
| Guard87 | `zatca-axis3-native-applicability-guard.log` |

Final local regression and publication witnesses are also recorded in STATUS.md.
The first native matrix run exposed uncaught expected financial holds in its
test adapter; only that adapter was corrected. Private Debug comparison needed
bytes, and a test initially assumed rejected Compliance attempts did not consume
their dedicated counter; runtime counter behavior is preserved. The broader
regression identified an unintended extra-account diagnostic change; the old
`tax_roles` diagnostic is restored without admitting the source.

Generic freight/retention/deduction roles, several active components per item,
native rounding dispositions, full accounting/report/legacy/retry obligations
and the rest of WORKSTREAM_3 remain open. No Workstream4 transition, installed
ERP15/16, SDK/scanner, fictional-company rehearsal or adoption is inferred.
