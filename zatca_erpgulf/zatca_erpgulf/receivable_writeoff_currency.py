"""Exact recorded carrying vectors for full or partial receivable write-offs.

The effective closing rate is a representation of saved base/account amounts,
not an invoice, market or tax rate. Native rounding must reproduce both recorded
amounts exactly. The transaction vector uses company currency so unlike foreign
quantities or different closing rates cannot be summed as one transaction unit.
"""

from decimal import Decimal, localcontext

from zatca_erpgulf.ksa_compliance.advance_ledger_budget import AdvanceLedgerBudgetError
from .advance_payment_collection import _amount


def is_receivable_writeoff(document):
    return (document.get('write_off_based_on') == 'Accounts Receivable' and
        document.get('voucher_type') == 'Write Off Entry')


def plan(debts, *, round_rate, round_quantity, round_base, quantities=None):
    """Return complete rows only after every native precision check succeeds."""
    result, identities, company_currency = [], set(), None
    if quantities is not None and set(quantities) != {row['name'] for row in debts}:
        raise AdvanceLedgerBudgetError('receivable_writeoff_document_amount')
    with localcontext() as context:
        context.prec = 160
        total = Decimal(0)
        for debt in debts:
            key = (debt['account'], debt['name'], debt['party'], debt['account_currency'])
            owner_currency = debt['company_currency']
            if (any(type(value) is not str or not value for value in (*key, owner_currency)) or
                    key in identities or company_currency not in (None, owner_currency)):
                raise AdvanceLedgerBudgetError('receivable_writeoff_identity')
            company_currency = owner_currency
            identities.add(key)
            base, quantity = _amount(debt['base']), _amount(debt['quantity'])
            if base <= 0 or quantity <= 0:
                raise AdvanceLedgerBudgetError('receivable_writeoff_vector')
            native_quantity = round_quantity(quantity)
            if _amount(native_quantity) != quantity or _amount(round_base(base)) != base:
                raise AdvanceLedgerBudgetError('receivable_writeoff_precision')
            rate = 1 if key[3] == owner_currency else round_rate(base/quantity)
            if (type(rate) is bool or not Decimal(str(rate)).is_finite() or Decimal(str(rate)) <= 0 or
                    _amount(round_base(float(native_quantity)*float(rate))) != base):
                raise AdvanceLedgerBudgetError('receivable_writeoff_rate_precision')
            if quantities is not None:
                requested = _amount(quantities[debt['name']])
                if requested <= 0 or requested > quantity or _amount(round_quantity(requested)) != requested:
                    raise AdvanceLedgerBudgetError('receivable_writeoff_document_amount')
                if requested < quantity:
                    # Preserve the native displayed partial amount: quantity
                    # times the representable current carrying rate. The last
                    # share consumes the exact saved base, never a new FX guess.
                    portion = _amount(round_base(float(requested)*float(rate)))
                    if portion <= 0 or portion >= base:
                        raise AdvanceLedgerBudgetError('receivable_writeoff_partial_precision')
                    base, quantity = portion, requested
                    rate = 1 if key[3] == owner_currency else round_rate(base/quantity)
                    if (not Decimal(str(rate)).is_finite() or Decimal(str(rate)) <= 0 or
                            _amount(round_base(float(quantity)*float(rate))) != base):
                        raise AdvanceLedgerBudgetError('receivable_writeoff_rate_precision')
                native_quantity = round_quantity(quantity)
            result.append(dict(account=key[0], party=key[2], party_type='Customer',
                reference_type='Sales Invoice', reference_name=key[1],
                account_currency=key[3], exchange_rate=rate,
                debit=0, credit=float(base), debit_in_account_currency=0,
                credit_in_account_currency=native_quantity))
            total += base
        if not result:
            return []
        if _amount(round_base(total)) != total:
            raise AdvanceLedgerBudgetError('receivable_writeoff_total_precision')
        result.append(dict(account_currency=company_currency, exchange_rate=1,
            debit=float(total), credit=0, debit_in_account_currency=float(total), credit_in_account_currency=0))
    return result
