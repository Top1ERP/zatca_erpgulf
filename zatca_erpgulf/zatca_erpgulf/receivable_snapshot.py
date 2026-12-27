"""One read-only SQL snapshot for native visible PLE and advance role evidence.

The caller supplies the native permission-filtered query. All data statements
below belong to one SQL statement, so READ COMMITTED cannot mix an older visible
row with a newer allocation/GL/PLE packet. No posting frame, per-row SQL, lock,
transaction control, rate calculation or credential access is used.
"""

from datetime import date
from decimal import Decimal
import json
import re

from frappe import _dict
from frappe.query_builder.terms import NamedParameterWrapper
from pypika.analytics import RowNumber

from zatca_erpgulf.ksa_compliance.advance_ledger_budget import AdvanceLedgerBudgetError
from .advance_ledger_release import _dimensions
from .receivable_roles import MONEY, observe_receivable_snapshot
from .advance_payment_collection import recorded_posting_date
from .zatca_runtime import ADVANCE_DEDUCTION_CHILD_DOCTYPE


ENTRY_FIELDS = ('name', 'company', 'account', 'account_currency', 'voucher_type', 'voucher_no',
    'against_voucher_type', 'against_voucher_no', 'party_type', 'party', 'cost_center',
    'posting_date', 'due_date', 'amount', 'amount_in_account_currency', 'voucher_detail_no')
HEADER_FIELDS = ('name', 'docstatus', 'company', 'customer', 'currency', 'debit_to', 'is_return',
    'return_against', 'update_outstanding_for_self', 'posting_date')
DETAIL_FIELDS = ('name', 'parent', 'parenttype', 'parentfield', 'advance_invoice',
    'allocated_total_amount', 'allocated_taxable_amount', 'allocated_tax_amount')
ACCOUNT_FIELDS = ('name', 'company', 'account_type', 'account_currency')
GL_FIELDS = ('name', 'company', 'account', 'account_currency', 'transaction_currency', 'voucher_type',
    'voucher_no', 'party_type', 'party', 'against_voucher_type', 'against_voucher',
    'voucher_detail_no', 'posting_date', 'is_cancelled', *MONEY)
PLE_FIELDS = ('name', 'company', 'account_type', 'account', 'account_currency', 'voucher_type', 'voucher_no',
    'party_type', 'party', 'against_voucher_type', 'against_voucher_no', 'voucher_detail_no',
    'posting_date', 'amount', 'amount_in_account_currency', 'docstatus', 'delinked')


def _json(alias, fields):
    fields = tuple(dict.fromkeys(fields))
    if re.fullmatch('[a-z][a-z0-9_]*', alias) is None or any(
            type(field) is not str or re.fullmatch('[a-z][a-z0-9_]*', field) is None for field in fields):
        raise AdvanceLedgerBudgetError('receivable_snapshot_field')
    return 'JSON_OBJECT('+','.join("'"+field+"',"+alias+'.`'+field+'`' for field in fields)+')'


def _markers(alias):
    return ','.join("CONCAT('"+prefix+"',SHA2("+alias+'.name,256))' for prefix in (
        'zatca:release:v2:', 'zatca:settlement:cash:', 'zatca:settlement:write_off:'))


def _loads(value):
    if type(value) is bytes:
        value = value.decode('utf-8')
    if type(value) is not str:
        raise AdvanceLedgerBudgetError('receivable_snapshot_json')
    try:
        result = json.loads(value, parse_float=Decimal)
    except (ValueError, UnicodeError):
        raise AdvanceLedgerBudgetError('receivable_snapshot_json') from None
    if type(result) is not dict:
        raise AdvanceLedgerBudgetError('receivable_snapshot_json')
    return result


def _summary_selects(options, *, collector, payment_dimensions):
    """Summary extras share the native visible scope and the same SQL snapshot.

    Advance is a presentation of recorded unallocated/order credit, not a
    declaration that an advance invoice was paid. No currency is reconstructed.
    GL comparison retains independent physical GL and its own match predicates.
    """
    filters, invoice_doctypes, gl_query = options
    invoices = tuple(invoice_doctypes)
    if any(type(name) is not str or not name for name in invoices):
        raise AdvanceLedgerBudgetError('receivable_summary_invoice_types')
    excluded = 'v.voucher_type NOT IN ('+','.join(collector.get_sql(name) for name in invoices)+')' if invoices else '1=1'
    account = '''a.name=v.account AND a.company=v.company AND a.account_currency=v.account_currency'''
    advance = f'''{excluded} AND a.account_type='Receivable' AND
        ((a.root_type='Asset' AND v.against_voucher_no=v.voucher_no AND v.amount<0)
         OR a.root_type='Liability')'''
    statements = [f'''
        SELECT 2 AS kind,0 AS row_order,JSON_OBJECT('kind','advance','company',v.company,'party',v.party,
            'account',v.account,'currency',v.account_currency,'root_type',a.root_type,
            'account_valid',CASE WHEN {account} THEN 1 ELSE 0 END,
            'base',SUM(CASE WHEN {advance} THEN v.amount ELSE 0 END),
            'quantity',SUM(CASE WHEN {advance} THEN v.amount_in_account_currency ELSE 0 END)) AS payload
        FROM visible_entries v LEFT JOIN `tabAccount` a ON a.name=v.account
        GROUP BY v.company,v.party,v.account,v.account_currency,a.root_type,a.name,a.company,a.account_currency
    ''']
    if gl_query is not None:
        sql = gl_query.get_sql(param_wrapper=collector)
        # Restrict the comparison to visible party/accounts. A selected tree
        # dimension follows the expanded native PLE scope, not an unexpanded
        # scalar from the UI; unselected dimensions retain their complete GL.
        scoped_dimensions = tuple(field for field in payment_dimensions if filters.get(field))
        match = ''.join(f' AND COALESCE(g.`{field}`,\'\')=COALESCE(scope.`{field}`,\'\')' for field in scoped_dimensions)
        scope_fields = ','.join(('company', 'party', 'account', *scoped_dimensions))
        statements.append(f'''
            SELECT 3 AS kind,0 AS row_order,JSON_OBJECT('kind','gl','company',g.company,'party',g.party,
                'currency',g.account_currency,'base',SUM(g.debit-g.credit),
                'quantity',SUM(g.debit_in_account_currency-g.credit_in_account_currency)) AS payload
            FROM ({sql}) g INNER JOIN (SELECT DISTINCT {scope_fields} FROM visible_entries) scope
                ON scope.company=g.company AND scope.party=g.party AND scope.account=g.account{match}
            GROUP BY g.company,g.party,g.account_currency
        ''')
    return ''.join(' UNION ALL '+statement for statement in statements)


def _read_snapshot(runtime, query, *, ple, company_currency, group_by_party=False, show_remarks=False, summary=None,
        projection_fields=(), per_company_currency=False):
    """Consume the native query once, retaining its native party/date ordering."""
    dimensions = _dimensions(runtime)
    payment_meta = runtime.get_meta('Payment Ledger Entry')
    payment_dimensions = tuple(field for field in dimensions if payment_meta.has_field(field))
    fields = tuple(dict.fromkeys((*ENTRY_FIELDS, *payment_dimensions, *projection_fields,
        *(('remarks',) if show_remarks else ()))))
    # Native15/16 order by these same fields. The window ordinal survives the
    # UNION and CTE optimizer; an outer query must not rely on an inner ORDER BY.
    order = (ple.party, ple.posting_date) if group_by_party else (ple.posting_date, ple.party)
    # Native16 already selects Project; Native15 does not. Inspect the declared
    # selection without mutating it instead of creating duplicate CTE columns.
    selected = tuple(getattr(item, 'alias', None) or getattr(item, 'name', None) for item in query._selects)
    if any(type(name) is not str for name in selected) or len(set(selected)) != len(selected):
        raise AdvanceLedgerBudgetError('receivable_snapshot_selection')
    extras = tuple(dict.fromkeys(('company', 'voucher_detail_no', *payment_dimensions)))
    native = query.select(*(ple[field] for field in extras if field not in selected),
        RowNumber().orderby(*order).as_('zatca_row_order'))
    collector = NamedParameterWrapper()
    native_sql = native.get_sql(param_wrapper=collector)
    markers = _markers('d')
    gl = f'''(SELECT JSON_ARRAYAGG({_json('g', (*GL_FIELDS, *dimensions))})
        FROM `tabGL Entry` g WHERE g.voucher_type='Sales Invoice' AND g.voucher_no=p.name
        AND g.is_cancelled=0 AND g.voucher_detail_no IN ({markers}))'''
    payment = f'''(SELECT JSON_ARRAYAGG({_json('q', (*PLE_FIELDS, *payment_dimensions))})
        FROM `tabPayment Ledger Entry` q WHERE q.voucher_type='Sales Invoice' AND q.voucher_no=p.name
        AND q.delinked=0 AND q.voucher_detail_no IN ({markers}))'''
    packet = ("JSON_OBJECT('parent',"+_json('p', HEADER_FIELDS)+",'source',"+_json('s', HEADER_FIELDS)+
        ",'target',"+_json('t', HEADER_FIELDS)+",'detail',"+_json('d', DETAIL_FIELDS)+
        ",'source_account',"+_json('sa', ACCOUNT_FIELDS)+",'target_account',"+_json('ta', ACCOUNT_FIELDS)+
        ",'company_currency',c.default_currency,'gl',"+gl+",'ple',"+payment+')')
    extras = '' if summary is None else _summary_selects(summary, collector=collector,
        payment_dimensions=payment_dimensions)
    statement = f'''
        WITH visible_entries AS ({native_sql}), relevant_vouchers AS (
            SELECT DISTINCT v.voucher_no FROM visible_entries v
            WHERE v.voucher_type='Sales Invoice' AND
              (LEFT(v.voucher_detail_no,14)='zatca:release:' OR LEFT(v.voucher_detail_no,17)='zatca:settlement:'
               OR EXISTS (SELECT 1 FROM `tab{ADVANCE_DEDUCTION_CHILD_DOCTYPE}` hint
                    WHERE hint.parent=v.voucher_no AND hint.allocated_total_amount!=0))
        )
        SELECT 0 AS kind,v.zatca_row_order AS row_order,{_json('v', fields)} AS payload FROM visible_entries v
        UNION ALL
        SELECT 1 AS kind,0 AS row_order,{packet} AS payload
          FROM `tab{ADVANCE_DEDUCTION_CHILD_DOCTYPE}` d
          INNER JOIN `tabSales Invoice` p ON p.name=d.parent
          LEFT JOIN `tabSales Invoice` s ON s.name=d.advance_invoice
          LEFT JOIN `tabSales Invoice` t ON t.name=CASE WHEN p.is_return=1 AND
            COALESCE(p.update_outstanding_for_self,0)!=1 AND COALESCE(p.return_against,'')!=''
            THEN p.return_against ELSE p.name END
          LEFT JOIN `tabCompany` c ON c.name=p.company
          LEFT JOIN `tabAccount` sa ON sa.name=s.debit_to
          LEFT JOIN `tabAccount` ta ON ta.name=t.debit_to
         WHERE d.parent IN (SELECT voucher_no FROM relevant_vouchers) AND d.allocated_total_amount!=0
        {extras}
        ORDER BY kind,row_order
    '''
    rows = runtime.db.sql(statement, collector.get_parameters(), as_dict=True)
    entries, packets, metrics = [], [], []
    for row in rows:
        value = _loads(row['payload'])
        if row['kind'] == 0:
            entries.append(value)
        elif row['kind'] == 1:
            packets.append(value)
        elif summary is not None and row['kind'] in (2, 3):
            metrics.append(value)
        else:
            raise AdvanceLedgerBudgetError('receivable_snapshot_kind')
    observed = observe_receivable_snapshot(entries, packets, company_currency=company_currency,
        dimensions=dimensions, payment_dimensions=payment_dimensions, per_company_currency=per_company_currency)
    native_entries = []
    for entry in observed.entries:
        row = _dict(entry)
        # Match the native MariaDB DECIMAL and Date codecs at the report boundary.
        # Proof arithmetic above retains exact Decimal; no amount/rate is rounded.
        for field in ('amount', 'amount_in_account_currency'):
            row[field] = float(row[field])
        for field in ('posting_date', 'due_date'):
            if row.get(field) is not None: row[field] = date.fromisoformat(row[field])
        native_entries.append(row)
    return tuple(native_entries), observed.roles, tuple(metrics)


def read_receivable_snapshot(runtime, query, **options):
    """Detailed report contract: native rows and their proved visible roles."""
    entries, roles, _ = _read_snapshot(runtime, query, **options)
    return entries, roles


def read_receivable_summary_snapshot(runtime, query, *, filters, invoice_doctypes, gl_query=None, **options):
    """Read detail roles and summary units once; the caller owns native filters."""
    # Validate before compiling any SQL or invoking a database service.
    recorded_posting_date(filters.get('report_date'))
    return _read_snapshot(runtime, query, summary=(filters, invoice_doctypes, gl_query), **options)


def read_receivable_selector_snapshot(runtime, query, *, ple):
    """Selectors may span accounts/companies without adding their units.

    Each role packet still proves its actual Company currency/account/GL/PLE
    bindings in this same statement. Detailed/summary callers retain their
    existing required single-company currency fence.
    """
    entries, roles, _ = _read_snapshot(runtime, query, ple=ple, company_currency=None,
        per_company_currency=True, show_remarks=True,
        projection_fields=('selector_voucher', 'selector_reference', 'selector_limit'))
    return entries, roles
