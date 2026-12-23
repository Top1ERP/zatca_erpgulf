"""Read-only native-visible roles and proof in NEW owned SQL only."""

from decimal import Decimal as D

import pytest

from .test_advance_ledger_release_mariadb import pytestmark, isolated_server, connections, ledger_connection, setup_case
from .test_advance_receivable_visibility_mariadb import owned_report_dates, prepared
from .test_advance_account_bridge_mariadb import destination
from .test_calculation_precision import upstream16
from .advance_receivable_native_fixture import metadata_only, display_queries
from .advance_receivable_native_fixture import detailed_report
from zatca_erpgulf.zatca_erpgulf.receivable_snapshot import read_receivable_snapshot
from zatca_erpgulf.ksa_compliance.advance_ledger_budget import AdvanceLedgerBudgetError


@pytest.fixture(autouse=True)
def owned_snapshot_masters(owned_report_dates, ledger_connection):
    with ledger_connection.cursor() as cursor:
        cursor.execute('DROP TABLE IF EXISTS `tabCompany`')
        cursor.execute('CREATE TABLE `tabCompany` (name varchar(140) primary key,default_currency varchar(20)) ENGINE=InnoDB')
        cursor.execute('ALTER TABLE `tabAccount` ADD COLUMN account_currency varchar(20)')
        # These are Date fields in native PLE metadata. The earlier minimal
        # persistence fixture used varchar; full-result controls need the same
        # MariaDB date codec as the installed schema, not a string/date mismatch.
        cursor.execute('ALTER TABLE `tabPayment Ledger Entry` MODIFY posting_date date, MODIFY due_date date')
    ledger_connection.commit()  # DDL precedes any fixture voucher.


def snapshot_case(monkeypatch, upstream16, connection, major, *, currency='SAR', party='SAR', collected=50, bridge=False):
    c = setup_case(monkeypatch, upstream16, connection, major, currency=currency, party=party)
    if bridge: destination(c, 'SAR' if party == 'USD' else 'USD' if currency == 'USD' else 'SAR')
    doc, namespace = prepared(c, connection, monkeypatch, collected, major)
    with connection.cursor() as cursor:
        cursor.execute('INSERT INTO `tabCompany` VALUES (%s,%s)', [doc.company, 'SAR'])
        for invoice in c.documents.values():
            cursor.execute('UPDATE `tabSales Invoice` SET posting_date=%s WHERE name=%s', [invoice.posting_date, invoice.name])
        for account, account_currency in c.currencies.items():
            cursor.execute('UPDATE `tabAccount` SET account_currency=%s WHERE name=%s', [account_currency, account])
    runtime = namespace['frappe']
    c.report_patch = monkeypatch
    native_get_all = runtime.get_all
    runtime.get_all = lambda dt, **options: [] if dt == 'Accounting Dimension' else native_get_all(dt, **options)
    return c, doc, namespace


def report_query(c, namespace, *, filters=None):
    report = namespace['ReceivablePayableReport'](dict(company=c.doc.company, party=[c.doc.customer],
        party_type='Customer', report_date='2026-10-10') | (filters or {}))
    report.filters.update(account_type='Receivable', naming_by=['Selling Settings', 'cust_master_name'])
    report.set_defaults()
    metadata_only(report, c)
    with display_queries(c, c.report_patch): report.prepare_ple_query()
    return report


@pytest.mark.parametrize('major', [15, 16])
@pytest.mark.parametrize('collected', [0, 50, 115, 230])
@pytest.mark.parametrize('currency,party', [('SAR', 'SAR'), ('USD', 'USD'), ('USD', 'SAR')])
@pytest.mark.parametrize('bridge', [False, True])
def test_one_native_scoped_statement_binds_real_roles_without_locks_or_money_changes(
        monkeypatch, upstream16, ledger_connection, major, collected, currency, party, bridge):
    c, doc, namespace = snapshot_case(monkeypatch, upstream16, ledger_connection, major,
        currency=currency, party=party, collected=collected, bridge=bridge)
    report = report_query(c, namespace)
    before = len(c.sql_trace)
    entries, roles = read_receivable_snapshot(namespace['frappe'], report.ple_query, ple=report.ple, company_currency='SAR')
    statements = c.sql_trace[before:]
    assert len(statements) == 1 and 'for update' not in statements[0][0].lower()
    assert set(roles) <= {row.name for row in entries}
    assert list(roles.values()).count('fiscal') == 1
    assert list(roles.values()).count('settlement') == (2 if collected else 0)
    assert sum(D(str(row.amount_in_account_currency)) for row in entries if roles.get(row.name) == 'fiscal') == (
        D('-359.20') if currency == 'USD' and party == 'SAR' else D(-115))
    assert any(row.voucher_no == 'ADVANCE' for row in entries)


@pytest.mark.parametrize('fault', ['missing-ple', 'ple-money', 'gl-money', 'deleted-child', 'parent-status', 'source-currency', 'legacy-unmarked'])
def test_incoherent_role_snapshot_is_rejected_without_repair(monkeypatch, upstream16, ledger_connection, fault):
    c, doc, namespace = snapshot_case(monkeypatch, upstream16, ledger_connection, 16)
    with ledger_connection.cursor() as cursor:
        if fault == 'missing-ple': cursor.execute("DELETE FROM `tabPayment Ledger Entry` WHERE voucher_no='FINAL' AND voucher_detail_no LIKE 'zatca:settlement:%%'")
        elif fault == 'ple-money': cursor.execute("UPDATE `tabPayment Ledger Entry` SET amount=amount+1 WHERE voucher_no='FINAL'")
        elif fault == 'gl-money': cursor.execute("UPDATE `tabGL Entry` SET debit=debit+1 WHERE voucher_no='FINAL' AND debit>0 AND against_voucher='ADVANCE'")
        elif fault == 'deleted-child': cursor.execute("DELETE FROM `tabZATCA Sales Invoice Advance Deduction` WHERE parent='FINAL'")
        elif fault == 'parent-status': cursor.execute("UPDATE `tabSales Invoice` SET docstatus=2 WHERE name='FINAL'")
        elif fault == 'source-currency': cursor.execute("UPDATE `tabSales Invoice` SET currency='USD' WHERE name='ADVANCE'")
        else:
            cursor.execute("UPDATE `tabGL Entry` SET voucher_detail_no=NULL WHERE voucher_no='FINAL' AND party_type='Customer'")
            cursor.execute("UPDATE `tabPayment Ledger Entry` SET voucher_detail_no=NULL WHERE voucher_no='FINAL'")
    report = report_query(c, namespace)
    with pytest.raises(AdvanceLedgerBudgetError):
        read_receivable_snapshot(namespace['frappe'], report.ple_query, ple=report.ple, company_currency='SAR')


@pytest.mark.parametrize('major', [15, 16])
def test_empty_native_scope_does_not_expose_any_other_original_or_role(monkeypatch, upstream16, ledger_connection, major):
    c, doc, namespace = snapshot_case(monkeypatch, upstream16, ledger_connection, major)
    report = report_query(c, namespace, filters={'party': ['NOT-PERMITTED']})
    entries, roles = read_receivable_snapshot(namespace['frappe'], report.ple_query, ple=report.ple, company_currency='SAR')
    assert entries == () and not roles


@pytest.mark.parametrize('major', [15, 16])
@pytest.mark.parametrize('filters', [{'company': 'OTHER'}, {'party': ['OTHER']}, {'party_account': 'OTHER'},
    {'finance_book': 'OTHER'}, {'cost_center': 'OTHER'}, {'report_date': '2026-09-30'}])
def test_qualified_snapshot_preserves_native_scope_before_role_acquisition(
        monkeypatch, upstream16, ledger_connection, major, filters):
    c, doc, namespace = snapshot_case(monkeypatch, upstream16, ledger_connection, major)
    report = report_query(c, namespace, filters=filters)
    entries, roles = read_receivable_snapshot(namespace['frappe'], report.ple_query,
        ple=report.ple, company_currency='SAR')
    assert entries == () and not roles


@pytest.mark.parametrize('major', [15, 16])
def test_qualified_report_keeps_native_ledger_match_predicates(monkeypatch, upstream16, ledger_connection, major):
    c, doc, namespace = snapshot_case(monkeypatch, upstream16, ledger_connection, major)
    ple = c.runtime.qb.DocType('Payment Ledger Entry')
    namespace['build_qb_match_conditions'] = lambda dt: [ple.party == 'NOT-PERMITTED']
    qualified = qualified_namespace(c, namespace, monkeypatch)
    with display_queries(c, monkeypatch):
        assert detailed_report(c, qualified)[1] == []


def test_qualified_report_keeps_native16_customer_permission_predicates(monkeypatch, upstream16, ledger_connection):
    c, doc, namespace = snapshot_case(monkeypatch, upstream16, ledger_connection, 16)
    qualified = qualified_namespace(c, namespace, monkeypatch)
    with display_queries(c, monkeypatch, permissions={'Customer': [{'doc': 'NOT-PERMITTED'}]}):
        assert detailed_report(c, qualified)[1] == []
    with display_queries(c, monkeypatch, permissions={'Customer': [{'doc': c.doc.customer}]}):
        assert {row.voucher_no for row in detailed_report(c, qualified)[1]} == {'ADVANCE', 'FINAL'}


@pytest.mark.parametrize('major', [15, 16])
def test_ordinary_ledger_with_full_optional_schema_keeps_the_complete_native_report(
        monkeypatch, upstream16, ledger_connection, major):
    c, doc, namespace = snapshot_case(monkeypatch, upstream16, ledger_connection, major)
    with ledger_connection.cursor() as cursor:
        cursor.execute("DELETE FROM `tabGL Entry` WHERE voucher_no='FINAL'")
        cursor.execute("DELETE FROM `tabPayment Ledger Entry` WHERE voucher_no='FINAL'")
        cursor.execute("DELETE FROM `tabZATCA Sales Invoice Advance Deduction` WHERE parent='FINAL'")
    qualified = qualified_namespace(c, namespace, monkeypatch)
    with display_queries(c, monkeypatch):
        actual, expected = detailed_report(c, qualified), detailed_report(c, namespace)
    differences = [(index, key, row.get(key), control.get(key))
        for index, (row, control) in enumerate(zip(actual[1], expected[1]))
        for key in row.keys() | control.keys() if row.get(key) != control.get(key)]
    assert actual == expected, differences


@pytest.mark.parametrize('major', [15, 16])
def test_historical_native_view_does_not_include_a_later_fiscal_allocation(
        monkeypatch, upstream16, ledger_connection, major):
    c, doc, namespace = snapshot_case(monkeypatch, upstream16, ledger_connection, major)
    doc.posting_date = '2026-10-02'
    with ledger_connection.cursor() as cursor:
        cursor.execute("UPDATE `tabSales Invoice` SET posting_date=%s WHERE name='FINAL'", [doc.posting_date])
        cursor.execute("UPDATE `tabGL Entry` SET posting_date=%s WHERE voucher_no='FINAL'", [doc.posting_date])
        cursor.execute("UPDATE `tabPayment Ledger Entry` SET posting_date=%s WHERE voucher_no='FINAL'", [doc.posting_date])
    qualified = qualified_namespace(c, namespace, monkeypatch)
    with display_queries(c, monkeypatch):
        rows = detailed_report(c, qualified, filters={'report_date': '2026-10-01'})[1]
    assert [(row.voucher_no, row.invoiced, row.paid, row.credit_note, row.outstanding) for row in rows] == [
        ('ADVANCE', 230, 50, 0, 180)]


def qualified_namespace(c, namespace, monkeypatch, *, schema=True):
    from zatca_erpgulf.zatca_erpgulf import receivable_report as service
    monkeypatch.setattr(service, 'frappe', namespace['frappe'])
    monkeypatch.setattr(service, '_', str)
    monkeypatch.setattr(service, 'supports_advance_deduction_schema', lambda: schema)
    report_class = type('QualifiedNativeReceivableReport', (service.RecordedReceivableReportMixin,
        namespace['ReceivablePayableReport']), {})
    return dict(namespace, ReceivablePayableReport=report_class)


@pytest.mark.parametrize('major', [15, 16])
@pytest.mark.parametrize('collected', [0, 50, 115, 230])
@pytest.mark.parametrize('method', ['Buffered Cursor', 'UnBuffered Cursor', 'Raw SQL'])
def test_actual_mixin_joins_current_read_only_roles_before_native_columns_and_ageing(
        monkeypatch, upstream16, ledger_connection, major, collected, method):
    c, doc, namespace = snapshot_case(monkeypatch, upstream16, ledger_connection, major, collected=collected)
    qualified = qualified_namespace(c, namespace, monkeypatch)
    namespace['frappe'].db.get_single_value = lambda dt, field: method if field == 'receivable_payable_fetch_method' else None
    namespace['frappe'].get_single_value = namespace['frappe'].db.get_single_value
    before_gl = c.runtime.db.sql('SELECT * FROM `tabGL Entry` ORDER BY name', (), as_dict=True)
    before_ple = c.runtime.db.sql('SELECT * FROM `tabPayment Ledger Entry` ORDER BY name', (), as_dict=True)
    before = len(c.sql_trace)
    with display_queries(c, monkeypatch): result = detailed_report(c, qualified)
    rows = result[1]
    reads = c.sql_trace[before:]
    data_reads = [item for item in reads if 'WITH visible_entries AS' in item[0]]
    assert len(data_reads) == 1 and all('for update' not in item[0].lower() for item in reads)
    final = next(row for row in rows if row.voucher_no == 'FINAL')
    moved = min(collected, 115)
    assert (final.invoiced, final.paid, final.credit_note, final.outstanding) == (230, moved, 0, 230-moved)
    if collected < 230:
        original = next(row for row in rows if row.voucher_no == 'ADVANCE')
        assert (original.invoiced, original.paid, original.credit_note, original.outstanding) == (
            230, collected-moved, 115, 115-collected+moved)
    assert result[3]['type'] == 'percentage'
    assert c.runtime.db.sql('SELECT * FROM `tabGL Entry` ORDER BY name', (), as_dict=True) == before_gl
    assert c.runtime.db.sql('SELECT * FROM `tabPayment Ledger Entry` ORDER BY name', (), as_dict=True) == before_ple


@pytest.mark.parametrize('major', [15, 16])
def test_optional_schema_absence_delegates_the_complete_native_report(monkeypatch, upstream16, ledger_connection, major):
    c, doc, namespace = snapshot_case(monkeypatch, upstream16, ledger_connection, major)
    qualified = qualified_namespace(c, namespace, monkeypatch, schema=False)
    with display_queries(c, monkeypatch):
        expected = detailed_report(c, namespace)
        actual = detailed_report(c, qualified)
    assert actual == expected


@pytest.mark.parametrize('field', ['name', 'amount', 'account', 'cost_center', 'voucher_detail_no', 'posting_date'])
def test_native_callback_cannot_change_a_bound_role_row_before_classification(
        monkeypatch, upstream16, ledger_connection, field):
    from zatca_erpgulf.zatca_erpgulf.template_vat_source import DeclaredVatError
    from zatca_erpgulf.zatca_erpgulf.receivable_report import REVIEW
    c, doc, namespace = snapshot_case(monkeypatch, upstream16, ledger_connection, 16)
    qualified = qualified_namespace(c, namespace, monkeypatch)
    cls = qualified['ReceivablePayableReport']
    original = cls.init_voucher_balance
    def mutate(self, entry):
        original(self, entry)
        if entry.name in self._zatca_roles:
            entry[field] = 999 if field == 'amount' else 'CHANGED'
    monkeypatch.setattr(cls, 'init_voucher_balance', mutate)
    with display_queries(c, monkeypatch), pytest.raises(DeclaredVatError) as caught:
        detailed_report(c, qualified)
    assert caught.value.code == 'receivable_report'
    assert caught.value.template == REVIEW
    assert namespace['frappe'].log_error.call_count == 1


@pytest.mark.parametrize('major', [15, 16])
@pytest.mark.parametrize('isolation', ['REPEATABLE READ', 'READ COMMITTED'])
def test_snapshot_retains_the_callers_existing_view_and_never_ends_its_transaction(
        monkeypatch, upstream16, ledger_connection, connections, major, isolation):
    from zatca_erpgulf.zatca_erpgulf.advance_collection_evidence import fiscal_release_marker
    c, doc, namespace = snapshot_case(monkeypatch, upstream16, ledger_connection, major)
    first, second = ledger_connection, connections(isolation)
    first.commit()
    with second.cursor() as cursor:
        cursor.execute("SELECT allocated_total_amount FROM `tabZATCA Sales Invoice Advance Deduction` WHERE parent='FINAL'")
        assert cursor.fetchone()[0] == D(115)
    marker = fiscal_release_marker('FINAL-ADVANCE')
    with first.cursor() as cursor:
        cursor.execute("UPDATE `tabZATCA Sales Invoice Advance Deduction` SET allocated_total_amount=allocated_total_amount/2,allocated_taxable_amount=allocated_taxable_amount/2,allocated_tax_amount=allocated_tax_amount/2 WHERE parent='FINAL'")
        cursor.execute("UPDATE `tabGL Entry` SET debit=debit/2,credit=credit/2,debit_in_account_currency=debit_in_account_currency/2,credit_in_account_currency=credit_in_account_currency/2,debit_in_transaction_currency=debit_in_transaction_currency/2,credit_in_transaction_currency=credit_in_transaction_currency/2 WHERE voucher_no='FINAL' AND voucher_detail_no=%s", [marker])
        cursor.execute("UPDATE `tabPayment Ledger Entry` SET amount=amount/2,amount_in_account_currency=amount_in_account_currency/2 WHERE voucher_no='FINAL' AND voucher_detail_no=%s", [marker])
    first.commit()
    def sql(statement, values, *, as_dict=False):
        with second.cursor() as cursor:
            cursor.execute(statement, values)
            rows = cursor.fetchall()
            return [dict(zip([field[0] for field in cursor.description], row)) for row in rows] if as_dict else rows
    namespace['frappe'].db.sql = sql
    report = report_query(c, namespace)
    entries, roles = read_receivable_snapshot(namespace['frappe'], report.ple_query, ple=report.ple, company_currency='SAR')
    expected = D(115) if isolation == 'REPEATABLE READ' else D('57.50')
    assert -sum(D(str(row.amount)) for row in entries if roles.get(row.name) == 'fiscal') == expected
    with second.cursor() as cursor:
        cursor.execute("SELECT allocated_total_amount FROM `tabZATCA Sales Invoice Advance Deduction` WHERE parent='FINAL'")
        assert cursor.fetchone()[0] == expected
    second.rollback()


@pytest.mark.parametrize('major', [15, 16])
@pytest.mark.parametrize('currency,party', [('SAR', 'SAR'), ('USD', 'USD'), ('USD', 'SAR')])
@pytest.mark.parametrize('collected', [50, 230])
@pytest.mark.parametrize('bridge', [False, True])
@pytest.mark.parametrize('in_party_currency', [False, True])
def test_actual_native_renderer_keeps_all_outstanding_units_with_the_new_classification(
        monkeypatch, upstream16, ledger_connection, major, currency, party, collected, bridge, in_party_currency):
    c, doc, namespace = snapshot_case(monkeypatch, upstream16, ledger_connection, major,
        currency=currency, party=party, collected=collected, bridge=bridge)
    qualified = qualified_namespace(c, namespace, monkeypatch)
    filters = {'in_party_currency': int(in_party_currency)}
    with display_queries(c, monkeypatch):
        original = detailed_report(c, namespace, filters=filters)[1]
        current = detailed_report(c, qualified, filters=filters)[1]
    assert {(row.party_account, row.voucher_no): (row.currency, D(str(row.outstanding)).quantize(D('.01'))) for row in current} == {
        (row.party_account, row.voucher_no): (row.currency, D(str(row.outstanding)).quantize(D('.01'))) for row in original}


@pytest.mark.parametrize('major', [15, 16])
@pytest.mark.parametrize('self_outstanding', [False, True])
@pytest.mark.parametrize('in_party_currency', [False, True])
def test_recorded_return_roles_follow_the_native_original_or_self_target(
        monkeypatch, upstream16, ledger_connection, major, self_outstanding, in_party_currency):
    from .test_advance_account_bridge_mariadb import ordinary_return
    from .test_advance_ledger_posting_mariadb import posting_doc
    from .test_advance_ledger_release_mariadb import store_doc
    from zatca_erpgulf.zatca_erpgulf import advance_deduction as advances
    c, doc, namespace = snapshot_case(monkeypatch, upstream16, ledger_connection, major,
        currency='USD', party='USD', collected=230)
    c.doc = ordinary_return(c, major, self_outstanding=self_outstanding)
    c.doc.outstanding_amount = c.doc.grand_total
    advances.validate_sales_invoice_advance_deductions_on_submit(c.doc)
    ret, _, _ = posting_doc(c, ledger_connection, monkeypatch, install_ledger=False)
    store_doc(ledger_connection, ret); ret.make_gl_entries()
    with ledger_connection.cursor() as cursor:
        cursor.execute('UPDATE `tabSales Invoice` SET posting_date=%s WHERE name=%s', [ret.posting_date, ret.name])
        cursor.execute('UPDATE `tabGL Entry` SET posting_date=%s,due_date=%s WHERE voucher_no=%s', [ret.posting_date, ret.due_date, ret.name])
    qualified = qualified_namespace(c, namespace, monkeypatch)
    with display_queries(c, monkeypatch):
        rows = detailed_report(c, qualified, filters={'in_party_currency': int(in_party_currency)})[1]
    balances = {row.voucher_no: D(str(row.outstanding)) for row in rows}
    # Company reporting retains native recorded SAR cents; it must not be
    # compared to a USD quantity or recomputed using a contemporary FX rate.
    final, returned = (D(115), D('-57.50')) if in_party_currency else (D('359.19'), D('-179.60'))
    assert balances == ({'FINAL': final, 'RETURN': returned} if self_outstanding else {'FINAL': final+returned})
    assert {row.currency for row in rows} == ({'USD'} if in_party_currency else {'SAR'})
