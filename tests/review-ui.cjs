// Node DOM smoke test. Supply the same public workspace that the browser receives.
const fs=require("node:fs");
const {JSDOM}=require("jsdom");
const assert=require("node:assert/strict");
async function run() {
  const sample=JSON.parse(fs.readFileSync(process.argv[2],"utf8"));
  sample.test_profiles=false;
  sample.packs.A04[0].report.claim_checks=[{claim:"<example>",verdict:"REVIEW",source:"limit"}];
  const dom=new JSDOM(fs.readFileSync("web/index.html","utf8"),{runScripts:"outside-only",url:"http://127.0.0.1"});
  const w=dom.window, doc=w.document;
  const get=s=>doc.querySelector(s);
  w.HTMLElement.prototype.scrollTo=w.HTMLElement.prototype.scrollBy=()=>{};
  w.HTMLDialogElement.prototype.showModal=function(){this.open=true;};
  w.HTMLDialogElement.prototype.close=function(){this.open=false;};
  const draft={...sample.guidelines[0],version:2,title:"Rosemary <b>test</b>",parent:1,
    products:{...sample.products,NEW:{...sample.products.P1,product_name:"New serum"}},
    added:["NEW"],checks:[{kind:"review",text:"Check logo placement"}]};
  let finish;
  w.fetch=async (p,opts)=>{
    if(p==="/api/guidelines/preview")return {ok:true,json:async()=>({draft,token:"signed"})};
    if(p==="/api/guidelines/activate"){
      assert.equal(opts.body.get("token"),"signed");
      sample.guidelines.push(draft);
      sample.custom_owners={NEW:"design"};
      return {ok:true,json:async()=>draft};
    }
    if(p==="/api/products/remove"){
      assert.deepEqual(JSON.parse(opts.body),{code:"NEW",base:2});
      sample.custom_owners={};
      sample.guidelines.push({...sample.guidelines[0],version:3});
    }
    if(p==="/api/packs/P-007/visibility"){
      const body=JSON.parse(opts.body);
      assert.equal(sample.user,"designer");
      if(body.action==="Deleted"){
        assert.equal(body.changes,0);
        delete sample.packs["P-007"];
        sample.deleted=[{name:"Test",pack:"P-007",version:1,decisions:0,changes:1,at:42}];
      }else{
        assert.equal(body.action,"Restored");
        assert.equal(body.changes,1);
        sample.deleted=[];
        sample.packs["P-007"]=[testUpload];
      }
    }
    if(p==="/api/upload"){
      assert.equal(opts.body.get("guideline_version"),"2");
      assert.equal(opts.body.get("code"),"NEW");
      return new Promise(resolve=>{finish=()=>resolve({ok:false,status:422,json:async()=>({detail:"Try again"})});});
    }
    if(p==="/api/login")sample.user=JSON.parse(opts.body).name;
    if(p==="/api/test-profile"){
      const payload=JSON.parse(opts.body);
      assert.deepEqual(Object.keys(payload),["name"]);
      sample.user=payload.name;
    }
    if(p==="/api/logout")sample.user=null;
    return {ok:true,json:async()=>structuredClone(sample)};
  };
  w.eval(fs.readFileSync("web/app.js","utf8"));
  await new Promise(r=>setTimeout(r,25));
  assert.equal(doc.querySelectorAll("[data-pack]").length,12);
  assert(get(".claim-checks").textContent.includes("Needs manual review"));
  assert(get(".claim-checks").textContent.includes("Usage limit reached"));
  assert(!get(".claim-checks example"));
  get('[data-issue="1"]').click();
  assert.match(get("#crop-title").textContent,/2 of 2/);
  get('[data-view="back"]').click();
  assert(get("#marker").hidden);
  get('[data-issue="0"]').click();
  assert.equal(get("#canvas").dataset.panel,"front");
  assert(!get("#marker").hidden);
  get("#plus").click();
  assert.equal(get("#fit").textContent,"150%");
  get("#fit").click();
  get("#expand").click();
  assert(get(".proof.expanded"));
  get("#expand").click();
  get('[data-pack="A02"]').click();
  assert(get("#csv").href.endsWith("A02/2/report"));
  get("#compare").click();
  assert.equal(doc.querySelectorAll(".excerpt img").length,2);
  assert(get("#comparison").textContent.includes("499"));
  get("#close-compare").click();
  get('[data-tab="history"]').click();
  get('[data-version="1"]').click();
  assert(get("#detail").textContent.includes("499"));
  get('[data-tab="review"]').click();
  assert.equal(doc.querySelectorAll(".step").length,5);
  get('[data-pack="A10"]').click();
  assert(get("#inspection").hidden);
  get("#upload").click();
  assert(get("#modal").open);
  assert(get("input[type=password]"));
  get("select[name=name]").value="design";
  await get("#entry").onsubmit({preventDefault(){}});
  await new Promise(r=>setTimeout(r,20));
  assert(get("#file"));
  assert(get("#fields").textContent.includes("cannot approve"));
  const art=get("#file"),submit={preventDefault(){}};
  get("#add-guide").click();
  assert(get("#library").open);
  await get("#guide-form").onsubmit(submit);
  assert.match(get("#draft").textContent,/Check logo placement/);
  assert.equal(get("#draft h3 b"),null);
  assert.equal(get("#save-guide").textContent,"Activate version");
  get("#edit-again").click();
  assert(get("#draft").hidden);
  await get("#guide-form").onsubmit(submit);
  await get("#guide-form").onsubmit(submit);
  assert.equal(get("#file"),art);
  assert.equal(get("#product").value,"NEW");
  assert.equal(get("#guide-choice").value,"2");
  const uploading=get("#entry").onsubmit(submit);
  assert(!get("#processing").hidden);
  finish();
  await uploading;
  assert(get("#processing").hidden);
  assert.match(get("#error").textContent,/Try again/);
  get("#close").click();
  get("#guidelines").click();
  assert.equal(get("#guide-parent").options.length,2);
  get("#close-library").click();
  get('[data-tab="ocr"]').click();
  assert.match(get("#detail").textContent,/RapidOCR/);
  get('[data-next="Rejected"]').click();
  assert(get("textarea").required);
  get("textarea").value="   ";
  await get("#entry").onsubmit({preventDefault(){}});
  assert(get("#error").textContent.includes("Describe"));
  get("#close").click();
  sample.test_profiles=true;
  await get("#account").onclick();
  assert(!get("#test-mode").hidden && get("#account").hidden);
  assert.equal(get("#profile").options.length,7);
  get("#upload").click();
  assert(!get("input[type=password]"));
  get("#close").click();
  get("#profile").value="designer";
  await get("#profile").onchange({target:get("#profile")});
  get('[data-pack="A10"]').click();
  get('[data-next="switch"]').click();
  await new Promise(r=>setTimeout(r,20));
  assert.equal(get("#profile").value,"design");
  assert(get("#csv").href.includes("/A10/"));
  assert(get('[data-next="Approved"]'));
  assert(get("#delete-upload").hidden);
  assert(get('[data-upload-code="NEW"]'));
  get('[data-upload-code="NEW"]').click();
  assert.equal(get("#product").value,"NEW");
  get("#close").click();
  get('[data-remove-code="NEW"]').click();
  assert.match(get("#prompt").textContent,/Delete product NEW/);
  await get("#entry").onsubmit(submit);
  assert(!get('[data-upload-code="NEW"]'));
  const testUpload={...sample.packs.A01[0],pack:"P-007",actor:"designer"};
  sample.packs["P-007"]=[testUpload];
  get("#profile").value="";
  await get("#profile").onchange({target:get("#profile")});
  assert.equal(get("[data-pack]").dataset.pack,"P-007");
  get("#filter").value="Test uploads";
  get("#filter").onchange();
  assert.equal(doc.querySelectorAll("[data-pack]").length,1);
  get("[data-pack]").click();
  assert(!get("#delete-upload").hidden);
  get("#delete-upload").click();
  assert.match(get("#submit").textContent,/Switch to Designer and delete/);
  get("#close").click();
  assert(get('[data-pack="P-007"]'));
  get("#delete-upload").click();
  await get("#entry").onsubmit(submit);
  assert(!get('[data-pack="P-007"]'));
  assert.equal(get("#profile").value,"designer");
  get("#filter").value="Deleted uploads";
  get("#filter").onchange();
  get('[data-restore="P-007"]').click();
  await new Promise(r=>setTimeout(r,30));
  assert(get('[data-pack="P-007"]').classList.contains("active"));
  console.log("PASS: product cards, guest uploads, filters, cancel, delete and restore");
  console.log("PASS: queue, crops, panels, zoom, compare, history, upload, guideline preview, activation, OCR progress and rejection controls");
  w.close();
}
run().catch(err=>{console.error(err);process.exitCode=1;});
