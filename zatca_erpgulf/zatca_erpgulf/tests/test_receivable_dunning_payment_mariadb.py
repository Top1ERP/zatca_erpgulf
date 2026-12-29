"""Actual current debt/saved terms for Dunning payment, owned SQL only."""

from copy import deepcopy
from decimal import Decimal as D
from types import SimpleNamespace
from unittest.mock import Mock

import frappe
import pymysql
import pytest

from .test_receivable_dunning_status_mariadb import (
    pytestmark, isolated_server, connections, ledger_connection, owned_report_dates,
    owned_snapshot_masters, owned_selector_headers, owned_schedules, owned_status_tables,
    upstream16, status_context, stored,
)
from .test_advance_payment_collection_mariadb import native_receipt
from .test_advance_ledger_release_mariadb import store_gl
from .advance_receivable_native_fixture import display_queries
from zatca_erpgulf.zatca_erpgulf import receivable_dunning_claim as claim
from zatca_erpgulf.zatca_erpgulf import receivable_dunning_fee as fees, receivable_dunning_payment as service
from zatca_erpgulf.ksa_compliance.advance_ledger_budget import AdvanceLedgerBudgetError
from zatca_erpgulf.zatca_erpgulf.template_vat_source import DeclaredVatError


def partial(c, connection, *, remaining=10):
    due = c.runtime.db.sql("SELECT outstanding_amount FROM `tabSales Invoice` WHERE name='ADVANCE'", ())[0][0]
    payment, rows = native_receipt(c, float(due-D(remaining)), amount=float(due-D(remaining)),
        reference_name='ADVANCE', name='PARTIAL-DUNNING')
    store_gl(connection, payment, rows)
    c.ple_create(rows)


@pytest.mark.parametrize('major', [15, 16])
@pytest.mark.parametrize('currency', ['SAR', 'USD'])
@pytest.mark.parametrize('terms', [1, 2])
def test_actual_native_partial_receipt_supplies_current_principal_without_rewriting_dunning(
        monkeypatch, upstream16, ledger_connection, major, currency, terms):
    c, target, scope, events = status_context(monkeypatch, upstream16, ledger_connection, major, currency=currency, terms=terms)
    original = deepcopy([stored(c, table) for table in ('Dunning', 'Overdue Payment')])
    with display_queries(c, monkeypatch):
        partial(c, ledger_connection)
        if terms == 2:
            # Explicit native schedule-persistence seam. The actual GL/PLE/
            # invoice update above supplies10; these two saved terms supply5/5.
            with ledger_connection.cursor() as cursor:
                cursor.execute("UPDATE `tabPayment Schedule` SET outstanding=5 WHERE parent='ADVANCE'")
        current = claim.principal(target)
    assert current.principal == 10 and current.account == 'AR'
    assert [row['outstanding'] for row in current.rows] == [D(10)/terms]*terms
    assert [stored(c, table) for table in ('Dunning', 'Overdue Payment')] == original


@pytest.mark.parametrize('major', [15, 16])
def test_partial_payment_cannot_guess_which_stale_term_was_paid(monkeypatch, upstream16, ledger_connection, major):
    c, target, scope, events = status_context(monkeypatch, upstream16, ledger_connection, major, terms=2)
    with display_queries(c, monkeypatch):
        partial(c, ledger_connection)
        with pytest.raises(AdvanceLedgerBudgetError) as caught: claim.principal(target)
    assert caught.value.code == 'receivable_dunning_schedule_balance'


@pytest.fixture
def owned_fee_sources(owned_status_tables, ledger_connection):
    with ledger_connection.cursor() as cursor:
        cursor.execute('ALTER TABLE `tabPayment Entry` ADD COLUMN company varchar(140), ADD COLUMN party_type varchar(30),'
            'ADD COLUMN party varchar(140),ADD COLUMN payment_type varchar(30),ADD COLUMN posting_date date')
        cursor.execute('ALTER TABLE `tabPayment Entry Deduction` ADD COLUMN name varchar(140),'
            'ADD COLUMN account varchar(140),ADD COLUMN cost_center varchar(140),ADD COLUMN custom_zatca_dunning varchar(140),ADD COLUMN idx int')
        cursor.execute('DROP TABLE IF EXISTS `tabPayment Entry Reference`')
        cursor.execute('CREATE TABLE `tabPayment Entry Reference` (parent varchar(140),reference_doctype varchar(140),reference_name varchar(140)) ENGINE=InnoDB')
        cursor.execute('DROP TABLE IF EXISTS `tabPayment Request`')
        cursor.execute('CREATE TABLE `tabPayment Request` (name varchar(140) primary key,reference_doctype varchar(140),'
            'reference_name varchar(140),outstanding_amount decimal(21,9),status varchar(30),docstatus int,'
            'transaction_date date,creation datetime) ENGINE=InnoDB')
    ledger_connection.commit()


def fee_context(monkeypatch, upstream16, connection, major, *, currency='SAR', hybrid=False, has_fee=True, terms=1):
    c, target, scope, events = status_context(monkeypatch, upstream16, connection, major,
        currency=currency, fees=has_fee, interest=0, terms=terms)
    target.income_account, target.cost_center = 'DUNNING-INCOME', 'COST'
    target.company_currency = 'SAR'
    aliases = fees.ALIASES if hybrid else (fees.ALIASES[0] if major == 16 else fees.ALIASES[1],)
    with connection.cursor() as cursor:
        cursor.execute('INSERT INTO `tabAccount` (name,account_type,company,account_currency) VALUES (%s,%s,%s,%s)',
            [target.income_account, 'Income Account', target.company, 'SAR'])
    runtime = scope['frappe']
    c.dunning_status_scope = scope
    original_meta, original_doc = runtime.get_meta, runtime.get_doc
    runtime.get_meta = lambda dt: SimpleNamespace(get_field=lambda field:
        SimpleNamespace(fieldtype='Link', options='Dunning') if field in aliases else None
        ) if dt == 'Payment Entry Deduction' else original_meta(dt)
    runtime.db.db_type = 'mariadb'
    def get_doc(dt, name, **options):
        if dt == 'Dunning' and name == target.name:
            rows = c.runtime.db.sql('SELECT * FROM `tabDunning` WHERE name=%s'+
                (' FOR UPDATE' if options.get('for_update') else ''), [name], as_dict=True)
            assert len(rows) == 1
            target.update({key: float(value) if isinstance(value, D) else value for key, value in rows[0].items()})
            return target
        return original_doc(dt, name, **options)
    runtime.get_doc = get_doc
    monkeypatch.setattr(service, 'frappe', runtime)
    monkeypatch.setattr(service, '_', str)
    monkeypatch.setattr(service, 'supports_advance_deduction_schema', lambda: True)
    return c, target, runtime


def fee_payment(c, target, runtime, *, amount, name='FEE-PAYMENT', status=1, owner=None, alias=None):
    aliases = fees.fields(runtime)
    value = owner or target.name
    field = alias or aliases[0]
    assert field in fees.ALIASES
    with c.connection.cursor() as cursor:
        cursor.execute('INSERT INTO `tabPayment Entry` (name,docstatus,company,party_type,party,payment_type,posting_date) VALUES (%s,%s,%s,%s,%s,%s,%s)',
            [name, status, target.company, 'Customer', target.customer, 'Receive' if amount < 0 else 'Pay', target.posting_date])
        cursor.execute('INSERT INTO `tabPayment Entry Deduction` (name,parent,account,amount,'+field+') VALUES (%s,%s,%s,%s,%s)',
            [name+'-DEDUCTION', name, target.income_account, amount, value])
        cursor.execute('INSERT INTO `tabPayment Entry Reference` VALUES (%s,%s,%s)', [name, 'Sales Invoice', 'ADVANCE'])


@pytest.mark.parametrize('major', [15, 16])
@pytest.mark.parametrize('currency', ['SAR', 'USD'])
def test_current_fee_budget_uses_exact_saved_company_valuation_and_installed_alias(
        monkeypatch, upstream16, ledger_connection, owned_fee_sources, major, currency):
    c, target, runtime = fee_context(monkeypatch, upstream16, ledger_connection, major, currency=currency)
    with display_queries(c, monkeypatch): observed = fees.read(runtime, target)
    assert observed.total_base == D(str(target.base_dunning_amount))
    assert observed.remaining_document == D(10) and observed.paid_base == 0
    assert observed.primary_field == ('dunning' if major == 16 else 'custom_zatca_dunning')


@pytest.mark.parametrize('major', [15, 16])
@pytest.mark.parametrize('status,paid', [(0, 0), (1, 4), (2, 0)])
def test_only_submitted_attributed_company_deductions_consume_the_fee_budget(
        monkeypatch, upstream16, ledger_connection, owned_fee_sources, major, status, paid):
    c, target, runtime = fee_context(monkeypatch, upstream16, ledger_connection, major)
    fee_payment(c, target, runtime, amount=-4, status=status)
    with display_queries(c, monkeypatch): observed = fees.read(runtime, target)
    assert observed.paid_base == paid and observed.remaining_base == 10-paid


@pytest.mark.parametrize('major', [15, 16])
@pytest.mark.parametrize('fault', ['alias-conflict', 'unlinked', 'company', 'customer', 'account', 'overspent'])
def test_fee_reader_does_not_infer_ownership_or_accept_a_foreign_or_excess_budget(
        monkeypatch, upstream16, ledger_connection, owned_fee_sources, major, fault):
    c, target, runtime = fee_context(monkeypatch, upstream16, ledger_connection, major, hybrid=True)
    fee_payment(c, target, runtime, amount=-11 if fault == 'overspent' else -4)
    with ledger_connection.cursor() as cursor:
        if fault == 'alias-conflict': cursor.execute("UPDATE `tabPayment Entry Deduction` SET custom_zatca_dunning='OTHER'")
        elif fault == 'unlinked': cursor.execute('UPDATE `tabPayment Entry Deduction` SET dunning=NULL,custom_zatca_dunning=NULL')
        elif fault == 'company': cursor.execute("UPDATE `tabPayment Entry` SET company='OTHER'")
        elif fault == 'customer': cursor.execute("UPDATE `tabPayment Entry` SET party='OTHER'")
        elif fault == 'account': cursor.execute("UPDATE `tabPayment Entry Deduction` SET account='OTHER'")
    with display_queries(c, monkeypatch), pytest.raises(AdvanceLedgerBudgetError): fees.read(runtime, target)


@pytest.mark.parametrize('primary', fees.ALIASES)
def test_upgrade_reads_either_alias_once_and_rejects_budget_reuse(
        monkeypatch, upstream16, ledger_connection, owned_fee_sources, primary):
    c, target, runtime = fee_context(monkeypatch, upstream16, ledger_connection, 16, hybrid=True)
    fee_payment(c, target, runtime, amount=-4, alias=primary)
    with ledger_connection.cursor() as cursor:
        cursor.execute('UPDATE `tabPayment Entry Deduction` SET dunning=%s,custom_zatca_dunning=%s', [target.name, target.name])
    with display_queries(c, monkeypatch): observed = fees.read(runtime, target)
    assert observed.paid_base == 4 and observed.remaining_base == 6 and observed.primary_field == 'dunning'


@pytest.mark.parametrize('major', [15, 16])
@pytest.mark.parametrize('currency', ['SAR', 'USD'])
@pytest.mark.parametrize('has_fee', [False, True])
@pytest.mark.parametrize('remaining', [10, 115])
def test_full_native_constructor_uses_current_principal_and_company_fee_without_mutating_the_dunning(
        monkeypatch, upstream16, ledger_connection, owned_fee_sources, major, currency, has_fee, remaining):
    from .dunning_payment_native_fixture import constructor
    c, target, runtime = fee_context(monkeypatch, upstream16, ledger_connection, major, currency=currency, has_fee=has_fee)
    before = deepcopy([stored(c, table) for table in ('Dunning', 'Overdue Payment')])
    with display_queries(c, monkeypatch):
        if remaining == 10: partial(c, ledger_connection)
        native, created, scope = constructor(monkeypatch, c, target, runtime, major)
        baseline = native('Dunning', target.name, reference_date='2026-10-10')
        result = service.get_payment_entry('Dunning', target.name, reference_date='2026-10-10')
    assert len(created) == 2 and result is created[-1] and baseline is created[0]
    assert result.paid_amount == remaining+(10 if has_fee else 0)
    assert sum(D(str(row.allocated_amount)) for row in result.references) == remaining
    assert (result.paid_from, result.paid_from_account_currency) == ('AR', currency)
    if major == 15: assert baseline.paid_amount == (125 if has_fee else 115)
    if has_fee:
        row, = result.deductions
        assert D(str(row.amount)) == -D(str(target.base_dunning_amount))
        assert fees.reference(row) == target.name
    else: assert result.deductions == []
    assert [stored(c, table) for table in ('Dunning', 'Overdue Payment')] == before
    # Native fractional unallocated/FX cents stay observations. They are not
    # normalized to zero or claimed as full posted-cash/foreign-AR closure.
    assert result.difference_amount == 0
    if major == 16:
        for field in ('paid_amount', 'received_amount', 'base_paid_amount', 'base_received_amount',
                'total_allocated_amount', 'base_total_allocated_amount', 'unallocated_amount',
                'source_exchange_rate', 'target_exchange_rate', 'difference_amount'):
            assert result.get(field) == baseline.get(field)
    if currency == 'USD' and has_fee and remaining == 10:
        # A pre-existing native conversion residue remains:62.47 received,
        # 31.23 principal and31.23 fee. A zero difference does not prove that
        # the0.01 unallocated-base tail has a complete financial disposition.
        base_tail = D(str(result.base_paid_amount))+sum(D(str(row.amount)) for row in result.deductions)-D(str(result.base_total_allocated_amount))
        assert base_tail == D('.01') and result.unallocated_amount > 0
    if currency == 'USD' and has_fee and remaining == 115:
        assert result.unallocated_amount == 0
        if major == 15:
            assert baseline.unallocated_amount > 0 and baseline.deductions[0].amount == -10


def candidate(target, runtime, amount=-6, *, name='CURRENT', kind='Receive'):
    return frappe._dict(name=name, company=target.company, party_type='Customer', party=target.customer,
        payment_type=kind, deductions=[frappe._dict(account=target.income_account, amount=amount,
            **{fees.fields(runtime)[0]: target.name})])


@pytest.mark.parametrize('major', [15, 16])
@pytest.mark.parametrize('field,value', [('company', 'OTHER'), ('party', 'OTHER'),
    ('party_type', 'Supplier'), ('payment_type', 'Pay'), ('paid_from', 'DUNNING-INCOME'),
    ('paid_from_account_currency', 'USD'), ('paid_amount', 21)])
def test_native_service_cannot_retarget_the_proved_customer_claim(
        monkeypatch, upstream16, ledger_connection, owned_fee_sources, major, field, value):
    from .dunning_payment_native_fixture import constructor
    c, target, runtime = fee_context(monkeypatch, upstream16, ledger_connection, major)
    before = deepcopy([stored(c, table) for table in ('Dunning', 'Overdue Payment')])
    with display_queries(c, monkeypatch):
        partial(c, ledger_connection)
        native, created, scope = constructor(monkeypatch, c, target, runtime, major)
        # This declared custom-service seam runs after reference construction.
        # It is deliberately allowed to return without native validation; the
        # application must still refuse altered ownership or Customer money.
        scope['update_accounting_dimensions'] = lambda payment, doc: payment.update({field: value})
        with pytest.raises(DeclaredVatError):
            service.get_payment_entry('Dunning', target.name, reference_date='2026-10-10')
    runtime.log_error.assert_called_once()
    assert [stored(c, table) for table in ('Dunning', 'Overdue Payment')] == before


@pytest.mark.parametrize('major', [15, 16])
@pytest.mark.parametrize('amount,kind,valid', [(-6, 'Receive', True), (-7, 'Receive', False),
    (4, 'Pay', True), (5, 'Pay', False), (1, 'Receive', False), (-1, 'Pay', False)])
def test_before_submit_budget_caps_collection_and_refund_in_company_units(
        monkeypatch, upstream16, ledger_connection, owned_fee_sources, major, amount, kind, valid):
    c, target, runtime = fee_context(monkeypatch, upstream16, ledger_connection, major)
    fee_payment(c, target, runtime, amount=-4)
    payment = candidate(target, runtime, amount, kind=kind)
    with display_queries(c, monkeypatch):
        if valid: service.validate_fees(payment, lock=True)
        else:
            with pytest.raises(DeclaredVatError): service.validate_fees(payment, lock=True)
            runtime.log_error.assert_called_once()
    assert c.runtime.db.sql('SELECT count(*) FROM `tabPayment Entry`', ())[0][0] == 1


@pytest.mark.parametrize('major', [15, 16])
def test_existing_current_payment_is_not_counted_twice_during_its_native_lifecycle(
        monkeypatch, upstream16, ledger_connection, owned_fee_sources, major):
    c, target, runtime = fee_context(monkeypatch, upstream16, ledger_connection, major)
    fee_payment(c, target, runtime, amount=-4)
    fee_payment(c, target, runtime, amount=-6, name='CURRENT')
    with display_queries(c, monkeypatch): service.validate_fees(candidate(target, runtime), lock=True)


@pytest.mark.parametrize('denial', ['Dunning', 'Customer'])
def test_source_access_denial_precedes_fee_balance_queries(
        monkeypatch, upstream16, ledger_connection, owned_fee_sources, denial):
    c, target, runtime = fee_context(monkeypatch, upstream16, ledger_connection, 16)
    def permission(dt, *args, **options):
        if dt == denial: raise PermissionError('OWNED SOURCE DENIAL')
        return True
    runtime.has_permission = permission
    start = len(c.sql_trace)
    with display_queries(c, monkeypatch), pytest.raises(PermissionError):
        service.validate_fees(candidate(target, runtime), lock=True)
    assert not any('tabPayment Entry' in sql for sql, *rest in c.sql_trace[start:])


def test_zero_fee_never_consumes_rate_or_fee_alias_metadata(
        monkeypatch, upstream16, ledger_connection, owned_fee_sources):
    c, target, runtime = fee_context(monkeypatch, upstream16, ledger_connection, 15, has_fee=False)
    target.conversion_rate = None
    runtime.get_meta = Mock(side_effect=AssertionError('unused fee metadata'))
    with display_queries(c, monkeypatch): observed = fees.read(runtime, target)
    assert observed.remaining_base == observed.remaining_document == 0 and observed.primary_field is None
    runtime.get_meta.assert_not_called()


@pytest.mark.parametrize('isolation', ['REPEATABLE READ', 'READ COMMITTED'])
def test_source_lock_serializes_fee_collection_then_current_read_rejects_the_stale_second_candidate(
        monkeypatch, upstream16, ledger_connection, owned_fee_sources, connections, isolation):
    c, target, runtime = fee_context(monkeypatch, upstream16, ledger_connection, 16)
    first, second = ledger_connection, connections(isolation)
    first.commit()  # Owned fixture setup only, before assertions.
    active = [first]
    def sql(statement, values, *, as_dict=False):
        c.sql_trace.append((statement, values))
        with active[0].cursor() as cursor:
            cursor.execute(statement, values)
            records = cursor.fetchall()
            return [frappe._dict(zip([field[0] for field in cursor.description], row)) for row in records] if as_dict else records
    runtime.db.sql = c.runtime.db.sql = sql
    with display_queries(c, monkeypatch):
        service.validate_fees(candidate(target, runtime), lock=True)
        active[0] = second
        with pytest.raises(pymysql.OperationalError) as caught: service.validate_fees(candidate(target, runtime), lock=True)
        assert caught.value.args[0] == 1205
        second.rollback()
        active[0] = first
        fee_payment(c, target, runtime, amount=-6, name='FIRST')
        first.commit()
        active[0] = second
        with pytest.raises(DeclaredVatError): service.validate_fees(candidate(target, runtime), lock=True)
    second.rollback()


@pytest.mark.parametrize('isolation', ['REPEATABLE READ', 'READ COMMITTED'])
def test_locked_fee_read_sees_a_payment_committed_after_an_older_snapshot(
        monkeypatch, upstream16, ledger_connection, owned_fee_sources, connections, isolation):
    c, target, runtime = fee_context(monkeypatch, upstream16, ledger_connection, 16)
    first, second = ledger_connection, connections(isolation)
    first.commit()
    with first.cursor() as cursor:
        cursor.execute('SET SESSION TRANSACTION ISOLATION LEVEL '+isolation)
        cursor.execute('SELECT count(*) FROM `tabPayment Entry Deduction`')
        assert cursor.fetchone()[0] == 0
    # The fixture writer intentionally uses another registered owned connection.
    c.connection = second
    fee_payment(c, target, runtime, amount=-6)
    second.commit()
    c.connection = first
    with display_queries(c, monkeypatch), pytest.raises(DeclaredVatError):
        service.validate_fees(candidate(target, runtime), lock=True)


def amendment(c, target, runtime):
    fee_payment(c, target, runtime, amount=-6, name='CANCELLED', status=2)
    with c.connection.cursor() as cursor:
        cursor.execute("UPDATE `tabPayment Entry Deduction` SET idx=1 WHERE parent='CANCELLED'")
    original_doc = runtime.get_doc
    def get_doc(dt, name, **options):
        if (dt, name) != ('Payment Entry', 'CANCELLED'): return original_doc(dt, name, **options)
        row, = c.runtime.db.sql('SELECT * FROM `tabPayment Entry` WHERE name=%s', [name], as_dict=True)
        rows = c.runtime.db.sql('SELECT * FROM `tabPayment Entry Deduction` WHERE parent=%s ORDER BY name', [name], as_dict=True)
        return frappe._dict(row, doctype='Payment Entry', deductions=rows)
    runtime.get_doc = get_doc
    payment = candidate(target, runtime, name='AMENDED')
    payment.amended_from, payment.deductions[0].idx = 'CANCELLED', 1
    for name in fees.ALIASES: payment.deductions[0].pop(name, None)
    return payment


@pytest.mark.parametrize('major', [15, 16])
def test_native_no_copy_amendment_restores_only_fee_ownership_then_rechecks_current_capacity(
        monkeypatch, upstream16, ledger_connection, owned_fee_sources, major):
    c, target, runtime = fee_context(monkeypatch, upstream16, ledger_connection, major)
    payment = amendment(c, target, runtime)
    payment.deductions[0].amount = -7  # Native amendment can edit the new amount.
    with display_queries(c, monkeypatch):
        service.restore_fee_links(payment)
        service.validate_fees(payment, lock=True)
    assert fees.reference(payment.deductions[0]) == target.name
    assert payment.deductions[0].amount == -7
    assert c.runtime.db.sql('SELECT amount FROM `tabPayment Entry Deduction` WHERE parent=%s', ['CANCELLED'])[0][0] == -6


@pytest.mark.parametrize('fault', ['party', 'status', 'account', 'moved-row', 'owner'])
def test_amendment_cannot_rebind_changed_or_ambiguous_fee_source_identity(
        monkeypatch, upstream16, ledger_connection, owned_fee_sources, fault):
    c, target, runtime = fee_context(monkeypatch, upstream16, ledger_connection, 16)
    payment = amendment(c, target, runtime)
    if fault == 'party': payment.party = 'OTHER'
    elif fault == 'status':
        with ledger_connection.cursor() as cursor: cursor.execute("UPDATE `tabPayment Entry` SET docstatus=1 WHERE name='CANCELLED'")
    elif fault == 'account': payment.deductions[0].account = 'OTHER'
    elif fault == 'moved-row': payment.deductions[0].idx = 2
    else: payment.deductions[0].dunning = 'OTHER'
    before = deepcopy(payment)
    with display_queries(c, monkeypatch), pytest.raises(DeclaredVatError): service.restore_fee_links(payment)
    assert payment == before


def test_amendment_without_dunning_fees_does_not_add_fee_scope_restrictions(
        monkeypatch, upstream16, ledger_connection, owned_fee_sources):
    c, target, runtime = fee_context(monkeypatch, upstream16, ledger_connection, 16)
    payment = amendment(c, target, runtime)
    payment.party = 'NEW-CUSTOMER'
    with ledger_connection.cursor() as cursor:
        cursor.execute("UPDATE `tabPayment Entry Deduction` SET dunning=NULL,custom_zatca_dunning=NULL WHERE parent='CANCELLED'")
    before = deepcopy(payment)
    with display_queries(c, monkeypatch): service.restore_fee_links(payment)
    assert payment == before


@pytest.mark.parametrize('major', [15, 16])
def test_current_claim_uses_its_actual_invoice_ar_account_after_customer_default_changes(
        monkeypatch, upstream16, ledger_connection, owned_fee_sources, major):
    from .dunning_payment_native_fixture import constructor
    c, target, runtime = fee_context(monkeypatch, upstream16, ledger_connection, major, has_fee=False)
    with display_queries(c, monkeypatch):
        partial(c, ledger_connection)
        native, created, scope = constructor(monkeypatch, c, target, runtime, major)
        c.currencies['NEW-DEFAULT-AR'] = 'SAR'
        with ledger_connection.cursor() as cursor:
            cursor.execute('INSERT INTO `tabAccount` (name,company,account_type,account_currency) VALUES (%s,%s,%s,%s)',
                ['NEW-DEFAULT-AR', target.company, 'Receivable', 'SAR'])
        scope['get_party_account'] = lambda *args: 'NEW-DEFAULT-AR'
        baseline = native('Dunning', target.name, reference_date='2026-10-10')
        result = service.get_payment_entry('Dunning', target.name, reference_date='2026-10-10')
    assert baseline.paid_from == 'NEW-DEFAULT-AR' and result.paid_from == 'AR'
    assert result.paid_amount == 10


@pytest.mark.parametrize('currency', ['SAR', 'USD'])
@pytest.mark.parametrize('major', [15, 16])
def test_unresolved_unpaid_fee_can_be_collected_without_creating_a_second_principal_allocation(
        monkeypatch, upstream16, ledger_connection, owned_fee_sources, currency, major):
    from .dunning_payment_native_fixture import constructor
    c, target, runtime = fee_context(monkeypatch, upstream16, ledger_connection, major, currency=currency)
    with display_queries(c, monkeypatch):
        partial(c, ledger_connection, remaining=0)
        constructor(monkeypatch, c, target, runtime, major)
        result = service.get_payment_entry('Dunning', target.name, reference_date='2026-10-10')
    assert result.references == [] and result.paid_amount == 10 and result.total_allocated_amount == 0
    row, = result.deductions
    assert D(str(row.amount)) == -D(str(target.base_dunning_amount))
    assert result.difference_amount == result.unallocated_amount == 0


@pytest.mark.parametrize('major', [15, 16])
@pytest.mark.parametrize('currency', ['SAR', 'USD'])
def test_multiple_current_terms_keep_one_fee_before_native_bank_allocation_math(
        monkeypatch, upstream16, ledger_connection, owned_fee_sources, major, currency):
    from .dunning_payment_native_fixture import constructor
    c, target, runtime = fee_context(monkeypatch, upstream16, ledger_connection, major,
        currency=currency, terms=2)
    original = deepcopy([stored(c, table) for table in ('Dunning', 'Overdue Payment')])
    with display_queries(c, monkeypatch):
        partial(c, ledger_connection)
        # Explicit saved schedule-maintenance seam, independently constrained
        # to the actual10 remaining from native GL/PLE/outstanding above.
        with ledger_connection.cursor() as cursor:
            cursor.execute("UPDATE `tabPayment Schedule` SET outstanding=5 WHERE parent='ADVANCE'")
        native, created, scope = constructor(monkeypatch, c, target, runtime, major)
        baseline = native('Dunning', target.name, reference_date='2026-10-10')
        result = service.get_payment_entry('Dunning', target.name, reference_date='2026-10-10')
    # Both original native constructors already place the fee outside the
    # overdue-row loop. Do not introduce a duplicate fee builder/normalizer.
    assert len(baseline.deductions) == 1
    if major == 15: assert baseline.deductions[0].amount == -10
    assert len(result.references) == 2 and [row.allocated_amount for row in result.references] == [5, 5]
    assert result.paid_amount == 20 and result.difference_amount == 0
    row, = result.deductions
    assert D(str(row.amount)) == -D(str(target.base_dunning_amount)) and fees.reference(row) == target.name
    assert [stored(c, table) for table in ('Dunning', 'Overdue Payment')] == original


def test_orphan_null_reference_cannot_hide_an_unlinked_fee_only_history(
        monkeypatch, upstream16, ledger_connection, owned_fee_sources):
    c, target, runtime = fee_context(monkeypatch, upstream16, ledger_connection, 16)
    fee_payment(c, target, runtime, amount=-4)
    with ledger_connection.cursor() as cursor:
        cursor.execute('UPDATE `tabPayment Entry Deduction` SET dunning=NULL,custom_zatca_dunning=NULL')
        cursor.execute('DELETE FROM `tabPayment Entry Reference`')
        cursor.execute('INSERT INTO `tabPayment Entry Reference` VALUES (NULL,%s,%s)', ['Sales Invoice', 'OTHER'])
    with display_queries(c, monkeypatch), pytest.raises(AdvanceLedgerBudgetError): fees.read(runtime, target)


def test_one_arabic_review_is_displayed_while_canonical_fee_diagnostic_stays_english(
        monkeypatch, upstream16, ledger_connection, owned_fee_sources):
    import csv
    import re
    from pathlib import Path
    c, target, runtime = fee_context(monkeypatch, upstream16, ledger_connection, 16)
    catalog = dict(csv.reader((Path(__file__).resolve().parents[2]/'translations/ar.csv').open()))
    displayed = []
    original_throw = runtime.throw
    def throwing(message, **options):
        displayed.append(message)
        return original_throw(message, **options)
    runtime.throw = throwing
    monkeypatch.setattr(service, '_', lambda value: catalog.get(value, value))
    with display_queries(c, monkeypatch), pytest.raises(DeclaredVatError) as caught:
        service.validate_fees(candidate(target, runtime, -11), lock=True)
    assert displayed == [catalog[service.REVIEW]] and displayed[0] != service.REVIEW
    runtime.log_error.assert_called_once()
    diagnostic = runtime.log_error.call_args.kwargs['message']
    assert service.REVIEW in diagnostic and re.search('[\u0600-\u06ff]', diagnostic) is None
    assert caught.value.canonical.endswith('receivable_dunning_fee_budget')


@pytest.mark.parametrize('major', [15, 16])
def test_native_sar_cash_and_fee_gl_close_the_selected_principal_with_source_invoice_rows_unchanged(
        monkeypatch, upstream16, ledger_connection, owned_fee_sources, major):
    from erpnext.accounts.doctype.dunning import dunning
    from .dunning_payment_native_fixture import constructor
    from .payment_entry_native_fixture import native_payment, qualified_payment, native_payment_rows
    c, target, runtime = fee_context(monkeypatch, upstream16, ledger_connection, major)
    with display_queries(c, monkeypatch):
        partial(c, ledger_connection)
        constructor(monkeypatch, c, target, runtime, major)
        result = service.get_payment_entry('Dunning', target.name, reference_date='2026-10-10')
        service.validate_fees(result, lock=True)
        # Keep the qualified native GL metadata/amount methods. Constructor
        # fields replace their input values; no payment amount is recalculated.
        payment = native_payment(c, allocated=0, amount=0)
        for field, value in result.items():
            if not callable(value): setattr(payment, field, deepcopy(value))
        payment.name, payment.docstatus = 'DUNNING-SETTLEMENT', 1
        payment = qualified_payment(c, payment)
        rows = native_payment_rows(c, payment)
        original = [row for row in stored(c, 'GL Entry') if row.voucher_no in ('ADVANCE', 'FINAL')]
        fee_payment(c, target, runtime, amount=-10, name=payment.name)
        store_gl(ledger_connection, payment, rows)
        monkeypatch.setattr(dunning, 'update_linked_dunnings', c.dunning_status_scope['update_linked_dunnings'])
        c.ple_create(rows)
        after = fees.read(runtime, target)
    amounts = {row.account: D(str(row.debit))-D(str(row.credit)) for row in rows}
    assert amounts == {'AR': D(-10), 'BANK': D(20), 'DUNNING-INCOME': D(-10)}
    assert c.runtime.db.sql("SELECT outstanding_amount FROM `tabSales Invoice` WHERE name='ADVANCE'", ())[0][0] == 0
    assert after.paid_base == 10 and after.remaining_base == 0 and target.status == 'Resolved'
    assert [row for row in stored(c, 'GL Entry') if row.voucher_no in ('ADVANCE', 'FINAL')] == original


@pytest.mark.parametrize('major', [15, 16])
def test_resolution_after_draft_creation_prevents_collecting_a_waived_fee_but_allows_refunding_paid_fees(
        monkeypatch, upstream16, ledger_connection, owned_fee_sources, major):
    c, target, runtime = fee_context(monkeypatch, upstream16, ledger_connection, major)
    payment = candidate(target, runtime)
    with ledger_connection.cursor() as cursor:
        cursor.execute('UPDATE `tabDunning` SET status=%s WHERE name=%s', ['Resolved', target.name])
    with display_queries(c, monkeypatch), pytest.raises(DeclaredVatError) as caught:
        service.validate_fees(payment, lock=True)
    assert caught.value.canonical.endswith('receivable_dunning_payment_resolved')
    fee_payment(c, target, runtime, amount=-6)
    with display_queries(c, monkeypatch):
        service.validate_fees(candidate(target, runtime, 6, kind='Pay'), lock=True)


def test_missing_copied_links_cannot_be_reassigned_by_row_order_between_two_dunning_owners(
        monkeypatch, upstream16, ledger_connection, owned_fee_sources):
    c, target, runtime = fee_context(monkeypatch, upstream16, ledger_connection, 16)
    payment = amendment(c, target, runtime)
    with ledger_connection.cursor() as cursor:
        cursor.execute('INSERT INTO `tabPayment Entry Deduction` (name,parent,account,amount,dunning,idx) VALUES (%s,%s,%s,%s,%s,%s)',
            ['SECOND-FEE', 'CANCELLED', target.income_account, -3, 'OTHER-DUNNING', 2])
    before = deepcopy(payment)
    with display_queries(c, monkeypatch), pytest.raises(DeclaredVatError): service.restore_fee_links(payment)
    assert payment == before


@pytest.mark.parametrize('major', [15, 16])
def test_late_native_dunning_failure_rolls_back_new_fee_ownership_with_receipt_and_source_headers(
        monkeypatch, upstream16, ledger_connection, owned_fee_sources, major):
    from erpnext.accounts.doctype.dunning import dunning
    from .dunning_payment_native_fixture import constructor
    from .payment_entry_native_fixture import native_payment, qualified_payment, native_payment_rows
    c, target, runtime = fee_context(monkeypatch, upstream16, ledger_connection, major)
    with display_queries(c, monkeypatch):
        partial(c, ledger_connection)
        constructor(monkeypatch, c, target, runtime, major)
        result = service.get_payment_entry('Dunning', target.name, reference_date='2026-10-10')
        service.validate_fees(result, lock=True)
        payment = native_payment(c, allocated=0, amount=0)
        for field, value in result.items():
            if not callable(value): setattr(payment, field, deepcopy(value))
        payment.name, payment.docstatus = 'FAILED-FEE-SETTLEMENT', 1
        payment = qualified_payment(c, payment)
        rows = native_payment_rows(c, payment)
    tables = ('Dunning', 'Overdue Payment', 'GL Entry', 'Payment Ledger Entry', 'Sales Invoice',
        'Payment Entry', 'Payment Entry Deduction', 'Payment Entry Reference')
    def snapshots():
        return [c.runtime.db.sql('SELECT * FROM `tab'+table+'` ORDER BY '+
            ('parent,reference_name' if table == 'Payment Entry Reference' else 'name'), (), as_dict=True) for table in tables]
    before = snapshots()
    callback = c.dunning_status_scope['update_linked_dunnings']
    def fail(doc, previous):
        callback(doc, previous)
        raise RuntimeError('OWNED LATE DUNNING FAILURE')
    monkeypatch.setattr(dunning, 'update_linked_dunnings', fail)
    with ledger_connection.cursor() as cursor: cursor.execute('SAVEPOINT before_fee_settlement')
    with display_queries(c, monkeypatch), pytest.raises(RuntimeError, match='OWNED LATE DUNNING'):
        fee_payment(c, target, runtime, amount=-10, name=payment.name)
        store_gl(ledger_connection, payment, rows)
        c.ple_create(rows)
    with ledger_connection.cursor() as cursor: cursor.execute('ROLLBACK TO SAVEPOINT before_fee_settlement')
    assert snapshots() == before


@pytest.mark.parametrize('major', [15, 16])
def test_native_foreign_dunning_tail_is_an_unallocated_party_leg_not_an_extra_fee(
        monkeypatch, upstream16, ledger_connection, owned_fee_sources, major):
    from .dunning_payment_native_fixture import constructor
    from .payment_entry_native_fixture import native_payment, qualified_payment, native_payment_rows
    c, target, runtime = fee_context(monkeypatch, upstream16, ledger_connection, major, currency='USD')
    with display_queries(c, monkeypatch):
        partial(c, ledger_connection)
        constructor(monkeypatch, c, target, runtime, major)
        result = service.get_payment_entry('Dunning', target.name, reference_date='2026-10-10')
        payment = native_payment(c, allocated=0, amount=0)
        for field, value in result.items():
            if not callable(value): setattr(payment, field, deepcopy(value))
        payment.name, payment.docstatus = 'FOREIGN-FEE-TAIL', 1
        payment = qualified_payment(c, payment)
        rows = native_payment_rows(c, payment)
    original_reference, = [row for row in rows if row.account == 'AR' and row.against_voucher == 'ADVANCE']
    tail, = [row for row in rows if row.account == 'AR' and not row.against_voucher]
    assert D(str(original_reference.credit)) == D('31.23') and original_reference.credit_in_account_currency == 10
    assert D(str(tail.credit)) == D('.01')
    assert D(0) < D(str(tail.credit_in_account_currency)) < D('.01')
    assert D(str(result.base_received_amount)) == D('62.47')
    assert result.paid_amount == 20 and result.difference_amount == 0
    assert sum(D(str(row.credit)) for row in rows if row.account == target.income_account) == D('31.23')
    assert sum(D(str(row.debit))-D(str(row.credit)) for row in rows) == 0
    # This is the actual native pre-insertion map. Zero difference and balanced
    # base legs cannot prove representable persisted account quantities. No
    # installed GL validation/precision or cash settlement is inferred here.
    before = [stored(c, table) for table in ('GL Entry', 'Payment Ledger Entry', 'Dunning')]
    unchanged = deepcopy({key: value for key, value in result.items() if not callable(value)})
    with display_queries(c, monkeypatch), pytest.raises(DeclaredVatError) as caught:
        service.validate_fees(result, lock=True)
    assert caught.value.canonical.endswith('receivable_dunning_payment_unallocated_precision')
    runtime.log_error.assert_called_once()
    assert [stored(c, table) for table in ('GL Entry', 'Payment Ledger Entry', 'Dunning')] == before
    assert {key: value for key, value in result.items() if not callable(value)} == unchanged


@pytest.mark.parametrize('major', [15, 16])
@pytest.mark.parametrize('unallocated,valid', [('0.01', True), ('1', True), ('0.003', False)])
def test_fee_guard_preserves_representable_overpayment_without_rounding_foreign_fractions(
        monkeypatch, upstream16, ledger_connection, owned_fee_sources, major, unallocated, valid):
    c, target, runtime = fee_context(monkeypatch, upstream16, ledger_connection, major)
    payment = candidate(target, runtime)
    payment.unallocated_amount = unallocated
    original = deepcopy(payment)
    with display_queries(c, monkeypatch):
        if valid: service.validate_fees(payment, lock=True)
        else:
            with pytest.raises(DeclaredVatError) as caught: service.validate_fees(payment, lock=True)
            assert caught.value.canonical.endswith('receivable_dunning_payment_unallocated_precision')
    assert payment == original


@pytest.mark.parametrize('major', [15, 16])
@pytest.mark.parametrize('requests,terms,expected', [
    ([3, 4], 1, [('PR-1', 3), ('PR-2', 4), (None, 3)]),
    ([10], 1, [('PR-1', 10)]),
    ([20], 1, [('PR-1', 10)]),
    ([3, 20], 1, [('PR-1', 3), ('PR-2', 7)]),
    ([5, 3], 2, [('PR-1', 5), ('PR-2', 3), (None, 2)]),
    ([], 1, [(None, 10)]),
])
def test_actual_native_payment_request_discovery_and_split_preserve_current_claim_and_one_fee(
        monkeypatch, upstream16, ledger_connection, owned_fee_sources, major, requests, terms, expected):
    from .dunning_payment_native_fixture import constructor
    c, target, runtime = fee_context(monkeypatch, upstream16, ledger_connection, major, terms=terms)
    records = [(f'PR-{index}', 'Sales Invoice', 'ADVANCE', amount, 'Requested', 1,
        f'2026-10-0{index}', f'2026-10-0{index} 09:00:00') for index, amount in enumerate(requests, 1)]
    # Earlier irrelevant/draft/paid/empty/negative requests must not consume
    # a current claim or make a smaller valid request disappear.
    records.extend((name, dt, invoice, amount, status, state, '2026-09-01', '2026-09-01 09:00:00')
        for name, dt, invoice, amount, status, state in (
            ('UNRELATED', 'Sales Invoice', 'FINAL', 100, 'Requested', 1),
            ('WRONG-TYPE', 'Sales Order', 'ADVANCE', 100, 'Requested', 1),
            ('DRAFT', 'Sales Invoice', 'ADVANCE', 100, 'Requested', 0),
            ('PAID', 'Sales Invoice', 'ADVANCE', 100, 'Paid', 1),
            ('EMPTY', 'Sales Invoice', 'ADVANCE', 0, 'Requested', 1),
            ('NEGATIVE', 'Sales Invoice', 'ADVANCE', -1, 'Requested', 1)))
    with ledger_connection.cursor() as cursor:
        # Reverse insertion proves the native date/creation ordering rather
        # than relying on fixture insertion order for ownership of a split.
        cursor.executemany('INSERT INTO `tabPayment Request` VALUES (%s,%s,%s,%s,%s,%s,%s,%s)', records[::-1])
    before = c.runtime.db.sql('SELECT * FROM `tabPayment Request` ORDER BY name', (), as_dict=True)
    with display_queries(c, monkeypatch):
        partial(c, ledger_connection)
        if terms == 2:
            with ledger_connection.cursor() as cursor:
                cursor.execute("UPDATE `tabPayment Schedule` SET outstanding=5 WHERE parent='ADVANCE'")
        constructor(monkeypatch, c, target, runtime, major)
        control = service.get_payment_entry('Dunning', target.name, reference_date='2026-10-10',
            created_from_payment_request=True)
        start = len(c.sql_trace)
        result = service.get_payment_entry('Dunning', target.name, reference_date='2026-10-10')
    assert sum('`tabPayment Request`' in sql for sql, unused in c.sql_trace[start:]) == 1
    assert [(row.payment_request, row.allocated_amount) for row in result.references] == expected
    assert all(row.reference_doctype == 'Sales Invoice' and row.reference_name == 'ADVANCE' for row in result.references)
    assert sum(D(str(row.allocated_amount)) for row in result.references) == 10
    assert len(result.deductions) == 1 and fees.reference(result.deductions[0]) == target.name
    for field in ('paid_amount', 'received_amount', 'base_paid_amount', 'base_received_amount',
            'total_allocated_amount', 'base_total_allocated_amount', 'unallocated_amount',
            'source_exchange_rate', 'target_exchange_rate', 'difference_amount'):
        assert result.get(field) == control.get(field)
    assert c.runtime.db.sql('SELECT * FROM `tabPayment Request` ORDER BY name', (), as_dict=True) == before


@pytest.mark.parametrize('major', [15, 16])
@pytest.mark.parametrize('split,base,valid', [((57.5, 57.5), '359.20', True), ((1, 114), '359.19', False)])
def test_native_recalculation_after_foreign_request_split_exposes_or_preserves_the_base_cent(
        monkeypatch, upstream16, ledger_connection, owned_fee_sources, major, split, base, valid):
    from .dunning_payment_native_fixture import constructor
    c, target, runtime = fee_context(monkeypatch, upstream16, ledger_connection, major, currency='USD')
    with ledger_connection.cursor() as cursor:
        for index, amount in enumerate(split, 1):
            cursor.execute('INSERT INTO `tabPayment Request` VALUES (%s,%s,%s,%s,%s,%s,%s,%s)',
                [f'PR-{index}', 'Sales Invoice', 'ADVANCE', amount, 'Requested', 1,
                    f'2026-10-0{index}', f'2026-10-0{index} 09:00:00'])
    source = [stored(c, table) for table in ('GL Entry', 'Payment Ledger Entry', 'Dunning')]
    with display_queries(c, monkeypatch):
        constructor(monkeypatch, c, target, runtime, major)
        result = service.get_payment_entry('Dunning', target.name, reference_date='2026-10-10')
        assert [row.allocated_amount for row in result.references] == list(split)
        assert result.paid_amount == 125 and D(str(result.base_total_allocated_amount)) == D('359.20')
        assert result.difference_amount == result.unallocated_amount == 0
        # Native construction splits after its first amount calculation. Run
        # the original complete amount method again, as native validation does;
        # do not inject a desired base amount or a compensating journal leg.
        result.set_amounts()
        assert D(str(result.base_total_allocated_amount)) == D(base)
        assert result.paid_amount == 125 and result.difference_amount == 0
        assert D(str(result.deductions[0].amount)) == D('-31.23')
        if valid:
            assert result.unallocated_amount == 0
            service.validate_fees(result, lock=True)
        else:
            assert 0 < result.unallocated_amount < .01
            with pytest.raises(DeclaredVatError) as caught: service.validate_fees(result, lock=True)
            assert caught.value.canonical.endswith('receivable_dunning_payment_unallocated_precision')
    assert [stored(c, table) for table in ('GL Entry', 'Payment Ledger Entry', 'Dunning')] == source
