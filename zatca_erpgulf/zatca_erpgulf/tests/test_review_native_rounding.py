"""Whole-matrix coverage and independent native monetary-review witnesses."""

import copy
import csv
from decimal import Decimal as D, localcontext
import io
import itertools
import json

import pytest

from tools import review_native_rounding as review


def native_matrix():
    # These transaction values are the literal observations asserted by the full
    # tax-controller producer, not output derived by the review algorithm.
    # The Company-VAT field below is a nonnegative shape input only: this pure
    # reviewer does not certify foreign/base conversion or accounting VAT.
    result = []
    for major, inclusive, discount, currency, row_round, returned, source, quantity, family, rounding in itertools.product(
            (15, 16), (False, True), ('none', 'net', 'grand'), ('SAR', 'USD'),
            (False, True), (False, True), (((15, 15), False), ((15, 15), True),
                ((5, 15), True), ((0, 15), True)), (1, 3), ('sales', 'pos'),
            ('Commercial Rounding', "Banker's Rounding")):
        rates, template = source
        if discount == 'grand':
            nets, vat, gross = {
                (15, 15): (('91.30', '91.31'), '27.40' if row_round else '27.39', '210.00'),
                (5, 15): (('90.91', '90.91'), '18.19' if row_round else '18.18', '200.00'),
                (0, 15): (('90.70', '90.70'), '13.60' if rounding == "Banker's Rounding" else '13.61', '195.00'),
            }[rates]
        else:
            nets, vat, gross = {
                ('none', (15, 15)): (('100.00', '100.00'), '30.00', '230.00'),
                ('none', (5, 15)): (('100.00', '100.00'), '20.00', '220.00'),
                ('none', (0, 15)): (('100.00', '100.00'), '15.00', '215.00'),
                ('net', (15, 15)): (('90.00', '90.00'), '27.00', '207.00'),
                ('net', (5, 15)): (('90.00', '90.00'), '18.00', '198.00'),
                ('net', (0, 15)): (('90.00', '90.00'), '13.50', '193.50'),
            }[discount, rates]
        held = discount == 'grand' and (rates != (15, 15) or row_round)
        sign = '-' if returned else ''
        result.append(dict(major=major, inclusive=inclusive, discount=discount, currency=currency,
            row_round=row_round, returned=returned, rates=list(rates), has_template=template,
            quantity=quantity, family=family, rounding=rounding, nets=[sign+value for value in nets],
            vat=sign+vat, sar_vat=sign+vat, gross=sign+gross, issues=['SOURCE_DIAGNOSTIC'] if held else []))
    return result


def encoded(rows):
    return json.dumps(rows, separators=(',', ':')).encode()


def test_complete_native_matrix_has_twelve_monetary_decisions_without_adoption():
    rows = native_matrix()
    before = copy.deepcopy(rows)
    result = review.review(encoded(rows))
    assert rows == before
    assert result['cases'] == 3072 and len(result['groups']) == 12
    assert sum(row['count'] for row in result['groups'] if row['held']) == 768
    assert sum(row['count'] for row in result['groups'] if row['vat_delta']) == 512
    assert sum(row['count'] for row in result['groups'] if row['source_total_residual']) == 512
    assert sum(row['count'] for row in result['groups'] if row['vat_delta'] and row['source_total_residual']) == 256
    assert not result['approved'] and all(not row['approved'] for row in result['groups'])
    records = list(csv.DictReader(io.StringIO(review.csv_text(result))))
    assert len(records) == 12 and {row['approved'] for row in records} == {'False'}


def test_same_gross_does_not_hide_compensating_native_tax_and_total_disagreements():
    result = review.review(encoded(native_matrix()))
    row, = [row for row in result['groups'] if row['rates'] == (15, 15) and row['source_vat'] == D('27.40')]
    assert row['source_gross'] == D(210) and row['group_gross_delta'] == 0
    assert row['vat_delta'] == D('.01') and row['source_total_residual'] == -D('.01')
    assert row['held'] and not row['approved']


def test_payable_only_candidate_cannot_be_confused_with_a_vat_disagreement():
    result = review.review(encoded(native_matrix()))
    row, = [row for row in result['groups'] if row['rates'] == (5, 15) and row['source_vat'] == D('18.19')]
    assert row['vat_delta'] == 0 and row['source_total_residual'] == -D('.01')
    assert row['group_gross_delta'] == -D('.01') and not row['approved']


def test_current_payable_admission_does_not_relabel_the_historical_monetary_review():
    historical = native_matrix()
    current = copy.deepcopy(historical)
    admitted = 0
    for row in current:
        eligible = row['discount'] == 'grand' and (
            row['rates'] == [5, 15] and row['row_round']
            or row['rates'] == [0, 15] and row['rounding'] == 'Commercial Rounding')
        if eligible:
            assert row['issues']
            row['issues'] = []
            admitted += 1
    before, after = review.review(encoded(historical)), review.review(encoded(current))
    assert admitted == 256 and len(before['groups']) == len(after['groups']) == 12
    assert sum(row['count'] for row in before['groups'] if row['held']) == 768
    assert sum(row['count'] for row in after['groups'] if row['held']) == 512
    assert sum(row['count'] for row in after['groups'] if row['vat_delta']) == 512
    assert all(not row['approved'] for row in after['groups'])


def test_grouping_is_deterministic_without_using_process_decimal_precision_or_row_order():
    rows = native_matrix()
    first = review.review(encoded(rows))
    with localcontext() as context:
        context.prec = 3
        second = review.review(encoded(list(reversed(rows))))
    assert review.csv_text(first) == review.csv_text(second)
    assert first['input_sha256'] != second['input_sha256']


def test_equal_decimal_forms_do_not_make_the_report_depend_on_first_member_order():
    rows = native_matrix()
    expected = review.csv_text(review.review(encoded(rows)))
    for row in rows[::3]:
        row['nets'] = [value+'000' for value in row['nets']]
        for field in ('vat', 'sar_vat', 'gross'): row[field] += '000'
    assert review.csv_text(review.review(encoded(list(reversed(rows))))) == expected


@pytest.mark.parametrize('fault', ['missing', 'duplicate', 'extra', 'wrong-family', 'bool-major', 'bool-return', 'rate'])
def test_missing_or_changed_matrix_scope_cannot_receive_a_complete_review(fault):
    rows = native_matrix()
    if fault == 'missing': rows.pop()
    elif fault == 'duplicate': rows[-1] = copy.deepcopy(rows[0])
    elif fault == 'extra': rows.append(copy.deepcopy(rows[0]))
    elif fault == 'wrong-family': rows[0]['family'] = 'another-family'
    elif fault == 'bool-major': rows[0]['major'] = True
    elif fault == 'bool-return': rows[0]['returned'] = 0
    elif fault == 'rate': rows[0]['rates'] = [15, 5]
    with pytest.raises(ValueError, match='native_rounding_(matrix|case)'):
        review.review(encoded(rows))


@pytest.mark.parametrize('bad', [None, True, 27, 'NaN', 'Infinity', '0.001', '1e100', 'PRIVATE-NUMBER'])
def test_invalid_recorded_money_is_neither_rounded_nor_replaced(bad):
    rows = native_matrix()
    rows[0]['vat'] = bad
    with pytest.raises(ValueError, match='native_rounding_money'):
        review.review(encoded(rows))


def test_a_positive_amount_cannot_be_relabelled_as_a_recorded_return():
    rows = native_matrix()
    row = next(row for row in rows if row['returned'])
    row['gross'] = row['gross'].removeprefix('-')
    with pytest.raises(ValueError, match='native_rounding_direction'):
        review.review(encoded(rows))
