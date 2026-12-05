/* Actual saved-chain action with English/Arabic display; no browser or network. */
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");
const {catalog} = require("./test_company_compliance_messages.js");
const source = fs.readFileSync(path.resolve(__dirname,
    "../doctype/zatca_issuing_chain/zatca_issuing_chain.js"), "utf8");
const REVIEW = "164c943a-f3bb-45c1-b772-0d480bd635a3";
const PAGE = "73d003e1-c9e8-484e-91f7-c3f62d0dbf04";
let count = 0;
function setup(lang, state = 0) {
    const c = {buttons: new Map(), calls: [], messages: [], dialogs: [], dirty: false, fresh: false, reloads: 0};
    c.t = key => {if (lang !== "ar") return key; assert.ok(catalog.has(key), key); return catalog.get(key);};
    c.frm = {doc: {name: REVIEW, registration_kind: "LEGACY_REVIEWED", active: state === 1 ? 1 : 0,
        state_version: state, registration_review_key: state === 0 ? "OWNER" : null},
        is_new: () => c.fresh, is_dirty: () => c.dirty,
        add_custom_button(label, action) {c.buttons.set(label, action);},
        remove_custom_button(label) {c.buttons.delete(label);}, reload_doc() {c.reloads++;}};
    c.route = ["Form", "ZATCA Issuing Chain", REVIEW];
    c.frappe = {user_roles: ["System Manager"], get_route: () => c.route,
        ui: {form: {on(dt, handlers) {c.refresh = () => handlers.refresh(c.frm);}},
            Dialog: function(options) {c.dialogs.push(options); c.dialog = options;
                this.show = () => {}; this.hide = () => {c.hidden = true;};}},
        call(options) {c.calls.push(options);}, msgprint(options) {c.messages.push(options);}};
    vm.runInNewContext(source, {frappe: c.frappe, __: c.t});
    c.click = () => c.buttons.get(c.t("Restore Captured Source References"))();
    c.run = (page_id = null) => c.dialog.primary_action({page_id});
    c.reply = (extra = {}) => c.calls[0].callback({message: {review_id: REVIEW,
        page_id: c.calls[0].args.page_id || null, status: "REFERENCES_VERIFIED", accepted: false,
        source_count: 2, message: "TRANSLATED SERVER RESULT", ...extra}});
    return c;
}
for (const lang of ["en", "ar"]) {
    for (const state of [0, 1, 2]) for (const page of [null, PAGE]) {
        const c = setup(lang, state); c.refresh();
        assert.equal(c.calls.length, 0); c.click();
        assert.equal(c.dialog.fields[1].get_query().filters.review_id, REVIEW);
        c.run(page); c.run(page); assert.equal(c.calls.length, 1);
        assert.equal(c.calls[0].type, "POST");
        assert.deepEqual(JSON.parse(JSON.stringify(c.calls[0].args)), page ? {review_id: REVIEW, page_id: page} : {review_id: REVIEW});
        c.reply(); assert.equal(c.messages.length, 1); assert.equal(c.reloads, 1); assert.ok(c.hidden);
        assert.equal(c.messages[0].message, "TRANSLATED SERVER RESULT"); count++;
    }
    for (const change of ["dirty", "refresh", "role", "route", "version", "kind", "name", "page"]) {
        const c = setup(lang); c.refresh(); c.click();
        if (change === "dirty") c.dirty = true;
        if (change === "refresh") c.refresh();
        if (change === "role") c.frappe.user_roles = [];
        if (change === "route") c.route = ["List", "Company"];
        if (change === "version") c.frm.doc.state_version++;
        if (change === "kind") c.frm.doc.registration_kind = "NEW_EGS";
        if (change === "name") c.frm.doc.name = PAGE;
        c.run(change === "page" ? "../../OTHER" : PAGE);
        assert.equal(c.calls.length, 0); count++;
    }
    for (const result of [{accepted: true}, {source_count: 0}, {source_count: 1025},
        {source_count: 1.5}, {review_id: PAGE}, {page_id: PAGE}, {status: "ACCEPTED"}]) {
        const c = setup(lang); c.refresh(); c.click(); c.run(); c.reply(result);
        assert.equal(c.messages.length, 0); assert.equal(c.reloads, 0); count++;
    }
    for (const gate of ["new", "role", "kind"]) {
        const c = setup(lang);
        if (gate === "new") c.fresh = true;
        if (gate === "role") c.frappe.user_roles = [];
        if (gate === "kind") c.frm.doc.registration_kind = "NEW_EGS";
        c.refresh(); assert.ok(!c.buttons.has(c.t("Restore Captured Source References"))); count++;
    }
    const c = setup(lang); c.refresh(); c.click(); c.run();
    c.frappe.user_roles = []; c.reply(); assert.equal(c.messages.length, 0); count++;
}
console.log("Captured source reference restoration: " + count + " synthetic cases passed");
