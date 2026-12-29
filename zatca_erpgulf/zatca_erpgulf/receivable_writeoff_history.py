"""Native write-off cancellation and same-request recorded repost handoff.

Cancellation reverses actual stored GL. Native reversal or pre-delete capture binds its
pre-reversal financial vector to one server request/document and verifies the
new native map and materialized GL. Current invoice debt is never a historical
allocation source. Preview reads have no locks or transaction controls.
"""

from collections import defaultdict
from copy import deepcopy
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation, localcontext

import frappe
from frappe import _
from erpnext.accounts import general_ledger as ledger
from erpnext.accounts.utils import cancel_exchange_gain_loss_journal

from zatca_erpgulf.ksa_compliance.advance_ledger_budget import AdvanceLedgerBudgetError
from .receivable_writeoff_currency import is_receivable_writeoff
from .template_vat_source import fail_declared_vat


KEY = ('company', 'account', 'account_currency', 'party_type', 'party',
    'against_voucher_type', 'against_voucher', 'finance_book')
PAIRS = (('debit', 'credit'), ('debit_in_account_currency', 'credit_in_account_currency'),
    ('debit_in_transaction_currency', 'credit_in_transaction_currency'))
FRAME_KEY = 'zatca_writeoff_repost_frames'
MAX_STORED = Decimal('999999999999.999999999')  # Native DECIMAL(21, 9).
REVIEW = ('Recorded ledger amounts could not be reconciled for this operation. '
    'Review the affected vouchers before retrying.')


@dataclass(frozen=True)
class RepostFrame:
    document: object
    company: str
    name: str
    entries: tuple


def _number(value):
    try:
        if type(value) is bool:
            raise ValueError
        result = Decimal(str(value or 0))
        if (not result.is_finite() or result.copy_abs() > MAX_STORED or
                result.as_tuple().exponent < -9):
            raise ValueError
        return result
    except (ValueError, InvalidOperation):
        raise AdvanceLedgerBudgetError('receivable_writeoff_history_money') from None


def is_repost(document):
    return (is_receivable_writeoff(document) and document.get('docstatus') == 1 and
        bool(getattr(frappe, 'flags', {}).get('through_repost_accounting_ledger')))


def _frames():
    frames = frappe.flags.get(FRAME_KEY)
    if frames is None:
        frames = {}
        frappe.flags[FRAME_KEY] = frames
    if type(frames) is not dict:
        raise AdvanceLedgerBudgetError('receivable_writeoff_repost_invalid_history')
    return frames


def _stored(document, *, lock=False):
    gl = frappe.qb.DocType('GL Entry')
    query = (frappe.qb.from_(gl).select(gl.star).where((gl.voucher_type == 'Journal Entry') &
        (gl.voucher_no == document.name) & (gl.is_cancelled == 0)).orderby(gl.name))
    if lock:
        query = query.for_update()
    rows = query.run(as_dict=True)
    if any(row.company != document.company for row in rows):
        raise AdvanceLedgerBudgetError('receivable_writeoff_history_company')
    return rows


def _groups(rows, *, projected=False):
    """Preserve reference/unit vectors; dimensions remain native redistribution."""
    with localcontext() as context:
        context.prec = 160
        totals, units = defaultdict(lambda: [Decimal(0)] * 3), defaultdict(set)
        for row in rows:
            key = tuple(row.get(field) or None for field in KEY)
            if not all(type(value) is str and value for value in key[:3]):
                raise AdvanceLedgerBudgetError('receivable_writeoff_history_identity')
            # Native builders may calculate an unrounded transaction amount
            # using today's first-row currency. Only stored history owns that
            # unit; compare the native base/account map before restoring it.
            for index, (debit, credit) in enumerate(PAIRS[:2] if projected else PAIRS):
                totals[key][index] += _number(row.get(debit)) - _number(row.get(credit))
            if not projected:
                units[key].add((row.get('transaction_currency'), _number(row.get('transaction_exchange_rate'))))
        result = {}
        for key, values in totals.items():
            if not any(values):
                continue
            if projected:
                result[key] = (tuple(values), None, None)
                continue
            if len(units[key]) != 1:
                raise AdvanceLedgerBudgetError('receivable_writeoff_history_units')
            currency, rate = next(iter(units[key]))
            if type(currency) is not str or not currency or rate <= 0:
                raise AdvanceLedgerBudgetError('receivable_writeoff_history_units')
            result[key] = (tuple(values), currency, rate)
        return result


def _frame(document):
    frame = _frames().get(id(document))
    if (type(frame) is not RepostFrame or frame.document is not document or
            frame.company != document.company or frame.name != document.name):
        raise AdvanceLedgerBudgetError('receivable_writeoff_repost_missing_history')
    return frame


def _capture(document, rows):
    if not rows or not _groups(rows):
        raise AdvanceLedgerBudgetError('receivable_writeoff_repost_missing_history')
    _frames()[id(document)] = RepostFrame(document, document.company, document.name,
        tuple(deepcopy(row) for row in rows))


def capture_before_delete(document):
    """Capture locked actual GL inside the native voucher's transaction."""
    if not is_receivable_writeoff(document):
        return
    try:
        if not is_repost(document):
            raise AdvanceLedgerBudgetError('receivable_writeoff_repost_state')
        _capture(document, _stored(document, lock=True))
    except AdvanceLedgerBudgetError as error:
        fail_declared_vat(frappe, _, 'receivable_writeoff_history', REVIEW, error.code)


def discard_frame(document):
    """Drop only this adapter's request-local references after a finished job."""
    frames = frappe.flags.get(FRAME_KEY)
    if type(frames) is dict:
        frame = frames.get(id(document))
        if type(frame) is RepostFrame and frame.document is document:
            frames.pop(id(document), None)


def bind_gl(document, rows):
    """Read-only preview or a bound post-reversal replay; never current debt."""
    try:
        frame = _frames().get(id(document))
        previous = _frame(document).entries if frame is not None else _stored(document)
        historical, current = _groups(previous), _groups(rows, projected=True)
        if not historical or set(historical) != set(current):
            raise AdvanceLedgerBudgetError('receivable_writeoff_repost_shape')
        if any(historical[key][0][:2] != current[key][0][:2] for key in historical):
            raise AdvanceLedgerBudgetError('receivable_writeoff_repost_amount')
        # Native write-off drafts have one row per reference and one counterleg.
        # Do not invent a distribution for several new rows sharing one key.
        if len(current) != len(rows):
            raise AdvanceLedgerBudgetError('receivable_writeoff_repost_distribution')
        units = {(currency, rate) for values, currency, rate in historical.values()}
        if len(units) != 1:
            raise AdvanceLedgerBudgetError('receivable_writeoff_history_units')
        changed = []
        for row in rows:
            key = tuple(row.get(field) or None for field in KEY)
            values, currency, rate = historical[key]
            changed.append((row, currency, rate, max(values[2], 0), max(-values[2], 0)))
        for row, currency, rate, debit, credit in changed:
            row.update(transaction_currency=currency, transaction_exchange_rate=float(rate),
                debit_in_transaction_currency=float(debit), credit_in_transaction_currency=float(credit))
        document.transaction_currency, rate = next(iter(units))
        document.transaction_exchange_rate = float(rate)
        return rows
    except AdvanceLedgerBudgetError as error:
        fail_declared_vat(frappe, _, 'receivable_writeoff_history', REVIEW, error.code)


def make_gl_entries(document, native, cancel=0, adv_adj=0):
    if not is_receivable_writeoff(document):
        return native(cancel=cancel, adv_adj=adv_adj)
    try:
        if cancel:
            rows = _stored(document, lock=True)
            if is_repost(document):
                _capture(document, rows)
            if rows:
                ledger.make_reverse_gl_entries(gl_entries=rows, adv_adj=adv_adj, update_outstanding='Yes')
            frappe.flags.party_not_required = False
            cancel_exchange_gain_loss_journal(frappe._dict(doctype=document.doctype, name=document.name))
            return None
        if is_repost(document):
            frame = _frame(document)
            expected = _groups(frame.entries)
            result = native(cancel=cancel, adv_adj=adv_adj)
            if _groups(_stored(document)) != expected:
                raise AdvanceLedgerBudgetError('receivable_writeoff_repost_materialization')
            del _frames()[id(document)]
            return result
        return native(cancel=cancel, adv_adj=adv_adj)
    except AdvanceLedgerBudgetError as error:
        fail_declared_vat(frappe, _, 'receivable_writeoff_history', REVIEW, error.code)
