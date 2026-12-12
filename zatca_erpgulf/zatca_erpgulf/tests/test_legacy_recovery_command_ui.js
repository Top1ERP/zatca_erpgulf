/* Actual queued-recovery action in an isolated Desk VM; never a sender. */
const assert=require("node:assert/strict"),fs=require("node:fs"),path=require("node:path"),vm=require("node:vm");
const {catalog}=require("./test_company_compliance_messages.js");
const source=fs.readFileSync(path.resolve(__dirname,"../doctype/zatca_legacy_delivery_review/zatca_legacy_delivery_review.js"),"utf8");
const attempt="10000000-0000-4000-8000-000000000001",fence="20000000-0000-4000-8000-000000000001";
let count=0;
function setup(lang){
    const c={buttons:new Map(),calls:[],messages:[],dirty:false,fresh:false};
    c.t=key=>{if(lang!=="ar")return key;assert.ok(catalog.has(key),key);return catalog.get(key);};
    c.frm={doc:{name:"RECORD"},is_new:()=>c.fresh,is_dirty:()=>c.dirty,
        add_custom_button(label,action){c.buttons.set(label,action);},remove_custom_button(label){c.buttons.delete(label);},
        save(){assert.fail("No Source save");}};
    c.route=["Form","ZATCA Legacy Delivery Review","RECORD"];
    c.frappe={user_roles:["System Manager"],get_route:()=>c.route,
        ui:{form:{on(dt,handlers){c.refresh=()=>handlers.refresh(c.frm);}}},
        call(options){c.calls.push(options);},msgprint(options){c.messages.push(options);},
        confirm(text,accept,cancel){c.accept=accept;c.cancel=cancel;}};
    vm.runInNewContext(source,{frappe:c.frappe,__:c.t});
    c.click=()=>c.buttons.get(c.t("Queue Exact Legacy Recovery"))();
    c.reply=extra=>c.calls[0].callback({message:{record_id:"RECORD",attempt_id:attempt,fence_token:fence,
        attempt_count:0,matching_responses:0,linked_correction_present:false,outcome:"UNCONFIRMED",...extra}});
    c.result=extra=>c.calls[1].callback({message:{record_id:"RECORD",request_id:attempt,
        status:"DEFERRED",accepted:false,message:"TRANSLATED SUMMARY",...extra}});
    c.change=change=>{if(change==="dirty")c.dirty=true;if(change==="role")c.frappe.user_roles=[];
        if(change==="route")c.route=["List","Company"];if(change==="name")c.frm.doc.name="OTHER";if(change==="refresh")c.refresh();};
    return c;
}
for(const lang of ["en","ar"]){
    for(const [outcome,kind] of [["INITIAL","legacy-recovery-v1"],["CLEARANCE_DISABLED","legacy-fallback-v1"],
        ["OUTCOME_UNKNOWN","legacy-retry-v1"],["TECHNICAL_FAILURE","legacy-retry-v1"],["AUTHORIZATION_FAILED","legacy-retry-v1"]]){
        const c=setup(lang);c.refresh();assert.equal(c.calls.length,0);c.click();c.click();assert.equal(c.calls.length,1);
        assert.equal(c.calls[0].type,"GET");c.reply(outcome==="INITIAL"?{}:{attempt_count:1,outcome});
        assert.equal(c.calls.length,1);c.calls[0].always();c.click();assert.equal(c.calls.length,1);
        c.accept();c.accept();assert.equal(c.calls.length,2);assert.equal(c.calls[1].type,"POST");
        assert.equal(c.calls[1].method,"zatca_erpgulf.zatca_erpgulf.legacy_recovery_command.queue_legacy_recovery");
        const args={record_id:"RECORD",kind};if(kind!=="legacy-recovery-v1")Object.assign(args,{previous_attempt:attempt,previous_fence:fence});
        assert.deepEqual(JSON.parse(JSON.stringify(c.calls[1].args)),args);
        c.result({});assert.equal(c.messages.length,1);assert.ok(c.messages[0].message.includes(encodeURIComponent(attempt)));count++;
    }
    for(const response of [{matching_responses:1},{linked_correction_present:true},{attempt_count:1,outcome:"VALIDATION_REJECTED"},
        {attempt_count:1,outcome:"OUTCOME_UNKNOWN",attempt_id:"../BAD"}]){
        const c=setup(lang);c.refresh();c.click();c.reply(response);assert.equal(c.accept,undefined);assert.equal(c.calls.length,1);count++;
    }
    for(const change of ["dirty","role","route","name","refresh"]){
        const c=setup(lang);c.refresh();c.click();c.reply({});c.change(change);c.accept();assert.equal(c.calls.length,1);count++;
        const late=setup(lang);late.refresh();late.click();late.reply({});late.accept();late.change(change);late.result({});
        assert.equal(late.messages.length,0);count++;
    }
    for(const result of [{record_id:"OTHER"},{request_id:"../BAD"},{accepted:true},{status:"SUCCESS"}]){
        const c=setup(lang);c.refresh();c.click();c.reply({});c.accept();c.result(result);assert.equal(c.messages.length,0);count++;
    }
    const c=setup(lang);c.refresh();c.click();c.reply({});c.cancel();c.accept();assert.equal(c.calls.length,1);count++;
}
console.log("Queued exact legacy recovery: "+count+" synthetic cases passed");
