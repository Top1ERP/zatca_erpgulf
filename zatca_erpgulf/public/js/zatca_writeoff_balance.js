/* Preserve the native balance action for qualified drafts, even at zero UI difference. */
(() => {
    const balanceDependency = "eval:doc.difference || (doc.docstatus === 0 && doc.voucher_type === 'Write Off Entry' && doc.write_off_based_on === 'Accounts Receivable')";
    function refreshBalance(frm) {
        const field = frm.fields_dict.get_balance;
        // Respect custom visibility expressions. Only extend the native default.
        if (!field || !["difference", balanceDependency].includes(field.df.depends_on)) return;
        const supported = frm.doc.__onload?.zatca_writeoff_supported ?? frm.__zatca_writeoff_supported;
        if (supported === undefined) {
            // New unsaved forms may never run server onload. Ask only for a
            // capability; opening/changing the form must not balance or save it.
            if (frm.doc.docstatus !== 0 || frm.doc.voucher_type !== "Write Off Entry" ||
                frm.doc.write_off_based_on !== "Accounts Receivable" || frm.__zatca_writeoff_support_pending) return;
            frm.__zatca_writeoff_support_pending = true;
            // A plain metadata RPC must not synchronize an older document
            // snapshot over edits made while its response is in flight.
            frappe.call({
                method: "zatca_erpgulf.zatca_erpgulf.receivable_writeoff.get_support",
                callback(response) {
                    frm.__zatca_writeoff_support_pending = false;
                    if (typeof response.message !== "boolean") return;
                    frm.__zatca_writeoff_supported = response.message;
                    refreshBalance(frm);
                },
                always() { frm.__zatca_writeoff_support_pending = false; },
            });
            return;
        }
        if (supported !== true) {
            if (field.df.depends_on === balanceDependency) frm.set_df_property("get_balance", "depends_on", "difference");
            return;
        }
        if (field.df.depends_on !== balanceDependency) frm.set_df_property("get_balance", "depends_on", balanceDependency);
    }
    frappe.ui.form.on("Journal Entry", {
        refresh: refreshBalance,
        voucher_type: refreshBalance,
        write_off_based_on: refreshBalance,
    });
})();
