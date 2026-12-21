"use strict";
const el = id => document.getElementById(id);
const esc = value => String(value).replaceAll("&","&amp;").replaceAll("<","&lt;").replaceAll(">","&gt;").replaceAll('"',"&quot;");
const when = at => new Date(at * 1000).toLocaleString();
function duration(seconds) {
  if (seconds < 60) return Math.max(0,Math.floor(seconds)) + "s";
  if (seconds < 3600) return Math.floor(seconds / 60) + " min";
  return Math.floor(seconds / 3600) + "h " + Math.floor(seconds % 3600 / 60) + "m";
}
let data, selected = "A04", number, tab = "checks", focusIndex = 0, zoom = 100, view = "both";
const current = () => data.packs[selected][number-1];
const path = (v=current()) => "/api/packs/" + v.pack + "/" + v.version;
const masterFor = v => v.report.product || data.products[v.report.code];
const nameFor = v => masterFor(v)?.product_name || "Unmatched artwork";
const guideName = v => "Guidelines v"+(v.report.guideline_version||1)+" · "+(v.report.guideline_title||"Pilgrim standard");
const findingName = f => f.error_type.split("_").map(w=>w==="MRP" ? w : w.toLowerCase()).join(" ").replace(/^./, c=>c.toUpperCase());
const countText = n => n===0 ? "No findings" : n+" finding"+(n===1?"":"s");
let noticeTimer;
function notice(message) {
  clearTimeout(noticeTimer);
  el("notice").textContent = message;
  el("notice").hidden = false;
  noticeTimer=setTimeout(()=>el("notice").hidden=true, 5500);
}
async function api(url, body) {
  const options = {};
  if (body) {
    options.method = "POST";
    options.headers = {"X-Review":"1"};
    if (body instanceof FormData) options.body = body;
    else {
      options.headers["Content-Type"] = "application/json";
      options.body = JSON.stringify(body);
    }
  }
  const response = await fetch(url, options);
  if (!response.ok) {
    const detail = (await response.json().catch(()=>({}))).detail;
    const error = new Error(typeof detail === "string" ? detail : "Could not complete the request. Refresh and try again.");
    error.status=response.status;
    throw error;
  }
  return response.json();
}
async function refresh(id=selected, version=number) {
  const firstVisit=!data;
  data = await api("/api/workspace");
  el("account").hidden=!!data.test_profiles;
  el("test-mode").hidden=el("profile").hidden=!data.test_profiles;
  if(data.test_profiles) {
    el("profile").innerHTML='<option value="">Guest · Choose profile</option>'+profileOptions();
    el("profile").value=data.user||"";
  }
  el("account").textContent = data.user ? data.users[data.user] + " · Sign out" : "Sign in";
  el("filter").options[1].disabled=!data.user;
  el("trash-filter").disabled=!data.user;
  if(el("filter").selectedOptions[0].disabled) el("filter").selectedIndex=0;
  if(firstVisit || !id) id=latestUpload()||"A04";
  choose(data.packs[id] ? id : "A04", version);
}
function latestUpload() {
  return Object.values(data.packs).map(v=>v.at(-1)).filter(v=>v.pack.startsWith("P-"))
    .sort((a,b)=>b.at-a.at)[0]?.pack;
}
const canManage = owner => owner && (owner===data.user || data.test_profiles);
function choose(id, v) {
  selected = id;
  const versions = data.packs[id];
  number = versions[v-1] ? v : versions.length;
  focusIndex = 0;
  const item = current();
  el("version").innerHTML = versions.map(x=>`<option value="${x.version}">Version ${x.version}</option>`).join("");
  el("version").value = number;
  const uploaded=id.startsWith("P-");
  const label=uploaded ? "Test upload · "+esc(data.users[versions[0].actor]) : (data.user ? "" : "Sample preview");
  el("meta").innerHTML = `${id} · ${item.report.code==="_unmatched"?"No master":esc(item.report.code)} <span class="pill ${item.status.split(" ")[0].toLowerCase()}">${item.status}</span> ${label}`;
  el("name").textContent = nameFor(item);
  el("revise").hidden = number !== versions.length || !data.user;
  el("compare").hidden = versions.length<2;
  el("csv").href = path()+"/report";
  el("art").src = path()+"/image";
  el("art").alt = nameFor(item)+" version "+number;
  const layout=item.report.ocr?.layout || "Two-panel proof";
  document.querySelector(".switch").hidden=layout!=="Two-panel proof";
  el("size").textContent=layout+" · "+item.report.size.join(" × ")+" px";
  view="both";
  queue();
  details();
  scale(100);
}
function queue() {
  const q = el("search").value.trim().toLowerCase(), filter=el("filter").value;
  el("delete-upload").hidden=true;
  const matches = text => text.toLowerCase().includes(q);
  if(filter==="Deleted uploads"){
    const deleted=(data.deleted||[]).filter(v=>matches(v.pack+" "+v.name)).sort((a,b)=>b.at-a.at);
    el("total").textContent=deleted.length;
    el("queue").innerHTML=deleted.map(v=>`<div class="queue-card"><b>${esc(v.name)}</b>
      <small>${v.pack} · Deleted ${when(v.at)}</small>
      <button data-restore="${v.pack}">Restore upload</button></div>`).join("") ||
      '<p class="muted">No matching deleted uploads for this profile. Switch to the original uploader to restore.</p>';
    return;
  }
  const catalog=data.guidelines.at(-1).products;
  const products=["All items","Custom products"].includes(filter) ?
    Object.keys(data.custom_owners||{}).filter(code=>matches(code+" "+catalog[code].product_name)) : [];
  let entries = Object.values(data.packs).map(versions=>versions.at(-1));
  entries.sort((a,b)=>Number(b.pack.startsWith("P-"))-Number(a.pack.startsWith("P-")) ||
      (a.pack.startsWith("P-") ? b.at-a.at : a.pack.localeCompare(b.pack)));
  entries = entries.filter(v=>{
    if (!matches(v.pack+" "+v.report.code+" "+nameFor(v))) return false;
    if (filter==="Test uploads") return v.pack.startsWith("P-");
    if (filter==="My reviews") return data.user && v.waiting===data.users[data.user];
    if (filter==="With findings") return v.report.findings.length>0;
    return filter==="All items" || v.status===filter;
  });
  el("total").textContent = entries.length+products.length;
  const cards=products.map(code=>{
    const p=catalog[code];
    return `<div class="queue-card"><b>${esc(p.product_name)}</b>
      <small>${esc(code)} · ${esc(p.net_quantity)} · ₹${esc(p.mrp_inr)}</small>
      <div class="actions"><button data-upload-code="${esc(code)}">Upload artwork</button>
      ${canManage(data.custom_owners[code])?`<button class="remove" data-remove-code="${esc(code)}">Delete</button>`:""}</div></div>`;
  }).join("");
  function artworkRow(v){
    const n=v.report.findings.length;
    return `<button data-pack="${v.pack}" class="${v.pack===selected?'active':''}" aria-current="${v.pack===selected}">
      <span class="thumb"><img alt="" loading="lazy" src="${path(v)}/image"></span>
      <span>${esc(nameFor(v))}<small>${v.pack} · v${v.version} <em class="${n?'':'clean'}">${countText(n)}</em></small>
      ${data.user?'<small>'+esc(v.waiting || v.status)+'</small>':''}</span></button>`;
  }
  const uploads=entries.filter(v=>v.pack.startsWith("P-")).map(artworkRow).join("");
  const samples=entries.filter(v=>!v.pack.startsWith("P-")).map(artworkRow).join("");
  el("delete-upload").hidden=!(selected.startsWith("P-") && canManage(data.packs[selected][0].actor)
    && entries.some(v=>v.pack===selected));
  const section=(title,rows)=>rows ? '<h3 class="queue-label">'+title+'</h3>'+rows : "";
  el("queue").innerHTML=section("Test uploads",uploads)+section("Custom products",cards)+
    (uploads||cards?section("Sample artworks",samples):samples) ||
    '<p class="muted">No matching items. Try another filter.</p>';
}

// Position the original image inside the crop. This preserves fine print at native resolution.
function crop(img, version, box, originalSize) {
  const [w,h]=originalSize, [x,y,r,b]=box;
  const frame=img.parentElement, width=frame.clientWidth, height=frame.clientHeight;
  const factor=Math.min(8, (width-20)/Math.max(1,r-x), (height-14)/Math.max(1,b-y));
  const src=path(version)+"/image";
  if(img.getAttribute("src")!==src)img.src=src;
  Object.assign(img.style,{width:w*factor+"px",height:h*factor+"px",
    left:width/2-(x+r)/2*factor+"px",top:height/2-(y+b)/2*factor+"px"});
}
function evidence() {
  const item = current(), finding = item.report.findings[focusIndex];
  const marker = el("marker");
  const show = finding?.box && (view==="both" || finding.location.toLowerCase()===view);
  marker.hidden = !show;
  el("inspection").hidden = !show;
  el("legend").textContent = !finding ? "No findings · Check both panels before approval." :
    !finding.box ? finding.location+" · Review manually." :
    show ? "Selected area · "+finding.location : "Finding on the "+finding.location.toLowerCase()+" panel";
  if (show) {
    const [w,h] = item.report.size, [x,y,r,b] = finding.box;
    const panelWidth=view==="both"?w:w/2;
    Object.assign(marker.style, {left:100*(x-(view==="back"?w/2:0))/panelWidth+"%",top:100*y/h+"%",
        width:100*(r-x)/panelWidth+"%",height:100*(b-y)/h+"%"});
    el("crop-title").textContent="Selected text · "+(focusIndex+1)+" of "+item.report.findings.length;
    el("crop-meta").textContent="Rule "+finding.rule;
    crop(el("crop-image"),item,finding.box,item.report.size);
  }
}
function scale(n) {
  zoom=Math.min(500,Math.max(100,n));
  const canvas=el("canvas"), desk=canvas.parentElement;
  const [w,h]=current().report.size;
  const style=getComputedStyle(desk);
  const width=desk.clientWidth-2*parseFloat(style.paddingLeft||0);
  const height=desk.clientHeight-2*parseFloat(style.paddingTop||0);
  const fit=Math.min(width,height*w/h/(view==="both"?1:2));
  canvas.dataset.panel=view;
  canvas.style.width=fit>0 ? fit*zoom/100+"px" : "100%";
  el("fit").textContent=zoom===100 ? "Fit" : zoom+"%";
  el("minus").disabled=zoom===100;
  el("plus").disabled=zoom===500;
  document.querySelectorAll("[data-view]").forEach(b=>b.setAttribute("aria-pressed",String(b.dataset.view===view)));
  if(zoom===100) desk.scrollTo(0,0);
  else if(!el("marker").hidden) {
    const rect=el("marker").getBoundingClientRect(), bounds=desk.getBoundingClientRect();
    desk.scrollBy(rect.left-bounds.left+(rect.width-bounds.width)/2, rect.top-bounds.top+(rect.height-bounds.height)/2);
  }
}
function decisionText(d) {
  return `<p>${d.action} by ${esc(d.actor)}</p><small>${when(d.at)} · ${duration(d.seconds)}</small>${d.comment ? '<p>'+esc(d.comment)+'</p>' : ''}`;
}
function checks(item) {
  const findings=item.report.findings, p=masterFor(item), last=item.decisions.at(-1);
  const rejection=last?.action==="Rejected" ? `<div class="callout"><b>Returned by ${last.role}</b><p>${esc(last.comment)}</p></div>` : "";
  const results=findings.length ? findings.map((f,i)=>`
    <button class="issue ${i===focusIndex?'active':''}" data-issue="${i}" aria-pressed="${i===focusIndex}">
    <small><i>${i+1}</i>Rule ${f.rule} · ${f.location}</small>
    <b>${esc(findingName(f))}</b><span>${esc(f.detail)}</span></button>`).join("") :
    '<h3>No issues detected</h3><p>Check both panels before approving. Small or faint text may be missed.</p>';
  const list=s=>s.split("; ").map(x=>"<li>"+esc(x)+"</li>").join("");
  const comparisons=item.report.claim_checks||[];
  const labels={EQUIVALENT:"Equivalent to approved wording",DIFFERENT:"Different from approved wording",REVIEW:"Needs manual review"};
  const sources={cache:"Saved comparison",limit:"Usage limit reached",busy:"Comparison in progress",
    cooldown:"Gemini temporarily paused",unavailable:"Gemini unavailable",oversize:"Text exceeds the request limit",live:"Gemini"};
  const review=comparisons.length ? `<details class="claim-checks"><summary>Claim checks (${comparisons.length})</summary>
    ${comparisons.map(c=>`<p>“${esc(c.claim)}”<br><b>${labels[c.verdict]||labels.REVIEW}</b> · ${sources[c.source]||"Gemini"}</p>`).join("")}</details>` : "";
  const header='<div class="guide-label">'+esc(guideName(item))+'</div>'+review;
  if(!p)return header+rejection+results;
  return header+rejection+results+`<section class="master"><h3>Product master</h3>
    <dl><dt>Net quantity</dt><dd>${esc(p.net_quantity)}</dd><dt>MRP</dt><dd>₹${esc(p.mrp_inr)}</dd></dl>
    <details><summary>Ingredients in order</summary><ol>${list(p.ingredients_in_order)}</ol></details>
    <details><summary>Approved claims</summary><ul>${list(p.approved_claims)}</ul></details></section>`;
}
function ocrDetails({report}) {
  const o=report.ocr;
  if(!o)return "<p>This earlier upload has no saved transcript.</p>";
  let method=o.method.startsWith("rec6")?"Dense text":"English label";
  if(o.method==="base")method="Original geometry";
  else if(o.recovery==="accepted")method="Curved label retry";
  return `<h3>${esc(o.layout)}</h3><p class="muted">RapidOCR · ${method}</p>
      ${o.uncertain.length?`<details class="uncertain"><summary>${o.uncertain.length} low-confidence lines</summary><pre>${esc(o.uncertain.join("\n"))}</pre></details>`:""}
      <pre class="transcript">${esc(o.text)}</pre>`;
}

function reviewSteps(item) {
  const {decisions,waiting}=item;
  const elapsed=duration(Date.now()/1000-(decisions.at(-1)||item).at);
  return data.steps.map((step,i)=>{
    const active=waiting===step;
    let status=waiting?"Pending":"Closed";
    if(decisions[i])status=decisionText(decisions[i]);
    else if(active)status="Waiting · "+elapsed;
    return `<div class="step ${active?'current':''}"><b>${i+1}. ${step}</b>${status}</div>`;
  }).join("");
}

function versionHistory() {
  return '<h3>Version history</h3>'+[...data.packs[selected]].reverse().map(v=>`
      <div class="step"><button data-version="${v.version}">v${v.version} · ${v.status}</button>
      <p>Uploaded by ${esc(v.actor)}</p><p>${esc(guideName(v))}</p><small>${when(v.at)} · ${countText(v.report.findings.length)}</small>
      ${v.decisions.map(d=>'<p><b>'+d.role+'</b></p>'+decisionText(d)).join("")}
      ${(v.changes||[]).map(c=>`<p>${c.action} by ${esc(data.users[c.actor])} · ${when(c.at)}</p>`).join("")}
      <details><summary>File SHA-256</summary><small>${v.digest}</small></details></div>`).join("");
}

const tabViews={checks,ocr:ocrDetails,review:reviewSteps,history:versionHistory};

function details() {
  const item=current(), findings=item.report.findings;
  document.querySelectorAll("[data-tab]").forEach(b=>{
    b.classList.toggle("active",b.dataset.tab===tab);
    b.setAttribute("aria-pressed",String(b.dataset.tab===tab));
  });
  el("tabs").firstElementChild.innerHTML = `Findings <span class="count">${findings.length}</span>`;
  el("detail").innerHTML=tabViews[tab](item);
  reviewActions(item);
  evidence();
}

function reviewActions(item) {
  const {decisions}=item;
  const mine = data.user && item.waiting===data.users[data.user];
  const self = data.user===item.actor;
  let buttons = '<button data-next="review">View review steps</button>';
  const nextProfile=data.test_profiles && item.waiting && !mine &&
    Object.keys(data.users).find(id=>data.users[id]===item.waiting && id!==item.actor);
  if (nextProfile) buttons=`<button class="primary" data-next="switch" data-profile="${nextProfile}">Switch to ${esc(item.waiting)}</button>`;
  else if (!data.user) buttons=`<button class="primary" data-next="login">${data.test_profiles?"Choose demo profile":"Sign in to review"}</button>`;
  else if (mine) buttons='<button data-next="Rejected">Reject</button>' +
    (self ? "" : '<button class="primary" data-next="Approved">Approve</button>');
  else if (item.status==="Rejected" && number===data.packs[selected].length) buttons='<button data-next="revise">Upload revision</button>';
  else if (tab==="review") buttons='<button data-next="history">View history</button>';
  const progress=data.steps.map((_,i)=>decisions[i]?.action==="Approved"?"done":decisions[i]?"failed":item.waiting&&i===decisions.length?"pending":"");
  el("next").innerHTML=`<div class="row"><b>${item.waiting ? "Waiting for "+item.waiting : item.status}</b>
    <small>${progress.filter(p=>p==="done").length}/${progress.length} approved</small></div>
    <div class="trail" aria-hidden="true">${progress.map(p=>'<i class="'+p+'"></i>').join("")}</div>
    ${mine&&self ? '<p>You cannot approve your own upload.</p>' : ''}<div class="actions">${buttons}</div>`;
}
function compare() {
  const versions=data.packs[selected], index=Math.max(1,number-1);
  const pair=versions.slice(index-1,index+1);
  const source=pair.find(v=>v.report.findings.some(f=>f.box));
  el("compare-title").textContent=selected+" · "+nameFor(current());
  el("compare-body").innerHTML=pair.map(v=>`<div class="pair">
    <div class="row"><b>Version ${v.version} · ${v.status}</b><span class="tag ${v.report.findings.length?'warn':'ok'}">${countText(v.report.findings.length)}</span></div>
    <img class="full" src="${path(v)}/image" alt="Version ${v.version}">
    ${source?'<small>Same area on both proofs</small><div class="excerpt"><img alt="Comparison detail"></div>':''}
    ${v.report.findings.map(f=>'<p><b>Rule '+f.rule+'</b> · '+esc(f.detail)+'</p>').join("") || '<p>No automated findings. Verify the changes visually.</p>'}
    </div>`).join("");
  const modal=el("comparison");
  if(!modal.open)modal.showModal();
  if(source)document.querySelectorAll(".excerpt img").forEach((img,i)=>
    crop(img,pair[i],source.report.findings.find(f=>f.box).box,source.report.size));
}
function dialog(title,fields,submit,handler,{scan=false,danger=false}={}) {
  const form=el("entry"), button=el("submit");
  function setBusy(busy) {
    button.disabled=el("close").disabled=busy;
    button.textContent=busy?"Working…":submit;
    el("processing").hidden=!(busy&&scan);
    form.classList.toggle("scanning",busy&&scan);
  }
  el("prompt").textContent=title;
  el("fields").innerHTML=fields;
  el("error").textContent="";
  setBusy(false);
  button.className=danger?"danger":"primary";
  el("modal").showModal();
  form.onsubmit=async e=>{
    e.preventDefault();
    if(button.disabled)return;
    setBusy(true);
    el("error").textContent="";
    try {await handler(new FormData(form));el("modal").close();}
    catch(err){
      if(err.status===409||err.status===401&&data.user){
        el("modal").close();notice(err.message);await refresh(selected,null);
      } else el("error").textContent=err.message;
    }
    finally {setBusy(false);}
  };
}
function profileOptions() {
  return Object.entries(data.users).map(([id,label])=>`<option value="${id}">${esc(label)}</option>`).join("");
}
async function switchProfile(name) {
  if(!data.test_profiles || el("profile").disabled)return;
  el("profile").disabled=true;
  document.querySelector("main").inert=true;
  try {
    if(name)await api("/api/test-profile",{name});
    else await api("/api/logout",{});
    await refresh();
  } finally {
    el("profile").value=data.user||"";
    el("profile").disabled=false;
    document.querySelector("main").inert=false;
  }
}
el("profile").onchange=e=>switchProfile(e.target.value).catch(err=>notice(err.message));
function login(after) {
  const opts=profileOptions();
  if(data.test_profiles) {
    return dialog("Choose a demo profile",`<p>Switch profiles without a password during testing. Production will require a password.</p>
      <label>Profile<select name="name">${opts}</select></label>`,"Continue",async form=>{
        await switchProfile(form.get("name"));
        if(after)setTimeout(after,0);
      });
  }
  dialog("Reviewer sign-in",`<div class="welcome"><img src="/web/pilgrim.png" width="130" alt="Pilgrim"><p>Beauty secrets <em>from around the world</em></p></div>
    <label>Account<select name="name" autocomplete="username">${opts}</select></label>
    <label>Password<input type="password" name="password" autocomplete="current-password" required></label>`,
    "Sign in",async form=>{
      await api("/api/login",Object.fromEntries(form));await refresh();
      if(after) setTimeout(after,0);
    });
}
const guidelineByVersion = version => data.guidelines.find(g=>g.version===Number(version));
function guideOptions() {
  return [...data.guidelines].reverse().map(g=>
    `<option value="${g.version}">v${g.version} · ${esc(g.title)}${g===data.guidelines.at(-1)?" · Current":""}</option>`).join("");
}
function guideSummary(g, preview=false) {
  const parent=guidelineByVersion(g.parent);
  const added=new Set(g.added), updated=new Set(g.updated);
  const productKeys=[...added,...updated,...Object.keys(g.products).filter(k=>!added.has(k)&&!updated.has(k))];
  const products=productKeys.map(k=>{
    const p=g.products[k], old=parent?.products[k];
    const fields=Object.entries(p).map(([f,value])=>
      `<dt>${esc(f.replaceAll("_"," "))}</dt><dd>${old&&old[f]!==value?"<del>"+esc(old[f])+"</del> → ":""}${esc(value||"—")}</dd>`).join("");
    return `<details><summary>${esc(k)} · ${esc(p.product_name)}${added.has(k)?" · New":updated.has(k)?" · Changed":""}</summary><dl>${fields}</dl></details>`;
  }).join("");
  return `<section class="summary">
    <h3>${preview?"Preview · ":""}v${g.version} · ${esc(g.title)}</h3>
    <small>${g.at?esc(data.users[g.actor]||g.actor)+" · "+when(g.at):"Pending activation"}${parent?" · Based on v"+g.parent:""}</small>
    ${g.files.map(f=>`<p><b>${esc(f.name)}</b> · ${f.replace?"Replace":"Merge"}</p>
      ${f.mapped?`<small>Mapped · ${esc(f.mapped.join(", "))}</small>`:""}
      ${f.ignored?.length?`<p class="callout">Ignored columns · ${esc(f.ignored.join(", "))}</p>`:""}
      ${f.markdown?`<details><summary>Source Markdown</summary><pre>${esc(f.markdown)}</pre></details>`:""}`).join("")}
    ${parent?`<p>${g.added.length} added · ${g.updated.length} changed · ${g.removed.length} removed</p>`:""}
    ${g.removed.length?`<p class="callout">Removed · ${esc(g.removed.join(", "))}</p>`:""}
    <details ${preview&&(g.added.length||g.updated.length)?"open":""}><summary>Product master · ${productKeys.length} products</summary><div class="catalog">${products}</div></details>
    <details><summary>Pilgrim standard checks</summary><pre>${esc(data.standard)}</pre></details>
    ${g.checks.length?`<details ${preview?"open":""}><summary>Additional rules · ${g.checks.length} · ${g.checks.filter(r=>r.kind==="review").length} for human review</summary>
      ${g.checks.map((r,i)=>`<p><b>G${i+1} · ${({review:"Human review",require:"Required text",forbid:"Forbidden text"})[r.kind]}</b> — ${esc(r.text)}</p>`).join("")}</details>`:""}
    </section>`;
}
function library(version,onUse) {
  if(!data.user)return login(()=>library());
  const dialog=el("library"), form=el("guide-form"), parent=el("guide-parent"), save=el("save-guide");
  form.reset();
  parent.innerHTML=guideOptions();
  if(version)parent.value=version;
  let token=null;
  function stage(result) {
    token=result?.token;
    el("draft").hidden=!token;
    el("edit-again").hidden=!token;
    el("guide-edit").hidden=Boolean(token);
    el("guide-error").textContent="";
    el("draft").innerHTML=token?guideSummary(result.draft,true)+
      "<p>Activating makes this the default for new uploads. Existing reviews keep their original version.</p>":"";
    save.textContent=token?"Activate version":"Preview changes";
    dialog.scrollTop=0;
  }
  parent.onchange=()=>{
    const g=guidelineByVersion(parent.value);
    el("based-on").textContent="From v"+g.version;
    el("guide-summary").innerHTML=guideSummary(g);
  };
  parent.onchange();
  stage(null);
  el("edit-again").onclick=()=>stage(null);
  dialog.oncancel=e=>{if(save.disabled)e.preventDefault();};
  form.onsubmit=async e=>{
    e.preventDefault();
    if(save.disabled)return;
    const fields=new FormData(form);
    for(const name of ["master","checklist","rules"])if(!fields.get(name)?.name)fields.delete(name);
    save.disabled=el("close-library").disabled=el("edit-again").disabled=true;
    el("guide-error").textContent="";
    try {
      if(!token) stage(await api("/api/guidelines/preview",fields));
      else {
        fields.set("token",token);
        const saved=await api("/api/guidelines/activate",fields);
        await refresh();
        if(saved.added.length){
          el("filter").value="All items";
          el("search").value="";
          queue();
          el("queue").querySelector("[data-upload-code]")?.closest(".queue-card").scrollIntoView?.({block:"nearest"});
        }
        dialog.close();
        if(onUse)onUse(saved);
        else notice("Guidelines v"+saved.version+" activated");
      }
    } catch(err) {
      if(err.status===409) {
        stage(null);
        await refresh();
        const selectedParent=parent.value;
        parent.innerHTML=guideOptions();
        parent.value=selectedParent;
        parent.onchange();
      }
      el("guide-error").textContent=err.message;
    } finally {save.disabled=el("close-library").disabled=el("edit-again").disabled=false;}
  };
  dialog.showModal();
}
el("guidelines").onclick=()=>library();
el("close-library").onclick=()=>el("library").close();

function upload(revision, preferredCode) {
  if(!data.user) return login(()=>upload(revision, preferredCode));
  const product=current().report.code;
  const fixed=revision&&product!=="_unmatched";
  dialog(revision?"Upload "+selected+" v"+(number+1):"Upload artwork",`
    <label class="art-input">Artwork or product photo
      <input type="file" id="file" name="file" accept="image/png,image/jpeg,image/avif,image/webp,.jxl,.avif" required>
      <small>PNG, JPEG, WebP, AVIF or JXL · 4 MB max</small>
      <img id="preview" hidden alt="Selected artwork preview">
    </label>
    <label>Guideline version<select name="guideline_version" id="guide-choice">${guideOptions()}</select></label>
    <button type="button" id="add-guide">＋ Add product master, Excel or Markdown rules</button>
    <label>Product<select id="product" name="code" required ${fixed?"disabled":""}></select></label>
    <p class="muted">For two-panel proofs, put the front on the left. A single view needs manual review. ${data.gemini_enabled?"Gemini compares unmatched front-panel claims with approved wording. Only claim text is sent.":"Unmatched claims need manual review."}</p>
    ${revision?"<p>This restarts review at Design lead.</p>":""}
    ${data.user!=="designer"?'<p class="callout">Your role is an approval step. You cannot approve your own upload. Use the Designer account to complete all five steps.</p>':""}`,"Run checks",async form=>{
      if(revision){form.set("pack",selected);form.set("base",number);if(fixed)form.set("code",product);}
      const item=await api("/api/upload",form);
      tab="checks";el("search").value="";el("filter").selectedIndex=0;
      await refresh(item.pack,item.version);
      el("queue").scrollTop=el("queue").scrollLeft=0;
      notice(item.pack+" v"+item.version+" · "+countText(item.report.findings.length));
    },{scan:true});
  const choice=el("guide-choice"), selector=el("product");
  function populate(preferred) {
    const g=guidelineByVersion(choice.value);
    const previous=preferred||selector.value;
    selector.innerHTML='<option value="">Choose a product</option><option value="_unmatched">No master · Check visible text</option>'+
      Object.entries(g.products).map(([key,p])=>`<option value="${esc(key)}">${esc(key)} · ${esc(p.product_name)}</option>`).join("");
    selector.value=previous==="_unmatched"||Object.hasOwn(g.products,previous)?previous:"";
    const missing=fixed&&!selector.value;
    choice.setCustomValidity(missing?"Choose a version containing "+product:"");
    el("error").textContent=choice.validationMessage||"";
  }
  if(revision)choice.value=current().report.guideline_version||1;
  choice.onchange=()=>populate(fixed?product:null);
  populate(revision?product:preferredCode);
  el("add-guide").onclick=()=>library(choice.value,g=>{
    choice.innerHTML=guideOptions();
    choice.value=g.version;
    populate(fixed?product:g.added.length===1?g.added[0]:null);
  });
  const input=el("file"), preview=el("preview");
  preview.onerror=()=>{preview.hidden=true;};
  let url;
  input.onchange=()=>{
    if(url)URL.revokeObjectURL(url);
    const file=input.files[0];
    const error=file&&file.size>4*1024*1024?"Choose a file under 4 MB.":"";
    input.setCustomValidity(error);el("error").textContent=error;
    preview.hidden=!file||Boolean(error);
    if(!preview.hidden){url=URL.createObjectURL(file);preview.src=url;}
  };
  el("modal").addEventListener("close",()=>{if(url)URL.revokeObjectURL(url);},{once:true});
}
function decision(action) {
  const reject=action==="Rejected", button=reject?"Reject":"Approve", item=current();
  const next=data.steps[item.decisions.length+1];
  const outcome=reject?"Returns this artwork to the designer.":next?"The next reviewer is "+next+".":"This completes review and marks the pack ready to print.";
  dialog(button+" "+selected+" v"+number,`<p>${countText(item.report.findings.length)}. ${outcome}</p>
    <label>${reject?"Required corrections":"Comment (optional)"}<textarea name="comment" maxlength="1200" ${reject?"required":""}></textarea></label>`,button,async form=>{
      if(reject&&!form.get("comment").trim())throw new Error("Describe what the designer needs to change.");
      await api(path()+"/decision",{action,comment:form.get("comment")});tab="review";await refresh();notice(outcome);
    },{danger:reject});
}
function confirmRemoval(owner, title, explanation, submit, remove) {
  const change=owner!==data.user;
  if(!canManage(owner))return;
  const role=esc(data.users[owner]);
  dialog(title,explanation+(change?`<p>This will switch your demo profile to <b>${role}</b>, the original uploader.</p>`:""),
    change?"Switch to "+data.users[owner]+" and delete":submit, async()=>{
      if(change)await switchProfile(owner);
      await remove();
    },{danger:true});
}
el("delete-upload").onclick=()=>{
  const versions=data.packs[selected], v=versions.at(-1), owner=versions[0].actor;
  confirmRemoval(owner,"Delete upload "+v.pack+"?",
    `<p><b>${esc(nameFor(v))}</b></p><p>Remove ${versions.length===1?"this artwork":"all "+versions.length+" versions"} from the shared queue? The files, reports and approval history are kept. Restore from <b>Deleted uploads</b> as ${esc(data.users[owner])}.</p>`,
    "Delete upload",async()=>{
      await api("/api/packs/"+v.pack+"/visibility",{action:"Deleted",version:v.version,
        decisions:v.decisions.length,changes:v.changes?.length||0});
      tab="checks";el("search").value="";el("filter").selectedIndex=0;
      await refresh(null,null);
      notice(v.pack+" deleted. Restore it under Deleted uploads.");
    });
};
function removeProduct(code){
  const g=data.guidelines.at(-1), product=g.products[code];
  confirmRemoval(data.custom_owners[code],"Delete product "+code+"?",
    `<p><b>${esc(product.product_name)}</b> will be removed from the default product list for everyone. This creates a new guideline version. Older guidelines and existing artwork reviews stay available.</p>`,
    "Delete product",async()=>{
      await api("/api/products/remove",{code,base:g.version});
      el("filter").selectedIndex=0;el("search").value="";
      await refresh();
      notice(code+" removed from the current catalog.");
    });
}
async function restoreUpload(button,pack){
  const v=data.deleted.find(item=>item.pack===pack);
  button.disabled=true;
  try{
    await api("/api/packs/"+pack+"/visibility",{action:"Restored",version:v.version,
      decisions:v.decisions,changes:v.changes});
    tab="checks";el("filter").selectedIndex=0;el("search").value="";
    await refresh(pack,v.version);
    notice(pack+" restored.");
  }catch(err){
    button.disabled=false;
    notice(err.message);
    if(err.status===409 || err.status===401)await refresh();
  }
}
el("queue").onclick=e=>{
  const button=e.target.closest("button");
  if(!button)return;
  const {pack,uploadCode,removeCode,restore}=button.dataset;
  if(pack){tab="checks";choose(pack);}
  else if(uploadCode)upload(false,uploadCode);
  else if(removeCode)removeProduct(removeCode);
  else if(restore)restoreUpload(button,restore).catch(err=>notice(err.message));
};
el("version").onchange=e=>choose(selected,Number(e.target.value));
el("filter").onchange=queue;
el("search").oninput=queue;
el("tabs").onclick=e=>{const t=e.target.closest("button")?.dataset.tab;if(t){tab=t;details();}};
el("detail").onclick=e=>{
  const button=e.target.closest("button");
  if(!button)return;
  if(button.dataset.version){tab="checks";choose(selected,Number(button.dataset.version));}
  else {
    focusIndex=Number(button.dataset.issue);
    const location=current().report.findings[focusIndex].location.toLowerCase();
    if(view!=="both")view=["front","back"].includes(location)?location:"both";
    document.querySelectorAll("[data-issue]").forEach(b=>{
      b.classList.toggle("active",b===button);b.setAttribute("aria-pressed",String(b===button));
    });
    evidence();scale(zoom);
  }
};
el("next").onclick=e=>{
  const action=e.target.dataset.next;
  if(action==="login")login();
  else if(action==="switch")switchProfile(e.target.dataset.profile).catch(err=>notice(err.message));
  else if(action==="revise")upload(true);
  else if(action==="review"||action==="history"){tab=action;details();}
  else if(action)decision(action);
};
el("account").onclick=async()=>{
  if(!data.user)return login();
  try{await api("/api/logout",{});tab="checks";await refresh("A04",1);}
  catch(err){notice(err.message);}
};
el("upload").onclick=()=>upload(false);
el("revise").onclick=()=>upload(true);
el("compare").onclick=compare;
el("close-compare").onclick=()=>el("comparison").close();
el("close").onclick=()=>el("modal").close();
el("modal").oncancel=e=>{if(el("submit").disabled)e.preventDefault();};
el("fit").onclick=()=>scale(100);
el("plus").onclick=()=>scale(zoom+50);
el("minus").onclick=()=>scale(zoom-50);
document.querySelectorAll("[data-view]").forEach(b=>b.onclick=()=>{view=b.dataset.view;evidence();scale(100);});
el("expand").onclick=()=>{
  const expanded=document.querySelector(".proof").classList.toggle("expanded");
  el("expand").title=expanded?"Restore proof":"Expand proof";
  el("expand").setAttribute("aria-label",el("expand").title);
  evidence();scale(zoom);
};
window.addEventListener("keydown",e=>{
  if(e.key==="Escape"&&document.querySelector(".proof.expanded"))el("expand").click();
});
window.addEventListener("resize",()=>{
  if(!data)return;
  evidence();scale(zoom);
  if(el("comparison").open)compare();
});
refresh().catch(err=>{el("name").textContent=err.message;notice("Reload to try again.");});
