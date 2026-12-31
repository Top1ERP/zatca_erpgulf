"""Append-only native reconciliation attribution in recorded currency units.

Native reconciliation can rebuild PLE without rewriting original Payment Entry
GL. A proper prefix of saved reference rows must still explain that older GL;
current saved references and complete PLE own the new attribution. This is a
read-only view, not a way to repair arbitrary GL/PLE disagreement or fetch FX.
"""

from collections import defaultdict
from dataclasses import dataclass

from frappe import _dict

from zatca_erpgulf.ksa_compliance.advance_ledger_budget import AdvanceLedgerBudgetError, ZERO
from .advance_payment_collection import _amount, _verify_payment_ledger, recorded_posting_date
from .payment_collection_units import quantity as read_quantity


def _fail(suffix):
    raise AdvanceLedgerBudgetError('advance_reconciliation_'+suffix)


@dataclass(frozen=True, repr=False)
class ReconciledView:
    rows: tuple
    declaration: tuple


def reference_indices(references):
    """Retain native child identity: positive increasing indices may have gaps."""
    previous, result = 0, []
    for row in references:
        value = row.get('idx')
        if type(value) is not int or not previous < value < 10**10:
            _fail('reference')
        result.append(value)
        previous = value
    return tuple(result)


def project(payment, rows, payment_rows, *, source, company_currency, dimensions, payment_dimensions, contract=None):
    """Dispatch the recorded foreign proof or prove same-unit reassignment.

    Missing/unsupported vectors, debit/credit offsets, removed/reordered references
    and separate-account modes retain their existing reader/hold. Matching
    direct receipts return no view and preserve their previous declaration.
    """
    if source.currency != company_currency:
        from .reconciled_foreign_units import project_foreign
        return project_foreign(payment, rows, payment_rows, source=source, company_currency=company_currency,
            dimensions=dimensions, payment_dimensions=payment_dimensions, contract=contract)
    if (payment.get('payment_type') != 'Receive'
            or payment.get('book_advance_payments_in_separate_party_account') not in (None, 0, False)
            or payment.get('paid_from') != source.debit_to
            or payment.get('paid_from_account_currency') != company_currency
            or payment.get('paid_to_account_currency') != company_currency):
        return None
    party = [row for row in rows if row.get('account') == source.debit_to]
    try:
        _verify_payment_ledger(payment, party, payment_rows, account=source.debit_to,
            currency=company_currency, dimensions=payment_dimensions, quantity_reader=read_quantity)
        return None
    except AdvanceLedgerBudgetError as error:
        if error.code != 'advance_payment_ledger_mismatch': raise
    # A different dimension/date with no added allocation is not this native
    # append operation. Preserve the existing strict reader and its diagnostic.
    old_allocated = sum((_amount(row.get('credit'))-_amount(row.get('debit')) for row in party
        if row.get('against_voucher_type') == 'Sales Invoice'), ZERO)
    if _amount(payment.get('total_allocated_amount')) <= old_allocated:
        return None
    parent_dimensions = tuple(payment.get(field) or None for field in dimensions)
    date = recorded_posting_date(payment.get('posting_date'))
    old, gl_totals, ple_totals, origin = defaultdict(lambda: ZERO), ZERO, ZERO, []
    for row in party:
        if (row.get('transaction_currency') != company_currency or row.get('voucher_detail_no')
                or tuple(row.get(field) or None for field in dimensions) != parent_dimensions
                or recorded_posting_date(row.get('posting_date')) != date):
            _fail('origin')
        values = tuple(_amount(row.get(field)) for field in ('debit', 'credit', 'debit_in_account_currency',
            'credit_in_account_currency', 'debit_in_transaction_currency', 'credit_in_transaction_currency'))
        if values[0] or values[2] or values[4] or values[1] < 0 or values[1] != values[3] or values[1] != values[5]:
            _fail('units')
        ref = row.get('against_voucher_type'), row.get('against_voucher')
        if ref == (None, None): ref = ('Payment Entry', payment.name)
        if ref[0] == 'Sales Invoice' and type(ref[1]) is str and ref[1]:
            if values[1]: old[ref[1]] += values[1]
        elif ref != ('Payment Entry', payment.name): _fail('old_reference')
        gl_totals += values[1]
        origin.append((row.get('name'), ref, values, parent_dimensions, date))
    references, running, boundary = payment.get('references') or (), defaultdict(lambda: ZERO), None
    reference_indices(references)
    if not old: boundary = 0
    for index, reference in enumerate(references, 1):
        if (reference.get('reference_doctype') != 'Sales Invoice'
                or type(reference.get('reference_name')) is not str or not reference.get('reference_name')
                or _amount(reference.get('exchange_rate')) != 1 or _amount(reference.get('exchange_gain_loss'))
                or reference.get('advance_voucher_type') or reference.get('advance_voucher_no')):
            _fail('reference')
        amount = _amount(reference.get('allocated_amount'))
        if amount <= 0: _fail('reference')
        running[reference.get('reference_name')] += amount
        if dict(running) == dict(old): boundary = index
    if boundary is None or boundary >= len(references) or sum(running.values(), ZERO) <= sum(old.values(), ZERO):
        _fail('prefix')
    projected, current = [], []
    for row in payment_rows:
        amount, quantity = _amount(row.get('amount')), _amount(row.get('amount_in_account_currency'))
        if (amount > 0 or amount != quantity or row.get('voucher_detail_no')
                or tuple(row.get(field) or None for field in dimensions) != parent_dimensions
                or recorded_posting_date(row.get('posting_date')) != date):
            _fail('current_units')
        ple_totals -= amount
        ref = row.get('against_voucher_type'), row.get('against_voucher_no')
        current.append((row.get('name'), ref, amount, parent_dimensions, date))
        projected.append(_dict(row, against_voucher=ref[1], is_cancelled=0,
            debit=ZERO, credit=-amount, debit_in_account_currency=ZERO, credit_in_account_currency=-amount,
            debit_in_transaction_currency=ZERO, credit_in_transaction_currency=-amount,
            transaction_currency=company_currency))
    if gl_totals != ple_totals: _fail('total')
    view = tuple(row for row in rows if row.get('account') != source.debit_to)+tuple(projected)
    return ReconciledView(view, (boundary, tuple(origin), tuple(current)))


def reconcile_outstanding_shape(runtime, source, shape, *, company_currency, account_currency):
    """Use the same freshly proved attribution for the outstanding comparison.

    Original GL is never retargeted. Only receipts carrying the complete native
    append-prefix proof can replace their old reference subtotal in this local
    comparison. All other voucher keys retain their original strict equality.
    """
    from .advance_payment_collection import read_external_collections
    from .advance_ledger_release import _dimensions
    result = dict(shape)
    observations = read_external_collections(runtime, source, company_currency=company_currency,
        dimensions=_dimensions(runtime), account_currency=account_currency,
        round_account=runtime.get_cached_value('Company', source.company, 'round_off_account'))
    for observation in observations:
        if not any(row[0] == 'native_reconciliation' for row in observation.declaration[2:]):
            continue
        voucher = observation.source_identity[:2]
        result = {key: value for key, value in result.items() if key[:2] != voucher}
        for ledger_key, values in payment_receivable(observation, source).items():
            if ledger_key.account != source.debit_to or ledger_key.currency != account_currency(source.debit_to):
                _fail('outstanding_scope')
            fields = dict(ledger_key.dimensions)
            key = (*voucher, None, *(fields.get(field) for field in ('cost_center', 'project', 'finance_book')))
            previous = result.get(key, (ZERO, ZERO))
            result[key] = (previous[0]+values[0], previous[1]+values[1])
    return {key: values for key, values in result.items() if any(values)}


def payment_receivable(observation, source):
    """Retain raw PE attribution; a proved FX Journal has its own ledger key.

    Funding includes the linked Journal's base correction once. Outstanding
    compares physical voucher keys, so that same correction must stay with its
    actual Journal Entry rather than also appearing under the Payment Entry.
    This removes only evidence already qualified by the current receipt reader.
    """
    result = defaultdict(lambda: (ZERO, ZERO))
    for part in observation.parts:
        for movement in part.movements:
            old = result[movement.key]
            result[movement.key] = (old[0]+movement.base, old[1]+movement.account)
    for declaration in observation.declaration[2:]:
        if declaration[0] != 'exchange': continue
        for exchange in declaration[1]:
            if exchange.invoice != source.name: continue
            correction = exchange.correction
            if correction.key not in result: _fail('outstanding_scope')
            base, account = result[correction.key]
            result[correction.key] = (base-correction.base, account)
    return dict(result)
