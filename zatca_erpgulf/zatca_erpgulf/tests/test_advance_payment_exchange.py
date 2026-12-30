"""Native receipt FX flags are explicit roles, never arbitrary truthiness."""

import pytest
from decimal import Decimal as D
from types import SimpleNamespace
from dataclasses import replace
import frappe
from zatca_erpgulf.ksa_compliance.advance_ledger_budget import AdvanceLedgerBudgetError
from zatca_erpgulf.zatca_erpgulf import advance_payment_exchange as core


@pytest.mark.parametrize('value,expected', [(None, False), (0, False), ('', False), (False, False), (1, True), (True, True)])
def test_native_stored_flag_domain(value, expected):
    assert core.flagged({'is_exchange_gain_loss': value}) is expected


@pytest.mark.parametrize('value', ['0', '1', 2, [], {}])
def test_unknown_flag_shapes_do_not_authorize_an_exchange_counterleg(value):
    with pytest.raises(AdvanceLedgerBudgetError): core.flagged({'is_exchange_gain_loss': value})


def declared():
    row = dict(name='FX-ROW', account='FX', cost_center='COST', amount=12.47, is_exchange_gain_loss=1)
    payment = frappe._dict(name='RECEIPT', paid_amount=20, received_amount=50,
        base_paid_amount=62.47, base_received_amount=50, deductions=[row])
    source = SimpleNamespace(company='COMPANY', customer='CUSTOMER')
    evidence = core.PaymentExchangeEvidence(('RECEIPT', source.company, source.customer),
        tuple(row.get(field) for field in core.FIELDS), 'FX', D('12.47'), row)
    return payment, source, evidence


def test_unchanged_declaration_retains_its_counterleg_and_not_a_cash_movement():
    payment, source, evidence = declared()
    core.validate_identity(payment, evidence, source=source)
    assert not hasattr(evidence, 'movements')


@pytest.mark.parametrize('fault', ['account', 'amount', 'name', 'cost_center', 'dunning',
    'custom_zatca_dunning', 'is_exchange_gain_loss', 'duplicate', 'identity', 'evidence-account', 'evidence-amount'])
def test_local_source_changes_do_not_reuse_an_old_role_declaration(fault):
    payment, source, evidence = declared()
    if fault == 'duplicate': payment.deductions.append(dict(payment.deductions[0]))
    elif fault == 'identity': evidence = replace(evidence, identity=('OTHER', source.company, source.customer))
    elif fault == 'evidence-account': evidence = replace(evidence, account='OTHER')
    elif fault == 'evidence-amount': evidence = replace(evidence, amount=D('11.47'))
    else:
        payment.deductions[0][fault] = {'amount': 11.47, 'is_exchange_gain_loss': 0}.get(fault, 'OTHER')
    with pytest.raises(AdvanceLedgerBudgetError):
        core.validate_identity(payment, evidence, source=source)


@pytest.mark.parametrize('field', ['paid_amount', 'received_amount'])
def test_absent_native_cash_amount_is_not_replaced_by_an_exchange_counterleg(field):
    payment, source, evidence = declared()
    payment[field] = 0
    with pytest.raises(AdvanceLedgerBudgetError) as caught:
        core.validate_identity(payment, evidence, source=source)
    assert caught.value.code == 'advance_payment_exchange_cash_amount'
