/* Synthetic Desk only; no installed Company, browser or authority API. */
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");
const {catalog} = require("./test_company_compliance_messages.js");
const source = fs.readFileSync(path.resolve(__dirname,"../doctype/zatca_issuing_chain/zatca_issuing_chain.js"),"utf8");
let count = 0;
function setup(lang) {
    const c = {buttons:new Map(),calls:[],messages:[],reloads:0,dirty:false,fresh:false,
        route:["Form","ZATCA Issuing Chain","CHAIN"]};
    const t = key => {if(lang !== "ar") return key; assert.ok(catalog.has(key),key); return catalog.get(key);};
    c.frm = {doc:{name:"CHAIN",native_unit_id:"CHAIN",active:0,registration_kind:"NEW_EGS",epoch_number:1,onboarding_state:"FINAL_READY"},
        is_new:()=>c.fresh,is_dirty:()=>c.dirty,add_custom_button:(label,action)=>c.buttons.set(label,action),
        remove_custom_button:label=>c.buttons.delete(label),reload_doc:()=>c.reloads++};
    c.frappe = {user_roles:["System Manager"],get_route:()=>c.route,
        ui:{form:{on(dt,handlers){c.refresh=()=>handlers.refresh(c.frm);}}},
        prompt(fields,action){c.prompt={fields,action};},call:options=>c.calls.push(options),msgprint:options=>c.messages.push(options)};
    vm.runInNewContext(source,{frappe:c.frappe,__:t});
    c.click=()=>c.buttons.get(t("Activate Initial CSID Epoch"))();
    c.reply={message:{chain_id:"CHAIN",unit_id:"CHAIN",active:true,last_icv:"0",message:"TRANSLATED RESULT"}};
    return c;
}
for(const lang of ["en","ar"]) {
    const c=setup(lang);c.refresh();assert.equal(c.calls.length,0);c.click();assert.equal(c.calls.length,0);
    c.prompt.action({reason:"REVIEW"});c.prompt.action({reason:"DUPLICATE"});assert.equal(c.calls.length,1);
    const call=c.calls[0];assert.equal(call.method,"zatca_erpgulf.zatca_erpgulf.initial_epoch_activation.activate_saved_initial_epoch");
    assert.equal(call.type,"POST");assert.deepEqual(JSON.parse(JSON.stringify(call.args)),{chain_id:"CHAIN",reason:"REVIEW"});
    call.callback(c.reply);call.always();assert.equal(c.messages.length,1);assert.equal(c.reloads,1);count++;
    for(const fault of ["role","new","active","legacy","pending","unit","ordinal","historical"]) {
        const v=setup(lang);
        if(fault==="role")v.frappe.user_roles=[];
        if(fault==="new")v.fresh=true;
        if(fault==="active")v.frm.doc.active=1;
        if(fault==="legacy")v.frm.doc.registration_kind="LEGACY_REVIEWED";
        if(fault==="pending")v.frm.doc.onboarding_state="FINAL_PENDING";
        if(fault==="unit")v.frm.doc.native_unit_id="OTHER";
        if(fault==="ordinal")v.frm.doc.epoch_number=2;
        if(fault==="historical")v.frm.doc.activation_header="RETAINED";
        v.refresh();assert.ok(!v.buttons.has(lang==="ar"?catalog.get("Activate Initial CSID Epoch"):"Activate Initial CSID Epoch"));
        assert.equal(v.calls.length,0);count++;
    }
    for(const fault of ["dirty","route","refresh","identity","unit","active","counter"]) {
        const v=setup(lang);v.refresh();v.click();v.prompt.action({reason:"REVIEW"});
        if(fault==="dirty")v.dirty=true;
        if(fault==="route")v.route=["List","Company"];
        if(fault==="refresh")v.refresh();
        if(fault==="identity")v.reply.message.chain_id="OTHER";
        if(fault==="unit")v.reply.message.unit_id="OTHER";
        if(fault==="active")v.reply.message.active=false;
        if(fault==="counter")v.reply.message.last_icv=0;
        v.calls[0].callback(v.reply);v.calls[0].always();assert.equal(v.messages.length,0);assert.equal(v.reloads,0);count++;
    }
}
console.log("Initial activation: "+count+" synthetic cases passed");
