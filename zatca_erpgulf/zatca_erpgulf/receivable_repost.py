"""Native repost scheduling/transactions with a before-delete history seam.

Each call binds private native dependencies; no vendor/module globals change.
Only actual write-off GL is captured, immediately before native deletion inside
the voucher transaction/savepoint. Queued payloads contain the native document
name and options, never GL snapshots. The native worker owns commits, rollback,
status, retry filtering, locking and notifications.
"""

import erpnext
import frappe
from frappe import _
from erpnext.accounts import utils as native_utils
from erpnext.accounts.doctype.repost_accounting_ledger import repost_accounting_ledger as native

from zatca_erpgulf.ksa_compliance.advance_ledger_budget import AdvanceLedgerBudgetError
from .native_callables import NativeServices, bind_native_callable, bind_native_imports
from . import receivable_writeoff_history as history
from .template_vat_source import fail_declared_vat


NATIVE15 = 'erpnext.accounts.doctype.repost_accounting_ledger.repost_accounting_ledger.start_repost'
NATIVE16 = 'erpnext.accounts.doctype.repost_accounting_ledger.repost_accounting_ledger.repost'
WORKER15 = 'zatca_erpgulf.zatca_erpgulf.receivable_repost.run_v15'
WORKER16 = 'zatca_erpgulf.zatca_erpgulf.receivable_repost.run_v16'


def _major():
    value = str(getattr(erpnext, '__version__', '')).split('.')[0]
    if value not in ('15', '16'):
        raise AdvanceLedgerBudgetError('receivable_repost_version')
    return int(value)


def _review(error):
    fail_declared_vat(frappe, _, 'receivable_repost', history.REVIEW, error.code)


def _enqueue_services():
    def enqueue(method, *args, **options):
        method = {NATIVE15: WORKER15, NATIVE16: WORKER16}.get(method, method)
        return frappe.enqueue(method, *args, **options)
    return NativeServices(frappe, enqueue=enqueue)


def on_submit(document, native_on_submit):
    """Keep the installed inline/background threshold and native16 dispatch."""
    try:
        if _major() == 16:
            return native_on_submit()
        function = bind_native_callable(native_on_submit.__func__,
            frappe=_enqueue_services(), start_repost=run_v15)
        return function(document)
    except AdvanceLedgerBudgetError as error:
        _review(error)


def start(document, native_start=None):
    """Retain native16 permission, status lock, scheduler and job options."""
    try:
        if _major() == 15:
            document.check_permission('write')
            return run_v15(document.name)
        if native_start is None:
            raise AdvanceLedgerBudgetError('receivable_repost_start_contract')
        enqueue = bind_native_callable(native._enqueue_repost, frappe=_enqueue_services())
        function = bind_native_callable(native_start.__func__, _enqueue_repost=enqueue)
        return function(document)
    except AdvanceLedgerBudgetError as error:
        _review(error)


@frappe.whitelist()
def start_repost(account_repost_doc):
    """Authenticated legacy endpoint; worker entry points are not whitelisted."""
    try:
        document = frappe.get_doc('Repost Accounting Ledger', account_repost_doc)
        document.check_permission('write')
        if _major() == 15:
            return run_v15(account_repost_doc)
        return document.start_repost()
    except AdvanceLedgerBudgetError as error:
        _review(error)


def run_v15(account_repost_doc):
    """Run unchanged native15 code with private get_doc/delete dependencies."""
    documents = {}
    try:
        if _major() != 15:
            raise AdvanceLedgerBudgetError('receivable_repost_version')

        def get_doc(doctype, name=None, **options):
            document = frappe.get_doc(doctype, name, **options)
            if doctype != 'Repost Accounting Ledger':
                documents[(doctype, name)] = document
            return document

        def delete(doctype, filters=None, **options):
            if doctype == 'GL Entry':
                if not isinstance(filters, dict):
                    raise AdvanceLedgerBudgetError('receivable_repost_delete_contract')
                key = (filters.get('voucher_type'), filters.get('voucher_no'))
                document = documents.get(key)
                if document is None:
                    raise AdvanceLedgerBudgetError('receivable_repost_document_contract')
                history.capture_before_delete(document)
            return frappe.db.delete(doctype, filters=filters, **options)

        services = NativeServices(frappe, get_doc=get_doc,
            db=NativeServices(frappe.db, delete=delete))
        function = bind_native_callable(native.start_repost, frappe=services)
        return function(account_repost_doc)
    except AdvanceLedgerBudgetError as error:
        _review(error)
    finally:
        for document in documents.values():
            history.discard_frame(document)


def run_v16(repost_doc_name, commit=True):
    """Capture at native deletion, after the worker's status commit/savepoint.

    Native16 imports its deletion functions locally. A private import binding
    reaches only that seam; the original worker code, global module, transaction
    policy and every other import remain intact. Lock acquisition only retains
    the exact document instances; it does not take an early monetary snapshot.
    """
    documents = {}
    try:
        if _major() != 16 or type(commit) is not bool:
            raise AdvanceLedgerBudgetError('receivable_repost_worker_contract')

        def lock_vouchers(vouchers):
            locked = native._lock_vouchers(vouchers)
            documents.update(locked)
            return locked

        def delete_accounting(voucher_type, voucher_no):
            document = documents.get((voucher_type, voucher_no))
            if document is None:
                raise AdvanceLedgerBudgetError('receivable_repost_document_contract')
            history.capture_before_delete(document)
            return native_utils._delete_accounting_ledger_entries(voucher_type, voucher_no)

        function = bind_native_callable(native.repost, _lock_vouchers=lock_vouchers)
        function = bind_native_imports(function, 'erpnext.accounts.utils',
            _delete_accounting_ledger_entries=delete_accounting,
            _delete_adv_pl_entries=native_utils._delete_adv_pl_entries)
        return function(repost_doc_name, commit=commit)
    except AdvanceLedgerBudgetError as error:
        _review(error)
    finally:
        for document in documents.values():
            history.discard_frame(document)
