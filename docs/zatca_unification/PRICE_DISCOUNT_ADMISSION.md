# Unit-price discount arithmetic at final financial admission

The newer [declared-component exclusive price source](COMPONENT_PRICE_PRESENTATION.md)
also binds gross/discount to native source fields for its explicitly qualified
Company-setting profile. It uses this arithmetic gate and narrows only that
source-ownership obligation below; generic and included-price modes remain open.

## Gap and resulting behavior

Final admission already checked the invoice line net against price, base
quantity and line allowances/charges. It did not independently verify the
discount nested under `cac:Price`. A formatter could change its gross price or
discount while retaining the final unit price, line net and VAT. The document's
ordinary monetary equations would still match.

The final gate now independently checks this price presentation. A single
discount must have a false indicator and a nonnegative amount in the invoice
currency, at the existing12-decimal unit-price precision. Gross price remains
optional; when provided it must be nonnegative and equal net price plus the
discount exactly. Duplicate/shadowed fields, nonfinite values, wrong currency,
excess scale or duplicate price discounts hold. The existing final-net equation
still applies independently to the price's base quantity.

The nested unit discount is never subtracted again from the line net or the
document total. Document allowances, charges and distributed invoice discounts
retain their original monetary ownership. No builder, source value, GL/PLE,
QR amount, rounding policy or accepted historical artifact is changed.

For example, net unit price100 with gross120 and discount20 is coherent; gross
120 with discount19.99 is not. A precision-preserving example uses gross
120.123456789012 and discount20.123456789012, still yielding100. The amount is
not rounded to document cents before this comparison.

## Primary reference and scope

ZATCA XML Implementation Standard v1.2, section9.3 and
BR-KSA-EN16931-07 distinguish the net unit price from gross price and its
discount. Section9.3 also specifies the separate line-net equation using price
base quantity. Reference: [official clean standard](https://www.zatca.gov.sa/ar/E-Invoicing/SystemsDevelopers/Documents/20230519_ZATCA_Electronic_Invoice_XML_Implementation_Standard_%20vF.pdf).

This is the currently generated discount-only price profile. The2023 document
also describes price-level charges; their source/presentation contract is not
implemented here. Price-level charges now hold explicitly instead of receiving
an unchecked financial admission. This is a documented admission change, not
a claim that the authority forbids them. Wider price/gross-presentation source
ownership remains Workstream3 engineering. In particular, this arithmetic
check does not claim that arbitrary self-consistent gross/discount values came
from native pricing masters.

## Qualification and boundaries

The new local controls cover Sales/POS15/16, SAR/USD, optional gross, price base
quantity, twelve-decimal arithmetic, altered amounts, indicator/direction,
currency, cardinality, missing/duplicate amount and nonfinite/scale errors.
Source and XML inputs remain unchanged. Existing POS presentation matrices and
mixed VAT component allocations are run with the final gate.

The real private issuance entry also receives formatter tampering after normal
formatting. Final native handoff must reject incorrect price gross/discount,
currency, duplicate or negative discount before HTTP, retained original or ICV
head advance. Both Sales/POS, currencies and15/16 source families qualify under
the mandatory offline guard, intercepted HTTP and fixture-owned Unix SQL.
The full affected three-file local selection passes3489 in79.96s and the three
private runtime/nonproduction files pass516 in38.93s. The100 new local controls
are also run as an overlapping targeted subset with2216 deselected. All48
formatter tampering cases pass. Logs and retained monetary witnesses are in
STATUS.md. No fixed81/UI or unrelated accounting-family rerun is claimed.

No installed posting, full signed SDK/scanner, authority or adoption acceptance
is inferred. No field/site/service setup, live modification or authority API
call. Retained financial reviews stay immutable and unapproved. Workstream3
remains active; the wider monetary/source/advance/history work is not closed.
