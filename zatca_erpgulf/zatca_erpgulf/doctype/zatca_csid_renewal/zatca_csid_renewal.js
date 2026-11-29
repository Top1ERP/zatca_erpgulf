// Local operator transitions only. Refresh never pauses, resumes or sends.
frappe.ui.form.on("ZATCA CSID Renewal", {
    refresh(frm) {
        const labels = ["Pause Issuer for Renewal", "Review Local Issuer Pause", "Resume Issuer and Cancel Preparation"];
        labels.forEach(label => frm.remove_custom_button(__(label)));
        const token = (frm.__renewal_pause_token || 0) + 1;
        frm.__renewal_pause_token = token;
        add_saved_renewal_response_review(frm, token);
        add_native_delivery_readiness_review(frm, token);
        if (frm.is_new() || !(frappe.user_roles || []).includes("System Manager") ||
            !frm.doc.pending_owner_key || !["CSR_READY", "PAUSED_LOCAL"].includes(frm.doc.state)) return;
        const renewal_id = frm.doc.name;
        const old_chain = frm.doc.old_chain;
        const state = frm.doc.state;
        let busy = false;
        const current = () => saved_renewal_form_is_current(frm, token, renewal_id, old_chain, state);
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

function add_saved_renewal_response_review(frm, token) {
    const label = __("Review Saved Renewal Response");
    frm.remove_custom_button(label);
    const states = ["RENEWAL_RESPONSE", "RENEWAL_CCSID_READY", "RENEWAL_FINAL_RESPONSE", "RENEWAL_FINAL_READY"];
    if (frm.is_new() || !(frappe.user_roles || []).includes("System Manager") ||
        !frm.doc.pending_owner_key || !states.includes(frm.doc.state)) return;
    const renewal_id = frm.doc.name, old_chain = frm.doc.old_chain, state = frm.doc.state;
    let busy = false;
    const current = () => saved_renewal_form_is_current(frm, token, renewal_id, old_chain, state);
    frm.add_custom_button(label, () => {
        if (!current() || busy) return;
        busy = true;
        frappe.call({method: "zatca_erpgulf.zatca_erpgulf.renewal_response_review.review_saved_renewal_response",
            type: "POST", args: {renewal_id}, freeze: true,
            callback(r) {
                if (!current() || !r.message || r.message.renewal_id !== renewal_id ||
                    r.message.old_chain !== old_chain || r.message.candidate_active !== false ||
                    !["RENEWAL_CCSID_READY", "RENEWAL_FINAL_READY"].includes(r.message.state)) return;
                const candidate = r.message.candidate_epoch_id;
                if (r.message.state === "RENEWAL_FINAL_READY" ?
                    typeof candidate !== "string" || !/^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/.test(candidate) :
                    candidate !== null) return;
                frappe.msgprint({title: __("Saved Renewal Response Review"), message: r.message.message, indicator: "blue"});
                frm.reload_doc();
            }, always() { busy = false; }});
    });
}

function add_native_delivery_readiness_review(frm, token) {
    const label = __("Review Native Delivery Readiness");
    frm.remove_custom_button(label);
    if (frm.is_new() || !(frappe.user_roles || []).includes("System Manager") ||
        !frm.doc.pending_owner_key || frm.doc.state !== "PAUSED_LOCAL") return;
    const renewal_id = frm.doc.name, old_chain = frm.doc.old_chain;
    let busy = false;
    const current = () => saved_renewal_form_is_current(frm, token, renewal_id, old_chain, "PAUSED_LOCAL");
    frm.add_custom_button(label, () => {
        if (!current() || busy) return;
        busy = true;
        frappe.call({method: "zatca_erpgulf.zatca_erpgulf.renewal_readiness.review_saved_native_readiness",
            type: "POST", args: {renewal_id}, freeze: true,
            callback(r) {
                if (!current() || !r.message || r.message.renewal_id !== renewal_id ||
                    r.message.old_chain !== old_chain || r.message.drain_verified !== false ||
                    typeof r.message.native_delivery_closed !== "boolean") return;
                frappe.msgprint({title: __("Native Delivery Readiness Review"), message: r.message.message, indicator: "blue"});
            }, always() { busy = false; }});
    });
}

// One identity/route guard for every local renewal action and late response.
function saved_renewal_form_is_current(frm, token, renewal_id, old_chain, state) {
    const route = typeof frappe.get_route === "function" ? frappe.get_route() : null;
    return frm.__renewal_pause_token === token && frm.doc.name === renewal_id &&
        !frm.is_dirty() && frm.doc.state === state && frm.doc.old_chain === old_chain &&
        !!frm.doc.pending_owner_key && Array.isArray(route) && route.length === 3 &&
        route[0] === "Form" && route[1] === "ZATCA CSID Renewal" && route[2] === renewal_id;
}
