"use strict";
const el = id => document.getElementById(id);
const esc = value => String(value).replaceAll("&","&amp;").replaceAll("<","&lt;").replaceAll(">","&gt;").replaceAll('"',"&quot;");
const when = at => new Date(at * 1000).toLocaleString();
function duration(seconds) {
  if (seconds < 60) return Math.max(0,Math.floor(seconds)) + "s";
  if (seconds < 3600) return Math.floor(seconds / 60) + " min";
  return Math.floor(seconds / 3600) + "h " + Math.floor(seconds % 3600 / 60) + "m";
}
let data, selected = "A04", number, tab = "checks", focusIndex = 0, zoom = 100;
const current = () => data.packs[selected][number-1];
const path = () => "/api/packs/" + selected + "/" + number;
const nameFor = v => data.products[v.report.code].product_name;
function notice(message) {
  el("notice").textContent = message;
  el("notice").hidden = false;
  setTimeout(()=>el("notice").hidden=true, 5500);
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
    throw new Error(typeof detail === "string" ? detail : "Could not complete the request. Refresh and try again.");
  }
  return response.json();
}
async function refresh(id=selected, version=number) {
  data = await api("/api/workspace");
  el("account").textContent = data.user ? data.users[data.user] + " · Sign out" : "Sign in";
  choose(data.packs[id] ? id : "A04", version);
}
function choose(id, v) {
  selected = id;
  const versions = data.packs[id];
  number = versions[v-1] ? v : versions.length;
  focusIndex = 0;
  const item = current();
  el("version").innerHTML = versions.map(x=>`<option value="${x.version}">v${x.version}</option>`).join("");
  el("version").value = number;
  el("meta").innerHTML = `${id} · ${item.report.code} <span class="pill">${item.status}</span> ${data.user ? "" : "Sample preview"}`;
  el("name").textContent = nameFor(item);
  el("revise").hidden = number !== versions.length;
  el("csv").href = path()+"/report";
  el("art").src = path()+"/image";
  el("size").textContent = "Front + back · "+item.report.size.join(" × ")+" px";
  scale(100);
  queue();
  details();
}
function queue() {
  const q = el("search").value.toLowerCase(), filter=el("filter").value;
  let entries = Object.entries(data.packs).map(([k,versions])=>versions.at(-1));
  entries.sort((a,b)=>Number(b.pack.startsWith("P-"))-Number(a.pack.startsWith("P-")) ||
      (a.pack.startsWith("P-") ? b.at-a.at : a.pack.localeCompare(b.pack)));
  entries = entries.filter(v=>{
    if (!(v.pack+" "+v.report.code+" "+nameFor(v)).toLowerCase().includes(q)) return false;
    if (filter==="My reviews") return data.user && v.waiting===data.users[data.user];
    if (filter==="With findings") return v.report.findings.length>0;
    return filter==="All artworks" || v.status===filter;
  });
  el("total").textContent = entries.length;
  el("queue").innerHTML = entries.map(v=>`<button data-pack="${v.pack}" class="${v.pack===selected?'active':''}">
    ${esc(nameFor(v))}<small>${v.pack} · v${v.version} · ${v.waiting || v.status}</small></button>`).join("") ||
    '<p class="muted">No matching artworks.</p>';
}
function evidence() {
  const item = current(), finding = item.report.findings[focusIndex];
  const marker = el("marker");
  marker.hidden = !finding?.box;
  el("legend").textContent = !finding ? "No automated findings. Human approval is still required." :
    finding.box ? "Highlighted on the "+finding.location.toLowerCase()+" panel · Rule "+finding.rule :
    finding.location+" · Missing text has no exact position.";
  if (finding?.box) {
    const [w,h] = item.report.size, [x,y,r,b] = finding.box;
    Object.assign(marker.style, {left:100*x/w+"%",top:100*y/h+"%",width:100*(r-x)/w+"%",height:100*(b-y)/h+"%"});
  }
}
function decisionText(d) {
  return `<p>${d.action} by ${esc(d.actor)}</p><small>${when(d.at)} · ${duration(d.seconds)}</small>${d.comment ? '<p>'+esc(d.comment)+'</p>' : ''}`;
}
function details() {
  const item=current(), findings=item.report.findings, decisions=item.decisions;
  document.querySelectorAll("[data-tab]").forEach(b=>b.classList.toggle("active",b.dataset.tab===tab));
  el("tabs").firstElementChild.textContent = "Findings ("+findings.length+")";
  const area=el("detail");
  if (tab==="checks") {
    area.innerHTML = findings.length ? '<h3>Check the marked copy</h3>'+findings.map((f,i)=>`
      <button class="issue ${i===focusIndex?'active':''}" data-issue="${i}">
      <small>Rule ${f.rule} · ${f.location}</small>
      <b>${f.error_type.split("_").map(w=>w==="MRP" ? w : w.toLowerCase()).join(" ").replace(/^./, c=>c.toUpperCase())}</b>
      <span>${esc(f.detail)}</span></button>`).join("") :
      '<h3>No issues detected</h3><p>Check the printed copy before approving. OCR can miss small or faint text.</p>';
    const p=data.products[item.report.code];
    area.innerHTML += `<div class="step"><b>Product master · ${p.product_code}</b><p>${p.net_quantity} · MRP ₹${p.mrp_inr}</p></div>
      <details class="step"><summary>Approved ingredients and claims</summary><p>${esc(p.ingredients_in_order)}</p><p>${esc(p.approved_claims)}</p></details>`;
  } else if (tab==="review") {
    area.innerHTML=data.steps.map((s,i)=>{
      const d=decisions[i], active=item.waiting===s;
      const elapsed=duration(Date.now()/1000-(decisions.at(-1)||item).at);
      return `<div class="step ${active?'current':''}"><b>${i+1}. ${s}</b>${d ? decisionText(d) :
        active ? "Waiting · "+elapsed : item.waiting ? "Pending" : "Closed"}</div>`;
    }).join("");
  } else {
    area.innerHTML='<h3>Version history</h3>'+[...data.packs[selected]].reverse().map(v=>`
      <div class="step"><button data-version="${v.version}">v${v.version} · ${v.status}</button>
      <p>Uploaded by ${esc(v.actor)}</p><small>${when(v.at)} · ${v.report.findings.length} findings</small>
      ${v.decisions.map(d=>'<p><b>'+d.role+'</b></p>'+decisionText(d)).join("")}
      <details><summary>File SHA-256</summary><small>${v.digest}</small></details></div>`).join("");
  }
  const mine = data.user && item.waiting===data.users[data.user];
  const self = data.user===item.actor;
  let buttons = '<button data-next="review">View review steps</button>';
  if (!data.user) buttons='<button class="primary" data-next="login">Sign in to review</button>';
  else if (mine) buttons='<button data-next="Rejected">Reject</button>' +
    (self ? "" : '<button class="primary" data-next="Approved">Approve</button>');
  else if (item.status==="Rejected" && number===data.packs[selected].length) buttons='<button data-next="revise">Upload revision</button>';
  else if (tab==="review") buttons='<button data-next="history">View history</button>';
  el("next").innerHTML=`<b>${item.waiting ? "Waiting for "+item.waiting : item.status}</b>
    ${mine&&self ? '<p>You cannot approve your own upload.</p>' : ''}<div class="actions">${buttons}</div>`;
  evidence();
}
function scale(n) {
  zoom=Math.min(400,Math.max(100,n));
  el("canvas").style.width=zoom+"%";
  el("fit").textContent=zoom===100 ? "Fit" : zoom+"%";
  const desk=el("canvas").parentElement;
  if(zoom===100) desk.scrollTo(0,0);
  else if(!el("marker").hidden) el("marker").scrollIntoView({block:"nearest",inline:"center"});
}
function dialog(title,fields,submit,handler) {
  const form=el("entry");
  el("prompt").textContent=title;
  el("fields").innerHTML=fields;
  el("error").textContent="";
  el("submit").textContent=submit;
  el("modal").showModal();
  form.onsubmit=async e=>{
    e.preventDefault();
    el("submit").disabled=true;
    el("submit").textContent="Working…";
    el("close").disabled=true;
    try {await handler(new FormData(form));el("modal").close();}
    catch(err){el("error").textContent=err.message;}
    finally {el("submit").disabled=false;el("close").disabled=false;el("submit").textContent=submit;}
  };
}
function login(after) {
  const opts=Object.entries(data.users).map(([id,label])=>`<option value="${id}">${label} (${id})</option>`).join("");
  dialog("Reviewer sign-in",`<label>Account<select name="name">${opts}</select></label>
    <label>Password<input type="password" name="password" autocomplete="current-password" required></label>`,
    "Sign in",async form=>{
      await api("/api/login",Object.fromEntries(form));await refresh();
      if(after) setTimeout(after,0);
    });
}
function upload(revision) {
  if(!data.user) return login(()=>upload(revision));
  const product=current().report.code;
  const opts=Object.entries(data.products).map(([key,p])=>`<option value="${key}" ${key===product?'selected':''}>${key} · ${esc(p.product_name)}</option>`).join("");
  dialog(revision?"Upload a new version":"Upload artwork",`<label>Product<select name="code" ${revision?"disabled":""}>${opts}</select></label>
    <label>Front and back in one file<input type="file" name="file" accept="image/png,image/jpeg" required></label>
    <p class="muted">PNG or JPEG up to 6 MB. Unmatched claims may be sent to Gemini for review.</p>
    ${revision?"<p>Uploading restarts approval at Design lead and supersedes the current version.</p>":""}`,"Run checks",async form=>{
      if(revision){form.set("pack",selected);form.set("base",number);form.set("code",product);}
      const item=await api("/api/upload",form);
      tab="checks";el("search").value="";el("filter").selectedIndex=0;
      await refresh(item.pack,item.version);
    });
}
function decision(action) {
  const reject=action==="Rejected", button=reject?"Reject":"Approve", item=current();
  dialog(button+" "+selected+" v"+number,`<p>${item.report.findings.length} automated findings. Confirm you reviewed this version.</p>
    <label>${reject?"Required corrections":"Comment (optional)"}<textarea name="comment" maxlength="1200" ${reject?"required":""}></textarea></label>`,button,async form=>{
      await api(path()+"/decision",{action,comment:form.get("comment")});tab="review";await refresh();
    });
}
el("queue").onclick=e=>{const id=e.target.closest("button")?.dataset.pack;if(id){tab="checks";choose(id);}};
el("version").onchange=e=>choose(selected,Number(e.target.value));
el("filter").onchange=queue;
el("search").oninput=queue;
el("tabs").onclick=e=>{if(e.target.dataset.tab){tab=e.target.dataset.tab;details();}};
el("detail").onclick=e=>{
  const button=e.target.closest("button");
  if(!button)return;
  if(button.dataset.version){tab="checks";choose(selected,Number(button.dataset.version));}
  else {focusIndex=Number(button.dataset.issue);details();if(zoom>100)scale(zoom);}
};
el("next").onclick=e=>{
  const action=e.target.dataset.next;
  if(action==="login")login();
  else if(action==="revise")upload(true);
  else if(action==="review"||action==="history"){tab=action;details();}
  else if(action)decision(action);
};
el("account").onclick=async()=>{
  if(!data.user)return login();
  await api("/api/logout",{});tab="checks";await refresh("A04",1);
};
el("upload").onclick=()=>upload(false);
el("revise").onclick=()=>upload(true);
el("close").onclick=()=>el("modal").close();
el("modal").oncancel=e=>{if(el("submit").disabled)e.preventDefault();};
el("fit").onclick=()=>scale(100);
el("plus").onclick=()=>scale(zoom+50);
el("minus").onclick=()=>scale(zoom-50);
refresh().catch(err=>{el("name").textContent=err.message;notice("Reload to try again.");});
