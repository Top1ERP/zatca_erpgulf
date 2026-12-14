"""Review the original 240-case financial simulation without changing its oracle.

Consumes the existing offline baseline suite's JSON summaries. No ERP/site,
database, XML writer or authority client is imported. This is a bounded review
of supplied monetary summaries, not full XML, accounting or regulatory approval.
Run the producing suite on the intended source before using this report.
"""

import argparse
from collections import Counter
import csv
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP, localcontext
import hashlib
import io
import json
from pathlib import Path


BASELINE = "2e97708e115e31c675182647d10829d6175e7449"
SCENARIOS = (
    "invoice-template-15", "invoice-template-two-taxes", "item-template-two-taxes",
    "item-template-mixed-rates", "invoice-template-mixed-rates", "zero-then-fifteen",
    "fifteen-then-zero", "item-override-zero", "item-template-zero", "invoice-template-zero",
)
MONEY = {
    "net": "TaxExclusiveAmount", "line_extension": "LineExtensionAmount",
    "gross": "TaxInclusiveAmount", "payable": "PayableAmount",
    "allowance": "AllowanceTotalAmount",
}
SCOPE = ("Original/current unsigned financial summaries on synthetic rows; "
         "no installed ERP, GL, SDK, authority, adoption or user approval.")


def number(value):
    """Keep exact decimal comparison independent of the process precision."""
    if isinstance(value, bool) or value is None:
        raise ValueError("financial_review_number")
    try:
        result = Decimal(str(value))
    except InvalidOperation:
        raise ValueError("financial_review_number") from None
    if not result.is_finite() or len(result.as_tuple().digits) > 64 or abs(result.as_tuple().exponent) > 64:
        raise ValueError("financial_review_number")
    return result


def amounts(summary):
    detailed = [row for row in summary["totals"] if row["subtotals"]]
    accounting = [row for row in summary["totals"] if not row["subtotals"]]
    if len(detailed) != 1 or len(accounting) != 1:
        raise ValueError("financial_review_tax_streams")
    # This currency interpretation belongs to the producing fixture, not to an
    # arbitrary imported invoice. The summary itself contains no currency attrs.
    result = {name: str(summary["monetary"]["cbc:" + field]) for name, field in MONEY.items()}
    result.update(vat=str(detailed[0]["tax"]), sar_vat=str(accounting[0]["tax"]))
    for value in result.values():
        number(value)
    return result


def scoped_findings(summary):
    """Independent group/line checks only; never round or repair the source."""
    findings = set()
    with localcontext() as context:
        context.prec = 160
        nets = sum((number(line["net"]) for line in summary["lines"]), Decimal(0))
        if nets != number(summary["monetary"]["cbc:LineExtensionAmount"]):
            findings.add("LINE_NET_SUM_MISMATCH")
        categories = list(summary["lines"])
        for total in summary["totals"]:
            groups = total["subtotals"]
            categories.extend(groups)
            if not groups:
                continue
            if sum((number(group["tax"]) for group in groups), Decimal(0)) != number(total["tax"]):
                findings.add("GROUP_TAX_SUM_MISMATCH")
            for group in groups:
                expected = (number(group["taxable"]) * number(group["rate"]) / 100).quantize(
                    Decimal("0.01"), rounding=ROUND_HALF_UP)
                if number(group["tax"]) != expected:
                    findings.add("GROUP_TAX_FORMULA_MISMATCH")
        if any(row["category"] == "S" and number(row["rate"]) <= 0 for row in categories):
            findings.add("STANDARD_ZERO_RATE")
    return sorted(findings)


def _sequence_changes(before, after, fields):
    if len(before) != len(after):
        return True
    return any(any((number(a[key]) != number(b[key]) if key in ("net", "tax", "rate", "taxable")
                    else a.get(key) != b.get(key)) for key in fields) for a, b in zip(before, after))


def review_case(row):
    old = amounts(row["original"])
    nominal_policy = row.get("nominal_money_policy")
    if nominal_policy is not None and (row["family"] != "nominal" or nominal_policy != "SOURCE_VALUATION_V1"):
        raise ValueError("financial_review_nominal_policy")
    legacy_nominal = row["family"] == "nominal" and nominal_policy is None
    findings = set()
    if row["case"] in ("invoice-template-two-taxes", "item-template-two-taxes"):
        findings.add("VAT_ACCOUNT_OWNERSHIP_UNRESOLVED")
    if legacy_nominal:
        # Preserve historical reports of the former VAT-only nominal model.
        # A new producer must explicitly identify saved-source valuation;
        # a policy marker is still not provenance or approval.
        findings.add("NOMINAL_ACCOUNTING_REVIEW")
    if row["xml_identical"] is None:
        if set(row["development"]) != {"blocked_code"}:
            raise ValueError("financial_review_blocked")
        return dict(id=row["id"], baseline_status="BLOCKED", old=old, current=None, source=None,
            amount_changes=[], other_changes=[], findings=sorted(findings | {"BLOCKED_" + row["development"]["blocked_code"]}),
            old_findings=scoped_findings(row["original"]), current_findings=[], approved=False)
    if type(row["xml_identical"]) is not bool:
        raise ValueError("financial_review_status")
    new = amounts(row["development"])
    changes = [field for field in old if number(old[field]) != number(new[field])]
    other = []
    for label, fields in (("LINE_NET", ("net",)), ("LINE_VAT", ("tax",)),
                          ("LINE_RATE", ("rate",)), ("LINE_CATEGORY", ("category",))):
        if _sequence_changes(row["original"]["lines"], row["development"]["lines"], fields):
            other.append(label)
    old_groups = next(total["subtotals"] for total in row["original"]["totals"] if total["subtotals"])
    new_groups = next(total["subtotals"] for total in row["development"]["totals"] if total["subtotals"])
    if _sequence_changes(old_groups, new_groups, ("taxable", "tax", "rate", "category", "reason")):
        other.append("VAT_GROUPS")
    if row["xml_identical"] and (changes or other):
        raise ValueError("financial_review_inconsistent_identity")
    if not row["xml_identical"] and not changes and not other:
        other.append("LEXICAL_OR_UNREPRESENTED_XML_CHANGE")
    source = {key: str(row["input"][key]) for key in ("net", "tax", "gross")}
    for value in source.values():
        number(value)
    if not legacy_nominal:
        for field, source_field in (("net", "net"), ("vat", "tax"), ("gross", "gross"), ("payable", "gross")):
            if number(new[field]) != number(source[source_field]):
                findings.add("SOURCE_" + field.upper() + "_MISMATCH")
    current_findings = scoped_findings(row["development"])
    return dict(id=row["id"], baseline_status="IDENTICAL" if row["xml_identical"] else "REVIEW",
        old=old, current=new, source=source, amount_changes=changes, other_changes=other,
        findings=sorted(findings | set(current_findings)), old_findings=scoped_findings(row["original"]),
        current_findings=current_findings, approved=False)


def review(raw):
    """Require the entire named original matrix, including blocked cases."""
    if not isinstance(raw, bytes) or len(raw) > 4 * 1024 * 1024:
        raise ValueError("financial_review_input")
    document = json.loads(raw, parse_float=str)
    if document.get("baseline") != BASELINE:
        raise ValueError("financial_review_baseline")
    expected = {(case, family, major, currency, distributed) for case in SCENARIOS
        for family in ("sales", "nominal", "pos") for major in (15, 16)
        for currency in ("SAR", "USD") for distributed in (False, True)}
    rows = document.get("cases", [])
    if len(rows) != len(expected):
        raise ValueError("financial_review_matrix")
    results = []
    for row in rows:
        if type(row["erp_major"]) is not int or type(row["distributed_discount"]) is not bool:
            raise ValueError("financial_review_matrix")
        key = row["case"], row["family"], row["erp_major"], row["currency"], row["distributed_discount"]
        identity = "-".join((row["case"], row["family"], str(row["erp_major"]), row["currency"],
                              "distributed" if row["distributed_discount"] else "none"))
        if key not in expected or row["id"] != identity:
            raise ValueError("financial_review_matrix")
        expected.remove(key)
        results.append(review_case(row))
    results.sort(key=lambda row: row["id"])
    return dict(scope=SCOPE, baseline=BASELINE, input_sha256=hashlib.sha256(raw).hexdigest(),
        accepted=False, status_counts=dict(Counter(row["baseline_status"] for row in results)),
        finding_counts=dict(sorted(Counter(code for row in results for code in row["findings"]).items())),
        cases=results)


def csv_report(result):
    output = io.StringIO(newline="")
    fields = ["id", "baseline_status", "amount_changes", "other_changes", "findings"]
    fields += [prefix + field for prefix in ("old_", "current_") for field in MONEY | {"vat": "", "sar_vat": ""}]
    fields += ["source_net", "source_tax", "source_gross", "approved"]
    writer = csv.DictWriter(output, fields, lineterminator="\n")
    writer.writeheader()
    for row in result["cases"]:
        record = {key: row[key] for key in fields[:5]}
        for field in ("amount_changes", "other_changes", "findings"):
            record[field] = ";".join(record[field])
        for prefix, section in (("old_", "old"), ("current_", "current"), ("source_", "source")):
            record.update({prefix + key: value for key, value in (row[section] or {}).items()})
        writer.writerow(dict(record, approved=False))
    return output.getvalue()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--report", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    result = review(args.report.read_bytes())
    args.output.mkdir(parents=True, exist_ok=True)
    (args.output / "review.json").write_text(json.dumps(result, indent=2) + "\n")
    (args.output / "review.csv").write_text(csv_report(result))
    print(json.dumps({key: value for key, value in result.items() if key != "cases"}, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
