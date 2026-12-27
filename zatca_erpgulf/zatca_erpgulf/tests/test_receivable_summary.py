"""Recorded summary unit boundaries, malformed evidence and native fallback."""

from copy import deepcopy
from decimal import Decimal as D, localcontext
import pytest

from zatca_erpgulf.ksa_compliance.advance_ledger_budget import AdvanceLedgerBudgetError
from zatca_erpgulf.zatca_erpgulf import receivable_summary as service


def metric(**changes):
    return dict(kind='advance', company='SYNTHETIC', party='CUSTOMER', currency='USD', account='AR',
        account_valid=1, root_type='Asset', base='-156.17', quantity='-50.00') | changes


@pytest.mark.parametrize('party_units', [False, True])
def test_summary_units_are_recorded_quantities_without_foreign_currency_conversion(party_units):
    metrics = [metric(), metric(kind='gl', base='718.39', quantity='230.00'),
        metric(currency='SAR', base='-10.00', quantity='-10.00')]
    original = deepcopy(metrics)
    with localcontext() as context:
        context.prec = 3
        result = service.metric_totals(metrics, company='SYNTHETIC', company_currency='SAR', in_party_currency=party_units)
        assert context.prec == 3
    assert result == ({('CUSTOMER', 'USD'): {'advance': D(50), 'gl': D('230.00')},
        ('CUSTOMER', 'SAR'): {'advance': D(10)}} if party_units else {
        ('CUSTOMER', 'SAR'): {'advance': D('166.17'), 'gl': D('718.39')}})
    assert metrics == original


@pytest.mark.parametrize('root', ['Asset', 'Liability'])
def test_positive_advance_account_debt_is_never_turned_into_customer_credit(root):
    result = service.metric_totals([metric(root_type=root, base='10.00', quantity='3.00')],
        company='SYNTHETIC', company_currency='SAR', in_party_currency=True)
    assert result == {('CUSTOMER', 'USD'): {'advance': D(0)}}


@pytest.mark.parametrize('changes', [dict(company='OTHER'), dict(kind='unknown'), dict(party=''),
    dict(currency=''), dict(root_type=None), dict(account_valid=0), dict(base=True), dict(quantity='NaN'),
    dict(base='-156.171'), dict(currency='SAR'), dict(quantity=None)])
def test_ambiguous_or_malformed_summary_units_require_review(changes):
    with pytest.raises(AdvanceLedgerBudgetError):
        service.metric_totals([metric(**changes)], company='SYNTHETIC', company_currency='SAR', in_party_currency=True)


def test_optional_schema_absence_delegates_the_native_summary_data_method(monkeypatch):
    expected, calls = object(), []
    class Native:
        def get_data(self, args):
            calls.append(args)
            return expected
    cls = type('Qualified', (service.RecordedReceivableSummaryMixin, Native), {})
    monkeypatch.setattr(service, 'supports_advance_deduction_schema', lambda: False)
    args = {'account_type': 'Receivable'}
    assert cls().get_data(args) is expected and calls == [args]
