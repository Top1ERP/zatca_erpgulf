"""Recorded own-voucher metadata and complete current reference balances.

The installed QueryPaymentLedger public filter API remains the input contract.
Only proved other-original fiscal/transfer legs leave voucher metadata; every
reference stays in outstanding. Accounts, companies and currencies never merge.
"""

from collections import defaultdict
from datetime import date
from decimal import Decimal, InvalidOperation, localcontext

import frappe
from frappe.query_builder import Case, Criterion, Table
from frappe.query_builder.functions import Max, Sum
from erpnext.accounts.utils import QueryPaymentLedger

from zatca_erpgulf.ksa_compliance.advance_ledger_budget import AdvanceLedgerBudgetError
from .advance_payment_collection import _amount
from .receivable_snapshot import ENTRY_FIELDS, read_receivable_selector_snapshot


def _key(row, reference=False):
    prefix = 'against_' if reference else ''
    result = (row.company, row.account, row.get(prefix+'voucher_type'), row.get(prefix+'voucher_no'),
        row.party_type, row.party, row.account_currency)
    if any(type(value) is not str or not value for value in result):
        raise AdvanceLedgerBudgetError('receivable_selector_identity')
    return result


def _bound(value):
    if type(value) is bool:
        raise AdvanceLedgerBudgetError('receivable_selector_bound')
    if value is None or value == 0:
        return None
    try:
        result = Decimal(str(value))
        if not result.is_finite(): raise ValueError
        return result
    except (ValueError, InvalidOperation):
        raise AdvanceLedgerBudgetError('receivable_selector_bound') from None


def project_voucher_outstandings(entries, roles, *, get_invoices=False, get_payments=False,
        min_outstanding=None, max_outstanding=None, limit=None):
    """Pure projection of the native net-own-voucher convention, not fiscal gross."""
    minimum, maximum = _bound(min_outstanding), _bound(max_outstanding)
    if limit is not None and (type(limit) is not int or limit < 0):
        raise AdvanceLedgerBudgetError('receivable_selector_limit')
    with localcontext() as context:
        context.prec = 160
        own, outstanding, eligible, invoice_dates = {}, defaultdict(lambda: [Decimal(0), Decimal(0)]), defaultdict(Decimal), {}
        for row in entries:
            amount, quantity = _amount(row.amount), _amount(row.amount_in_account_currency)
            ref = _key(row, True)
            if row.selector_reference:
                outstanding[ref][0] += amount
                outstanding[ref][1] += quantity
            if row.selector_limit:
                eligible[ref] += quantity
                if _key(row) == ref and row.posting_date is not None:
                    invoice_dates[ref] = max(invoice_dates.get(ref, date.min), row.posting_date)
            if not row.selector_voucher:
                continue
            key = _key(row)
            if row.name in roles and key != ref:
                continue
            if key not in own:
                own[key] = [row, Decimal(0), Decimal(0)]
            own[key][1] += amount
            own[key][2] += quantity
        allowed = None
        if limit and get_invoices:
            choices = [key for key, quantity in eligible.items() if quantity > 0]
            choices.sort(key=lambda key: (invoice_dates.get(key, date.min), key[3], key))
            if choices: allowed = set(choices[:limit])
        result = []
        for key in sorted(own):
            if allowed is not None and key not in allowed:
                continue
            row, amount, quantity = own[key]
            balance = outstanding.get(key)
            if balance is None:
                if get_invoices or get_payments: continue
                base_due = due = None
            else:
                base_due, due = balance
                if get_invoices and due <= 0 or not get_invoices and get_payments and due >= 0:
                    continue
                if minimum is not None and (due < minimum if minimum > 0 else due > minimum): continue
                if maximum is not None and (due > maximum if maximum > 0 else due < maximum): continue
            result.append(frappe._dict(account=row.account, voucher_type=row.voucher_type, voucher_no=row.voucher_no,
                party_type=row.party_type, party=row.party, posting_date=row.posting_date, due_date=row.due_date,
                currency=row.account_currency, cost_center=row.cost_center, remarks=row.get('remarks'),
                invoice_amount=float(amount), invoice_amount_in_account_currency=float(quantity),
                outstanding=None if base_due is None else float(base_due),
                outstanding_in_account_currency=None if due is None else float(due),
                paid_amount=None if base_due is None else float(amount-base_due),
                paid_amount_in_account_currency=None if due is None else float(quantity-due)))
        return result[:limit] if limit else result


def read_invoice_reference_vectors(names, *, company=None):
    """Shared current Customer base/quantity in separate reference units.

    Callers own candidate visibility and authorization. This read preserves all
    movements against each supplied invoice, including differently named or
    costed receipts; it cannot authorize a posting or repair saved balances.
    """
    if not names:
        return {}
    ple = frappe.qb.DocType('Payment Ledger Entry')
    scope = [ple.party_type == 'Customer', ple.account_type == 'Receivable']
    if company:
        scope.append(ple.company == company)
    rows = RecordedQueryPaymentLedger().get_voucher_outstandings(
        vouchers=[frappe._dict(voucher_type='Sales Invoice', voucher_no=name) for name in sorted(set(names))],
        common_filter=scope)
    result = {}
    for row in rows:
        key = (row.account, row.voucher_no, row.party, row.currency)
        if key in result:
            raise AdvanceLedgerBudgetError('receivable_reference_duplicate')
        result[key] = (row.outstanding, row.outstanding_in_account_currency)
    return result


def read_invoice_reference_balances(names, *, company=None):
    """Compatibility quantity projection of the same recorded read."""
    return {key: value[1] for key, value in read_invoice_reference_vectors(names, company=company).items()}


class RecordedQueryPaymentLedger(QueryPaymentLedger):
    """Use native filter state and one shared read-only role/ledger snapshot."""

    def query_for_outstanding(self):
        required = ('common_filter', 'dimensions_filter', 'voucher_posting_date', 'vouchers', 'voucher_no',
            'get_invoices', 'get_payments', 'min_outstanding', 'max_outstanding', 'limit')
        if any(not hasattr(self, name) for name in required):
            raise AdvanceLedgerBudgetError('receivable_selector_native_contract')
        ple = self.ple
        own, reference = [], []
        if self.vouchers:
            types = {row['voucher_type'] for row in self.vouchers}
            names = {row['voucher_no'] for row in self.vouchers}
            own.extend((ple.voucher_type.isin(types), ple.voucher_no.isin(names)))
            reference.extend((ple.against_voucher_type.isin(types), ple.against_voucher_no.isin(names)))
        if self.voucher_no:
            own.append(ple.voucher_no.like('%'+self.voucher_no+'%'))
            reference.append(ple.against_voucher_no.like('%'+self.voucher_no+'%'))
        exact = getattr(self, 'selector_exact_voucher', None)
        if exact is not None:
            own.extend((ple.voucher_type == exact[0], ple.voucher_no == exact[1]))
            reference.extend((ple.against_voucher_type == exact[0], ple.against_voucher_no == exact[1]))
        scope = tuple(self.dimensions_filter)+tuple(self.voucher_posting_date)
        def selected(conditions):
            return Criterion.all(conditions) if conditions else ple.name.isnotnull()
        # Operational outstanding must retain native common scope. Applying
        # report-only visibility/dimension predicates to receipts could offer a
        # second payment for a debt already settled outside that display scope.
        common = (ple.delinked == 0) & Criterion.all(self.common_filter)
        query = frappe.qb.from_(ple)
        if own or reference:
            query = query.where(selected(own) | selected(reference))
        if self.limit and self.get_invoices:
            if type(self.limit) is not int or self.limit < 0:
                raise AdvanceLedgerBudgetError('receivable_selector_limit')
            # Select reference keys before acquiring raw ledger rows. Limit
            # must not turn a small reconciliation request into an unbounded
            # JSON read, nor discard any payment against the selected keys.
            candidates = (frappe.qb.from_(ple).select(ple.company, ple.account, ple.party_type, ple.party,
                ple.against_voucher_type.as_('voucher_type'), ple.against_voucher_no.as_('voucher_no'),
                ple.account_currency.as_('currency'),
                Max(Case().when((ple.voucher_type == ple.against_voucher_type) &
                    (ple.voucher_no == ple.against_voucher_no), ple.posting_date)).as_('invoice_date'))
                .where(common).where(selected((*scope, *reference)))
                .groupby(ple.company, ple.account, ple.against_voucher_type, ple.against_voucher_no,
                    ple.party_type, ple.party, ple.account_currency)
                .having(Sum(ple.amount_in_account_currency) > 0)
                .orderby(frappe.qb.Field('invoice_date'), ple.against_voucher_no).limit(self.limit))
            own_keys = Table('selector_candidates').as_('selected_own')
            ref_keys = Table('selector_candidates').as_('selected_ref')
            def matches(alias, against=False):
                prefix = 'against_' if against else ''
                return ((ple.company == alias.company) & (ple.account == alias.account) &
                    (ple.party_type == alias.party_type) & (ple.party == alias.party) &
                    (ple.account_currency == alias.currency) &
                    (ple[prefix+'voucher_type'] == alias.voucher_type) & (ple[prefix+'voucher_no'] == alias.voucher_no))
            query = (frappe.qb.with_(candidates, 'selector_candidates').from_(ple)
                .left_join(own_keys).on(matches(own_keys)).left_join(ref_keys).on(matches(ref_keys, True))
                .where(own_keys.voucher_no.isnotnull() | ref_keys.voucher_no.isnotnull()))
            own.append(own_keys.voucher_no.isnotnull())
            reference.append(ref_keys.voucher_no.isnotnull())
        query = (query.select(*(ple[field] for field in ENTRY_FIELDS),
                ple.remarks,
                Case().when(selected((*scope, *own)), 1).else_(0).as_('selector_voucher'),
                Case().when(selected(reference), 1).else_(0).as_('selector_reference'),
                Case().when(selected((*scope, *reference)), 1).else_(0).as_('selector_limit'))
            .where(common)
            .orderby(ple.posting_date, ple.name))
        entries, roles = read_receivable_selector_snapshot(frappe, query, ple=ple)
        self.voucher_outstandings = project_voucher_outstandings(entries, roles,
            get_invoices=self.get_invoices, get_payments=self.get_payments,
            min_outstanding=self.min_outstanding, max_outstanding=self.max_outstanding, limit=self.limit)
