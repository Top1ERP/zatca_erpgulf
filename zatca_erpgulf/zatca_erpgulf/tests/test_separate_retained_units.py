"""Retained nonfunding units never replace an unchecked current native header."""

from dataclasses import replace
from decimal import Decimal as D
from types import SimpleNamespace

import frappe
import pytest

from zatca_erpgulf.ksa_compliance.advance_ledger_budget import AdvanceLedgerBudgetError, ComponentKey
from zatca_erpgulf.zatca_erpgulf import payment_collection_units as units
from zatca_erpgulf.zatca_erpgulf.advance_separate_collection import _retained_credit


def retained():
    return units.RetainedUnallocated(('CURRENT-HEADER',), D('15.003491140'), D('46.86'), ('OLD-CREDIT',))


def test_current_native_base_and_actual_retained_quantity_remain_distinct():
    current = units.UnallocatedProof(D('15.002941793'), D('3.123456'), D('46.86'))
    result = units.bind_retained_unallocated(current, retained(), owner=('CURRENT-HEADER',))
    assert result.quantity == D('15.003491140') and current.quantity == D('15.002941793')
    assert result.party_rate == current.party_rate and result.base == current.base


@pytest.mark.parametrize('fault', ['owner', 'base', 'no-native-base', 'negative', 'bool', 'sub-nanounit', 'untyped'])
def test_reused_or_unchecked_unit_evidence_cannot_bind_to_another_current_header(fault):
    current = units.UnallocatedProof(D(15), D('3.123456'), D('46.86'))
    evidence = retained()
    if fault == 'owner': evidence = replace(evidence, owner=('OTHER-HEADER',))
    elif fault == 'base': evidence = replace(evidence, base=D('46.85'))
    elif fault == 'no-native-base': current = replace(current, base=None)
    elif fault == 'negative': evidence = replace(evidence, quantity=-D(1))
    elif fault == 'bool': evidence = replace(evidence, quantity=True)
    elif fault == 'sub-nanounit': evidence = replace(evidence, quantity=D('15.0000000001'))
    elif fault == 'untyped': evidence = SimpleNamespace(**vars(evidence))
    with pytest.raises(AdvanceLedgerBudgetError):
        units.bind_retained_unallocated(current, evidence, owner=('CURRENT-HEADER',))


@pytest.mark.parametrize('mode,sign', [('Receive', -1), ('Pay', 1)])
@pytest.mark.parametrize('quantity', [D(10), D('10.000000001')])
def test_matching_direct_receipts_and_refunds_keep_their_existing_reader_without_new_evidence(mode, sign, quantity):
    payment = frappe._dict(payment_type=mode, unallocated_amount=quantity)
    key = ComponentKey('receivable', 'ADVANCE', 'USD')
    residual = (units.NonfundingLeg(key, D(10)*sign, quantity*sign, D(10)*sign),)
    assert _retained_credit(payment, (), (), {}, residual,
        contract=dict(source=SimpleNamespace(currency='USD'), company_currency='SAR')) is None
