// Explicit inspection and local prepare-only approval; no authority sending.
frappe.ui.form.on("ZATCA Legacy Delivery Review", {
    refresh(frm) {
        const label = __("Inspect Recovery History");
        const prepareLabel = __("Prepare Legacy Correction Locally");
        const printLabel = __("Review Historical Print Source");
        frm.remove_custom_button(label);
        frm.remove_custom_button(prepareLabel);
        frm.remove_custom_button(printLabel);
        const token = (frm.__zatca_recovery_token || 0) + 1;
        frm.__zatca_recovery_token = token;
        if (frm.is_new() || !(frappe.user_roles || []).includes("System Manager")) return;
        const record_id = frm.doc.name;
        const current = () => {
            const route = typeof frappe.get_route === "function" ? frappe.get_route() : null;
            return frm.__zatca_recovery_token === token && frm.doc.name === record_id && !frm.is_dirty() &&
                (frappe.user_roles || []).includes("System Manager") &&
                Array.isArray(route) && route.length === 3 && route[0] === "Form" &&
                route[1] === "ZATCA Legacy Delivery Review" && route[2] === record_id;
        };
        let busy = false;
        frm.add_custom_button(printLabel, () => {
            if (!current() || busy) return;
            frappe.prompt([{fieldname: "reason", fieldtype: "Small Text", reqd: 1,
                label: __("Historical Print Review Reason"),
                description: __("Review the current saved invoice against its captured XML before approving. The captured XML will be retained as its print copy for users allowed to read the invoice. Acceptance still requires the saved response evidence. Nothing will be sent.")}], values => {
                if (!current() || busy || typeof values.reason !== "string" || !values.reason.trim()) return;
                busy = true;
                frappe.call({method: "zatca_erpgulf.zatca_erpgulf.legacy_publication.review_saved_historical_publication",
                    type: "POST", freeze: true, args: {record_id, reason: values.reason}, callback(r) {
                        if (!current() || !r.message || r.message.record_id !== record_id ||
                            r.message.status !== "REVIEWED" || r.message.accepted !== false ||
                            !Number.isInteger(r.message.version) || r.message.version < 1 || r.message.version > 64 ||
                            typeof r.message.publication_id !== "string" ||
                            !/^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/.test(r.message.publication_id)) return;
                        frappe.msgprint({title: printLabel, message: r.message.message, indicator: "blue"});
                        frm.reload_doc();
                    }, always() {busy = false;}});
            }, printLabel, __("Review and Retain"));
        });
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
        frm.add_custom_button(prepareLabel, () => {
            if (!current() || busy) return;
            busy = true;
            let awaitingApproval = false;
            frappe.call({method: "zatca_erpgulf.zatca_erpgulf.legacy_recovery.inspect_saved_recovery",
                type: "GET", args: {record_id}, freeze: true,
                callback(r) {
                    if (!current() || !r.message || r.message.record_id !== record_id) return;
                    const saved = r.message;
                    if (saved.linked_correction_present === true) {
                        frappe.msgprint({title: __("Legacy Corrected XML Preparation"), indicator: "blue",
                            message: __("A linked correction already exists. Review its preparation request or current invoice instead of registering another correction. The rejected original remains preserved.")});
                        return;
                    }
                    if (saved.outcome !== "VALIDATION_REJECTED" || saved.unknown_attempts !== 0 ||
                            typeof saved.attempt_id !== "string" || !saved.attempt_id ||
                            typeof saved.fence_token !== "string" || !saved.fence_token) {
                        frappe.msgprint({title: __("Legacy Corrected XML Preparation"), indicator: "orange",
                            message: __("Review a confirmed rejection with no unresolved attempts before preparing its correction. No request was registered.")});
                        return;
                    }
                    awaitingApproval = true;
                    frappe.confirm(__("Register a background request to prepare corrected XML from the current saved invoice data? The rejected original will be preserved. This does not send anything to ZATCA."), () => {
                        if (!current()) {busy = false; return;}
                        frappe.call({method: "zatca_erpgulf.zatca_erpgulf.legacy_corrected_preparation.queue_legacy_corrected_preparation",
                            type: "POST", args: {record_id, attempt_id: saved.attempt_id, fence_token: saved.fence_token}, freeze: true,
                            callback(result) {
                                if (!current() || !result.message || result.message.record_id !== record_id) return;
                                let message = result.message.message;
                                const request = result.message.request_id;
                                if (typeof request === "string" && /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/.test(request)) {
                                    message += '<br><a href="/app/zatca-submission-intent/' + encodeURIComponent(request) + '">' +
                                        __("View Preparation Request") + '</a>';
                                }
                                frappe.msgprint({title: __("Legacy Corrected XML Preparation"),
                                    message, indicator: "blue"});
                            }, always() {busy = false;}});
                    }, () => {busy = false;});
                }, always() {if (!awaitingApproval) busy = false;}});
        });
    }
});
