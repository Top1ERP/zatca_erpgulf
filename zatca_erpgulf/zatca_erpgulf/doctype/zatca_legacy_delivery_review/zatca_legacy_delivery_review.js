// Explicit inspection only. No sending, retry, reservation or automatic refresh.
frappe.ui.form.on("ZATCA Legacy Delivery Review", {
    refresh(frm) {
        const label = __("Inspect Recovery History");
        frm.remove_custom_button(label);
        const token = (frm.__zatca_recovery_token || 0) + 1;
        frm.__zatca_recovery_token = token;
        if (frm.is_new() || !(frappe.user_roles || []).includes("System Manager")) return;
        const record_id = frm.doc.name;
        const current = () => {
            const route = typeof frappe.get_route === "function" ? frappe.get_route() : null;
            return frm.__zatca_recovery_token === token && frm.doc.name === record_id && !frm.is_dirty() &&
                Array.isArray(route) && route.length === 3 && route[0] === "Form" &&
                route[1] === "ZATCA Legacy Delivery Review" && route[2] === record_id;
        };
        let busy = false;
        frm.add_custom_button(label, () => {
            if (!current() || busy) return;
            busy = true;
            frappe.call({method: "zatca_erpgulf.zatca_erpgulf.legacy_recovery.inspect_saved_recovery",
                type: "GET", args: {record_id}, freeze: true,
                callback(r) {
                    if (!current() || !r.message || r.message.record_id !== record_id) return;
                    frappe.msgprint({title: __("Saved Recovery History"), message: r.message.message, indicator: "blue"});
                }, always() {busy = false;}});
        });
    }
});
