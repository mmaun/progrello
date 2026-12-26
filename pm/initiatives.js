// Each dialog owns its inputs. Background refreshes never replace the composer.
function initiativeDialog(title,content,submit){
  const dialog=document.createElement("dialog");
  dialog.className="td-dialog in-dialog";
  dialog.setAttribute("aria-label",title);
  dialog.innerHTML=`<div class="td-head"><h2>${esc(title)}</h2><button class="back" type="button">Close</button></div>
    <form class="td-body">${content}<div role="alert"></div></form>`;
  document.body.append(dialog);
  dialog.querySelector("button").onclick=()=>dialog.close();
  dialog.onclose=()=>dialog.remove();
  dialog.onsubmit=async event=>{
    event.preventDefault();
    const button=event.submitter;
    if(button)button.disabled=true;
    try{await submit(new FormData(event.target));dialog.close()}
    catch(e){dialog.querySelector("[role=alert]").textContent=e.message}
    finally{if(button)button.disabled=false}
  };
  dialog.showModal();
  return dialog;
}

function initiativeEditor(item){
  initiativeDialog(item?"Edit initiative":"New initiative",`
    <label>Team<select required name="team" ${item?"disabled":""}><option value="">Choose a team</option>
      ${P.teams.map(t=>`<option value="${esc(t.id)}" ${t.id===item?.team?"selected":""}>${esc(t.name)}</option>`).join("")}</select></label>
    <label>Initiative<input required name="title" maxlength="150" value="${esc(item?.title||"")}" placeholder="A short name for the work"></label>
    <label>What should change, and for whom?<textarea required rows="5" maxlength="3000" name="brief" placeholder="Describe the outcome, priorities and constraints">${esc(item?.brief||"")}</textarea></label>
    <div class="td-actions"><span class="mut">Private draft · no PO contact</span><button class="pi-button">Save draft</button></div>`,
    async form=>{
      await piRequest("initiatives",{action:"save",team:item?.team||form.get("team"),id:item?.id,version:item?.version,
        title:form.get("title"),brief:form.get("brief")});
      if(location.hash==="#/backlog/list")await loadInitiatives();
      else location.hash="#/backlog/list";
    });
}

function chooseRefinement(item,send,resolve=false){
  const team=P.teams.find(t=>t.id===item.team);
  const choices=item.epics.flatMap(e=>e.features.map(f=>({
    id:f.id,title:f.title,epic:e.title,pending:f.stories.filter(s=>!s.ready&&(!resolve||s.review))
  }))).filter(f=>f.pending.length);
  const dialog=initiativeDialog(resolve?"Resolve blockers":"Refine with team",`
    <div class="in-select"><b>Choose features</b><output>0 selected</output>
    <button class="pi-button" type="submit" disabled>${resolve?"Resolve selected":"Refine selected"}</button></div>
    ${resolve?'<label>Optional context for the team<textarea rows="2" maxlength="3000" name="context"></textarea></label>':""}
    ${choices.map(f=>`<label class="in-choice"><input type="checkbox" name="feature" value="${esc(f.id)}">
      <span>${esc(f.title)}<small>${item.epics.length>1?esc(f.epic)+" · ":""}${f.pending.length} stor${f.pending.length===1?"y":"ies"}</small></span></label>`).join("")}`,
    form=>send(form.get("context"),form.getAll("feature")));
  const submit=dialog.querySelector("[type=submit]");
  dialog.onchange=()=>{
    const ids=new FormData(dialog.querySelector("form")).getAll("feature");
    const stories=choices.filter(f=>ids.includes(f.id)).flatMap(f=>f.pending);
    const owners=[...new Set(stories.map(s=>s.owner))].map(teamLabels(team).name);
    dialog.querySelector("output").textContent=stories.length?
      `${stories.length} stor${stories.length===1?"y":"ies"} · ${owners.join(", ")} + PO`:"0 selected";
    submit.disabled=!ids.length;
  };
}

function initiativeCard(item,allocated){
  const {member,display}=teamLabels(item.team);
  const {id,title,stage,epics,summary,busy,error,messages}=item;
  const team=P.teams.find(t=>t.id===item.team);
  const features=epics.flatMap(e=>e.features),stories=features.flatMap(f=>f.stories);
  const ready=stories.filter(s=>s.ready).length;
  const available=stories.filter(s=>s.ready&&!allocated.includes(s.id)).length;
  const latest=features.filter(f=>item.refinement?.features?.includes(f.title)).flatMap(f=>f.stories);
  const refined=stories.some(s=>s.review);
  const effort=s=>s.review?s.estimate:s.hours;
  const hours=stories.every(effort)?stories.reduce((n,s)=>n+effort(s),0)+" h":"Unknown";
  const step={"Draft":0,"Review":1,"Approved":2,"Needs refinement":2,"Ready for sprint":3}[stage];
  const act=(a,label,primary=false)=>`<button class="pi-button ${primary?"":"pi-secondary"}" data-initiative="${a}">${label}</button>`;
  const blocked=stories.filter(s=>s.review&&s.ready===false);
  const decisions=[...new Set(blocked.map(s=>s.decision).filter(Boolean))];
  const waiting={resolve:esc(item.progress||"Contacting the PO…"),generate:"PO drafting backlog…",revise:"PO revising scope…",discuss:"Waiting for the PO…",refine:"Checking estimates with engineering and the PO…"};
  const actions=busy?`<span role="status">${waiting[busy]}</span>`:!team?"Team unavailable":
    stage==="Draft"?act("generate","Generate backlog",true)+act("edit","Edit draft"):
    stage==="Rejected"?"":stage==="Ready for sprint"?`<a class="pi-button" href="#/sprints/${encodeURIComponent(item.team)}">Sprints · ${available} available →</a>`:
    (stage==="Review"?act("approve","Approve backlog",true):((blocked.length?act("resolve","Resolve blockers",true):"")+act("refine","Refine with team",!blocked.length)))+
      (stories.some(s=>allocated.includes(s.id))?"":act("revise","Request changes"))+act("discuss","Discuss")+(stage==="Review"?act("reject","Reject"):"");
  return `<article class="in-card" data-item="${esc(id)}">
    <div class="td-actions"><div><small class="mut">${esc(team?.name||"Archived team")}</small><h3>${esc(title)}</h3></div>
      <strong>${esc(stage)}</strong></div>
    ${step===undefined?"":`<div class="in-track">${["Brief","Review","Refinement","Ready"].map((label,i)=>`<span class="${i<=step?"on":""}">${label}</span>`).join("")}</div>`}
    ${item.refinement?`<p><b>${esc(item.refinement.features.join(", "))}</b> · ${latest.filter(s=>s.ready).length}/${latest.length} ready · ${display(item.refinement.summary)}</p>
    <details><summary>Initiative summary</summary><p>${display(summary)}</p></details>`:summary?`<p>${display(summary)}</p>`:""}
    ${stories.length?`<div class="in-stats"><span>${epics.length} epic${epics.length===1?"":"s"}</span><span>${features.length} feature${features.length===1?"":"s"}</span><span>${stories.length} stor${stories.length===1?"y":"ies"}</span><span>${hours} · ${stories.every(s=>s.review)?"Engineering":refined?"Mixed estimates":"PO estimate"}</span>${refined?`<span>${ready}/${stories.length} ready overall</span><span>${stories.filter(s=>!s.review).length} unrefined</span>`:""}</div>`:""}
    ${Object.keys(item.refinement?.peer_answers||{}).length?`<details><summary>Team confirmations</summary>
      ${Object.entries(item.refinement.peer_answers).map(([name,reply])=>`<details><summary>${member(name)}</summary>
      <p>${display(reply.question)}</p><p>${display(reply.answer)}</p></details>`).join("")}</details>`:""}
    ${decisions.map(q=>`<p><b>Your decision</b> · ${display(q)}</p>`).join("")}
    ${blocked.length?`<details><summary>Blockers · ${blocked.length}</summary>${blocked.map(s=>`<p><b>${esc(s.title)}</b> · ${member(s.owner)}<br>${display(s.review)}<br>Next · ${display(s.next_action||s.engineering)}</p>`).join("")}</details>`:""}
    ${epics.map(e=>`<details><summary>${esc(e.title)} · ${e.features.length} feature${e.features.length===1?"":"s"}</summary>
      <p>${esc(e.outcome)} · ${esc(e.success)}</p>
      ${e.features.map(f=>`<details><summary>${esc(f.title)} · ${f.stories.length} stor${f.stories.length===1?"y":"ies"}</summary>
        <p>${esc(f.benefit)} · ${esc(f.acceptance)}</p>
        ${f.stories.map(s=>`<details><summary>${esc(s.title)}  <small>${esc(s.priority)} · ${effort(s)?effort(s)+" h":"Unestimated"} ${allocated.includes(s.id)?"· Selected":s.ready?"· Ready":s.review?"· Blocked":refined?"· Unrefined":""}</small></summary>
          <p>${display(s.story)}</p><p>${display(s.acceptance)}</p>
          ${s.po_decisions?.length?`<details><summary>PO backlog decisions · ${s.po_decisions.length}</summary>${s.po_decisions.map(r=>`<p>${esc(r.number)} · ${display(r.wording)}</p>`).join("")}</details>`:""}
          <p>Dependencies · ${display(s.dependencies)}<br>Enablers · ${display(s.enablers)}</p>
          ${s.proposal?`<p>PO proposal · ${display(s.proposal)}</p>`:""}<p>${member(s.owner)} ${s.engineering?"· "+display(s.engineering):""}</p>${s.review?`<p>PO · ${display(s.review)}</p>`:""}</details>`).join("")}</details>`).join("")}</details>`).join("")}
    ${messages.at(-1)?.by==="PO"?`<p><b>PO</b> · ${display(messages.at(-1).text)}</p>`:""}
    <details><summary>Brief${messages.length?" & discussion":""}</summary><p>${esc(item.brief)}</p>
      ${messages.map(m=>`<p><b>${member(m.by)}</b> · ${display(m.text)}</p>`).join("")}</details>
    <div class="row">${actions}${stage==="Needs refinement"&&available?`<a href="#/sprints/${encodeURIComponent(item.team)}">Plan ${available} ready →</a>`:""}</div><div role="alert">${esc(error||"")}</div></article>`;
}

async function loadInitiatives(){
  const root=document.getElementById("initiatives");
  if(!root)return;
  const request=Symbol();
  root.request=request;
  try{
    const {items,allocated,followups=[],kanban={}}=await piRequest("initiatives");
    if(!root.isConnected||request!==root.request)return;
    const open=new Set([...root.querySelectorAll("details[open]")].map(d=>d.querySelector("summary").innerText));
    root.innerHTML=items.length?items.map(i=>initiativeCard(i,allocated)).join(""):
      '<div class="in-card"><b>Team initiatives</b><div class="in-track"><span class="on">Brief</span><span>PO backlog</span><span>Refinement</span><span>Sprint</span></div></div>';
    document.querySelectorAll('[data-kb-kind="story"]').forEach(row=>{
      const ticket=kanban[row.dataset.kbSource],button=row.querySelector(".kb-move");
      if(!ticket?.team||!button)return;
      row.dataset.kbOpen=ticket.team;
      button.textContent="Kanban · "+ticket.status+" ↗";
      button.title="Open Kanban";
      button.setAttribute("aria-label",button.title);
    });
    const target=location.hash.split("/");
    const notes=items.flatMap(item=>item.epics.flatMap(e=>e.features.flatMap(f=>f.stories.flatMap(s=>
      (s.po_decisions||[]).map(r=>({...r,title:s.title,team:item.team}))))));
    if(target[2]==="decisions"){
      const records=notes.filter(n=>n.receipt===target[3]).sort((a,b)=>a.number-b.number);
      if(records.length)root.insertAdjacentHTML("afterbegin",`<section class="in-card"><h3>PO backlog decisions · ${records.length}</h3>
        ${records.map(n=>`<p><b>${esc(n.number)} · ${esc(n.title)}</b><br>${teamLabels(n.team).display(n.wording)}</p>`).join("")}
        <a href="#/sprints/${encodeURIComponent(records[0].team)}/${encodeURIComponent(records[0].board)}">Return to sprint</a></section>`);
    }
    const linked=target[2]==="followups";
    const selected=linked&&target[3]?followups.filter(f=>encodeURIComponent(f.board)===target[3]&&Object.keys(f.parents||{[f.story]:f.parent}).some(id=>encodeURIComponent(id)===target[4])):followups;
    if(selected.length){
      root.insertAdjacentHTML("afterbegin",`<details id="sprint-followups" class="in-card" ${linked?"open":""}>
        <summary>Backlog follow-ups · ${selected.filter(f=>f.status!=="Resolved").length} open</summary>
        ${selected.map((f,i)=>`<div class="panel"><strong>${esc(f.priority?f.priority+" · ":"")}${esc(f.title)}</strong>
        <p><a href="#/${f.kanban?"kanban/"+encodeURIComponent(f.team):"sprints/"+encodeURIComponent(f.team)+"/"+encodeURIComponent(f.board)}">${esc(P.teams.find(t=>t.id===f.team)?.name||f.team)} · ${esc(f.sprint)} · ${esc(Object.values(f.parents||[f.parent]).join(" · "))}</a></p>
        ${f.acceptance?`<details><summary>Acceptance criteria</summary><p>${esc(f.description)}</p><p>${esc(f.acceptance)}</p></details>`:""}

        <small>${teamLabels(f.team).member(f.owner)}</small>
        <button class="pi-button pi-secondary" data-track="${i}">${esc(f.status)} · Update</button>
        ${(f.history||[]).map(h=>`<p class="sm">${esc(h.at.slice(0,10))} · ${esc(h.status)} · ${esc(h.note)}</p>`).join("")}</div>`).join("")}</details>`);
      root.querySelectorAll("[data-track]").forEach(button=>button.onclick=()=>{
        const f=selected[Number(button.dataset.track)];
        initiativeDialog("Track follow-up",`<p>${esc(f.title)}</p><select name="status" aria-label="Status">${["Open","In review","Resolved"].map(s=>`<option ${s===f.status?"selected":""}>${s}</option>`).join("")}</select>
          <label>Evidence or reason<textarea name="note" maxlength="500" required></textarea></label><button class="pi-button">Save status</button>`,async form=>{
          await piRequest("initiatives",{action:"followup_status",team:f.team,board:f.board,story:f.story,id:f.id,previous:f.status,status:form.get("status"),evidence:form.get("note")});
          await loadInitiatives();
        });
      });
    }
    root.querySelectorAll("details").forEach(d=>d.open=(linked&&d.id==="sprint-followups")||open.has(d.querySelector("summary").innerText));
    root.onclick=async event=>{
      const button=event.target.closest("[data-initiative]");
      if(!button)return;
      const card=button.closest("[data-item]"),item=items.find(i=>i.id===card.dataset.item);
      const action=button.dataset.initiative;
      if(action==="edit")return initiativeEditor(item);
      const send=async (message,features)=>{
        await piRequest("initiatives",{action,id:item.id,version:item.version,team:item.team,message,features});
        await loadInitiatives();
      };
      if(action==="refine"||action==="resolve")return chooseRefinement(item,send,action==="resolve");
      if(["discuss","revise"].includes(action))return initiativeDialog(button.textContent,`
        <label>${action==="discuss"?"What would you like to ask?":"What should the PO change?"}<textarea required name="message" rows="4" maxlength="1000"></textarea></label>
        <button class="pi-button">Send to PO</button>`,form=>send(form.get("message")));
      if(action==="reject"&&!confirm("Reject this backlog proposal?"))return;
      button.disabled=true;
      try{await send()}catch(e){card.querySelector("[role=alert]").textContent=e.message}
      finally{button.disabled=false}
    };
    if(items.some(i=>i.busy))setTimeout(()=>{if(root.isConnected&&root.request===request)loadInitiatives()},3500);
  }catch(e){root.textContent=e.message}
}

async function sprintDates(team,briefs){
  const periods=await piRequest("sprints",{team:team.id,action:"planning_windows"});
  const windows=periods.windows.filter(w=>w.kind==="Past"||!briefs.some(b=>!b.board&&b.planning?.state!=="ended"&&(b.sprint||b.draft?.window)?.end===w.end));
  if(!windows.length)throw Error("No configured sprints.");
  const label=d=>new Date(d+"T12:00:00").toLocaleDateString("en-GB",{day:"numeric",month:"short",year:"numeric"});
  return `<label>Sprint<select required name="sprint">${windows.map(w=>`<option value="${esc(w.id)}" data-kind="${esc(w.kind)}" data-hours="${esc(w.ceiling??"")}" data-work="${esc(w.work_start?label(w.work_start):"")}">${esc(w.name)} · ${label(w.id).slice(0,-5)} – ${label(w.end)}</option>`).join("")}</select></label>
    <p class="mut" data-period></p>`;
}

async function chooseReady(team,briefs=[]){
  const {member}=teamLabels(team);
  let data;
  try{data=await piRequest("initiatives",{planning_team:team.id})}catch(e){$("#spError").textContent=e.message;return}
  const groups=data.items.filter(i=>i.team===team.id&&i.busy!=="revise"&&["Ready for sprint","Needs refinement"].includes(i.stage)).map(i=>({
    title:i.title,stories:i.epics.flatMap(e=>e.features.flatMap(f=>f.stories.filter(s=>s.ready&&!data.allocated.includes(s.id)&&!data.ranks?.[s.id]?.waiting.length))).sort((a,b)=>(data.ranks?.[a.id]?.rank??Infinity)-(data.ranks?.[b.id]?.rank??Infinity))
  })).filter(g=>g.stories.length);
  if(!groups.length){
    const d=initiativeDialog(team.name,`<p>No refined stories available.</p><a href="#/backlog">Open Backlog →</a>`);
    d.querySelector("a").onclick=()=>d.close();
    return;
  }
  let dates;
  try{dates=await sprintDates(team,briefs)}catch(e){$("#spError").textContent=e.message;return}
  const dialog=initiativeDialog("Plan · "+team.name,`${dates}${groups.map(g=>`<h3>${esc(g.title)}</h3>${g.stories.map(s=>`
    <label class="in-choice"><input type="checkbox" name="story" value="${esc(s.id)}" data-hours="${s.estimate}">
      <span>${esc(s.title)}<small>${data.ranks?.[s.id]?"WSJF "+data.ranks[s.id].score+" · ":""}${member(s.owner)} · ${esc(s.priority)}</small></span>${s.estimate} h</label>`).join("")}`).join("")}
    <div class="td-actions"><output>0 selected</output><button disabled class="pi-button">Kick off sprint planning</button></div>`,
    async form=>{
      const result=await piRequest("sprints",{team:team.id,action:period().dataset.kind==="Past"?"retrospective":"plan_ready",stories:form.getAll("story"),sprint:form.get("sprint")});
      if(period().dataset.kind!=="Past"&&result.briefs?.[0]){
        location.hash="#/sprints/"+encodeURIComponent(team.id)+"/"+encodeURIComponent(result.briefs[0].id);
      }else render();
    });
  const period=()=>dialog.querySelector("select[name=sprint]").selectedOptions[0];
  const refreshPeriod=()=>{
    const {kind,work,hours}=period().dataset;
    dialog.querySelector("[data-period]").textContent=kind==="Past"?"Retrospective only · zero remaining capacity. Save a local scenario without reserving work or contacting the team.":kind==="Current"?"Current · capacity from "+work+" · remaining time only":"Upcoming · full window, subject to team availability";
    if(hours&&kind!=="Past")dialog.querySelector("[data-period]").textContent+=" · Up to "+Math.floor(Number(hours))+" h per session before commitments";
    dialog.querySelector("form button.pi-button:not([type=button])").textContent=kind==="Past"?"Save retrospective":"Kick off sprint planning";
  };
  refreshPeriod();
  dialog.onchange=()=>{
    refreshPeriod();
    const checked=[...dialog.querySelectorAll("input:checked")];
    dialog.querySelector("output").textContent=checked.length+" selected · "+checked.reduce((n,s)=>n+Number(s.dataset.hours),0)+" h";
    dialog.querySelector("form button.pi-button:not([type=button])").disabled=!checked.length;
  };
}
