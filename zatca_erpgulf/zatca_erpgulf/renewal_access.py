"""Current saved renewal authorization shared by review and owned operations.

No transaction, transport or commit is opened here. The caller owns a clean
worker lifetime; permissions precede private pending or candidate custody.
"""

from .dispatch_record_codec import _identifier
from .native_onboarding import native_mode_enabled
from .native_registration import _saved
from .native_renewal import _load_current, NativeRenewalError
from .renewal_exchange import RenewalExchangeStore


def load_saved_renewal(renewal_id, *, runtime, owner):
    _identifier(renewal_id)
    if not native_mode_enabled(runtime):
        raise NativeRenewalError('renewal_response_review_disabled')
    if 'System Manager' not in runtime.get_roles(owner.actor):
        raise NativeRenewalError('renewal_response_review_manager_required')
    rows = owner.database.sql(
        'SELECT old_chain FROM `tabZATCA CSID Renewal` WHERE name=%s',
        (renewal_id,), as_dict=True,
    )
    owner.require_owner()
    if len(rows) != 1:
        raise NativeRenewalError('renewal_response_review_missing')
    binding, _old, _configuration, _expired = _load_current(
        rows[0]['old_chain'], runtime=runtime, owner=owner, inspect_paused=True,
    )
    _saved(runtime, 'ZATCA CSID Renewal', renewal_id, owner.actor)
    links = owner.database.sql(
        'SELECT native_unit_id FROM `tabZATCA Issuing Chain` WHERE name=%s LOCK IN SHARE MODE NOWAIT',
        (binding['old_chain'],), as_dict=True,
    )
    owner.require_owner()
    if len(links) != 1:
        raise NativeRenewalError('renewal_response_unit_locator')
    _saved(runtime, 'ZATCA EGS Unit', _identifier(links[0]['native_unit_id']), owner.actor)
    pointers = owner.database.sql(
        'SELECT candidate_epoch_id,final_attempt FROM `tabZATCA CSID Renewal` WHERE name=%s LOCK IN SHARE MODE NOWAIT',
        (renewal_id,), as_dict=True,
    )
    owner.require_owner()
    if len(pointers) != 1:
        raise NativeRenewalError('renewal_response_epoch_locator')
    if pointers[0]['candidate_epoch_id'] is not None:
        _saved(runtime, 'ZATCA Issuing Chain', _identifier(pointers[0]['candidate_epoch_id']), owner.actor)
    store = RenewalExchangeStore(owner)
    preparation, _material, _pause, _row = store._context(renewal_id, paused_head=True)
    if any(preparation[key] != value for key, value in binding.items()):
        raise NativeRenewalError('renewal_response_review_source_changed')
    company = _saved(runtime, 'Company', binding['company'], owner.actor)
    return binding, company, store, pointers[0]
