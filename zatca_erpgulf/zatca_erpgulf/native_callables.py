"""Bind declared dependencies on a private native callable, never its module.

This seam retains installed ERPNext monetary/caller bodies while replacing a
specific query provider. There is no runtime AST rewrite, module monkey patch,
request-local global mutation or copy of the vendor's business logic.
"""

from functools import update_wrapper
import builtins
from types import FunctionType

from zatca_erpgulf.ksa_compliance.advance_ledger_budget import AdvanceLedgerBudgetError


def _copy(function, namespace, closure=None):
    bound = FunctionType(function.__code__, namespace, function.__name__, function.__defaults__,
        function.__closure__ if closure is None else closure)
    bound.__kwdefaults__ = None if function.__kwdefaults__ is None else dict(function.__kwdefaults__)
    update_wrapper(bound, function)
    return bound


def _bind(function, binder, depth=0):
    """Keep real validation decorators, replacing only their body reference.

    Frappe whitelist wraps a function in a closure for argument validation. An
    unwrap would omit that validation; rebinding its closure retains every
    wrapper instruction/condition and changes no shared cell or registration.
    """
    if not isinstance(function, FunctionType) or depth > 16:
        raise AdvanceLedgerBudgetError('receivable_native_dependency_contract')
    target = getattr(function, '__wrapped__', None)
    cells = function.__closure__ or ()
    matching = []
    for cell in cells:
        try:
            matching.append(isinstance(target, FunctionType) and cell.cell_contents is target)
        except ValueError:
            matching.append(False)
    if any(matching):
        body = _bind(target, binder, depth+1)
        replacement = (lambda: body).__closure__[0]
        closure = tuple(replacement if match else cell for cell, match in zip(cells, matching))
        bound = _copy(function, dict(function.__globals__), closure)
        bound.__wrapped__ = body
        return bound
    return binder(function)


def bind_native_callable(function, **dependencies):
    def bind_body(body):
        if not dependencies or not set(dependencies) <= set(body.__code__.co_names):
            raise AdvanceLedgerBudgetError('receivable_native_dependency_contract')
        return _copy(body, dict(body.__globals__, **dependencies))
    return _bind(function, bind_body)


class NativeServices:
    """Forward all undeclared services without mutating the original object."""

    def __init__(self, source, **dependencies):
        self._source, self._dependencies = source, dependencies

    def __getattr__(self, name):
        if name in self._dependencies:
            return self._dependencies[name]
        return getattr(self._source, name)


def bind_native_imports(function, module_name, **dependencies):
    """Bind one literal local import on this callable's private builtins only.

    ERP16 imports ledger deletion services inside its worker. Binding globals
    cannot reach that seam. Keep its exact code and native import resolution;
    replace only explicitly named imported services. No module, sys.modules or
    process-wide import hook changes, and no caller-provided module path exists.
    """
    return _bind(function, lambda body: _bind_import_body(body, module_name, dependencies))


def _bind_import_body(function, module_name, dependencies):
    if (type(module_name) is not str or
            module_name not in function.__code__.co_names or not dependencies or
            not set(dependencies) <= set(function.__code__.co_names)):
        raise AdvanceLedgerBudgetError('receivable_native_import_contract')
    namespace = dict(function.__globals__)
    original = namespace.get('__builtins__', builtins)
    private = dict(original if isinstance(original, dict) else vars(original))
    native_import = private['__import__']

    def scoped_import(name, globals=None, locals=None, fromlist=(), level=0):
        module = native_import(name, globals, locals, fromlist, level)
        if level == 0 and name == module_name and fromlist:
            return NativeServices(module, **dependencies)
        return module

    private['__import__'] = scoped_import
    namespace['__builtins__'] = private
    return _copy(function, namespace)
