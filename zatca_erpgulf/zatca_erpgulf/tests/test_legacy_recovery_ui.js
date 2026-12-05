/* Read-only recovery inspector in a synthetic Desk VM; never a sender. */
const assert=require("node:assert/strict"),fs=require("node:fs"),path=require("node:path"),vm=require("node:vm");
const {catalog}=require("./test_company_compliance_messages.js");
const source=fs.readFileSync(path.resolve(__dirname,
    "../doctype/zatca_legacy_delivery_review/zatca_legacy_delivery_review.js"),"utf8");
let count=0;
function setup(lang){
    const c={buttons:new Map(),calls:[],messages:[],dirty:false,fresh:false};
    const t=key=>{if(lang!=="ar")return key;assert.ok(catalog.has(key),key);return catalog.get(key);};
    c.frm={doc:{name:"RECORD"},is_new:()=>c.fresh,is_dirty:()=>c.dirty,
        add_custom_button(label,action){c.buttons.set(label,action);},remove_custom_button(label){c.buttons.delete(label);},
        save(){assert.fail("No save");},reload_doc(){assert.fail("No reload or automatic loop");}};
    c.route=["Form","ZATCA Legacy Delivery Review","RECORD"];
    c.frappe={user_roles:["System Manager"],get_route:()=>c.route,
        ui:{form:{on(dt,handlers){assert.equal(dt,"ZATCA Legacy Delivery Review");c.refresh=()=>handlers.refresh(c.frm);}}},
        call(options){c.calls.push(options);},msgprint(options){c.messages.push(options);}};
    vm.runInNewContext(source,{frappe:c.frappe,__:t});
    c.click=()=>c.buttons.get(t("Inspect Recovery History"))();
    c.reply={message:{record_id:"RECORD",message:"TRANSLATED SUMMARY"}};
    return c;
}
for(const lang of ["en","ar"]){
    const c=setup(lang);c.refresh();assert.equal(c.calls.length,0);c.click();c.click();
    assert.equal(c.calls.length,1);const call=c.calls[0];assert.equal(call.type,"GET");
    assert.equal(call.method,"zatca_erpgulf.zatca_erpgulf.legacy_recovery.inspect_saved_recovery");
    assert.deepEqual(JSON.parse(JSON.stringify(call.args)),{record_id:"RECORD"});
    call.callback(c.reply);call.always();assert.equal(c.messages.length,1);assert.equal(c.messages[0].message,"TRANSLATED SUMMARY");count++;
    for(const change of ["dirty","route","navigate","refresh","response"]){
        const v=setup(lang);v.refresh();v.click();
        if(change==="dirty")v.dirty=true;
        if(change==="route")v.route=["List","Company"];
        if(change==="navigate")v.frm.doc.name="OTHER";
        if(change==="refresh")v.refresh();
        if(change==="response")v.reply.message.record_id="OTHER";
        v.calls[0].callback(v.reply);v.calls[0].always();assert.equal(v.messages.length,0);count++;
    }
    for(const reason of ["new","role"]){const v=setup(lang);if(reason==="new")v.fresh=true;else v.frappe.user_roles=[];
        v.refresh();assert.equal(v.buttons.size,0);count++;}
    const dirty=setup(lang);dirty.refresh();dirty.dirty=true;dirty.click();assert.equal(dirty.calls.length,0);count++;
    const retry=setup(lang);retry.refresh();retry.click();retry.calls[0].always();retry.click();assert.equal(retry.calls.length,2);count++;
}
console.log("Recovery inspector: "+count+" synthetic cases passed");
