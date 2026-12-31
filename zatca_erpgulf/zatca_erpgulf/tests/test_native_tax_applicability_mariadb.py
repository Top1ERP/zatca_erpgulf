"""Native16 applicability through real application entries and owned Unix SQL.

Tax-map/calculation/projection bodies and the application financial gate execute.
Framework masters/ORM, synthetic certificates and intercepted replies remain
explicit boundaries. No installed ERP or authority acceptance is claimed.
"""

from decimal import Decimal as D
import inspect

import pytest

from .test_calculation_precision import upstream16
from .test_field_rounding import framework
from .native_tax_applicability_fixture import applicability_case
from .test_canonical_runtime_mariadb import (
    canonical, case, boundary, materials, connections, isolated_server, tables, native_record,
)
from .test_canonical_nonproduction_mariadb import (
    debug_file, legacy_counter_reads, compliance_runtime, run_compliance_button,
)
from .test_legacy_runtime_reuse_mariadb import collection_parent
from .test_financial_runtime_admission_mariadb import pytestmark
from zatca_erpgulf.zatca_erpgulf import (
    native_dispatch, collection_intent, submission_intent_worker, historical_financial_xml,
)
from zatca_erpgulf.zatca_erpgulf.template_vat_source import DeclaredVatError
from zatca_erpgulf.zatca_erpgulf.pos_financial_xml import PosFinancialError


HEADER = ('currency', 'conversion_rate', 'net_total', 'base_net_total', 'total', 'base_total',
    'grand_total', 'base_grand_total', 'total_taxes_and_charges', 'base_total_taxes_and_charges',
    'discount_amount', 'base_discount_amount', 'additional_discount_percentage', 'apply_discount_on',
    'rounded_total', 'base_rounded_total', 'rounding_adjustment', 'base_rounding_adjustment',
    'disable_rounded_total', 'taxes_and_charges', 'custom_zatca_tax_category',
    'custom_exemption_reason_code', 'is_return', 'is_debit_note')


def bind_native(c, monkeypatch, upstream16, *, broken):
    family = 'pos' if c.source.doctype == 'POS Invoice' else 'sales'
    flt = framework(16, upstream16, monkeypatch, 'Commercial Rounding').flt
    computed, records, _ = applicability_case(flt, currency=c.source.currency,
        family=family, rates=(5, 15), discount='net', inclusive=True, quantity=3)
    for field in HEADER:
        if field in vars(computed):
            setattr(c.source, field, computed.get(field))
    for field, dt in (('items', c.source.doctype+' Item'), ('taxes', 'Sales Taxes and Charges'),
                      ('item_wise_tax_details', 'Item Wise Tax Detail')):
        rows = computed.get(field)
        if field == 'item_wise_tax_details':
            # The physical child owns these fields; transient item/tax Python
            # object pointers are not a persisted source or a substitute ID.
            from .test_native_financial_calculation import NativeRecord
            rows = [NativeRecord(**{key: row.get(key) for key in (
                'name', 'item_row', 'tax_row', 'rate', 'amount', 'taxable_amount')}) for row in rows]
        setattr(c.source, field, [native_record(row, dt, parent=c.source, parentfield=field) for row in rows])
    c.source.outstanding_amount = c.source.grand_total
    masters = {}
    for (dt, name), record in records.items():
        if dt == 'Company':
            continue
        record = native_record(record, dt, name=name)
        if dt in ('Account', 'Item Tax Template'):
            record.company = c.company.name
        if record.get('taxes'):
            child = 'Item Tax Template Detail' if dt == 'Item Tax Template' else 'Sales Taxes and Charges'
            record.taxes = [native_record(row, child, parent=record, parentfield='taxes') for row in record.taxes]
        masters[dt, name] = record
    original = c.runtime.get_doc
    def read(dt, name=None, **options):
        if isinstance(dt, str) and isinstance(name, str) and (dt, name) in masters:
            return masters[dt, name]
        return original(dt, name, **options)
    monkeypatch.setattr(c.runtime, 'get_doc', read)
    assert D(str(c.source.net_total)) == 180
    assert D(str(c.source.total_taxes_and_charges)) == 18
    assert D(str(c.source.grand_total)) == 198
    assert len(c.source.item_wise_tax_details) == 2
    if broken:
        c.source.items[0].item_tax_rate = '{}'
    return c


MATRIX = [((route, 'company', 'Live', True), ('invoice-template-15', currency, 16))
    for route in (0, 1) for currency in ('SAR', 'USD')]


@pytest.mark.parametrize(('case', 'canonical'), MATRIX, indirect=True)
@pytest.mark.parametrize('operation', ['ordinary', 'worker'])
@pytest.mark.parametrize('broken', [False, True])
def test_actual_native_omission_admission_precedes_issuance_and_worker_transport(
        canonical, monkeypatch, upstream16, operation, broken):
    c = bind_native(canonical, monkeypatch, upstream16, broken=broken)
    if operation == 'ordinary':
        if broken:
            with pytest.raises((DeclaredVatError, PosFinancialError)):
                c.run()
        else:
            assert c.run()['accepted']
    else:
        c.runtime.flags = {}
        c.no_build = lambda *args: pytest.fail('Unused synthetic worker builder')
        with collection_parent(c, monkeypatch):
            permission = c.runtime.has_permission
            c.runtime.has_permission = lambda dt, action, *, doc, user, raise_exception=True: (
                dt == 'Customer' and action == 'read'
                or permission(dt, action, doc=doc, user=user, raise_exception=raise_exception))
            command = collection_intent.register_native_collection(
                c.runtime.get_doc(c.source.doctype, c.source.name), runtime=c.runtime, translate=str, intent='manual')
            c.database.commit()
            result = submission_intent_worker.run_submission_intent(command['request_id'],
                runtime=c.runtime, translate=str, build=lambda source: c.module._process_submitted_invoice(
                    source, bypass_background_check=True))
            assert result['status'] == ('REVIEW' if broken else 'COMPLETE'), result
    assert c.head() == ('0' if broken else '1')
    assert len(c.requests) == (0 if broken else 1)
    retained = native_dispatch.read_retained_invoice(c.source.doctype, c.source.name, runtime=c.runtime)
    if broken:
        assert retained is None
    else:
        assert retained.accepted and retained.original_xml == c.requests[0][2]
        expected = historical_financial_xml.render_current_financial_xml(c.source, runtime=c.runtime)
        assert historical_financial_xml.compare_financial_xml(retained.original_xml, expected).status in (
            'IDENTICAL', 'VALUE_EQUIVALENT')
    c.b.request.assert_not_called()
    c.source.save.assert_not_called(); c.source.db_set.assert_not_called()


@pytest.mark.parametrize(('case', 'canonical'), MATRIX, indirect=True)
@pytest.mark.parametrize('broken', [False, True])
def test_actual_debug_uses_native_applicability_without_consuming_the_first_icv(
        canonical, monkeypatch, upstream16, broken):
    c = bind_native(canonical, monkeypatch, upstream16, broken=broken)
    legacy_counter_reads(c, monkeypatch)
    module, files = debug_file(c, monkeypatch)
    before = c.runtime.get_doc(c.source.doctype, c.source.name).as_dict()
    commits = c.database.commits
    result = inspect.unwrap(module.debug_call)(c.source.name)
    assert result['status'] == ('error' if broken else 'success'), result
    assert len(files) == (0 if broken else 1)
    if not broken:
        expected = historical_financial_xml.render_current_financial_xml(c.source, runtime=c.runtime)
        assert historical_financial_xml.compare_financial_xml(files[0].content.encode('utf-8'), expected).status in (
            'IDENTICAL', 'VALUE_EQUIVALENT')
    assert c.head() == '0' and not c.requests and c.database.commits == commits
    assert c.runtime.get_doc(c.source.doctype, c.source.name).as_dict() == before
    c.b.request.assert_not_called()


@pytest.mark.parametrize(('case', 'canonical'), [pair for pair in MATRIX if pair[0][0] == 0], indirect=True)
@pytest.mark.parametrize('operation', ['single', 'all'])
@pytest.mark.parametrize('broken', [False, True])
def test_saved_sales_compliance_reuses_native_finance_but_never_production_custody(
        canonical, monkeypatch, upstream16, operation, broken):
    c = bind_native(canonical, monkeypatch, upstream16, broken=broken)
    writes = compliance_runtime(c, monkeypatch)
    before = c.runtime.get_doc(c.source.doctype, c.source.name).as_dict()
    commits = c.database.commits
    result = run_compliance_button(c, operation)
    count = 1 if operation == 'single' else 6
    assert len(result['results']) == count
    assert all(row['status'] == ('FAIL' if broken else 'PASS') for row in result['results']), result
    assert len(c.compliance_requests) == (0 if broken else count)
    # Existing Compliance attempts consume only their dedicated test counter,
    # including a locally rejected attempt. No Production issuance is acquired.
    assert len(writes) == count
    assert [fields['last_issued_icv'] for _, fields in writes] == list(range(1, count+1))
    assert all(not path.exists() for path in c.temporary_paths)
    assert c.head() == '0' and not c.requests and c.database.commits == commits
    assert c.runtime.get_doc(c.source.doctype, c.source.name).as_dict() == before
    c.b.request.assert_not_called()
