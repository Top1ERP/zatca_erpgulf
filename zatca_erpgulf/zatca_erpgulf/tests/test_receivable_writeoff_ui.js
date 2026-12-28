/* Reviewed frontend VM only. No browser, application connection, RPC or data save. */
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");
const crypto = require("node:crypto");
const source = fs.readFileSync(path.resolve(__dirname, "../../public/js/zatca_writeoff_balance.js"), "utf8");
let refresh;
const capabilities = [];
vm.runInNewContext(source, {frappe: {call(options) {
    assert.equal(options.method, "zatca_erpgulf.zatca_erpgulf.receivable_writeoff.get_support");
    assert.equal(options.args, undefined); capabilities.push(options);
}, ui: {form: {on(name, handlers) {
    assert.equal(name, "Journal Entry"); refresh = handlers.refresh;
}}}}});
let count = 0;
for (const supported of [false, true]) {
    for (const dependency of ["difference", "eval:doc.custom_condition"]) {
        const frm = {doc: {__onload: {zatca_writeoff_supported: supported}},
            fields_dict: {get_balance: {df: {depends_on: dependency}}}, calls: [],
            set_df_property(field, key, value) {
                assert.equal(field, "get_balance"); assert.equal(key, "depends_on");
                this.calls.push(value); this.fields_dict.get_balance.df.depends_on = value;
            }};
        const before = JSON.stringify(frm.doc);
        refresh(frm); refresh(frm);
        assert.equal(frm.calls.length, supported && dependency === "difference" ? 1 : 0);
        assert.equal(JSON.stringify(frm.doc), before);
        if (frm.calls.length) {
            const expression = frm.calls[0].slice(5);
            for (const voucher_type of ["Write Off Entry", "Journal Entry"]) {
                for (const write_off_based_on of ["Accounts Receivable", "Accounts Payable"]) {
                    for (const docstatus of [0, 1, 2]) {
                        for (const difference of [0, 1]) {
                            const doc = {voucher_type, write_off_based_on, docstatus, difference};
                            const visible = Boolean(vm.runInNewContext(expression, {doc}));
                            assert.equal(visible, Boolean(difference) || (docstatus === 0 &&
                                voucher_type === "Write Off Entry" && write_off_based_on === "Accounts Receivable"));
                            count++;
                        }
                    }
                }
            }
        }
        count++;
    }
}
refresh({doc: {}, fields_dict: {}}); count++;
for (const reply of [true, false, "true"]) {
    const frm = {doc: {name: "NEW", docstatus: 0, voucher_type: "Write Off Entry", write_off_based_on: "Accounts Receivable"},
        fields_dict: {get_balance: {df: {depends_on: "difference"}}}, changes: [],
        set_df_property(field, key, value) {this.fields_dict[field].df[key] = value; this.changes.push(value);},
        call() {assert.fail("Capability must not synchronize a document snapshot");}};
    const start = capabilities.length;
    refresh(frm); refresh(frm);
    assert.equal(capabilities.length, start+1); assert.equal(frm.changes.length, 0);
    frm.doc.user_edit_while_waiting = 57.50;
    const before = JSON.stringify(frm.doc);
    capabilities[start].callback({message: reply}); capabilities[start].always();
    assert.equal(frm.changes.length, reply === true ? 1 : 0);
    assert.equal(JSON.stringify(frm.doc), before);
    if (reply === true) {
        frm.doc.__onload = {zatca_writeoff_supported: false}; refresh(frm);
        assert.equal(frm.fields_dict.get_balance.df.depends_on, "difference");
    }
    count++;
}
for (const mode of ["ordinary", "payable", "submitted", "custom"]) {
    const frm = {doc: {docstatus: mode === "submitted" ? 1 : 0,
        voucher_type: mode === "ordinary" ? "Journal Entry" : "Write Off Entry",
        write_off_based_on: mode === "payable" ? "Accounts Payable" : "Accounts Receivable"},
        fields_dict: {get_balance: {df: {depends_on: mode === "custom" ? "eval:doc.custom_condition" : "difference"}}},
        call() {assert.fail("No capability RPC outside a supported draft route");},
        set_df_property() {assert.fail("No custom visibility rewrite");}};
    const start = capabilities.length; refresh(frm); assert.equal(capabilities.length, start); count++;
}
const pins = JSON.parse(fs.readFileSync(path.resolve(__dirname, "fixtures/receivable_writeoff_native_oracle.json"), "utf8"));
for (const [major, root] of [["15", "/home/top1erp/erpnext-v15/frappe-bench/apps/erpnext/erpnext"],
    ["16", "/tmp/zatca-erpnext16-rounding-ade850bbd6a7/erpnext"]]) {
    const record = pins[major].journal_ui;
    const data = fs.readFileSync(path.join(root, record.file));
    assert.equal(crypto.createHash("sha256").update(data).digest("hex"), record.sha256);
    for (const [name, excerpt] of Object.entries(record.excerpts)) {
        assert.ok(data.toString().includes(excerpt));
        assert.equal(crypto.createHash("sha256").update(excerpt).digest("hex"), record.excerpt_sha256[name]);
    }
    for (const [quantity, rate, expected] of [[57.5, 3.123391304, 179.59],
        [57.5, 3.123478261, 179.60], [57.5, 1, 57.50]]) {
        const row = {debit_in_account_currency: 0, credit_in_account_currency: quantity, exchange_rate: rate};
        let totals = 0;
        const frm = {doc: {}, cscript: {update_totals() {totals++;}}};
        // Number parsing/field precision are declared services. The complete
        // pinned conversion body executes; Python controls qualify native flt.
        const fn = vm.runInNewContext(`(${record.excerpts.set_debit_credit_in_company_currency})`, {
            locals: {CHILD: {ROW: row}}, cur_frm: frm, precision: () => 2,
            flt(value, precision) {return precision === undefined ? Number(value) : Math.round(Number(value)*10**precision)/10**precision;},
            frappe: {model: {set_value(dt, name, field, value) {row[field] = value;}}},
        });
        fn(frm, "CHILD", "ROW"); assert.equal(row.credit, expected); assert.equal(row.debit, 0);
        assert.equal(totals, 1); count++;
    }
    const order = [];
    const action = vm.runInNewContext(`(${record.excerpts.get_balance})`, {cur_frm: {
        cscript: {update_totals() {order.push("totals");}},
        call(method, args, callback) {assert.equal(method, "get_balance"); assert.equal(args, null); order.push("balance"); callback();},
        refresh() {order.push("refresh");},
    }});
    action({}); assert.deepEqual(order, ["totals", "balance", "refresh"]); count++;
}
console.log(`Write-off UI VM contracts: ${count} passed; no application connection or save.`);
