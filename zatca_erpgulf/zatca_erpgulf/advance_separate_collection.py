"""Prove a separate advance-account receipt before projecting its cash view.

Actual payable/receivable PLE is checked first, with native signs and distinct
accounts. Every saved reference must own an exact clearing pair. The normalized
ordinary-receipt view is ephemeral: no GL/PLE/reference is inserted or rewritten.
It reuses the ordinary bank/header/funding contract without counting the advance
account's original credit and its invoice clearing as two cash receipts.
"""

from dataclasses import replace
from decimal import localcontext

from frappe import _dict

from zatca_erpgulf.ksa_compliance.advance_ledger_budget import (
    AdvanceLedgerBudgetError, bridge_receivable, require_same_recorded_release, ZERO,
)
from . import payment_collection_units as units
from .advance_payment_collection import (
    HEADER_FIELDS, REFERENCE_FIELDS, _amount, _verify_payment_ledger, observe_payment_collection,
    monetary_identity, recorded_posting_date as _date,
)


def _fail(suffix):
    raise AdvanceLedgerBudgetError('advance_separate_payment_' + suffix)


def _require_direction(row, side, *, quantity_reader=_amount):
    """Reject untoggled/offset money before a signed view could hide it."""
    opposite = 'credit' if side == 'debit' else 'debit'
    for suffix in ('', '_in_account_currency', '_in_transaction_currency'):
        read = quantity_reader if suffix == '_in_account_currency' else _amount
        if read(row.get(side+suffix)) < 0 or read(row.get(opposite+suffix)) != 0:
            _fail('direction')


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
        dimensions, account_currency, bank_account_type, round_account, payment_dimensions, account_type,
        exchange_evidence=(), fee_evidence=None, payment_exchange=None):
    """Normalize independently proved Receive/Pay SalesInvoice clearing pairs.

    Native Customer Pay references have negative allocations. Their own advance
    debit and invoice-clearing debit reverse the Receive directions; the exact
    liability counterpart is still independently proved before normalization.
    This reader does not authorize or submit a Payment Entry.
    """
    from .advance_ledger_release import _movement
    with localcontext() as context:
        context.prec = 160
        mode = payment.get('payment_type')
        if (payment.get('book_advance_payments_in_separate_party_account') not in (1, True)
                or mode not in ('Receive', 'Pay') or payment.get('party_type') != 'Customer'
                or payment.get('party') != source.customer or payment.get('company') != source.company
                or payment.get('doctype') != 'Payment Entry' or payment.get('docstatus') != 1):
            _fail('identity')
        sign = 1 if mode == 'Receive' else -1
        original_side, clearing_side = ('credit', 'debit') if sign == 1 else ('debit', 'credit')
        party_field, bank_field = ('paid_from', 'paid_to') if mode == 'Receive' else ('paid_to', 'paid_from')
        liability = payment.get(party_field)
        currency = account_currency(source.debit_to)
        if (not liability or liability in (source.debit_to, payment.get(bank_field), round_account)
                or account_type(liability) != 'Payable' or account_currency(liability) != currency
                or payment.get(party_field+'_account_currency') != currency):
            _fail('account')
        references, accounts = {}, {liability: (currency, 'Payable')}
        for reference in payment.get('references') or ():
            name, account = reference.get('name'), reference.get('account')
            if (type(name) is not str or not 0 < len(name) <= 140 or name in references
                    or reference.get('reference_doctype') != 'Sales Invoice' or not reference.get('reference_name')
                    or not account or account == liability or account_type(account) != 'Receivable'
                    or account_currency(account) != currency or _amount(reference.get('allocated_amount'))*sign <= 0):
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
            own_leg = account == liability and not detail
            movement = units.nonfunding_leg(row, dimensions) if own_leg else _movement(row, 'receivable', dimensions)
            if not own_leg and movement.account != (movement.base if currency == company_currency else movement.transaction):
                _fail('currency')
            party_rows.append(row)
            if account == liability:
                liability_movements.append(movement)
                if (row.get('against_voucher_type'), row.get('against_voucher')) != ('Payment Entry', payment.name):
                    _fail('liability_reference')
                if not detail:
                    if _date(row.get('posting_date')) != own_date:
                        _fail('date')
                    _require_direction(row, original_side, quantity_reader=units.quantity)
                    own.append(movement)
                    continue
                if detail not in references:
                    _fail('clearing_reference')
                _require_direction(row, clearing_side)
                pairs[detail][1].append(movement)
            else:
                if (detail not in references or account != references[detail].get('account')
                        or (row.get('against_voucher_type'), row.get('against_voucher')) != (
                            'Sales Invoice', references[detail].get('reference_name'))):
                    _fail('clearing_reference')
                _require_direction(row, original_side)
                pairs[detail][0].append(movement)
                view.append(_project_row(row, source))
            if _date(row.get('posting_date')) != _date(references[detail].get('reconcile_effect_on')):
                _fail('date')
        # Native own credit is derived from rounded base minus allocations and
        # non-FX deductions, not always quote minus allocated party quantity.
        # The normalized observer below proves the complete saved header,
        # bank/fee/FX and residual vectors. Do not coerce its scale9 remainder
        # into a fiscal movement or require the older quote-only equation.
        if not own:
            _fail('own_collection')
        for name, reference in references.items():
            original, clearing = pairs[name]
            if not original or not clearing or sum((-sign*movement.account for movement in original), ZERO) != abs(_amount(reference.get('allocated_amount'))):
                _fail('clearing_amount')
            projected = tuple(bridge_receivable(movement, account=reference.get('account'), currency=currency,
                company_currency=company_currency, transaction_currency=source.currency) for movement in clearing)
            require_same_recorded_release(tuple(movement.negate() for movement in original), projected)
        # Compare actual payable signs to actual PLE before making any view. An
        # aggregate customer total could otherwise hide account/reference drift.
        _verify_payment_ledger(payment, party_rows, payment_rows, dimensions=payment_dimensions, accounts=accounts,
            include_posting_date=True, quantity_reader=units.quantity)
        residual = units.combine_nonfunding(liability_movements)
        if any(value*sign > 0 for movement in residual for value in (movement.base, movement.account, movement.transaction)):
            _fail('overdrawn')
        view.extend(_residual_row(payment, source, movement) for movement in residual)
        saved = {field: payment.get(field) for field in (*HEADER_FIELDS, *dimensions, 'doctype', 'name', 'docstatus',
            'company', 'party', 'party_type', 'references', 'deductions', 'taxes', 'difference_amount')}
        normalized = _dict(saved, **{party_field: source.debit_to, 'book_advance_payments_in_separate_party_account': 0})
        normalized_ple = []
        for row in view:
            if row.get('party_type') != 'Customer':
                continue
            normalized_ple.append(_dict(row, docstatus=1, delinked=0, account_type='Receivable',
                against_voucher_no=row.get('against_voucher'),
                amount=_amount(row.get('debit'))-_amount(row.get('credit')),
                amount_in_account_currency=units.quantity(row.get('debit_in_account_currency'))-units.quantity(row.get('credit_in_account_currency'))))
        contract = dict(source=source,
            company_currency=company_currency, dimensions=dimensions, account_currency=account_currency,
            bank_account_type=bank_account_type, round_account=round_account, payment_dimensions=payment_dimensions,
            exchange_evidence=exchange_evidence, fee_evidence=fee_evidence, payment_exchange=payment_exchange)
        retained = _retained_credit(normalized, view, own, pairs, residual, contract=contract)
        observed = observe_payment_collection(normalized, view, normalized_ple,
            **contract, retained_unallocated=retained)
        declaration = ('separate', tuple(payment.get(field) for field in HEADER_FIELDS),
            tuple(tuple(reference.get(field) for field in REFERENCE_FIELDS) for reference in payment.references))
        return replace(observed, declaration=declaration + observed.declaration[2:])


def _retained_credit(payment, view, own, pairs, residual, *, contract):
    """Prove a complete earlier native credit frame before retaining its units.

    Native later reconciliation appends clearing GL/PLE without rebuilding the
    receipt's own credit. Its current header uses a freshly calculated scale9
    remainder. Prove a proper reference-prefix frame with the same ordinary
    observer, then independently check the actual current native header there.
    The historical PLE mirror below is only a monetary shape input; complete
    real current GL/PLE was already checked by the separate-account reader.
    """
    source, company_currency = contract['source'], contract['company_currency']
    sign = 1 if payment.payment_type == 'Receive' else -1
    remaining = -sign*sum((row.account for row in residual), ZERO)
    if remaining == units.quantity(payment.get('unallocated_amount')):
        return None
    if (payment.payment_type != 'Receive' or source.currency == company_currency
            or payment.get('paid_from_account_currency') != source.currency):
        _fail('retained_scope')
    from .reconciled_payment_collection import reference_indices
    from .reconciled_foreign_units import _base_groups
    references = payment.references
    indices = reference_indices(references)
    parent = tuple(payment.get(field) or None for field in contract['dimensions'])
    if any(tuple(row.get(field) or None for field in contract['dimensions']) != parent
            for row in view if row.get('party_type') == 'Customer'):
        _fail('retained_scope')
    # Each child owns its own native rounded base, even when two children name
    # the same invoice. A cent moved between their balanced pairs must hold.
    current_base = {row.name: -sum((leg.base for leg in pairs[row.name][0]), ZERO) for row in references}
    named_children = [dict(reference_name=row.name, allocated_amount=row.allocated_amount) for row in references]
    _base_groups(named_children, current_base, units.rate(payment.source_exchange_rate))
    for boundary in range(len(references)):
        prefix = references[:boundary]
        details = {row.name for row in prefix}
        old_residual = units.combine_nonfunding((*own,
            *(leg for name in details for leg in pairs[name][1])))
        if any(value > 0 for row in old_residual for value in (row.base, row.account, row.transaction)):
            continue
        old_view = [row for row in view if row.get('party_type') != 'Customer'
            or row.get('against_voucher_type') == 'Sales Invoice' and row.get('voucher_detail_no') in details]
        old_view.extend(_residual_row(payment, source, row) for row in old_residual)
        old_header = _dict(payment, references=prefix,
            total_allocated_amount=sum((_amount(row.allocated_amount) for row in prefix), ZERO),
            base_total_allocated_amount=-sum((leg.base for name in details for leg in pairs[name][0]), ZERO),
            unallocated_amount=-sum((row.account for row in old_residual), ZERO))
        old_ple = [_dict(row, docstatus=1, delinked=0, account_type='Receivable',
            against_voucher_no=row.get('against_voucher'),
            amount=_amount(row.get('debit'))-_amount(row.get('credit')),
            amount_in_account_currency=units.quantity(row.get('debit_in_account_currency'))-
                units.quantity(row.get('credit_in_account_currency')))
            for row in old_view if row.get('party_type') == 'Customer']
        old_indices = {str(value) for value in indices[:boundary]}
        old_contract = dict(contract, require_source_reference=False,
            exchange_evidence=tuple(item for item in contract['exchange_evidence'] if item.reference_index in old_indices))
        try:
            observe_payment_collection(old_header, old_view, old_ple, **old_contract)
        except AdvanceLedgerBudgetError:
            continue
        declaration = (boundary, tuple((row.key, row.base, row.account, row.transaction) for row in own),
            tuple((row.key, row.base, row.account, row.transaction) for row in residual), indices)
        return units.RetainedUnallocated(monetary_identity(payment), remaining,
            -sum((row.base for row in residual), ZERO), declaration)
    _fail('retained_origin')
