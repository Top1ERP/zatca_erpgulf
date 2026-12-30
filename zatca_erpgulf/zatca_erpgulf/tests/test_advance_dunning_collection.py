"""Nonfunding stored quantities and saved native valuation checks."""

from decimal import Decimal as D

import pytest

from zatca_erpgulf.ksa_compliance.advance_ledger_budget import AdvanceLedgerBudgetError
from zatca_erpgulf.zatca_erpgulf import advance_dunning_collection as core


@pytest.mark.parametrize('value', [None, 0, '0.003201584', D('31.230000000')])
def test_stored_nonfunding_quantities_retain_nine_decimals(value):
    assert core.quantity(value) == D(str(value or 0))


@pytest.mark.parametrize('value', [True, False, [], {}, 'NaN', 'Infinity', '0.0000000001', 'INVALID'])
def test_invalid_or_nonstored_quantity_shapes_do_not_become_zero(value):
    with pytest.raises(AdvanceLedgerBudgetError, match='advance_dunning_collection_quantity'):
        core.quantity(value)


def test_native_valuation_check_never_supplies_a_replacement_amount():
    assert core._native_value(62.46912, D('62.47')) is None
    with pytest.raises(AdvanceLedgerBudgetError, match='advance_dunning_collection_valuation'):
        core._native_value(62.46912, D('62.46'))
