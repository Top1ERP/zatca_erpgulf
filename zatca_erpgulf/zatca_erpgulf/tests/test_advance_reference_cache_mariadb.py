"""Reference cache binding with authentic local custody and private SQL only.

HTTP/CA replies remain synthetic. No installed site, authority API, schema or
customer record is touched; the mandatory guard owns every Unix SQL connection.
"""

from decimal import Decimal as D
import hashlib
from types import SimpleNamespace
import pytest

from .test_calculation_precision import upstream16
from .test_field_rounding import framework
from .native_component_allocation_fixture import allocated_case
from .native_financial_runtime_fixture import bind_financial
from .test_canonical_runtime_mariadb import (
    canonical, case, boundary, materials, connections, isolated_server, tables,
)
from .test_component_financial_runtime_mariadb import MATRIX, exercise_component_runtime
from .test_financial_runtime_admission_mariadb import pytestmark
from zatca_erpgulf.zatca_erpgulf import native_dispatch, advance_reference_source
from zatca_erpgulf.zatca_erpgulf.financial_xml_validation import FinancialXMLValidationError


@pytest.mark.parametrize('case', [(0, owner, 'Live', b2c) for owner in ('company', 'device', 'linked')
    for b2c in (False, True)], indirect=True)
@pytest.mark.parametrize('canonical', [('item-template-mixed-rates', currency, major)
    for currency in ('SAR', 'USD') for major in (15, 16)], indirect=True)
@pytest.mark.parametrize('change', ['net', 'role', 'item', 'clock', 'unchanged', 'masters'])
def test_cached_authentic_original_keeps_groups_but_rejects_invoice_owned_drift(canonical, change):
    c = canonical
    c.source.is_advance_payment, c.source.is_return = 1, 0
    c.source.custom_zatca_advance_deduction_details = []
    assert c.run()['accepted']
    original = native_dispatch.read_retained_invoice(c.source.doctype, c.source.name, runtime=c.runtime)
    doc = c.runtime.get_doc(c.source.doctype, c.source.name)
    scope = SimpleNamespace(runtime=c.runtime, company=c.company, reference_sources={},
        require_runtime=lambda supplied: supplied is c.runtime)
    value = advance_reference_source.resolve_reference_source(scope, doc)
    assert value.file_sha256 == hashlib.sha256(original.original_xml).hexdigest()
    if change == 'net': doc.net_total = D(str(doc.net_total))+D('.01')
    if change == 'role': doc.taxes[0].custom_zatca_component_role = 'VAT'
    if change == 'item': doc.items[0].net_amount = D(str(doc.items[0].net_amount))+D('.01')
    if change == 'clock':
        changed_clock = '11:00:00'
        assert doc.posting_time != changed_clock
        doc.posting_time = changed_clock
    if change == 'masters':
        template = c.runtime.get_doc('Item Tax Template', doc.items[0].item_tax_template)
        template.custom_zatca_tax_category = 'Exempted'
        template.custom_exemption_reason_code = 'VATEX-SA-29'
        for tax in template.taxes: tax.tax_rate = 0
    if change in ('unchanged', 'masters'):
        assert advance_reference_source.resolve_reference_source(scope, doc) is value
    else:
        with pytest.raises(FinancialXMLValidationError, match='financial_reference_original_changed'):
            advance_reference_source.resolve_reference_source(scope, doc)
    retained = native_dispatch.read_retained_invoice(c.source.doctype, c.source.name, runtime=c.runtime)
    assert retained.original_xml == original.original_xml
    assert c.head() == '1' and len(c.requests) == 1
    c.b.request.assert_not_called()


@pytest.mark.parametrize(('case', 'canonical', 'operation'), MATRIX, indirect=['case', 'canonical'])
@pytest.mark.parametrize('role', ['Charge', 'Allowance'])
def test_reference_observation_does_not_enable_initial_component_advance_issuance(
        canonical, monkeypatch, upstream16, request, operation, role):
    c = canonical
    major = request.node.callspec.params['canonical'][2]
    flt = framework(major, upstream16, monkeypatch, 'Commercial Rounding').flt
    doc, records, _ = allocated_case(major, flt, currency=c.source.currency,
        family='pos' if c.source.doctype == 'POS Invoice' else 'sales', role=role)
    bind_financial(c, monkeypatch, doc, records)
    c.source.is_advance_payment = 1
    exercise_component_runtime(c, monkeypatch, operation=operation, fault='initial-advance',
        assert_content=lambda content: pytest.fail('Unqualified initial component advance emitted'))
