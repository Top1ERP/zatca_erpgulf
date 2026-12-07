/* Actual saved-review action in a synthetic Desk VM; never an HTTP sender. */
const assert=require("node:assert/strict"),fs=require("node:fs"),path=require("node:path"),vm=require("node:vm");
const {catalog}=require("./test_company_compliance_messages.js");
const source=fs.readFileSync(path.resolve(__dirname,
    "../doctype/zatca_legacy_delivery_review/zatca_legacy_delivery_review.js"),"utf8");
const attempt="10000000-0000-4000-8000-000000000001",fence="20000000-0000-4000-8000-000000000001";
let count=0;
function setup(lang){
    const c={buttons:new Map(),calls:[],messages:[],dirty:false,fresh:false,reloads:0};
    c.t=key=>{if(lang!=="ar")return key;assert.ok(catalog.has(key),key);return catalog.get(key);};
    c.frm={doc:{name:"RECORD"},is_new:()=>c.fresh,is_dirty:()=>c.dirty,
        add_custom_button(label,action){c.buttons.set(label,action);},remove_custom_button(label){c.buttons.delete(label);},
        reload_doc(){c.reloads++;},save(){assert.fail("No Source save");}};
    c.route=["Form","ZATCA Legacy Delivery Review","RECORD"];
    c.frappe={user_roles:["System Manager"],get_route:()=>c.route,
        ui:{form:{on(dt,handlers){c.refresh=()=>handlers.refresh(c.frm);}}},
        call(options){c.calls.push(options);},msgprint(options){c.messages.push(options);},
        confirm(text,accept,cancel){c.accept=accept;c.cancel=cancel;}};
    vm.runInNewContext(source,{frappe:c.frappe,__:c.t});
    c.click=()=>c.buttons.get(c.t("Reconcile Saved Acceptance"))();
    c.reply=extra=>c.calls[0].callback({message:{record_id:"RECORD",attempt_id:attempt,fence_token:fence,
        outcome:"REPORTING_MATCHED",unknown_attempts:0,recorded_delivery_closed:true,linked_correction_present:false,...extra}});
    c.result=extra=>c.calls[1].callback({message:{record_id:"RECORD",attempt_id:attempt,status:"REPORTED",accepted:true,
        updated:true,message:"TRANSLATED SUMMARY",...extra}});
    c.change=change=>{
        if(change==="dirty")c.dirty=true;if(change==="route")c.route=["List","Company"];
        if(change==="name")c.frm.doc.name="OTHER";if(change==="role")c.frappe.user_roles=[];
        if(change==="refresh")c.refresh();
    };
    return c;
}
for(const lang of ["en","ar"]){
    const c=setup(lang);c.refresh();assert.equal(c.calls.length,0);c.click();c.click();assert.equal(c.calls.length,1);
    assert.equal(c.calls[0].type,"GET");c.reply({});c.calls[0].always();c.click();assert.equal(c.calls.length,1);
    c.accept();c.accept();assert.equal(c.calls.length,2);assert.equal(c.calls[1].type,"POST");
    assert.equal(c.calls[1].method,"zatca_erpgulf.zatca_erpgulf.legacy_projection.reconcile_saved_legacy_acceptance");
    assert.deepEqual(JSON.parse(JSON.stringify(c.calls[1].args)),{record_id:"RECORD",attempt_id:attempt,fence_token:fence});
    c.result({});assert.equal(c.messages.length,1);assert.equal(c.reloads,1);count++;
    for(const change of ["dirty","route","name","role","refresh"]){
        const x=setup(lang);x.refresh();x.click();x.reply({});x.calls[0].always();x.change(change);x.accept();
        assert.equal(x.calls.length,1);count++;
        const late=setup(lang);late.refresh();late.click();late.reply({});late.accept();late.change(change);late.result({});
        assert.equal(late.messages.length,0);assert.equal(late.reloads,0);count++;
    }
    for(const reply of [{recorded_delivery_closed:false},{unknown_attempts:1},{linked_correction_present:true},
        {outcome:"UNCONFIRMED"},{outcome:"VALIDATION_REJECTED"},{attempt_id:"../BAD"},{fence_token:"BAD"}]){
        const x=setup(lang);x.refresh();x.click();x.reply(reply);assert.equal(x.accept,undefined);
        assert.equal(x.calls.length,1);assert.equal(x.messages.length,1);count++;
    }
    for(const reply of [{record_id:"OTHER"},{attempt_id:"OTHER"},{accepted:false},{status:"SUCCESS"},{updated:"true"}]){
        const x=setup(lang);x.refresh();x.click();x.reply({});x.accept();x.result(reply);
        assert.equal(x.messages.length,0);assert.equal(x.reloads,0);count++;
    }
    const cancel=setup(lang);cancel.refresh();cancel.click();cancel.reply({});cancel.calls[0].always();cancel.cancel();
    cancel.accept();assert.equal(cancel.calls.length,1);cancel.click();assert.equal(cancel.calls.length,2);count++;
    for(const gate of ["new","role"]){const x=setup(lang);if(gate==="new")x.fresh=true;else x.frappe.user_roles=[];
        x.refresh();assert.equal(x.buttons.size,0);count++;}
}
console.log("Legacy local acceptance reconciliation: "+count+" synthetic cases passed");
