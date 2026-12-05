/* Synthetic Desk VM, actual Arabic catalog, no site or network. */
const assert = require("node:assert/strict"), fs = require("node:fs"), path = require("node:path"), vm = require("node:vm");
const {catalog} = require("./test_company_compliance_messages.js");
const source = fs.readFileSync(path.resolve(__dirname, "../doctype/zatca_issuing_chain/zatca_issuing_chain.js"), "utf8");
let count = 0;
function setup(lang) {
    const c = {buttons:new Map(), calls:[], messages:[], routes:[], dirty:false};
    const t = key => {if (lang !== "ar") return key; assert.ok(catalog.has(key), key); return catalog.get(key);};
    c.frm = {doc:{name:"REVIEW",registration_kind:"LEGACY_REVIEWED",state_version:1,active:0},
        is_new:()=>false,is_dirty:()=>c.dirty,add_custom_button(label,action){c.buttons.set(label,action);},
        remove_custom_button(label){c.buttons.delete(label);},save(){assert.fail("No chain save");}};
    c.route=["Form","ZATCA Issuing Chain","REVIEW"];
    c.values={invoice_type:"POS Invoice",invoice_name:"POS & عربي",file_id:"FILE/#",reason:"Local review"};
    c.frappe={user_roles:["System Manager"],get_route:()=>c.route,
        ui:{form:{on(dt,handlers){c.refresh=()=>handlers.refresh(c.frm);}},
            Dialog:function(options){c.dialog=options;this.show=()=>{};this.hide=()=>{c.hidden=true;};this.get_value=k=>c.values[k];}},
        call(options){c.calls.push(options);},msgprint(options){c.messages.push(options);},
        set_route(...args){c.routes.push(args);}};
    vm.runInNewContext(source,{frappe:c.frappe,__:t});
    c.click=()=>c.buttons.get(t("Prepare Legacy Delivery Review"))();
    c.reply={message:{record_id:"RECORD",review_id:"REVIEW",source_doctype:c.values.invoice_type,
        source_name:c.values.invoice_name,file_id:c.values.file_id,outcome:"UNCONFIRMED",message:"TRANSLATED SUMMARY"}};
    return c;
}
for (const lang of ["en","ar"]) {
    const c=setup(lang);c.refresh();assert.equal(c.calls.length,0);c.click();
    assert.equal(c.dialog.fields.length,4);assert.equal(c.dialog.fields[3].reqd,1);
    const filters=c.dialog.fields[2].get_query().filters;
    assert.equal(filters.attached_to_name,c.values.invoice_name);assert.equal(filters.is_private,1);
    c.dialog.primary_action(c.values);assert.equal(c.calls.length,1);
    const call=c.calls[0];assert.equal(call.type,"POST");assert.equal(call.freeze,true);
    assert.equal(call.method,"zatca_erpgulf.zatca_erpgulf.legacy_delivery_review.prepare_saved_delivery_review");
    assert.deepEqual(JSON.parse(JSON.stringify(call.args)),{review_id:"REVIEW",doctype:c.values.invoice_type,
        invoice_name:c.values.invoice_name,file_id:c.values.file_id,reason:c.values.reason});
    c.dialog.primary_action(c.values);assert.equal(c.calls.length,1);
    call.callback(c.reply);call.always();assert.equal(c.messages.length,1);assert.ok(c.hidden);
    assert.equal(c.messages[0].message,"TRANSLATED SUMMARY");c.messages[0].primary_action.action();
    assert.deepEqual(c.routes,[["Form","ZATCA Legacy Delivery Review","RECORD"]]);count++;
    for (const change of ["dirty","route","navigate","refresh","version","kind","response-review",
        "response-type","response-source","response-file","response-outcome"]) {
        const v=setup(lang);v.refresh();v.click();v.dialog.primary_action(v.values);
        if(change==="dirty")v.dirty=true;
        if(change==="route")v.route=["List","Company"];
        if(change==="navigate")v.frm.doc.name="OTHER";
        if(change==="refresh")v.refresh();
        if(change==="version")v.frm.doc.state_version++;
        if(change==="kind")v.frm.doc.registration_kind="NEW_EGS";
        if(change==="response-review")v.reply.message.review_id="OTHER";
        if(change==="response-type")v.reply.message.source_doctype="Sales Invoice";
        if(change==="response-source")v.reply.message.source_name="OTHER";
        if(change==="response-file")v.reply.message.file_id="OTHER";
        if(change==="response-outcome")v.reply.message.outcome="REPORTED";
        v.calls[0].callback(v.reply);v.calls[0].always();assert.equal(v.messages.length,0);count++;
    }
    const dirty=setup(lang);dirty.refresh();dirty.click();dirty.dirty=true;
    dirty.dialog.primary_action(dirty.values);assert.equal(dirty.calls.length,0);count++;
    const missing=setup(lang);missing.refresh();missing.click();missing.values.reason="";
    missing.dialog.primary_action(missing.values);assert.equal(missing.calls.length,0);count++;
    const failed=setup(lang);failed.refresh();failed.click();failed.dialog.primary_action(failed.values);
    failed.calls[0].always();failed.dialog.primary_action(failed.values);assert.equal(failed.calls.length,2);count++;
}
console.log("Legacy delivery review: "+count+" synthetic cases passed");
