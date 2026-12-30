"""Pinned native serialization and INSERT, with explicit field/naming seams.

No installed Document lifecycle, tenant connection or native module mutation.
Only the selected native methods execute, and SQL is supplied by the owning
offline fixture. Field display precision must not be used as SQL column scale.
"""

import __future__
import datetime
import hashlib
import json
from pathlib import Path
from types import MethodType, SimpleNamespace

import frappe
from frappe.model import datetime_fields, float_like_fields, numeric_fieldtypes, table_fields
from frappe.utils import cint, cstr
from zatca_erpgulf.zatca_erpgulf.native_callables import bind_native_callable


ROOTS = {15: Path('/home/top1erp/erpnext-v15/frappe-bench/apps/frappe/frappe'),
    16: Path('/tmp/zatca-frappe16-persistence-e8d41dd')}


class FieldMeta:
    def __init__(self, definitions):
        self._fields = {name: frappe._dict(fieldname=name, fieldtype=kind, precision=2)
            for name, kind in definitions.items()}
        self.autoname, self.issingle = 'field:name', False

    def get_valid_columns(self): return tuple(self._fields)
    def get_valid_fields(self): return tuple(self._fields)
    def get_field(self, name): return self._fields.get(name)
    def get(self, name, filters=None):
        assert name == 'fields'
        return [field for field in self._fields.values() if not filters or field.fieldtype in numeric_fieldtypes]


class CurrencyDocument:
    """Plain stored values plus the native methods; no fake save/submit."""
    def get(self, name, default=None): return self.__dict__.get(name, default)
    def set(self, name, value): setattr(self, name, value)


def native_methods(major, flt, *, sql=None):
    record = json.loads((Path(__file__).with_name('fixtures')/'native_currency_persistence_oracle.json').read_text())[str(major)]
    database = SimpleNamespace(VARCHAR_LEN=140)
    runtime = SimpleNamespace(db=database, flags=frappe._dict(in_install=False))
    # Field-length string conversion retains the actual helper and Unicode
    # service without depending on another fixture's numeric-settings facade.
    native_cstr = bind_native_callable(cstr, frappe=frappe)
    scope = dict(frappe=runtime, _dict=frappe._dict, _=str, flt=flt, cint=cint, cstr=native_cstr,
        datetime=datetime, DatetimeTypes=datetime.date | datetime.datetime | datetime.time | datetime.timedelta,
        table_fields=table_fields, datetime_fields=datetime_fields, float_like_fields=float_like_fields,
        numeric_fieldtypes=numeric_fieldtypes, DOCTYPES_FOR_DOCTYPE={'DocType', 'DocField', 'DocPerm',
            'DocType Action', 'DocType Link', 'DocType State'},
        max_positive_value={'smallint': 2**15-1, 'int': 2**31-1, 'bigint': 2**63-1})
    for relative, item in record['files'].items():
        raw = (ROOTS[major]/relative).read_bytes()
        assert hashlib.sha256(raw).hexdigest() == item['sha256']
        for name, method in item['methods'].items():
            assert hashlib.sha256(method['source'].encode()).hexdigest() == method['sha256']
            exec(compile(method['source'], 'pinned-currency-persistence/'+name, 'exec',
                flags=__future__.annotations.compiler_flag), scope)
    scope['setup_type_map'](database)
    if sql is not None:
        database.sql = sql
        database.is_primary_key_violation = database.is_unique_key_violation = lambda error: False
    return scope


def currency_document(scope, doctype, values, definitions=None):
    doc = CurrencyDocument()
    doc.__dict__.update(values)
    doc.doctype, doc.creation, doc.docstatus = doctype, '2026-10-10 09:00:00', values.get('docstatus', 0)
    doc.flags = frappe._dict()
    doc.meta = FieldMeta(definitions or {name: 'Data' if name == 'name' else 'Currency' for name in values})
    for name in ('_fix_numeric_types', '_validate_length', 'get_valid_dict', 'db_insert'):
        setattr(doc, name, MethodType(scope[name], doc))
    return doc
