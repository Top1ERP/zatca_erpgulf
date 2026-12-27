"""Bind declared dependencies on a private native callable, never its module.

This seam retains installed ERPNext monetary/caller bodies while replacing a
specific query provider. There is no runtime AST rewrite, module monkey patch,
request-local global mutation or copy of the vendor's business logic.
"""

from functools import update_wrapper
from types import FunctionType

from zatca_erpgulf.ksa_compliance.advance_ledger_budget import AdvanceLedgerBudgetError


def bind_native_callable(function, **dependencies):
    if not isinstance(function, FunctionType) or not dependencies or not set(dependencies) <= set(function.__code__.co_names):
        raise AdvanceLedgerBudgetError('receivable_native_dependency_contract')
    namespace = dict(function.__globals__, **dependencies)
    bound = FunctionType(function.__code__, namespace, function.__name__, function.__defaults__, function.__closure__)
    bound.__kwdefaults__ = None if function.__kwdefaults__ is None else dict(function.__kwdefaults__)
    update_wrapper(bound, function)
    return bound
