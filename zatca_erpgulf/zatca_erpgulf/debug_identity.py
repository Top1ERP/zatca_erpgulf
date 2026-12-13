"""Read one native ICV/PIH pair for local Debug; never reserve an issuance.

Borrow the caller's connection without starting, committing or rolling back its
transaction. Existing repository locks/proofs give a coherent pair and fail
NOWAIT on contention. Normal request finalization releases these locks.
The pair is diagnostic input, not a reservation or authority acceptance.
"""

from .api_routing import resolve_api_route
from .dispatch_record_codec import _identifier
from .dispatch_store import DispatchStore, DispatchStoreError, _counter
from .invoice_xml_core import previous_hash_value
from .native_dispatch import owner_key
from .native_provider import _permitted
from .submission_intent import ParentIntent


def read_debug_identity(scope, document):
    """Use retained identity for an issued source, otherwise the active head.

    Unmarked legacy owners keep their original Debug behavior. Missing or
    conflicting native custody must not be interpreted as a fresh ICV1 chain.
    No signing credential/API authorization is required to read this local pair.
    """
    runtime = scope.runtime
    scope.require(scope.company_abbr, document, runtime, purpose='debug')
    marker = scope.owner.values.get('custom_zatca_native_chain')
    source_unit = document.get('custom_zatca_issuing_unit')
    issued = type(source_unit) is str and source_unit.startswith('egs:')
    if marker in (None, '') and not issued:
        return None
    if marker not in (None, ''):
        _identifier(marker)
    source = runtime.get_doc(document.doctype, document.name)
    _permitted(runtime, source, write=True)
    company = runtime.get_doc('Company', source.company)
    _permitted(runtime, company)
    for identity in scope.records:
        _permitted(runtime, runtime.get_doc(*identity))
    # Reuse only storage/connection binding. The ordinary constructor stages
    # an outbox command, which a local Debug read must never create.
    borrowed = ParentIntent.__new__(ParentIntent)
    borrowed.bind_parent(runtime, source.doctype, source.name, intent='manual')
    try:
        repository = DispatchStore(borrowed.database, storage_namespace=borrowed.storage_namespace,
            cipher=borrowed.cipher, owner_check=borrowed.owner_current)
        if issued:
            chain_id = _identifier(source_unit[4:])
            chain = repository.lock_chain_reference(chain_id)
            saved = repository.find_source_issuance(doctype=source.doctype, invoice_name=source.name,
                company=source.company, chain_id=chain_id, invoice_uuid=source.get('custom_uuid'),
                icv=str(source.get('custom_zatca_icv')))
            header, _original = repository.open_issuance(saved['record_id'])
            return header['icv'], previous_hash_value(header['previous_hash'])
        route = resolve_api_route(scope.company.values, 'invoices/reporting/single')
        chain = repository.lock_active_chain(owner_key(scope.owner.doctype, scope.owner.name, route.environment))
        if (chain['record_id'] != marker or chain['seller_tax_id'] != scope.company.get('tax_id')
                or chain['environment'] != route.environment):
            raise DispatchStoreError('debug_native_chain_binding')
        icv = str(_counter(chain['last_icv'], zero=True) + 1)
        if len(icv) > 64:
            raise DispatchStoreError('debug_native_counter_exhausted')
        return icv, previous_hash_value(chain['previous_hash'])
    finally:
        borrowed.closed = True
