"""Read-only saved-map admission and uncached Account/Company custody checks."""

from zatca_erpgulf.ksa_compliance.advance_ledger_budget import AdvanceLedgerBudgetError
from .receivable_writeoff_identity import admit
from .account_master_custody import require_accounts as accounts


def projected(document, runtime):
    """Use the original builder; restore its transient header/party flags."""
    function = getattr(document, '_native_gl_map', None)
    if not callable(function):
        raise AdvanceLedgerBudgetError('receivable_writeoff_repost_native_builder')
    missing = object()
    values = {name: document.get(name, missing) for name in ('transaction_currency', 'transaction_exchange_rate')}
    flags = runtime.flags
    party = flags.get('party_not_required', missing)
    try:
        return function()
    finally:
        for name, value in values.items():
            if value is missing:
                (document if isinstance(document, dict) else document.__dict__).pop(name, None)
            else:
                setattr(document, name, value)
        if party is missing: flags.pop('party_not_required', None)
        else: flags.party_not_required = party


def before_reversal(document, recorded, runtime):
    current = projected(document, runtime)
    admit(recorded, current)
    accounts(document, recorded, runtime, lock=True)
