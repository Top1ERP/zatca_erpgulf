/* Real menu callbacks + shared presenter, inside a network-free synthetic VM. */
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");
const { browser, catalog, escape } = require("./test_company_compliance_messages.js");

const raw = 'Original {"code":"mock-error","request_id":"unchanged"} هيئة <script>alert(1)</script>';
const created = "Debug XML attached successfully.";
const failed = "Debug XML generation failed. See technical details.";
const skipped = "Debug XML was skipped for an intra-company transfer. The invoice was not changed.";
const disabled = "ZATCA E-Invoicing is disabled for this Company. No debug XML was generated.";
const local = "ZATCA E-Invoicing is disabled for this Company. Debug XML will be generated locally only; no submission will be performed.";
const existing = "Existing XML/QR was found. A separate debug XML will be generated.";
const denied = "You do not have permission to create a debug XML attachment for this invoice.";
const review = "Debug XML attachment could not be confirmed. Review the source and existing files before retrying.";
const financial = [
    'The generated financial XML does not match the saved invoice or its VAT sources. Review the invoice amounts, tax sources, discounts, rounding and advance allocations before trying again.',
    'Nominal invoices require a saved taxable valuation and its VAT. Review the invoice: a 100% discount cannot replace the deemed-supply valuation.',
    'The advance allocation exchange rate is missing or invalid. Recalculate both invoices and review their currency settings.',
    'Advance reversal exceeds the remaining allocation of the original final invoice or the credit note total. Review the submitted returns and the reversal amounts.',
    'The advance allocation row could not be matched to its saved source. Recalculate and save the invoice before posting.',
    'The advance accounting components could not be reconciled with their recorded ledger. Review the original advance, allocations, returns and currency balances before posting.',
    'The advance payment reference does not match the saved advance invoice VAT groups. Review the advance allocation and tax sources.',
    'The QR amounts could not be verified. Review the invoice totals, currency and tax amounts before generating the QR code.',
    'The Company seller details are incomplete. Review the Arabic name and Tax ID before generating the ZATCA QR code.',
    'Select a valid invoice type for Debug XML: the original invoice or one of the six compliance sample types.',
    'The item tax template selection could not be verified. Use an Item Tax Template on every item or leave it blank on every item, then save and retry.',
    'The invoice rounding controls could not be verified. Recalculate the invoice and review its rounding settings.',
    'The invoice currency context could not be confirmed with its Company. Review the Company currency and any invoice currency override.',
    'Review the VAT account selected on the Item Tax Template. Select exactly one matching row and keep other tax rows at zero.',
    'The declared VAT source does not match the saved invoice tax data. Recalculate and save the invoice before generating XML.',
    'The declared VAT source needs a confirmed company currency before foreign-currency Sales XML can be generated.',

    'The POS VAT account sources are ambiguous or use unsupported tax roles. Review the tax rows and item templates.',
    'The POS item tax sources do not match their declared VAT accounts. Review item templates and native tax details.',
    'Recorded POS VAT amounts do not match their declared accounts. Review the tax rows after discount.',

    "Use one explicit VAT account charged on net total; other tax roles require a separate review.",
    "Recorded POS totals do not match the final line nets and VAT groups. Review the invoice calculation and rounding settings.",
    "Final POS amounts, quantities or VAT classification are missing or invalid. Recalculate and review the invoice.",
    "This POS discount or nominal transaction needs a separate fiscal calculation review."
];
const cases = [
    ...financial.map(key => [{ status: "error", message: failed, technical_details: raw, notices: [key] }, "red"]),
    [{ status: "success", message: created, file_name: "DEBUG_INVOICE_MOCK.xml", notices: [] }, "green"],
    [{ status: "success", message: created, file_name: "DEBUG_INVOICE_<img>.xml", notices: [local, local, existing] }, "orange"],
    [{ status: "skipped", message: skipped, notices: [] }, "orange"],
    [{ status: "skipped", message: disabled, notices: [] }, "orange"],
    [{ status: "error", message: failed, technical_details: raw, notices: [] }, "red"],
    [{ status: "error", message: failed, technical_details: raw, notices: [raw, raw, existing] }, "red"],
    [{ status: "error", message: failed, technical_details: denied, notices: [denied] }, "red"],
    [{ status: "error", message: failed, technical_details: review, notices: [review] }, "red"],
    [null, "red"], [undefined, "red"], [{}, "red"], ["unexpected", "red"],
    [{ status: "success", message: created }, "red"],
    [{ status: "skipped", message: raw }, "red"]
];
let count = 0;

async function main() {
for (const [doctype, file, method] of [
    ["Sales Invoice", "our_sales_invoice.js", "zatca_erpgulf.zatca_erpgulf.debug_xml.debug_call"],
    ["POS Invoice", "our_pos_invoice.js", "zatca_erpgulf.zatca_erpgulf.pos_debug_xml.debug_call"]
]) {
    const source = fs.readFileSync(path.resolve(__dirname, "../../public/js", file), "utf8");
    // Compile the complete source, evaluate only the actual Debug menu registration.
    new vm.Script(source);
    const anchor = source.lastIndexOf("frappe.ui.form.on('" + doctype + "', {");
    assert.ok(anchor >= 0);
    for (const lang of ["en", "ar"]) {
        for (const [original, indicator] of cases) {
            const response = original && typeof original === "object" ? { ...original } : original;
            if (response && response.status === "success" && response.file_name) {
                response.attachment = { name: "MOCK-FILE", file_name: response.file_name,
                    file_url: "/private/files/DEBUG_INVOICE_MOCK.xml", is_private: 1,
                    attached_to_doctype: doctype, attached_to_name: "MOCK-INVOICE" };
            }
            const b = browser(lang);
            let refresh, menu, calls = 0;
            const before = JSON.stringify(response);
            b.frm.doc = { name: "MOCK-INVOICE", doctype };
            b.frm.is_new = () => false;
            b.context.cur_frm = b.frm;
            b.context.frappe.get_route = () => ["Form", doctype, "MOCK-INVOICE"];
            b.frm.get_docinfo = () => ({ attachments: [] });
            b.frm.attachments = { update_attachment() { b.events.push("attachment"); } };
            b.frm.page = { add_menu_item(label, callback) { menu = callback; } };
            b.context.frappe.ui.form.on = (registered, handlers) => {
                assert.equal(registered, doctype);
                refresh = handlers.refresh;
            };
            b.context.frappe.call = options => {
                if (options.method.endsWith("get_qr_regeneration_state")) return;
                calls++;
                assert.equal(options.method, method);
                assert.equal(options.args.invoice_number, "MOCK-INVOICE");
                assert.equal(options.freeze, true);
                return Promise.resolve({ message: response });
            };
            vm.runInContext(source.slice(anchor), b.context, { timeout: 1000 });
            refresh(b.frm);
            assert.equal(typeof menu, "function");
            await menu();
            assert.equal(calls, 1);
            assert.equal(b.dialogs.length, 1);
            assert.equal(b.dialogs[0].indicator, indicator);
            assert.ok(!b.events.includes("reload"), "Debug never reloads the invoice");
            assert.equal(b.events.filter(event => event === "attachment").length,
                response && response.status === "success" && response.file_name ? 1 : 0);
            assert.equal(b.dialogs[0].title, lang === "ar" ? "نتيجة إنشاء XML للفحص التقني" : "Debug XML Result");
            assert.equal(JSON.stringify(response), before, "Display does not translate/mutate stored values");
            assert.ok(!b.translated.includes(raw));
            assert.ok(!b.dialogs[0].message.includes("<script>"));
            assert.ok(!b.dialogs[0].message.includes("<img>"));
            if (response && response.technical_details) {
                assert.equal((b.dialogs[0].message.match(/<details>/g) || []).length, 1);
                assert.ok(b.dialogs[0].message.includes(escape(response.technical_details)));
            }
            for (const key of financial.filter(key => response?.notices?.includes(key))) {
                assert.ok(b.dialogs[0].message.includes(escape(lang === "ar" ? catalog.get(key) : key)));
            }
            if (lang === "ar") {
                assert.ok(b.dialogs[0].message.includes("عملية فحص تقني محلية"));
                if (response && response.message === created && response.file_name) {
                    assert.ok(b.dialogs[0].message.includes(catalog.get(created)));
                }
                if (response && response.notices && response.notices.includes(denied)) {
                    assert.ok(b.dialogs[0].message.includes(catalog.get(denied)));
                }
                if (response && response.notices && response.notices.includes(review)) {
                    assert.ok(b.dialogs[0].message.includes(catalog.get(review)));
                }
            }
            count++;
        }
        const b = browser(lang);
        b.frm.doc = { name: "MOCK-INVOICE", doctype };
        b.context.cur_frm = b.frm;
        b.context.frappe.get_route = () => ["Form", doctype, "MOCK-INVOICE"];
        b.context.frappe.msgprint({ message: "Framework-owned validation/session error" });
        b.context.frappe.ui.form.on = (registered, handlers) => { b.refresh = handlers.refresh; };
        b.frm.is_new = () => false;
        b.frm.page = { add_menu_item(label, callback) { b.menu = callback; } };
        b.context.frappe.call = options => {
            if (!options.method.endsWith("get_qr_regeneration_state")) return Promise.resolve({ exc: "mock server error" });
        };
        vm.runInContext(source.slice(anchor), b.context, { timeout: 1000 });
        b.refresh(b.frm);
        await b.menu();
        assert.equal(b.dialogs.length, 1, "Framework error must not add an unconfirmed summary");
        count++;
    }
}
console.log("Debug messages: " + count + " synthetic cases passed");
}
main().catch(error => { console.error(error); process.exitCode = 1; });
