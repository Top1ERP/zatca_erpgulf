"""Pure carrying-vector contracts; native rounding/GL are qualified separately."""

import copy
from decimal import Decimal as D, ROUND_HALF_UP

import pytest

from zatca_erpgulf.ksa_compliance.advance_ledger_budget import AdvanceLedgerBudgetError
from zatca_erpgulf.zatca_erpgulf.receivable_writeoff_currency import plan


def rounded(precision):
    return lambda value: float(D(str(value)).quantize(D(1).scaleb(-precision), rounding=ROUND_HALF_UP))


def debt(name, base, quantity, currency='USD'):
    return dict(name=name, account='AR-'+currency, party='OWNED', account_currency=currency,
        company_currency='SAR', base=base, quantity=quantity)


def compose(rows, rate_precision=9):
    return plan(rows, round_rate=rounded(rate_precision), round_quantity=rounded(2), round_base=rounded(2))


def test_recorded_cent_tail_is_preserved_instead_of_reapplying_invoice_rate():
    rows = compose([debt('SOURCE', '359.19', 115), debt('FINAL', '562.22', 180)])
    assert [row['credit'] for row in rows] == [359.19, 562.22, 0]
    assert [row['credit_in_account_currency'] for row in rows] == [115, 180, 0]
    assert rows[-1]['debit'] == rows[-1]['debit_in_account_currency'] == 921.41
    assert rows[0]['exchange_rate'] == 3.123391304 and rows[1]['exchange_rate'] == 3.123444444


def test_unlike_foreign_quantities_never_supply_the_counterleg_sum():
    rows = compose([debt('USD', 300, 100), debt('EUR', 400, 100, 'EUR'), debt('SAR', 50, 50, 'SAR')])
    assert rows[-1]['account_currency'] == 'SAR' and rows[-1]['debit'] == 750
    assert [row['exchange_rate'] for row in rows] == [3, 4, 1, 1]


@pytest.mark.parametrize('fault', ['zero-base', 'zero-quantity', 'bool', 'duplicate', 'company-currency', 'noncent', 'rate-precision'])
def test_unknown_or_unrepresentable_vector_never_returns_a_partial_plan(fault):
    rows = [debt('SOURCE', '359.19', 115)]
    if fault == 'zero-base': rows[0]['base'] = 0
    elif fault == 'zero-quantity': rows[0]['quantity'] = 0
    elif fault == 'bool': rows[0]['quantity'] = True
    elif fault == 'duplicate': rows.append(dict(rows[0]))
    elif fault == 'company-currency': rows.append(dict(debt('OTHER', 50, 50), company_currency='EUR'))
    elif fault == 'noncent': rows[0]['quantity'] = '115.001'
    before = copy.deepcopy(rows)
    with pytest.raises(AdvanceLedgerBudgetError): compose(rows, rate_precision=2 if fault == 'rate-precision' else 9)
    assert rows == before
