"""Read current original-allocated cash receipts without posting or converting FX.

The caller already holds the original advance lock and owns the transaction.
Saved Payment Entry references, its complete active GL and its active payment
ledger must agree. Only the original's recorded AR vectors enter its funding
pool; other references and unallocated cash never become this advance's cash.
Qualified separate-account receipts use the companion pair-provenance reader.
Declared Dunning fees use their recorded ownership/counterleg reader; other
deductions/taxes remain held. Recorded exchange journals use their own reader.
"""

from collections import defaultdict
from dataclasses import replace
from decimal import localcontext
from datetime import date

from frappe.exceptions import DoesNotExistError

from zatca_erpgulf.ksa_compliance.advance_ledger_budget import (
    AdvanceLedgerBudgetError, SettlementPart, ZERO,
)
from .advance_collection_evidence import CollectionObservation, _combine
from .issuing_reads import read_issuing_doc


HEADER_FIELDS = (
    'payment_type', 'paid_from', 'paid_to', 'paid_from_account_currency',
    'paid_to_account_currency', 'paid_amount', 'received_amount', 'base_paid_amount',
    'base_received_amount', 'total_allocated_amount', 'base_total_allocated_amount',
    'unallocated_amount', 'source_exchange_rate', 'target_exchange_rate',
    'cost_center', 'project', 'finance_book',
    'posting_date',
)
REFERENCE_FIELDS = ('name', 'reference_doctype', 'reference_name', 'allocated_amount',
    'exchange_rate', 'exchange_gain_loss', 'advance_voucher_type', 'advance_voucher_no',
    'account', 'reconcile_effect_on')
PLE_DIMENSIONS = ('cost_center', 'project', 'finance_book')


def monetary_identity(payment):
    """Bind internal unit evidence to this exact saved monetary header."""
    return (tuple(payment.get(field) for field in ('doctype', 'name', 'docstatus',
        'company', 'party_type', 'party')), tuple(payment.get(field) for field in HEADER_FIELDS))


def recorded_posting_date(value):
    if type(value) is date:
        return value
    if type(value) is str:
        try:
            parsed = date.fromisoformat(value)
            if parsed.isoformat() == value:
                return parsed
        except ValueError:
            pass
    _fail('posting_date')


def _fail(suffix):
    raise AdvanceLedgerBudgetError('advance_payment_' + suffix)


def _amount(value):
    from .advance_ledger_release import _money
    if type(value) is bool:
        _fail('money')
    return _money(value)


def _ledger_key(row, *, payment, dimensions=PLE_DIMENSIONS):
    # Native PLE maps an unallocated GL row to the receipt itself. Compare that
    # same reference, not just totals that could hide a reassignment elsewhere.
    reference = (row.get('against_voucher_type'),
        row.get('against_voucher_no' if payment else 'against_voucher'))
    if not any(reference) and not payment:
        reference = ('Payment Entry', row['voucher_no'])
    if not all(reference):
        _fail('ledger_reference')
    return (*reference, row.get('voucher_detail_no') or None,
        *(row.get(field) or None for field in dimensions))


def _verify_payment_ledger(payment, party_rows, payment_rows, *, account=None, currency=None, dimensions,
                           accounts=None, include_posting_date=False, quantity_reader=None):
    accounts = accounts or {account: (currency, 'Receivable')}
    quantity_reader = quantity_reader or _amount
    shapes = []
    for rows, is_payment in ((party_rows, False), (payment_rows, True)):
        shape = defaultdict(lambda: (ZERO, ZERO))
        for row in rows:
            details = accounts.get(row.get('account'))
            if details is None:
                _fail('ledger_identity')
            row_currency, account_type = details
            if ((row.get('company'), row.get('voucher_type'), row.get('voucher_no'),
                    row.get('account_currency'), row.get('party_type'), row.get('party'))
                    != (payment.company, payment.doctype, payment.name, row_currency, 'Customer', payment.party)):
                _fail('ledger_identity')
            if is_payment:
                if (row.get('docstatus'), row.get('account_type'), row.get('delinked')) != (1, account_type, 0):
                    _fail('ledger_identity')
                values = (_amount(row.get('amount')), quantity_reader(row.get('amount_in_account_currency')))
            else:
                values = (_amount(row.get('debit')) - _amount(row.get('credit')),
                    quantity_reader(row.get('debit_in_account_currency')) - quantity_reader(row.get('credit_in_account_currency')))
                if account_type == 'Payable':
                    values = tuple(-value for value in values)
            key = (row.get('account'), *_ledger_key(row, payment=is_payment, dimensions=dimensions))
            if include_posting_date:
                # Date objects from GL and ISO strings from native PLE storage
                # denote the same day. Actual GL dates were already validated.
                key += (str(row.get('posting_date') or ''),)
            shape[key] = tuple(a + b for a, b in zip(shape[key], values))
        shapes.append({key: value for key, value in shape.items() if any(value)})
    if shapes[0] != shapes[1]:
        _fail('ledger_mismatch')


def observe_payment_collection(payment, rows, payment_rows, *, source, company_currency,
                               dimensions, account_currency, bank_account_type, round_account,
                               payment_dimensions=PLE_DIMENSIONS, exchange_evidence=(), fee_evidence=None,
                               payment_exchange=None, require_source_reference=True, retained_unallocated=None):
    """Project a verified ordinary receipt/refund's actual original AR legs.

    This function reads no DB and trusts no display status, linked-receipt field
    or reconstructed exchange rate. It does not authenticate arbitrary inputs.
    A refund has the opposite resource sign; the shared budget later checks that
    net collected cash can still fund all recorded allocations.
    """
    from .advance_ledger_release import _movement
    from . import payment_collection_units as units
    with localcontext() as context:
        context.prec = 160
        if ((payment.get('doctype'), payment.get('docstatus'), payment.get('company'),
                payment.get('party_type'), payment.get('party'))
                != ('Payment Entry', 1, source.company, 'Customer', source.customer)):
            _fail('identity')
        mode = payment.get('payment_type')
        if mode not in ('Receive', 'Pay'):
            _fail('mode')
        if (payment.get('book_advance_payments_in_separate_party_account') not in (None, 0, False)
                or (payment.get('deductions') and fee_evidence is None and payment_exchange is None)
                or payment.get('taxes') or _amount(payment.get('difference_amount'))):
            _fail('accounting_adapter')
        party_field, bank_field = ('paid_from', 'paid_to') if mode == 'Receive' else ('paid_to', 'paid_from')
        account, bank = payment.get(party_field), payment.get(bank_field)
        ar_currency, bank_currency = payment.get(party_field+'_account_currency'), payment.get(bank_field+'_account_currency')
        if (account != source.debit_to or not bank or bank in (account, round_account)
                or bank_account_type not in ('Cash', 'Bank')
                or ar_currency != account_currency(account) or bank_currency != account_currency(bank)
                or ar_currency not in (company_currency, source.currency)
                or bank_currency not in (company_currency, source.currency)):
            _fail('account')
        # These fields are runtime-derived by PaymentEntry, not persisted header
        # fields. Follow its currency precedence using saved account currencies;
        # never call its builder or recompute any monetary amount/rate here.
        transaction_currency = next((payment.get(field+'_account_currency') for field in ('paid_from', 'paid_to')
            if payment.get(field+'_account_currency') != company_currency), company_currency)
        if transaction_currency != source.currency:
            _fail('transaction_currency')
        quantity_reader, fee_accounts = units.quantity, {}
        exchange_accounts = {}
        if payment_exchange is not None:
            from . import advance_payment_exchange as payment_fx
            payment_fx.validate_identity(payment, payment_exchange, source=source)
            exchange_accounts = {payment_exchange.account: payment_exchange.amount}
            if payment_exchange.account in (account, bank, round_account): _fail('exchange_role')
        if fee_evidence is not None:
            from . import advance_dunning_collection as dunning
            dunning.validate_evidence(payment, fee_evidence, source=source)
            if ar_currency != source.currency: _fail('deduction_currency')
            fee_accounts = dict(fee_evidence.accounts)
            if set(fee_accounts).intersection((account, bank, round_account)):
                _fail('deduction_role')
            if set(fee_accounts).intersection(exchange_accounts): _fail('deduction_role_collision')
        expected, declaration, reference_sign = defaultdict(lambda: ZERO), [], None
        for reference in payment.get('references') or ():
            amount = _amount(reference.get('allocated_amount'))
            if (reference.get('reference_doctype') != 'Sales Invoice' or not reference.get('reference_name')
                    or not amount or (mode == 'Receive' and amount < 0)
                    or (_amount(reference.get('exchange_gain_loss')) and not exchange_evidence)
                    or reference.get('advance_voucher_type') or reference.get('advance_voucher_no')):
                _fail('reference')
            sign = 1 if amount > 0 else -1
            if reference_sign is not None and reference_sign != sign:
                # Mixed invoice/credit offsets need attribution of their
                # noncash portion; bank cash alone cannot classify every leg.
                _fail('reference_offset')
            reference_sign = sign
            expected[('Sales Invoice', reference.get('reference_name'))] += abs(amount)
            declaration.append(tuple(reference.get(field) for field in REFERENCE_FIELDS))
        unallocated = quantity_reader(payment.get('unallocated_amount'))
        total_allocated = sum(expected.values(), ZERO)
        if unallocated < 0 or _amount(payment.get('total_allocated_amount')) != total_allocated:
            _fail('allocation_total')
        proof = units.validate_header(payment, source=source, company_currency=company_currency,
            party_currency=ar_currency, bank_currency=bank_currency, total_allocated=total_allocated,
            deduction_total=sum(fee_accounts.values(), ZERO),
            require_native=fee_evidence is not None or retained_unallocated is not None)
        if retained_unallocated is not None:
            proof = units.bind_retained_unallocated(proof, retained_unallocated, owner=monetary_identity(payment))
            unallocated = proof.quantity
        if unallocated or proof.base:
            expected[('Payment Entry', payment.name)] += unallocated
        if require_source_reference and ('Sales Invoice', source.name) not in expected:
            _fail('source_reference')
        sign = 1 if mode == 'Receive' else -1
        bank_amount_field = 'received_amount' if mode == 'Receive' else 'paid_amount'
        if payment_exchange is None and _amount(payment.get('base_paid_amount')) != _amount(payment.get('base_received_amount')):
            # Ordinary cash with no taxes/deductions cannot conceal a base
            # difference by mislabelling an exchange/deduction as Round Off.
            _fail('base_total')
        observed, allocated_base, observed_own_base, observed_own_transaction = defaultdict(lambda: ZERO), ZERO, ZERO, ZERO
        observed_fees = defaultdict(lambda: (ZERO, ZERO))
        observed_exchange = defaultdict(lambda: (ZERO, ZERO))
        party_rows, original, bank_rows = [], [], []
        all_movements = []
        for row in rows:
            native_base_round = (row.get('account') == round_account
                and row.get('transaction_currency') in (None, '', company_currency)
                and not _amount(row.get('debit_in_transaction_currency'))
                and not _amount(row.get('credit_in_transaction_currency')))
            if ((row.get('company'), row.get('voucher_type'), row.get('voucher_no'),
                    row.get('is_cancelled')) != (source.company, 'Payment Entry', payment.name, 0)
                    or row.get('transaction_currency') != source.currency and not native_base_round):
                _fail('origin')
            reference = _ledger_key(row, payment=False)[:2] if row.get('account') == account else None
            own = reference == ('Payment Entry', payment.name)
            native_counter = own or row.get('account') == bank
            for field in ('debit', 'credit', 'debit_in_account_currency', 'credit_in_account_currency',
                    'debit_in_transaction_currency', 'credit_in_transaction_currency'):
                read = quantity_reader if native_counter and field.endswith('_in_account_currency') else _amount
                if read(row.get(field)) < 0:
                    _fail('money')
            movement = units.nonfunding_leg(row, dimensions) if native_counter else _movement(row, 'receivable', dimensions)
            if (movement.key.currency not in (company_currency, source.currency) or (not native_counter and
                    movement.account != (movement.base if movement.key.currency == company_currency else movement.transaction))):
                _fail('currency')
            all_movements.append(movement)
            if row.get('account') == account:
                if (row.get('party_type'), row.get('party'), row.get('account_currency')) != ('Customer', source.customer, ar_currency):
                    _fail('party')
                if any(value*sign > 0 for value in (movement.base, movement.account, movement.transaction)):
                    _fail('direction')
                observed[reference] -= movement.account*sign
                if reference[0] == 'Sales Invoice':
                    allocated_base -= movement.base*sign
                elif own:
                    observed_own_base -= movement.base*sign
                    observed_own_transaction -= movement.transaction*sign
                party_rows.append(row)
                if reference == ('Sales Invoice', source.name):
                    original.append(movement)
            else:
                if row.get('party') or row.get('party_type') or row.get('against_voucher') or row.get('against_voucher_type'):
                    _fail('counterparty')
                if row.get('account') == bank:
                    if row.get('account_currency') != bank_currency or any(value*sign < 0 for value in (
                            movement.base, movement.account, movement.transaction)):
                        _fail('bank')
                    bank_rows.append(movement)
                elif row.get('account') in fee_accounts:
                    if row.get('account_currency') != company_currency or any(value*sign > 0 for value in (
                            movement.base, movement.account, movement.transaction)):
                        _fail('deduction_role')
                    old = observed_fees[row['account']]
                    observed_fees[row['account']] = (old[0]+movement.base, old[1]+movement.transaction)
                elif row.get('account') in exchange_accounts:
                    if row.get('account_currency') != company_currency:
                        _fail('exchange_role')
                    expected_side = 1 if payment_exchange.amount > 0 else -1
                    if any(value*expected_side < 0 for value in (movement.base, movement.account, movement.transaction)):
                        _fail('exchange_role')
                    old = observed_exchange[row['account']]
                    observed_exchange[row['account']] = (old[0]+movement.base, old[1]+movement.transaction)
                elif not (row.get('account') == round_account and row.get('account_currency') == company_currency
                        and not movement.transaction):
                    _fail('accounting_adapter')
        if dict(observed) != dict(expected) or allocated_base != _amount(payment.get('base_total_allocated_amount')):
            _fail('reference_ledger')
        if fee_evidence is not None:
            transaction_rate = payment.get('source_exchange_rate' if payment.get('paid_from_account_currency') == source.currency
                else 'target_exchange_rate')
            dunning.validate_fee_vectors(fee_evidence, observed_fees, transaction_rate)
        if payment_exchange is not None:
            payment_fx.validate_vectors(payment_exchange, observed_exchange, units.transaction_rate(payment, source.currency))
        units.validate_counters(payment, proof, source=source, bank_currency=bank_currency, party_currency=ar_currency,
            own_base=observed_own_base, own_transaction=observed_own_transaction,
            bank_transaction=sum((row.transaction for row in bank_rows), ZERO)*sign)
        if (sum((row.base for row in bank_rows), ZERO) != _amount(payment.get('base_'+bank_amount_field))*sign
                or sum((row.account for row in bank_rows), ZERO) != quantity_reader(payment.get(bank_amount_field))*sign):
            _fail('bank')
        if any(sum((getattr(row, field) for row in all_movements), ZERO) for field in ('base', 'transaction')):
            _fail('unbalanced')
        _verify_payment_ledger(payment, party_rows, payment_rows, account=account, currency=ar_currency,
            dimensions=payment_dimensions, quantity_reader=quantity_reader)
        if exchange_evidence:
            from .advance_exchange_collection import apply_exchange_evidence
            original = apply_exchange_evidence(payment, source, original, exchange_evidence)
        observed_declaration = (tuple(payment.get(field) for field in HEADER_FIELDS), tuple(declaration))
        if exchange_evidence:
            observed_declaration += (('exchange', exchange_evidence),)
        if fee_evidence is not None:
            observed_declaration += (('dunning_fees', fee_evidence.declaration),)
        if payment_exchange is not None:
            observed_declaration += (('payment_exchange', payment_exchange.declaration),)
        if retained_unallocated is not None:
            observed_declaration += (('separate_retained_units', retained_unallocated.declaration),)
        return CollectionObservation(('Payment Entry', payment.name, source.company, source.customer,
            source.currency, source.name), False,
            observed_declaration,
            (SettlementPart('cash', _combine(original)),), ())


def read_external_collections(runtime, source, *, company_currency, dimensions, account_currency, round_account):
    """Lock discovery, saved receipts/children, complete GL and active PLE.

    Empty results perform no new document or ledger lookup. Never filter by the
    receipt's saved status in SQL: a cancelled/missing receipt with active GL is
    inconsistent evidence and must hold rather than vanish from the budget.
    """
    external = runtime.db.sql('''
        select distinct voucher_type, voucher_no from `tabGL Entry`
         where company=%s and voucher_type!='Sales Invoice' and is_cancelled=0
           and account=%s and party_type='Customer' and party=%s
           and against_voucher_type='Sales Invoice' and against_voucher=%s
           and (coalesce(debit,0)!=0 or coalesce(credit,0)!=0
             or coalesce(debit_in_account_currency,0)!=0 or coalesce(credit_in_account_currency,0)!=0
             or coalesce(debit_in_transaction_currency,0)!=0 or coalesce(credit_in_transaction_currency,0)!=0)
         order by voucher_type, voucher_no for update
    ''', [source.company, source.debit_to, source.customer, source.name], as_dict=True)
    current = runtime.db.sql('''
        select distinct voucher_type, voucher_no from `tabPayment Ledger Entry`
         where company=%s and voucher_type!='Sales Invoice' and delinked=0
           and account=%s and party_type='Customer' and party=%s
           and against_voucher_type='Sales Invoice' and against_voucher_no=%s
           and (coalesce(amount,0)!=0 or coalesce(amount_in_account_currency,0)!=0)
         order by voucher_type, voucher_no for update
    ''', [source.company, source.debit_to, source.customer, source.name], as_dict=True)
    discovered = {(row.get('voucher_type'), row.get('voucher_no')): row for row in (*external, *current)}
    if any(type(value) is not str or not value for identity in discovered for value in identity):
        _fail('discovery_identity')
    external = [discovered[identity] for identity in sorted(discovered)]
    payment_names = {row.get('voucher_no') for row in external if row.get('voucher_type') == 'Payment Entry'}
    required_journals = {name: set() for name in payment_names}
    for row in external:
        if row.get('voucher_type') == 'Journal Entry':
            from .advance_exchange_collection import exchange_owner
            owner = exchange_owner(runtime, row.get('voucher_no'), source)
            if owner not in payment_names:
                _fail('exchange_orphan')
            required_journals[owner].add(row['voucher_no'])
        elif row.get('voucher_type') != 'Payment Entry':
            raise AdvanceLedgerBudgetError('advance_settlement_external_collection')
    result = []
    for name in sorted(payment_names):
        try:
            payment = read_issuing_doc(runtime, 'Payment Entry', name, for_update=True)
        except DoesNotExistError:
            _fail('missing')
        if payment.name != name:
            _fail('identity')
        rows = runtime.db.sql('''
            select * from `tabGL Entry` where voucher_type='Payment Entry' and voucher_no=%s
               and is_cancelled=0 order by name for update
        ''', [name], as_dict=True)
        payment_rows = runtime.db.sql('''
            select * from `tabPayment Ledger Entry` where voucher_type='Payment Entry' and voucher_no=%s
               and delinked=0 order by name for update
        ''', [name], as_dict=True)
        bank = payment.get('paid_to' if payment.get('payment_type') == 'Receive' else 'paid_from')
        payment_meta = runtime.get_meta('Payment Ledger Entry')
        shared_dimensions = tuple(field for field in dimensions
            if field in PLE_DIMENSIONS or payment_meta.has_field(field))
        exchange_evidence = ()
        if required_journals[name] or any(_amount(row.get('exchange_gain_loss')) for row in payment.get('references') or ()):
            from .advance_exchange_collection import read_exchange_evidence
            exchange_evidence = read_exchange_evidence(runtime, payment, source=source,
                company_currency=company_currency, dimensions=dimensions, payment_dimensions=shared_dimensions,
                account_currency=account_currency, required_journals=required_journals[name])
        observer = observe_payment_collection
        contract = dict(source=source, company_currency=company_currency, dimensions=dimensions,
            account_currency=account_currency, bank_account_type=runtime.get_cached_value('Account', bank, 'account_type'),
            round_account=round_account, payment_dimensions=shared_dimensions, exchange_evidence=exchange_evidence)
        payment_fx = None
        from . import advance_payment_exchange as payment_exchange
        if any(payment_exchange.flagged(row) for row in payment.get('deductions') or ()):
            payment_fx = payment_exchange.read_evidence(runtime, payment, source=source, company_currency=company_currency)
            contract['payment_exchange'] = payment_fx
        if any(row.get(field) for row in payment.get('deductions') or () for field in ('dunning', 'custom_zatca_dunning')):
            from .advance_dunning_collection import read_fee_evidence
            contract['fee_evidence'] = read_fee_evidence(runtime, payment, source=source, company_currency=company_currency,
                excluded_rows=() if payment_fx is None else (payment_fx.row,))
        elif payment_fx is not None and any(_amount(row.get('amount')) for row in payment.get('deductions') or () if row is not payment_fx.row):
            _fail('accounting_adapter')
        if payment.get('book_advance_payments_in_separate_party_account') in (1, True):
            from .advance_separate_collection import observe_separate_payment_collection
            observer = observe_separate_payment_collection
            contract['account_type'] = lambda name: runtime.get_cached_value('Account', name, 'account_type')
        from .reconciled_payment_collection import project
        view = project(payment, rows, payment_rows, source=source, company_currency=company_currency,
            dimensions=dimensions, payment_dimensions=shared_dimensions, contract=contract)
        observed = observer(payment, rows if view is None else view.rows, payment_rows, **contract)
        if view is not None:
            observed = replace(observed, declaration=observed.declaration+(('native_reconciliation', view.declaration),))
        result.append(observed)
    return tuple(result)
