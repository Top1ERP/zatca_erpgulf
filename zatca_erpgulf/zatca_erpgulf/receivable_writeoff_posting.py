"""Private native GL distribution seam and materialized write-off proof."""

from copy import deepcopy
from functools import partial
import re

from erpnext.accounts import general_ledger as ledger
from frappe.model import optional_fields

from zatca_erpgulf.ksa_compliance.advance_ledger_budget import AdvanceLedgerBudgetError
from .native_callables import bind_native_callable, bind_native_imports
from . import receivable_writeoff_distribution as distribution
from .receivable_writeoff_vectors import groups, number
from . import receivable_writeoff_admission as admission


TAG = '_zatca_writeoff_distribution_source'


def _metadata(before, children, excluded):
    expected = {key: value for key, value in before.items() if key not in excluded}
    if any({key: value for key, value in row.items() if key not in excluded} != expected for row in children):
        raise AdvanceLedgerBudgetError('receivable_writeoff_distribution_identity')


def _movements(rows):
    return [row for row in rows if any(number(row.get(field)) for field in distribution.MONEY)]


def _tagged(rows, function, reconcile):
    """Native copies carry a temporary server-only source ordinal, then lose it."""
    if any(TAG in row for row in rows):
        raise AdvanceLedgerBudgetError('receivable_writeoff_distribution_tag')
    before = deepcopy(rows)
    result = []
    try:
        for index, row in enumerate(rows): row[TAG] = index
        result = function(rows)
        slices = [[] for _ in before]
        for row in result:
            index = row.get(TAG)
            if type(index) is not int or not 0 <= index < len(before):
                raise AdvanceLedgerBudgetError('receivable_writeoff_distribution_tag')
            slices[index].append(row)
        reconcile(before, slices)
        return result
    finally:
        for row in (*rows, *result): row.pop(TAG, None)


def _historical_metadata(runtime, historical, dimensions):
    if not historical:
        return
    declaration = runtime.qb.DocType('Accounting Dimension')
    records = runtime.qb.from_(declaration).select(declaration.fieldname, declaration.disabled).run(as_dict=True)
    disabled = [row.fieldname for row in records if row.disabled]
    columns = set(runtime.get_meta('GL Entry').get_valid_columns()) | set(optional_fields)
    if any((row.get(field) not in (None, '', 0, False))
            for row in historical for field in disabled):
        raise AdvanceLedgerBudgetError('receivable_writeoff_distribution_disabled_dimension')
    if any(value not in (None, '', 0, False) for row in historical for field, value in row.items() if field not in columns):
        raise AdvanceLedgerBudgetError('receivable_writeoff_distribution_unknown_field')
    active = {row.fieldname for row in records if not row.disabled}
    if active != set(dimensions):
        raise AdvanceLedgerBudgetError('receivable_writeoff_distribution_dimension_cache')


def field_precision(document):
    process = ledger.make_gl_entries.__globals__['process_gl_map']
    scope = process.__globals__['distribute_gl_based_on_cost_center_allocation'].__globals__
    return scope['get_field_precision'](scope['frappe'].get_meta('GL Entry').get_field('debit'),
        currency=document.company_currency)


def invoke(document, native, *, read_stored, cancel=0, adv_adj=0, expected=None, historical=()):
    """Keep native posting/policies; verify exact distributed GL before return."""
    state = {}
    core = ledger.make_gl_entries
    native_process = core.__globals__['process_gl_map']
    native_offsets = core.__globals__['make_acc_dimensions_offsetting_entry']
    native_distribute = native_process.__globals__['distribute_gl_based_on_cost_center_allocation']
    scope = native_distribute.__globals__
    precision = field_precision(document)
    distribution.quantum(precision)
    settings = dict(company_currency=document.company_currency, precision=precision)
    round_off_account, company_currency = scope['frappe'].get_cached_value('Company', document.company,
        ['round_off_account', 'default_currency'])
    if company_currency != document.company_currency:
        raise AdvanceLedgerBudgetError('receivable_writeoff_distribution_company_currency')
    dimensions = tuple(native_process.__globals__['get_accounting_dimensions']())
    if (len(set(dimensions)) != len(dimensions) or
            any(type(name) is not str or re.fullmatch('[a-z][a-z0-9_]{0,139}', name) is None for name in dimensions)):
        raise AdvanceLedgerBudgetError('receivable_writeoff_distribution_dimensions')
    _historical_metadata(scope['frappe'], historical, dimensions)
    physical_dimensions = tuple(dict.fromkeys(('cost_center', 'project', 'voucher_detail_no', *dimensions)))

    def distribute(rows, precision=None, from_repost=False):
        allocations = []
        def allocation(company, posting_date, cost_center):
            result = scope['get_cost_center_allocation_data'](company, posting_date, cost_center)
            allocations.append(deepcopy(result))
            return result
        def reconcile(before, slices):
            excluded = {*distribution.MONEY, 'cost_center', TAG}
            for source, children in zip(before, slices):
                _metadata(source, children, excluded)
            distribution.distribute(before, slices, allocations=allocations, round_field=scope['flt'],
                round_off_account=round_off_account, **settings)
        function = bind_native_callable(native_distribute, get_cost_center_allocation_data=allocation)
        return _movements(_tagged(rows, partial(function, precision=precision, from_repost=from_repost), reconcile))

    def offsets(rows):
        count = len(rows)
        def native_append(rows):
            native_offsets(rows)
            return rows[count:]
        def reconcile(before, slices):
            excluded = {*distribution.MONEY, TAG, 'account', 'account_currency', 'party_type', 'party',
                'against_voucher', 'against_voucher_type', 'remarks'}
            for source, children in zip(before, slices):
                _metadata(source, children, excluded)
            distribution.offsets(before, slices, **settings)
        _tagged(rows, native_append, reconcile)
        rows[:] = _movements(rows)
        admission.accounts(document, rows, scope['frappe'], lock=True)

    def process(rows, *args, **options):
        function = bind_native_callable(native_process,
            distribute_gl_based_on_cost_center_allocation=distribute)
        result = function(rows, *args, **options)
        # A balanced fractional offset may legitimately receive no native unit.
        # Zero movements need no GL row, including when native merge is off.
        result = _movements(result)
        if groups(result) != state['expected']:
            raise AdvanceLedgerBudgetError('receivable_writeoff_distribution_native_amount')
        state['plan'] = deepcopy(result)
        return result

    def checked_core(rows, **options):
        observed = groups(rows)
        state['expected'] = observed if expected is None else expected
        if observed != state['expected']:
            raise AdvanceLedgerBudgetError('receivable_writeoff_repost_amount')
        function = bind_native_callable(core, process_gl_map=process,
            make_acc_dimensions_offsetting_entry=offsets)
        return function(rows, **options)

    function = bind_native_imports(native.__func__, 'erpnext.accounts.general_ledger', make_gl_entries=checked_core)
    result = function(document, cancel=cancel, adv_adj=adv_adj)
    if 'plan' not in state:
        raise AdvanceLedgerBudgetError('receivable_writeoff_distribution_missing')
    actual = read_stored(document)
    if (groups(actual) != state['expected'] or
            groups(actual, dimensions=physical_dimensions) != groups(state['plan'], dimensions=physical_dimensions)):
        raise AdvanceLedgerBudgetError('receivable_writeoff_repost_materialization')
    return result
