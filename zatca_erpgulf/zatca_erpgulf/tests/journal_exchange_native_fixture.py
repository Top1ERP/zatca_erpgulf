"""Pinned native gain/loss creator, rate lookup, validation and GL projection.

No installed lifecycle or site. Account/source lookups, ORM metadata/save/submit
are explicit seams; native creator and monetary bodies execute unchanged in a
separate namespace so journal/receipt method names cannot replace each other.
"""

import __future__
import ast
import hashlib
import json
from pathlib import Path
import textwrap
from types import MethodType

import frappe

from .test_advance_financial_pipeline import ROOTS
from .test_native_financial_calculation import NativeRecord
from .payment_entry_native_fixture import native_payment


def journal_namespace(c, major):
    namespace = dict(c.methods)
    records = json.loads((Path(__file__).with_name('fixtures')/'advance_native_journal_sources.json').read_text())[str(major)]
    for relative, record in records['files'].items():
        content = (ROOTS[major]/relative).read_bytes()
        assert hashlib.sha256(content).hexdigest() == record['sha256']
        tree = ast.parse(content)
        cls = next((node for node in tree.body if isinstance(node, ast.ClassDef) and node.name == record['class']), None)
        for node in (*tree.body, *(cls.body if cls else [])):
            if isinstance(node, ast.FunctionDef) and node.name in record['closures']:
                source = textwrap.dedent(ast.get_source_segment(content.decode(), node))
                assert hashlib.sha256(source.encode()).hexdigest() == record['closures'][node.name]
                exec(compile(source, relative+'/'+node.name, 'exec', flags=__future__.annotations.compiler_flag), namespace)
    return namespace


def qualified_journal(c, document, namespace):
    from zatca_erpgulf.ksa_compliance.advance_ledger_budget import AdvanceLedgerBudgetError
    from zatca_erpgulf.zatca_erpgulf import journal_exchange_currency
    from zatca_erpgulf.zatca_erpgulf import receivable_writeoff
    from zatca_erpgulf.zatca_erpgulf import receivable_writeoff_history
    from zatca_erpgulf.zatca_erpgulf.template_vat_source import fail_declared_vat
    names = ('set_exchange_rate', 'set_amounts_in_company_currency', 'set_total_debit_credit', 'build_gl_map')
    parent = type('PinnedJournalEntry', (NativeRecord,), {name: namespace[name] for name in names} |
        {name: c.methods[name] for name in ('get_gl_dict', 'get_voucher_subtype')})
    path = Path(__file__).resolve().parents[2]/'overrides/advance_receivables.py'
    cls = next(node for node in ast.parse(path.read_bytes()).body if isinstance(node, ast.ClassDef) and node.name == 'ZatcaJournalEntry')
    for method in cls.body:
        if isinstance(method, ast.FunctionDef): method.decorator_list = []
    environment = dict(JournalEntry=parent, frappe=c.runtime, _=str,
        flt=c.flt,
        AdvanceLedgerBudgetError=AdvanceLedgerBudgetError, journal_exchange_currency=journal_exchange_currency,
        fail_declared_vat=fail_declared_vat, receivable_writeoff=receivable_writeoff,
        receivable_writeoff_history=receivable_writeoff_history)
    exec(compile(ast.fix_missing_locations(ast.Module(body=[cls], type_ignores=[])), str(path), 'exec'), environment)
    result = environment[cls.name].__new__(environment[cls.name])
    result.__dict__.update({name: value for name, value in vars(document).items()
        if name not in (*names, 'get_gl_dict', 'get_voucher_subtype')})
    return result


def prepare_native_exchange(c, major, *, qualified=False, payment=None, name='FX-JOURNAL', on_submit=None):
    """Install explicit new-document/save/submit services for the native caller.

    The optional owned-SQL submit callback runs inside that caller. It cannot
    alter the creator, rate policy, currency validator or GL monetary bodies.
    """
    # Initialize the exact native AccountsController metadata context, without
    # posting that receipt. The journal's namespace remains independent below.
    payment = payment or native_payment(c)
    c.currencies['FX'] = 'SAR'
    cached = c.runtime.get_cached_value
    def cached_value(dt, name, fields, **options):
        if (dt, fields) == ('Company', 'exchange_gain_loss_account'): return 'FX'
        values = {'account_currency': c.currencies.get(name), 'account_type': getattr(c, 'account_types', {}).get(name,
            'Receivable' if name in {doc.debit_to for doc in c.documents.values()} else 'Expense'),
            'root_type': 'Asset' if name == 'AR' else 'Expense', 'company': c.doc.company}
        if dt == 'Account':
            if isinstance(fields, list): return frappe._dict({field: values[field] for field in fields})
            return values[fields]
        return cached(dt, name, fields)
    c.runtime.get_cached_value = cached_value
    original_value = c.runtime.db.get_value
    def get_value(dt, name, field, *args, **options):
        if dt == 'Sales Invoice' and field == 'conversion_rate':
            return c.documents[name].conversion_rate
        return original_value(dt, name, field, *args, **options)
    c.runtime.db.get_value = get_value
    namespace = journal_namespace(c, major)
    document = NativeRecord(doctype='Journal Entry', name=name, docstatus=0,
        company_currency='SAR', accounts=[], due_date=None, finance_book=None,
        party_not_required=False, remark=None, flags=frappe._dict())
    for name in ('get_gl_dict', 'get_voucher_subtype'):
        setattr(document, name, MethodType(c.methods[name], document))
    for name in ('set_exchange_rate', 'set_amounts_in_company_currency', 'set_total_debit_credit', 'build_gl_map'):
        setattr(document, name, MethodType(namespace[name], document))
    if qualified:
        document = qualified_journal(c, document, namespace)
    def append(table, values):
        assert table == 'accounts'
        values = dict(values)
        defaults = dict(doctype='Journal Entry Account', name=document.name+'-ROW-'+str(len(document.accounts)+1),
            idx=len(document.accounts)+1, debit=0, credit=0, debit_in_account_currency=0,
            credit_in_account_currency=0, user_remark=None, against_account=None, project=None,
            advance_voucher_type=None, advance_voucher_no=None, party=None, party_type=None)
        document.accounts.append(NativeRecord(**(defaults | values)))
    document.append = append
    def save():
        document.set_exchange_rate()
        document.set_amounts_in_company_currency()
        document.set_total_debit_credit()
    document.save = save
    def submit():
        document.docstatus = 1
        if on_submit is not None: on_submit(document)
    document.submit = submit
    c.runtime.new_doc = lambda dt: document if dt == 'Journal Entry' else None
    namespace['qb'] = c.runtime.qb
    namespace['get_link_to_form'] = lambda dt, name: name
    return document, namespace


def create_native_exchange(c, major, difference, *, qualified=False, payment=None, reference=None, name='FX-JOURNAL',
        via_payment=False):
    payment = payment or native_payment(c)
    document, namespace = prepare_native_exchange(c, major, qualified=qualified, payment=payment, name=name)
    if via_payment:
        # The caller runs its original duplicate lookup on the owned SQL schema,
        # chooses account/sign/index itself and invokes the original creator.
        from unittest.mock import Mock
        namespace['qb'] = c.runtime.qb
        namespace['get_link_to_form'] = lambda dt, name: name
        c.runtime.msgprint = Mock()
        payment.is_payable_account = MethodType(namespace['is_payable_account'], payment)
        namespace['make_exchange_gain_loss_journal'](payment, dimensions_dict=frappe._dict())
        assert document.docstatus == 1 and len(document.accounts) == 2
    else:
        side, other = ('debit', 'credit') if difference > 0 else ('credit', 'debit')
        account = (reference.get('account') if payment.get('book_advance_payments_in_separate_party_account')
            else payment.get('paid_from' if payment.payment_type == 'Receive' else 'paid_to')) if reference else 'AR'
        index = reference.idx if reference else 1
        name = namespace['create_gain_loss_journal'](c.doc.company, payment.posting_date, 'Customer',
            c.doc.customer, account, 'FX', difference, side, other, 'Sales Invoice',
            reference.reference_name if reference else c.advance.name, index,
            'Payment Entry', payment.name, index, 'COST', {})
        assert name == document.name
    rows = document.build_gl_map()
    c.methods['process_debit_credit_difference'](rows)
    for row in rows: c.methods['validate_currency'](row)
    return document, rows
