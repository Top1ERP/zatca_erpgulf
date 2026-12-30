"""Nonfunding stored quantities and saved native valuation checks."""

from decimal import Decimal as D
import hashlib
import json
from pathlib import Path
from types import SimpleNamespace

import frappe

import pytest

from zatca_erpgulf.ksa_compliance.advance_ledger_budget import AdvanceLedgerBudgetError
from zatca_erpgulf.zatca_erpgulf import payment_collection_units as core


@pytest.mark.parametrize('value', [None, 0, '0.003201584', D('31.230000000')])
def test_stored_nonfunding_quantities_retain_nine_decimals(value):
    assert core.quantity(value) == D(str(value or 0))


@pytest.mark.parametrize('value', [True, False, [], {}, 'NaN', 'Infinity', '0.0000000001', 'INVALID'])
def test_invalid_or_nonstored_quantity_shapes_do_not_become_zero(value):
    with pytest.raises(AdvanceLedgerBudgetError, match='advance_payment_units_quantity'):
        core.quantity(value)


def test_native_valuation_check_never_supplies_a_replacement_amount():
    assert core.native_value(62.46912, D('62.47')) is None
    with pytest.raises(AdvanceLedgerBudgetError, match='advance_payment_units_valuation'):
        core.native_value(62.46912, D('62.46'))


@pytest.mark.parametrize('major', [15, 16])
@pytest.mark.parametrize('doctype', ['Sales Invoice', 'Dunning'])
@pytest.mark.parametrize('mode', ['Receive', 'Pay'])
def test_original_native_bank_helper_keeps_raw_float_product_for_both_callers(major, doctype, mode):
    record = json.loads((Path(__file__).with_name('fixtures')/'dunning_payment_native_oracle.json').read_text())[str(major)]
    name = 'set_paid_amount_and_received_amount'
    body = record['sources'][name]
    assert hashlib.sha256(body.encode()).hexdigest() == record['source_sha256'][name]
    def exchange(source, target):
        assert (source, target) == ('USD', 'SAR')
        return 3.123456
    scope = dict(frappe=SimpleNamespace(get_cached_value=lambda *args: 'SAR'), get_exchange_rate=exchange)
    exec(compile(body, 'pinned-bank-amount/'+name, 'exec'), scope)
    paid, received = scope[name](doctype, 'USD', frappe._dict(account='BANK', account_currency='SAR'),
        10, mode, None, frappe._dict(company='COMPANY', currency='USD', conversion_rate=3.123456))
    assert (paid, received) == ((10, 10*3.123456) if mode == 'Receive' else (10*3.123456, 10))
