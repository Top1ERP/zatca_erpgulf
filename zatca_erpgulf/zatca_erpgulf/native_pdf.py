"""Read-only PDF export with the exact publishable retained XML in memory.

No persisted File, guessed attachment name, temporary tenant path or XML rebuild
is used. PDF/A conformance and installed print-engine/template acceptance are
separate qualification gates; embedding XML alone does not establish PDF/A.
"""

from io import BytesIO
import re
from urllib.parse import urlencode

import frappe
from frappe import _
import pikepdf

from . import native_publication as publication
from .dispatch_record_codec import _identifier
from .native_provider import _permitted
from .permission_compat import document_has_print_permission


MAX_PDF_BYTES = 32 * 1024 * 1024


def _option(value):
    if value in (None, ''):
        return None
    if (type(value) is not str or len(value) > 140 or value != value.strip()
            or any(ord(char) < 32 for char in value)):
        raise publication.NativePublicationError('native_pdf_option')
    return value


def _read(runtime, doctype, name):
    document = runtime.get_doc(doctype, name)
    if (document.doctype, document.name) != (doctype, name):
        raise publication.NativePublicationError('native_pdf_saved_identity')
    _permitted(runtime, document)
    return document


def _source(doctype, name, runtime):
    publication._identity(doctype, name)
    document = _read(runtime, doctype, name)
    if not document_has_print_permission(runtime.has_permission, doctype,
            doc=document, user=runtime.session.user):
        raise publication.NativePublicationError('native_pdf_print_access')
    return document


def download_link(invoice_name, *, runtime, translate, print_format=None, letterhead=None, language=None):
    """Existing Sales PDF entry for native or reviewed historical custody.

    An unmanaged legacy source returns None to its existing adapter. Unissued
    native or broken managed custody raises rather than selecting a guessed
    File. The eventual GET repeats admission instead of trusting this preflight.
    """
    def operation():
        document = _read(runtime, 'Sales Invoice', invoice_name)
        marker = document.get('custom_zatca_issuing_unit')
        if type(marker) is not str or not marker.startswith('egs:'):
            from .legacy_publication import read_historical_artifact
            historical = read_historical_artifact('Sales Invoice', invoice_name, runtime=runtime)
            if historical is None:
                if publication._unissued_native_selected(document, runtime=runtime):
                    raise publication.NativePublicationError('native_publication_unissued', publication.UNISSUED)
                return None
        _source('Sales Invoice', invoice_name, runtime)
        artifact, _image = publication.load_publication('Sales Invoice', invoice_name, runtime=runtime)
        values = dict(doctype='Sales Invoice', invoice_name=invoice_name, issuance_id=artifact.issuance_id)
        for key, value in (('print_format', print_format), ('letterhead', letterhead), ('language', language)):
            value = _option(value)
            if value is not None:
                values[key] = value
        return '/api/method/zatca_erpgulf.zatca_erpgulf.native_pdf.download_pdf?' + urlencode(values)
    return publication._reviewed(operation, runtime=runtime, translate=translate)


def embed_xml(pdf_bytes, xml_bytes, issuance_id):
    """Attach exactly one version-bound XML; make no PDF/A certification claim."""
    _identifier(issuance_id)
    if type(pdf_bytes) is not bytes or not 0 < len(pdf_bytes) <= MAX_PDF_BYTES:
        raise publication.NativePublicationError('native_pdf_size')
    if type(xml_bytes) is not bytes or not xml_bytes:
        raise publication.NativePublicationError('native_pdf_xml')
    output = BytesIO()
    with pikepdf.Pdf.open(BytesIO(pdf_bytes)) as pdf:
        if (pdf.is_encrypted or len(pdf.attachments) or pdf.Root.get('/AF') is not None
                or any(annotation.get('/Subtype') == pikepdf.Name.FileAttachment
                    for page in pdf.pages for annotation in page.obj.get('/Annots', []))):
            raise publication.NativePublicationError('native_pdf_ambiguous_input')
        name = 'ISSUED_' + issuance_id + '.xml'
        attachment = pikepdf.AttachedFileSpec(pdf, xml_bytes, filename=name,
            mime_type='application/xml', relationship=pikepdf.Name.Data,
            description='Exact retained ZATCA invoice XML')
        pdf.attachments[name] = attachment
        pdf.Root.AF = pikepdf.Array([attachment.obj])
        pdf.save(output)
    content = output.getvalue()
    if not 0 < len(content) <= MAX_PDF_BYTES:
        raise publication.NativePublicationError('native_pdf_size')
    return content


def pdf_response(doctype, invoice_name, issuance_id, *, runtime, translate,
        print_format=None, letterhead=None, language=None):
    def operation():
        _identifier(issuance_id)
        document = _source(doctype, invoice_name, runtime)
        artifact, image = publication.load_publication(doctype, invoice_name, runtime=runtime, render_document=document)
        if artifact.issuance_id != issuance_id:
            raise publication.NativePublicationError('native_publication_version_changed')
        selected_format = _option(print_format) or 'Standard'
        if selected_format != 'Standard':
            layout = _read(runtime, 'Print Format', selected_format)
            if layout.get('doc_type') != doctype or layout.get('disabled') not in (None, False, 0, '0'):
                raise publication.NativePublicationError('native_pdf_format')
        selected_head = _option(letterhead)
        if selected_head is not None:
            _read(runtime, 'Letter Head', selected_head)
        selected_language = _option(language) or runtime.local.lang or 'en'
        if re.fullmatch(r'[A-Za-z]{2,3}(?:[-_][A-Za-z0-9]{2,8})*', selected_language) is None:
            raise publication.NativePublicationError('native_pdf_language')
        publication.apply_publication(document, artifact, image, runtime=runtime)
        binding = runtime.local.site, runtime.session.user
        original_language = runtime.local.lang
        try:
            runtime.local.lang = selected_language
            rendered = runtime.get_print(doctype=doctype, name=invoice_name, doc=document,
                print_format=selected_format, no_letterhead=selected_head is None,
                letterhead=selected_head, as_pdf=True)
        finally:
            runtime.local.lang = original_language
        # Rendering releases the custody read's locks. Recheck source/render
        # identity and publication state before returning any PDF bytes. Never
        # attach a newer version's XML to an earlier rendered document.
        if binding != (runtime.local.site, runtime.session.user):
            raise publication.NativePublicationError('native_pdf_context_changed')
        _source(doctype, invoice_name, runtime)
        current, _image = publication.load_publication(doctype, invoice_name, runtime=runtime, render_document=document)
        if (current.issuance_id, current.xml_sha256, current.source_kind, current.render_source_sha256) != (
                artifact.issuance_id, artifact.xml_sha256, artifact.source_kind, artifact.render_source_sha256):
            raise publication.NativePublicationError('native_pdf_publication_changed')
        content = embed_xml(rendered, artifact.xml_bytes, issuance_id)
        return publication._response(content, 'application/pdf', filename='ISSUED_' + issuance_id + '.pdf')
    return publication._reviewed(operation, runtime=runtime, translate=translate)


@frappe.whitelist(methods=['GET'])
def download_pdf(doctype, invoice_name, issuance_id, print_format=None, letterhead=None, language=None):
    return pdf_response(doctype, invoice_name, issuance_id, runtime=frappe, translate=_,
        print_format=print_format, letterhead=letterhead, language=language)
