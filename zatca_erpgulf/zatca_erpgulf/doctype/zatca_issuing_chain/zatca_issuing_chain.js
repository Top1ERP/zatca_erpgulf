// Explicit local history steps. Refresh never captures, audits or sends anything.
frappe.ui.form.on("ZATCA Issuing Chain", {
    refresh(frm) {
        const actions = [
            ["Capture Next History Page", "capture"],
            ["Audit Captured History", "audit"],
            ["Restart Captured History Audit", "restart-audit"]
        ];
        actions.forEach(([label]) => frm.remove_custom_button(__(label)));
        const token = (frm.__zatca_history_token || 0) + 1;
        frm.__zatca_history_token = token;
        add_captured_xml_download(frm, token);
        add_legacy_delivery_review(frm, token);
        add_captured_source_reference_restore(frm, token);
        add_captured_financial_comparison(frm, token);
        add_native_renewal_preparation(frm, token);
        add_initial_epoch_activation(frm, token);
        if (frm.is_new() || !(frappe.user_roles || []).includes("System Manager") ||
            frm.doc.registration_kind !== "LEGACY_REVIEWED" || frm.doc.active ||
            frm.doc.state_version !== 0 || !frm.doc.registration_review_key) return;
        const review_id = frm.doc.name;
        const current = () => frm.__zatca_history_token === token && frm.doc.name === review_id &&
            native_chain_route_is_current(review_id) &&
            !frm.is_dirty() && !frm.doc.active && frm.doc.state_version === 0 &&
            frm.doc.registration_kind === "LEGACY_REVIEWED" && !!frm.doc.registration_review_key;
        let busy = false;
        for (const [label, operation] of actions) {
            frm.add_custom_button(__(label), () => {
                if (!current() || busy) return;
                const run = () => {
                    if (!current() || busy) return;
                    busy = true;
                    frappe.call({
                        method: "zatca_erpgulf.zatca_erpgulf.history_review_actions.review_saved_history",
                        type: "POST", args: {review_id, operation}, freeze: true,
                        callback(r) {
                            if (!current() || !r.message || r.message.review_id !== review_id ||
                                !["CAPTURED", "CAPTURE_EXHAUSTED", "AUDITED"].includes(r.message.status)) return;
                            frappe.msgprint({title: __("Saved History Review"),
                                message: r.message.message, indicator: "blue"});
                            frm.reload_doc();
                        },
                        always() { busy = false; }
                    });
                };
                if (operation === "restart-audit") {
                    frappe.confirm(__("Restart the local audit from the current captured head? The saved checkpoint will be replaced; captured pages remain retained. Nothing will be sent to ZATCA."), run);
                } else run();
            });
        }
    }
});

function add_captured_financial_comparison(frm, token) {
    const label = __("Compare Captured Financial XML");
    frm.remove_custom_button(label);
    if (frm.is_new() || !(frappe.user_roles || []).includes("System Manager") ||
        frm.doc.registration_kind !== "LEGACY_REVIEWED") return;
    const review_id = frm.doc.name, version = frm.doc.state_version;
    const current = () => frm.__zatca_history_token === token && frm.doc.name === review_id &&
        native_chain_route_is_current(review_id) && !frm.is_dirty() &&
        (frappe.user_roles || []).includes("System Manager") &&
        frm.doc.registration_kind === "LEGACY_REVIEWED" && frm.doc.state_version === version;
    let busy = false;
    frm.add_custom_button(label, () => {
        if (!current() || busy) return;
        const dialog = new frappe.ui.Dialog({title: label,
            fields: legacy_capture_fields(key => dialog.get_value(key),
                "Compare the saved captured original with current financial builders. This does not change the invoice, authorize printing or send anything."),
            primary_action_label: __("Compare"), primary_action(values) {
                if (!current() || busy || !["Sales Invoice", "POS Invoice"].includes(values.invoice_type) ||
                    !values.invoice_name || !values.file_id) return;
                busy = true;
                const args = {review_id, doctype: values.invoice_type, invoice_name: values.invoice_name, file_id: values.file_id};
                frappe.call({method: "zatca_erpgulf.zatca_erpgulf.legacy_financial_review.compare_saved_financial_xml",
                    type: "POST", freeze: true, args, callback(r) {
                        const result = r.message;
                        if (!current() || !result || result.review_id !== review_id ||
                            result.source_doctype !== args.doctype || result.source_name !== args.invoice_name ||
                            result.file_id !== args.file_id || result.accepted !== false || result.print_ready !== false ||
                            !["IDENTICAL", "VALUE_EQUIVALENT", "DIFFERENT"].includes(result.status)) return;
                        dialog.hide();
                        frappe.msgprint({title: label, message: result.message,
                            indicator: result.status === "DIFFERENT" ? "orange" : "blue"});
                    }, always() {busy = false;}});
            }});
        dialog.show();
    });
}

function add_captured_source_reference_restore(frm, token) {
    const label = __("Restore Captured Source References");
    frm.remove_custom_button(label);
    if (frm.is_new() || !(frappe.user_roles || []).includes("System Manager") ||
        frm.doc.registration_kind !== "LEGACY_REVIEWED") return;
    const review_id = frm.doc.name, version = frm.doc.state_version;
    const current = () => frm.__zatca_history_token === token && frm.doc.name === review_id &&
        native_chain_route_is_current(review_id) && !frm.is_dirty() &&
        (frappe.user_roles || []).includes("System Manager") &&
        frm.doc.registration_kind === "LEGACY_REVIEWED" && frm.doc.state_version === version;
    let busy = false;
    frm.add_custom_button(label, () => {
        if (!current() || busy) return;
        const dialog = new frappe.ui.Dialog({title: label, fields: [
            {fieldtype: "HTML", options: __("Restore only source references from the saved root or one captured page. Leave the page blank for the root. This does not confirm acceptance or send anything to ZATCA.")},
            {fieldname: "page_id", fieldtype: "Link", options: "ZATCA Legacy History Page",
                label: __("Captured History Page (optional)"),
                get_query: () => ({filters: {review_id}})}
        ], primary_action_label: __("Restore References"), primary_action(values) {
            const page_id = values.page_id || null;
            if (!current() || busy || (page_id !== null && !/^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/.test(page_id))) return;
            busy = true;
            const args = {review_id};
            if (page_id !== null) args.page_id = page_id;
            frappe.call({method: "zatca_erpgulf.zatca_erpgulf.legacy_source_reference_restore.restore_saved_source_references",
                type: "POST", freeze: true, args, callback(r) {
                    const result = r.message;
                    if (!current() || !result || result.review_id !== review_id || result.page_id !== page_id ||
                        result.status !== "REFERENCES_VERIFIED" || result.accepted !== false ||
                        !Number.isInteger(result.source_count) || result.source_count < 1 || result.source_count > 1024) return;
                    dialog.hide();
                    frappe.msgprint({title: label, message: result.message, indicator: "blue"});
                    frm.reload_doc();
                }, always() {busy = false;}});
        }});
        dialog.show();
    });
}

function legacy_capture_fields(get_value, description) {
    return [
        {fieldname: "invoice_type", fieldtype: "Select", reqd: 1,
            label: __("Invoice Type"), options: ["Sales Invoice", "POS Invoice"]},
        {fieldname: "invoice_name", fieldtype: "Dynamic Link", options: "invoice_type", reqd: 1,
            label: __("Invoice"), description: __(description)},
        {fieldname: "file_id", fieldtype: "Link", options: "File", reqd: 1,
            label: __("Captured XML Attachment"),
            get_query: () => ({filters: {attached_to_doctype: get_value("invoice_type"),
                attached_to_name: get_value("invoice_name"), is_private: 1}})}
    ];
}

function add_captured_xml_download(frm, token) {
    const label = __("Download Captured Legacy XML");
    frm.remove_custom_button(label);
    if (frm.is_new() || !(frappe.user_roles || []).includes("System Manager") ||
        frm.doc.registration_kind !== "LEGACY_REVIEWED") return;
    const review_id = frm.doc.name, version = frm.doc.state_version;
    const current = () => frm.__zatca_history_token === token && frm.doc.name === review_id &&
        native_chain_route_is_current(review_id) && !frm.is_dirty() &&
        frm.doc.registration_kind === "LEGACY_REVIEWED" && frm.doc.state_version === version;
    frm.add_custom_button(label, () => {
        if (!current()) return;
        const dialog = new frappe.ui.Dialog({title: label,
            fields: legacy_capture_fields(key => dialog.get_value(key),
                "Download exact captured XML for inspection. This does not confirm ZATCA acceptance."),
            primary_action_label: __("Download"), primary_action(values) {
            if (!current() || !["Sales Invoice", "POS Invoice"].includes(values.invoice_type) ||
                !values.invoice_name || !values.file_id) return;
            const args = {review_id, doctype: values.invoice_type,
                invoice_name: values.invoice_name, file_id: values.file_id};
            const query = Object.entries(args).map(([key, value]) =>
                encodeURIComponent(key) + "=" + encodeURIComponent(value)).join("&");
            window.open("/api/method/zatca_erpgulf.zatca_erpgulf.legacy_archive.download_captured_xml?" +
                query, "_blank", "noopener,noreferrer");
            dialog.hide();
        }});
        dialog.show();
    });
}

function add_legacy_delivery_review(frm, token) {
    const label = __("Prepare Legacy Delivery Review");
    frm.remove_custom_button(label);
    if (frm.is_new() || !(frappe.user_roles || []).includes("System Manager") ||
        frm.doc.registration_kind !== "LEGACY_REVIEWED") return;
    const review_id = frm.doc.name, version = frm.doc.state_version;
    const current = () => frm.__zatca_history_token === token && frm.doc.name === review_id &&
        native_chain_route_is_current(review_id) && !frm.is_dirty() &&
        frm.doc.registration_kind === "LEGACY_REVIEWED" && frm.doc.state_version === version;
    let busy = false;
    frm.add_custom_button(label, () => {
        if (!current() || busy) return;
        const dialog = new frappe.ui.Dialog({title: label,
            fields: [...legacy_capture_fields(key => dialog.get_value(key),
                "Save a local review of the captured original. Its previous submission outcome remains unconfirmed. Nothing will be sent."),
                {fieldname: "reason", fieldtype: "Small Text", reqd: 1, label: __("Legacy Delivery Review Reason")}],
            primary_action_label: __("Save Local Review"), primary_action(values) {
                if (!current() || busy || !["Sales Invoice", "POS Invoice"].includes(values.invoice_type) ||
                    !values.invoice_name || !values.file_id || !values.reason) return;
                busy = true;
                const args = {review_id, doctype: values.invoice_type,
                    invoice_name: values.invoice_name, file_id: values.file_id, reason: values.reason};
                frappe.call({method: "zatca_erpgulf.zatca_erpgulf.legacy_delivery_review.prepare_saved_delivery_review",
                    type: "POST", freeze: true, args,
                    callback(r) {
                        if (!current() || !r.message || r.message.outcome !== "UNCONFIRMED" || !r.message.record_id ||
                            r.message.review_id !== review_id || r.message.source_doctype !== args.doctype ||
                            r.message.source_name !== args.invoice_name || r.message.file_id !== args.file_id) return;
                        dialog.hide();
                        frappe.msgprint({title: label, message: r.message.message, indicator: "blue",
                            primary_action: {label: __("View Local Delivery Review"),
                                action() {frappe.set_route("Form", "ZATCA Legacy Delivery Review", r.message.record_id);}}});
                    }, always() {busy = false;}});
            }});
        dialog.show();
    });
}

function add_native_renewal_preparation(frm, token) {
    const label = __("Prepare Certificate Renewal");
    frm.remove_custom_button(label);
    if (frm.is_new() || !(frappe.user_roles || []).includes("System Manager") ||
        frm.doc.active !== 1 || !frm.doc.active_owner_key) return;
    const chain_id = frm.doc.name;
    const owner_key = frm.doc.active_owner_key;
    let busy = false;
    const current = () => frm.__zatca_history_token === token && frm.doc.name === chain_id &&
        native_chain_route_is_current(chain_id) &&
        !frm.is_dirty() && frm.doc.active === 1 && frm.doc.active_owner_key === owner_key;
    frm.add_custom_button(label, () => {
        if (!current() || busy) return;
        frappe.prompt([{fieldname: "reason", fieldtype: "Small Text", reqd: 1,
            label: __("Renewal Preparation Reason"),
            description: __("Prepare a separate key and CSR locally. The current certificate and invoice counter will not be replaced, and no request will be sent to ZATCA.")}], values => {
            if (!current() || busy) return;
            busy = true;
            frappe.call({
                method: "zatca_erpgulf.zatca_erpgulf.native_renewal.prepare_certificate_renewal",
                type: "POST", args: {chain_id, reason: values.reason}, freeze: true,
                callback(r) {
                    if (!current() || !r.message || r.message.old_chain !== chain_id ||
                        r.message.state !== "CSR_READY" || !r.message.renewal_id) return;
                    const renewal_id = r.message.renewal_id;
                    frappe.msgprint({title: __("Certificate Renewal Preparation"),
                        message: r.message.message, indicator: "blue",
                        primary_action: {label: __("View Pending Renewal"),
                            action() { frappe.set_route("Form", "ZATCA CSID Renewal", renewal_id); }}});
                    frm.reload_doc();
                },
                always() { busy = false; }
            });
        }, __("Prepare Certificate Renewal"), __("Prepare Renewal Locally"));
    });
}

function native_chain_route_is_current(name) {
    if (typeof frappe.get_route !== "function") return false;
    const route = frappe.get_route();
    return Array.isArray(route) && route.length === 3 && route[0] === "Form" &&
        route[1] === "ZATCA Issuing Chain" && route[2] === name;
}

function add_initial_epoch_activation(frm, token) {
    const label = __("Activate Initial CSID Epoch");
    frm.remove_custom_button(label);
    if (frm.is_new() || !(frappe.user_roles || []).includes("System Manager") ||
        frm.doc.registration_kind !== "NEW_EGS" || frm.doc.active ||
        frm.doc.activation_header || frm.doc.activation_ciphertext ||
        frm.doc.onboarding_state !== "FINAL_READY" || frm.doc.epoch_number !== 1 ||
        frm.doc.native_unit_id !== frm.doc.name) return;
    const chain_id = frm.doc.name, unit_id = frm.doc.native_unit_id;
    let busy = false;
    const current = () => frm.__zatca_history_token === token && frm.doc.name === chain_id &&
        native_chain_route_is_current(chain_id) && !frm.is_dirty() && !frm.doc.active &&
        !frm.doc.activation_header && !frm.doc.activation_ciphertext &&
        frm.doc.registration_kind === "NEW_EGS" && frm.doc.onboarding_state === "FINAL_READY" &&
        frm.doc.native_unit_id === unit_id && frm.doc.epoch_number === 1;
    frm.add_custom_button(label, () => {
        if (!current() || busy) return;
        frappe.prompt([{fieldname: "reason", fieldtype: "Small Text", reqd: 1,
            label: __("Initial Epoch Activation Reason"),
            description: __("Activate this new certificate's first local ledger after review. No invoice will be created or sent. Existing history will not be reset.")}], values => {
            if (!current() || busy) return;
            busy = true;
            frappe.call({method: "zatca_erpgulf.zatca_erpgulf.initial_epoch_activation.activate_saved_initial_epoch",
                type: "POST", args: {chain_id, reason: values.reason}, freeze: true,
                callback(r) {
                    if (!current() || !r.message || r.message.chain_id !== chain_id ||
                        r.message.unit_id !== unit_id || r.message.active !== true ||
                        typeof r.message.last_icv !== "string" || r.message.last_icv.length > 64 ||
                        !/^(0|[1-9][0-9]*)$/.test(r.message.last_icv)) return;
                    frappe.msgprint({title: __("Initial CSID Epoch Activation"), message: r.message.message, indicator: "blue"});
                    frm.reload_doc();
                }, always() { busy = false; }});
        }, label, __("Activate Local Epoch"));
    });
}
