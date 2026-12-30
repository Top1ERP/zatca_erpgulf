"""Native field display precision is not a two-decimal storage rule."""

from decimal import Decimal as D

import pytest

from .test_calculation_precision import upstream16
from .test_field_rounding import framework
from .native_currency_persistence_fixture import currency_document, native_methods


@pytest.mark.parametrize('major', [15, 16])
@pytest.mark.parametrize('value', ['0.003201584', '31.230000001', '0.000000001'])
def test_native_numeric_conversion_length_and_serialization_preserve_subcent_currency(
        monkeypatch, upstream16, major, value):
    flt = framework(major, upstream16, monkeypatch, 'Commercial Rounding').flt
    scope = native_methods(major, flt)
    doc = currency_document(scope, 'Payment Entry', {'name': 'NATIVE', 'unallocated_amount': value})
    assert doc.meta.get_field('unallocated_amount').precision == 2
    doc._fix_numeric_types()
    doc._validate_length()
    result = doc.get_valid_dict()
    assert D(str(result['unallocated_amount'])) == D(value)
    assert scope['frappe'].db.type_map['Currency'] == ('decimal', '21,9')
    assert D(str(doc.unallocated_amount)) == D(value)
