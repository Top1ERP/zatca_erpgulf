"""Full synthetic artifact comparison, including changes absent from summaries."""

import copy
import hashlib
import itertools
import json
from pathlib import Path
import xml.etree.ElementTree as ET
import pytest

from tools import review_financial_artifacts as audit
from . import test_baseline_tax_compatibility as producer


@pytest.fixture(scope='module')
def artifact_matrix(tmp_path_factory):
    """Produce fresh original/current fragments through the unchanged oracle.

    Only the original test's artifact directory is redirected to an owned
    fixture directory. Financial functions, assertions and frozen imports are
    unchanged. No installed site, SQL, master service or authority is used.
    """
    directory = tmp_path_factory.mktemp('financial-artifact-review')
    rows = []
    for case, family, major, currency, distributed in itertools.product(
            producer.CASES, ('sales', 'nominal', 'pos'), (15, 16), ('SAR', 'USD'), (False, True)):
        with pytest.MonkeyPatch.context() as patch:
            patch.setattr(producer, 'Path', lambda value: directory
                if value == '/tmp/zatca-baseline-tax-compatibility-213' else Path(value))
            producer.test_original_deployed_and_development_financial_xml(
                patch, rows, case, family, major, currency, distributed)
    raw = (json.dumps(dict(baseline=producer.BASELINE,
        kind='simulated unsigned financial XML; not tenant or SDK evidence', cases=rows), indent=2)+'\n').encode()
    (directory/'results.json').write_bytes(raw)
    artifacts = {path.name: path.read_bytes() for path in directory.iterdir() if path.suffix == '.xml'}
    return raw, artifacts, directory


def _edited(matrix):
    raw, artifacts, _ = matrix
    document = json.loads(raw)
    row = next(row for row in document['cases'] if row['xml_identical'] is True)
    return document, row, dict(artifacts)


def _run(document, artifacts):
    return audit.review_artifacts(json.dumps(document).encode(), artifacts.get)


def test_complete_fresh_240_matrix_has_exact_artifact_custody_and_no_approval(artifact_matrix):
    raw, artifacts, directory = artifact_matrix
    result = audit.review_artifacts(raw, artifacts.get)
    assert result['baseline_status_counts'] == {'IDENTICAL': 48, 'REVIEW': 160, 'BLOCKED': 32}
    assert result['artifact_status_counts'] == {'IDENTICAL': 48, 'XML_EVENTS_CHANGED': 160, 'BLOCKED': 32}
    assert len(artifacts) == 448 and len(result['cases']) == 240
    assert not result['accepted'] and all(row['approved'] is False for row in result['cases'])
    assert result['input_sha256'] == hashlib.sha256(raw).hexdigest()
    for row in result['cases']:
        assert row['original_sha256'] == hashlib.sha256(artifacts[row['id']+'-original.xml']).hexdigest()
        if row['artifact_status'] == 'BLOCKED':
            assert row['development_sha256'] is None and not row['event_changes']
        else:
            assert row['development_sha256'] == hashlib.sha256(artifacts[row['id']+'-development.xml']).hexdigest()
    (directory/'artifacts.json').write_bytes(audit._serialized(result))
    (directory/'artifacts.csv').write_text(audit.csv_report(result))
    # A stable pointer contains only the owned fixture path, never invoice data.
    Path('/tmp/zatca-axis3-artifact-review-directory.txt').write_text(str(directory)+'\n')


def test_retained_index_and_event_manifest_are_exactly_reproducible(artifact_matrix):
    raw, artifacts, _ = artifact_matrix
    result = audit.review_artifacts(raw, artifacts.get)
    repository = Path(__file__).resolve().parents[3]
    directory = repository/'docs/zatca_unification'
    compact = (directory/'FINANCIAL_ARTIFACT_REVIEW_240.csv').read_bytes()
    metadata = json.loads((directory/'FINANCIAL_ARTIFACT_REVIEW_240.json').read_text())
    assert compact == audit.csv_report(result).encode()
    assert metadata['compact_csv_sha256'] == hashlib.sha256(compact).hexdigest()
    assert metadata['detailed_json_sha256'] == hashlib.sha256(audit._serialized(result)).hexdigest()
    assert metadata['input_sha256'] == result['input_sha256']
    for path, digest in metadata['producer_sha256'].items():
        assert hashlib.sha256((repository/path).read_bytes()).hexdigest() == digest
    assert not metadata['approved'] and not metadata['accepted']


@pytest.mark.parametrize('fault', ['currency', 'missing-currency', 'price', 'quantity', 'duplicate-money',
    'description', 'order', 'comment', 'tail'])
def test_unrepresented_mutations_are_visible_even_when_all_summary_money_agrees(artifact_matrix, fault):
    document, row, artifacts = _edited(artifact_matrix)
    name = row['id']+'-development.xml'
    root = audit._parse(artifacts[name])
    price = root.find('cac:InvoiceLine/cac:Price/cbc:PriceAmount', audit.NS)
    if fault == 'currency': price.set('currencyID', 'ZZZ')
    if fault == 'missing-currency': price.attrib.pop('currencyID')
    if fault == 'price': price.text = '999.00'
    if fault == 'quantity': root.find('cac:InvoiceLine/cbc:InvoicedQuantity', audit.NS).text = '3'
    if fault == 'duplicate-money':
        money = root.find('cac:LegalMonetaryTotal', audit.NS)
        money.append(copy.deepcopy(money.find('cbc:PayableAmount', audit.NS)))
    if fault == 'description': root.find('cac:InvoiceLine/cac:Item/cbc:Name', audit.NS).text = 'Changed simulated item'
    if fault == 'order':
        money = root.find('cac:LegalMonetaryTotal', audit.NS)
        root.remove(money)
        root.insert(0, money)
    if fault == 'comment': root.append(ET.Comment('additional review context'))
    if fault == 'tail': root.find('cac:InvoiceLine', audit.NS).tail = '\n '
    artifacts[name] = ET.tostring(root, encoding='utf-8')
    row['xml_identical'] = False
    result = _run(document, artifacts)
    changed = next(item for item in result['cases'] if item['id'] == row['id'])
    assert not changed['amount_changes']
    assert changed['artifact_status'] == 'XML_EVENTS_CHANGED' and changed['event_changes']
    assert bool(changed['current_currency_findings']) == (fault in ('currency', 'missing-currency'))
    if fault == 'order': assert any(change['path'].endswith('/children()') for change in changed['event_changes'])
    assert not result['accepted'] and not changed['approved']


def test_equal_artifacts_cannot_hide_a_currency_source_disagreement(artifact_matrix):
    document, row, artifacts = _edited(artifact_matrix)
    root = audit._parse(artifacts[row['id']+'-development.xml'])
    root.find('cac:InvoiceLine/cac:Price/cbc:PriceAmount', audit.NS).set('currencyID', 'ZZZ')
    content = ET.tostring(root, encoding='utf-8')
    for suffix in ('original', 'development'): artifacts[row['id']+'-'+suffix+'.xml'] = content
    result = _run(document, artifacts)
    changed = next(item for item in result['cases'] if item['id'] == row['id'])
    assert changed['artifact_status'] == 'IDENTICAL' and not changed['event_changes']
    assert changed['original_currency_findings'] == changed['current_currency_findings']
    assert len(changed['current_currency_findings']) == 1 and not changed['approved']


@pytest.mark.parametrize('suffix', ['original', 'development'])
def test_reported_summary_must_match_the_actual_retained_fragment(artifact_matrix, suffix):
    document, row, artifacts = _edited(artifact_matrix)
    root = audit._parse(artifacts[row['id']+'-'+suffix+'.xml'])
    root.find('cac:LegalMonetaryTotal/cbc:PayableAmount', audit.NS).text = '999.00'
    artifacts[row['id']+'-'+suffix+'.xml'] = ET.tostring(root, encoding='utf-8')
    with pytest.raises(ValueError, match='financial_artifact_'+('original' if suffix == 'original' else 'current')+'_summary'):
        _run(document, artifacts)


@pytest.mark.parametrize('fault,code', [('missing-original', 'financial_artifact_missing'),
    ('missing-current', 'financial_artifact_missing'),
    ('stale', 'financial_artifact_stale_blocked'), ('identity', 'financial_artifact_identity')])
def test_missing_stale_or_misreported_artifacts_cannot_receive_a_comparison(artifact_matrix, fault, code):
    document, row, artifacts = _edited(artifact_matrix)
    if fault == 'missing-original': artifacts.pop(row['id']+'-original.xml')
    if fault == 'missing-current': artifacts.pop(row['id']+'-development.xml')
    if fault == 'identity': row['xml_identical'] = False
    if fault == 'stale':
        blocked = next(item for item in document['cases'] if item['xml_identical'] is None)
        artifacts[blocked['id']+'-development.xml'] = artifacts[blocked['id']+'-original.xml']
    with pytest.raises(ValueError, match=code): _run(document, artifacts)


def test_matrix_validation_precedes_all_artifact_reads(artifact_matrix):
    document = json.loads(artifact_matrix[0])
    document['cases'][0]['id'] = '../../outside'
    with pytest.raises(ValueError, match='financial_review_matrix'):
        audit.review_artifacts(json.dumps(document).encode(), lambda name: pytest.fail('Unvalidated filename read'))


def test_prefix_serialization_alone_is_a_byte_delta_without_a_fiscal_event_delta(artifact_matrix):
    document, row, artifacts = _edited(artifact_matrix)
    name = row['id']+'-development.xml'
    artifacts[name] = ET.tostring(audit._parse(artifacts[name]), encoding='utf-8')
    row['xml_identical'] = False
    result = _run(document, artifacts)
    changed = next(item for item in result['cases'] if item['id'] == row['id'])
    assert changed['artifact_status'] == 'LEXICAL_ONLY' and not changed['event_changes']
    assert not changed['amount_changes'] and not changed['approved']


def test_input_approval_markers_cannot_authorize_financial_adoption(artifact_matrix):
    document = json.loads(artifact_matrix[0])
    document['accepted'] = True
    for row in document['cases']: row['approved'] = True
    result = _run(document, artifact_matrix[1])
    assert not result['accepted'] and all(row['approved'] is False for row in result['cases'])


def test_cli_rejects_an_artifact_symlink_without_reading_its_target(artifact_matrix, monkeypatch, tmp_path):
    report = tmp_path/'results.json'
    report.write_bytes(artifact_matrix[0])
    identity = sorted(json.loads(artifact_matrix[0])['cases'], key=lambda row: row['id'])[0]['id']
    (tmp_path/(identity+'-original.xml')).symlink_to(tmp_path/'absent-target.xml')
    monkeypatch.setattr('sys.argv', ['review_financial_artifacts', '--report', str(report),
        '--artifacts', str(tmp_path), '--output', str(tmp_path/'out')])
    with pytest.raises(ValueError, match='financial_artifact_symlink'): audit.main()
    assert not (tmp_path/'out').exists()


@pytest.mark.parametrize('content,code', [(b'', 'input'), (b'\0', 'input'),
    (b'<Invoice>'+b'x'*(256*1024)+b'</Invoice>', 'input'),
    (b'<!DOCTYPE Invoice [<!ENTITY x "a">]><Invoice/>', 'input'),
    (b'<Invoice>', 'xml'), (b'<NotAnInvoice/>', 'scope'),
    (b'<Invoice>'+b'<x>'*66+b'</x>'*66+b'</Invoice>', 'depth')])
def test_review_parser_is_bounded_to_its_documented_synthetic_scope(content, code):
    with pytest.raises(ValueError, match='financial_artifact_'+code): audit._parse(content)
