"""Read native rates by physical item and tax account without choosing VAT.

Callers own fiscal roles and monetary reconciliation. In particular, a Tax
account type or a positive rate does not declare VAT ownership. This strict
reader never sums unrelated rates or reads cumulative/item tax amounts. Its
indexes live for one preparation only; it performs no framework or site calls.
The existing permissive legacy tax-detail APIs are deliberately unchanged.
"""

from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
import json
from types import MappingProxyType

NOT_APPLICABLE = 'N/A'


class AccountTaxRateError(ValueError):
    """Stable English code; never include untrusted document payloads."""


def _get(record, key, default=None):
    getter = getattr(record, "get", None)
    if not callable(getter):
        raise AccountTaxRateError("account_rate_shape")
    return getter(key, default)


def _name(value):
    if not isinstance(value, str) or not value:
        raise AccountTaxRateError("account_rate_identity")
    return value


def _rate(value, *, signed=False):
    if isinstance(value, bool):
        raise AccountTaxRateError("account_rate_value")
    try:
        number = Decimal(str(value))
        if number.is_finite() and (signed or number >= 0):
            return number
    except (InvalidOperation, TypeError, ValueError):
        pass
    raise AccountTaxRateError("account_rate_value")


def _unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise AccountTaxRateError("account_rate_duplicate_key")
        result[key] = value
    return result


def _item_map(item):
    raw = _get(item, "item_tax_rate")
    if raw in (None, ""):
        return {}
    if isinstance(raw, str):
        try:
            raw = json.loads(raw, object_pairs_hook=_unique_object)
        except (ValueError, TypeError) as error:
            if isinstance(error, AccountTaxRateError):
                raise
            raise AccountTaxRateError("account_rate_item_map") from None
    if not isinstance(raw, dict):
        raise AccountTaxRateError("account_rate_item_map")
    return raw


def has_item_account_overrides(item):
    """Use the same strict map parser, preserving empty JSON representations."""
    return bool(_item_map(item))


@dataclass(frozen=True)
class ItemAccountRates:
    """An immutable rate projection, not VAT-role or acceptance evidence."""

    source: str
    _rates: object
    _not_applicable: frozenset = frozenset()
    _physical_pairs: frozenset = frozenset()

    def rate(self, item, account):
        key = _name(_get(item, 'name')), _name(account)
        if key in self._not_applicable:
            raise AccountTaxRateError('account_rate_not_applicable')
        try:
            return self._rates[key[0]][key[1]]
        except KeyError:
            raise AccountTaxRateError("account_rate_missing_pair") from None

    def applicable(self, item, account):
        if (_name(_get(item, 'name')), _name(account)) in self._not_applicable:
            return False
        self.rate(item, account)  # Unknown identity still holds; numeric zero applies.
        return True


    def has_physical_pair(self, item, account):
        """Observe pair presence without consuming an unselected Actual rate."""
        return (_name(_get(item, 'name')), _name(account)) in self._physical_pairs


def _pending_details(doc, items, accounts, tax_names):
    """Read native pre-persistence pointers; never persist or copy amounts.

    Native16 clears the physical table during calculation and populates
    temporary rows with the actual item/tax objects. Only explicit preflight
    callers may use this phase. Matching names on copied objects are insufficient.
    Framework insertion assigns child names before its validation hooks run.
    """
    status, updating = _get(doc, 'docstatus'), _get(doc, 'update_item_wise_tax_details')
    if (_get(doc, 'doctype') not in ('Sales Invoice', 'POS Invoice')
            or isinstance(status, bool) or not isinstance(status, int) or status not in (0, 1)
            or not isinstance(updating, (bool, int)) or updating != 1):
        raise AccountTaxRateError('account_rate_v16_empty')
    pending = _get(doc, '_item_wise_tax_details')
    if not isinstance(pending, (list, tuple)) or not pending:
        raise AccountTaxRateError('account_rate_pending_shape')
    result = []
    for row in pending:
        item, tax = _get(row, 'item'), _get(row, 'tax')
        item_name, tax_name = _name(_get(item, 'name')), _name(_get(tax, 'name'))
        account = tax_names.get(tax_name)
        if items.get(item_name) is not item or account is None or accounts[account] is not tax:
            raise AccountTaxRateError('account_rate_pending_reference')
        result.append(dict(item_row=item_name, tax_row=tax_name, rate=_get(row, 'rate')))
    return result


def index_item_account_rates(doc, *, rate_accounts=None, signed_accounts=frozenset(),
        allow_pending_details=False):
    """Bind native rate observations to every current item/account pair.

    v15 follows the controller's per-account item map, then invoice-row rate.
    Do not use item-code aggregated JSON or a singleton-map heuristic.

    A present v16 detail table owns this decision. Require exact physical
    item_row/tax_row references and complete pairs, including explicit zero
    observations for other accounts. An absent pair is distinct applicability
    evidence only when its saved item/account map explicitly declares native
    N/A. It never acquires a numeric rate. Empty, dangling, duplicate or unmarked
    partial tables cannot fall back to stale v15 maps; complete numeric tables
    continue owning their decision without reading stale maps.

    An explicit rate_accounts subset projects only consumed VAT rates. All
    physical identities, duplicate pairs and pair completeness still qualify.
    Unconsumed component rates may be signed/Actual rather than VAT rates;
    they are not returned, converted to zero or exposed as applicability.
    A separately explicit signed_accounts subset permits native allowance
    rates only for those consumed observations; default VAT readers stay strict.

    Explicit preflight may inspect the pending native16 object-pair table only
    while the physical table is empty and the native update flag is active.
    Saved/rendering/issuing readers retain strict physical ownership by default.
    This local projection does not insert child rows or repair partial tables.
    """
    items = {}
    for item in _get(doc, "items", []) or []:
        name = _name(_get(item, "name"))
        if name in items:
            raise AccountTaxRateError("account_rate_duplicate_item")
        items[name] = item
    accounts, tax_names = {}, {}
    for row in _get(doc, "taxes", []) or []:
        account, name = _name(_get(row, "account_head")), _name(_get(row, "name"))
        if account in accounts or name in tax_names:
            raise AccountTaxRateError("account_rate_duplicate_tax")
        accounts[account], tax_names[name] = row, account
    if not items or not accounts:
        raise AccountTaxRateError("account_rate_empty_scope")
    selected = set(accounts) if rate_accounts is None else rate_accounts
    if (not isinstance(selected, (set, frozenset)) or not selected
            or any(not isinstance(account, str) for account in selected)
            or not selected <= set(accounts)):
        raise AccountTaxRateError('account_rate_projection')
    if not isinstance(signed_accounts, (set, frozenset)) or not signed_accounts <= selected:
        raise AccountTaxRateError('account_rate_signed_projection')
    selected, signed_accounts = frozenset(selected), frozenset(signed_accounts)

    result = {name: {} for name in items}
    not_applicable = set()
    physical_pairs = frozenset()
    details = _get(doc, "item_wise_tax_details")
    if details is not None:
        source = "v16-physical-item-tax-pairs"
        if allow_pending_details is True and isinstance(details, (list, tuple)) and not details:
            details = _pending_details(doc, items, accounts, tax_names)
            source = 'v16-pending-object-tax-pairs'
        if not isinstance(details, (list, tuple)) or not details:
            raise AccountTaxRateError("account_rate_v16_empty")
        pairs = set()
        for detail in details:
            item_name, tax_name = _name(_get(detail, "item_row")), _name(_get(detail, "tax_row"))
            if item_name not in items or tax_name not in tax_names:
                raise AccountTaxRateError("account_rate_dangling_reference")
            account = tax_names[tax_name]
            if (item_name, account) in pairs:
                raise AccountTaxRateError("account_rate_duplicate_pair")
            pairs.add((item_name, account))
            if account in selected:
                result[item_name][account] = _rate(_get(detail, "rate"), signed=account in signed_accounts)
        for name, rates in result.items():
            missing = {account for account in accounts if (name, account) not in pairs}
            if not missing:
                continue
            item_map = _item_map(items[name])
            for account in missing:
                if item_map.get(account) != NOT_APPLICABLE:
                    raise AccountTaxRateError('account_rate_missing_pair')
                if account in selected:
                    not_applicable.add((name, account))
        physical_pairs = frozenset(pairs)
        if not_applicable:
            source += '-and-explicit-not-applicable'
    else:
        for name, item in items.items():
            item_map = _item_map(item)
            result[name] = {
                account: _rate(item_map[account] if account in item_map else _get(row, "rate"),
                    signed=account in signed_accounts)
                for account, row in accounts.items() if account in selected
            }
        source = "v15-account-map-or-invoice-rate"
    return ItemAccountRates(source, MappingProxyType({
        name: MappingProxyType(rates) for name, rates in result.items()
    }), frozenset(not_applicable), physical_pairs)
