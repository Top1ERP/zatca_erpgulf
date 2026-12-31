"""A one-cent native discount frame cannot become a generic balancing escape."""

from decimal import Decimal as D, localcontext

import pytest

from .test_nonproduction_isolation import Document
from .test_baseline_tax_compatibility import input_snapshot
from zatca_erpgulf.ksa_compliance.discount_payable_rounding import discount_payable_adjustment


def cent(raw):
    return D(str(raw)).quantize(D('.01'))


def source(*, returned=False, inclusive=False):
    sign = -1 if returned else 1
    doc = Document(is_return=int(returned), apply_discount_on='Grand Total',
        is_cash_or_non_trade_discount=0, custom_zatca_nominal_invoice=0,
        grand_total=sign*D('200'), net_total=sign*D('181.82'), total_taxes_and_charges=sign*D('18.19'),
        total=sign*D(220 if inclusive else 200), discount_amount=sign*D(20),
        items=[Document(name='ITEM-'+str(i), net_amount=sign*D('90.91'),
            amount=sign*D(price), distributed_discount_amount=sign*D('9.09'))
            for i, price in enumerate((105,115) if inclusive else (100,100))],
        taxes=[Document(name='TAX', charge_type='On Net Total', add_deduct_tax='Add',
            category='Total', included_in_print_rate=int(inclusive), tax_amount=sign*D(20),
            tax_amount_after_discount_amount=sign*D('18.19'), total=sign*D('200.01'))])
    return doc


@pytest.mark.parametrize('returned', [False, True])
@pytest.mark.parametrize('inclusive', [False, True])
def test_native_original_and_current_fields_prove_one_cent_without_changes(returned, inclusive):
    doc = source(returned=returned, inclusive=inclusive)
    before = input_snapshot(doc)
    with localcontext() as context:
        context.prec = 3
        assert discount_payable_adjustment(doc, D('181.82'), D('18.19'), amount=cent) == D('-.01')
        assert context.prec == 3
    assert input_snapshot(doc) == before


@pytest.mark.parametrize('fault', [
    'vat', 'grand', 'original-total', 'original-prices', 'discount', 'cumulative', 'original-tax',
    'current-tax', 'unallocated', 'negative-share', 'negative-line', 'line-net', 'net-header',
    'net-discount', 'cash-discount', 'nominal', 'actual-tax', 'deduct-tax', 'valuation-tax',
    'empty-taxes', 'empty-items', 'subcent', 'null', 'boolean', 'nonfinite', 'bad-flag',
    'missing-original', 'larger-balanced-offset',
])
def test_unproved_source_retains_zero_adjustment_and_existing_gross_hold(fault):
    doc = source()
    net, vat = D('181.82'), D('18.19')
    if fault == 'vat': doc.total_taxes_and_charges = D('18.18')
    elif fault == 'grand': doc.grand_total = D('200.02')
    elif fault == 'original-total': doc.total += D('.01')
    elif fault == 'original-prices': doc.items[0].amount += D('.01')
    elif fault == 'discount': doc.discount_amount -= D('.01')
    elif fault == 'cumulative': doc.taxes[0].total -= D('.01')
    elif fault == 'original-tax': doc.taxes[0].tax_amount += D('.01')
    elif fault == 'current-tax': doc.taxes[0].tax_amount_after_discount_amount += D('.01')
    elif fault == 'unallocated':
        for item in doc.items: item.distributed_discount_amount = 0
    elif fault == 'negative-share': doc.items[0].distributed_discount_amount *= -1
    elif fault == 'negative-line': doc.items[0].net_amount *= -1
    elif fault == 'line-net': doc.items[0].net_amount += D('.01')
    elif fault == 'net-header': doc.net_total += D('.01')
    elif fault == 'net-discount': doc.apply_discount_on = 'Net Total'
    elif fault == 'cash-discount': doc.is_cash_or_non_trade_discount = 1
    elif fault == 'nominal': doc.custom_zatca_nominal_invoice = 1
    elif fault == 'actual-tax': doc.taxes[0].charge_type = 'Actual'
    elif fault == 'deduct-tax': doc.taxes[0].add_deduct_tax = 'Deduct'
    elif fault == 'valuation-tax': doc.taxes[0].category = 'Valuation'
    elif fault == 'empty-taxes': doc.taxes = []
    elif fault == 'empty-items': doc.items = []
    elif fault == 'subcent': doc.discount_amount += D('.001')
    elif fault == 'null': doc.discount_amount = None
    elif fault == 'boolean': doc.discount_amount = True
    elif fault == 'nonfinite': doc.discount_amount = D('NaN')
    elif fault == 'bad-flag': doc.is_cash_or_non_trade_discount = 2
    elif fault == 'missing-original': delattr(doc, 'total')
    else:
        assert fault == 'larger-balanced-offset'
        # Preserve every bridge equation but make the offset two cents. This
        # unqualified frame must not obtain a general BT-114 balancing budget.
        doc.items[0].net_amount += D('.01'); doc.net_total += D('.01')
        doc.taxes[0].total += D('.01'); net += D('.01')
    before = input_snapshot(doc)
    assert discount_payable_adjustment(doc, net, vat, amount=cent) == 0
    assert input_snapshot(doc) == before


def test_unchanged_gross_does_not_acquire_new_discount_dependencies():
    class Ordinary:
        def get(self, field):
            if field == 'is_return': return 0
            if field == 'grand_total': return D('115.00')
            raise AssertionError('An unchanged source must not read '+field)
    assert discount_payable_adjustment(Ordinary(), D(100), D(15), amount=cent) == 0
