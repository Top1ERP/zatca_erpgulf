"""Protected exact native record observations for one preparation call.

No rounding, JSON conversion, source repair, hashing, SQL or authorization. The
native Document.as_dict projection covers saved custom fields and v16 children;
Frappe installation/lifecycle correctness is a separate acceptance boundary.
"""

from datetime import date, datetime, time, timedelta
from decimal import Decimal


METADATA = frozenset((
    'owner', 'creation', 'modified', 'modified_by', '_assign', '_comments',
    '_user_tags', '_liked_by', '_seen', '__onload', '__islocal', '__unsaved',
))
INVOICE_OUTPUTS = frozenset((
    'custom_uuid', 'custom_zatca_icv', 'custom_zatca_issuing_unit',
    'custom_zatca_status', 'custom_zatca_full_response',
    'custom_ksa_einvoicing_xml', 'ksa_einv_qr',
))


def freeze_native_value(value):
    """Keep native type/scale/lexical values, including invalid numeric inputs.

    Observing NaN or Infinity must not preempt the existing financial validator
    with a different numeric rule. This routine never serializes to XML/JSON.
    """
    kind = type(value)
    if value is None:
        return ('null',)
    if kind in (bool, str, bytes):
        return (kind.__name__, value)
    if isinstance(value, int):
        # Frappe's docstatus getter replaces int with its DocStatus int wrapper.
        # That normal native read is not a business-data change.
        return ('int', int(value))
    if kind is float:
        return ('float', value.hex())
    if kind is Decimal:
        return ('decimal', value.as_tuple())
    if kind in (datetime, date, time):
        return (kind.__name__, value.isoformat())
    if kind is timedelta:
        return ('timedelta', value.days, value.seconds, value.microseconds)
    if kind in (tuple, list):
        return (kind.__name__, tuple(freeze_native_value(row) for row in value))
    if isinstance(value, dict):
        doctype = value.get('doctype')
        ignored = set(METADATA) if isinstance(doctype, str) else set()
        if doctype in ('Sales Invoice', 'POS Invoice'):
            ignored.update(INVOICE_OUTPUTS)
        if doctype in ('Company', 'ZATCA Multiple Setting'):
            # The existing ICV allocator may bind its counter during preparation.
            ignored.add('custom_zatca_icv_counter')
        if not all(isinstance(key, str) for key in value):
            raise ValueError('issuing_observation_key')
        return ('map', tuple(sorted((key, freeze_native_value(item))
                                    for key, item in value.items() if key not in ignored)))
    converter = getattr(value, 'as_dict', None)
    if callable(converter):
        return native_record_observation(value)
    raise ValueError('issuing_observation_type')


def native_record_observation(document, *, omit_fields=()):
    """Return a protected native projection, or None for a partial test adapter.

    Actual Frappe15/16 documents expose as_dict. Minimal injected adapters keep
    the separately declared scalar/row profile; they are not native site proof.
    """
    converter = getattr(document, 'as_dict', None)
    if not callable(converter):
        return None
    body = converter()
    if not isinstance(body, dict) or body.get('doctype') != document.doctype or body.get('name') != document.name:
        raise ValueError('issuing_observation_identity')
    # Use the native projection only to select fields. Its values may already
    # have passed through Frappe's float/date conversion; read original values
    # through get so high-precision Decimal data is not hidden by observation.
    getter = getattr(document, 'get', None)
    if not callable(getter):
        raise ValueError('issuing_observation_reader')
    return freeze_native_value({name: getter(name) for name in body if name not in omit_fields})


def invoice_source_observation(doc):
    """Observe an invoice's exact owned fields for one execution only.

    This is neither historical custody nor an acceptance/permission token.
    The durable partial financial-v1 schema remains unchanged. Native documents
    retain their complete projection; minimal adapters use the existing bounded
    financial/role/rate profile with identical field order and typed values.
    """
    from .financial_source_observation import HEADER_FIELDS, TABLE_FIELDS
    from zatca_erpgulf.ksa_compliance.component_financials import DECLARATION_FIELDS
    _value = freeze_native_value
    native = native_record_observation(doc)
    if native is not None:
        return native
    values = [(name, _value(doc.get(name))) for name in HEADER_FIELDS]
    for table, fields in TABLE_FIELDS.items():
        rows = doc.get(table)
        if rows is None:
            values.append((table, ('null',)))
        else:
            values.append((table, tuple(tuple(
                (name, _value(row.get(name))) for name in fields
            ) for row in rows)))
    # The durable v1 financial observation retains its existing schema. This
    # execution-local fallback additionally binds explicit component ownership;
    # native documents above already observe every saved child field.
    taxes = doc.get('taxes')
    values.append(('tax_component_declarations', ('null',) if taxes is None else tuple(
        (_value(row.get('name')), tuple(_value(row.get(field)) for field in DECLARATION_FIELDS)) for row in taxes
    )))
    items = doc.get('items')
    values.append(('item_vat_accounts', ('null',) if items is None else tuple(
        (_value(row.get('name')), _value(row.get('custom_zatca_vat_account'))) for row in items
    )))
    values.append(('item_rate_with_margin', ('null',) if items is None else tuple(
        (_value(row.get('name')), _value(row.get('rate_with_margin'))) for row in items
    )))
    # Native v16 item/tax child rows are authoritative, including an empty table.
    details = doc.get('item_wise_tax_details')
    values.append(('item_wise_tax_details', ('null',) if details is None else tuple(
        tuple((name, _value(row.get(name))) for name in
              ('name', 'item_row', 'tax_row', 'rate', 'amount', 'idx'))
        for row in details
    )))
    for name in ('custom_zatca_invoice_type', 'zatca_invoice_type', 'is_cash_or_non_trade_discount'):
        values.append((name, _value(doc.get(name))))
    return tuple(values)
