/* Saved-chain financial comparison in English/Arabic; no site or network. */
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");
const {catalog} = require("./test_company_compliance_messages.js");
const source = fs.readFileSync(path.resolve(__dirname,
    "../doctype/zatca_issuing_chain/zatca_issuing_chain.js"), "utf8");
let count = 0;
function setup(lang, state = 0) {
    const c = {buttons: new Map(), calls: [], messages: [], dialogs: [], dirty: false, fresh: false};
    c.t = key => {if (lang !== "ar") return key; assert.ok(catalog.has(key), key); return catalog.get(key);};
    c.frm = {doc: {name: "REVIEW", registration_kind: "LEGACY_REVIEWED", active: state === 1 ? 1 : 0,
        state_version: state, registration_review_key: state === 0 ? "OWNER" : null},
        is_new: () => c.fresh, is_dirty: () => c.dirty,
        add_custom_button(label, action) {c.buttons.set(label, action);},
        remove_custom_button(label) {c.buttons.delete(label);}, reload_doc() {assert.fail("Read only");},
        save() {assert.fail("No save");}};
    c.route = ["Form", "ZATCA Issuing Chain", "REVIEW"];
    c.values = {invoice_type: "Sales Invoice", invoice_name: "INV عربي", file_id: "PRIVATE FILE"};
    c.frappe = {user_roles: ["System Manager"], get_route: () => c.route,
        ui: {form: {on(dt, handlers) {c.refresh = () => handlers.refresh(c.frm);}},
            Dialog: function(options) {c.dialogs.push(options); c.dialog = options;
                this.show = () => {}; this.hide = () => {c.hidden = true;};
                this.get_value = key => c.values[key];}},
        call(options) {c.calls.push(options);}, msgprint(options) {c.messages.push(options);}};
    vm.runInNewContext(source, {frappe: c.frappe, __: c.t});
    c.click = () => c.buttons.get(c.t("Compare Captured Financial XML"))();
    c.run = () => c.dialog.primary_action(c.values);
    c.reply = (extra = {}) => c.calls[0].callback({message: {review_id: "REVIEW",
        source_doctype: c.values.invoice_type, source_name: c.values.invoice_name, file_id: c.values.file_id,
        status: "IDENTICAL", accepted: false, print_ready: false, message: "TRANSLATED SUMMARY", ...extra}});
    return c;
}
for (const lang of ["en", "ar"]) {
    for (const state of [0, 1, 2]) for (const status of ["IDENTICAL", "VALUE_EQUIVALENT", "DIFFERENT"]) {
        const c = setup(lang, state); c.refresh(); assert.equal(c.calls.length, 0); c.click();
        assert.equal(c.dialog.fields[2].get_query().filters.attached_to_name, c.values.invoice_name);
        c.run(); c.run(); assert.equal(c.calls.length, 1);
        assert.equal(c.calls[0].type, "POST");
        assert.equal(c.calls[0].method, "zatca_erpgulf.zatca_erpgulf.legacy_financial_review.compare_saved_financial_xml");
        assert.deepEqual(JSON.parse(JSON.stringify(c.calls[0].args)), {review_id: "REVIEW",
            doctype: c.values.invoice_type, invoice_name: c.values.invoice_name, file_id: c.values.file_id});
        c.reply({status}); assert.equal(c.messages.length, 1); assert.ok(c.hidden);
        assert.equal(c.messages[0].indicator, status === "DIFFERENT" ? "orange" : "blue"); count++;
    }
    for (const change of ["dirty", "refresh", "role", "route", "version", "kind", "name", "type", "file"]) {
        const c = setup(lang); c.refresh(); c.click();
        if (change === "dirty") c.dirty = true;
        if (change === "refresh") c.refresh();
        if (change === "role") c.frappe.user_roles = [];
        if (change === "route") c.route = ["List", "Company"];
        if (change === "version") c.frm.doc.state_version++;
        if (change === "kind") c.frm.doc.registration_kind = "NEW_EGS";
        if (change === "name") c.frm.doc.name = "OTHER";
        if (change === "type") c.values.invoice_type = "Company";
        if (change === "file") c.values.file_id = "";
        c.run(); assert.equal(c.calls.length, 0); count++;
    }
    for (const reply of [{accepted: true}, {print_ready: true}, {review_id: "OTHER"},
        {source_doctype: "POS Invoice"}, {source_name: "OTHER"}, {file_id: "OTHER"}, {status: "ACCEPTED"}]) {
        const c = setup(lang); c.refresh(); c.click(); c.run(); c.reply(reply);
        assert.equal(c.messages.length, 0); count++;
    }
    for (const gate of ["new", "role", "kind"]) {
        const c = setup(lang);
        if (gate === "new") c.fresh = true;
        if (gate === "role") c.frappe.user_roles = [];
        if (gate === "kind") c.frm.doc.registration_kind = "NEW_EGS";
        c.refresh(); assert.ok(!c.buttons.has(c.t("Compare Captured Financial XML"))); count++;
    }
}
console.log("Captured financial review: " + count + " synthetic cases passed");
