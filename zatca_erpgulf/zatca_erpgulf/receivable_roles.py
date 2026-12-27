"""Bind recorded advance presentation roles without authorizing any posting.

This observer reads no database, acquires no locks and converts no currency.
Its caller must acquire visible rows and complete proof packets in one native
permission-scoped SQL snapshot. A role says how an existing AR movement is
presented; it is neither bank-cash evidence nor a payment/issuance capability.
"""

from dataclasses import dataclass
from decimal import localcontext
from types import MappingProxyType

from frappe import _dict

from zatca_erpgulf.ksa_compliance.advance_ledger_budget import AdvanceLedgerBudgetError, ZERO
from .advance_collection_evidence import fiscal_release_marker, settlement_marker, observe_settlement_pair, native_return_target
from .advance_payment_collection import _amount, _verify_payment_ledger, recorded_posting_date
from .zatca_runtime import ADVANCE_DEDUCTION_TABLE_FIELD


PREFIXES = ('zatca:release:', 'zatca:settlement:')
MONEY = ('debit', 'credit', 'debit_in_account_currency', 'credit_in_account_currency',
    'debit_in_transaction_currency', 'credit_in_transaction_currency')


def _fail(suffix):
    raise AdvanceLedgerBudgetError('receivable_roles_' + suffix)


def _name(value):
    if type(value) is not str or not 0 < len(value) <= 140 or value != value.strip():
        _fail('identity')
    return value


def _flag(value):
    if value is not None and (type(value) not in (int, bool) or value not in (0, 1)):
        _fail('flag')
    return value in (1, True)


def _header(value):
    if type(value) is not dict:
        _fail('header')
    row = _dict(value)
    for field in ('name', 'company', 'customer', 'currency', 'debit_to'):
        _name(row.get(field))
    if type(row.get('docstatus')) is not int or row.get('docstatus') != 1:
        _fail('header_status')
    _flag(row.get('is_return')); _flag(row.get('update_outstanding_for_self'))
    recorded_posting_date(row.get('posting_date'))
    return row


def _physical(row):
    values = tuple(_amount(row.get(field)) for field in MONEY)
    if any(value < 0 for value in values) or any(values[index] and values[index+1] for index in (0, 2, 4)):
        _fail('physical_money')
    return tuple(values[index]-values[index+1] for index in (0, 2, 4))


def _packet(value, *, dimensions, payment_dimensions):
    if type(value) is not dict:
        _fail('packet')
    source, parent, target = (_header(value.get(field)) for field in ('source', 'parent', 'target'))
    if (_flag(source.get('is_return')) or any(
            (row.company, row.customer, row.currency) != (source.company, source.customer, source.currency)
            for row in (parent, target)) or native_return_target(parent) != target.name
            or target.name == source.name or parent.name == source.name
            or target.name != parent.name and _flag(target.get('is_return'))):
        _fail('header_binding')
    detail = value.get('detail') or {}
    detail_name = _name(detail.get('name'))
    if (detail.get('parent'), detail.get('parenttype'), detail.get('parentfield'), detail.get('advance_invoice')) != (
            parent.name, 'Sales Invoice', ADVANCE_DEDUCTION_TABLE_FIELD, source.name):
        _fail('allocation_binding')
    gross, net, vat = (_amount(detail.get(field)) for field in (
        'allocated_total_amount', 'allocated_taxable_amount', 'allocated_tax_amount'))
    direction = -1 if _flag(parent.get('is_return')) else 1
    if gross*direction <= 0 or net*direction < 0 or vat*direction < 0 or net+vat != gross:
        _fail('allocation_money')
    company_currency = _name(value.get('company_currency'))
    accounts = {}
    for label, invoice in (('source_account', source), ('target_account', target)):
        account = value.get(label) or {}
        if (account.get('name'), account.get('company'), account.get('account_type')) != (
                invoice.debit_to, source.company, 'Receivable'):
            _fail('account_binding')
        currency = _name(account.get('account_currency'))
        if currency not in (company_currency, source.currency):
            _fail('account_currency')
        if invoice.debit_to in accounts and accounts[invoice.debit_to] != (currency, 'Receivable'):
            _fail('account_binding')
        accounts[invoice.debit_to] = (currency, 'Receivable')
    markers = {fiscal_release_marker(detail_name): 'fiscal',
        **{settlement_marker(detail_name, kind): 'settlement' for kind in ('cash', 'write_off')}}
    gl, ple = tuple(value.get('gl') or ()), tuple(value.get('ple') or ())
    if not gl or not ple:
        _fail('missing_ledger')
    fiscal = []
    for row in gl:
        if ((row.get('company'), row.get('voucher_type'), row.get('voucher_no'), row.get('party_type'),
                row.get('party'), row.get('transaction_currency'), row.get('is_cancelled')) != (
                parent.company, 'Sales Invoice', parent.name, 'Customer', parent.customer, parent.currency, 0)
                or row.get('voucher_detail_no') not in markers
                or recorded_posting_date(row.get('posting_date')) != recorded_posting_date(parent.posting_date)):
            _fail('ledger_identity')
        base, account, transaction = _physical(row)
        currency = accounts.get(row.get('account'), (None, None))[0]
        if currency is None or currency != row.get('account_currency') or account != (base if currency == company_currency else transaction):
            _fail('ledger_currency')
        if markers[row['voucher_detail_no']] == 'fiscal':
            if (row.get('account'), row.get('against_voucher_type'), row.get('against_voucher')) != (
                    source.debit_to, 'Sales Invoice', source.name) or any(amount*direction > 0 for amount in (base, account, transaction)):
                _fail('fiscal_binding')
            fiscal.append(transaction)
    if not fiscal or sum(fiscal, ZERO) != -gross:
        _fail('fiscal_amount')
    parts = observe_settlement_pair(gl, detail_name=detail_name, voucher_name=parent.name, source=source,
        target_name=target.name, target_account=target.debit_to, company_currency=company_currency,
        dimensions=dimensions, account_currency=lambda name: accounts[name][0])
    if any(amount*direction > 0 for part in parts for row in part.movements for amount in (row.base, row.account, row.transaction)):
        _fail('settlement_direction')
    if -direction*sum((row.transaction for part in parts for row in part.movements), ZERO) > abs(gross):
        _fail('settlement_amount')
    subject = _dict(doctype='Sales Invoice', name=parent.name, company=parent.company, party=parent.customer)
    _verify_payment_ledger(subject, gl, ple, accounts=accounts, dimensions=payment_dimensions, include_posting_date=True)
    roles = {}
    for row in ple:
        name = _name(row.get('name'))
        marker = row.get('voucher_detail_no')
        if name in roles or marker not in markers:
            _fail('payment_identity')
        roles[name] = (markers[marker], row)
    return company_currency, roles


@dataclass(frozen=True, repr=False)
class ReceivableRoleSnapshot:
    """Observed report rows and immutable visible role lookup; no authority."""
    entries: tuple
    roles: object


def observe_receivable_snapshot(entries, packets, *, company_currency, dimensions, payment_dimensions,
        per_company_currency=False):
    """Return roles only for visible rows after complete packet/PLE binding."""
    with localcontext() as context:
        context.prec = 160
        entries = tuple(entries)
        proven = {}
        for packet in packets:
            currency, roles = _packet(packet, dimensions=dimensions, payment_dimensions=payment_dimensions)
            if (not per_company_currency and currency != company_currency) or proven.keys() & roles.keys():
                _fail('snapshot_identity')
            proven.update(roles)
        visible, selected = set(), {}
        identity = ('company', 'account', 'account_currency', 'voucher_type', 'voucher_no', 'party_type', 'party',
            'against_voucher_type', 'against_voucher_no', 'voucher_detail_no', *payment_dimensions)
        for row in entries:
            name = _name(row.get('name'))
            if name in visible:
                _fail('visible_duplicate')
            visible.add(name)
            if name not in proven:
                marker = row.get('voucher_detail_no') or ''
                if type(marker) is not str:
                    _fail('marker')
                if row.get('voucher_type') == 'Sales Invoice' and marker.startswith(PREFIXES):
                    _fail('unbound_marker')
                continue
            role, actual = proven[name]
            if (any((row.get(field) or None) != (actual.get(field) or None) for field in identity)
                    or any(_amount(row.get(field)) != _amount(actual.get(field)) for field in ('amount', 'amount_in_account_currency'))
                    or recorded_posting_date(row.get('posting_date')) != recorded_posting_date(actual.get('posting_date'))):
                _fail('visible_changed')
            selected[name] = role
        return ReceivableRoleSnapshot(tuple(entries), MappingProxyType(selected))
