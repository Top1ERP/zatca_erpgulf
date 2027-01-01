"""Audit every byte and XML event in the synthetic 240-case financial review.

Consumes only supplied offline fragments and their independently validated
summary report. No ERP, site, master, database, generator, signing or transport
is imported. These fragments omit invoice identity/parties/signatures/QR: this
is a complete fragment comparison, not full UBL or regulatory acceptance.
"""

import argparse
from collections import Counter
import csv
import hashlib
import io
import json
from pathlib import Path
import xml.etree.ElementTree as ET

from tools.review_financial_baseline import review

NS = {name: 'urn:oasis:names:specification:ubl:schema:xsd:Common'+kind+'Components-2'
    for name, kind in (('cac', 'Aggregate'), ('cbc', 'Basic'))}
SCOPE = ('Complete synthetic unsigned financial fragment bytes, XML elements, '
    'order, text/tails and attributes; no full UBL, GL, SDK, authority, adoption or approval.')


def _label(tag):
    if tag is ET.Comment:
        return '#comment'
    if tag is ET.ProcessingInstruction:
        return '#pi'
    for prefix, uri in NS.items():
        if tag.startswith('{'+uri+'}'):
            return prefix+':'+tag[len(uri)+2:]
    return tag


def _parse(raw):
    if (type(raw) is not bytes or not raw or len(raw) > 256*1024
            or b'\0' in raw or b'<!DOCTYPE' in raw or b'<!ENTITY' in raw):
        raise ValueError('financial_artifact_input')
    try:
        raw.decode('utf-8')
        root = ET.fromstring(raw, parser=ET.XMLParser(
            target=ET.TreeBuilder(insert_comments=True, insert_pis=True)))
    except (UnicodeError, ET.ParseError):
        raise ValueError('financial_artifact_xml') from None
    if root.tag != 'Invoice' or sum(1 for _ in root.iter()) > 4096:
        raise ValueError('financial_artifact_scope')
    pending = [(root, 0)]
    while pending:
        node, depth = pending.pop()
        if depth > 64:
            raise ValueError('financial_artifact_depth')
        pending.extend((child, depth+1) for child in node)
    return root


def _text(node, path):
    child = node.find(path, NS) if node is not None else None
    return child.text if child is not None else None


def fragment_summary(root):
    """Re-read the producer's summary from the actual artifact, without rounding."""
    totals, lines = [], []
    for total in root.findall('cac:TaxTotal', NS):
        groups = [dict(taxable=_text(row, 'cbc:TaxableAmount'), tax=_text(row, 'cbc:TaxAmount'),
            category=_text(row, 'cac:TaxCategory/cbc:ID'), rate=_text(row, 'cac:TaxCategory/cbc:Percent'),
            reason=_text(row, 'cac:TaxCategory/cbc:TaxExemptionReasonCode'))
            for row in total.findall('cac:TaxSubtotal', NS)]
        totals.append(dict(tax=_text(total, 'cbc:TaxAmount'), subtotals=groups))
    money = root.find('cac:LegalMonetaryTotal', NS)
    if money is None:
        raise ValueError('financial_artifact_summary')
    for line in root.findall('cac:InvoiceLine', NS):
        lines.append(dict(net=_text(line, 'cbc:LineExtensionAmount'), tax=_text(line, 'cac:TaxTotal/cbc:TaxAmount'),
            category=_text(line, 'cac:Item/cac:ClassifiedTaxCategory/cbc:ID'),
            rate=_text(line, 'cac:Item/cac:ClassifiedTaxCategory/cbc:Percent')))
    return dict(totals=totals, monetary={_label(child.tag): child.text for child in money}, lines=lines)


def _events(root):
    """Include shape/order and attributes even when all summarized money agrees."""
    result = {}
    def visit(node, path, depth):
        if depth > 64:
            raise ValueError('financial_artifact_depth')
        result[path+'/node()'] = _label(node.tag)
        result[path+'/children()'] = [_label(child.tag) for child in node]
        result[path+'/text()'] = node.text
        result[path+'/tail()'] = node.tail
        for key, value in node.attrib.items():
            result[path+'/@'+_label(key)] = value
        counts = Counter()
        for child in node:
            name = _label(child.tag)
            counts[name] += 1
            visit(child, path+'/'+name+'['+str(counts[name])+']', depth+1)
    visit(root, '/Invoice[1]', 0)
    return result


def _digest(raw):
    return hashlib.sha256(raw).hexdigest()


def _currency_findings(root, currency):
    """The producer's DOC money and separate SAR VAT stream, never FX repair."""
    findings = []
    events = _events(root)
    money_names = {'cbc:'+name for name in ('Amount', 'BaseAmount', 'TaxableAmount', 'TaxAmount',
        'LineExtensionAmount', 'TaxExclusiveAmount', 'TaxInclusiveAmount', 'AllowanceTotalAmount',
        'ChargeTotalAmount', 'PrepaidAmount', 'PayableAmount', 'PayableRoundingAmount', 'RoundingAmount', 'PriceAmount')}
    paths = {path for path in events if path.endswith('/@currencyID')}
    paths.update(path.removesuffix('/node()')+'/@currencyID' for path, value in events.items()
        if path.endswith('/node()') and value in money_names)
    for path in paths:
        value = events.get(path)
        pieces = path.split('/')
        expected = currency
        if len(pieces) == 5 and pieces[2].startswith('cac:TaxTotal[') and pieces[3] == 'cbc:TaxAmount[1]':
            index = int(pieces[2].split('[')[1][:-1])-1
            tax = root.findall('cac:TaxTotal', NS)[index]
            if not tax.findall('cac:TaxSubtotal', NS):
                expected = 'SAR'
        if value != expected:
            findings.append(path)
    return sorted(findings)


def _serialized(value):
    return (json.dumps(value, sort_keys=True, ensure_ascii=True, separators=(',', ':'))+'\n').encode()


def review_artifacts(raw, load):
    """Validate the entire matrix before requesting any artifact filename.

    load(name) returns bytes or None for a missing file. A blocked current
    artifact must be absent: an earlier run must not masquerade as fresh output.
    The callback is a read boundary, never proof of customer invoice provenance.
    """
    checked = review(raw)
    source = json.loads(raw, parse_float=str)
    by_id = {row['id']: row for row in source['cases']}
    rows = []
    for decision in checked['cases']:
        identity = decision['id']
        row = by_id[identity]
        original, current = (load(identity+'-'+suffix+'.xml') for suffix in ('original', 'development'))
        if original is None:
            raise ValueError('financial_artifact_missing')
        old_root = _parse(original)
        if fragment_summary(old_root) != row['original']:
            raise ValueError('financial_artifact_original_summary')
        record = dict(id=identity, baseline_status=decision['baseline_status'], original_sha256=_digest(original),
            development_sha256=None, event_changes=[], amount_changes=decision['amount_changes'],
            other_changes=decision['other_changes'], findings=decision['findings'], approved=False,
            original_currency_findings=_currency_findings(old_root, row['currency']), current_currency_findings=[])
        if row['xml_identical'] is None:
            if current is not None:
                raise ValueError('financial_artifact_stale_blocked')
            record['artifact_status'] = 'BLOCKED'
        else:
            if current is None:
                raise ValueError('financial_artifact_missing')
            new_root = _parse(current)
            if fragment_summary(new_root) != row['development']:
                raise ValueError('financial_artifact_current_summary')
            if (original == current) != row['xml_identical']:
                raise ValueError('financial_artifact_identity')
            a, b = _events(old_root), _events(new_root)
            for path in sorted(a.keys() | b.keys()):
                before, after = dict(present=path in a, value=a.get(path)), dict(present=path in b, value=b.get(path))
                if before != after:
                    record['event_changes'].append(dict(path=path, original=before, development=after))
            record['development_sha256'] = _digest(current)
            record['current_currency_findings'] = _currency_findings(new_root, row['currency'])
            record['artifact_status'] = ('IDENTICAL' if original == current else
                'XML_EVENTS_CHANGED' if record['event_changes'] else 'LEXICAL_ONLY')
        record['event_changes_sha256'] = _digest(_serialized(record['event_changes']))
        rows.append(record)
    return dict(scope=SCOPE, baseline=checked['baseline'], input_sha256=checked['input_sha256'],
        accepted=False, artifact_status_counts=dict(sorted(Counter(row['artifact_status'] for row in rows).items())),
        baseline_status_counts=checked['status_counts'], cases=rows)


def csv_report(result):
    """Compact custody/index; the detailed JSON retains every before/after event."""
    output = io.StringIO(newline='')
    fields = ('id', 'baseline_status', 'artifact_status', 'original_sha256', 'development_sha256',
        'event_count', 'event_changes_sha256', 'changed_sections', 'amount_changes', 'other_changes', 'findings',
        'original_currency_issue_count', 'current_currency_issue_count', 'approved')
    writer = csv.DictWriter(output, fields, lineterminator='\n')
    writer.writeheader()
    for row in result['cases']:
        values = {key: row[key] for key in fields if key in row}
        sections = Counter(change['path'].split('/')[2].split('[')[0]
            if len(change['path'].split('/')) > 3 else 'Invoice' for change in row['event_changes'])
        values.update(event_count=len(row['event_changes']), changed_sections=json.dumps(dict(sorted(sections.items())), separators=(',', ':')))
        values.update(original_currency_issue_count=len(row['original_currency_findings']),
            current_currency_issue_count=len(row['current_currency_findings']))
        for key in ('amount_changes', 'other_changes', 'findings'):
            values[key] = ';'.join(row[key])
        writer.writerow(values)
    return output.getvalue()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--report', required=True, type=Path)
    parser.add_argument('--artifacts', required=True, type=Path)
    parser.add_argument('--output', required=True, type=Path)
    args = parser.parse_args()
    def load(name):
        path = args.artifacts/name
        if path.is_symlink():
            raise ValueError('financial_artifact_symlink')
        return path.read_bytes() if path.exists() else None
    result = review_artifacts(args.report.read_bytes(), load)
    args.output.mkdir(parents=True, exist_ok=True)
    (args.output/'artifacts.json').write_bytes(_serialized(result))
    (args.output/'artifacts.csv').write_text(csv_report(result))
    print(json.dumps({key: value for key, value in result.items() if key != 'cases'}, sort_keys=True))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
