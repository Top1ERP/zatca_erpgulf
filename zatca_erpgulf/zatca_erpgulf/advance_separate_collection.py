"""Prove a separate advance-account receipt before projecting its cash view.

Actual payable/receivable PLE is checked first, with native signs and distinct
accounts. Every saved reference must own an exact clearing pair. The normalized
ordinary-receipt view is ephemeral: no GL/PLE/reference is inserted or rewritten.
It reuses the ordinary bank/header/funding contract without counting the advance
account's original credit and its invoice clearing as two cash receipts.
"""

from dataclasses import replace
from datetime import date
from decimal import localcontext

from frappe import _dict

from zatca_erpgulf.ksa_compliance.advance_ledger_budget import (
    AdvanceLedgerBudgetError, bridge_receivable, require_same_recorded_release, ZERO,
)
from .advance_collection_evidence import _combine
from .advance_payment_collection import (
    HEADER_FIELDS, REFERENCE_FIELDS, _amount, _verify_payment_ledger, observe_payment_collection,
)


def _fail(suffix):
    raise AdvanceLedgerBudgetError('advance_separate_payment_' + suffix)


def _date(value):
    if type(value) is date:
        return value
    if type(value) is str:
        try:
            parsed = date.fromisoformat(value)
            if parsed.isoformat() == value:
                return parsed
        except ValueError:
            pass
    _fail('date')


def _project_row(row, source):
    return _dict(dict(row, account=source.debit_to))


def _residual_row(payment, source, movement):
    row = _dict(company=source.company, voucher_type='Payment Entry', voucher_no=payment.name,
        account=source.debit_to, account_currency=movement.key.currency, transaction_currency=source.currency,
        is_cancelled=0, party_type='Customer', party=source.customer,
        against_voucher_type='Payment Entry', against_voucher=payment.name, voucher_detail_no=None,
        **dict(movement.key.dimensions))
    for value, debit, credit in ((movement.base, 'debit', 'credit'),
            (movement.account, 'debit_in_account_currency', 'credit_in_account_currency'),
            (movement.transaction, 'debit_in_transaction_currency', 'credit_in_transaction_currency')):
        row[debit], row[credit] = max(value, ZERO), max(-value, ZERO)
    return row


def observe_separate_payment_collection(payment, rows, payment_rows, *, source, company_currency,
        dimensions, account_currency, bank_account_type, round_account, payment_dimensions, account_type):
    """Normalize only independently proved, recorded Receive/SalesInvoice pairs."""
    from .advance_ledger_release import _movement
    with localcontext() as context:
        context.prec = 160
        if (payment.get('book_advance_payments_in_separate_party_account') not in (1, True)
                or payment.get('payment_type') != 'Receive' or payment.get('party_type') != 'Customer'
                or payment.get('party') != source.customer or payment.get('company') != source.company
                or payment.get('doctype') != 'Payment Entry' or payment.get('docstatus') != 1):
            _fail('identity')
        liability = payment.get('paid_from')
        currency = account_currency(source.debit_to)
        if (not liability or liability in (source.debit_to, payment.get('paid_to'), round_account)
                or account_type(liability) != 'Payable' or account_currency(liability) != currency
                or payment.get('paid_from_account_currency') != currency):
            _fail('account')
        references, accounts = {}, {liability: (currency, 'Payable')}
        for reference in payment.get('references') or ():
            name, account = reference.get('name'), reference.get('account')
            if (type(name) is not str or not 0 < len(name) <= 140 or name in references
                    or reference.get('reference_doctype') != 'Sales Invoice' or not reference.get('reference_name')
                    or not account or account == liability or account_type(account) != 'Receivable'
                    or account_currency(account) != currency or _amount(reference.get('allocated_amount')) <= 0):
                _fail('reference')
            if reference.get('reference_name') == source.name and account != source.debit_to:
                _fail('source_account')
            references[name] = reference
            accounts[account] = (currency, 'Receivable')
            _date(reference.get('reconcile_effect_on'))
        if not references:
            _fail('reference')
        own_date = _date(payment.get('posting_date'))
        pairs = {name: ([], []) for name in references}
        own, party_rows, liability_movements, view = [], [], [], []
        for row in rows:
            account, detail = row.get('account'), row.get('voucher_detail_no')
            if ((row.get('company'), row.get('voucher_type'), row.get('voucher_no'), row.get('is_cancelled'))
                    != (source.company, 'Payment Entry', payment.name, 0)):
                _fail('origin')
            if account not in accounts:
                view.append(row)  # Ordinary observer owns bank/rounding checks.
                continue
            if (row.get('party_type'), row.get('party'), row.get('account_currency'), row.get('transaction_currency')) != (
                    'Customer', source.customer, currency, source.currency):
                _fail('currency')
            movement = _movement(row, 'receivable', dimensions)
            if movement.account != (movement.base if currency == company_currency else movement.transaction):
                _fail('currency')
            party_rows.append(row)
            if account == liability:
                liability_movements.append(movement)
                if (row.get('against_voucher_type'), row.get('against_voucher')) != ('Payment Entry', payment.name):
                    _fail('liability_reference')
                if not detail:
                    if _date(row.get('posting_date')) != own_date:
                        _fail('date')
                    if any(_amount(row.get(field)) for field in ('debit', 'debit_in_account_currency', 'debit_in_transaction_currency')):
                        _fail('direction')
                    own.append(movement)
                    continue
                if detail not in references:
                    _fail('clearing_reference')
                if any(_amount(row.get(field)) for field in ('credit', 'credit_in_account_currency', 'credit_in_transaction_currency')):
                    _fail('direction')
                pairs[detail][1].append(movement)
            else:
                if (detail not in references or account != references[detail].get('account')
                        or (row.get('against_voucher_type'), row.get('against_voucher')) != (
                            'Sales Invoice', references[detail].get('reference_name'))):
                    _fail('clearing_reference')
                if any(_amount(row.get(field)) for field in ('debit', 'debit_in_account_currency', 'debit_in_transaction_currency')):
                    _fail('direction')
                pairs[detail][0].append(movement)
                view.append(_project_row(row, source))
            if _date(row.get('posting_date')) != _date(references[detail].get('reconcile_effect_on')):
                _fail('date')
        if sum((-movement.account for movement in own), ZERO) != _amount(payment.get('paid_amount')):
            _fail('own_collection')
        for name, reference in references.items():
            original, clearing = pairs[name]
            if not original or not clearing or sum((-movement.account for movement in original), ZERO) != _amount(reference.get('allocated_amount')):
                _fail('clearing_amount')
            projected = tuple(bridge_receivable(movement, account=reference.get('account'), currency=currency,
                company_currency=company_currency, transaction_currency=source.currency) for movement in clearing)
            require_same_recorded_release(tuple(movement.negate() for movement in original), projected)
        # Compare actual payable signs to actual PLE before making any view. An
        # aggregate customer total could otherwise hide account/reference drift.
        _verify_payment_ledger(payment, party_rows, payment_rows, dimensions=payment_dimensions, accounts=accounts,
            include_posting_date=True)
        residual = _combine(liability_movements)
        if any(value > 0 for movement in residual for value in (movement.base, movement.account, movement.transaction)):
            _fail('overdrawn')
        view.extend(_residual_row(payment, source, movement) for movement in residual)
        saved = {field: payment.get(field) for field in (*HEADER_FIELDS, 'doctype', 'name', 'docstatus',
            'company', 'party', 'party_type', 'references', 'deductions', 'taxes', 'difference_amount')}
        normalized = _dict(saved, paid_from=source.debit_to, book_advance_payments_in_separate_party_account=0)
        normalized_ple = []
        for row in view:
            if row.get('party_type') != 'Customer':
                continue
            normalized_ple.append(_dict(row, docstatus=1, delinked=0, account_type='Receivable',
                against_voucher_no=row.get('against_voucher'),
                amount=_amount(row.get('debit'))-_amount(row.get('credit')),
                amount_in_account_currency=_amount(row.get('debit_in_account_currency'))-_amount(row.get('credit_in_account_currency'))))
        observed = observe_payment_collection(normalized, view, normalized_ple, source=source,
            company_currency=company_currency, dimensions=dimensions, account_currency=account_currency,
            bank_account_type=bank_account_type, round_account=round_account, payment_dimensions=payment_dimensions)
        declaration = ('separate', tuple(payment.get(field) for field in HEADER_FIELDS),
            tuple(tuple(reference.get(field) for field in REFERENCE_FIELDS) for reference in payment.references))
        return replace(observed, declaration=declaration)
