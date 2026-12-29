"""Pinned native repost controller/worker functions; no installed lifecycle."""

import ast
import hashlib
import json
from pathlib import Path
from types import SimpleNamespace

import frappe

from .test_advance_financial_pipeline import ROOTS


def load(major, runtime):
    record = json.loads((Path(__file__).with_name('fixtures')/'receivable_repost_native_oracle.json').read_text())[str(major)]
    result, scopes = {}, {}
    for relative, item in record['files'].items():
        assert hashlib.sha256((ROOTS[major]/relative).read_bytes()).hexdigest() == item['sha256']
        scope = dict(frappe=runtime, qb=runtime.qb, _=str,
            HANDLED_VOUCHER_STATUSES=('Reposted', 'Skipped'))
        scopes[relative] = scope
        for qualified, excerpt in item['excerpts'].items():
            source = excerpt['source']
            assert hashlib.sha256(source.encode()).hexdigest() == excerpt['sha256']
            node = ast.parse(source).body[0]
            decorated = bool(node.decorator_list)
            node.decorator_list = []
            exec(compile(ast.fix_missing_locations(ast.Module(body=[node], type_ignores=[])),
                'pinned-repost/'+relative+'/'+qualified, 'exec'), scope)
            if decorated:
                # The actual framework whitelist/argument-validation wrapper,
                # with explicit in_test flags supplied by the owning fixture.
                scope[node.name] = frappe.whitelist()(scope[node.name])
            result[qualified] = scope[node.name]
    return SimpleNamespace(**result), scopes
