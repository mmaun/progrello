// The backlog remains the source of scope. Only the server can reserve it.
const kbURL=team=>"#/kanban/"+encodeURIComponent(team);
function kbMove(row){
  const {kbSource:source,kbKind:kind,kbTeam:fixed}=row.dataset;
  if(kind!=="story")return;
  const teams=P.teams.filter(t=>!fixed||fixed===t.id);
  const feature=F[S[source]?.feature];
  const defaultTeam=teams.find(t=>t.id===sessionStorage.getItem("kb-team"))||teams.find(t=>t.active_epics?.includes(feature?.epic))||teams[0];
  let preview,request=0;
  const d=initiativeDialog("Send to Kanban",`<label>Team<select name="team" ${fixed?"disabled":""}>${teams.map(t=>`<option value="${esc(t.id)}" ${t===defaultTeam?"selected":""}>${esc(t.name)}</option>`).join("")}</select></label><div class="kb-preview" aria-live="polite"></div>`,async form=>{
    if(!preview?.stories.length)throw Error("Choose available work first.");
    const team=select.value;
    if(preview.team!==team)throw Error("Review this team’s selection first.");
    await piRequest("kanban",{action:"move",team,kind,source,version:preview.version,digest:preview.digest,track_release:form.has("track_release"),automatic:form.get("automatic")==="yes"});
    location.hash=kbURL(team);
  });
  const select=d.querySelector("select"),box=d.querySelector(".kb-preview");
  async function load(){
    const current=++request,team=select.value;
    preview=null;box.textContent="Checking backlog…";
    d.querySelector("[role=alert]").textContent="";
    try{
      const result=await piRequest("kanban",{action:"preview",team,source,kind});
      if(current!==request)return;
      preview={...result,team};
      const rows=result.stories,n=rows.length,allowed=result.connected&&result.policy!=="deny";
      box.innerHTML=`<strong>${n} ${n===1?"story":"stories"} ready to move</strong>
        <div class="kb-options">${rows.map(r=>`<p>${esc(r.title)}${!r.acceptance?'<br><span class="mut">Needs acceptance criteria before pickup</span>':""}</p>`).join("")}</div>
        ${result.skipped.length?`<details ${n?"":"open"}><summary>${result.skipped.length} left in place</summary>${result.skipped.map(s=>`<p>${esc(s.title)} · ${esc(s.reason)}</p>`).join("")}</details>`:""}
        ${n?`<label class="in-choice"><input type="checkbox" name="automatic" value="yes" ${allowed?"checked":"disabled"}><b>Automatic pickup</b></label>
        <label class="in-choice"><input type="checkbox" name="track_release" checked><b>Track DEV and PRD before Done</b></label>
        <p class="mut">Uncheck for documents and other work that needs no deployment.</p>
        <p class="mut">${!allowed?"Manual tracking only. Check team connections and delegated authority.":result.paused?"Board paused. Pickup resumes when you resume the board.":"Ready stories go straight to development under team permissions. Independent QA checks the work before PO acceptance. Uses connected agent allowances."}</p>
        <p class="mut">${allowed&&result.policy==="ask"?"Each local assignment needs your approval. ":""}No spending, pushes, merges or deployments.</p>
        <button class="pi-button">Send story to Kanban</button>`:`<a href="${kbURL(team)}">Open board →</a>`}`;
      box.querySelector("a")?.addEventListener("click",()=>d.close());
    }catch(e){if(current===request)box.textContent=e.message}
  }
  select.onchange=load;load();
}
const kbLanes=["Ready","In progress","In QA","In review","Blocked","Deployed to DEV","Deployed to PRD","Done"];
function kbHint(c){
  if(c.choices?.some(d=>d.kind==="options"&&d.state==="open"))return "Your decision · Choose an option";
  if(c.late_qa&&c.status==="In QA")return "Local QA passed · environment check pending";
  if(c.pending==="Development")return "PO preparing local development";
  if(c.local_plan)return "Your approval · Local development";
  if(c.held_work?.qa&&c.status==="Blocked")return c.held_work.qa.passed?"Partial QA passed · remaining work on hold":"Partial QA · corrections needed";
  if(c.held_work&&c.status==="In progress")return "Independent work in progress";
  if(c.status==="Ready"&&c.waiting_for?.length)return "Waiting for "+c.waiting_for.join(", ");
  if(c.status==="Ready"&&c.pickup_score&&c.automatic&&!c.pending)return (c.first_pick?"First choice · ":"")+"WSJF "+c.pickup_score+" · Automatic pickup";
  if(c.local_development&&c.status==="In progress")return "Local development · awaiting results";
  if(c.pending==="Options")return "PO preparing options";
  if(c.prepare_build)return "PO scope check available";
  if(c.retry_seconds>0)return (c.pending==="Peer"||c.status==="In QA"?c.reviewer||"QA":"Product Owner")+" busy · retry in "+Math.ceil(c.retry_seconds/60)+" min";
  if(c.coverage && c.status==="In QA")return (c.reviewer||"QA")+" · "+c.coverage.done+" of "+c.coverage.total+" sections checked"+(c.busy_attempts?" · retry scheduled":"");
  if(c.pending&&c.busy_attempts)return "Retry scheduled";
  if(c.pending)return {Quality:"Checking evidence",EditQueued:"Draft revision queued",Edit:"Owner revising draft",Correction:"PO planning corrections",Discuss:"Asking PO",Resolve:"Coordinating",Peer:"Independent review",Summary:"PO reviewing findings",Decision:"Recording decision",Assign:"Connecting developer",Check:"PO checking readiness",Work:"Awaiting developer",Review:"PO reviewing evidence"}[c.pending];
  if(c.busy_attempts&&c.status!=="Blocked")return "Terminal busy · retry scheduled";
  if(c.status==="Done")return "Completed";
  if(c.status==="Deployed to DEV")return "Awaiting PRD";
  if(c.status==="Deployed to PRD")return "Confirm completion";
  if(c.accepted_at)return "Accepted · Awaiting DEV";
  if(c.status==="In QA")return "Awaiting independent QA";
  if(c.final_review)return "Awaiting your final approval";
  if(c.status==="In review")return "Awaiting PO review";
  if(c.unavailable)return "Check owner connection";
  if(c.team_review)return "Product Owner · "+(c.next_step||c.note);
  if(c.status==="Blocked")return c.wait_titles?.length?"Waiting for "+c.wait_titles.join(", "):c.next_step||c.note;
  if(c.revision_permission)return "Approve local correction once";
  if(c.permission)return "Approval required";
  if(c.status==="Ready"&&c.offline_approval_used)return "Previous approval used · check QA";
  if(c.status==="Ready"&&!c.acceptance)return "Add acceptance criteria";
  if(c.status==="Ready"&&c.assignment)return "Assigned · awaiting pickup";
  return c.automatic?"Auto pickup":"Manual";
}
function kbRecommendation(d){
  return d.kind==="governance"
    ?"You’ll review the risk yourself. It stays open until you decide whether to accept it."
    :d.recommendation;
}
function kbApprovalScope(d){
  const scope=d.shared?"Applies to all "+d.shared.stories.length+" listed stories.":"Applies to this story only.";
  return scope+" No work or permission changes are authorised.";
}
function kbStoryTools(board,c,labels,compact=false){
  const button=(name,title,index="")=>`<button type="button" class="kb-tool" data-kb-tool="${name}" data-index="${index}">${esc(title)}</button>`;
  const deps=board.items.filter(x=>x!==c&&(Object.hasOwn(c.waiting||{},x.id)||c.recheck?.includes(x.id)||[x.title,x.id].includes(c.dependencies)));
  const choices=c.choices||[],open=choices.filter(d=>d.state==="open");
  const pending=c.pending,locked=c.accepted_at||pending||board.paused||!board.connected||board.policy==="deny"||c.status==="Done";
  const canDecide=!c.accepted_at&&!board.paused&&board.connected&&board.policy!=="deny"&&!["Done","Deployed to DEV","Deployed to PRD"].includes(c.status);
  const delivery={queued:"Saved · Queued for PO",replied:"PO replied",unconfirmed:"PO reply unconfirmed"};
  const reason=board.paused?"Board paused":!board.connected?"Check team connections":board.policy==="deny"?"Team authority on hold":"";
  const status={Risks:"Preparing risk decisions",Correction:"PO planning corrections",Discuss:"Asking the PO",Resolve:"Finding a reviewer",Peer:"Independent review",Summary:"PO reviewing findings",Decision:"Sending your decision"};
  const alternatives=(d,i)=>{
    if(d.selected)return `<div class="kb-selection"><strong>Option ${d.selected.number} selected · ${esc(d.selected.title)}</strong><small>${delivery[d.delivery]||"Recorded"} · Planning only</small></div>`;
    return `<fieldset class="kb-options-list" data-choice="${esc(d.id)}">
      <legend>${esc(d.question)}</legend>
      ${d.options.map(o=>`<label><input type="radio" name="kb-choice-${i}" value="${o.number}" ${canDecide?"":"disabled"}>
      <span><small>Option ${o.number}${o.number===d.recommended?" · PO recommendation":""}</small><strong>${esc(o.title)}</strong>${esc(o.detail)}</span></label>`).join("")}
      <small>Planning only. Any work or spending needs separate permission.</small>
      ${canDecide?`<button type="button" class="kb-tool" data-kb-tool="select" data-index="${i}" disabled>Confirm selection</button>`:""}
      ${compact&&!locked?button("chat","Discuss with PO",i):""}</fieldset>`;
  };
  const lastSelection=choices.filter(d=>d.selected&&d.token===c.token).at(-1);
  const decision=(d,i)=>d.kind==="options"?alternatives(d,i):`<div class="kb-note" data-choice="${esc(d.id)}">${compact?"":`<small>Decision ${i+1} of ${choices.length} · ${esc(d.state.toUpperCase())}${delivery[d.delivery]?" · "+delivery[d.delivery]:""}</small>`}
      ${d.shared?`<p><strong>Shared decision · ${d.shared.stories.length} stories</strong><br>${d.shared.stories.map(s=>esc(s.title)).join("<br>")}</p>`:""}<p><b>${esc(d.question)}</b></p><p>${esc(d.state==="open"?kbRecommendation(d):d.recommendation)}</p>
      ${d.state==="open"&&canDecide?`<small>${esc(kbApprovalScope(d))}</small><div class="kb-actions">${button("approved",d.kind==="residual"?"Accept this risk":"Approve recommendation",i)}${button("declined",d.kind==="residual"?"Require mitigation":"Decline",i)}${!locked?button("chat","Discuss",i):""}</div>`:""}</div>`;
  if(compact)return `<div class="kb-tools">
    ${!open.length&&lastSelection?alternatives(lastSelection):""}
    ${choices.map((d,i)=>d.state==="open"?decision(d,i):"").join("")}
    ${!open.length&&!locked&&!lastSelection&&c.next_step&&!c.local_plan&&!c.prepare_build&&!c.manual_hold?button("options","Show decision options"):""}
    ${!open.length&&!locked&&c.independent_steps?.length?`<details><summary>Continue independent work</summary>
      <p>Choose only steps that can run without the blocked resource. All existing restrictions still apply. One local assignment, followed by QA.</p>
      ${c.independent_steps.map((step,i)=>`<p><label><input type="checkbox" data-step="${i}"> ${esc(step)}</label></p>`).join("")}
      ${button("continue_subset","Confirm selected steps")}</details>`:""}
    ${!open.length&&!locked&&c.local_plan?button("develop",c.local_plan.isolated_test&&!c.local_plan.offline_only?"Approve isolated correction once":"Approve local development"):!open.length&&!locked&&c.prepare_build?button("prepare_build","Ask PO for a local plan"):""}
    ${!open.length&&c.can_prepare_risks&&!locked?button("risks","Prepare risk decisions"):""}
    <div class="kb-feedback" role="status"></div></div>`;
  return `<div class="kb-tools">
    ${!c.accepted_at&&c.status!=="Done"?`<div class="kb-actions">${button("chat","Discuss with PO")}${c.can_prepare_risks&&!locked?button("risks","Prepare risk decisions"):""}${c.status==="Blocked"&&!locked?button("resolve","Resolve automatically"):""}</div>`:""}
    ${pending?`<p role="status">${esc(c.busy_attempts&&pending!=="Edit"?"Retry scheduled":status[pending]||kbHint(c))}…</p>`:reason?`<small>${esc(reason)}</small>`:""}
    <details class="kb-talk"><summary>Conversation · ${(c.chat||[]).length}</summary>
    <div class="kb-messages">${(c.chat||[]).map(m=>`<p><b>${labels.member(m.by)}</b><br>${labels.display(m.text)}</p>`).join("")||"Ask about this story."}</div>
    ${!locked?`<label>Message to PO<textarea rows="2" maxlength="2000" class="kb-question" placeholder="What still needs my input?"></textarea></label>${button("send","Send") }`:""}</details>
    ${choices.length?`<details class="kb-choices" ${open.length?"open":""}><summary>Review decisions · ${open.length} open</summary>
      ${choices.map(decision).join("")}</details>`:""}
    ${deps.map(dep=>button("dependency","↗ "+dep.title+" · "+dep.status,board.items.indexOf(dep))).join("")}
    ${c.work_files?.length?`<details class="kb-docs"><summary>Deliverables · ${c.work_files.length}</summary>${c.work_files.map((f,i)=>button("preview",f,i)).join("")}</details>`:""}
    ${Object.keys(c.backlog_followups||{}).length?`<a href="#/backlog/followups/${encodeURIComponent(board.id)}/${encodeURIComponent(c.id)}">Backlog follow-ups · ${Object.keys(c.backlog_followups).length}</a>`:""}
    <div class="kb-feedback" role="status"></div></div>`;
}
function kbBindTools(dialog,board,c,refresh){
  const host=dialog.querySelector(".kb-tools");
  function reveal(){
    const talk=host.querySelector(".kb-talk");
    talk.open=true;
    const feed=talk.querySelector(".kb-messages");
    feed.scrollTop=feed.scrollHeight;
    talk.scrollIntoView({block:"nearest"});
    talk.querySelector("textarea")?.focus();
  }
  let checking=false,submitting=false;
  function reopen(next,card,talk,selected){
    const top=dialog.querySelector(".td-body").scrollTop;
    const docs=host.querySelector(".kb-docs")?.open;
    const expanded=host.querySelector(".kb-choices")?.open;
    dialog.close();
    const replacement=card.status==="Blocked"&&!talk&&(card.choices||[]).some(d=>d.kind==="options")
      ?kbBlocked(next,card,refresh,teamLabels(next.team)):kbTask(next,card,refresh,talk);
    if(!talk){
      const choices=replacement.querySelector(".kb-choices");
      if(choices)choices.open=selected||expanded;
      const files=replacement.querySelector(".kb-docs");
      if(files)files.open=!!docs;
      replacement.querySelector(".td-body").scrollTop=top;
      if(selected)replacement.querySelector('[data-choice="'+CSS.escape(selected)+'"]')?.scrollIntoView({block:"nearest"});
    }
  }
  async function watch(){
    if(!dialog.open||checking)return;
    checking=true;
    try{
      const next=await piRequest("kanban?team="+encodeURIComponent(board.team));
      const card=next.items.find(x=>x.id===c.id);
      if(!dialog.open||!card)return;
      if(submitting){setTimeout(watch,1500);return}
      if(card.pending!==c.pending||card.chat?.length!==c.chat?.length||
          c.choices?.some(d=>d.shared?.stories.some(s=>board.items.find(x=>x.id===s.id)?.pending!==next.items.find(x=>x.id===s.id)?.pending))){
        const talk=!!host.querySelector(".kb-talk")?.open;
        reopen(next,card,talk);refresh();return;
      }
    }catch(e){host.querySelector(".kb-feedback").textContent=e.message}
    finally{checking=false}
    if(dialog.open)setTimeout(watch,3000);
  }
  if(c.pending||c.choices?.some(d=>d.state==="open"&&d.shared?.stories.some(
    s=>board.items.find(x=>x.id===s.id)?.pending)))setTimeout(watch,2500);
  host.onchange=event=>{
    const field=event.target.closest(".kb-options-list");
    if(field&&event.target.checked)field.querySelector('[data-kb-tool="select"]').disabled=false;
  };
  host.onclick=async event=>{
    const btn=event.target.closest("[data-kb-tool]");
    if(!btn||submitting)return;
    const tool=btn.dataset.kbTool,index=btn.dataset.index,choice=c.choices?.[index],box=host.querySelector(".kb-question");
    const info=host.querySelector(".kb-feedback");
    info.textContent="";
    if(tool==="chat"&&!box){
      dialog.close();
      const next=kbTask(board,c,refresh,true,true);
      const question=next.querySelector(".kb-question");
      if(question&&choice)question.value="Regarding "+choice.question+" ";
      return;
    }
    if(tool==="chat"){
      if(choice&&box)box.value="Regarding "+choice.question+" ";
      reveal();return;
    }
    if(tool==="dependency"){
      dialog.close();kbTask(board,board.items[index],refresh);return;
    }
    submitting=true;btn.disabled=true;
    try{
      const req={team:board.team,id:c.id,version:board.version,revision:c.revision};
      if(tool==="preview"){
        const name=c.work_files[index];
        const file=await piRequest("kanban",{...req,action:"file",name});
        if(dialog.open){
          const view=initiativeDialog(name,'<pre class="kb-document"></pre>',async()=>{});
          view.querySelector("pre").textContent=file.content;
        }
        return;
      }
      if(tool==="select"){
        const selected=btn.closest("fieldset").querySelector("input:checked");
        if(!selected)throw Error("Choose an option first.");
        Object.assign(req,{action:"decide",decision:choice.id,choice_revision:choice.revision,
                          outcome:"selected",number:Number(selected.value),confirm:true});
      }else if(tool==="options"){
        req.action="options";
      }else if(tool==="continue_subset"){
        const steps=Array.from(host.querySelectorAll("[data-step]:checked"),el=>Number(el.dataset.step));
        if(!steps.length||steps.length>=c.independent_steps.length)throw Error("Select only the independent steps.");
        if(!confirm(["Continue only these local steps once?",...steps.map(i=>c.independent_steps[i]),"All restrictions remain. No live access, spending, pushes, merges or deployments."].join("\n\n")))return;
        Object.assign(req,{action:tool,steps,confirm:true});
      }else if(tool==="develop"||tool==="prepare_build"){
        const plan=c.local_plan;
        if(tool==="develop"){
          if(!plan||!confirm(["Approve one local assignment for "+teamLabels(board.team).name(c.owner)+"?",c.title,plan.instruction,plan.limits].join("\n\n")))return;
          Object.assign(req,{action:"develop",approval:plan.approval,confirm:true});
        }else req.action="prepare_build";
      }else if(tool==="risks"){
        if(!confirm("Ask the PO to split the reviewed risks and route technical questions to the team? No risk is accepted and no work is authorised."))return;
        Object.assign(req,{action:"risks",confirm:true});
      }else if(tool==="resolve"){
        if(!confirm("Ask the PO to coordinate corrections and independent review? Local work follows your existing permissions and uses agent allowance. No spending, pushes, merges or deployments."))return;
        req.action="resolve";
      }else if(tool==="send"){
        req.note=box.value.trim();if(!req.note)throw Error("Write a question first.");
        req.action="discuss";
      }else if(choice){
        const stories=(choice.shared?.stories||[c]).map(s=>"• "+s.title).join("\n");
        const prompt=choice.kind==="residual"?(tool==="approved"?"Accept only this risk under the stated limits?":"Keep this risk open for mitigation?"):tool==="approved"?"Approve recommendation?":"Decline recommendation?";
        const meaning=tool==="approved"?kbRecommendation(choice):choice.recommendation;
        if(!confirm([prompt,choice.question,meaning,stories,kbApprovalScope(choice)].join("\n\n")))return;
        Object.assign(req,{action:"decide",decision:choice.id,choice_revision:choice.revision,shared_id:choice.shared?.id,outcome:tool,confirm:true});
      }else return;
      const next=await piRequest("kanban",req);
      if(dialog.open)reopen(next,next.items.find(x=>x.id===c.id),!["decide","develop","prepare_build","options"].includes(req.action),req.decision);
      refresh();
    }catch(e){info.textContent=e.message;info.scrollIntoView({block:"nearest"})}
    finally{submitting=false;btn.disabled=false}
  };
  return reveal;
}


function kbBlockSummary(board,c){
  const open=(c.choices||[]).filter(d=>d.state==="open");
  const hold=board.paused?"The board is paused.":board.policy==="deny"?"Team permissions are on hold.":!board.connected?"The team connection needs attention.":"";
  const current=c.verified_revision && c.unmet_review?.revision===c.verified_revision;
  const proof=current?c.unmet_review.evidence:"";
  const sentences=text=>String(text||"").split(/(?:\s+·\s+|(?<=[.!?])\s+|\n+)/).filter(Boolean);
  const gaps=sentences(proof);
  const missing=gaps.find(s=>/\b(unproven|not (?:yet )?(?:proven|verified|tested|demonstrated)|still missing)\b/i.test(s));
  const note=sentences(c.note).find(s=>!/^not yet[.!]?$/i.test(s));
  let why=missing||gaps[0]||note||"The team hasn’t recorded a reason yet.";
  if(c.wait_titles?.length)why="Waiting for "+c.wait_titles.join(", ")+" to finish.";
  else if(c.manual_hold)why=c.note||"Work was put on hold.";
  else if(c.qa_result?.criteria===false&&!proof)why="QA could not verify the acceptance criteria. "+(c.acceptance||why);
  else if(c.pending==="Peer")why="Waiting for "+(c.reviewer||"QA")+" to finish the independent review.";
  let action="No decision is waiting for you. The Product Owner owns the next step.";
  if(open.length)action=hold||"";
  else if(c.manual_hold||!c.automatic)action="When the blocker clears, record what changed and return the ticket to Ready.";
  else if(hold)action=hold;
  else if(c.local_plan){
    why=sentences(c.local_plan.reason)[0]||why;
    action=c.local_plan.isolated_test?"Review the one-time test scope for "+c.owner+". Only disposable local test resources and synthetic data. Independent QA follows. No personal data or live access.":"Let "+c.owner+" build and test once in a separate folder using fake data. Independent QA follows. No live access, spending, pushes, merges or deployments.";
  }
  else if(c.prepare_build)action=c.offline_approval_used?"The previous build approval was used. Ask the PO for an isolated correction plan. You decide before work starts.":"Ask the PO to check whether local development can start. This only prepares a proposal.";
  else if(c.can_prepare_risks)action="Ask the Product Owner to prepare the risks for your review.";
  else if(c.pending)action="Nothing right now. "+kbHint(c)+".";
  else if(c.wait_titles?.length)action="Nothing right now. The Product Owner will recheck the dependency.";
  else if(c.team_review)action="Nothing right now. The Product Owner will coordinate the next step with "+(c.owner||"the team")+".";
  if(c.held_work){
    why=(c.held_work.qa?.passed?"Independent work passed QA. ":"")+sentences(c.held_work.reason)[0];
    if(!open.length&&!hold&&!c.manual_hold)action=c.next_step||"The Product Owner is tracking the remaining work.";
  }else if(c.independent_steps?.length&&!open.length&&!hold)action="The previous assignment stopped. You can continue only the independent steps.";
  if(open.some(d=>d.kind==="options")){
    why=c.held_work?.qa?.passed?"Independent QA passed the completed work. The remaining step needs your choice.":"The team needs your choice before it can proceed.";
    action=hold;
  }else if(!open.length&&!hold&&c.choices?.some(d=>d.selected&&d.token===c.token)){
    action=c.next_step||"Selection recorded. Waiting for the PO.";
  }
  if(!open.length&&!hold&&!c.manual_hold&&c.local_plan?.offline_only){
    why=c.local_plan.reason;
    action="Approve one local build with synthetic data and independent QA. Environment checks stay separate.";
  }
  return {why,action,open,hold};
}

function kbTicketMarkdown(board,c,labels){
  // Indent evidence as literal Markdown so agent text cannot embed HTML or remote images.
  const lines=["# "+String(c.title).replace(/[\r\n]/g," ").replace(/[<>&[\]]/g,x=>"&#"+x.charCodeAt(0)+";")];
  function section(title,values){
    const rows=values.filter(Boolean);
    if(rows.length)lines.push("","## "+title,"",...rows.map(v=>labels.text(String(v)).split(/\r\n?|\n/).map(s=>"    "+s).join("\n")+"\n"));
  }
  section("Ticket",[board.team,c.id,c.status,c.owner,c.note,c.next_step]);
  section("Local development",[c.local_plan?.instruction,c.local_plan?.limits]);
  section("Scope and acceptance",[c.requirement,c.acceptance,c.dependencies,c.assignment?.instruction,c.assignment?.prerequisites]);
  section("Review",[c.reviewer,c.unmet_review?.evidence,...(c.review_findings||[]).map(x=>x.priority+" · "+x.title)]);
  section("Decisions",(c.choices||[]).map(x=>[x.state,x.question,x.selected?"Option "+x.selected.number+" · "+x.selected.title+" · "+x.selected.detail:x.recommendation,x.delivery,...(x.shared?.stories||[]).map(s=>s.title)].filter(Boolean).join("\n")));
  section("Deliverables",[...(c.work_files||[]),c.reference?.url,c.reference?.sha256]);
  section("Backlog follow-ups",Object.values(c.backlog_followups||{}).map(x=>[x.status,x.owner,x.title].join(" · ")));
  section("Conversation",(c.chat||[]).map(x=>x.at+" · "+x.by+"\n"+x.text));
  section("Activity",(c.events||[]).map(x=>x.at+" · "+x.by+" · "+x.status+"\n"+x.note));
  return lines.join("\n");
}

function kbBlocked(board,c,refresh,labels){
  const {why,action,open}=kbBlockSummary(board,c);
  const manual=(c.manual_hold||!c.automatic)&&!open.length&&!c.pending;
  const content=`<section><h3>Why it’s blocked</h3><p>${labels.display(why)}</p></section>
    <section class="kb-founder"><h3>What you need to do</h3>${action?`<p>${labels.display(action)}</p>`:""}
    ${kbStoryTools(board,c,labels,true)}
    ${manual?'<button type="button" class="kb-tool" data-manage>Record resolution</button>':""}</section>
    <footer><button type="button" data-export>Download notes (.md)</button><button type="button" data-manage>More actions</button></footer>`;
  const d=initiativeDialog(c.title,content,async()=>{});
  d.classList.add("kb-dialog","kb-blocked");
  const manage=(talk=false)=>{d.close();kbTask(board,c,refresh,talk,true)};
  d.querySelectorAll("[data-manage]").forEach(b=>b.onclick=()=>manage());
  d.querySelector("[data-export]").onclick=()=>{
    const file=new Blob([kbTicketMarkdown(board,c,labels)],{type:"text/markdown;charset=utf-8"});
    const link=document.createElement("a");
    link.href=URL.createObjectURL(file);
    link.download="Progrello-"+String(c.id).replace(/[^a-zA-Z0-9_-]/g,"_")+".md";
    link.click();
    setTimeout(()=>URL.revokeObjectURL(link.href),30000);
  };
  kbBindTools(d,board,c,refresh);
  return d;
}

function kbTask(board,c,refresh,talk=false,manage=false){
  const labels=teamLabels(board.team),ready=c.status==="Ready",controls=[];
  if(c.status==="Blocked"&&!manage&&!talk&&!c.final_review&&!c.accepted_at)return kbBlocked(board,c,refresh,labels);
  const add=(key,label,secondary=false)=>controls.push(`<button class="pi-button ${secondary?"pi-secondary":""}" name="action" value="${key}" formnovalidate>${label}</button>`);
  let input="";
  const note=(label)=>`<label>${label}<textarea name="note" maxlength="${!c.accepted_at&&["In review","In QA","In progress"].includes(c.status)?3000:ready&&!c.acceptance?2000:1000}" rows="3"></textarea></label>`;
  if(!c.pending&&c.status!=="Done"){
    if(c.accepted_at){
      const prod=c.status==="Deployed to PRD",dev=c.status==="Deployed to DEV";
      input=note(prod?"Completion evidence":"Deployment evidence · build or release reference");
      add(prod?"finish":dev?"record_prod":"record_dev",prod?"Mark Done":dev?"Record PRD deployment":"Record DEV deployment");
      input+='<small>Record only. This does not approve or run a deployment.</small>';
    }else if(c.final_review){
      // Approval appears above the conversation.
    }else if(ready){
      if(!c.acceptance){input=note("What must be true for this story to be done?");add("criteria","Save criteria")}
      if(c.permission)add("permit",c.revision_permission?"Approve local correction once":"Approve local work once");
      if(!c.automatic){
        const free=Object.keys(board.members).filter(n=>!board.busy.includes(n));
        if(free.length&&c.acceptance&&!board.paused){
          input=`<label>Record manual pickup<select name="owner">${free.map(m=>`<option value="${esc(m)}" ${m===c.suggested?"selected":""}>${labels.member(m)}</option>`).join("")}</select></label>`;
          add("pick","Record pickup");
        }
        if(board.connected&&board.policy!=="deny")add("automatic","Enable auto pickup",true);
      }else if(!c.revising)add("manual","Switch to manual",true);
      if(!c.assignment){add("first","Move to top",true);add("return","Return to backlog",true)}
    }else if(c.status==="Blocked"){
      if(c.work_files?.length&&c.automatic&&!board.paused)add("reassess","Ask PO to recheck evidence",true);
      input=note("What cleared the blocker?");add("resume_card","Return to Ready");
    }else if(c.status==="In QA"&&(!c.held_work||c.late_qa)){
      input=note(c.late_qa?"Independent reviewer and evidence covering all remaining checks":"Independent QA reviewer and passing evidence");
      add("qa_pass","Record QA pass");
    }else if(!c.automatic){
      input=note(c.status==="In review"?"Acceptance evidence":"Work and test evidence");
      if(c.status==="In review")add("accept","Record PO acceptance");
      else add("submit","Send to QA");
    }
    if(!c.accepted_at&&c.status!=="Blocked")add("block","Mark blocked",true);
  }
  if(!c.pending&&c.qa_files?.length&&!board.paused&&board.connected&&board.policy!=="deny"){
    input+='<label>Document for QA<select name="document">'+c.qa_files.map(n=>'<option>'+esc(n)+'</option>').join("")+'</select></label>';
    input+='<details><summary>Attach public reference</summary><label>Raw GitHub text or CSV URL<input type="url" name="reference" placeholder="https://raw.githubusercontent.com/…"></label></details>';
    add("auto_qa","Continue through QA");
  }
  if(!c.pending&&c.auto_qa)add("stop_qa","Stop automatic QA",true);
  const d=initiativeDialog(c.title,`<div class="kb-meta">${chip(c.status,"teal")} ${c.status==="Blocked"?"":esc(kbHint(c))+" ·"} ${labels.member(c.owner||"Unassigned")}</div>
    ${c.auto_qa?`<p>Automatic QA${c.auto_qa.paused?" paused":""} · ${esc(c.auto_qa.name)} · ${c.auto_qa.rounds?"Final verification":"One correction"}</p>`:""}
    ${c.reference?`<details><summary>Saved reference · ${esc(c.reference.url.split("/").pop())}</summary><p>${esc(c.reference.url)}</p><small>SHA-256 ${esc(c.reference.sha256)}</small></details>`:""}
    ${c.final_review&&!c.accepted_at?`<section class="kb-note">
      <strong>Awaiting your final approval</strong>
      <p>${esc(c.document_name||c.title)}</p>
      <p>${labels.display(c.note)}</p>
      <p>All recorded risk limits remain in force. No implementation, permission changes, spending, pushes, merges or deployments.</p>
      ${(c.choices||[]).filter(x=>x.kind==="residual"&&x.document===c.final_review).map(x=>`<details><summary>${esc(x.ref)} · ${esc(x.question)}</summary><p>${esc(x.recommendation)}</p></details>`).join("")}
      ${!c.pending&&!board.paused&&board.policy!=="deny"?`<button class="pi-button" name="action" value="final_accept" formnovalidate>${c.document_only?"Approve local draft only":"Accept reviewed deliverable"}</button>`:""}
    </section>`:""}
    ${c.qa_result?`<section class="kb-note"><strong>${labels.member(c.reviewer)} · ${c.qa_result.checked} of ${c.qa_result.total} sections reviewed</strong>
      <p>${c.qa_result.blockers} P0/P1 · ${c.qa_result.followups} follow-ups${c.qa_result.criteria===false?" · Acceptance criteria unproven":""}</p>
      ${c.team_review?`<p><strong>Product Owner</strong> · ${labels.display(c.next_step||c.note)}</p>`:""}
      <details><summary>Review evidence</summary>${(c.review_findings||[]).map(x=>`<p><b>${esc(x.priority)}</b> · ${esc(x.title)}</p>`).join("")}</details></section>`:""}
    ${kbStoryTools(board,c,labels)}
    <details ${c.permission?"open":""}><summary>Scope and assignment</summary>
    ${c.requirement?`<p>${labels.display(c.requirement)}</p>`:""}
    ${c.acceptance?`<h3>Acceptance criteria</h3><p>${labels.display(c.acceptance)}</p>`:""}
    ${c.dependencies?`<p>Dependencies · ${labels.display(c.dependencies)}</p>`:""}
    ${c.assignment?`<h3>Delivery assignment</h3><p>${labels.display(c.assignment.instruction)}</p><p>${labels.display(c.assignment.prerequisites)}</p>`:""}
    </details><p class="kb-note">${labels.display(c.note)}</p>
    ${c.status==="Blocked"?`<p><strong>Next</strong> · ${labels.display(c.next_step||"Review the blocker before returning this story to Ready.")}</p>
    ${c.wait_titles?.length?`<p>Automatic PO recheck after ${esc(c.wait_titles.join(", "))}.</p>`:""}`:""}
    <details><summary>Activity · ${c.events.length}</summary>${[...c.events].reverse().map(e=>`<p><strong>${labels.member(e.by)}</strong> · ${esc(e.status)} · ${esc(new Date(e.at).toLocaleString())}<br>${labels.display(e.note)}</p>`).join("")}</details>
    ${input}<div class="kb-actions">${controls.join("")}</div>`,async form=>{
      const action=d._action;
      if(!action)throw Error("Choose a ticket action.");
      let message=form.get("note");
      if(action==="block"){message=prompt("What is blocking this story?");if(message===null)return}
      const confirmText={qa_pass:"Confirm an independent reviewer has passed this work? This sends it for PO review.",record_dev:"Confirm this deployment to DEV already happened?",record_prod:"Confirm this deployment to PRD already happened?",finish:"Confirm the production work is complete?",auto_qa:"Allow the original owner to revise "+form.get("document")+" in Kanban once, followed by independent verification? Uses agent allowance. Text only. No implementation, final acceptance, spending, pushes, merges or deployments.",final_accept:c.document_only?"Approve only this local draft with the recorded restrictions? Open risks stay open. No implementation or release is authorised.":"Accept the current reviewed deliverable against this story’s criteria? This grants no release authority.",permit:c.revision_permission?"Approve the displayed correction once, locally with synthetic data only? No integration, spending, pushes, merges or deployments.":"Allow this owner to do this one assignment in an isolated local folder? No spending, pushes, merges or deployments.",
        automatic:"Start isolated local delivery under current permissions? This uses your agent allowance.",
        accept:"Record this work as accepted against the original criteria? This grants no release permission.",
        resume_card:"Confirm previous work has stopped and the blocker is resolved. Return to the queue?"}[action];
      const reference=action==="auto_qa"?form.get("reference")?.trim():"";
      if(confirmText&&!confirm(confirmText+(reference?"\nFetch and share this public text with the author and QA?\n"+reference:"")))return;
      await piRequest("kanban",{team:board.team,id:c.id,action,version:board.version,owner:form.get("owner"),note:message,name:form.get("document"),reference,confirm_source:!!reference,confirm:Boolean(confirmText)});
      await refresh();
    });
  d.addEventListener("submit",event=>{d._action=event.submitter?.value},true);
  d.classList.add("kb-dialog");
  const show=kbBindTools(d,board,c,refresh);
  if(talk)show();
  return d;
}
function kanbanPage(){
  if(!PI_LOCAL)return "<h1>Kanban</h1>Open the local planner to manage continuous work.";
  const selected=location.hash.split("/")[2]||"";
  const team=P.teams.find(t=>encodeURIComponent(t.id)===selected)||P.teams[0];
  if(!team)return '<h1>Kanban</h1><a href="#/teams">Create a team →</a>';
  sessionStorage.setItem("kb-team",team.id);
  queueMicrotask(()=>mountKanban(team));
  return `<div class="section-title"><h1>Kanban</h1><div class="team-switch">${P.teams.map(t=>`<a href="${kbURL(t.id)}" ${t===team?'aria-current="true"':""}>${esc(t.name)}</a>`).join("")}</div></div>
  <section class="sp kb" id="kb-root"><div role="alert"></div><div data-kb-content>Loading board…</div></section>`;
}
function mountKanban(team){
  const root=document.getElementById("kb-root");
  if(!root)return;
  const labels=teamLabels(team),content=root.querySelector("[data-kb-content]"),error=root.querySelector("[role=alert]");
  let board,filter="",request=0,timer;
  async function refresh(){
    const seq=++request;
    clearTimeout(timer);
    try{
      const result=await piRequest("kanban?team="+encodeURIComponent(team.id));
      if(!root.isConnected||request!==seq)return;
      error.textContent="";
      if(JSON.stringify(board)!==JSON.stringify(result)){board=result;paint()}
    }catch(e){error.textContent=e.message}
    finally{if(root.isConnected&&seq===request)timer=setTimeout(refresh,6500)}
  }
  function paint(){
    const scroll=content.querySelector(".kb-lanes")?.scrollLeft||0;
    const rows=board.items,byLane=l=>rows.filter(c=>c.status===l),done=byLane("Done").length;
    const attention=rows.filter(c=>c.choices?.some(d=>d.state==="open")||c.unavailable||c.permission||(!c.pending&&(c.status==="In QA"||c.accepted_at&&c.status!=="Done"))||(c.status==="Blocked"&&!c.team_review)||!c.acceptance);
    const shared=new Map();
    for(const c of rows)for(const d of c.choices||[]){
      if(d.state==="open"&&d.shared&&!shared.has(d.shared.id))shared.set(d.shared.id,{c,d});
    }
    const count=rows.filter(c=>c.automatic&&c.status!=="Done").length;
    const status=board.paused?"Paused":board.policy==="deny"?"Authority on hold":!board.connected?"Manual board":count?"Auto pickup":"Ready";
    const byOwner=n=>rows.find(c=>!c.accepted_at&&(c.status==="In QA"?c.reviewer===n:c.owner===n&&!["Done","Blocked","In review"].includes(c.status)));
    const person=c=>c.status==="In QA"?(c.reviewer?labels.member(c.reviewer):"QA reviewer"):c.final_review?"Founder":c.status==="In review"&&!c.accepted_at?"Product Owner":labels.member(c.owner||c.suggested||"Unassigned");
    const card=c=>`<button type="button" class="kb-card" data-ticket="${esc(c.id)}"><small>${esc(c.feature_title)}</small>
      <strong>${esc(c.title)}</strong><span class="kb-person">${person(c)}</span>
      <span class="kb-hint">${labels.display(kbHint(c))}</span></button>`;
    const completed=rows.filter(c=>c.status==="Done"&&c.updated.slice(0,10)===new Date().toISOString().slice(0,10)).length;
    content.innerHTML=`<div class="spbox"><div class="kb-top"><div><small>Continuous flow · ${esc(team.name)}</small><h2>${done} of ${rows.length} done · ${board.busy.length} assigned · ${byLane("Blocked").length} blocked</h2></div>
      <div class="kb-actions">${chip(status,board.paused||board.policy==="deny"?"amber":"teal")}
      <button class="pi-button pi-secondary" data-kb-toggle>${board.paused?"Resume":"Pause"}</button>
      <a href="#/backlog" class="pi-button">+ From backlog</a></div></div>
      <div class="kb-roster"><div><strong>Product Owner</strong><small>${rows.some(c=>c.status==="In review"&&!c.final_review&&!c.accepted_at)?"Reviewing":rows.some(c=>c.pending==="Check")?"Checking readiness":"Coordination"}</small></div>${Object.keys(board.members).map(n=>`<div><strong>${labels.member(n)}</strong><small>${byOwner(n)?esc(byOwner(n).status):"No Kanban ticket"}</small></div>`).join("")}</div>
      <div class="kb-foot">One active story per developer through review · ${count} automatic · ${rows.length-done-count} manual
       · <a href="#/settings/authority/${encodeURIComponent(team.id)}">${board.policy==="ask"?"Local work needs approval":board.policy==="deny"?"Authority on hold":"Local work under team policy"} ↗</a>
      ${board.inherited?"":` · <button class="kb-move" data-kb-local>${board.local_default?"Ask for each task":"Allow local work"}</button>`}
      ${!board.connected?' · <a href="#/settings/connections/'+encodeURIComponent(team.id)+'">Check connections ↗</a>':""}</div></div>
      ${shared.size?`<section class="spbox"><strong>Shared decisions · ${shared.size}</strong>${[...shared.values()].map(({c,d})=>`<button class="kb-row" data-ticket="${esc(c.id)}" data-shared="${esc(d.id)}"><strong>${esc(d.question.match(/^[^?]+[?]?/)[0])}</strong><br>${d.shared.stories.map(s=>esc(s.title)).join(" · ")}</button>`).join("")}</section>`:""}
      <details class="spbox daily-brief"><summary><span><small>Daily brief</small><strong>${completed} completed today · ${attention.length} need attention</strong></span><span>Details ▾</span></summary>
      ${attention.map(c=>`<button class="kb-row" data-ticket="${esc(c.id)}">${esc(c.title)} · ${c.status==="Blocked"?labels.display(c.next_step||c.note):esc(kbHint(c))}</button>`).join("")||'<p>Nothing needs attention.</p>'}</details>
      <div class="kb-top"><h2>Team board</h2><button class="pi-button pi-secondary" data-filter-kb>${filter?"Show all":"Needs attention · "+attention.length}</button></div>
      ${!rows.length?`<div class="spbox kb-empty">${strategyIcon("layers")}<h2>Start with one story or a feature</h2><p>Right-click a backlog item or tap Kanban → to add it here.</p><a href="#/backlog" class="pi-button">Open backlog →</a></div>`:
        filter&&!attention.length?'<p class="mut">Nothing needs attention.</p>':`<div class="kb-lanes" tabindex="0" role="region" aria-label="Kanban stages">${kbLanes.map((l,i)=>{
          const items=byLane(l).filter(c=>!filter||attention.includes(c));
          return `<section class="kb-lane kb-l${i}"><h3>${l}<span>${items.length}</span></h3>${items.map(card).join("")||'<div class="kb-none">No tickets</div>'}</section>`;
        }).join("")}</div>`}
      <details class="spbox kb-log"><summary>Team activity</summary>${rows.flatMap(c=>c.events.map(e=>({...e,title:c.title}))).sort((a,b)=>b.at.localeCompare(a.at)).slice(0,40).map(e=>`<p><strong>${labels.member(e.by)}</strong> · ${esc(e.title)} · ${esc(e.status)}<br>${labels.display(e.note)}</p>`).join("")||'<p>Activity will appear as tickets move.</p>'}</details>`;
    const lanes=content.querySelector(".kb-lanes");if(lanes)lanes.scrollLeft=scroll;
  }
  root.onclick=async e=>{
    const btn=e.target.closest("button");
    if(!btn||!board)return;
    if(btn.dataset.ticket)kbTask(board,board.items.find(c=>c.id===btn.dataset.ticket),refresh);
    if(btn.hasAttribute("data-filter-kb")){filter=!filter;paint()}
    if(btn.hasAttribute("data-kb-local")){
      const enabled=!board.local_default;
      if(!confirm(enabled?"Allow automatic pickup of offline work in private folders for current and future automatic cards on this board? This uses agent allowance. Spending, pushes, merges and deployments still need your approval.":"Require approval for each future local assignment? Work already sent may still finish."))return;
      try{await piRequest("kanban",{team:team.id,action:"local_default",enabled,confirm:true,version:board.version});await refresh()}
      catch(err){error.textContent=err.message}
    }
    if(btn.hasAttribute("data-kb-toggle")){
      if(!confirm(board.paused?"Resume automatic pickup and manual assignments?":"Pause new assignments? Work already sent may still finish."))return;
      try{await piRequest("kanban",{team:team.id,action:board.paused?"resume":"pause",version:board.version});await refresh()}
      catch(err){error.textContent=err.message}
    }
  };
  refresh();
}
