"""Preserve native repost controllers while selecting the history-aware worker."""

import frappe
from erpnext.accounts.doctype.repost_accounting_ledger.repost_accounting_ledger import RepostAccountingLedger

from zatca_erpgulf.zatca_erpgulf import receivable_repost


class ZatcaRepostAccountingLedger(RepostAccountingLedger):
    def on_submit(self):
        return receivable_repost.on_submit(self, super().on_submit)

    @frappe.whitelist()
    def start_repost(self):
        return receivable_repost.start(self, getattr(super(), 'start_repost', None))
