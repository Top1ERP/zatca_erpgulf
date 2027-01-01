"""Original declared-component advance groups without current-master history.

These are synthetic original observations, not accepted or signed invoices.
Initial issuance/accounting guards remain independently mandatory.
"""

from decimal import Decimal as D, localcontext
from types import SimpleNamespace
from lxml import etree
import pytest

from .test_calculation_precision import upstream16
from .test_field_rounding import framework
from .native_component_allocation_fixture import allocated_case
from .test_baseline_tax_compatibility import MODULES, fixture_data, input_snapshot
from .test_advance_reference import sample, SELLER, UUID, INVOICE_ID
from .test_nonproduction_isolation import Document
from zatca_erpgulf.ksa_compliance.tax_components import TaxComponentError, observe_fiscal_component_totals
from zatca_erpgulf.zatca_erpgulf import historical_financial_xml
from zatca_erpgulf.zatca_erpgulf import advance_reference_source as reference
from zatca_erpgulf.zatca_erpgulf import financial_xml_validation as financial
from zatca_erpgulf.zatca_erpgulf.artifact_evidence import NS


def observed_original(doc, runtime):
    """Append real current financial sections to explicit synthetic metadata.

    The advance marker is set only after rendering, so this observation cannot
    enable the guarded initial-advance builder or pretend to be issued custody.
    """
    doc.name, doc.custom_uuid, doc.customer = INVOICE_ID, UUID, 'CUSTOMER'
    doc.posting_date, doc.posting_time = '2026-09-27', '09:05:42'
    content = historical_financial_xml.render_current_financial_xml(doc, runtime=runtime)
    root = sample(invoice_id=doc.name, clock='09:05:42+03:00')
    root.extend(list(etree.fromstring(content)))
    doc.docstatus, doc.is_advance_payment = 1, 1
    return etree.tostring(root, encoding='UTF-8', xml_declaration=True)


@pytest.mark.parametrize('major', [15, 16])
@pytest.mark.parametrize('currency', ['SAR', 'USD'])
@pytest.mark.parametrize('role', ['Charge', 'Allowance'])
@pytest.mark.parametrize('kind,value', [('Actual', 20), ('On Net Total', 2), ('On Item Quantity', 3)])
@pytest.mark.parametrize('discount', ['none', 'net'])
@pytest.mark.parametrize('split_accounts', [False, True])
@pytest.mark.parametrize('show_discount', [False, True])
def test_original_component_groups_bind_fiscal_net_and_vat_without_rebuilding_past_masters(
        monkeypatch, upstream16, major, currency, role, kind, value, discount, split_accounts, show_discount):
    flt = framework(major, upstream16, monkeypatch, 'Commercial Rounding').flt
    doc, records, runtime = allocated_case(major, flt, currency=currency, role=role,
        kind=kind, value=value, discount=discount, split_accounts=split_accounts)
    records['Company', doc.company].custom_submit_line_item_discount_to_zatca = int(show_discount)
    for module in MODULES:
        monkeypatch.setattr(module, 'frappe', runtime)
        monkeypatch.setattr(module, '_', str)
    content = observed_original(doc, runtime)
    before = input_snapshot(doc)
    observed = observe_fiscal_component_totals(doc, amount=financial.q2, sign=1)
    fee = D(str(doc.taxes[0].tax_amount_after_discount_amount))
    assert observed.line_net == D(str(doc.net_total)) and observed.net == observed.line_net+fee
    assert observed.vat == sum((D(str(tax.tax_amount_after_discount_amount)) for tax in doc.taxes[1:]), D(0))
    assert observed.net+observed.vat == D(str(doc.grand_total))
    # Current masters deliberately cease to explain the issued classifications.
    for (doctype, _), record in records.items():
        if doctype == 'Item Tax Template':
            record.custom_zatca_tax_category = 'Exempted'
            record.custom_exemption_reason_code = 'VATEX-SA-29'
            for tax in record.taxes: tax.tax_rate = 99
    value = reference.inspect_original(content, doc, SELLER, source_kind='SYNTHETIC_OBSERVATION')
    assert (value.net, value.tax) == (observed.net, observed.vat)
    assert value.issue_time == '09:05:42+03:00' and value.uuid == UUID
    target = Document(company=doc.company, customer=doc.customer, currency=doc.currency, company_currency='SAR')
    allocation = Document(advance_invoice=doc.name, allocated_taxable_amount=value.net,
        allocated_tax_amount=value.tax, allocated_total_amount=value.net+value.tax)
    groups = financial.advance_reference_groups(target, doc, allocation,
        declared_source=value, read_template=lambda *args: pytest.fail('Current master cannot classify past groups'))
    assert sum((group.net for group in groups), D(0)) == value.net
    assert sum((group.tax for group in groups), D(0)) == value.tax
    with pytest.raises(financial.FinancialXMLValidationError, match='financial_reference_components_original_required'):
        financial.advance_reference_groups(target, doc, allocation,
            read_template=lambda *args: pytest.fail('No master fallback for an adjusted original'))
    assert input_snapshot(doc) == before
    doc.save.assert_not_called(); doc.db_set.assert_not_called()


@pytest.mark.parametrize('major', [15, 16])
@pytest.mark.parametrize('currency', ['SAR', 'USD'])
def test_offsetting_original_group_vat_errors_do_not_hide_behind_matching_total(monkeypatch, upstream16, major, currency):
    flt = framework(major, upstream16, monkeypatch, 'Commercial Rounding').flt
    doc, records, runtime = allocated_case(major, flt, currency=currency, split_accounts=True)
    for module in MODULES:
        monkeypatch.setattr(module, 'frappe', runtime)
        monkeypatch.setattr(module, '_', str)
    root = etree.fromstring(observed_original(doc, runtime))
    groups = root.findall('cac:TaxTotal/cac:TaxSubtotal/cbc:TaxAmount', NS)
    groups[0].text = str(D(groups[0].text)+D('.01'))
    groups[1].text = str(D(groups[1].text)-D('.01'))
    with pytest.raises(financial.FinancialXMLValidationError, match='financial_reference_original_group_vat'):
        reference.inspect_original(etree.tostring(root), doc, SELLER, source_kind='SYNTHETIC_OBSERVATION')


@pytest.mark.parametrize('major', [15, 16])
@pytest.mark.parametrize('change', ['net', 'tax', 'item', 'item-map', 'role', 'allocation', 'clock', 'detail'])
def test_cached_reference_cannot_outlive_a_saved_financial_source_change(monkeypatch, major, change):
    doc, masters, _ = fixture_data('item-template-zero', major, 'SAR', False)
    doc.custom_zatca_status = 'PHASE-1 QR GENERATED'
    doc.posting_date, doc.posting_time = '2026-09-27', '09:05:42'
    runtime = SimpleNamespace(session=SimpleNamespace(user='OPERATOR'),
        has_permission=lambda dt, operation, *, doc, user, raise_exception=True: True)
    scope = SimpleNamespace(runtime=runtime, company=SimpleNamespace(name=doc.company),
        reference_sources={}, require_runtime=lambda supplied: supplied is runtime)
    from zatca_erpgulf.zatca_erpgulf import legacy_publication
    monkeypatch.setattr(legacy_publication, 'available', lambda runtime: False)
    value = reference.resolve_reference_source(scope, doc)
    assert reference.resolve_reference_source(scope, doc) is value
    if change == 'net': doc.net_total += 1
    if change == 'tax': doc.taxes[0].tax_amount_after_discount_amount += 1
    if change == 'item': doc.items[0].net_amount += 1
    if change == 'item-map': doc.items[0].item_tax_rate = '{}'
    if change == 'role': doc.taxes[0].custom_zatca_component_role = 'VAT'
    if change == 'allocation': doc.taxes[0].custom_zatca_vat_allocation = 'Item VAT Groups'
    if change == 'clock': doc.posting_time = '10:00:00'
    if change == 'detail':
        doc.item_wise_tax_details = [Document(name='NEW', item_row=doc.items[0].name,
            tax_row=doc.taxes[0].name, rate=0, amount=0, idx=1)]
    with pytest.raises(financial.FinancialXMLValidationError, match='financial_reference_original_changed'):
        reference.resolve_reference_source(scope, doc)


def test_legacy_fiscal_discovery_is_lazy_and_does_not_read_master_or_money():
    assert observe_fiscal_component_totals({'taxes': [{'custom_zatca_component_role': None}]},
        amount=lambda value: pytest.fail('No legacy money projection'), sign=1) is None


@pytest.mark.parametrize('precision', [3, 28, 160])
def test_fiscal_header_observation_cannot_round_money_under_the_process_decimal_context(precision):
    doc = {'net_total': '123456.78', 'total_taxes_and_charges': '18541.52', 'taxes': [
        dict(name='FEE', account_head='FEE', custom_zatca_component_role='Charge',
            tax_amount_after_discount_amount='20.00', total='123476.78'),
        dict(name='VAT', account_head='VAT', custom_zatca_component_role='VAT',
            tax_amount_after_discount_amount='18521.52', total='141998.30')]}
    with localcontext() as context:
        context.prec = precision
        observed = observe_fiscal_component_totals(doc, amount=financial.q2, sign=1)
    assert (observed.line_net, observed.net, observed.vat) == (D('123456.78'), D('123476.78'), D('18521.52'))


def test_negative_fiscal_net_cannot_become_an_advance_resource():
    doc = {'net_total': '100.00', 'total_taxes_and_charges': '-200.00', 'taxes': [
        dict(name='REBATE', account_head='REBATE', custom_zatca_component_role='Allowance',
            tax_amount_after_discount_amount='-200.00', total='-100.00'),
        dict(name='VAT', account_head='VAT', custom_zatca_component_role='VAT',
            tax_amount_after_discount_amount='0.00', total='-100.00')]}
    with pytest.raises(TaxComponentError, match='tax_components_fiscal_net'):
        observe_fiscal_component_totals(doc, amount=financial.q2, sign=1)
