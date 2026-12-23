"""Bind recorded system FX journals to their receipt reference before funding.

No journal is created/repaired and no FX rate is fetched or calculated. Only
coherent company-currency, base-only exchange journals are accepted. Their
foreign AR quantity is zero; the recorded base correction joins the actual
receipt's AR vector once. Legacy incoherent vectors remain explicit review.
"""

from dataclasses import dataclass
from decimal import localcontext

from frappe import _dict
from frappe.exceptions import DoesNotExistError

from zatca_erpgulf.ksa_compliance.advance_ledger_budget import AdvanceLedgerBudgetError, LedgerMovement, ZERO
from .advance_collection_evidence import _combine
from .advance_payment_collection import _amount, _verify_payment_ledger, recorded_posting_date
from .issuing_reads import read_issuing_doc


@dataclass(frozen=True, repr=False)
class ExchangeObservation:
    journal: str
    payment: str
    reference_index: str
    invoice: str
    correction: LedgerMovement
    declaration: tuple


def _fail(suffix):
    raise AdvanceLedgerBudgetError('advance_exchange_' + suffix)


def _index(value):
    text = str(value)
    if not text.isascii() or not text.isdecimal() or text.startswith('0') or len(text) > 10:
        _fail('reference_index')
    return text


def _document(runtime, name, source):
    try:
        journal = read_issuing_doc(runtime, 'Journal Entry', name, for_update=True)
    except DoesNotExistError:
        _fail('missing')
    if (journal.get('doctype'), journal.get('name'), journal.get('docstatus'), journal.get('company'),
            journal.get('voucher_type'), journal.get('multi_currency'), journal.get('is_system_generated')) != (
            'Journal Entry', name, 1, source.company, 'Exchange Gain Or Loss', 1, 1):
        _fail('identity')
    return journal


def _saved_pair(journal):
    rows = journal.get('accounts') or ()
    party = [row for row in rows if row.get('party_type') == 'Customer' and row.get('reference_type') == 'Sales Invoice']
    counter = [row for row in rows if not row.get('party_type') and not row.get('party') and row.get('reference_type') == 'Payment Entry']
    if len(rows) != 2 or len(party) != 1 or len(counter) != 1:
        _fail('saved_shape')
    return party[0], counter[0]


def exchange_owner(runtime, name, source):
    journal = _document(runtime, name, source)
    _, counter = _saved_pair(journal)
    return counter.get('reference_name')


def _row_key(row, *, saved, journal, dimensions):
    return (row.get('account'), row.get('account_currency'), row.get('party_type') or None, row.get('party') or None,
        row.get('reference_type' if saved else 'against_voucher_type'),
        row.get('reference_name' if saved else 'against_voucher'),
        _index(row.get('reference_detail_no' if saved else 'voucher_detail_no')),
        *((journal.get(field) if saved and field == 'finance_book' else row.get(field)) or None for field in dimensions),
        recorded_posting_date(journal.posting_date if saved else row.get('posting_date')))


def _observe(journal, payment, reference, rows, payment_rows, *, source, company_currency, dimensions,
             payment_dimensions, account_currency):
    from .advance_ledger_release import _movement
    party, counter = _saved_pair(journal)
    index = _index(reference.get('idx'))
    party_field = 'paid_from' if payment.get('payment_type') == 'Receive' else 'paid_to'
    account = reference.get('account') if payment.get('book_advance_payments_in_separate_party_account') in (1, True) else payment.get(party_field)
    if (reference.get('reference_doctype') != 'Sales Invoice'
            or account_currency(account) != source.currency or source.currency == company_currency
            or (party.get('account'), party.get('account_currency'), party.get('party'), party.get('reference_name')) != (
                account, source.currency, source.customer, reference.get('reference_name'))
            or counter.get('account_currency') != company_currency
            or account_currency(counter.get('account')) != company_currency
            or counter.get('reference_name') != payment.name
            or _index(party.get('reference_detail_no')) != index or _index(counter.get('reference_detail_no')) != index):
        _fail('reference_binding')
    difference = _amount(reference.get('exchange_gain_loss'))
    if not difference or _amount(party.get('debit'))-_amount(party.get('credit')) != difference:
        _fail('difference')
    expected = {}
    for saved in (party, counter):
        values = tuple(_amount(saved.get(field)) for field in ('debit', 'credit', 'debit_in_account_currency', 'credit_in_account_currency'))
        if any(value < 0 for value in values) or values[0] and values[1]:
            _fail('money')
        if saved is party:
            if values[2] or values[3]: _fail('foreign_quantity')
        elif values[:2] != values[2:]:
            _fail('legacy_currency')
        key = _row_key(saved, saved=True, journal=journal, dimensions=dimensions)
        expected[key] = values
    if sum(values[0]-values[1] for values in expected.values()) != 0:
        _fail('base_balance')
    actual, party_rows = {}, []
    for row in rows:
        if ((row.get('company'), row.get('voucher_type'), row.get('voucher_no'), row.get('is_cancelled'),
                row.get('transaction_currency')) != (source.company, 'Journal Entry', journal.name, 0, company_currency)
                or _amount(row.get('transaction_exchange_rate')) != 1):
            _fail('ledger_identity')
        values = tuple(_amount(row.get(field)) for field in ('debit', 'credit', 'debit_in_account_currency', 'credit_in_account_currency'))
        if (_amount(row.get('debit_in_transaction_currency')), _amount(row.get('credit_in_transaction_currency'))) != values[:2]:
            _fail('legacy_currency')
        key = _row_key(row, saved=False, journal=journal, dimensions=dimensions)
        if key in actual: _fail('ledger_shape')
        actual[key] = values
        if row.get('party_type'):
            party_rows.append(row)
    if actual != expected or len(party_rows) != 1:
        _fail('ledger_mismatch')
    subject = _dict(doctype='Journal Entry', company=source.company, name=journal.name, party=source.customer)
    _verify_payment_ledger(subject, party_rows, payment_rows, account=account, currency=source.currency,
        dimensions=payment_dimensions, include_posting_date=True)
    raw = _movement(party_rows[0], 'receivable', dimensions)
    correction = LedgerMovement(raw.key, raw.base, ZERO, ZERO)
    declaration = (journal.name, journal.posting_date, tuple(sorted(expected.items(), key=lambda item: str(item[0]))))
    return ExchangeObservation(journal.name, payment.name, index, reference.get('reference_name'), correction, declaration)


def read_exchange_evidence(runtime, payment, *, source, company_currency, dimensions, payment_dimensions,
                           account_currency, required_journals):
    if payment.get('payment_type') not in ('Receive', 'Pay'):
        _fail('payment_mode')
    references = {}
    for reference in payment.get('references') or ():
        if _amount(reference.get('exchange_gain_loss')):
            if payment.get('payment_type') == 'Pay' and _amount(reference.get('allocated_amount')) >= 0:
                # The native Customer Pay invoice reference reverses its credit
                # through a negative allocation. A positive-reference variant
                # needs a separate sign/offset attribution contract.
                _fail('reference_direction')
            key = _index(reference.get('idx'))
            if key in references: _fail('reference_index')
            references[key] = reference
    names = runtime.db.sql('''
        select distinct voucher_no from `tabGL Entry`
         where company=%s and voucher_type='Journal Entry' and is_cancelled=0
           and against_voucher_type='Payment Entry' and against_voucher=%s
         order by voucher_no for update
    ''', [source.company, payment.name], as_dict=True)
    seen, observations, retained = set(), [], set()
    for item in names:
        journal = _document(runtime, item['voucher_no'], source)
        party, counter = _saved_pair(journal)
        index = _index(party.get('reference_detail_no'))
        if index not in references or index in seen:
            _fail('journal_attribution')
        rows = runtime.db.sql("select * from `tabGL Entry` where voucher_type='Journal Entry' and voucher_no=%s and is_cancelled=0 order by name for update",
            [journal.name], as_dict=True)
        payment_rows = runtime.db.sql("select * from `tabPayment Ledger Entry` where voucher_type='Journal Entry' and voucher_no=%s and delinked=0 order by name for update",
            [journal.name], as_dict=True)
        observations.append(_observe(journal, payment, references[index], rows, payment_rows, source=source,
            company_currency=company_currency, dimensions=dimensions, payment_dimensions=payment_dimensions,
            account_currency=account_currency))
        seen.add(index); retained.add(journal.name)
    if seen != set(references) or not set(required_journals) <= retained:
        _fail('missing_journal')
    return tuple(observations)


def apply_exchange_evidence(payment, source, original, evidence):
    """Join base-only correction once; unknown dimension reclassifications hold."""
    with localcontext() as context:
        context.prec = 160
        original = tuple(original)
        keys = {row.key for row in original}
        corrections = []
        for item in evidence:
            if type(item) is not ExchangeObservation or item.payment != payment.name:
                _fail('observation')
            if item.invoice == source.name:
                if item.correction.key not in keys:
                    _fail('dimension_attribution')
                corrections.append(item.correction)
        return _combine((*original, *corrections))
