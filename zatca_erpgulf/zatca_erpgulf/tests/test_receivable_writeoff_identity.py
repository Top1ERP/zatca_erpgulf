"""Recorded identities, repeated-reference shares and read-only native probes."""

from copy import deepcopy
from decimal import Decimal as D
from types import SimpleNamespace
from unittest.mock import Mock
from pathlib import Path
import hashlib
import json

import frappe
import pytest

from .test_receivable_writeoff_history import entries
from zatca_erpgulf.ksa_compliance.advance_ledger_budget import AdvanceLedgerBudgetError
from zatca_erpgulf.zatca_erpgulf import receivable_writeoff_identity as identity
from zatca_erpgulf.zatca_erpgulf import receivable_writeoff_admission as admission
from .test_advance_financial_pipeline import ROOTS


@pytest.mark.parametrize('field,value', [('account', 'OTHER'), ('company', 'OTHER'),
    ('party', 'OTHER'), ('party_type', 'Supplier'), ('account_currency', 'EUR'),
    ('against_voucher', 'OTHER'), ('against_voucher_type', 'Purchase Invoice'), ('finance_book', 'OTHER')])
def test_ordinary_repost_cannot_migrate_any_recorded_financial_identity(field, value):
    old, current = entries(), entries()
    current[0][field] = value
    before = deepcopy(current)
    with pytest.raises(AdvanceLedgerBudgetError): identity.admit(old, current)
    assert current == before


@pytest.mark.parametrize('unit', ['SAR', 'USD', 'EUR'])
def test_repeated_reference_rows_bind_saved_company_account_or_third_currency_total(unit):
    old = entries()
    if unit != 'SAR':
        for item in old:
            item.transaction_currency, item.transaction_exchange_rate = unit, D('3.123478261')
        old[0].credit_in_transaction_currency = D('57.5') if unit == 'USD' else D('47.89')
        old[1].debit_in_transaction_currency = old[0].credit_in_transaction_currency
    first, second = deepcopy(old[0]), deepcopy(old[0])
    first.credit, second.credit = 100, D('79.60')
    first.credit_in_account_currency, second.credit_in_account_currency = 32, D('25.5')
    first.cost_center, second.cost_center = 'A', 'B'
    current = [first, second, deepcopy(old[1])]
    currency, rate = identity.bind(old, current, company_currency='SAR', precision=2)
    assert currency == unit
    assert sum(D(str(item.credit_in_transaction_currency)) for item in current[:2]) == D(str(old[0].credit_in_transaction_currency))
    assert (first.credit, second.credit, first.credit_in_account_currency, second.credit_in_account_currency) == (100, D('79.60'), 32, D('25.5'))
    if unit == 'SAR': assert [item.credit_in_transaction_currency for item in current[:2]] == [100, 79.6]
    elif unit == 'USD': assert [item.credit_in_transaction_currency for item in current[:2]] == [32, 25.5]
    else: assert [item.credit_in_transaction_currency for item in current[:2]] == [26.66, 21.23]


def test_extra_opposite_movements_cannot_hide_behind_the_same_net_reference_budget():
    old = entries()
    current = deepcopy(old)
    current[0].credit += 1
    added = deepcopy(current[0]); added.credit, added.debit = 0, 1
    added.credit_in_account_currency, added.debit_in_account_currency = 0, 0
    current.append(added)
    with pytest.raises(AdvanceLedgerBudgetError): identity.admit(old, current)


@pytest.mark.parametrize('failure', [False, True])
def test_native_probe_restores_header_and_server_party_flags_even_when_builder_fails(failure):
    doc = frappe._dict(transaction_currency='SAR', transaction_exchange_rate=1)
    runtime = SimpleNamespace(flags=frappe._dict())
    expected = object()
    def native():
        doc.transaction_currency, doc.transaction_exchange_rate = 'USD', 4
        runtime.flags.party_not_required = True
        if failure: raise RuntimeError('OWNED BUILDER ERROR')
        return expected
    doc._native_gl_map = native
    if failure:
        with pytest.raises(RuntimeError): admission.projected(doc, runtime)
    else: assert admission.projected(doc, runtime) is expected
    assert doc.transaction_currency == 'SAR' and doc.transaction_exchange_rate == 1
    assert not runtime.flags


def test_probe_does_not_add_previously_missing_transient_header_fields():
    doc = frappe._dict()
    def native():
        doc.transaction_currency, doc.transaction_exchange_rate = 'USD', 4
        return []
    doc._native_gl_map = native
    admission.projected(doc, SimpleNamespace(flags=frappe._dict()))
    assert set(doc) == {'_native_gl_map'}


@pytest.mark.parametrize('major', [15, 16])
def test_native_default_metadata_allows_dimensions_without_normal_account_reference_or_book_migration(major):
    oracle = json.loads((Path(__file__).with_name('fixtures')/'receivable_writeoff_identity_oracle.json').read_text())[str(major)]
    metadata = {}
    for relative, record in oracle.items():
        raw = (ROOTS[major]/relative).read_bytes()
        assert hashlib.sha256(raw).hexdigest() == record['sha256']
        for field in json.loads(raw)['fields']:
            if field['fieldname'] in record['fields']:
                assert {key: field.get(key) for key in ('allow_on_submit', 'read_only')} == record['fields'][field['fieldname']]
        metadata.update(record['fields'])
    assert metadata['cost_center']['allow_on_submit'] == metadata['project']['allow_on_submit'] == 1
    assert metadata['finance_book']['read_only'] == 1
    for name in ('account', 'party_type', 'party', 'account_currency', 'reference_type', 'reference_name', 'finance_book'):
        assert not metadata[name]['allow_on_submit']
