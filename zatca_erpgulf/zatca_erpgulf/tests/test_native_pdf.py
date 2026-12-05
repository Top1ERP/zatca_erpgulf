"""Actual in-memory PDF embedding with synthetic framework/custody inputs."""

from copy import deepcopy
import inspect
from io import BytesIO
from unittest.mock import Mock
from urllib.parse import urlparse, parse_qs
from uuid import uuid4

import pikepdf
import pytest

from zatca_erpgulf.zatca_erpgulf import native_pdf as pdf, native_publication as publication
from zatca_erpgulf.zatca_erpgulf.tests.test_native_publication import view, coordinator, boundary, materials
from zatca_erpgulf.zatca_erpgulf.tests.test_credential_selection import Document


def blank_pdf():
    output = BytesIO()
    with pikepdf.Pdf.new() as document:
        document.add_blank_page()
        document.save(output)
    return output.getvalue()


def embedded(response, issuance_id):
    with pikepdf.Pdf.open(BytesIO(response.get_data())) as document:
        name = 'ISSUED_' + issuance_id + '.xml'
        assert list(document.attachments) == [name]
        attachment = document.attachments[name]
        assert attachment.relationship == pikepdf.Name.Data
        assert len(document.Root.AF) == 1 and document.Root.AF[0] == attachment.obj
        return attachment.get_file().read_bytes()


@pytest.fixture
def printable(view, monkeypatch):
    c = view; runtime = c.b.frappe; get_doc = runtime.get_doc
    def saved(doctype, name, **kwargs):
        result = get_doc(doctype, name, **kwargs)
        return deepcopy(result) if doctype in ('Sales Invoice', 'POS Invoice') else result
    monkeypatch.setattr(runtime, 'get_doc', saved)
    runtime.local.lang = 'ar'
    runtime.has_permission = lambda dt, op, *, doc, user, raise_exception=True: op in ('read', 'print')
    def render(**options):
        assert options['as_pdf'] and options['no_letterhead'] and options['letterhead'] is None
        assert options['doc'].ksa_einv_qr.startswith('data:image/png;base64,')
        assert options['doc'].company_name == 'Issued seller'
        publication.before_print(options['doc'])
        return blank_pdf()
    runtime.get_print = Mock(side_effect=render)
    c.pdf_id = c.repository.find_source_issuance.return_value['record_id']
    c.pdf = lambda **kwargs: pdf.pdf_response('Sales Invoice', 'SI', c.pdf_id,
        runtime=runtime, translate=lambda text: text, **kwargs)
    return c


@pytest.mark.parametrize('indicator,state,fallback', [('0200000', 'PREPARED', False),
    ('0200000', 'OUTCOME_UNKNOWN', False), ('0200000', 'REPORTED', False),
    ('0100000', 'CLEARED', False), ('0100000', 'REPORTED', True)])
@pytest.mark.parametrize('code', ['388', '381', '383', '386'])
def test_export_embeds_the_exact_publishable_version_without_files_or_acceptance_invention(printable, indicator, state, fallback, code):
    c = printable; original, returned, _ = c.retain(indicator=indicator, state=state, fallback=fallback, code=code)
    before = deepcopy(vars(c.b.sales)); c.b.company.custom_private_key = 'INVALID-MUST-NOT-BE-PARSED'
    response = c.pdf(language='en-US')
    assert embedded(response, c.pdf_id) == (returned if indicator == '0100000' and not fallback else original)
    assert response.mimetype == 'application/pdf' and response.headers['Cache-Control'] == 'private, no-store, max-age=0'
    assert 'SI' not in response.headers['Content-Disposition'].split('filename=')[1]
    assert c.b.frappe.local.lang == 'ar' and vars(c.b.sales) == before
    c.worker.commit.assert_not_called(); c.b.request.assert_not_called()


@pytest.mark.parametrize('state', ['PREPARED', 'DISPATCHING', 'OUTCOME_UNKNOWN', 'REJECTED', 'REVIEW_REQUIRED'])
def test_uncleared_standard_never_renders_even_if_an_old_file_or_qr_exists(printable, state):
    c = printable; c.retain(indicator='0100000', state=state)
    with pytest.raises(publication.NativePublicationError): c.pdf()
    c.b.frappe.get_print.assert_not_called()


@pytest.mark.parametrize('fault', ['read', 'print', 'version', 'language', 'option'])
def test_permissions_and_version_or_option_errors_precede_renderer_access(printable, fault):
    c = printable
    if fault in ('read', 'print'): c.b.frappe.has_permission = lambda dt, op, *, doc, user, raise_exception=True: op != fault
    elif fault == 'version': c.pdf_id = str(uuid4())
    with pytest.raises(publication.NativePublicationError):
        c.pdf(**({'language': '../PRIVATE'} if fault == 'language' else {'print_format': ['PRIVATE']} if fault == 'option' else {}))
    c.b.frappe.get_print.assert_not_called()
    assert 'PRIVATE' not in str(c.b.frappe.log_error.call_args)


@pytest.mark.parametrize('fault', ['renderer', 'saved-source', 'render-source', 'version', 'rejected', 'bad-pdf',
    'actor', 'site', 'print-access'])
def test_failure_or_change_during_render_restores_language_and_returns_no_pdf(printable, fault):
    c = printable; render = c.b.frappe.get_print.side_effect
    def changed(**options):
        assert c.b.frappe.local.lang == 'en'
        if fault == 'renderer': raise RuntimeError('PRIVATE-PATH')
        output = render(**options)
        if fault == 'saved-source': c.b.sales.grand_total = 999
        elif fault == 'render-source': options['doc'].grand_total = 999
        elif fault == 'version': c.retain(); c.repository.find_source_issuance.return_value['record_id'] = str(uuid4())
        elif fault == 'rejected': c.retain(state='REJECTED')
        elif fault == 'actor': c.b.frappe.session.user = 'OTHER'
        elif fault == 'site': c.b.frappe.local.site = 'OTHER.invalid'
        elif fault == 'print-access':
            c.b.frappe.has_permission = lambda dt, op, *, doc, user, raise_exception=True: op != 'print'
        return b'PRIVATE-NOT-PDF' if fault == 'bad-pdf' else output
    c.b.frappe.get_print.side_effect = changed
    with pytest.raises(publication.NativePublicationError) as caught: c.pdf(language='en')
    assert c.b.frappe.local.lang == 'ar' and caught.value.__context__ is None
    assert 'PRIVATE' not in str(caught.value) and 'PRIVATE' not in str(c.b.frappe.log_error.call_args)
    c.worker.commit.assert_not_called(); c.b.request.assert_not_called()


@pytest.mark.parametrize('fault', [None, 'format-type', 'disabled', 'format-read', 'letterhead-read'])
def test_selected_current_layout_and_letterhead_need_their_own_read_access(printable, monkeypatch, fault):
    c = printable; get_doc = c.b.frappe.get_doc
    layout = Document(doctype='Print Format', name='LAYOUT', doc_type='POS Invoice' if fault == 'format-type' else 'Sales Invoice',
        disabled=1 if fault == 'disabled' else 0)
    head = Document(doctype='Letter Head', name='BRANDING')
    def saved(doctype, name, **kwargs):
        if doctype == 'Print Format': return layout
        if doctype == 'Letter Head': return head
        return get_doc(doctype, name, **kwargs)
    monkeypatch.setattr(c.b.frappe, 'get_doc', saved)
    c.b.frappe.has_permission = lambda dt, op, *, doc, user, raise_exception=True: not (
        op == 'read' and ((fault == 'format-read' and dt == 'Print Format') or
            (fault == 'letterhead-read' and dt == 'Letter Head')))
    def render(**options):
        assert options['print_format'] == 'LAYOUT' and options['letterhead'] == 'BRANDING' and not options['no_letterhead']
        publication.before_print(options['doc']); return blank_pdf()
    c.b.frappe.get_print.side_effect = render
    if fault:
        with pytest.raises(publication.NativePublicationError): c.pdf(print_format='LAYOUT', letterhead='BRANDING')
        c.b.frappe.get_print.assert_not_called()
    else: assert embedded(c.pdf(print_format='LAYOUT', letterhead='BRANDING'), c.pdf_id)


def test_legacy_pdf_entry_selects_protected_native_url_instead_of_filename_discovery(printable):
    c = printable
    url = pdf.download_link('SI', runtime=c.b.frappe, translate=str, language='ar')
    parsed = urlparse(url); query = parse_qs(parsed.query)
    assert parsed.path.endswith('.native_pdf.download_pdf') and query == dict(
        doctype=['Sales Invoice'], invoice_name=['SI'], issuance_id=[c.pdf_id], language=['ar'])
    c.b.frappe.get_print.assert_not_called()


def test_actual_compatible_pdf_rpc_uses_the_native_bridge_before_attachment_or_disk_lookup(printable, monkeypatch):
    from zatca_erpgulf.zatca_erpgulf import pdf_a3
    c = printable
    monkeypatch.setattr(pdf_a3, 'frappe', c.b.frappe)
    monkeypatch.setattr(pdf_a3, '_', str)
    monkeypatch.setattr(pdf_a3, 'generate_invoice_pdf', Mock(side_effect=AssertionError('No legacy PDF file')))
    result = inspect.unwrap(pdf_a3.embed_file_in_pdf)('SI', language='ar')
    assert result.startswith('/api/method/zatca_erpgulf.zatca_erpgulf.native_pdf.download_pdf?')
    pdf_a3.generate_invoice_pdf.assert_not_called()


@pytest.mark.parametrize('native', [False, True])
def test_only_verified_legacy_classification_can_return_to_old_pdf_adapter(printable, monkeypatch, native):
    c = printable; c.b.sales.custom_zatca_issuing_unit = None
    monkeypatch.setattr(publication, '_unissued_native_selected', lambda doc, runtime: native)
    if native:
        with pytest.raises(publication.NativePublicationError, match=publication.UNISSUED):
            pdf.download_link('SI', runtime=c.b.frappe, translate=str)
    else: assert pdf.download_link('SI', runtime=c.b.frappe, translate=str) is None


def test_ambiguous_embedded_input_is_refused_instead_of_adding_a_second_xml():
    identifier = str(uuid4()); original = pdf.embed_xml(blank_pdf(), b'<EXACT/>', identifier)
    with pytest.raises(publication.NativePublicationError, match='saved ZATCA document'):
        pdf.embed_xml(original, b'<OTHER/>', identifier)


@pytest.mark.parametrize('kind', ['associated-only', 'annotation-only'])
def test_attachments_outside_the_name_tree_cannot_hide_a_second_xml(kind):
    output = BytesIO()
    with pikepdf.Pdf.open(BytesIO(blank_pdf())) as document:
        attachment = pikepdf.AttachedFileSpec(document, b'<OLD/>', filename='OLD.xml')
        if kind == 'associated-only': document.Root.AF = pikepdf.Array([attachment.obj])
        else:
            document.pages[0].obj.Annots = pikepdf.Array([document.make_indirect(pikepdf.Dictionary(
                Type=pikepdf.Name.Annot, Subtype=pikepdf.Name.FileAttachment,
                FS=attachment.obj, Rect=pikepdf.Array([0, 0, 10, 10])))])
        assert not len(document.attachments)
        document.save(output)
    with pytest.raises(publication.NativePublicationError): pdf.embed_xml(output.getvalue(), b'<NEW/>', str(uuid4()))


def test_empty_or_oversized_pdf_is_refused_before_parsing(monkeypatch):
    monkeypatch.setattr(pdf, 'MAX_PDF_BYTES', 4)
    for content in (b'', b'12345', 'not-bytes'):
        with pytest.raises(publication.NativePublicationError): pdf.embed_xml(content, b'<EXACT/>', str(uuid4()))
