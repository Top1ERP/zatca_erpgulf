// Local operator transitions only. Refresh never pauses, resumes or sends.
frappe.ui.form.on("ZATCA CSID Renewal", {
    refresh(frm) {
        const labels = ["Pause Issuer for Renewal", "Review Local Issuer Pause", "Resume Issuer and Cancel Preparation"];
        labels.forEach(label => frm.remove_custom_button(__(label)));
        const token = (frm.__renewal_pause_token || 0) + 1;
        frm.__renewal_pause_token = token;
        if (frm.is_new() || !(frappe.user_roles || []).includes("System Manager") ||
            !frm.doc.pending_owner_key || !["CSR_READY", "PAUSED_LOCAL"].includes(frm.doc.state)) return;
        const renewal_id = frm.doc.name;
        const old_chain = frm.doc.old_chain;
        const state = frm.doc.state;
        let busy = false;
        const current = () => {
            const route = typeof frappe.get_route === "function" ? frappe.get_route() : null;
            return frm.__renewal_pause_token === token && frm.doc.name === renewal_id &&
                !frm.is_dirty() && frm.doc.state === state && frm.doc.old_chain === old_chain &&
                !!frm.doc.pending_owner_key && Array.isArray(route) && route.length === 3 &&
                route[0] === "Form" && route[1] === "ZATCA CSID Renewal" && route[2] === renewal_id;
        };
        const run = operation => {
            if (!current() || busy) return;
            busy = true;
            frappe.call({method: "zatca_erpgulf.zatca_erpgulf.renewal_pause.review_renewal_pause",
                type: "POST", args: {renewal_id, operation}, freeze: true,
                callback(r) {
                    if (!current() || !r.message || r.message.renewal_id !== renewal_id ||
                        r.message.old_chain !== old_chain || r.message.drain_verified !== false ||
                        r.message.state !== (operation === "pause" ? "PAUSED_LOCAL" : "CANCELLED_LOCAL")) return;
                    frappe.msgprint({title: __("Local Renewal Pause"), message: r.message.message, indicator: "blue"});
                    frm.reload_doc();
                }, always() { busy = false; }});
        };
        if (state === "CSR_READY") {
            frm.add_custom_button(__(labels[0]), () => {
                if (!current() || busy) return;
                frappe.confirm(__("Pause new invoice generation and dispatch reservations for this issuer? Previously reserved calls still require review. No renewal request will be sent."), () => run("pause"));
            });
        } else {
            frm.add_custom_button(__(labels[1]), () => run("pause"));
            frm.add_custom_button(__(labels[2]), () => {
                if (!current() || busy) return;
                frappe.confirm(__("Resume this issuer and cancel the local renewal preparation? The server will first check that no renewal request was recorded. Saved history will remain retained."), () => run("cancel"));
            });
        }
    }
});
