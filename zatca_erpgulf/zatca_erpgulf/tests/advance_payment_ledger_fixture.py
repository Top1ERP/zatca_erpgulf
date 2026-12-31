"""Owned PLE persistence seam with pinned native creation/query/update bodies.

No installed Document lifecycle, tenant discovery or global DB binding. Native
QueryPaymentLedger uses Frappe's real SQL builder; only execution routes to the
fixture connection. Master validation, status/dunning/notifications remain seams.
"""

from unittest.mock import Mock

import frappe
from frappe.query_builder import AliasedQuery, Case, Criterion, Table
from frappe.query_builder.builder import MariaDB
from frappe.query_builder.functions import Max, Sum
from frappe.query_builder.terms import NamedParameterWrapper

from zatca_erpgulf.zatca_erpgulf.tests.test_native_financial_calculation import NativeRecord


PLE_FIELDS = ('name', 'docstatus', 'company', 'account_type', 'account', 'account_currency',
    'party_type', 'party', 'voucher_type', 'voucher_no', 'voucher_detail_no', 'against_voucher_type',
    'against_voucher_no', 'amount', 'amount_in_account_currency', 'delinked', 'cost_center',
    'project', 'finance_book', 'posting_date', 'due_date', 'remarks')


def create_payment_ledger_schema(cursor):
    """DDL runs before any fixture voucher, never inside a posting transaction."""
    cursor.execute('CREATE TABLE `tabAccount` (name varchar(140) primary key, account_type varchar(30), company varchar(140)) ENGINE=InnoDB')
    columns = ','.join('`'+field+'` decimal(21,9)' if field in ('amount', 'amount_in_account_currency') else
        '`'+field+'` int' if field in ('docstatus', 'delinked') else '`'+field+'` varchar(140)' for field in PLE_FIELDS)
    cursor.execute('CREATE TABLE `tabPayment Ledger Entry` ('+columns+', PRIMARY KEY(name), INDEX(against_voucher_no)) ENGINE=InnoDB')


def install_native_payment_ledger(c, connection, monkeypatch, *, connection_provider=None):
    current_connection = connection_provider or (lambda: connection)
    c.receivable_accounts = {doc.debit_to for doc in c.documents.values()}
    account_types = {account: 'Receivable' for account in c.receivable_accounts}
    account_types.update({account: kind for account, kind in getattr(c, 'account_types', {}).items()
        if kind in ('Receivable', 'Payable')})
    with connection.cursor() as cursor:
        cursor.executemany('INSERT INTO `tabAccount` (name,account_type,company) VALUES (%s,%s,%s)',
            [(account, account_types[account], c.doc.company) for account in sorted(account_types)])

    def run(query, **options):
        collector = NamedParameterWrapper()
        statement = query.get_sql(param_wrapper=collector)
        return c.runtime.db.sql(statement, collector.get_parameters(), **options)
    monkeypatch.setattr(MariaDB._BuilderClasss, 'run', run, raising=False)
    c.runtime.qb = c.methods['qb'] = MariaDB
    c.methods.update(Table=Table, AliasedQuery=AliasedQuery, Case=Case, Criterion=Criterion, Max=Max, Sum=Sum,
        get_advance_payment_doctypes=lambda: ['Sales Order', 'Purchase Order'],
        validate_frozen_account=Mock(), validate_balance_type=Mock())
    cached = c.runtime.get_cached_value
    def cached_value(dt, name, field):
        if dt == 'Account' and field == 'account_type':
            return 'Receivable' if name in c.receivable_accounts else getattr(c, 'account_types', {}).get(name)
        return cached(dt, name, field)
    c.runtime.get_cached_value = cached_value
    def set_value(dt, name, field, value):
        assert dt == 'Sales Invoice' and field == 'outstanding_amount'
        with current_connection().cursor() as cursor:
            cursor.execute('UPDATE `tabSales Invoice` SET outstanding_amount=%s WHERE name=%s', (value, name))
    c.runtime.db.set_value = set_value
    for doc in c.documents.values():
        doc.outstanding_amount = 0
        doc.set_status, doc.notify_update = Mock(), Mock()
    from erpnext.accounts.doctype.dunning import dunning
    c.dunning = Mock()
    monkeypatch.setattr(dunning, 'update_linked_dunnings', c.dunning)
    get_doc, serial = c.runtime.get_doc, [0]
    payment_fields = getattr(c, 'payment_ledger_fields', PLE_FIELDS)
    def document(arg, name=None, **options):
        if not isinstance(arg, dict): return get_doc(arg, name, **options)
        assert arg['doctype'] == 'Payment Ledger Entry'
        doc = NativeRecord(**arg)
        doc.flags = frappe._dict()
        doc.validate_account_details = Mock()
        doc.validate_dimensions_for_pl_and_bs = Mock()
        doc.validate_allowed_dimensions = Mock()
        def submit():
            serial[0] += 1
            doc.name, doc.docstatus = 'PLE-'+str(serial[0]), 1
            fields = getattr(c, 'payment_ledger_fields', payment_fields)
            with current_connection().cursor() as cursor:
                cursor.execute('INSERT INTO `tabPayment Ledger Entry` ('+','.join('`'+field+'`' for field in fields)+') VALUES ('+
                    ','.join(['%s']*len(fields))+')', [doc.get(field) for field in fields])
            c.methods['payment_ledger_on_update'](doc)
        doc.submit = submit
        return doc
    c.runtime.get_doc = c.runtime.get_lazy_doc = document
    c.ple_create = lambda rows, **options: c.methods['create_payment_ledger_entry'](rows, **options)
    c.ple_update = c.methods['update_voucher_outstanding']
    # Existing owned source GL precedes the final. Mapping/flag propagation and
    # native PLE on_update execute; insertion above is the explicit ORM seam.
    rows = c.runtime.db.sql('SELECT * FROM `tabGL Entry` WHERE is_cancelled=0', (), as_dict=True)
    c.ple_create(rows, update_outstanding='No')
    for reference, account in sorted({(row.against_voucher or row.voucher_no, row.account)
            for row in rows if row.account in c.receivable_accounts
            and (row.against_voucher_type or row.voucher_type) == 'Sales Invoice'}):
        c.ple_update('Sales Invoice', reference, account, 'Customer', c.advance.customer)
    c.dunning.reset_mock()
    for doc in c.documents.values():
        doc.set_status.reset_mock()
        doc.notify_update.reset_mock()
