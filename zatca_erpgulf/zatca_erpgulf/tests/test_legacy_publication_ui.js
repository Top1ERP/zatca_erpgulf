/* One explicit historical print review; actual English/Arabic asset, no HTTP. */
const assert=require("node:assert/strict"),fs=require("node:fs"),path=require("node:path"),vm=require("node:vm");
const {catalog}=require("./test_company_compliance_messages.js");
const source=fs.readFileSync(path.resolve(__dirname,
    "../doctype/zatca_legacy_delivery_review/zatca_legacy_delivery_review.js"),"utf8");
let count=0;
const publication="10000000-0000-4000-8000-000000000001";
function setup(lang){
    const c={buttons:new Map(),calls:[],messages:[],dirty:false,fresh:false,reloads:0};
    c.t=key=>{if(lang!=="ar")return key;assert.ok(catalog.has(key),key);return catalog.get(key);};
    c.frm={doc:{name:"RECORD"},is_new:()=>c.fresh,is_dirty:()=>c.dirty,
        add_custom_button(label,action){c.buttons.set(label,action);},remove_custom_button(label){c.buttons.delete(label);},
        reload_doc(){c.reloads++;},save(){assert.fail("No Source save");}};
    c.route=["Form","ZATCA Legacy Delivery Review","RECORD"];
    c.frappe={user_roles:["System Manager"],get_route:()=>c.route,
        ui:{form:{on(dt,handlers){c.refresh=()=>handlers.refresh(c.frm);}}},
        prompt(fields,callback){c.fields=fields;c.submit=()=>callback({reason:"Reviewed current Source and original XML"});},
        call(options){c.calls.push(options);},msgprint(options){c.messages.push(options);}};
    vm.runInNewContext(source,{frappe:c.frappe,__:c.t});
    c.click=()=>c.buttons.get(c.t("Review Historical Print Source"))();
    c.reply=extra=>c.calls[0].callback({message:{record_id:"RECORD",publication_id:publication,version:1,
        status:"REVIEWED",accepted:false,message:"TRANSLATED SUMMARY",...extra}});
    return c;
}
for(const lang of ["en","ar"]){
    const c=setup(lang);c.refresh();assert.equal(c.calls.length,0);c.click();assert.equal(c.calls.length,0);
    c.submit();c.submit();assert.equal(c.calls.length,1);
    assert.equal(c.calls[0].type,"POST");assert.equal(c.calls[0].method,
        "zatca_erpgulf.zatca_erpgulf.legacy_publication.review_saved_historical_publication");
    assert.deepEqual(JSON.parse(JSON.stringify(c.calls[0].args)),{record_id:"RECORD",reason:"Reviewed current Source and original XML"});
    c.reply({});assert.equal(c.messages.length,1);assert.equal(c.reloads,1);count++;
    for(const change of ["dirty","route","name","role","refresh"]){
        const x=setup(lang);x.refresh();x.click();
        if(change==="dirty")x.dirty=true;if(change==="route")x.route=["List","Company"];
        if(change==="name")x.frm.doc.name="OTHER";if(change==="role")x.frappe.user_roles=[];
        if(change==="refresh")x.refresh();x.submit();assert.equal(x.calls.length,0);count++;
    }
    for(const reply of [{record_id:"OTHER"},{publication_id:"../BAD"},{version:0},{version:65},{version:1.5},
        {accepted:true},{status:"ACCEPTED"}]){
        const x=setup(lang);x.refresh();x.click();x.submit();x.reply(reply);
        assert.equal(x.messages.length,0);assert.equal(x.reloads,0);count++;
    }
    for(const gate of ["new","role"]){const x=setup(lang);if(gate==="new")x.fresh=true;else x.frappe.user_roles=[];
        x.refresh();assert.equal(x.buttons.size,0);count++;}
}
console.log("Historical print review: "+count+" synthetic cases passed");
