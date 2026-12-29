"""Recorded vectors, server-only replay frames and native delegation, no site."""

from copy import deepcopy
from decimal import Decimal
from unittest.mock import Mock

import frappe
import pytest

from zatca_erpgulf.zatca_erpgulf import receivable_writeoff_history as history
from zatca_erpgulf.zatca_erpgulf.template_vat_source import DeclaredVatError


def document():
    return frappe._dict(doctype='Journal Entry', name='WRITE', company='OWNED', company_currency='SAR', docstatus=1,
        voucher_type='Write Off Entry', write_off_based_on='Accounts Receivable')


def entries():
    common = dict(company='OWNED', transaction_currency='SAR', transaction_exchange_rate=1,
        **{field: 0 for pair in history.PAIRS for field in pair})
    return [frappe._dict(common, account='AR', account_currency='USD', party_type='Customer', party='C',
        against_voucher_type='Sales Invoice', against_voucher='SOURCE', credit=179.60,
        credit_in_account_currency=57.5, credit_in_transaction_currency=179.60),
        frappe._dict(common, account='EXPENSE', account_currency='SAR', debit=179.60,
            debit_in_account_currency=179.60, debit_in_transaction_currency=179.60)]


@pytest.fixture
def runtime(monkeypatch):
    def throw(message, exc): raise exc
    runtime = frappe._dict(flags=frappe._dict(through_repost_accounting_ledger=True),
        throw=throw, log_error=Mock(), _dict=frappe._dict)
    monkeypatch.setattr(history, 'frappe', runtime)
    monkeypatch.setattr(history, '_', str)
    monkeypatch.setattr(history.posting, 'field_precision', lambda document: 2)
    monkeypatch.setattr(history.admission, 'accounts', Mock())
    return runtime


def test_preview_restores_only_stored_transaction_unit_and_never_creates_a_frame(runtime, monkeypatch):
    doc, old = document(), entries()
    reader = Mock(return_value=deepcopy(old))
    monkeypatch.setattr(history, '_stored', reader)
    current = deepcopy(old)
    for row in current:
        row.transaction_currency = 'USD'
        row.transaction_exchange_rate = 3.123478261
        row.debit_in_transaction_currency = 57.499102378456
        row.credit_in_transaction_currency = 88.123456789012
    before = deepcopy(current)
    assert history.bind_gl(doc, current) is current
    assert current == old
    assert doc.transaction_currency == 'SAR' and doc.transaction_exchange_rate == 1
    reader.assert_called_once_with(doc)
    assert not history._frames() and before != current


@pytest.mark.parametrize('fault', ['amount', 'reference', 'company', 'account', 'unit', 'distribution'])
def test_preview_rejects_changed_financial_identity_without_partial_mutation(runtime, monkeypatch, fault):
    doc, old, current = document(), entries(), entries()
    if fault == 'amount': current[0].credit = 179.59
    elif fault == 'reference': current[0].against_voucher = 'OTHER'
    elif fault == 'company': current[0].company = 'OTHER'
    elif fault == 'account': current[1].account = 'OTHER'
    elif fault == 'unit': old[1].transaction_currency = 'USD'
    else: current.append(deepcopy(current[0]))
    monkeypatch.setattr(history, '_stored', Mock(return_value=old))
    before = deepcopy((doc, current))
    with pytest.raises(DeclaredVatError): history.bind_gl(doc, current)
    assert (doc, current) == before
    runtime.log_error.assert_called_once()


@pytest.mark.parametrize('forged', [None, {}, {'entries': 'client'}, 'WRITEOFF'])
def test_client_shaped_history_never_authorizes_replay(runtime, monkeypatch, forged):
    doc = document()
    doc.flags = frappe._dict(zatca_writeoff_repost_frames=forged)
    native = Mock()
    if forged is not None: history._frames()[id(doc)] = forged
    with pytest.raises(DeclaredVatError): history.make_gl_entries(doc, native)
    native.assert_not_called()


@pytest.mark.parametrize('field,value', [('name', 'OTHER'), ('company', 'OTHER')])
def test_frame_binding_includes_document_instance_and_identity(runtime, field, value):
    doc = document()
    history._frames()[id(doc)] = history.RepostFrame(doc, doc.company, doc.name, tuple(entries()))
    doc[field] = value
    with pytest.raises(DeclaredVatError): history.make_gl_entries(doc, Mock())


def test_equal_looking_second_document_cannot_reuse_a_frame(runtime):
    first, second = document(), document()
    history._frames()[id(second)] = history.RepostFrame(first, first.company, first.name, tuple(entries()))
    with pytest.raises(DeclaredVatError): history.make_gl_entries(second, Mock())


def test_repost_consumes_frame_only_after_materialized_money_matches(runtime, monkeypatch):
    doc, old = document(), entries()
    history._frames()[id(doc)] = history.RepostFrame(doc, doc.company, doc.name, tuple(old))
    monkeypatch.setattr(history, '_stored', Mock(return_value=deepcopy(old)))
    native = Mock(return_value=object())
    def invoke(doc, method, **options):
        assert options.pop('expected') == history._groups(old)
        assert options.pop('historical') == tuple(old)
        assert options.pop('read_stored') is history._stored
        return method(**options)
    monkeypatch.setattr(history.posting, 'invoke', invoke)
    assert history.make_gl_entries(doc, native, adv_adj=1) is native.return_value
    native.assert_called_once_with(cancel=0, adv_adj=1)
    assert not history._frames()


def test_materialization_failure_does_not_consume_history_or_control_transactions(runtime, monkeypatch):
    doc, old, stored = document(), entries(), entries()
    stored[0].credit_in_transaction_currency = 179.59
    frame = history.RepostFrame(doc, doc.company, doc.name, tuple(old))
    history._frames()[id(doc)] = frame
    monkeypatch.setattr(history, '_stored', Mock(return_value=stored))
    from zatca_erpgulf.ksa_compliance.advance_ledger_budget import AdvanceLedgerBudgetError
    def failure(*args, **kw):
        raise AdvanceLedgerBudgetError('receivable_writeoff_repost_materialization')
    monkeypatch.setattr(history.posting, 'invoke', failure)
    with pytest.raises(DeclaredVatError): history.make_gl_entries(doc, Mock())
    assert history._frames()[id(doc)] is frame


@pytest.mark.parametrize('kind,voucher', [('Accounts Payable', 'Write Off Entry'),
    ('Accounts Receivable', 'Journal Entry'), ('Accounts Receivable', 'Exchange Gain Or Loss')])
@pytest.mark.parametrize('cancel', [0, 1])
def test_other_native_modes_keep_arguments_and_result(runtime, monkeypatch, kind, voucher, cancel):
    doc = document(); doc.update(write_off_based_on=kind, voucher_type=voucher)
    monkeypatch.setattr(history, '_stored', Mock(side_effect=AssertionError('unexpected read')))
    native = Mock(return_value=object())
    assert history.make_gl_entries(doc, native, cancel, 1) is native.return_value
    native.assert_called_once_with(cancel=cancel, adv_adj=1)


@pytest.mark.parametrize('bad', [True, float('inf'), float('nan'), 'x', Decimal('0.0000000001'),
    Decimal('1e1000'), Decimal('-1e1000'), Decimal('1e1000000')])
def test_unrepresentable_stored_money_cannot_be_a_replay_proof(runtime, monkeypatch, bad):
    old = entries(); old[0].credit = bad
    monkeypatch.setattr(history, '_stored', Mock(return_value=old))
    with pytest.raises(DeclaredVatError): history.bind_gl(document(), entries())


@pytest.mark.parametrize('bad', [True, [], 'client'])
def test_invalid_request_history_container_gets_one_review(runtime, bad):
    runtime.flags[history.FRAME_KEY] = bad
    with pytest.raises(DeclaredVatError): history.make_gl_entries(document(), Mock())
    runtime.log_error.assert_called_once()
