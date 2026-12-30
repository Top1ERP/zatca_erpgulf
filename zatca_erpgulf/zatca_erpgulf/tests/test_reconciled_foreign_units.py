"""Recorded foreign reference groups cannot hide compensated carrying drift."""

from decimal import Decimal as D

import pytest

from zatca_erpgulf.ksa_compliance.advance_ledger_budget import AdvanceLedgerBudgetError
from zatca_erpgulf.zatca_erpgulf.reconciled_foreign_units import _base_groups


def references():
    return [dict(reference_name='FIRST', allocated_amount=10),
        dict(reference_name='FIRST', allocated_amount=5),
        dict(reference_name='SECOND', allocated_amount=7)]


def test_recorded_native_groups_validate_without_returning_replacement_money():
    assert _base_groups(references(), {'FIRST': D('46.85'), 'SECOND': D('21.86')}, D('3.123456')) is None


def test_equal_whole_receipt_base_cannot_hide_a_cent_moved_between_invoices():
    with pytest.raises(AdvanceLedgerBudgetError, match='advance_reconciliation_foreign_reference_base'):
        _base_groups(references(), {'FIRST': D('46.84'), 'SECOND': D('21.87')}, D('3.123456'))
