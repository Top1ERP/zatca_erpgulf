/* Synthetic local-renewal form only; no installed site, browser or authority. */
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");
const {catalog} = require("./test_company_compliance_messages.js");
const source = fs.readFileSync(path.resolve(__dirname, "../doctype/zatca_csid_renewal/zatca_csid_renewal.js"), "utf8");
let count = 0;

function setup(lang, state = "CSR_READY") {
    const c = {buttons: new Map(), calls: [], messages: [], reloads: 0, dirty: false, fresh: false,
        route: ["Form", "ZATCA CSID Renewal", "RENEWAL"]};
    const t = key => {if (lang !== "ar") return key; assert.ok(catalog.has(key), key); return catalog.get(key);};
    c.frm = {doc: {name: "RENEWAL", old_chain: "OLD-CHAIN", pending_owner_key: "OWNER", state},
        is_new: () => c.fresh, is_dirty: () => c.dirty,
        add_custom_button(label, action) {c.buttons.set(label, action);},
        remove_custom_button(label) {c.buttons.delete(label);}, reload_doc() {c.reloads++;},
        save() {assert.fail("No generic renewal or invoice save");}};
    c.frappe = {user_roles: ["System Manager"], get_route: () => c.route,
        ui: {form: {on(dt, handlers) {assert.equal(dt, "ZATCA CSID Renewal"); c.refresh = () => handlers.refresh(c.frm);}}},
        confirm(message, yes) {c.confirmation = message; c.confirm = yes;},
        prompt(options, accept) {assert.equal(options.fieldname, "reason"); c.prompt = accept;},
        call(options) {c.calls.push(options);}, msgprint(options) {c.messages.push(options);},
        utils: {escape_html(value) {return String(value).replace(/[&<>"']/g, ch => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[ch]));}}};
    vm.runInNewContext(source, {frappe: c.frappe, __: t});
    c.click = label => c.buttons.get(t(label))();
    c.reply = {message: {renewal_id: "RENEWAL", old_chain: "OLD-CHAIN", state: "PAUSED_LOCAL",
        drain_verified: false, message: "TRANSLATED SUMMARY"}};
    return c;
}

for (const lang of ["en", "ar"]) {
    for (const fault of ["none", "dirty", "route", "refresh", "candidate", "state", "id", "active", "unit"]) {
        const candidate = "30000000-0000-4000-8000-000000000007";
        const c = setup(lang, "RENEWAL_FINAL_READY"); c.frm.doc.candidate_epoch_id = candidate; c.refresh();
        assert.equal(c.calls.length, 0); c.click("Activate Renewed CSID Epoch");
        assert.equal(c.calls.length, 0); c.prompt({reason: "SYNTHETIC REVIEW"});
        assert.equal(c.calls.length, 0); c.confirm(); c.confirm(); assert.equal(c.calls.length, 1);
        const call = c.calls[0];
        assert.equal(call.method, "zatca_erpgulf.zatca_erpgulf.renewal_activation.activate_saved_renewal_epoch");
        assert.equal(call.type, "POST");
        assert.deepEqual(JSON.parse(JSON.stringify(call.args)), {renewal_id: "RENEWAL", reason: "SYNTHETIC REVIEW"});
        const reply = {renewal_id: "RENEWAL", chain_id: candidate, unit_id: "30000000-0000-4000-8000-000000000001",
            active: true, reused: false, last_icv: "0", message: "TRANSLATED SUMMARY"};
        if (fault === "dirty") c.dirty = true;
        if (fault === "route") c.route = ["List", "Company"];
        if (fault === "refresh") c.refresh();
        if (fault === "candidate") c.frm.doc.candidate_epoch_id = "OTHER";
        if (fault === "state") c.frm.doc.state = "ACTIVATED_LOCAL";
        if (fault === "id") reply.renewal_id = "OTHER";
        if (fault === "active") reply.active = false;
        if (fault === "unit") reply.unit_id = "INVALID";
        call.callback({message: reply}); call.always();
        assert.equal(c.messages.length, fault === "none" ? 1 : 0);
        assert.equal(c.reloads, fault === "none" ? 1 : 0); count++;
    }
    for (const fault of ["dirty", "candidate", "refresh", "reason"]) {
        const c = setup(lang, "RENEWAL_FINAL_READY");
        c.frm.doc.candidate_epoch_id = "30000000-0000-4000-8000-000000000007"; c.refresh();
        c.click("Activate Renewed CSID Epoch");
        if (fault === "dirty") c.dirty = true;
        if (fault === "candidate") c.frm.doc.candidate_epoch_id = "OTHER";
        if (fault === "refresh") c.refresh();
        c.prompt({reason: fault === "reason" ? " " : "SYNTHETIC REVIEW"});
        assert.equal(c.confirm, undefined); assert.equal(c.calls.length, 0); count++;
    }
    for (const operation of ["checks", "final"]) {
        const c = setup(lang, "RENEWAL_CCSID_READY"); c.refresh();
        const label = operation === "checks" ? "Run Renewal Compliance Checks" : "Request Final Renewal CSID";
        c.click(label); assert.equal(c.calls.length, 0); c.confirm(); c.confirm();
        assert.equal(c.calls.length, 1); const call = c.calls[0];
        assert.equal(call.method, "zatca_erpgulf.zatca_erpgulf.renewal_operations.run_saved_renewal_operation");
        assert.deepEqual(JSON.parse(JSON.stringify(call.args)), {renewal_id: "RENEWAL", operation});
        const reply = {renewal_id: "RENEWAL", operation, candidate_active: false, message: "TRANSLATED SUMMARY"};
        if (operation === "checks") Object.assign(reply, {passed: 3, failed: 0,
            results: ["Standard Invoice", "Standard Credit Note", "Standard Debit Note"].map(type => ({type, status: "PASS", message: "<PRIVATE>"}))});
        else Object.assign(reply, {state: "RENEWAL_FINAL_READY", candidate_epoch_id: "30000000-0000-4000-8000-000000000006"});
        call.callback({message: reply}); call.always();
        assert.equal(c.messages.length, 1); assert.equal(c.reloads, 1);
        if (operation === "checks") {assert.ok(c.messages[0].message.includes("&lt;PRIVATE&gt;")); assert.ok(!c.messages[0].message.includes("<PRIVATE>"));}
        count++;
    }
    for (const fault of ["dirty", "route", "refresh", "state", "active", "id", "operation", "counts"]) {
        const c = setup(lang, "RENEWAL_CCSID_READY"); c.refresh(); c.click("Run Renewal Compliance Checks"); c.confirm();
        const reply = {renewal_id: "RENEWAL", operation: "checks", candidate_active: false, passed: 3, failed: 0,
            results: ["Standard Invoice", "Standard Credit Note", "Standard Debit Note"].map(type => ({type, status: "PASS", message: "SAFE"})), message: "SAFE"};
        if (fault === "dirty") c.dirty = true;
        if (fault === "route") c.route = ["List", "Company"];
        if (fault === "refresh") c.refresh();
        if (fault === "state") c.frm.doc.state = "RENEWAL_FINAL_PENDING";
        if (fault === "active") reply.candidate_active = true;
        if (fault === "id") reply.renewal_id = "OTHER";
        if (fault === "operation") reply.operation = "final";
        if (fault === "counts") reply.passed = 6;
        c.calls[0].callback({message: reply}); c.calls[0].always();
        assert.equal(c.messages.length, 0); assert.equal(c.reloads, 0); count++;
    }
    for (const fault of ["none", "route", "refresh", "dirty", "claim", "global-drain"]) {
        const c = setup(lang, "PAUSED_LOCAL"); c.refresh();
        assert.equal(c.calls.length, 0); c.click("Review Native Delivery Readiness"); c.click("Review Native Delivery Readiness");
        assert.equal(c.calls.length, 1); const call = c.calls[0];
        assert.equal(call.method, "zatca_erpgulf.zatca_erpgulf.renewal_readiness.review_saved_native_readiness");
        const reply = {renewal_id: "RENEWAL", old_chain: "OLD-CHAIN", native_delivery_closed: true,
            drain_verified: false, message: "TRANSLATED COUNTS"};
        if (fault === "route") c.route = ["List", "Company"];
        if (fault === "refresh") c.refresh();
        if (fault === "dirty") c.dirty = true;
        if (fault === "claim") reply.renewal_id = "OTHER";
        if (fault === "global-drain") reply.drain_verified = true;
        call.callback({message: reply}); call.always();
        assert.equal(c.messages.length, fault === "none" ? 1 : 0); assert.equal(c.reloads, 0); count++;
    }
    for (const state of ["RENEWAL_RESPONSE", "RENEWAL_CCSID_READY", "RENEWAL_FINAL_RESPONSE", "RENEWAL_FINAL_READY"]) {
        const c = setup(lang, state); c.refresh();
        assert.equal(c.calls.length, 0); assert.equal(c.buttons.size, state === "RENEWAL_CCSID_READY" ? 3 : 1);
        c.click("Review Saved Renewal Response"); c.click("Review Saved Renewal Response");
        assert.equal(c.calls.length, 1);
        const call = c.calls[0];
        assert.equal(call.method, "zatca_erpgulf.zatca_erpgulf.renewal_response_review.review_saved_renewal_response");
        assert.deepEqual(JSON.parse(JSON.stringify(call.args)), {renewal_id: "RENEWAL"});
        const final = ["RENEWAL_FINAL_RESPONSE", "RENEWAL_FINAL_READY"].includes(state);
        call.callback({message: {renewal_id: "RENEWAL", old_chain: "OLD-CHAIN", state: final ? "RENEWAL_FINAL_READY" : "RENEWAL_CCSID_READY",
            candidate_active: false, candidate_epoch_id: final ? "30000000-0000-4000-8000-000000000006" : null,
            message: "TRANSLATED REVIEW"}});
        call.always(); assert.equal(c.messages.length, 1); assert.equal(c.reloads, 1); count++;
    }
    for (const fault of ["route", "refresh", "dirty", "id", "chain", "activation", "state", "missing-epoch", "extra-epoch", "invalid-epoch"]) {
        const c = setup(lang, "RENEWAL_RESPONSE"); c.refresh(); c.click("Review Saved Renewal Response");
        const reply = {renewal_id: "RENEWAL", old_chain: "OLD-CHAIN", state: "RENEWAL_CCSID_READY", candidate_active: false,candidate_epoch_id:null};
        if (fault === "route") c.route = ["List", "Company"];
        if (fault === "refresh") c.refresh();
        if (fault === "dirty") c.dirty = true;
        if (fault === "id") reply.renewal_id = "OTHER";
        if (fault === "chain") reply.old_chain = "OTHER";
        if (fault === "activation") reply.candidate_active = true;
        if (fault === "state") reply.state = "RENEWAL_PENDING";
        if (fault === "missing-epoch") reply.state = "RENEWAL_FINAL_READY";
        if (fault === "extra-epoch") reply.candidate_epoch_id = "30000000-0000-4000-8000-000000000006";
        if (fault === "invalid-epoch") {reply.state = "RENEWAL_FINAL_READY";reply.candidate_epoch_id = "INVALID";}
        c.calls[0].callback({message: reply}); c.calls[0].always();
        assert.equal(c.messages.length, 0); assert.equal(c.reloads, 0); count++;
    }
    for (const [state, label, operation] of [["CSR_READY", "Pause Issuer for Renewal", "pause"],
        ["PAUSED_LOCAL", "Review Local Issuer Pause", "pause"], ["PAUSED_LOCAL", "Resume Issuer and Cancel Preparation", "cancel"]]) {
        const c = setup(lang, state); c.refresh(); assert.equal(c.calls.length, 0);
        c.click(label);
        if (label !== "Review Local Issuer Pause") {assert.equal(c.calls.length, 0); c.confirm();}
        assert.equal(c.calls.length, 1); const call = c.calls[0];
        assert.equal(call.type, "POST"); assert.equal(call.freeze, true);
        assert.equal(call.method, "zatca_erpgulf.zatca_erpgulf.renewal_pause.review_renewal_pause");
        assert.deepEqual(JSON.parse(JSON.stringify(call.args)), {renewal_id: "RENEWAL", operation});
        if (operation === "cancel") c.reply.message.state = "CANCELLED_LOCAL";
        call.callback(c.reply); call.always();
        assert.equal(c.messages.length, 1); assert.equal(c.reloads, 1);
        assert.equal(c.messages[0].message, "TRANSLATED SUMMARY"); count++;
    }
    for (const reason of ["new", "role", "slot", "cancelled", "remote-state"]) {
        const c = setup(lang);
        if (reason === "new") c.fresh = true;
        if (reason === "role") c.frappe.user_roles = [];
        if (reason === "slot") c.frm.doc.pending_owner_key = null;
        if (reason === "cancelled") c.frm.doc.state = "CANCELLED_LOCAL";
        if (reason === "remote-state") c.frm.doc.state = "RENEWAL_PENDING";
        c.refresh(); assert.equal(c.buttons.size, 0); assert.equal(c.calls.length, 0); count++;
    }
    for (const reason of ["dirty", "route", "refresh", "state", "old-chain", "response-id", "response-chain", "response-drain", "response-state"]) {
        const c = setup(lang, "PAUSED_LOCAL"); c.refresh(); c.click("Review Local Issuer Pause");
        if (reason === "dirty") c.dirty = true;
        if (reason === "route") c.route = ["List", "Company"];
        if (reason === "refresh") c.refresh();
        if (reason === "state") c.frm.doc.state = "RENEWAL_PENDING";
        if (reason === "old-chain") c.frm.doc.old_chain = "OTHER";
        if (reason === "response-id") c.reply.message.renewal_id = "OTHER";
        if (reason === "response-chain") c.reply.message.old_chain = "OTHER";
        if (reason === "response-drain") c.reply.message.drain_verified = true;
        if (reason === "response-state") c.reply.message.state = "CANCELLED_LOCAL";
        c.calls[0].callback(c.reply); c.calls[0].always();
        assert.equal(c.messages.length, 0); assert.equal(c.reloads, 0); count++;
    }
    const changed = setup(lang); changed.refresh(); changed.click("Pause Issuer for Renewal");
    changed.dirty = true; changed.confirm(); assert.equal(changed.calls.length, 0); count++;
    const failed = setup(lang, "PAUSED_LOCAL"); failed.refresh(); failed.click("Review Local Issuer Pause");
    failed.click("Review Local Issuer Pause"); assert.equal(failed.calls.length, 1);
    failed.calls[0].always(); failed.click("Review Local Issuer Pause"); assert.equal(failed.calls.length, 2); count++;
}
console.log("Local renewal pause: " + count + " synthetic cases passed");
