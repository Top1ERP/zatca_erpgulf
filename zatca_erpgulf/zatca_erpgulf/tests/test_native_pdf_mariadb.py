"""Actual custody/private SQL plus real PDF embedding; renderer/CA are doubles."""

import os

import pytest

from zatca_erpgulf.zatca_erpgulf import native_pdf as pdf, native_publication as publication, native_artifact
from zatca_erpgulf.zatca_erpgulf.tests.test_native_publication_mariadb import (
    case, boundary, materials, isolated_server, connections, tables,
)
from zatca_erpgulf.zatca_erpgulf.tests.test_native_pdf import blank_pdf, embedded


pytestmark = pytest.mark.skipif(os.environ.get('ZATCA_RUN_ISOLATED_MARIADB') != '1', reason='Owned private Unix SQL only')


def renderer(c, monkeypatch):
    monkeypatch.setattr(publication, 'frappe', c.runtime)
    monkeypatch.setattr(publication, '_', str)
    c.runtime.local.lang = 'ar'
    c.runtime.has_permission = lambda dt, op, *, doc, user, raise_exception=True: op in ('read', 'print')
    def render(**options):
        assert options['doctype'] == c.source.doctype and options['doc'].name == c.source.name
        publication.before_print(options['doc'])
        assert options['doc'].ksa_einv_qr.startswith('data:image/png;base64,')
        return blank_pdf()
    c.runtime.get_print = render


@pytest.mark.parametrize('case', [(n, kind, mode, simplified)
    for n in range(6) for kind in ('company', 'device', 'linked') if not (n in (2, 4) and kind == 'company')
    for mode, simplified in (('Batches', True), ('Live', True), ('Live', False))
    if simplified or n in (0, 1)], indirect=True)
def test_export_uses_exact_retained_xml_across_real_saved_entry_flows_without_writes(case, monkeypatch):
    c = case; c.run(); renderer(c, monkeypatch)
    artifact = native_artifact.read_native_artifact(c.source.doctype, c.source.name, runtime=c.runtime, for_publication=True)
    before = (c.head(), c.database.commits, len(c.sent), len(c.built))
    c.runtime.conf['zatca_native_dispatch'] = 0
    result = pdf.pdf_response(c.source.doctype, c.source.name, artifact.issuance_id,
        runtime=c.runtime, translate=str, language='en')
    assert embedded(result, artifact.issuance_id) == artifact.xml_bytes
    assert c.runtime.local.lang == 'ar' and (c.head(), c.database.commits, len(c.sent), len(c.built)) == before
    assert c.database.sql('SELECT COUNT(*) AS total FROM `tabFile`', as_dict=True)[0]['total'] == 0
    assert c.database.transaction_writes == 0
    saved = c.runtime.get_doc(c.source.doctype, c.source.name)
    assert saved.get('ksa_einv_qr') is None
    c.b.request.assert_not_called()


@pytest.mark.parametrize('fault', ['concurrent-change', 'print-access', 'renderer', 'stored-cipher', 'foreign-write'])
def test_private_custody_and_render_failure_never_fall_back_to_file_discovery(case, monkeypatch, fault):
    c = case; c.run(); renderer(c, monkeypatch)
    artifact = native_artifact.read_native_artifact(c.source.doctype, c.source.name, runtime=c.runtime, for_publication=True)
    if fault == 'print-access': c.runtime.has_permission = lambda dt, op, *, doc, user, raise_exception=True: op != 'print'
    elif fault == 'stored-cipher':
        with c.connection.cursor() as cursor:
            cursor.execute('UPDATE `tabZATCA Issuance` SET artifact_ciphertext=%s WHERE name=%s', ('v1.PRIVATE', artifact.issuance_id))
        c.connection.commit()
    else:
        render = c.runtime.get_print
        def changed(**options):
            if fault == 'renderer': raise RuntimeError('PRIVATE-ENGINE')
            output = render(**options)
            if fault == 'foreign-write':
                c.database.sql('UPDATE `tab'+c.source.doctype+'` SET docstatus=2 WHERE name=%s', (c.source.name,))
                return output
            other = c.connections()
            with other.cursor() as cursor:
                cursor.execute('UPDATE `tab'+c.source.doctype+'` SET docstatus=2 WHERE name=%s', (c.source.name,))
            other.commit()
            return output
        c.runtime.get_print = changed
    before = (c.head(), c.database.commits, len(c.sent), len(c.built))
    with pytest.raises(publication.NativePublicationError) as caught:
        pdf.pdf_response(c.source.doctype, c.source.name, artifact.issuance_id, runtime=c.runtime, translate=str, language='en')
    assert caught.value.__context__ is None and 'PRIVATE' not in str(caught.value) and c.runtime.local.lang == 'ar'
    assert (c.head(), c.database.commits, len(c.sent), len(c.built)) == before
    assert c.database.transaction_writes == (1 if fault == 'foreign-write' else 0)
    c.b.request.assert_not_called()
