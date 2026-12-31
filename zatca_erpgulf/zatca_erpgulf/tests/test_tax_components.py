"""Explicit native VAT/charge/allowance observations, without site or I/O."""

from dataclasses import FrozenInstanceError
from decimal import Decimal as D, localcontext

import pytest

from .test_nonproduction_isolation import Document
from .test_baseline_tax_compatibility import input_snapshot
from zatca_erpgulf.ksa_compliance.tax_components import (
    ROLE_FIELD, TaxComponentError, observe_tax_components,
)
from zatca_erpgulf.ksa_compliance.qr_amounts import phase1_document_amounts, QRAmountError


def amount(raw):
    return D(str(raw)).quantize(D('.01'))


def model(returned=False):
    sign = -1 if returned else 1
    def row(name, role, value, total):
        return Document(name=name, account_head='SAME-ACCOUNT', category='Total',
            add_deduct_tax='Deduct' if role == 'Allowance' else 'Add',
            tax_amount_after_discount_amount=D(value)*sign,
            base_tax_amount_after_discount_amount=D(value)*sign*D('3.75'), total=D(total)*sign,
            **{ROLE_FIELD: role})
    return Document(currency='USD', is_return=int(returned), grand_total=D(240)*sign,
        net_total=D(200)*sign, total_taxes_and_charges=D(40)*sign, taxes=[
            row('VAT-15', 'VAT', 30, 230), row('FREIGHT', 'Charge', 20, 250),
            row('REBATE', 'Allowance', -15, 235), row('VAT-5', 'VAT', 5, 240)])


@pytest.mark.parametrize('returned', [False, True])
def test_complete_declarations_separate_vat_and_preserve_shared_account_row_identity(returned):
    doc = model(returned)
    before = input_snapshot(doc)
    with localcontext() as context:
        context.prec = 3
        split = observe_tax_components(doc, amount=amount, sign=-1 if returned else 1, include_accounting=True)
        assert context.prec == 3
    assert (split.vat, split.charges, split.allowances, split.taxes_and_charges) == (35, 20, 15, 40)
    assert split.accounting_vat == D('131.25')
    assert tuple(row.identity for row in split.components) == ('VAT-15', 'FREIGHT', 'REBATE', 'VAT-5')
    assert all(row.account == 'SAME-ACCOUNT' for row in split.components)
    with pytest.raises(FrozenInstanceError): split.vat = 40
    assert input_snapshot(doc) == before
    qr = phase1_document_amounts(doc)
    assert qr.invoice_total == '240.00' and qr.vat_total == '35.00'


def test_legacy_absence_does_not_read_child_money_identity_or_accounting():
    class Row:
        def get(self, field):
            assert field == ROLE_FIELD
            return None
    assert observe_tax_components(Document(taxes=[Row()]), amount=lambda raw: pytest.fail('Unused'),
        sign=1, include_accounting=True) is None


def test_document_only_projection_never_reads_unconsumed_accounting_amounts():
    doc = model()
    for row in doc.taxes:
        delattr(row, 'base_tax_amount_after_discount_amount')
    assert observe_tax_components(doc, amount=amount, sign=1).accounting_vat is None
    assert phase1_document_amounts(doc).vat_total == '35.00'
    with pytest.raises(TaxComponentError, match='^tax_components_amount$'):
        observe_tax_components(doc, amount=amount, sign=1, include_accounting=True)


def test_native_cumulative_money_owns_direction_instead_of_an_unconsumed_purchase_flag():
    doc = model()
    before = observe_tax_components(doc, amount=amount, sign=1)
    doc.taxes[1].add_deduct_tax = 'Deduct'
    doc.taxes[2].add_deduct_tax = 'Add'
    assert observe_tax_components(doc, amount=amount, sign=1) == before


@pytest.mark.parametrize('fault,code', [
    ('partial', 'tax_components_role'), ('unknown', 'tax_components_role'),
    ('bool-role', 'tax_components_role'), ('duplicate', 'tax_components_duplicate_row'),
    ('missing-name', 'tax_components_identity'), ('missing-account', 'tax_components_identity'),
    ('wrong-deduct', 'tax_components_native_role'), ('wrong-add', 'tax_components_native_role'),
    ('valuation', 'tax_components_native_role'), ('negative', 'tax_components_direction'),
    ('header', 'tax_components_header'), ('missing-vat', 'tax_components_vat_missing'),
    ('subcent', 'tax_components_amount'), ('boolean', 'tax_components_amount'),
    ('nonfinite', 'tax_components_amount'), ('null', 'tax_components_amount'),
])
def test_partial_or_invalid_declarations_never_revert_to_the_legacy_mixed_total(fault, code):
    doc = model()
    if fault == 'partial': setattr(doc.taxes[1], ROLE_FIELD, '')
    elif fault == 'unknown': setattr(doc.taxes[1], ROLE_FIELD, 'PRIVATE-UNKNOWN')
    elif fault == 'bool-role': setattr(doc.taxes[1], ROLE_FIELD, True)
    elif fault == 'duplicate': doc.taxes[1].name = doc.taxes[0].name
    elif fault == 'missing-name': doc.taxes[1].name = ''
    elif fault == 'missing-account': doc.taxes[1].account_head = None
    elif fault == 'wrong-deduct': doc.taxes[1].total = 210
    elif fault == 'wrong-add': doc.taxes[2].total = 265
    elif fault == 'valuation': doc.taxes[1].category = 'Valuation'
    elif fault == 'negative': doc.taxes[1].tax_amount_after_discount_amount *= -1
    elif fault == 'header': doc.total_taxes_and_charges += 1
    elif fault == 'missing-vat':
        for row in doc.taxes:
            if getattr(row, ROLE_FIELD) == 'VAT': setattr(row, ROLE_FIELD, 'Charge')
    else: doc.taxes[0].tax_amount_after_discount_amount = {
        'subcent': D('30.001'), 'boolean': True, 'nonfinite': D('NaN'), 'null': None}[fault]
    before = input_snapshot(doc)
    with pytest.raises(TaxComponentError, match='^'+code+'$'):
        observe_tax_components(doc, amount=amount, sign=1)
    with pytest.raises(QRAmountError) as caught: phase1_document_amounts(doc)
    assert str(caught.value) == code and 'PRIVATE' not in str(caught.value)
    assert input_snapshot(doc) == before
