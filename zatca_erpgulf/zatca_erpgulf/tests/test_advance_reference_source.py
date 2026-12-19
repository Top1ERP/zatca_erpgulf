"""Original financial observations and explicit Phase1 declarations, no custody claim."""

from decimal import Decimal as D
from types import SimpleNamespace
from unittest.mock import Mock

from lxml import etree
import pytest

from zatca_erpgulf.zatca_erpgulf import advance_reference_source as source
from zatca_erpgulf.zatca_erpgulf import financial_xml_validation as financial
from zatca_erpgulf.zatca_erpgulf.tests.test_advance_reference import sample, SELLER, UUID, INVOICE_ID
from zatca_erpgulf.zatca_erpgulf.tests.test_nonproduction_isolation import Document
from zatca_erpgulf.zatca_erpgulf.artifact_evidence import NS
from zatca_erpgulf.zatca_erpgulf.tests.test_baseline_tax_compatibility import fixture_data, input_snapshot


def original(*, currency='SAR', code='Z', rate='0', reason='VATEX-SA-32', reason_text='Original description', clock='09:05:42+03:00'):
    root = sample(clock=clock)
    def sub(node, name, value=None, **attributes):
        prefix, local = name.split(':')
        child = etree.SubElement(node, '{'+NS[prefix]+'}'+local, **attributes)
        child.text = value
        return child
    sub(root, 'cbc:DocumentCurrencyCode', currency)
    total = sub(root, 'cac:TaxTotal'); sub(total, 'cbc:TaxAmount', '0.00', currencyID=currency)
    group = sub(total, 'cac:TaxSubtotal')
    sub(group, 'cbc:TaxableAmount', '200.00', currencyID=currency)
    sub(group, 'cbc:TaxAmount', '0.00', currencyID=currency)
    category = sub(group, 'cac:TaxCategory')
    sub(category, 'cbc:ID', code); sub(category, 'cbc:Percent', rate)
    if reason is not None: sub(category, 'cbc:TaxExemptionReasonCode', reason)
    if reason_text is not None: sub(category, 'cbc:TaxExemptionReason', reason_text)
    sub(sub(category, 'cac:TaxScheme'), 'cbc:ID', 'VAT')
    amounts = sub(root, 'cac:LegalMonetaryTotal')
    for field in ('TaxExclusiveAmount', 'TaxInclusiveAmount'):
        sub(amounts, 'cbc:'+field, '200.00', currencyID=currency)
    return root


def advance(currency='SAR'):
    return Document(doctype='Sales Invoice', name=INVOICE_ID, custom_uuid=UUID, company='COMPANY',
        customer='CUSTOMER', currency=currency, net_total=200, total_taxes_and_charges=0, grand_total=200,
        docstatus=1, is_return=0)


@pytest.mark.parametrize('currency', ['SAR', 'USD'])
@pytest.mark.parametrize('clock', ['00:00:00Z', '09:05:42+03:00', '23:59:59.123456Z'])
@pytest.mark.parametrize('category,reason', [('Z', 'VATEX-SA-32'), ('E', 'VATEX-SA-29'), ('O', 'VATEX-SA-OOS')])
def test_original_groups_and_clock_are_preserved_verbatim(currency, clock, category, reason):
    content = etree.tostring(original(currency=currency, clock=clock, code=category, reason=reason))
    saved = advance(currency)
    before = input_snapshot(saved)
    value = source.inspect_original(content, saved, SELLER, source_kind='SYNTHETIC_OBSERVATION')
    import hashlib
    assert value.file_sha256 == hashlib.sha256(content).hexdigest()
    assert value.issue_time == clock and value.issue_date == '2026-09-27'
    assert value.groups == (financial.AdvanceReferenceGroup(category, D(0), reason, D(200), D(0), 'Original description'),)
    assert input_snapshot(saved) == before


@pytest.mark.parametrize('fault', ['currency', 'net', 'tax', 'duplicate', 'scheme', 'negative', 'type'])
def test_conflicting_original_financial_data_cannot_supply_a_reference(fault):
    root = original(); saved = advance()
    if fault == 'currency': saved.currency = 'USD'
    elif fault == 'net': root.find('cac:LegalMonetaryTotal/cbc:TaxExclusiveAmount', NS).text = '201'
    elif fault == 'tax': root.find('cac:TaxTotal/cbc:TaxAmount', NS).text = '1'
    elif fault == 'duplicate':
        import copy
        root.find('cac:TaxTotal', NS).append(copy.deepcopy(root.find('cac:TaxTotal/cac:TaxSubtotal', NS)))
    elif fault == 'scheme': root.find('cac:TaxTotal/cac:TaxSubtotal/cac:TaxCategory/cac:TaxScheme/cbc:ID', NS).text = 'OTHER'
    elif fault == 'negative': root.find('cac:TaxTotal/cac:TaxSubtotal/cbc:TaxableAmount', NS).text = '-200'
    elif fault == 'type': root.find('cbc:InvoiceTypeCode', NS).text = '388'
    from zatca_erpgulf.zatca_erpgulf.advance_reference import AdvanceReferenceError
    with pytest.raises((financial.FinancialXMLValidationError, AdvanceReferenceError)):
        source.inspect_original(etree.tostring(root), saved, SELLER, source_kind='SYNTHETIC_OBSERVATION')


@pytest.mark.parametrize('major', [15, 16])
@pytest.mark.parametrize('currency', ['SAR', 'USD'])
@pytest.mark.parametrize('case', ['invoice-template-15', 'item-template-mixed-rates', 'item-template-zero'])
def test_phase1_uses_saved_declaration_and_native_rates_without_reading_templates(major, currency, case):
    saved, masters, _ = fixture_data(case, major, currency, False)
    saved.posting_date, saved.posting_time, saved.custom_uuid = '2026-09-27', '9:05:42', None
    before = input_snapshot((saved, masters))
    value = source.saved_phase1_declaration(saved)
    assert value.source_kind == 'SAVED_PHASE1_DECLARATION' and value.issue_time == '09:05:42'
    assert value.net == D(200) and value.tax == D(str(saved.total_taxes_and_charges))
    assert input_snapshot((saved, masters)) == before


@pytest.mark.parametrize('fault', ['missing-declaration', 'ambiguous-zero', 'multiple-accounts', 'bad-time'])
def test_phase1_cannot_reconstruct_ambiguous_past_master_data(fault):
    saved, _, _ = fixture_data('item-template-mixed-rates', 15, 'SAR', False)
    saved.posting_date, saved.posting_time = '2026-09-27', '9:05:42'
    if fault == 'missing-declaration': saved.custom_zatca_tax_category = None
    elif fault == 'ambiguous-zero':
        saved, _, _ = fixture_data('item-template-zero', 15, 'SAR', False)
        saved.custom_zatca_tax_category = 'Standard'
    elif fault == 'multiple-accounts': saved.taxes.append(saved.taxes[0])
    elif fault == 'bad-time': saved.posting_time = 'PRIVATE-INVALID'
    from zatca_erpgulf.zatca_erpgulf.issue_timestamp import IssueTimestampError
    with pytest.raises((financial.FinancialXMLValidationError, IssueTimestampError)):
        source.saved_phase1_declaration(saved)


@pytest.mark.parametrize('change', ['permission', 'uuid', 'marker', 'status'])
def test_execution_cache_rechecks_access_and_saved_reference_identity(monkeypatch, change):
    saved, _, _ = fixture_data('invoice-template-15', 15, 'SAR', False)
    saved.custom_zatca_status = 'PHASE-1 QR GENERATED'
    saved.posting_date, saved.posting_time = '2026-09-27', '9:05:42'
    runtime = SimpleNamespace(session=SimpleNamespace(user='OPERATOR'),
        has_permission=lambda dt, operation, *, doc, user, raise_exception=True: True)
    scope = SimpleNamespace(runtime=runtime, company=SimpleNamespace(name=saved.company),
        reference_sources={}, require_runtime=lambda supplied: supplied is runtime)
    from zatca_erpgulf.zatca_erpgulf import legacy_publication
    monkeypatch.setattr(legacy_publication, 'available', lambda runtime: False)
    first = source.resolve_reference_source(scope, saved)
    assert source.resolve_reference_source(scope, saved) is first
    if change == 'permission': runtime.has_permission = lambda dt, operation, *, doc, user, raise_exception=True: False
    else: setattr(saved, {'uuid': 'custom_uuid', 'marker': 'custom_zatca_issuing_unit',
        'status': 'custom_zatca_status'}[change], 'DIFFERENT')
    with pytest.raises(financial.FinancialXMLValidationError): source.resolve_reference_source(scope, saved)
