/* Synthetic Desk VM with the actual Arabic catalog; no site or network. */
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");
const {catalog} = require("./test_company_compliance_messages.js");
const source = fs.readFileSync(path.resolve(__dirname,
    "../doctype/zatca_issuing_chain/zatca_issuing_chain.js"), "utf8");
let count = 0;
function setup(lang, state) {
    const c = {buttons: new Map(), downloads: [], dialogs: [], dirty: false, fresh: false};
    const t = key => {if (lang !== "ar") return key; assert.ok(catalog.has(key), key); return catalog.get(key);};
    c.frm = {doc: {name: "REVIEW & عربي", registration_kind: "LEGACY_REVIEWED", active: state === "active" ? 1 : 0,
        state_version: state === "inactive" ? 0 : 1, registration_review_key: state === "inactive" ? "OWNER" : null},
        is_new: () => c.fresh, is_dirty: () => c.dirty,
        add_custom_button(label, action) {c.buttons.set(label, action);},
        remove_custom_button(label) {c.buttons.delete(label);}, save() {assert.fail("No save");}};
    c.route = ["Form", "ZATCA Issuing Chain", c.frm.doc.name];
    c.values = {invoice_type: "Sales Invoice", invoice_name: "INV? & عربي", file_id: "FILE/# & عربي"};
    c.frappe = {user_roles: ["System Manager"], get_route: () => c.route,
        ui: {form: {on(dt, handlers) {c.refresh = () => handlers.refresh(c.frm);}},
            Dialog: function(options) {c.dialogs.push(options); c.dialog = options;
                this.show = () => {c.shown = true;}; this.hide = () => {c.hidden = true;};
                this.get_value = key => c.values[key];}},
        call() {assert.fail("No RPC POST");}};
    vm.runInNewContext(source, {frappe: c.frappe, __: t,
        window: {open(...args) {c.downloads.push(args);}}});
    c.click = () => c.buttons.get(t("Download Captured Legacy XML"))();
    return c;
}
for (const lang of ["en", "ar"]) {
    for (const state of ["inactive", "active", "superseded"]) {
        const c = setup(lang, state); c.refresh();
        assert.equal(c.downloads.length, 0); assert.equal(c.dialogs.length, 0);
        c.click(); assert.ok(c.shown);
        const filters = c.dialog.fields[2].get_query().filters;
        assert.equal(filters.attached_to_doctype, c.values.invoice_type);
        assert.equal(filters.attached_to_name, c.values.invoice_name); assert.equal(filters.is_private, 1);
        c.dialog.primary_action(c.values); assert.equal(c.downloads.length, 1); assert.ok(c.hidden);
        const [url, target, features] = c.downloads[0]; const parsed = new URL(url, "https://example.invalid");
        assert.equal(parsed.pathname, "/api/method/zatca_erpgulf.zatca_erpgulf.legacy_archive.download_captured_xml");
        assert.deepEqual(Object.fromEntries(parsed.searchParams), {review_id: c.frm.doc.name,
            doctype: c.values.invoice_type, invoice_name: c.values.invoice_name, file_id: c.values.file_id});
        assert.equal(target, "_blank"); assert.equal(features, "noopener,noreferrer"); count++;
    }
    for (const change of ["dirty", "navigate", "route", "refresh", "version", "kind", "type", "empty-file"]) {
        const c = setup(lang, "inactive"); c.refresh(); c.click();
        if (change === "dirty") c.dirty = true;
        if (change === "navigate") c.frm.doc.name = "OTHER";
        if (change === "route") c.route = ["List", "Company"];
        if (change === "refresh") c.refresh();
        if (change === "version") c.frm.doc.state_version++;
        if (change === "kind") c.frm.doc.registration_kind = "NEW_EGS";
        if (change === "type") c.values.invoice_type = "Company";
        if (change === "empty-file") c.values.file_id = "";
        c.dialog.primary_action(c.values); assert.equal(c.downloads.length, 0); count++;
    }
    for (const reason of ["new", "role", "kind"]) {
        const c = setup(lang, "inactive");
        if (reason === "new") c.fresh = true;
        if (reason === "role") c.frappe.user_roles = [];
        if (reason === "kind") c.frm.doc.registration_kind = "OTHER";
        c.refresh(); assert.equal(c.buttons.size, 0); count++;
    }
}
console.log("Captured legacy XML: " + count + " synthetic cases passed");
