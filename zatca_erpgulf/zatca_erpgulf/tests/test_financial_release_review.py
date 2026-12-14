"""Independent review diagnostics; no generated output is financial approval."""

import copy
import csv
from decimal import localcontext
import io
import json
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from tools import review_financial_baseline as review

from zatca_erpgulf.zatca_erpgulf import historical_financial_xml as financial_xml, posxml, pos_final
from zatca_erpgulf.zatca_erpgulf.tests.test_baseline_tax_compatibility import (
    MODULES, fixture_data, input_snapshot, original_namespaces, render,
)
from zatca_erpgulf.zatca_erpgulf.tests.test_historical_financial_xml import complete_fragment
from zatca_erpgulf.zatca_erpgulf.tests.test_nonproduction_isolation import fail


def sample(*, family="sales", case="invoice-template-15", identical=True):
    summary = dict(totals=[dict(tax="30.00", subtotals=[dict(taxable="200.00", tax="30.00",
        category="S", rate="15.00", reason=None)]), dict(tax="112.50", subtotals=[])],
        monetary={"cbc:" + field: value for field, value in (
            ("TaxExclusiveAmount", "200.00"), ("LineExtensionAmount", "200.00"),
            ("TaxInclusiveAmount", "230.00"), ("PayableAmount", "230.00"), ("AllowanceTotalAmount", "0.00"))},
        lines=[dict(net="100.00", tax="15.00", category="S", rate="15.00") for _ in range(2)])
    return dict(id=case + "-" + family + "-16-USD-none", case=case, family=family,
        erp_major=16, currency="USD", distributed_discount=False, xml_identical=identical,
        original=summary, development=copy.deepcopy(summary), input=dict(net=200, tax=30, gross=230))


def matrix():
    rows = []
    for case in review.SCENARIOS:
        for family in ("sales", "nominal", "pos"):
            for major in (15, 16):
                for currency in ("SAR", "USD"):
                    for discount in (False, True):
                        row = sample(case=case, family=family)
                        row.update(erp_major=major, currency=currency, distributed_discount=discount)
                        row["id"] = "-".join((case, family, str(major), currency, "distributed" if discount else "none"))
                        rows.append(row)
    return dict(baseline=review.BASELINE, cases=rows)


def test_equal_summary_and_matching_source_never_become_approval_or_mix_currencies():
    result = review.review_case(sample())
    assert result["baseline_status"] == "IDENTICAL" and not result["findings"]
    assert result["old"]["vat"] == "30.00" and result["old"]["sar_vat"] == "112.50"
    assert not result["approved"]


def test_new_nominal_policy_compares_saved_source_without_reinterpreting_historical_reports():
    row = sample(family='nominal', identical=False)
    row['input']['gross'] = '229.99'
    assert 'NOMINAL_ACCOUNTING_REVIEW' in review.review_case(row)['findings']
    row['nominal_money_policy'] = 'SOURCE_VALUATION_V1'
    current = review.review_case(row)
    assert current['findings'] == ['SOURCE_GROSS_MISMATCH', 'SOURCE_PAYABLE_MISMATCH']
    assert not current['approved']


@pytest.mark.parametrize('family,policy', [('sales', 'SOURCE_VALUATION_V1'), ('nominal', 'UNKNOWN'), ('nominal', True)])
def test_unknown_or_rebound_nominal_policy_does_not_skip_source_comparison(family, policy):
    row = sample(family=family)
    row['nominal_money_policy'] = policy
    with pytest.raises(ValueError, match='financial_review_nominal_policy'):
        review.review_case(row)


@pytest.mark.parametrize("case", ["invoice-template-two-taxes", "item-template-two-taxes"])
def test_unchanged_two_component_taxes_still_need_explicit_vat_ownership(case):
    result = review.review_case(sample(case=case))
    assert result["findings"] == ["VAT_ACCOUNT_OWNERSHIP_UNRESOLVED"]
    assert result["baseline_status"] == "IDENTICAL" and not result["approved"]


def test_standard_zero_is_visible_even_when_old_and_new_are_identical():
    row = sample()
    for section in ("original", "development"):
        row[section]["lines"][0]["rate"] = "0.00"
    result = review.review_case(row)
    assert "STANDARD_ZERO_RATE" in result["current_findings"]


@pytest.mark.parametrize("taxes", [("6", "14"), ("5", "14")])
def test_offsetting_group_errors_cannot_hide_behind_matching_total(taxes):
    row = sample(identical=False)
    row["development"]["totals"][0] = dict(tax="20", subtotals=[
        dict(taxable="100", tax=taxes[0], category="S", rate="5", reason=None),
        dict(taxable="100", tax=taxes[1], category="S", rate="15", reason=None)])
    row["input"]["tax"] = 20
    result = review.review_case(row)
    assert "GROUP_TAX_FORMULA_MISMATCH" in result["current_findings"]
    assert ("GROUP_TAX_SUM_MISMATCH" in result["current_findings"]) == (taxes[0] == "5")
    assert "SOURCE_VAT_MISMATCH" not in result["findings"]


def test_mixed_rate_summary_change_is_recorded_without_a_grand_total_change():
    row = sample(identical=False)
    row["original"]["totals"][0] = dict(tax="20", subtotals=[
        dict(taxable="200", tax="20", category="S", rate="5", reason=None)])
    row["development"]["totals"][0] = dict(tax="20", subtotals=[
        dict(taxable="100", tax="5", category="S", rate="5", reason=None),
        dict(taxable="100", tax="15", category="S", rate="15", reason=None)])
    result = review.review_case(row)
    assert not result["amount_changes"] and result["other_changes"] == ["VAT_GROUPS"]
    assert result["old_findings"] == ["GROUP_TAX_FORMULA_MISMATCH"]
    assert not result["current_findings"]


def test_source_and_line_sum_mismatches_are_separate_from_xml_group_formula():
    row = sample(identical=False)
    row["development"]["lines"][0]["net"] = "99.99"
    row["input"]["tax"] = "29.99"
    result = review.review_case(row)
    assert set(result["findings"]) == {"SOURCE_VAT_MISMATCH", "LINE_NET_SUM_MISMATCH"}
    assert result["other_changes"] == ["LINE_NET"] and not result["approved"]


def test_nominal_offsets_do_not_get_compared_to_ordinary_source_payable():
    row = sample(family="nominal")
    for section in ("original", "development"):
        row[section]["monetary"].update({"cbc:TaxExclusiveAmount": "0", "cbc:TaxInclusiveAmount": "30",
            "cbc:PayableAmount": "30", "cbc:AllowanceTotalAmount": "200"})
    result = review.review_case(row)
    assert result["findings"] == ["NOMINAL_ACCOUNTING_REVIEW"] and not result["approved"]


def test_decimal_formatting_is_not_an_amount_change_or_a_full_xml_equality_claim():
    row = sample(identical=False)
    row["development"]["monetary"]["cbc:PayableAmount"] = "230.000000"
    result = review.review_case(row)
    assert not result["amount_changes"]
    assert result["other_changes"] == ["LEXICAL_OR_UNREPRESENTED_XML_CHANGE"]


def test_one_exact_cent_and_much_smaller_changes_survive_low_process_precision():
    row = sample(identical=False)
    row["development"]["monetary"]["cbc:PayableAmount"] = "230.000000000000000000000000000000001"
    with localcontext() as context:
        context.prec = 3
        result = review.review_case(row)
    assert result["amount_changes"] == ["payable"] and result["findings"] == ["SOURCE_PAYABLE_MISMATCH"]


def test_blocked_is_preserved_without_inventing_a_current_xml_or_source_proof():
    row = sample(case="item-template-two-taxes")
    row.update(xml_identical=None, development=dict(blocked_code="tax_roles"))
    result = review.review_case(row)
    assert result["baseline_status"] == "BLOCKED" and result["current"] is None and result["source"] is None
    assert result["findings"] == ["BLOCKED_tax_roles", "VAT_ACCOUNT_OWNERSHIP_UNRESOLVED"]
    assert not result["approved"]


def test_an_identical_flag_cannot_hide_a_changed_amount():
    row = sample()
    row["development"]["monetary"]["cbc:PayableAmount"] = "229.99"
    with pytest.raises(ValueError, match="inconsistent_identity"):
        review.review_case(row)


@pytest.mark.parametrize("fault", ["missing", "duplicate", "identity", "major", "discount", "baseline"])
def test_incomplete_or_rebound_matrix_cannot_be_a_240_case_report(fault):
    document = matrix()
    if fault == "missing": document["cases"].pop()
    elif fault == "duplicate": document["cases"][0] = document["cases"][1]
    elif fault == "identity": document["cases"][0]["id"] += "-different"
    elif fault == "major": document["cases"][0]["erp_major"] = True
    elif fault == "discount": document["cases"][0]["distributed_discount"] = 0
    else: document["baseline"] = "different"
    with pytest.raises(ValueError):
        review.review(json.dumps(document).encode())


@pytest.mark.parametrize("value", [None, True, "NaN", "Infinity", "-Infinity", "bad", "9" * 65])
def test_missing_or_nonfinite_amounts_are_not_zero(value):
    with pytest.raises(ValueError, match="financial_review_number"):
        review.number(value)


def test_csv_keeps_every_case_and_exact_old_current_source_values_without_approval():
    document = matrix()
    result = review.review(json.dumps(document).encode())
    assert result["status_counts"] == {"IDENTICAL": 240} and not result["accepted"]
    rows = list(csv.DictReader(io.StringIO(review.csv_report(result))))
    assert len(rows) == 240 and len({row["id"] for row in rows}) == 240
    row = next(row for row in rows if row["id"] == "invoice-template-15-sales-16-USD-none")
    assert row["old_vat"] == row["current_vat"] == "30.00" and row["source_tax"] == "30"
    assert row["current_sar_vat"] == "112.50" and {row["approved"] for row in rows} == {"False"}


@pytest.mark.parametrize("case,major,currency", [
    (case, major, currency) for case in ("invoice-template-15", "invoice-template-zero", "item-template-zero")
    for major in (15, 16) for currency in ("SAR", "USD")
    if case != "invoice-template-15" or currency == "SAR"])
def test_ten_summary_invariant_pos_differences_have_only_the_three_documented_xml_changes(
        monkeypatch, case, major, currency):
    """Prove full financial sections, not just unchanged summary amounts.

    Zero allowance omission and accounting-currency correction are structural
    changes, not permission to normalize arbitrary historical XML for printing.
    The removed fixture node is required to be zero and the only currency fix
    is the non-breakdown accounting summary. No runtime XML is rewritten here.
    """
    doc, records, has_template = fixture_data(case, major, currency, False)
    doc.doctype = "POS Invoice"
    runtime = SimpleNamespace(get_doc=Mock(side_effect=lambda dt, name: records[dt, name]),
        throw=fail, log_error=Mock())
    for module in MODULES:
        monkeypatch.setattr(module, "frappe", runtime)
        monkeypatch.setattr(module, "_", lambda text, *args: text)
    before = input_snapshot((doc, records))
    original = original_namespaces(runtime)
    old = render(doc, has_template, "pos", dict(discount=original["posxml.py"],
        tax=original["pos_final.py" if has_template else "posxml.py"], items=original["pos_final.py"]))
    current = render(doc, has_template, "pos", dict(discount=vars(posxml),
        tax=vars(pos_final if has_template else posxml), items=vars(pos_final)))
    allowance = old.findall("cac:AllowanceCharge")
    assert len(allowance) == 1 and allowance[0].find("cbc:Amount").text == "0.00"
    assert allowance[0].find("cbc:ChargeIndicator").text == "false"
    assert not current.findall("cac:AllowanceCharge")
    old.remove(allowance[0])
    summary = old.findall("cac:TaxTotal")[0]
    assert not summary.findall("cac:TaxSubtotal")
    amount = summary.find("cbc:TaxAmount")
    assert amount.get("currencyID") == currency
    assert current.findall("cac:TaxTotal")[0].find("cbc:TaxAmount").get("currencyID") == "SAR"
    amount.set("currencyID", "SAR")
    result = financial_xml.compare_financial_xml(complete_fragment(old, currency), complete_fragment(current, currency))
    assert result.status == "VALUE_EQUIVALENT" and not result.changed_sections
    assert input_snapshot((doc, records)) == before
    doc.save.assert_not_called(); doc.db_set.assert_not_called()
    runtime.log_error.assert_not_called()
