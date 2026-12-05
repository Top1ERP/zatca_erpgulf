/* Synthetic saved-review Desk interaction; no installed form or authority. */
const assert=require("node:assert/strict"),fs=require("node:fs"),path=require("node:path"),vm=require("node:vm");
const {catalog}=require("./test_company_compliance_messages.js");
const source=fs.readFileSync(path.resolve(__dirname,
    "../doctype/zatca_legacy_delivery_review/zatca_legacy_delivery_review.js"),"utf8");
let count=0;
function setup(lang){
    const c={buttons:new Map(),calls:[],messages:[],prompts:[],dirty:false,fresh:false};
    const t=key=>{if(lang!=="ar")return key;assert.ok(catalog.has(key),key);return catalog.get(key);};
    c.frm={doc:{name:"RECORD"},is_new:()=>c.fresh,is_dirty:()=>c.dirty,
        add_custom_button(label,action){c.buttons.set(label,action);},remove_custom_button(label){c.buttons.delete(label);},
        save(){assert.fail("No save");},reload_doc(){assert.fail("No automatic refresh");}};
    c.route=["Form","ZATCA Legacy Delivery Review","RECORD"];
    c.frappe={user_roles:["System Manager"],get_route:()=>c.route,
        ui:{form:{on(dt,handlers){assert.equal(dt,"ZATCA Legacy Delivery Review");c.refresh=()=>handlers.refresh(c.frm);}}},
        call(options){c.calls.push(options);},msgprint(options){c.messages.push(options);},
        confirm(text,yes,no){c.prompts.push({text,yes,no});}};
    vm.runInNewContext(source,{frappe:c.frappe,__:t});
    c.click=()=>c.buttons.get(t("Prepare Legacy Correction Locally"))();
    c.reply={message:{record_id:"RECORD",outcome:"VALIDATION_REJECTED",unknown_attempts:0,attempt_id:"ATTEMPT",fence_token:"FENCE"}};
    c.preview=()=>{c.calls[0].callback(c.reply);c.calls[0].always();};
    return c;
}
for(const lang of ["en","ar"]){
    const c=setup(lang);c.refresh();assert.equal(c.calls.length,0);c.click();c.click();
    assert.equal(c.calls.length,1);assert.equal(c.calls[0].type,"GET");c.preview();
    assert.equal(c.prompts.length,1);assert.equal(c.calls.length,1);c.click();assert.equal(c.calls.length,1);
    c.prompts[0].yes();assert.equal(c.calls.length,2);const post=c.calls[1];assert.equal(post.type,"POST");
    assert.equal(post.method,"zatca_erpgulf.zatca_erpgulf.legacy_corrected_preparation.queue_legacy_corrected_preparation");
    assert.deepEqual(JSON.parse(JSON.stringify(post.args)),{record_id:"RECORD",attempt_id:"ATTEMPT",fence_token:"FENCE"});
    post.callback({message:{record_id:"RECORD",message:"TRANSLATED QUEUED SUMMARY"}});post.always();
    assert.equal(c.messages.length,1);assert.equal(c.messages[0].message,"TRANSLATED QUEUED SUMMARY");count++;
    for(const outcome of ["REPORTING_MATCHED","UNCONFIRMED","TECHNICAL_FAILURE"]){
        const v=setup(lang);v.refresh();v.click();v.reply.message.outcome=outcome;v.preview();
        assert.equal(v.calls.length,1);assert.equal(v.prompts.length,0);assert.equal(v.messages.length,1);count++;
    }
    for(const field of ["unknown_attempts","attempt_id","fence_token"]){
        const v=setup(lang);v.refresh();v.click();v.reply.message[field]=field==="unknown_attempts"?1:null;v.preview();
        assert.equal(v.prompts.length,0);assert.equal(v.messages.length,1);count++;
    }
    for(const change of ["dirty","route","navigate","refresh","role","response"]){
        const v=setup(lang);v.refresh();v.click();
        if(change==="dirty")v.dirty=true;if(change==="route")v.route=["List","Company"];
        if(change==="navigate")v.frm.doc.name="OTHER";if(change==="refresh")v.refresh();
        if(change==="role")v.frappe.user_roles=[];if(change==="response")v.reply.message.record_id="OTHER";
        v.preview();assert.equal(v.prompts.length,0);assert.equal(v.messages.length,0);count++;
    }
    const cancel=setup(lang);cancel.refresh();cancel.click();cancel.preview();cancel.prompts[0].no();
    assert.equal(cancel.calls.length,1);cancel.click();assert.equal(cancel.calls.length,2);count++;
    const navigate=setup(lang);navigate.refresh();navigate.click();navigate.preview();navigate.route=["List","Company"];
    navigate.prompts[0].yes();assert.equal(navigate.calls.length,1);count++;
    for(const reason of ["new","role"]){const v=setup(lang);if(reason==="new")v.fresh=true;else v.frappe.user_roles=[];
        v.refresh();assert.equal(v.buttons.size,0);count++;}
    for(const change of ["route","response"]){const v=setup(lang);v.refresh();v.click();v.preview();v.prompts[0].yes();
        if(change==="route")v.route=["List","Company"];
        v.calls[1].callback({message:{record_id:change==="response"?"OTHER":"RECORD",message:"STALE"}});
        v.calls[1].always();assert.equal(v.messages.length,0);count++;}
    const linked=setup(lang);linked.refresh();linked.click();linked.reply.message.linked_correction_present=true;linked.preview();
    assert.equal(linked.prompts.length,0);assert.equal(linked.messages.length,1);count++;
    for(const request of ["12345678-1234-1234-1234-123456789abc","javascript:alert(1)"]){
        const v=setup(lang);v.refresh();v.click();v.preview();v.prompts[0].yes();
        v.calls[1].callback({message:{record_id:"RECORD",request_id:request,message:"QUEUED"}});
        assert.equal(v.messages[0].message.includes('/app/zatca-submission-intent/'),request.startsWith('12345678'));
        assert.ok(!v.messages[0].message.includes('javascript:'));count++;
    }
}
console.log("Legacy corrected preparation: "+count+" synthetic cases passed");
