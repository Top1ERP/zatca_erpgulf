"""Native serialization/INSERT and foreign GL/PLE on fixture-owned SQL only."""

from copy import deepcopy
from decimal import Decimal as D, ROUND_HALF_UP

import pytest

from .test_receivable_dunning_payment_mariadb import (
    pytestmark, isolated_server, connections, ledger_connection, owned_report_dates,
    owned_snapshot_masters, owned_selector_headers, owned_schedules, owned_status_tables,
    owned_fee_sources, upstream16, fee_context, partial, stored,
)
from .test_field_rounding import framework
from .native_currency_persistence_fixture import currency_document, native_methods


@pytest.mark.parametrize('major', [15, 16])
@pytest.mark.parametrize('supplied,expected', [('0.003201584', '0.003201584'),
    ('0.000000001', '0.000000001'), ('0.0000000006', '0.000000001')])
def test_native_insert_uses_physical_nine_decimal_scale_instead_of_display_two(
        monkeypatch, upstream16, ledger_connection, major, supplied, expected):
    flt = framework(major, upstream16, monkeypatch, 'Commercial Rounding').flt
    def sql(statement, values):
        with ledger_connection.cursor() as cursor:
            cursor.execute(statement, values)
            return cursor.fetchall() if cursor.description else ()
    scope = native_methods(major, flt, sql=sql)
    kind, length = scope['frappe'].db.type_map['Currency']
    with ledger_connection.cursor() as cursor:
        cursor.execute('DROP TABLE IF EXISTS `tabNative Currency Probe`')
        cursor.execute('CREATE TABLE `tabNative Currency Probe` (name varchar(140) primary key,'
            'unallocated_amount '+kind+'('+length+')) ENGINE=InnoDB')
    doc = currency_document(scope, 'Native Currency Probe', {'name': 'NATIVE', 'unallocated_amount': supplied})
    doc._fix_numeric_types()
    doc._validate_length()
    doc.db_insert()
    with ledger_connection.cursor() as cursor:
        cursor.execute('SELECT unallocated_amount FROM `tabNative Currency Probe` WHERE name=%s', ['NATIVE'])
        assert cursor.fetchone() == (D(expected),)
    assert D(str(doc.unallocated_amount)) == D(supplied)


PAYMENT_NUMBERS = ('paid_amount', 'received_amount', 'base_paid_amount', 'base_received_amount',
    'total_allocated_amount', 'base_total_allocated_amount', 'unallocated_amount',
    'source_exchange_rate', 'target_exchange_rate')


@pytest.fixture
def owned_payment_numbers(owned_fee_sources, ledger_connection):
    with ledger_connection.cursor() as cursor:
        for field in PAYMENT_NUMBERS:
            cursor.execute('ALTER TABLE `tabPayment Entry` ADD COLUMN `'+field+'` decimal(21,9)')
    ledger_connection.commit()  # All DDL precedes source vouchers.


@pytest.mark.parametrize('major', [15, 16])
def test_native_foreign_dunning_fraction_survives_parent_gl_and_payment_ledger_storage(
        monkeypatch, upstream16, ledger_connection, owned_payment_numbers, major):
    from .dunning_payment_native_fixture import constructor
    from .payment_entry_native_fixture import native_payment, qualified_payment, native_payment_rows
    from .test_advance_ledger_release_mariadb import GL, MONEY
    from zatca_erpgulf.zatca_erpgulf import receivable_dunning_fee as fees
    c, target, runtime = fee_context(monkeypatch, upstream16, ledger_connection, major, currency='USD')
    from .advance_receivable_native_fixture import display_queries
    with display_queries(c, monkeypatch):
        partial(c, ledger_connection)
        constructor(monkeypatch, c, target, runtime, major)
        from zatca_erpgulf.zatca_erpgulf import receivable_dunning_payment as service
        result = service.get_payment_entry('Dunning', target.name, reference_date='2026-10-10')
        result.validate_amounts()  # Actual pinned native amount validator accepts it.
        service.validate_fees(result, lock=True)
        result.name, result.docstatus = 'NATIVE-FOREIGN-FEE', 1
        scope = native_methods(major, c.flt, sql=c.runtime.db.sql)
        fields = {'name': 'Data', 'docstatus': 'Int', 'company': 'Link', 'party_type': 'Link',
            'party': 'Dynamic Link', 'payment_type': 'Select', 'posting_date': 'Date',
            **{name: 'Float' if name.endswith('exchange_rate') else 'Currency' for name in PAYMENT_NUMBERS}}
        parent = currency_document(scope, 'Payment Entry', {key: result.get(key) for key in fields}, fields)
        parent._validate_length()
        parent.db_insert()
        fee, = result.deductions
        alias = fees.fields(runtime)[0]
        with ledger_connection.cursor() as cursor:
            cursor.execute('INSERT INTO `tabPayment Entry Deduction` (name,parent,account,amount,'+alias+') VALUES (%s,%s,%s,%s,%s)',
                ['OWNED-FEE', result.name, fee.account, fee.amount, target.name])
            cursor.execute('INSERT INTO `tabPayment Entry Reference` VALUES (%s,%s,%s)',
                [result.name, 'Sales Invoice', 'ADVANCE'])
        payment = native_payment(c, allocated=0, amount=0)
        for key, value in result.items():
            if not callable(value): setattr(payment, key, deepcopy(value))
        payment = qualified_payment(c, payment)
        rows = native_payment_rows(c, payment)
        for index, row in enumerate(rows):
            values = {key: row.get(key, 0 if key in MONEY else None) for key in GL}
            values.update(name=result.name+'-GL-'+str(index), is_cancelled=0)
            definitions = {key: 'Currency' if key in MONEY else 'Check' if key == 'is_cancelled' else 'Data' for key in GL}
            doc = currency_document(scope, 'GL Entry', values, definitions)
            doc._validate_length()
            doc.db_insert()
        # Native PLE mapping/on_update execute. Its insertion remains the
        # explicit owned SQL seam from the existing qualified ledger fixture.
        c.ple_create(rows)
        budget = fees.read(runtime, target)
    quantum = D('0.000000001')
    amount = D(str(result.unallocated_amount)).quantize(quantum, rounding=ROUND_HALF_UP)
    with ledger_connection.cursor() as cursor:
        cursor.execute('SELECT unallocated_amount FROM `tabPayment Entry` WHERE name=%s', [result.name])
        assert cursor.fetchone() == (amount,)
        cursor.execute("SELECT sum(credit),sum(credit_in_account_currency) FROM `tabGL Entry` WHERE voucher_no=%s AND account='AR' AND against_voucher IS NULL", [result.name])
        assert cursor.fetchone() == (D('.01'), amount)
        cursor.execute("SELECT sum(amount),sum(amount_in_account_currency) FROM `tabPayment Ledger Entry` WHERE voucher_no=%s AND against_voucher_type='Payment Entry' AND against_voucher_no=%s", [result.name, result.name])
        assert cursor.fetchone() == (-D('.01'), -amount)
        cursor.execute("SELECT outstanding_amount FROM `tabSales Invoice` WHERE name='ADVANCE'")
        assert cursor.fetchone() == (D(0),)
    assert D(0) < amount < D('.01')
    assert budget.paid_base == D('31.23') and budget.remaining_base == 0
    assert result.difference_amount == 0 and result.paid_amount == 20
