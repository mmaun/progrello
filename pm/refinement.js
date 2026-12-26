// Planning decisions do not confer delivery authority.
const rfColors=["#8395b3","#577bed","#8465da","#a376dd","#cb942c","#3587be","#378cac","#de8140","#2fa49d","#259579"];
const rfShort=["Ideas","Strategy","Epics","Features","Priority","Refinement","Estimates","Governance","Readiness","Delivery"];
const rfStates={"Queued":"var(--mut)","Working":"#528cf7","Collaborating":"var(--violet)","Input required":"var(--amber)","Awaiting approval":"#dd8436","Approved":"var(--teal)","Blocked":"var(--red)"};
const rfURL=id=>"#/backlog/refine/"+encodeURIComponent(id);
function rfDisplay(x){
  if(Array.isArray(x))return x.length?"<ol>"+x.map(v=>"<li>"+rfDisplay(v)+"</li>").join("")+"</ol>":"None";
  if(x && typeof x==="object")return Object.entries(x).map(([k,v])=>`<div class="rf-field"><b>${esc(({mvp:"MVP",kpis:"KPIs",wsjf:"WSJF",okrs:"OKRs"})[k]||k.replaceAll("_"," "))}</b>${rfDisplay(v)}</div>`).join("");
  return esc(typeof x==="boolean"?(x?"Yes":"No"):x);
}
async function rfAlerts(){
  const node=document.getElementById("rf-alert");
  if(!node||document.hidden)return;
  try{
    const counts=await piRequest("refinement");
    const entries=Object.entries(counts).filter(([,n])=>n.founder);
    const panel=document.getElementById("rf-summary");
    if(panel)panel.innerHTML=Object.entries(counts).map(([id,n])=>`<a class="rf-summary" href="${rfURL(id)}"><b>${esc(P.teams.find(t=>t.id===id)?.name||id)} · Refinement</b> ${n.total} tickets · ${n.active} active · ${n.founder} for you · ${n.attention-n.founder} team follow-ups · ${n.ready} reached delivery →</a>`).join("");
    node.textContent=entries.length?"Backlog · "+entries.reduce((a,[,n])=>a+n.founder,0)+" for you":"";
    node.href=entries.length?rfURL(entries[0][0]):"#/backlog";
  }catch{}
}
if(PI_LOCAL && typeof document!=="undefined" && document.getElementById("rf-alert")){
  setInterval(rfAlerts,30000);queueMicrotask(rfAlerts);
}
function refinementPage(){
  const id=location.hash.split("/")[3]||sessionStorage.getItem("rf-team");
  const team=P.teams.find(t=>encodeURIComponent(t.id)===id)||P.teams[0];
  if(!team)return '<h1>Backlog refinement</h1><a href="#/teams">Create a team →</a>';
  sessionStorage.setItem("rf-team",encodeURIComponent(team.id));
  queueMicrotask(()=>rfMount(team.id));
  return `<div class="section-title"><h1>Backlog refinement</h1><a href="#/backlog/list">Portfolio backlog ↗</a></div>
    <div class="team-switch">${P.teams.map(t=>`<a href="${rfURL(t.id)}" ${t===team?'aria-current="page"':""}>${esc(t.name)}</a>`).join("")}</div>
    <section id="refine"><p role="status">Loading tickets…</p></section>`;
}
function rfMount(team){
  const root=document.getElementById("refine");
  if(!root)return;
  let scope=null,archive=false,kind="",search="",data,selected,drag,stage=0,timer,seq=0,busy=false,filter=false;
  const q=s=>root.querySelector(s);
  const attention=c=>!c.archived&&(c.flow?.attention||["Input required","Awaiting approval","Blocked"].includes(c.delivery||c.status));
  const notice=e=>{const p=q("[data-risk-alert]")||q("[role=alert]");if(p)p.textContent=e.message;else root.textContent=e.message};
  let index=new Map();
  const card=id=>index.get(id);
  const pullButton=c=>!archive&&c.kind==="Story"&&c.lane===9&&c.can_pull?
    `<div class="rf-dest"><button class="rf-send" type="button" data-transfer="${esc(c.id)}">Send to Kanban</button>
    <button type="button" class="rf-send" data-assign="${esc(c.id)}">Assign to sprint</button></div>`:"";
  const movable=c=>!c.archived&&!c.origin&&c.status==="Approved"&&!c.split&&c.stage<9;
  const parents=c=>{
    const chain=[];
    for(let x=c;x&&!chain.includes(x);x=card(x.parent))chain.unshift(x);
    return chain;
  };
  const branch=c=>c?.kind==="Epic"||c?.kind==="Feature";
  const colour=c=>c.archived?"green":c.delivery==="Blocked"||c.status==="Blocked"?"red":
    ["Awaiting approval","Input required"].includes(c.status)?"orange":
    ["Working","Collaborating","Queued","In progress","In QA","In review"].includes(c.delivery||c.status)?"yellow":
    c.defined||["Approved","Ready for sprint"].includes(c.status)?"green":branch(c)?"red":"neutral";
  const badge=c=>`<span class="rf-kind" data-kind="${esc(c.display_kind||c.kind)}">${esc(c.display_kind||c.kind)}</span>`;
  function status(c){
    let label=c.delivery?(c.delivery_source||"Kanban")+" · "+c.delivery:c.origin_board?c.origin+" · "+c.status:c.status;
    if(c.needs_founder||(c.stage===7&&c.flow?.attention&&c.resolution?.decisions.some(d=>d.state==="Open")))
      return '<span class="rf-warn">Your decision needed</span>';
    if(c.flow?.attention&&reviewLimit(c))return '<span class="rf-warn">Review limit reached</span>';
    if(c.flow?.attention)return '<span class="rf-warn">Team follow-up</span>';
    if(data.paused&&c.status==="Queued")label="Paused";
    if(c.can_pull&&c.lane===9)label="Ready for delivery";
    if(branch(c)){
      if(c.archived)label="Delivered";
      else if(!c.origin&&c.status!=="Approved")label=data.stages[c.stage]+" · "+c.status;
      else if(c.defined)label="Definition complete";
      else label="Definition pending";
    }
    return `<span class="rf-status" data-tone="${colour(c)}">${esc(label)}</span>`;
  }
  function progress(c){
    const label=c.seed?.work_type==="Enabler"?"<small>Technical enabler</small>":"";
    return label+progressBar(c);
  }
  function progressBar(c){
    const f=c.flow;
    if(f&&!c.archived&&!c.split&&(c.kind!=="Feature"||c.stage===4)){
      const who=c.actor&&["Working","Collaborating"].includes(c.status)?teamLabels(team).name(c.actor):"";
      return `<div class="rf-progress rf-flow" data-warn="${!!f.attention}"><small>${esc(f.step)} · ${f.percent}%</small>
        <progress aria-label="Refinement progress" max="100" value="${f.percent}"></progress>
        ${f.percent<100&&!f.attention?`<small>${esc(who||(data.paused?"Paused":c.retry_at?"Retry scheduled":c.repair_method?"PO follow-up queued":"Queued"))} · ${f.received}/${f.total} replies</small>`:""}</div>`;
    }
    if(!c.progress)return "";
    const {done,total,features,closed}=c.progress;
    const value=total?Math.round(100*done/total):0;
    return `<div class="rf-progress">${features?`<small>${closed} of ${features} features delivered</small>`:""}
      ${total?`<progress aria-label="Story delivery" max="${total}" value="${done}"></progress>
      <small>${done} of ${total} stories done · ${value}%</small>`:c.archived?"":`<small>${c.kind==="Epic"&&!features?"No features yet":"No stories yet"}</small>`}</div>`;
  }
  const reviewLimit=c=>c.stage===7&&c.rounds>=c.round_limit;
  function riskDesk(c){
    if(c.stage!==7||c.archived||c.origin)return "";
    const plan=c.resolution, decisions=plan?.decisions||[], open=decisions.filter(d=>d.state==="Open").length;
    const waiting=!["Input required","Blocked"].includes(c.status);
    const entries=c.conversation||[];
    const label=name=>name==="PO"?"Product Owner":teamLabels(team).name(name);
    return `<section class="rf-desk">
      ${c.coord?`<p role="status">${esc(c.message||"Waiting for the Product Owner")}</p>`:c.retry_at?`<p>${esc(c.message)}</p>`:""}
      ${c.can_correct?'<button class="pi-button" data-correct-security>Correct and verify findings</button>':""}
      <div role="alert" data-risk-alert></div>
      <p><b>${reviewLimit(c)?"Automatic reviews stopped":("Reviews completed · "+c.rounds+" of "+c.round_limit)}</b>
        ${reviewLimit(c)?`<br><small>${c.rounds} completed · limit ${c.round_limit}. No further automatic rounds.</small>`:""}</p>
      ${c.can_override&&!open?`<p>Continue planning with the outstanding findings recorded. No work or release is authorised.</p>
        <button class="pi-button" data-override-security>Override → Definition of Ready</button>`:""}
      ${!waiting&&open?`<small>${reviewLimit(c)?"Review limit reached. Record your choice first.":"Review resumes automatically after "+(open===1?"your answer":"all "+open+" answers")+"."} Planning only. No work or access authorised.</small>
        ${decisions.filter(d=>d.state==="Open").map(d=>`<article><b>${esc(d.question)}</b><p>${esc(d.recommendation)}</p>
          <div class="rf-actions"><button class="pi-button" data-risk-id="${esc(d.id)}" data-answer="Approved">Approve recommendation</button>
          <button class="back" data-risk-id="${esc(d.id)}" data-answer="Declined">Decline</button></div></article>`).join("")}
        <button class="back" data-discuss-risk>Discuss with PO</button>`:""}
      ${!waiting&&!open?`<div class="rf-actions">
        ${reviewLimit(c)?"":'<button class="pi-button" data-resolve-risk>Resolve automatically</button>'}
        <button class="back" data-discuss-risk>Discuss</button>
        <button class="back" data-review-risk>Review decisions</button></div>
        <small>Only P0 and P1 gaps in the story or acceptance criteria block this review. Delivery approvals stay separate.</small>`:""}
      ${plan?`<details data-choices><summary>Decision history</summary>
        ${decisions.filter(d=>d.state!=="Open").map(d=>`<article><b>${esc(d.state)} · Planning only</b><p>${esc(d.question)}</p>${esc(d.recommendation)}</article>`).join("")||"<p>No recorded answers yet.</p>"}</details>
        ${!open&&decisions.length&&waiting?"<p role='status'>Decision recorded. Security review in progress.</p>":""}
        <details><summary>${c.security_policy&&!plan.story_only?"Earlier plan · reference only":"Resolution plan"} · ${plan.actions.length} actions</summary><p>${esc(plan.summary)}</p>
        ${plan.actions.map(a=>`<p><b>${esc(label(a.owner))}</b> · ${esc(a.task)}</p>`).join("")}
        ${Object.values(plan.dependencies).map(x=>`<p>Linked story <b>${esc(x.title)}</b> · ${esc(x.status)}</p>`).join("")}</details>`:""}
      ${entries.length?`<details ${entries.at(-1)?.by==="Founder"||entries.at(-2)?.by==="Founder"?"open":""}><summary>Conversation · ${entries.length}</summary>
      ${entries.map(m=>`<p><b>${esc(m.by)}</b><br>${esc(m.text)}</p>`).join("")}</details>`:""}
    </section>`;
  }
  function reviewPanel(c){
    const p=c.proposal||{},flow=c.flow;
    if(!flow)return "";
    const issues=p.remediation?.length?p.remediation:p.gaps||[];
    const reviewer=flow.reviewer?teamLabels(team).name(flow.reviewer):"";
    if(!flow.attention)return reviewer?`<small>Story review · P0/P1 only · ${esc(reviewer)}</small>`:"";
    return `<section class="rf-risk"><strong>${esc(flow.step)}</strong>
      <p>${esc(c.message||p.question||"Check the outstanding evidence.")}</p>
      ${reviewer?`<p>Story review · P0/P1 only · ${esc(reviewer)}</p>`:""}
      ${issues.length?`<details><summary>Review findings · ${issues.length}</summary>${rfDisplay(issues)}</details>`:""}
      ${c.stage===7&&p.security?`<p>${esc(p.security)}</p>`:""}
      <small>${reviewLimit(c)?"Automatic security reviews have stopped.":c.needs_founder?"Your decision is needed.":c.watch_ready&&Object.keys(c.watch_ready).length?"Waiting for a related story. Progrello will check again when it is ready.":c.status==="Input required"?"The team still has an unresolved planning gap.":c.status==="Blocked"?"Check the issue before retrying.":"Progress resumes when the prerequisite closes."}</small></section>`;
  }
  function resetScope(){
    scope=selected=null;kind=search="";filter=false;lastStage=-1;
  }
  function choose(id,details=false){
    const c=card(id);
    if(!c)return;
    if(branch(c)&&!details){
      if(scope===id){
        resetScope();
        stage=c.lane;
        paint();
        q("aside").scrollTop=0;
        root.querySelectorAll(".rf-card[data-select]").forEach(b=>{
          if(b.dataset.select===id)b.focus({preventScroll:true});
        });
        return;
      }
      resetScope();scope=c.id;
      const firstChild=data.cards.find(x=>x.parent===scope);
      stage=c.lane;
      if(matchMedia("(max-width:950px)").matches&&firstChild&&!archive&&!c.flow?.attention)stage=firstChild.lane;
      else selected=c.id;
    }else{
      selected=c.id;stage=c.lane;
    }
    lastStage=-1;paint();q("aside").scrollTop=0;
    if(selected)q("[data-close]")?.focus({preventScroll:true});
    else q("[data-details]")?.focus({preventScroll:true});
  }
  const factors={business_value:"Business value",time_criticality:"Time criticality",risk_reduction:"Risk reduction or opportunity",job_size:"Job size"};
  function prioritySummary(rows){
    if(archive)return "";
    const features=rows.filter(c=>c.kind==="Feature"&&c.ordering).sort((a,b)=>a.rank-b.rank);
    return features.map(c=>`<button type="button" class="rf-order" data-why="${esc(c.id)}"><span>#${c.rank}</span>
      <strong>${esc(c.title)}</strong><b>${c.ordering.score}</b>
      <small>${c.ordering.basis} · Why this priority?</small></button>`).join("");
  }
  function priorityDetails(c){
    const p=c.ordering;
    if(!p)return "";
    const f=p.factors;
    return `<details class="rf-priority" ${c.origin?"open":""}><summary>Why this priority? · WSJF ${p.score}</summary>
    <p><strong>${p.basis}</strong> · ${esc(p.reason)}</p>
    ${Object.entries(factors).map(([k,label])=>`<div class="rf-factor"><span>${label}</span><b>${f[k]}</b></div>`).join("")}
    <p>(${f.business_value} + ${f.time_criticality} + ${f.risk_reduction}) ÷ ${f.job_size} = <strong>${p.score}</strong></p>
    ${p.review_strategy?"<p>Strategy changed since the PO assessment. Recheck this score.</p>":""}
    ${p.hours&&p.basis!=="Founder"?`<small>${p.hours} h · 8 h per size point, rounded up on the WSJF scale, capped at 20.</small>`:""}
    ${p.strategy_terms.length?`<small>Shared strategy terms · ${esc(p.strategy_terms.join(", "))}</small>`:""}
    ${p.feature_score?`<p>Pickup score ${p.pickup} · 60% story and 40% feature (WSJF ${p.feature_score}).</p>`:""}
    ${p.effective>p.pickup?`<p>Raised to ${p.effective} to unblock higher priority work.</p>`:""}
    ${p.unlocks?`<p>Unlocks ${p.unlocks} other ${p.unlocks===1?"story":"stories"}.</p>`:""}
    ${p.waiting.length?`<p>${p.cycle?"Dependency loop in this chain":"Waiting for"} · ${esc(p.waiting.join(", "))}</p>`:""}
    ${p.suggestions?.length?`<p>Possible dependencies · PO to verify</p>${p.suggestions.map(s=>`<small>${esc(s.note)} → ${esc(s.title)} · ${s.done?"Done":"Open"}</small>`).join("")}`:""}
    ${p.unlinked.length?`<p>Unlinked dependency notes · ${esc(p.unlinked.join("; "))}. The PO should confirm these at pickup.</p>`:""}
    <button class="back" data-adjust>Adjust priority</button>
    ${p.basis==="Founder"?'<button class="back" data-reset-order>Restore automatic</button>':""}
    ${p.history.length?`<details><summary>Priority history · ${p.history.length}</summary>${[...p.history].reverse().map(h=>`<p>${esc(h.at)} · ${esc(h.by)} · ${esc(h.reason)}</p><small>${Object.keys(factors).map(k=>h.before[k]).join(" / ")} → ${h.after?Object.keys(factors).map(k=>h.after.scores[k]).join(" / "):"Automatic"}</small>`).join("")}</details>`:""}</details>`;
  }
  function adjust(c,reset){
    const p=c.ordering;
    dialog(reset?"Restore automatic scoring":"Adjust priority",`<strong>${esc(c.title)}</strong>
      ${reset?"":Object.entries(factors).map(([k,label])=>`<label>${label}<select name="${k}">${[1,2,3,5,8,13,20].map(n=>`<option ${n===p.factors[k]?"selected":""}>${n}</option>`).join("")}</select></label>`).join("")}
      <label>Reason<textarea name="reason" required rows="2"></textarea></label>
      <small>Changes ranking only. Readiness, dependencies and approval rules still apply.</small>`,
      reset?"Restore automatic":"Save priority",f=>load({action:"priority",id:c.id,revision:p.revision,reset,reason:f.get("reason"),scores:Object.fromEntries(Object.keys(factors).map(k=>[k,Number(f.get(k))]))}));
  }
  async function load(body){
    if(!root.isConnected||busy)return;
    clearTimeout(timer);
    const ticket=++seq;
    busy=!!body;
    try{
      const next=await piRequest("refinement",{team,version:data?.version,...body});
      if(ticket!==seq||!root.isConnected)return;
      if(!data&&next.cards.length)stage=next.cards.some(x=>x.kind==="Epic")?2:Math.min(...next.cards.map(x=>x.lane));
      if(body?.action==="create"){resetScope();archive=false;selected=next.cards.filter(c=>!c.origin).at(-1).id;stage=0}
      if(body?.action==="start_priority"){
        const id=card(body.id)?.source_id;
        resetScope();scope=selected=id;stage=4;
      }
      if(body?.action==="move")stage=next.cards.find(c=>c.id===body.id)?.lane??body.target;
      if(!drag&&(!data||body||JSON.stringify(data)!==JSON.stringify(next))){
        data=next;index=new Map([...data.cards,...data.archive].map(c=>[c.id,c]));
        if(scope&&(!card(scope)||(!archive&&card(scope).archived)))resetScope();
        if(selected&&(!card(selected)||card(selected).archived!==archive))selected=null;
        if(body?.action==="approve"&&branch(card(body.id))){scope=body.id;stage=card(scope).lane;kind=search="";filter=false}
        paint();rfAlerts();
      }
    }finally{
      if(seq===ticket){
        busy=false;
        if(root.isConnected)timer=setTimeout(()=>load().catch(notice),document.hidden?30000:data?.cards.some(c=>!c.origin&&["Queued","Working","Collaborating"].includes(c.status))?2000:5000);
      }
    }
  }
  function run(body){load(body).catch(notice)}
  function act(c,action,extra={}){return {action,id:c.id,revision:c.version,...extra}}
  function move(c,target){
    if(!movable(c)||target!==c.stage+1)return notice(Error("Approve the current result, then move one stage forward."));
    selected=c.id;run(act(c,"move",{target}));
  }
  function dialog(title,content,label,submit){
    return initiativeDialog(title,content+`<button class="pi-button">${label}</button>`,async f=>{
      if(busy)throw Error("Wait for the current update.");
      await submit(f);
    });
  }
  function strategy(){
    const s=data.strategy;
    const value=v=>typeof v==="string"?v:Array.isArray(v)?v.map(x=>typeof x==="string"?x:x.title||x.text||JSON.stringify(x)).join("\n"):v?.text||"";
    dialog("Strategy & objectives",'<p>Shared by all refinement teams. Approved assessments retain their original strategy version.</p>'+
      [["vision","Vision"],["outcomes","Objectives"],["okrs","OKRs"]].map(([k,label])=>`<label>${label}<textarea required rows="4" name="${k}" maxlength="3000">${esc(value(s[k]))}</textarea></label>`).join(""),
      "Save strategy",f=>load({action:"strategy",revision:s.version,...Object.fromEntries(f)}));
  }
  function settings(){
    const roles=["Architecture","Engineering","QA","DevOps","Security"];
    const snapshot=data;
    dialog("Board settings",'<p>Choose the contributors for refinement, estimates and risk reviews. Security uses the team’s designated reviewer, or an independent QA or architecture reviewer when no security specialist is listed.</p>'+
      roles.map(r=>`<label>${r}<select name="${r}"><option value="">Automatic</option>${data.members.map(m=>`<option ${data.roles[r]===m?"selected":""} value="${esc(m)}">${teamLabels(team).member(m)}</option>`).join("")}</select></label>`).join("")+
      '<h3>Additional criteria</h3><p>These checks supplement the required approvals. Delivery rules are verified at readiness.</p>'+
      data.stages.map((name,i)=>`<details><summary>${esc(name)}</summary>${["entry","exit"].map(k=>`<label>${k==="entry"?"Entry":"Exit"}<textarea maxlength="500" name="${i}-${k}">${esc(data.rules[i]?.[k])}</textarea></label>`).join("")}</details>`).join(""),
      "Save settings",f=>load({action:"settings",version:snapshot.version,roles:Object.fromEntries(roles.map(k=>[k,f.get(k)])),rules:snapshot.stages.map((_,i)=>({entry:f.get(i+"-entry"),exit:f.get(i+"-exit")})).reduce((a,v,i)=>({...a,[i]:v}),{})}));
  }
  function panel(c){
    if(!c)return '<div class="rf-welcome"><h2>From idea to delivery</h2><p>Choose a ticket to review its evidence, answer questions or move it forward.</p><button class="pi-button" data-new>+ New idea</button></div>';
    const chain=parents(c);
    const children=(archive?data.archive:data.cards).filter(x=>x.parent===c.id&&x.kind!=="Follow-up").sort((a,b)=>(a.rank??Infinity)-(b.rank??Infinity));
    const link=x=>`<button class="rf-link" data-select="${x.id}">${esc(x.title)}</button>`;
    const ancestry=chain.slice(0,-1).map(x=>`<button class="rf-link" data-select="${esc(x.id)}">${esc(x.kind)} · ${esc(x.title)}</button>`).join(" › ");
    const childList=children.map((x,i)=>`<div class="rf-child">${x.ordering?i+1+". ":""}${link(x)}
      ${x.ordering?`<small>WSJF ${x.ordering.score} · ${x.ordering.waiting.length?"Waiting on dependencies":x.ordering.pick?"Ready for delivery":esc(data.stages[x.lane])}</small>`:""}</div>`).join("");
    if(c.archived&&!c.origin)return `<button class="back" data-close>Close</button>${badge(c)}
      <h2>${esc(c.title)}</h2>${ancestry}${status(c)}${progress(c)}
      <button class="rf-link" data-history>Activity & versions</button>`;
    if(c.origin){
      const page=c.origin==="Kanban"?kbURL(team):c.origin_board?"#/sprints/"+encodeURIComponent(team)+"/"+encodeURIComponent(c.origin_board):c.origin==="Portfolio"?routeHref(c.kind.toLowerCase(),c.source_id):"#/backlog/list";
      return `<button class="back" data-close>Close</button><small>${esc(c.kind)} · ${esc(c.source_id)}</small>
        <h2>${esc(c.title)}</h2>${ancestry}${status(c)}${progress(c)}
        ${c.start_scope&&!archive?`<button class="pi-button" data-start-priority>Start prioritisation</button>
          <small>Refine ${c.scope_count} unassigned ${c.scope_count===1?"story":"stories"} through readiness using your team sessions. No delivery work starts.</small>`:""}
        ${pullButton(c)}${priorityDetails(c)}
        <p class="mut sm">Linked from ${esc(c.origin)} · ${esc(data.stages[c.lane])}</p>

        <div class="rf-result">${rfDisplay(c.details)}</div>

        <p><a href="${page}">Open ${esc(c.origin==="Portfolio"?c.kind.toLowerCase():c.origin_board?c.origin:"original backlog")} ↗</a></p>
        ${children.length?(c.kind==="Feature"?"<h3>Suggested story order</h3>":"<h3>Child tickets</h3>")+childList:""}`;
    }
    const result=c.proposal||c.results[c.stage];
    const needsChoice=c.stage===7&&c.resolution?.decisions.some(d=>d.state==="Open");
    return `<button class="back" data-close>Close</button><small>${esc(c.kind)} · ${esc(data.stages[c.stage])}</small>
      <h2>${esc(c.title)}</h2>${ancestry}${status(c)}${progress(c)}
      ${c.planning_override?`<p><b>Security override · planning only</b><br>${esc(c.planning_override.reason)}</p>
      <details><summary>Retained security findings</summary>${rfDisplay(c.results["7"].remediation)}</details>`:""}
      ${c.stage!==7&&c.can_correct?'<button class="pi-button" data-correct-security>Correct outstanding findings</button>':""}
      ${c.wording?.phase==='verified'?`<details><summary>Security corrections verified</summary><p>${esc(c.seed.acceptance)}</p>${c.wording.draft.groups.map(g=>`<p>${esc(g.title)} · ${g.sources.length} finding(s)</p>`).join('')}</details>`:""}
      ${riskDesk(c)}${reviewPanel(c)}${pullButton(c)}${priorityDetails(c)}
      ${c.flow?.attention?"":`<p role="status">${esc(c.actor&&["Working","Collaborating"].includes(c.status)?teamLabels(team).name(c.actor)+" is reviewing…":c.message)}</p>`}
      ${!c.flow&&(c.status==="Queued"||c.status==="Collaborating")?`<small>${Object.keys(c.responses||{}).length} contributions received</small>`:""}


      ${result?`<details ${c.stage<4?"open":""}><summary>Review evidence</summary><div class="rf-result">${rfDisplay(result)}</div></details>`:""}
      ${c.status==="Awaiting approval"&&c.stage<4?`<p class="mut sm">Planning only. No execution or release permission.</p><button class="pi-button" data-approve>${c.stage===2?"Approve epic":c.stage===3?"Approve features & start refinement":c.stage===5?"Approve & create stories":c.stage===8?"Approve readiness":"Approve result"}</button>`:""}
      ${movable(c)?`<button class="pi-button" data-move>Move to ${esc(data.stages[c.stage+1])} →</button>`:""}
      ${!reviewLimit(c)&&!needsChoice&&c.status==="Blocked"?'<button class="pi-button" data-retry>Retry review</button>':""}
      ${!reviewLimit(c)&&!needsChoice&&["Awaiting approval","Input required"].includes(c.status)||c.stage===8&&movable(c)?`<button class="back" data-change>${c.status==="Input required"?"Provide input":"Request changes"}</button>`:""}
      ${c.kind==="Story"&&c.delivery?`<a href="${c.delivery_source==="Kanban"?kbURL(team):"#/sprints/"+encodeURIComponent(team)+"/"+encodeURIComponent(c.delivery_board)}">Open delivery board ↗</a>`:""}
      ${children.length?(c.kind==="Feature"?"<h3>Suggested story order</h3>":"<h3>Child tickets</h3>")+childList:""}
      <details><summary>Scope & traceability</summary>${rfDisplay({idea:chain[0].idea_title||chain[0].title,brief:chain[0].seed.brief,strategy:chain[0].baseline,approved:chain.map(x=>({ticket:x.title,scope:x.seed,results:x.results}))})}</details>
      ${Object.keys(c.responses||{}).length?`<details><summary>Team contributions</summary>${rfDisplay(c.responses)}</details>`:""}
      <button class="rf-link" data-history>Activity & versions · v${c.version}</button>`;
  }
  let lastStage=-1;
  function jump(i){
    stage=lastStage=Number(i);const el=q('[data-lane="'+stage+'"]');
    if(el)q(".rf-board").scrollLeft=el.offsetLeft;
    root.querySelectorAll("[data-jump]").forEach(x=>x.classList.toggle("current",+x.dataset.jump===stage));
  }
  function paint(){
    const path=parents(card(scope));
    const all=archive?data.archive:data.cards;
    const inScope=c=>!scope||(c.kind!=="Follow-up"&&(path.includes(c)||parents(c).includes(card(scope))));
    const shown=all.filter(c=>inScope(c)&&(!filter||attention(c))&&(!kind||c.kind===kind)&&
      [c.title,c.source_id||c.id,c.status,card(c.parent)?.title,c.origin].join(" ").toLowerCase().includes(search.toLowerCase().trim()));
    const offsets=Array.from(root.querySelectorAll("[data-lane]"),el=>el.scrollTop);
    const old=q(".rf-board")?.scrollLeft||0,top=q("aside")?.scrollTop||0;
    const queued=all.filter(x=>x.status==="Waiting for feature priority"||(x.status==="Queued"&&["Story","Enabler"].includes(x.kind))).length;
    const active=all.find(x=>["Working","Collaborating"].includes(x.status)&&!x.origin);
    const counts=data.stages.map((_,i)=>shown.filter(x=>x.lane===i).length);
    const style=i=>"--accent:"+rfColors[i];
    const crumbs=`<div class="rf-crumbs" aria-label="Backlog path"><button data-root>All backlog</button>
      ${path.map(x=>`<span>›</span><button data-crumb="${esc(x.id)}" ${x.id===scope?'aria-current="true" title="Show all tickets"':""}>${esc(x.kind)} · ${esc(x.title)}</button>`).join("")}
      ${scope?`<button class="back" data-details>Details</button><button class="back" data-clear>Clear filter ×</button>`:""}</div>`;
    root.innerHTML=`<div class="rf-bar"><button class="back" data-filter aria-pressed="${filter}">${filter?"Show all":all.filter(attention).length+" need review"}</button>
      <button class="back" data-archive aria-pressed="${archive}">${archive?"Back to active":"Archive · "+data.archive.length}</button>
      <button class="back" data-pause-queue>${data.paused?"Resume refinement":"Pause refinement"}</button>
      <button class="back" data-strategy>Strategy & OKRs</button><button class="back" data-settings>Board settings</button>
      <button class="pi-button" data-new>+ New idea</button></div>
      <p class="mut" role="status">${data.paused?"Refinement paused":active?"Reviewing "+esc(active.title)+" · "+esc(data.stages[active.stage]):"Automatic refinement on"} · ${queued} stories queued · ${all.filter(c=>c.can_pull).length} ready</p>
      <div class="rf-filters"><input type="search" aria-label="Find tickets" placeholder="Find a ticket, ID or status" value="${esc(search)}">
      <select aria-label="Ticket type"><option value="">All types</option>${[...new Set(all.map(c=>c.kind))].map(k=>`<option ${kind===k?"selected":""}>${esc(k)}</option>`).join("")}</select>
      <small>${shown.length} of ${all.length} tickets · ${all.filter(c=>c.origin).length} linked</small></div>
      ${crumbs}
      ${archive?'<p class="mut sm">Completed work · Reopening a story on its delivery board brings the hierarchy back automatically.</p>':""}
      <div role="alert"></div><div class="rf-nav">${rfShort.map((x,i)=>`<button data-jump="${i}" style="${style(i)}"><small>${String(i+1).padStart(2,"0")} · ${counts[i]}</small>${x}</button>`).join("")}</div>
      <div class="rf-layout"><div class="rf-board">${data.stages.map((name,i)=>`<section data-lane="${i}" style="${style(i)}">
      <h3>${esc(name)} <small>${counts[i]}</small></h3>
      ${i===4?prioritySummary(shown):""}
      ${shown.filter(x=>x.lane===i).sort((a,b)=>(a.rank||999)-(b.rank||999)).map(c=>`<div class="rf-entry"><button class="rf-card" data-tone="${colour(c)}" draggable="${movable(c)}" data-select="${c.id}" aria-pressed="${(branch(c)?scope:selected)===c.id}">
      <span class="rf-label">${badge(c)}<small>${esc(c.source_id||c.id.slice(-5))}${c.kind==="Feature"&&c.rank?" · #"+c.rank:""}</small></span><strong>${esc(c.title)}</strong>${status(c)}${progress(c)}

      ${c.ordering?`<span class="rf-score"><b>WSJF ${c.ordering.score}</b> · ${c.ordering.basis}</span>
      <small>${c.ordering.pick===1?"Pick up first":c.ordering.pick?"Pickup #"+c.ordering.pick:c.ordering.cycle?"Dependency loop":c.ordering.waiting.length?"Waiting for "+c.ordering.waiting.length:c.ordering.unlocks?"Unlocks "+c.ordering.unlocks:c.ordering.possible_wait?"Check prerequisites":""}</small>`:""}
      ${card(c.parent)?`<small>${esc(card(c.parent).kind)} · ${esc(card(c.parent).title)}</small>`:c.kind==="Feature"?"<small>No linked epic</small>":""}</button>${pullButton(c)}</div>`).join("")}
      ${!i&&!scope&&!archive?'<button class="rf-add" data-new>＋ Capture an idea</button>':""}</section>`).join("")}</div>
      <aside class="rf-panel ${selected?"is-open":""}">${panel(card(selected))}</aside></div>`;
    root.querySelectorAll("[data-lane]").forEach((el,i)=>el.scrollTop=offsets[i]||0);
    function narrow(){
      selected=null;lastStage=-1;paint();
      const first=[...root.querySelectorAll("[data-lane]")].find(el=>el.querySelector(".rf-card"));
      jump(first?.dataset.lane||0);
    }
    q(".rf-filters select").onchange=e=>{kind=e.target.value;narrow()};
    q(".rf-filters input").oninput=e=>{
      search=e.target.value;const pos=e.target.selectionStart;narrow();
      const input=q(".rf-filters input");input.focus({preventScroll:true});input.setSelectionRange(pos,pos);
    };
    q("aside").scrollTop=top;const same=stage===lastStage;jump(stage);if(same)q(".rf-board").scrollLeft=old;
    root.querySelectorAll("[data-select]").forEach(b=>b.onclick=()=>choose(b.dataset.select));
    root.querySelectorAll("[data-crumb]").forEach(b=>b.onclick=()=>choose(b.dataset.crumb));
    function home(){resetScope();stage=(archive?data.archive:data.cards).some(c=>c.kind==="Epic")?2:0;paint()}
    q("[data-root]").onclick=()=>{archive=false;home()};
    q("[data-archive]").onclick=()=>{archive=!archive;home()};
    if(scope){
      q("[data-details]").onclick=()=>choose(scope,true);
      q("[data-clear]").onclick=home;
    }
    root.querySelectorAll("[data-jump]").forEach(b=>b.onclick=()=>jump(b.dataset.jump));
    root.querySelectorAll("[data-new]").forEach(b=>b.onclick=()=>dialog("Capture an idea",'<label>Idea<input name="title" required maxlength="150"></label><label>What should change, and for whom?<textarea name="brief" rows="5" required maxlength="3000"></textarea></label><small>The paired PO will check for duplicates. This uses your agent allowance.</small>',"Add to inbox",f=>load({action:"create",...Object.fromEntries(f)})));
    q("[data-filter]").onclick=()=>{filter=!filter;kind=search="";narrow()};
    q("[data-pause-queue]").onclick=()=>load({action:"pause_queue",paused:!data.paused}).catch(notice);
    q("[data-settings]").onclick=settings;q("[data-strategy]").onclick=strategy;
    const c=card(selected);
    function bind(key,fn){const b=q("[data-"+key+"]");if(b)b.onclick=fn}
    root.querySelectorAll("[data-why]").forEach(btn=>btn.onclick=()=>{choose(btn.dataset.why,true);const el=q(".rf-panel .rf-priority");if(el)el.open=true});
    bind("start-priority",()=>run({action:"start_priority",id:c.id,scope:c.start_scope}));
    bind("adjust",()=>adjust(c,false));
    bind("reset-order",()=>adjust(c,true));
    bind("close",()=>{selected=null;paint()});
    bind("override-security",()=>dialog("Move to Definition of Ready?",
      `<p><b>${esc(c.title)}</b></p><p>The review findings stay on this ticket. This skips the security gate for planning only. Other readiness checks still apply. No risk acceptance, execution or release is authorised.</p>
      <details open><summary>Outstanding findings</summary>${rfDisplay(c.proposal?.remediation||[])}</details>
      <label>Reason for override<textarea name="note" required maxlength="2000" rows="3"></textarea></label>`,
      "Confirm planning override",f=>load(act(c,"override_security",{note:f.get("note"),confirm:true}))));
    bind("correct-security",()=>run(act(c,"correct_security")));
    bind("resolve-risk",()=>run(act(c,"resolve_security")));
    bind("discuss-risk",()=>dialog("Discuss with the Product Owner",
      '<label>Your question<textarea name="note" rows="4" required></textarea></label><small>Discussion only. This won’t approve anything.</small>',
      "Send",f=>load(act(c,"discuss_security",{note:f.get("note")}))));
    bind("review-risk",()=>{
      const list=q("[data-choices]");
      if(list){list.open=true;list.scrollIntoView({block:"nearest"});return}
      run(act(c,"review_security"));
    });
    root.querySelectorAll("[data-risk-id]").forEach(btn=>btn.onclick=()=>{
      const d=c.resolution.decisions.find(x=>x.id===btn.dataset.riskId);
      if(d&&confirm((btn.dataset.answer==="Approved"?"Approve":"Decline")+" this recommendation for planning only?\n\n"+d.question+"\n"+d.recommendation+"\n\nNo risk acceptance or execution authority."))
        run(act(c,"decide_security",{decision:d.id,outcome:btn.dataset.answer}));
    });
    bind("approve",()=>{if(confirm("Approve this planning result only? No implementation, spending or release is authorised."))run(act(c,"approve",{confirm:true}))});
    bind("change",()=>dialog("Review with the team",`<p>${esc(c.message)}</p><label>Answer or requested changes<textarea name="note" required maxlength="2000" rows="5"></textarea></label>`,"Send for review",f=>load(act(c,"revise",{note:f.get("note")}))));
    bind("retry",()=>{if(confirm("Have you checked the previous delivery? This starts a new review."))run(act(c,"retry"))});
    bind("move",()=>move(c,c.stage+1));
    root.querySelectorAll("[data-transfer]").forEach(btn=>btn.onclick=()=>{
      const row=card(btn.dataset.transfer);
      if(row?.can_pull&&row.lane===9)kbMove({dataset:{kbSource:row.source_id||row.id,kbKind:"story",kbTeam:team}});
    });
    root.querySelectorAll("[data-assign]").forEach(btn=>btn.onclick=async()=>{
      const id=btn.dataset.assign;
      btn.disabled=true;
      try{
        const {options,title}=await piRequest("refinement",{team,action:"sprint_options",id});
        if(!root.isConnected)return;
        const d=initiativeDialog("Assign to sprint",`<strong>${esc(title)}</strong>
          ${options.length?`<label>Sprint<select name="sprint" required><option value="">Choose a sprint…</option>
            ${options.map(w=>`<option value="${esc(w.id)}">${esc(w.name)} · ${esc(w.id)} – ${esc(w.end)}${w.count?" · "+w.count+" selected":""}</option>`).join("")}
          </select></label><p class="mut">Save to the sprint draft. Planning starts when you kick it off in Sprints.</p>
          <button class="pi-button">Assign to sprint</button>`:"<p>No open sprint dates. Check the team calendar and existing plans.</p>"}`,
          async form=>{
            const w=options.find(x=>x.id===form.get("sprint"));
            if(!w)throw Error("Select a sprint first.");
            const saved=await piRequest("refinement",{team,action:"assign_sprint",id,sprint:w.id,digest:w.digest});
            await load();
            const done=initiativeDialog("Sprint draft updated",`<p>${esc(title)} assigned to ${esc(saved.name)}.</p>
              <a href="#/sprints/${encodeURIComponent(team)}/${encodeURIComponent(saved.id)}">Open sprint →</a>
              <button type="button" class="pi-button">Back to backlog</button>`);
            done.querySelector("a").onclick=done.querySelector(".pi-button").onclick=()=>done.close();
          });
      }catch(e){notice(e)}finally{btn.disabled=false}
    });
    bind("history",async()=>{try{
      const {history}=await piRequest("refinement",{team,id:c.id,action:"history"});
      initiativeDialog("Activity & versions",[...history].reverse().map(x=>`<details><summary>v${x.version} · ${esc(x.action)} · ${esc(new Date(x.at).toLocaleString())}</summary>${rfDisplay(x)}</details>`).join(""),()=>{});
    }catch(e){notice(e)}});
    root.ondragstart=e=>{drag=e.target.closest(".rf-card")?.dataset.select;if(drag)e.dataTransfer.setData("text/plain",drag)};
    root.ondragend=()=>{drag=null;root.querySelectorAll(".rf-over").forEach(x=>x.classList.remove("rf-over"))};
    root.querySelectorAll("[data-lane],[data-jump]").forEach(el=>{
      el.ondragover=e=>{if(drag){e.preventDefault();el.classList.add("rf-over")}};
      el.ondragleave=()=>el.classList.remove("rf-over");
      el.ondrop=e=>{if(drag){e.preventDefault();const c=card(drag);drag=null;el.classList.remove("rf-over");move(c,Number(el.dataset.lane??el.dataset.jump))}};
    });
  }
  load().catch(notice);
}
