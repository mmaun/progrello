// Keep drafts in this dialog. Only an explicit approval creates a team.
document.addEventListener("click",event=>{
  const trigger=event.target.closest("[data-new-team],[data-team-sessions]");
  if(trigger) designTeam(trigger.dataset.teamSessions);
});
function designTeam(key){
  const dialog=document.createElement("dialog");
  dialog.className="td-dialog";
  dialog.setAttribute("aria-labelledby","td-title");
  document.body.append(dialog);
  const existing=P.teams.find(t=>t.id===key);
  let proposal=existing?{name:existing.name,roles:existing.named.map(p=>p.role)}:null;
  let mission=existing?.mission||"", host=null, setup, busy=false, timer, attempts=0;
  const call=(action,body={})=>piRequest("team-design",{action,...body});
  const find=q=>dialog.querySelector(q);
  const button=(action,title,main=false)=>`<button type="button" class="pi-button ${main?"":"pi-secondary"}" data-do="${action}">${title}</button>`;
  const field=(name,value,label,length)=>`<input aria-label="${label}" data-field="${name}" maxlength="${length}" value="${esc(value)}">`;
  const show=(title,content)=>{
    dialog.innerHTML=`<div class="td-head"><h2 id="td-title">${esc(title)}</h2>${button("close","Close")}</div>
      <div class="td-body">${content}<div role="status" class="td-status"></div></div>`;
  };
  const status=message=>{if(find(".td-status"))find(".td-status").textContent=message};
  const chart=()=>`<div class="td-chart"><strong>${strategyIcon("compass")}Product Owner</strong>
     <div>${proposal.roles.slice(1).map((r,i)=>`<span>${strategyIcon(/test|qa|quality/i.test(r)?"shield":"users")}${esc(r)}</span>`).join("")}</div></div>`;
  const conversation=[];
  function draft(){
    show("New team",`<div class="td-question">${strategyIcon("spark")}<strong>What should this team deliver?</strong></div>
      ${mission?`<div class="td-user">${esc(mission)}</div>`:""}
      ${proposal?`<div class="td-meta">${esc(proposal.source)} · ${proposal.roles.length} sessions</div>
      <h3>${esc(proposal.name)}</h3>${chart()}`:
      `<p class="mut">Describe the outcome, skills or constraints. I’ll suggest a team you can adjust.</p>
      ${button("example","Try a connector team ↗")}`}
      ${conversation.length?`<div class="td-thread" role="log" aria-label="Team design conversation" tabindex="0">
        ${conversation.map(turn=>`<div class="td-user">${esc(turn.question)}</div>
          <div class="td-answer"><b>Progrello</b><p>${esc(turn.answer)}</p></div>`).join("")}</div>`:""}
      <div class="td-compose"><textarea aria-label="Team brief" rows="3" maxlength="1800" placeholder="${proposal?"Ask a question or request a change…":"We need a team to…"}"></textarea>
      ${button("suggest",proposal?"Send ↑":"Suggest team ↑",true)}</div>
      ${proposal?`<div class="td-actions">${button("edit","Edit team")}${button("setup","Choose where to run →",true)}</div>`:
      `<div class="td-actions">${button("manual","Design manually")}</div>`}`);
    const thread=find(".td-thread");
    if(thread)thread.scrollTop=thread.scrollHeight;
    find("textarea").focus({preventScroll:true});
    if(thread)find(".td-compose").scrollIntoView({block:"nearest"});

  }
  function edit(){
    show("Edit team",`<label>Team name ${field("name",proposal.name,"Team name",64)}</label>
      <label>Mission<textarea rows="3" maxlength="1800" data-field="mission">${esc(mission)}</textarea></label>
      <h3>Product Owner</h3>${proposal.roles.slice(1).map((r,i)=>`<div class="td-role">${field(i+1,r,"Role "+(i+1),48)}${button("remove-"+(i+1),"Remove")}</div>`).join("")}
      <div class="td-actions">${button("add","+ Role")}${button("preview","Preview team",true)}</div>`);
  }
  function collect(){
    proposal.name=find('[data-field="name"]').value.trim();
    mission=find('[data-field="mission"]').value.trim().replace(/\s+/g," ");
    proposal.roles=["Product Owner",...Array.from(dialog.querySelectorAll(".td-role input"),e=>e.value.trim())];
    proposal.source="Your draft";
  }
  async function choose(){
    host=null;
    setup=await call("setup");
    show("Where should this team run?",`
      ${setup.guided?`<div class="td-local">
        <div class="td-question">${strategyIcon("compass")}<strong>This Mac · ${esc(setup.planner)}</strong></div>
        <p>Choose the project folder. I’ll check Claude Code and connect it for you.</p>
        ${button("pick","Choose project folder →",true)}
      </div>`:""}
      ${setup.profiles.length?"<h3>Recent projects</h3>":""}
      ${setup.profiles.map((profile,i)=>button("profile-"+i,esc(profile.account+" · "+profile.workspace))).join(" ")}
      <details ${setup.guided?"":"open"}><summary>Use another desktop account</summary>
      <label>Desktop username ${field("account",setup.planner,"Account",80)}</label>
      <label>Workspace label ${field("profile","default","Workspace label",24)}</label>
      <ol><li>Sign in to Claude Code in the other account.</li>
      <li><a href="/api/pi/team-host.zip" download>Download the host</a> and extract it there. Open Terminal in the folder containing <b>pm</b>.</li>
      <li>Run this command and choose the trusted folder.</li></ol>
      <code>python3 -I pm/team_host.py --planner ${esc(setup.planner)} --profile <span id="td-profile">default</span></code>
      <p>Confirm access and leave Terminal open.</p>${button("probe","Check connection")}</details>
      ${setup.managed?"":'<p class="mut">Demo mode opens terminals only. Automatic sprint dispatch requires the managed planner.</p>'}
      <div class="td-actions">${key?"":button("back","Back")+button("later","Connect later")}</div>`);
    find('[data-field="profile"]').oninput=e=>{
      const value=e.target.value.trim();
      find("#td-profile").textContent=/^[a-z0-9][a-z0-9-]{0,23}$/.test(value)?value:"invalid-label";
    };
  }
  function review(){
    const n=proposal.roles.length;
    show("Review team",`<h3>${esc(proposal.name)}</h3><p>${esc(mission)}</p>${chart()}
      ${host?`<p><strong>${esc(host.account)}</strong> · ${esc(host.workspace)}</p>
      <p>Open ${n} Claude Code sessions, one tab per role on supported Macs. Claude usage may incur charges. Review any trust prompts in Terminal. No sprint or coding starts automatically.</p>`:
      "<p>Save this team without launching sessions. You can connect later from Teams.</p>"}
      <div class="td-actions">${button("setup","Back")}${button("approve",host?"Approve & open "+n+" sessions":"Approve team",true)}</div>`);
  }
  function openTeam(){
    location.hash="#/teams/"+key;
    location.reload();
  }
  async function check(action="status"){
    clearTimeout(timer);
    if(!dialog.open)return;
    const result=await call(action,{team:key,...host,confirm:action==="reopen"});
    if(!dialog.open)return;
    if(result.unpaired)return choose();
    if(result.checking){
      status("Checking terminal identities…");
      timer=setTimeout(()=>run("status"),800);
      return;
    }
    const rows=result.rows||{};
    const ready=Object.values(rows).filter(r=>r.verified).length;
    const total=proposal.roles.length;
    const named=proposal.roles.map((role,i)=>({name:i?"Member "+i:"PO",role}));
    const {member}=teamLabels({designed:true,named});
    const complete=ready===total;
    show("Claude sessions",`<h3>${esc(proposal.name)} · ${ready} / ${total} paired</h3>
      ${proposal.roles.map((role,i)=>{
        const id=named[i].name, r=rows[id];
        return `<div class="td-state"><strong>${member(id)}</strong><span>${esc(result.failed?.includes(id)?"Launch failed":r?.exchange?.state||r?.status||(result.retry?"Launch incomplete":"Waiting for host"))}</span></div>`;
      }).join("")}
      <p>${complete?(result.managed?"Pairing complete. Check mailbox results in Agent connections.":"Terminals verified. Automatic dispatch is off in demo mode."):"Check Terminal for sign-in and folder trust prompts."}</p>
      <div class="td-actions">${result.guided&&Object.values(rows).some(r=>r.status==="Terminal not open")?button("ask-reopen","Open missing tabs"):""}${button(result.retry||result.failed?.length?"launch":"status",result.retry||result.failed?.length?"Retry launch":"Check again")}${button("open","View team",true)}</div>`);
    if(!complete&&!result.retry&&++attempts<25)timer=setTimeout(()=>run("status"),3000);
  }
  async function run(action){
    if(busy)return;
    busy=true;
    const body=find(".td-body");
    body.inert=true;
    try{
      if(action==="example"){
        find("textarea").value="Build and test connectors so teams can work with different development tools from Progrello.";
        find("textarea").focus();
      }else if(action==="suggest"){
        const text=find("textarea").value.trim().replace(/\s+/g," ");
        if(!text)throw Error(proposal?"Ask a question or describe the change.":"Describe what the team should do.");
        const followup=!!proposal;
        const pending=find("[data-do=suggest]");
        const label=pending.textContent;
        pending.textContent=followup?"Thinking…":"Designing…";
        status(followup?"Checking your team…":"Designing your team with local AI…");
        try{
          const {job}=await call("suggest",{mission:followup?mission:text,previous:proposal,
            message:followup?text:"",history:conversation.slice(-4)});
          while(dialog.open){
            await new Promise(resolve=>setTimeout(resolve,800));
            const value=await call("draft",{job});
            if(value.waiting)continue;
            if(followup){
              conversation.push({question:text,answer:value.reply});
            }else mission=text;
            if(!followup||value.changed)proposal={name:value.name,roles:value.roles,source:value.source};
            draft();
            break;
          }
        }finally{pending.textContent=label}
      }else if(action==="manual"){
        mission=find("textarea").value;
        proposal={name:"New team",roles:["Product Owner","Developer","QA Engineer"]};edit();
      }else if(action==="edit")edit();
      else if(action==="add"||action.startsWith("remove-")||action==="preview"){
        collect();
        if(action==="preview"){
          if(!mission||!proposal.name||proposal.roles.some(r=>!r))throw Error("Complete the name, mission and roles.");
          draft();
        }else{
          if(action==="add"&&proposal.roles.length<12)proposal.roles.push("");
          if(action.startsWith("remove-")&&proposal.roles.length>2)proposal.roles.splice(Number(action.slice(7)),1);
          edit();
        }
      }else if(action==="setup")await choose();
      else if(action==="back")draft();
      else if(action==="later")review();
      else if(action==="pick"){
        status("Checking Claude Code…");
        let result=await call("pick_folder");
        while(result.waiting&&dialog.open){
          status("Choose a folder in the Mac window and select Connect folder. I’ll verify the connection.");
          await new Promise(resolve=>setTimeout(resolve,800));
          if(!dialog.open)return;
          result=await call("folder_status");
        }
        if(dialog.open){host=result;review()}
      }
      else if(action==="probe"||action.startsWith("profile-")){
        const choice=action==="probe"?{account:find('[data-field="account"]').value.trim(),
          profile:find('[data-field="profile"]').value.trim()}:setup.profiles[Number(action.slice(8))];
        if(!/^[a-z0-9][a-z0-9-]{0,23}$/.test(choice.profile))throw Error("Use lowercase letters, digits or hyphens for the workspace label.");
        host=await call("probe",{...choice,external:true});review();
      }else if(action==="approve"){
        if(!key){
          const saved=await call("approve",{...proposal,mission,launch:!!host,...host});
          key=saved.team;
          if(!host)return openTeam();
          await check("status");
        }else await check("attach");
      }else if(action==="ask-reopen"){
        clearTimeout(timer);
        show("Open missing tabs?",`<p>Reopen closed sessions for <strong>${esc(proposal.name)}</strong> with their saved IDs. Open sessions stay unchanged. Claude usage may incur charges.</p>
          <div class="td-actions">${button("status","Cancel")}${button("reopen","Open tabs",true)}</div>`);
      }else if(action==="open")openTeam();
      else await check(action);
    }catch(error){
      if(key&&action!=="pick"&&!action.startsWith("profile-")&&action!=="probe"&&action!=="setup"){
        show("Team saved",`<p>${esc(error.message)}</p><div class="td-actions">${button("status","Check again")}${button("open","View team",true)}</div>`);
      }else status(error.message);
    }finally{body.inert=false;busy=false}
  }
  dialog.onclick=e=>{
    const a=e.target.closest("[data-do]")?.dataset.do;
    if(a==="close")dialog.close();
    else if(a)run(a);
  };
  dialog.onkeydown=e=>{
    if(e.key==="Enter"&&!e.shiftKey&&e.target.matches(".td-compose textarea")&&!e.isComposing){
      e.preventDefault();run("suggest");
    }
  };
  dialog.onclose=()=>{clearTimeout(timer);dialog.remove();if(!existing&&key)openTeam()};
  show("Team setup","Checking connection…");
  dialog.showModal();
  if(existing)run("status");else draft();
}

document.addEventListener("click",event=>{
  const trigger=event.target.closest("[data-manage-team],[data-deleted-teams]");
  if(trigger)teamManager(trigger.dataset.manageTeam);
});

async function teamManager(team){
  const dialog=document.createElement("dialog");
  dialog.className="td-dialog tm-dialog";
  dialog.setAttribute("aria-labelledby","tm-title");
  dialog.innerHTML=`<div class="td-head"><h2 id="tm-title">${team?"Edit team":"Deleted teams"}</h2>
    <button class="pi-button pi-secondary" data-action="close">Close</button></div>
    <div class="td-body"><section></section><p class="td-status" role="status">Loading…</p></div>`;
  document.body.append(dialog);
  const view=dialog.querySelector("section"), status=dialog.querySelector("[role=status]");
  const request=(action,data={})=>piRequest("team-design",{action,team,...data});
  const button=(action,text,cls="pi-secondary")=>`<button type="button" class="pi-button ${cls}" data-action="${action}">${text}</button>`;
  let state,deleted,busy=false;
  function editor(){
    const {member}=teamLabels({designed:state.designed,named:state.people});
    const fixed=state.locked||state.linked;
    view.innerHTML=`<label>Team name<input name="name" maxlength="64" value="${esc(state.name)}"></label>
      <label>Mission<textarea name="mission" rows="2" maxlength="1800" placeholder="What should the team deliver?">${esc(state.mission)}</textarea></label>
      <div class="td-actions"><h3>Roles · ${state.people.length}</h3>${fixed?"":button("add","+ Member")}</div>
      ${state.locked?'<p class="mut sm">The roster is locked while the sprint or planning is active.</p>':state.linked?'<p class="mut sm">Role edits apply to future plans. Existing sessions and assignments stay paired.</p>':""}
      <div class="tm-members">${state.people.map((p,i)=>{
        const pinned=state.designed||state.linked||p.original;
        const po=p.role==="Product Owner"&&(state.designed||state.linked);
        return `<div class="tm-person">
          ${pinned?`<strong>${member(p.name)}</strong>`:`<input aria-label="Member ${i+1} name" data-person maxlength="80" placeholder="Member name" value="${esc(p.name)}">`}
          <input data-role aria-label="Role for ${member(p.name||"new member")}" maxlength="48" placeholder="Role" value="${esc(p.role)}" ${state.locked||po?"readonly":""}>
          ${fixed||po||state.designed&&state.people.length<=2?"":button("remove-"+i,"Remove")}
        </div>`;
      }).join("")}</div>
      <div class="td-actions tm-footer">${button("delete","Delete team","tm-danger")}${button("save","Save changes","")}</div>`;
  }
  function collect(){
    state.name=view.querySelector('[name="name"]').value.trim();
    state.mission=view.querySelector('[name="mission"]').value.trim();
    view.querySelectorAll(".tm-person").forEach((row,i)=>{
      state.people[i].role=row.querySelector("[data-role]").value.trim();
      if(row.querySelector("[data-person]"))state.people[i].name=row.querySelector("[data-person]").value.trim();
    });
  }
  function go(id){
    history.replaceState(null,"",id?routeHref("teams",id):"#/teams");
    location.reload();
  }
  dialog.onclose=()=>dialog.remove();
  dialog.onclick=async event=>{
    const action=event.target.closest("[data-action]")?.dataset.action;
    if(busy||!action)return;
    busy=true;status.textContent="";
    try{
      if(action==="close")return dialog.close();
      if(action==="back")return editor();
      if(action==="confirm"){
        await request("delete",{version:state.version,confirm:true});
        return go();
      }
      if(action.startsWith("restore-")){
        const item=deleted[Number(action.slice(8))];
        await request("restore",{team:item.id,version:item.version});
        return go(item.id);
      }
      collect();
      if(action==="delete"){
        view.innerHTML=`<h3>Delete ${esc(state.savedName)}?</h3><p>${esc(state.locked||"This removes the team from active views and stops new team dispatches. Sprint history and open terminals are preserved. You can restore the team from Deleted teams.")}</p>
          <div class="td-actions">${button("back","Cancel")}${state.locked?"":button("confirm","Delete team","tm-danger")}</div>`;
        view.querySelector("button").focus();
      }else if(action==="save"){
        await request("edit",{version:state.version,name:state.name,mission:state.mission,
          people:state.people.map(({name,role})=>({name,role}))});
        go(team);
      }else if(action==="add"||action.startsWith("remove-")){
        if(action==="add")state.people.push({name:state.designed?"Member "+state.people.length:"",role:""});
        else state.people.splice(Number(action.slice(7)),1);
        if(state.designed)state.people.forEach((p,i)=>p.name=i?"Member "+i:"PO");
        editor();
        if(action==="add")view.querySelector(".tm-person:last-child input").focus();
      }
    }catch(error){status.textContent=error.message;status.scrollIntoView({block:"nearest"})}
    finally{busy=false}
  };
  dialog.showModal();
  try{
    if(team){
      state=await request("manage");
      state.savedName=state.name;
      state.people.forEach(p=>p.original=true);
      editor();
    }else{
      deleted=(await request("deleted")).teams;
      view.innerHTML=deleted.length?deleted.map((t,i)=>`<div class="td-state"><strong>${esc(t.name)}</strong>${button("restore-"+i,"Restore")}</div>`).join(""):"No deleted teams.";
    }
    status.textContent="";
  }catch(error){status.textContent=error.message}
}
