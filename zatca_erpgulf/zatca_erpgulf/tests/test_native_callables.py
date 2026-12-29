"""Private native local-import bindings without changing process imports."""

import builtins
import math
from unittest.mock import Mock

import pytest
import frappe

from zatca_erpgulf.ksa_compliance.advance_ledger_budget import AdvanceLedgerBudgetError
from zatca_erpgulf.zatca_erpgulf.native_callables import bind_native_imports, bind_native_callable, NativeServices


def native(number=9, *, offset=2):
    from math import sqrt, ceil
    from decimal import Decimal
    return Decimal(str(sqrt(number)+ceil(offset)))


def test_local_imports_are_private_and_retain_other_imports_code_and_defaults():
    original_builtins, original_sqrt = builtins.__import__, math.sqrt
    first = bind_native_imports(native, 'math', sqrt=lambda value: value*10)
    second = bind_native_imports(native, 'math', sqrt=lambda value: value*100)
    assert first.__code__ is native.__code__ and second.__code__ is native.__code__
    assert str(native()) == '5.0' and first() == 92 and second() == 902 and str(native()) == '5.0'
    assert first.__kwdefaults__ == native.__kwdefaults__ and first.__kwdefaults__ is not native.__kwdefaults__
    assert first.__globals__ is not native.__globals__
    assert builtins.__import__ is original_builtins and math.sqrt is original_sqrt
    assert first.__globals__['__builtins__'] is not second.__globals__['__builtins__']


@pytest.mark.parametrize('function,module,dependencies', [(Mock(), 'math', {'sqrt': Mock()}),
    (native, 'missing_module', {'sqrt': Mock()}), (native, 'math', {}),
    (native, 'math', {'unknown': Mock()}), (native, None, {'sqrt': Mock()})])
def test_unsupported_local_import_contract_is_rejected(function, module, dependencies):
    # Names must occur in this exact native body. Contract validation itself
    # must not resolve an arbitrary module or execute the caller.
    with pytest.raises(AdvanceLedgerBudgetError): bind_native_imports(function, module, **dependencies)


def test_forwarded_services_preserve_result_identity_and_never_mutate_the_source():
    source = Mock()
    dependency = object()
    private = NativeServices(source, declared=dependency)
    assert private.declared is dependency and private.other is source.other
    assert 'declared' not in vars(source)


def test_failed_bound_import_does_not_replace_the_original_importer():
    original = builtins.__import__
    bound = bind_native_imports(native, 'math', sqrt=Mock(side_effect=RuntimeError('OWNED FAILURE')))
    with pytest.raises(RuntimeError, match='OWNED FAILURE'): bound()
    assert builtins.__import__ is original and str(native()) == '5.0'


def test_real_frappe_whitelist_validation_is_kept_on_each_private_binding(monkeypatch):
    monkeypatch.setattr(frappe.local, 'flags', frappe._dict(in_test=True), raising=False)
    scope = dict(helper=lambda value: value+1)
    exec('def caller(value: int):\n    return helper(value)', scope)
    wrapped = frappe.whitelist()(scope['caller'])
    first = bind_native_callable(wrapped, helper=lambda value: value*10)
    second = bind_native_callable(wrapped, helper=lambda value: value*100)
    assert first.__code__ is wrapped.__code__ and second.__code__ is wrapped.__code__
    assert wrapped('3') == 4 and first('3') == 30 and second('3') == 300 and wrapped('3') == 4
    with pytest.raises(frappe.exceptions.FrappeTypeError): first('not an integer')
    assert wrapped in frappe.whitelisted and first not in frappe.whitelisted
    assert first.__closure__ != wrapped.__closure__


def test_real_validation_wrapper_is_also_kept_for_a_local_import_binding(monkeypatch):
    monkeypatch.setattr(frappe.local, 'flags', frappe._dict(in_test=True), raising=False)
    scope = {}
    exec('def caller(value: int):\n    from math import sqrt\n    return sqrt(value)', scope)
    wrapped = frappe.whitelist()(scope['caller'])
    bound = bind_native_imports(wrapped, 'math', sqrt=lambda value: value*10)
    assert bound('9') == 90 and wrapped('9') == 3
    with pytest.raises(frappe.exceptions.FrappeTypeError): bound('not an integer')


def test_composed_private_bindings_keep_the_earlier_seam_and_real_validation(monkeypatch):
    monkeypatch.setattr(frappe.local, 'flags', frappe._dict(in_test=True), raising=False)
    scope = dict(helper=lambda value: value+1)
    exec('def caller(value: int):\n    from math import sqrt\n    return helper(sqrt(value))', scope)
    wrapped = frappe.whitelist()(scope['caller'])
    first = bind_native_callable(wrapped, helper=lambda value: value*10)
    second = bind_native_imports(first, 'math', sqrt=lambda value: value)
    third = bind_native_callable(second, helper=lambda value: value*100)
    assert first('9') == 30 and second('9') == 90 and third('9') == 900
    assert wrapped('9') == 4
    with pytest.raises(frappe.exceptions.FrappeTypeError): third('not an integer')
