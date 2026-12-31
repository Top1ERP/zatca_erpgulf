"""Recorded foreign receipt units across native append-only reconciliation.

Old GL retains its native own credit. Current PLE retains recalculated credit.
Prove both frames with shared receipt arithmetic, without equating their scale9
account totals or repairing either. Only current original AR enters funding.
"""

from collections import defaultdict
from decimal import Decimal, localcontext

from frappe import _dict

from zatca_erpgulf.ksa_compliance.advance_ledger_budget import AdvanceLedgerBudgetError, ZERO
from .advance_payment_collection import (
    HEADER_FIELDS, _amount, _verify_payment_ledger, observe_payment_collection, recorded_posting_date,
)
from . import payment_collection_units as units
from .calculation_rounding import METHODS
from .field_rounding import FieldRoundingError, round_field_value


def _fail(suffix):
    raise AdvanceLedgerBudgetError('advance_reconciliation_foreign_'+suffix)


def _base_groups(references, observed, conversion):
    """One supported kernel must reproduce every recorded invoice group.

    This validates recorded base values. Candidate arithmetic is never emitted
    as a replacement ledger value or used to invent an absent currency vector.
    """
    for major in (15, 16):
        for method in METHODS:
            expected = defaultdict(lambda: ZERO)
            try:
                for row in references:
                    value = round_field_value(float(_amount(row.get('allocated_amount')))*float(conversion),
                        precision=2, method=method, erp_major=major)
                    expected[row.get('reference_name')] += Decimal(str(value))
            except FieldRoundingError:
                continue
            if dict(expected) == dict(observed): return
    _fail('reference_base')


def project_foreign(payment, rows, payment_rows, *, source, company_currency, dimensions,
        payment_dimensions, contract):
    """Validate the old native GL frame and current saved/PLE frame separately."""
    from .reconciled_payment_collection import ReconciledView, reference_indices
    if (payment.get('payment_type') != 'Receive'
            or payment.get('book_advance_payments_in_separate_party_account') not in (None, 0, False)
            or payment.get('paid_from') != source.debit_to
            or payment.get('paid_from_account_currency') != source.currency
            or payment.get('paid_to_account_currency') not in (source.currency, company_currency)):
        return None
    with localcontext() as context:
        context.prec = 160
        party = [row for row in rows if row.get('account') == source.debit_to]
        try:
            _verify_payment_ledger(payment, party, payment_rows, account=source.debit_to,
                currency=source.currency, dimensions=payment_dimensions, quantity_reader=units.quantity)
            return None
        except AdvanceLedgerBudgetError as error:
            if error.code != 'advance_payment_ledger_mismatch': raise
        old_allocated = sum((units.quantity(row.get('credit_in_account_currency'))-
            units.quantity(row.get('debit_in_account_currency')) for row in party
            if row.get('against_voucher_type') == 'Sales Invoice'), ZERO)
        if _amount(payment.get('total_allocated_amount')) <= old_allocated or contract is None:
            return None
        old_qty, old_base = defaultdict(lambda: ZERO), defaultdict(lambda: ZERO)
        own_qty, own_base, transaction, origin, old_ple = ZERO, ZERO, ZERO, [], []
        date = recorded_posting_date(payment.get('posting_date'))
        parent = tuple(payment.get(field) or None for field in dimensions)
        for row in party:
            if (row.get('transaction_currency') != source.currency or row.get('voucher_detail_no')
                    or tuple(row.get(field) or None for field in dimensions) != parent
                    or recorded_posting_date(row.get('posting_date')) != date):
                _fail('origin')
            b, q, t = _amount(row.get('credit')), units.quantity(row.get('credit_in_account_currency')), _amount(row.get('credit_in_transaction_currency'))
            if min(b, q, t) < 0 or any(units.quantity(row.get(field)) for field in
                    ('debit', 'debit_in_account_currency', 'debit_in_transaction_currency')):
                _fail('direction')
            ref = row.get('against_voucher_type'), row.get('against_voucher')
            if ref == (None, None): ref = ('Payment Entry', payment.name)
            if ref[0] == 'Sales Invoice' and type(ref[1]) is str and ref[1]:
                if _amount(q) != t: _fail('invoice_unit')
                if q or b:
                    old_qty[ref[1]] += q
                    old_base[ref[1]] += b
            elif ref == ('Payment Entry', payment.name):
                own_qty += q
                own_base += b
            else: _fail('old_reference')
            transaction += t
            origin.append((row.get('name'), ref, b, q, t, parent, date))
            old_ple.append(_dict(row, docstatus=1, delinked=0, account_type='Receivable',
                against_voucher_type=ref[0], against_voucher_no=ref[1], amount=-b, amount_in_account_currency=-q))
        references = payment.get('references') or ()
        indices = reference_indices(references)
        running, boundary = defaultdict(lambda: ZERO), 0 if not old_qty else None
        for index, row in enumerate(references, 1):
            if (row.get('reference_doctype') != 'Sales Invoice'
                    or type(row.get('reference_name')) is not str or not row.get('reference_name')
                    or row.get('advance_voucher_type') or row.get('advance_voucher_no')):
                _fail('reference')
            units.rate(row.get('exchange_rate'))
            amount = _amount(row.get('allocated_amount'))
            if amount <= 0: _fail('reference')
            running[row.get('reference_name')] += amount
            if dict(running) == dict(old_qty): boundary = index
        if boundary is None or boundary >= len(references): _fail('prefix')
        conversion = units.rate(payment.get('source_exchange_rate'))
        _base_groups(references[:boundary], old_base, conversion)
        old_header = _dict({field: payment.get(field) for field in (*HEADER_FIELDS, 'doctype', 'name',
            'docstatus', 'company', 'party', 'party_type', 'deductions', 'taxes', 'difference_amount',
            'book_advance_payments_in_separate_party_account')}, references=references[:boundary],
            unallocated_amount=own_qty, total_allocated_amount=sum(old_qty.values(), ZERO),
            base_total_allocated_amount=sum(old_base.values(), ZERO))
        old_contract = dict(contract, require_source_reference=False)
        old_indices = {str(value) for value in indices[:boundary]}
        old_contract['exchange_evidence'] = tuple(item for item in contract.get('exchange_evidence', ())
            if item.reference_index in old_indices)
        # This mirror supplies the already observed old GL shape to the shared
        # monetary validator. It is not claimed to be a retained historical PLE.
        # Real current PLE identity was independently checked above.
        observe_payment_collection(old_header, rows, old_ple, **old_contract)
        projected, current, current_base = [], [], defaultdict(lambda: ZERO)
        own_rows, own_b, own_q, allocated_q = [], ZERO, ZERO, ZERO
        total_b = ZERO
        for row in payment_rows:
            b, q = -_amount(row.get('amount')), -units.quantity(row.get('amount_in_account_currency'))
            if (min(b, q) < 0 or row.get('voucher_detail_no')
                    or tuple(row.get(field) or None for field in dimensions) != parent
                    or recorded_posting_date(row.get('posting_date')) != date):
                _fail('current_units')
            total_b += b
            ref = row.get('against_voucher_type'), row.get('against_voucher_no')
            current.append((row.get('name'), ref, b, q, parent, date))
            if ref == ('Payment Entry', payment.name):
                own_rows.append(row); own_b += b; own_q += q
                continue
            if ref[0] != 'Sales Invoice' or type(ref[1]) is not str or not ref[1]: _fail('current_reference')
            t = _amount(q)  # Actual invoice/account unit is the fiscal transaction unit.
            allocated_q += t
            current_base[ref[1]] += b
            projected.append(_view_row(row, b, q, t, source.currency))
        _base_groups(references, current_base, conversion)
        if total_b != sum(old_base.values(), ZERO)+own_base: _fail('base_total')
        own_t = transaction-allocated_q
        if own_t < 0: _fail('transaction_total')
        if own_rows:
            # Retain the old explicit transaction budget. Its remaining amount
            # must reproduce native own-credit rounding from actual current Q;
            # no absent foreign vector or fresh rate is synthesized.
            units.native_value(float(own_q), own_t)
            projected.append(_view_row(own_rows[0], own_b, own_q, own_t, source.currency))
        elif own_t or own_b or own_q: _fail('transaction_total')
        view = tuple(row for row in rows if row.get('account') != source.debit_to)+tuple(projected)
        return ReconciledView(view, (boundary, tuple(origin), tuple(current)))


def _view_row(row, base, quantity, transaction, currency):
    return _dict(row, against_voucher=row.get('against_voucher_no'), is_cancelled=0,
        debit=ZERO, credit=base, debit_in_account_currency=ZERO, credit_in_account_currency=quantity,
        debit_in_transaction_currency=ZERO, credit_in_transaction_currency=transaction, transaction_currency=currency)
