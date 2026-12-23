"""Native receivable visibility and monetary fields on owned Unix SQL only."""

from decimal import Decimal as D

import frappe
import pytest

from .test_advance_ledger_release_mariadb import (
    pytestmark, isolated_server, connections, ledger_connection, setup_case, store_doc,
)
from .test_advance_financial_pipeline import allocate
from .test_advance_ledger_posting_mariadb import posting_doc
from .test_advance_receivable_projection_mariadb import cash_rows, save_extra_cash
from .test_calculation_precision import upstream16
from .test_advance_account_bridge_mariadb import destination
from zatca_erpgulf.ksa_compliance.advance_ledger_budget import AdvanceLedgerBudgetError
from .advance_receivable_native_fixture import (
    native_consumers, report_runtime, detailed_report, summary_report, display_queries, previous_namespace,
    checked_test_roles, staged_classification_namespace,
    staged_currency_summary,
)


@pytest.fixture(autouse=True)
def owned_report_dates(ledger_connection):
    with ledger_connection.cursor() as cursor:
        cursor.execute('ALTER TABLE `tabGL Entry` ADD COLUMN posting_date date, ADD COLUMN due_date date')
    ledger_connection.commit()  # Fixture DDL precedes any voucher.


def prepared(c, connection, monkeypatch, collected, major):
    save_extra_cash(connection, c.advance, cash_rows(c, c.advance, collected))
    with connection.cursor() as cursor:
        cursor.execute("UPDATE `tabGL Entry` SET posting_date=%s,due_date=%s WHERE voucher_no='ADVANCE'",
            [c.advance.posting_date, c.advance.due_date])
    allocate(c, 115); store_doc(connection, c.doc)
    doc, _, _ = posting_doc(c, connection, monkeypatch); doc.make_gl_entries()
    with connection.cursor() as cursor:
        cursor.execute('UPDATE `tabGL Entry` SET posting_date=%s,due_date=%s WHERE voucher_no=%s',
            [doc.posting_date, doc.due_date, doc.name])
    namespace = native_consumers(c, major)
    namespace['frappe'] = report_runtime(c)
    namespace['frappe'].db.escape = connection.escape
    return doc, namespace


@pytest.mark.parametrize('major', [15, 16])
@pytest.mark.parametrize('collected', [0, 50, 115, 230])
def test_native_reports_expose_real_source_and_final_balances_while_previous_filter_hides_the_source(
        monkeypatch, upstream16, ledger_connection, major, collected):
    c = setup_case(monkeypatch, upstream16, ledger_connection, major, currency='SAR', party='SAR')
    doc, namespace = prepared(c, ledger_connection, monkeypatch, collected, major)
    with display_queries(c, monkeypatch): result = detailed_report(c, namespace)
    rows = result[1]
    balances = {row.voucher_no: D(str(row.outstanding)) for row in rows}
    expected = {'FINAL': D(230-min(collected, 115))}
    if collected < 230: expected['ADVANCE'] = D(115-collected+min(collected, 115))
    assert balances == expected
    previous = previous_namespace(namespace)
    previous['get_advance_invoice_names'] = lambda names: {'ADVANCE'} & set(names)
    filtered = previous['filter_advance_invoice_rows'](rows, voucher_type_field='voucher_type', voucher_no_field='voucher_no')
    assert sum(D(str(row.outstanding)) for row in rows)-sum(D(str(row.outstanding)) for row in filtered) == expected.get('ADVANCE', D(0))
    # Keep the actual fields visible for the next financial classification
    # assertion; matching outstanding alone cannot qualify invoiced/paid/credit.
    assert all(row.invoiced-row.paid-row.credit_note == row.outstanding for row in rows)


@pytest.mark.parametrize('major', [15, 16])
@pytest.mark.parametrize('collected', [0, 50, 115, 230])
def test_native_reference_invoice_and_paid_fields_reproduce_cross_original_voucher_classification(
        monkeypatch, upstream16, ledger_connection, major, collected):
    c = setup_case(monkeypatch, upstream16, ledger_connection, major, currency='SAR', party='SAR')
    doc, namespace = prepared(c, ledger_connection, monkeypatch, collected, major)
    ple = c.runtime.qb.DocType('Payment Ledger Entry')
    with display_queries(c, monkeypatch):
        rows = namespace['get_outstanding_invoices']('Customer', c.doc.customer, ['AR'],
            common_filter=[ple.company == c.doc.company])
    by_name = {row.voucher_no: row for row in rows}
    final = by_name['FINAL']
    assert D(str(final.invoice_amount)) == D(115)
    assert D(str(final.outstanding_amount)) == D(230-min(collected, 115))
    assert D(str(final.payment_amount)) == D(min(collected, 115)-115)
    # This is an observed native-consumer mismatch with the new cross-original
    # writer, not approval of a negative paid amount or a finished selector.
    if collected in (0, 50): assert final.payment_amount < 0


@pytest.mark.parametrize('major', [15, 16])
@pytest.mark.parametrize('collected', [50, 115])
def test_native_report_can_match_outstanding_while_source_invoiced_and_paid_are_inflated(
        monkeypatch, upstream16, ledger_connection, major, collected):
    c = setup_case(monkeypatch, upstream16, ledger_connection, major, currency='SAR', party='SAR')
    doc, namespace = prepared(c, ledger_connection, monkeypatch, collected, major)
    with display_queries(c, monkeypatch): rows = detailed_report(c, namespace)[1]
    source = next(row for row in rows if row.voucher_no == 'ADVANCE')
    assert D(str(source.invoiced)) == D(230+collected)
    assert D(str(source.paid)) == D(collected)
    assert D(str(source.credit_note)) == D(115)
    assert D(str(source.outstanding)) == D(115)
    # The source transfer debit is a reversed settlement, not another sale.
    # Classifying it correctly requires independently bound component roles;
    # simply removing the previous row filter is not a complete report fix.


@pytest.mark.parametrize('major', [15, 16])
@pytest.mark.parametrize('collected', [0, 50, 115, 230])
def test_native_summary_and_previous_filtered_summary_expose_the_missing_customer_debt(
        monkeypatch, upstream16, ledger_connection, major, collected):
    c = setup_case(monkeypatch, upstream16, ledger_connection, major, currency='SAR', party='SAR')
    doc, namespace = prepared(c, ledger_connection, monkeypatch, collected, major)
    previous = previous_namespace(namespace)
    previous['get_advance_invoice_names'] = lambda names: {'ADVANCE'} & set(names)
    with display_queries(c, monkeypatch):
        current = summary_report(c, namespace)[1]
        filtered = summary_report(c, previous, previous=True)[1]
    assert len(current) == len(filtered) == 1
    actual_due = D(345-collected)
    assert D(str(current[0].outstanding)) == actual_due
    assert D(str(filtered[0].outstanding)) == D(230-min(collected, 115))
    if collected in (50, 115):
        assert D(str(current[0].invoiced)) == D(460+collected)
        assert D(str(current[0].paid)) == D(collected*2)


@pytest.mark.parametrize('major', [15, 16])
@pytest.mark.parametrize('filters', [{'company': 'OTHER'}, {'party': ['OTHER']}, {'party_account': 'OTHER'},
    {'finance_book': 'OTHER'}, {'cost_center': 'OTHER'}, {'report_date': '2026-09-30'}])
def test_original_native_scope_predicates_are_executed_on_owned_sql_not_postfiltered(
        monkeypatch, upstream16, ledger_connection, major, filters):
    c = setup_case(monkeypatch, upstream16, ledger_connection, major, currency='SAR', party='SAR')
    doc, namespace = prepared(c, ledger_connection, monkeypatch, 50, major)
    with display_queries(c, monkeypatch): result = detailed_report(c, namespace, filters=filters)
    assert result[1] == []


@pytest.mark.parametrize('major', [15, 16])
def test_native_ledger_match_predicate_is_not_removed_by_fixture_permission_services(
        monkeypatch, upstream16, ledger_connection, major):
    c = setup_case(monkeypatch, upstream16, ledger_connection, major, currency='SAR', party='SAR')
    doc, namespace = prepared(c, ledger_connection, monkeypatch, 50, major)
    ple = c.runtime.qb.DocType('Payment Ledger Entry')
    namespace['build_qb_match_conditions'] = lambda dt: [ple.party == 'NOT-PERMITTED']
    with display_queries(c, monkeypatch): result = detailed_report(c, namespace)
    assert result[1] == []


def test_native16_dynamic_customer_permission_filter_executes_its_actual_predicate(monkeypatch, upstream16, ledger_connection):
    c = setup_case(monkeypatch, upstream16, ledger_connection, 16, currency='SAR', party='SAR')
    doc, namespace = prepared(c, ledger_connection, monkeypatch, 50, 16)
    with display_queries(c, monkeypatch, permissions={'Customer': [{'doc': 'NOT-PERMITTED'}]}):
        denied = detailed_report(c, namespace)[1]
    with display_queries(c, monkeypatch, permissions={'Customer': [{'doc': c.doc.customer}]}):
        allowed = detailed_report(c, namespace)[1]
    assert denied == [] and {row.voucher_no for row in allowed} == {'ADVANCE', 'FINAL'}


@pytest.mark.parametrize('major', [15, 16])
def test_historical_native_report_uses_original_ple_date_before_the_final_allocation(
        monkeypatch, upstream16, ledger_connection, major):
    c = setup_case(monkeypatch, upstream16, ledger_connection, major, currency='SAR', party='SAR')
    c.doc.posting_date = '2026-10-02'
    doc, namespace = prepared(c, ledger_connection, monkeypatch, 50, major)
    with display_queries(c, monkeypatch):
        rows = detailed_report(c, namespace, filters={'report_date': '2026-10-01'})[1]
    assert [(row.voucher_no, row.invoiced, row.paid, row.credit_note, row.outstanding) for row in rows] == [
        ('ADVANCE', 230, 50, 0, 180)]


@pytest.mark.parametrize('major', [15, 16])
@pytest.mark.parametrize('currency,party', [('SAR', 'SAR'), ('USD', 'USD'), ('USD', 'SAR')])
@pytest.mark.parametrize('collected', [0, 50, 115, 230])
@pytest.mark.parametrize('in_party_currency', [False, True])
@pytest.mark.parametrize('different_account', [False, True])
def test_native_report_outstanding_matches_actual_dated_ple_in_each_qualified_currency_and_account(
        monkeypatch, upstream16, ledger_connection, major, currency, party, collected, in_party_currency, different_account):
    c = setup_case(monkeypatch, upstream16, ledger_connection, major, currency=currency, party=party)
    if different_account: destination(c, 'SAR' if party == 'USD' else 'USD' if currency == 'USD' else 'SAR')
    doc, namespace = prepared(c, ledger_connection, monkeypatch, collected, major)
    with display_queries(c, monkeypatch):
        rows = detailed_report(c, namespace, filters={'in_party_currency': int(in_party_currency)})[1]
    actual = {(row.party_account, row.voucher_no): D(str(row.outstanding)).quantize(D('.01')) for row in rows}
    field = 'amount_in_account_currency' if in_party_currency else 'amount'
    with ledger_connection.cursor() as cursor:
        cursor.execute('SELECT account,against_voucher_no,SUM('+field+') FROM `tabPayment Ledger Entry` '
            "WHERE company=%s AND account_type='Receivable' AND party_type='Customer' AND party=%s "
            "AND delinked=0 AND posting_date<='2026-10-10' GROUP BY account,against_voucher_no",
            [c.doc.company, c.doc.customer])
        expected = {(account, name): value.quantize(D('.01')) for account, name, value in cursor.fetchall() if value.quantize(D('.01'))}
    assert actual == expected


@pytest.mark.parametrize('major', [15, 16])
@pytest.mark.parametrize('collected', [0, 50, 115, 230])
def test_staged_checked_roles_restore_invoiced_paid_credit_without_changing_outstanding_or_ledgers(
        monkeypatch, upstream16, ledger_connection, major, collected):
    c = setup_case(monkeypatch, upstream16, ledger_connection, major, currency='SAR', party='SAR')
    doc, namespace = prepared(c, ledger_connection, monkeypatch, collected, major)
    gl_before = c.runtime.db.sql('SELECT * FROM `tabGL Entry` ORDER BY name', (), as_dict=True)
    ple_before = c.runtime.db.sql('SELECT * FROM `tabPayment Ledger Entry` ORDER BY name', (), as_dict=True)
    roles, exclusions = checked_test_roles(c, doc)
    staged = staged_classification_namespace(namespace, roles)
    with display_queries(c, monkeypatch):
        original = detailed_report(c, namespace)[1]
        changed = detailed_report(c, staged)[1]
    assert {row.voucher_no: row.outstanding for row in changed} == {row.voucher_no: row.outstanding for row in original}
    final = next(row for row in changed if row.voucher_no == 'FINAL')
    assert (final.invoiced, final.paid, final.credit_note, final.outstanding) == (230, min(collected, 115), 0, 230-min(collected, 115))
    if collected < 230:
        source = next(row for row in changed if row.voucher_no == 'ADVANCE')
        assert (source.invoiced, source.paid, source.credit_note, source.outstanding) == (
            230, collected-min(collected, 115), 115, 115-collected+min(collected, 115))
    assert c.runtime.db.sql('SELECT * FROM `tabGL Entry` ORDER BY name', (), as_dict=True) == gl_before
    assert c.runtime.db.sql('SELECT * FROM `tabPayment Ledger Entry` ORDER BY name', (), as_dict=True) == ple_before
    with display_queries(c, monkeypatch): summary = summary_report(c, staged)[1]
    assert len(summary) == 1
    assert D(str(summary[0].outstanding)) == sum(D(str(row.outstanding)) for row in changed)
    assert D(str(summary[0].invoiced)) == sum(D(str(row.invoiced)) for row in changed)
    assert D(str(summary[0].paid)) == sum(D(str(row.paid)) for row in changed)


@pytest.mark.parametrize('major', [15, 16])
@pytest.mark.parametrize('collected', [0, 50, 115, 230])
def test_staged_voucher_amount_scope_excludes_proven_other_original_legs_but_keeps_all_outstanding(
        monkeypatch, upstream16, ledger_connection, major, collected):
    c = setup_case(monkeypatch, upstream16, ledger_connection, major, currency='SAR', party='SAR')
    doc, namespace = prepared(c, ledger_connection, monkeypatch, collected, major)
    roles, exclusions = checked_test_roles(c, doc)
    ple = c.runtime.qb.DocType('Payment Ledger Entry')
    with display_queries(c, monkeypatch):
        original = namespace['get_outstanding_invoices']('Customer', c.doc.customer, ['AR'], common_filter=[ple.company == c.doc.company])
    with display_queries(c, monkeypatch, voucher_amount_exclusions=exclusions):
        staged = namespace['get_outstanding_invoices']('Customer', c.doc.customer, ['AR'], common_filter=[ple.company == c.doc.company])
    assert {row.voucher_no: row.outstanding_amount for row in staged} == {row.voucher_no: row.outstanding_amount for row in original}
    final = next(row for row in staged if row.voucher_no == 'FINAL')
    assert (final.invoice_amount, final.payment_amount, final.outstanding_amount) == (230-min(collected, 115), 0, 230-min(collected, 115))


@pytest.mark.parametrize('fault', ['gl-money', 'ple-money', 'ple-currency', 'deleted-child', 'fake-marker'])
def test_staged_roles_need_current_gl_ple_and_submitted_allocation_proof_before_classification(
        monkeypatch, upstream16, ledger_connection, fault):
    c = setup_case(monkeypatch, upstream16, ledger_connection, 16, currency='SAR', party='SAR')
    doc, namespace = prepared(c, ledger_connection, monkeypatch, 50, 16)
    with ledger_connection.cursor() as cursor:
        if fault == 'gl-money': cursor.execute("UPDATE `tabGL Entry` SET debit=debit+1 WHERE voucher_no='FINAL' AND against_voucher='ADVANCE' AND debit>0")
        elif fault == 'ple-money': cursor.execute("UPDATE `tabPayment Ledger Entry` SET amount=amount+1 WHERE voucher_no='FINAL'")
        elif fault == 'ple-currency': cursor.execute("UPDATE `tabPayment Ledger Entry` SET account_currency='USD' WHERE voucher_no='FINAL'")
        elif fault == 'deleted-child': cursor.execute("DELETE FROM `tabZATCA Sales Invoice Advance Deduction` WHERE parent='FINAL'")
        else: cursor.execute("UPDATE `tabGL Entry` SET voucher_detail_no='zatca:settlement:cash:UNBOUND' WHERE voucher_no='FINAL' AND debit>0 AND against_voucher='ADVANCE'")
    gl_before = c.runtime.db.sql('SELECT * FROM `tabGL Entry` ORDER BY name', (), as_dict=True)
    ple_before = c.runtime.db.sql('SELECT * FROM `tabPayment Ledger Entry` ORDER BY name', (), as_dict=True)
    with pytest.raises(AdvanceLedgerBudgetError): checked_test_roles(c, doc)
    assert c.runtime.db.sql('SELECT * FROM `tabGL Entry` ORDER BY name', (), as_dict=True) == gl_before
    assert c.runtime.db.sql('SELECT * FROM `tabPayment Ledger Entry` ORDER BY name', (), as_dict=True) == ple_before


@pytest.mark.parametrize('major', [15, 16])
def test_native_party_currency_summary_characterizes_mixed_units_that_need_separate_groups(
        monkeypatch, upstream16, ledger_connection, major):
    c = setup_case(monkeypatch, upstream16, ledger_connection, major)
    destination(c, 'SAR')
    doc, namespace = prepared(c, ledger_connection, monkeypatch, 115, major)
    with display_queries(c, monkeypatch):
        details = detailed_report(c, namespace, filters={'in_party_currency': 1})[1]
        summary = summary_report(c, namespace, filters={'in_party_currency': 1})[1]
    assert {(row.currency, D(str(row.outstanding))) for row in details} == {('USD', D(115)), ('SAR', D('359.19'))}
    assert len(summary) == 1 and D(str(summary[0].outstanding)) == D('474.19')
    assert summary[0].currency in ('USD', 'SAR')
    # 115 USD +359.19 SAR is not474.19 in either unit. This is unfinished
    # summary grouping work, not an accepted financial total or an FX policy.
    roles, exclusions = checked_test_roles(c, doc)
    candidate = staged_classification_namespace(namespace, roles)
    with display_queries(c, monkeypatch): split = staged_currency_summary(c, candidate)
    assert {(row.currency, D(str(row.outstanding))) for row in split} == {('USD', D(115)), ('SAR', D('359.19'))}
    assert all(row.party == c.doc.customer for row in split) and len(split) == 2


@pytest.mark.parametrize('major', [15, 16])
@pytest.mark.parametrize('collected', [0, 50, 115, 230])
def test_native_positive_payment_entry_caller_retains_the_same_detected_invoice_metadata_issue(
        monkeypatch, upstream16, ledger_connection, major, collected):
    c = setup_case(monkeypatch, upstream16, ledger_connection, major, currency='SAR', party='SAR')
    doc, namespace = prepared(c, ledger_connection, monkeypatch, collected, major)
    args = dict(company=c.doc.company, party_type='Customer', party=c.doc.customer, party_account='AR',
        get_outstanding_invoices=True)
    with display_queries(c, monkeypatch):
        native = namespace['get_outstanding_reference_documents'](dict(args), validate=True)
    roles, exclusions = checked_test_roles(c, doc)
    with display_queries(c, monkeypatch, voucher_amount_exclusions=exclusions):
        staged = namespace['get_outstanding_reference_documents'](dict(args), validate=True)
    before = next(row for row in native if row.voucher_no == 'FINAL')
    after = next(row for row in staged if row.voucher_no == 'FINAL')
    assert before.payment_amount == min(collected, 115)-115
    assert after.payment_amount == 0 and after.invoice_amount == after.outstanding_amount == 230-min(collected, 115)
    assert before.outstanding_amount == after.outstanding_amount and before.exchange_rate == after.exchange_rate == 1
    if major == 16:
        assert all(call.args == ('Customer', 'read', c.doc.customer) and call.kwargs == {'throw': True}
            for call in namespace['frappe'].has_permission.call_args_list)
        assert namespace['frappe'].has_permission.call_count == 2


def test_native16_positive_selector_denial_precedes_any_receivable_query(monkeypatch, upstream16, ledger_connection):
    c = setup_case(monkeypatch, upstream16, ledger_connection, 16, currency='SAR', party='SAR')
    doc, namespace = prepared(c, ledger_connection, monkeypatch, 50, 16)
    def denied(*args, **options): raise PermissionError('Owned fixture permission denied')
    namespace['frappe'].has_permission = denied
    before = list(c.sql_trace)
    with display_queries(c, monkeypatch), pytest.raises(PermissionError, match='Owned fixture permission denied'):
        namespace['get_outstanding_reference_documents'](dict(company=c.doc.company, party_type='Customer',
            party=c.doc.customer, party_account='AR', get_outstanding_invoices=True), validate=True)
    assert c.sql_trace == before


@pytest.mark.parametrize('major', [15, 16])
def test_staged_voucher_scope_keeps_final_account_currency_when_source_and_target_ar_differ(
        monkeypatch, upstream16, ledger_connection, major):
    c = setup_case(monkeypatch, upstream16, ledger_connection, major)
    destination(c, 'SAR')
    doc, namespace = prepared(c, ledger_connection, monkeypatch, 50, major)
    roles, exclusions = checked_test_roles(c, doc)
    ple = c.runtime.qb.DocType('Payment Ledger Entry')
    with display_queries(c, monkeypatch):
        native = namespace['get_outstanding_invoices']('Customer', c.doc.customer, ['AR', 'AR2'],
            common_filter=[ple.company == c.doc.company])
    with display_queries(c, monkeypatch, voucher_amount_exclusions=exclusions):
        staged = namespace['get_outstanding_invoices']('Customer', c.doc.customer, ['AR', 'AR2'],
            common_filter=[ple.company == c.doc.company])
    actual = [row for row in staged if row.voucher_no == 'FINAL']
    assert len(actual) == 1
    assert (actual[0].account, actual[0].currency, D(str(actual[0].invoice_amount)),
        D(str(actual[0].payment_amount)), D(str(actual[0].outstanding_amount))) == (
            'AR2', 'SAR', D('562.22'), D(0), D('562.22'))
    before = [row for row in native if row.voucher_no == 'FINAL']
    assert not before or before[0].account != 'AR2' or before[0].currency != 'SAR' or D(str(before[0].invoice_amount)) != D('562.22')
