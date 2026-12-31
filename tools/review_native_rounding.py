"""Condense the complete native recomputation matrix into monetary decisions.

Reads only its supplied synthetic report. No ERP/site, database, XML generator,
rate service, authority client or source repair is imported. A matching equation
is neither source authenticity nor approval to change an invoice.
"""

import argparse
from collections import defaultdict
import csv
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP, localcontext
import hashlib
import io
import itertools
import json
from pathlib import Path


ZERO, CENT = Decimal(0), Decimal('.01')
CONTEXT = ('major', 'inclusive', 'discount', 'currency', 'row_round', 'returned',
    'rates', 'has_template', 'quantity', 'family', 'rounding')
SOURCE_PAIRS = (((15, 15), False), ((15, 15), True), ((5, 15), True), ((0, 15), True))
SCOPE = ('Synthetic native tax-recomputation summaries; no complete XML, GL/VAT '
    'report, installed lifecycle, SDK, authority, adoption or user approval.')


def expected_keys():
    return {(major, inclusive, discount, currency, row_round, returned, rates, template,
        quantity, family, rounding)
        for major, inclusive, discount, currency, row_round, returned, (rates, template), quantity, family, rounding
        in itertools.product((15, 16), (False, True), ('none', 'net', 'grand'),
            ('SAR', 'USD'), (False, True), (False, True), SOURCE_PAIRS, (1, 3),
            ('sales', 'pos'), ('Commercial Rounding', "Banker's Rounding"))}


def number(value):
    if type(value) is not str or len(value) > 160:
        raise ValueError('native_rounding_money')
    try:
        result = Decimal(value)
    except InvalidOperation:
        raise ValueError('native_rounding_money') from None
    if (not result.is_finite() or len(result.as_tuple().digits) > 64
            or abs(result.as_tuple().exponent) > 64 or result != result.quantize(CENT)):
        raise ValueError('native_rounding_money')
    # Normalize lexical precision only after exact cent validation, so equal
    # saved monetary forms cannot make grouping depend on input row order.
    return result.quantize(CENT)


def case_key(row):
    if (type(row) is not dict or set(row) != set(CONTEXT) | {'issues', 'nets', 'vat', 'sar_vat', 'gross'}
            or any(type(row.get(field)) is not bool for field in
                ('inclusive', 'row_round', 'returned', 'has_template'))
            or any(type(row.get(field)) is not int for field in ('major', 'quantity'))
            or type(row.get('rates')) is not list or len(row['rates']) != 2
            or any(type(rate) is not int for rate in row['rates'])
            or any(type(row.get(field)) is not str for field in ('discount', 'currency', 'family', 'rounding'))):
        raise ValueError('native_rounding_case')
    return tuple(tuple(row[field]) if field == 'rates' else row[field] for field in CONTEXT)


def monetary_case(row):
    """Compare three equations independently, preserving every supplied cent."""
    if (type(row.get('nets')) is not list or len(row['nets']) != 2
            or type(row.get('issues')) is not list
            or any(type(issue) is not str or not issue or len(issue) > 200 for issue in row['issues'])):
        raise ValueError('native_rounding_case')
    sign = -1 if row['returned'] else 1
    nets = tuple(number(value)*sign for value in row['nets'])
    vat, sar_vat, gross = (number(row[field])*sign for field in ('vat', 'sar_vat', 'gross'))
    if any(value < ZERO for value in (*nets, vat, sar_vat, gross)):
        raise ValueError('native_rounding_direction')
    bases = defaultdict(lambda: ZERO)
    for net, rate in zip(nets, row['rates']):
        bases[rate] += net
    group_vat = sum(((base*Decimal(rate)/100).quantize(CENT, rounding=ROUND_HALF_UP)
        for rate, base in bases.items()), ZERO)
    return dict(nets=nets, rates=tuple(row['rates']), source_vat=vat,
        source_gross=gross, group_vat=group_vat,
        vat_delta=vat-group_vat, source_total_residual=gross-sum(nets, ZERO)-vat,
        group_gross_delta=gross-sum(nets, ZERO)-group_vat, held=bool(row['issues']))


def review(raw):
    if type(raw) is not bytes or len(raw) > 8*1024*1024:
        raise ValueError('native_rounding_input')
    rows = json.loads(raw, parse_float=str)
    if type(rows) is not list or len(rows) != 3072:
        raise ValueError('native_rounding_matrix')
    expected, seen, groups = expected_keys(), set(), {}
    with localcontext() as context:
        context.prec = 160
        for row in rows:
            key = case_key(row)
            if key not in expected or key in seen:
                raise ValueError('native_rounding_matrix')
            seen.add(key)
            money = monetary_case(row)
            identity = tuple(money.values())
            if identity not in groups:
                groups[identity] = dict(money, count=0, contexts=[], approved=False)
            result = groups[identity]
            result['count'] += 1
            result['contexts'].append(key)
        if seen != expected:
            raise ValueError('native_rounding_matrix')
    ordered = sorted(groups.values(), key=lambda row: (row['rates'], row['nets'], row['source_vat'], row['source_gross'], row['held']))
    for index, row in enumerate(ordered, 1):
        row['id'] = 'NR-'+str(index).zfill(2)
        row['contexts'].sort()
        row['witness'] = row['contexts'][0]
    return dict(input_sha256=hashlib.sha256(raw).hexdigest(), cases=len(rows), scope=SCOPE,
        groups=ordered, approved=False)


def csv_text(result):
    output = io.StringIO(newline='')
    fields = ('id', 'count', 'nets', 'rates', 'source_vat', 'group_vat', 'source_gross',
        'vat_delta', 'source_total_residual', 'group_gross_delta', 'held', 'approved', 'witness')
    writer = csv.DictWriter(output, fieldnames=fields, lineterminator='\n')
    writer.writeheader()
    for row in result['groups']:
        record = {field: row[field] for field in fields}
        for field in ('nets', 'rates', 'witness'):
            record[field] = json.dumps(record[field], default=str, separators=(',', ':'))
        writer.writerow(record)
    return output.getvalue()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--input', required=True, type=Path)
    parser.add_argument('--csv', required=True, type=Path)
    options = parser.parse_args()
    result = review(options.input.read_bytes())
    options.csv.write_text(csv_text(result))
    print(json.dumps({key: value for key, value in result.items() if key != 'groups'}, indent=2))
    print('Monetary outcomes:', len(result['groups']))


if __name__ == '__main__':
    main()
