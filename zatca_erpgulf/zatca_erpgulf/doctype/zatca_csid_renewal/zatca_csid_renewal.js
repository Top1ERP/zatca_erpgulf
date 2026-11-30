// Local operator transitions only. Refresh never pauses, resumes or sends.
frappe.ui.form.on("ZATCA CSID Renewal", {
    refresh(frm) {
        const labels = ["Pause Issuer for Renewal", "Review Local Issuer Pause", "Resume Issuer and Cancel Preparation"];
        labels.forEach(label => frm.remove_custom_button(__(label)));
        const token = (frm.__renewal_pause_token || 0) + 1;
        frm.__renewal_pause_token = token;
        add_saved_renewal_response_review(frm, token);
        add_native_delivery_readiness_review(frm, token);
        add_renewal_followup_operations(frm, token);
        add_renewal_epoch_activation(frm, token);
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

function add_renewal_epoch_activation(frm, token) {
    const label = __("Activate Renewed CSID Epoch");
    frm.remove_custom_button(label);
    if (frm.is_new() || !(frappe.user_roles || []).includes("System Manager") ||
        frm.doc.state !== "RENEWAL_FINAL_READY" || !frm.doc.pending_owner_key || !frm.doc.candidate_epoch_id) return;
    const renewal_id = frm.doc.name, old_chain = frm.doc.old_chain, candidate = frm.doc.candidate_epoch_id;
    const current = () => saved_renewal_form_is_current(frm, token, renewal_id, old_chain, "RENEWAL_FINAL_READY") &&
        frm.doc.candidate_epoch_id === candidate;
    let busy = false;
    frm.add_custom_button(label, () => {
        if (!current() || busy) return;
        frappe.prompt({fieldname: "reason", label: __("Reason"), fieldtype: "Small Text", reqd: 1}, values => {
            if (!current() || busy || typeof values.reason !== "string" || !values.reason.trim()) return;
            frappe.confirm(__("Activate the renewed certificate as a separate local epoch after checking saved native deliveries? The previous ledger will be preserved. No invoice will be sent."), () => {
                if (!current() || busy) return;
                busy = true;
                frappe.call({method: "zatca_erpgulf.zatca_erpgulf.renewal_activation.activate_saved_renewal_epoch",
                    type: "POST", args: {renewal_id, reason: values.reason}, freeze: true,
                    callback(r) {
                        const result = r.message;
                        if (!current() || !result || result.renewal_id !== renewal_id || result.chain_id !== candidate ||
                            result.active !== true || typeof result.unit_id !== "string" ||
                            !/^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/.test(result.unit_id)) return;
                        frappe.msgprint({title: label, message: result.message, indicator: "blue"});
                        frm.reload_doc();
                    }, always() { busy = false; }});
            });
        }, label, label);
    });
}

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

function add_renewal_followup_operations(frm, token) {
    const labels = ["Run Renewal Compliance Checks", "Request Final Renewal CSID"];
    labels.forEach(label => frm.remove_custom_button(__(label)));
    if (frm.is_new() || !(frappe.user_roles || []).includes("System Manager") ||
        !frm.doc.pending_owner_key || frm.doc.state !== "RENEWAL_CCSID_READY" || frm.doc.final_attempt) return;
    const renewal_id = frm.doc.name, old_chain = frm.doc.old_chain;
    const current = () => saved_renewal_form_is_current(frm, token, renewal_id, old_chain, "RENEWAL_CCSID_READY");
    let busy = false;
    const run = operation => {
        if (!current() || busy) return;
        busy = true;
        frappe.call({method: "zatca_erpgulf.zatca_erpgulf.renewal_operations.run_saved_renewal_operation",
            type: "POST", args: {renewal_id, operation}, freeze: true,
            callback(r) {
                if (!current() || !r.message || r.message.renewal_id !== renewal_id ||
                    r.message.operation !== operation || r.message.candidate_active !== false) return;
                const result = r.message;
                let message = result.message;
                if (operation === "checks") {
                    if (!Array.isArray(result.results) || ![3, 6].includes(result.results.length) ||
                        !Number.isInteger(result.passed) || !Number.isInteger(result.failed) ||
                        result.passed < 0 || result.failed < 0 || result.passed + result.failed !== result.results.length ||
                        result.results.some(row => !["PASS", "REVIEW"].includes(row.status) ||
                            typeof row.type !== "string" || typeof row.message !== "string")) return;
                    const esc = value => frappe.utils.escape_html(String(value));
                    message = esc(message) + "<table class='table table-bordered'><thead><tr><th>" +
                        esc(__("Validation Type")) + "</th><th>" + esc(__("Status")) + "</th><th>" +
                        esc(__("Message")) + "</th></tr></thead><tbody>" + result.results.map(row =>
                            "<tr><td>" + esc(__(row.type)) + "</td><td>" + esc(__(row.status)) +
                            "</td><td>" + esc(row.message) + "</td></tr>").join("") + "</tbody></table>";
                } else if (result.state !== "RENEWAL_FINAL_READY" || typeof result.candidate_epoch_id !== "string" ||
                    !/^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/.test(result.candidate_epoch_id)) return;
                frappe.msgprint({title: __(operation === "checks" ? labels[0] : labels[1]), message,
                    indicator: operation === "checks" && result.failed ? "orange" : "blue"});
                frm.reload_doc();
            }, always() { busy = false; }});
    };
    [["checks", labels[0], "Send the required onboarding test documents using the saved pending Compliance certificate? No Sales Invoice will be created and current credentials will stay unchanged."],
     ["final", labels[1], "Request the final renewal certificate after the server verifies all required check receipts? Current credentials and invoice counters will stay unchanged until a separate activation."]]
        .forEach(([operation, label, question]) => frm.add_custom_button(__(label), () => {
            if (!current() || busy) return;
            frappe.confirm(__(question), () => run(operation));
        }));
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
