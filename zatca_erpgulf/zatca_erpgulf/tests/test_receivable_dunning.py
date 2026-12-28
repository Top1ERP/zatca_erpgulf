"""Dunning compatibility routes never imply extra read or mutation grants."""

import ast
from pathlib import Path
import sys
from types import SimpleNamespace
from unittest.mock import Mock

import frappe
import pytest

from zatca_erpgulf.zatca_erpgulf import receivable_dunning as service


def test_missing_optional_schema_preserves_native_validation(monkeypatch):
    monkeypatch.setattr(service, 'supports_advance_deduction_schema', lambda: False)
    verify = Mock(side_effect=AssertionError('unexpected supplemental read'))
    monkeypatch.setattr(service, '_validate', verify)
    assert service.validate(object()) is None
    verify.assert_not_called()


@pytest.mark.parametrize('ignore_permissions', [False, True])
def test_public_mapping_wrapper_preserves_native_arguments_and_return_identity(monkeypatch, ignore_permissions):
    native = Mock(return_value=object())
    monkeypatch.setitem(sys.modules, 'erpnext.accounts.doctype.sales_invoice.sales_invoice', SimpleNamespace(create_dunning=native))
    path = Path(__file__).resolve().parents[2]/'overrides/advance_receivables.py'
    node = next(node for node in ast.parse(path.read_bytes()).body if isinstance(node, ast.FunctionDef) and node.name == 'create_dunning')
    node.decorator_list = []
    scope = {}
    exec(compile(ast.fix_missing_locations(ast.Module(body=[node], type_ignores=[])), str(path), 'exec'), scope)
    target = frappe._dict(doctype='Dunning')
    assert scope['create_dunning']('OWNED-INVOICE', target, ignore_permissions) is native.return_value
    native.assert_called_once_with('OWNED-INVOICE', target, ignore_permissions)
