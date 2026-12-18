function outcomeLabel(state){
  return ({duplicate:"Linked to earlier decision",answered:"Answered",simulated:"Simulation only",recorded:"Recorded only",approved:"Approved directly with PO",external:"Resolved elsewhere",obsolete:"No longer required",declined:"Declined",partial:"Partly resolved",conflict:"Conflicting reports",reopened:"Reopened"})[state]||"Open";
}
// Presentation only. The exact request and server-side permissions remain authoritative.
function founderContext(card){
  const text=card.text.replace(/^To:\s*[^|\n]+\|\s*/i,"").trim();
  const owner=card.title.replace(/ · Review request$/,"");
  if(card.label)return {title:card.label,owner,context:card.question||text.slice(0,180),
    next:card.route?"Ask the named team using its own records.":card.record_only?"Record your choice. No work or spending will be authorised.":"See the original request.",
    question:card.route?"Which team owns this information?":"What do you recommend and why?"};
  const rehearsal=/\b(rehearsal|pre-?prd|pre-?production)\b/i.test(text);
  const push=/\bpush\b/i.test(text)&&!/\b(no|never|do not|don't) push\b/i.test(text);
  const local=card.can_assess;
  const first=text.split(/(?<=[.!?])\s+|\n/)[0];
  const plain=first.length<=145&&!/[/<>$`_=]|[a-f0-9]{7,}|#\d+|\b(?:git|shell)\b/i.test(first);
  let title=local?"Review a local change":"Clarify the request";
  let context=plain?first:"The PO’s message needs more context before you can decide.";
  let next=local?"The PO can check the story and owner. Progrello will apply your policy.":"Ask the PO what needs your approval, or decline this request.";
  let question="What is blocked, what do you recommend and what exactly do you need me to approve?";
  if(card.checking)return {owner,title:"Checking earlier approval",context:card.reason,next:"Waiting for PO evidence.",question:"Which earlier approval is still unverified?"};
  if(card.confirmation?.member)return {owner,title:card.confirmation.label==="Approve one read"?"One-time handover read":"Local review and offline tests",context:text,
    next:"Confirm the scope to send this decision to the PO.",question:"What access is needed and what remains on hold? No approval granted."};
  if(card.confirmation||/\brerun\b/i.test(text)&&/\bdev rehearsal from #/i.test(text)&&["message","history"].includes(card.kind))return {owner,title:card.kind==="history"?"Development rehearsal":"Approve development rehearsal",context:card.confirmation?.scope||first,
    next:card.confirmation?"Review the exact scope before confirming.":"Confirm the latest scope with the PO.",question:"What does this development rehearsal verify and what would stop it? No approval granted."};
  if(card.kind==="plan")return {owner,title:push?"Review the requested push":"Review the PO’s question",
    context:text,next:"Ask the PO for a separate request with the exact scope.",
    question:push?"Please confirm the change, branch, pull request, commit and checks for this push. No approval granted.":"What precise decision is needed and what do you recommend?"};
  if(card.kind==="policy"){
    context=card.story_title?card.title.split(" · ").at(-1)+" · "+card.text:card.text;
    title=card.story_title||card.title.split(" · ").slice(1).join(" · ")||"One-time approval";
    next="Approve this request once or decline it. Your standing policy stays the same.";
    return {owner:owner.split(" · ")[0],title,context,next,question};
  }
  if(rehearsal&&/\b(costs?|billing)\b/i.test(text)&&/read.only/i.test(text)){
    title="Check the cost of the test environment";
    context=/per day and per month/i.test(text)?"The PO wants daily and monthly costs to compare leaving it on with running it only for testing.":"The PO wants a cost estimate without changing the environment.";
    next="Ask for the estimate or decline the enquiry. Neither option changes the environment.";
    question="What would each option cost and which do you recommend? Please keep this read-only.";
  }else if(/\b(database|db)\b/i.test(text)&&/wrong (?:database )?(role|user|account)/i.test(text)){
    title="Fix the database connection";
    context=(/rehearsal stopped/i.test(text)?"The test run stopped. ":"")+"The PO suspects the commands used the wrong database account." + (/nothing was written/i.test(text)?" No data was written.":"");
    if(local)next="Ask the PO to verify the local fix. Publishing and rerunning the test require separate approval.";
    question="How will you verify the database account fix locally, and what will still need my approval?";
  }else if(rehearsal&&/old database version/i.test(text)){
    title="Update the test environment’s setup";
    context="The setup still points to an older database version."+(/recommends A/i.test(text)&&/matches prod/i.test(text)?" The PO recommends matching production.":"");
    if(local)next="The PO can check whether the update is still needed.";
    question="Is the setup update still outstanding? Please confirm what has already been approved and what remains.";
  }else if(push&&/\btest (edit|change|update|fix)\b/i.test(text)){
    title=rehearsal?"Review the pre-production test change":"Review the test change";
    context=/under the founder|already approved/i.test(text)?"The PO says your earlier approval covers the test edit.":"The PO wants to send a test change for review.";
    if(/could not find|couldn’t find|cannot find|can’t find/i.test(text)&&/diff/i.test(text))
      context+=" The PO couldn’t find the changes to review them.";
    next=(/diff/i.test(text)?"Ask for a copy before deciding whether to publish the change.":"Ask whether you still need to approve publishing the change.")+(/no merge/i.test(text)?" No merge is requested.":"");
    question="Please share the changes for review. If you still need my approval to publish them, send that as a separate request. No new approval is granted.";
  }else if(push){
    title="Review a request to publish changes";
    next="Ask the PO to separate the push from any local work. You control the push.";
  }
  if(title==="Clarify the request"&&card.advice?.summary){
    title=card.advice.kind==="incident"?"Investigate a reported incident":card.advice.summary;
    if(title.length>80)title=title.slice(0,77).replace(/\s+\S*$/,"")+"…";
  }
  return {owner,title,context,next,question};
}

function sprintActivity(b,today){
  const x=b.execution,a=x.autonomy,c=a?.cycles[a.current],active=a?.enabled&&today<=b.end;
  const stories=b.stories.filter(s=>!["Deferred","Done","Accepted","Deployed to PRD"].includes(s.status));
  return (b.session_links||[]).map(({name,connected})=>{
    const queued=c?.queue?.find(q=>q.owner===name),result=c?.results[queued?.id];
    const requests=Object.values(x.consults||{}).filter(r=>r.member===name&&r.date===today);
    const ask=requests.find(r=>!r.reply)||requests.at(-1);
    const issue=(queued&&c.issues?.[name])||(!ask?.reply&&ask?.issues?.[name])||"";
    const id=queued?.id||((!ask?.reply||ask?.packet||ask?.preparation||ask?.handover||ask?.review)&&ask?.story);
    const story=stories.find(s=>s.id===id)||stories.filter(s=>s.owner===name).sort((a,b)=>a.start.localeCompare(b.start))[0];
    const title=story?.title||"";
    const hold=story&&a?.quarantined?.[story.id];
    const row=(label,detail=title,tone="muted")=>({name,label,detail,tone});
    if(!active)return row(today>b.end?"Ended":"Paused","");
    if(!connected)return row("Offline","Check connection","hold");
    if(hold)return row("Delivery held",hold.reason,"hold");
    const reported=stories.find(s=>s.owner===name&&s.status==="In progress"&&a.reported_work?.[s.id]);
    if(reported&&(!queued||queued.id===reported.id))return row("PO reports progress",reported.title,"reported");
    if(result&&!result.review)return row("PO review",title,"review");
    if(issue==="Check terminal permissions")return row("Waiting","No reply confirmed","hold");
    if(issue==="Recent draft activity")return row("Working",title,"work");
    if(issue&&!/Awaiting reply|Message submitted|Checking enrolled|Terminal replied/.test(issue))return row("Waiting",issue,"hold");
    if(queued&&c.phase==="waiting")return row("Held",c.decision||c.next||title,"hold");
    if(queued||ask&&!ask.reply)return row(issue?(ask?.preparation&&!queued?"Prep requested":"Assigned"):"Queued",title,"review");
    const flow=b.review_flow?.filter(f=>f.recipient===name).sort((a,b)=>String(b.updated).localeCompare(String(a.updated)))[0];
    if(flow&&name!=="PO"){
      if(flow.findings)return row("Evidence reviewed",flow.title,"review");
      if(flow.stage==="Assigned · awaiting reply"||flow.stage==="Awaiting reply")return row("Assigned",flow.title,"review");
      if(flow.stage==="Independent review off")return row("Held",flow.stage,"hold");
    }
    if(name==="PO"||b.allocation?.some(p=>p.name===name&&p.status==="Coordinator"))return row(c?.phase==="auto_plan"?"Coordinating":c?.phase==="auto_review"?"Reviewing":"Monitoring",c?.phase==="waiting"?"Next check automatic":"Sprint delivery","review");
    if(ask?.handover&&ask.reply)return row("Handover sent",title,"review");
    if(ask?.packet&&ask.reply)return row("Reviewer replied",title,"review");
    if(ask?.preparation&&ask.reply)return row("Prep reply",title,"review");
    if(story?.status==="In review")return row("In review",title,"review");
    if(story?.start>today)return row("Planned",story.start+" · "+title);
    if(story?.status==="Blocked")return row("Blocked",story.note||title,"hold");
    return row("Waiting",story?.note||title||"No current assignment");
  });
}

// Navigation only. Permission always comes from the original card and server.
function inboxCategory(c){
  if(c.lookup||c.routine&&c.advice?.kind==="information")return "info";
  if(c.routine||c.checking)return "follow";
  if(c.record_only||c.simulation)return "decision";
  if(c.confirmation||c.kind==="policy")return "approval";
  return c.advice?.kind==="information"?"info":"decision";
}
function inboxSelection(rows,group,key){
  const matches=rows.filter(r=>group==="needs"?r.needs:r.group===group);
  return {matches,selected:matches.find(r=>r.key===key)||matches[0]};
}
function managerReviews(b){
  const existing=new Set((b.decision_cards||[]).map(c=>c.id));
  return Object.entries(b.manager_advice||{}).filter(([id,a])=>!existing.has(id)&&a.kind==="decision");
}
function sprintFeed(b,brief,standups=[]){
  const x=b.execution||{},items=[];
  const date=at=>at?new Date(at).toLocaleDateString("sv-SE",{timeZone:"Europe/London"}):"";
  function add(id,at,who,text,kind="",extra="",progress=false){
    if(!text)return;
    items.push({id,at,who,text:String(text),kind,extra,day:date(at),progress});
  }
  const lines=(...parts)=>parts.filter(Boolean).join("\n\n");
  const named=(label,t)=>t?label+" · "+t:"";
  const checks=new Map();
  for(const s of b.stories||[]){
    for(const a of s.acceptance_history||[]){
      if(!checks.has(a.ticket))checks.set(a.ticket,{at:a.at,titles:[],count:0});
      const c=checks.get(a.ticket);
      c.titles.push(s.title);
      c.count+=a.followups.length;
    }
    for(const h of s.blocker_history||[])add(h.ticket+s.id,h.at,"Progrello",s.title+" · In progress","Blocker cleared",h.evidence);
  }
  for(const [id,c] of checks)add(id,c.at,"Progrello",c.titles.length+" moved to Done · "+c.count+" backlog follow-ups","Board updated",c.titles.join("\n"));
  for(const [i,m] of (brief?.conversation||[]).entries())
    add("plan"+i,m.at,m.kind==="founder"?"You":"PO",m.text||m.goal,"Planning",m.text!==m.goal?m.goal:"");
  for(const [id,r] of Object.entries(x.rounds||{})){
    add(id+"open",r.at,"Progrello",r.title||"Team check-in","",Object.entries(r.issues||{}).map(([n,s])=>named(n,s)).join("\n"));
    if(r.instructions)add(id+"assign",r.sent||r.at,"PO","Assigned work to "+Object.keys(r.instructions).join(", "),"Assignments",Object.entries(r.instructions).map(([n,t])=>named(n,t)).join("\n\n"));
    for(const [n,a] of Object.entries(r.confirmations||{}))add(id+"confirm"+n,a.at,n,a.basis,"Planning reply",a.blockers);
    for(const [n,a] of Object.entries(r.replies||{})){
      const evidence=Object.entries(a.stories||{}).map(([key,v])=>lines(named(b.stories.find(s=>s.id===key)?.title||"Story",v.status),v.note,v.artifact)).join("\n\n");
      add(id+"reply"+n,a.at,n,lines(named("Today",a.today),named("Blockers",a.blockers),named("Yesterday",a.yesterday))||"Story update",r.title,evidence);
    }
    for(const key of ["partial","report"]){
      const p=r[key];
      if(p)add(id+key,p.at||r.at,"PO",p.summary,key==="partial"?"Partial update":r.title,lines(named("Next",p.next),named("Blockers",p.blockers),named("Delays",p.delays),named("Decision",p.decision)),true);
    }
  }
  for(const r of standups)if(date(r.at)>=b.start&&date(r.at)<=b.end&&!items.some(m=>m.text===r.summary&&m.day===date(r.at)))
    add("scrum"+r.at,r.at,"PO",r.summary,"Daily Scrum",lines(named("Blockers",r.blockers),named("Delays",r.delays)),true);
  for(const [id,m] of Object.entries(x.messages||{})){
    if(m.portfolio_for||m.check_match||m.channel_sync)continue;
    if(m.local_lookup){
      add(id+"q",m.at,"You",m.note);
      add(id+"a",m.answered,"Progrello",m.reply,"Decision history");
      continue;
    }
    if(m.manager_notice&&!m.reply&&!m.issues?.PO)continue;
    if(!m.automatic)add(id+"q",m.at,"You",m.display||m.note);
    if(m.dependency_to&&m.peer_reply)add(id+"peer",m.peer_at,m.peer_name+" PO",m.peer_reply,"Dependency check");
    if(m.dependency_to&&!m.reply){
      add(id+"a",m.peer_at||m.at,"Progrello",m.issues?.PO||(m.peer_reply?"Your PO is comparing both replies…":"Waiting for "+m.peer_name+" PO…"),"Dependency check");
      continue;
    }
    add(id+"a",m.answered||m.at,m.reply?"PO":"Progrello",m.reply||m.issues?.PO||"Asking your PO…",m.dependency_from?"Dependency check":m.risk_day?"Recovery check":m.manager_for?"Manager check":m.handoff_alert?"Delivery check":m.notice?"Decision update":m.automatic?"Mid-sprint update":"","",
      !!m.reply&&!m.notice&&(m.automatic||/progress|tracking|latest|status|how are we/i.test(m.note)));
  }
  for(const r of b.decision_receipts||[]){
    const status=r.status==="closed"?outcomeLabel(r.resolution)+" · No dispatch":{once:"Approved once",allow:"Allowed by policy",conditional:"Policy checks passed",deny:"Blocked by policy",decline:"Declined"}[r.status];
    const communication=r.status==="allow"&&r.title.endsWith(" · PO handoffs");
    if(status)add("receipt"+r.id,r.at,"Progrello",communication?"Message allowed · "+r.title.split(" · ")[0]:status+" · "+r.title,communication?"Communication only":"Decision",r.note);
  }
  for(const [id,d] of Object.entries(x.reviews||{})){
    const status=b.decision_progress?.find(r=>r.id===id)?.status;
    const label=d.status==="declined"?"Declined":d.automatic?(d.label?"PO assignment · "+d.label:d.status==="review"?"PO review needs attention":"Checking assignment with PO"):"Local preparation approved · "+d.label;
    add("review"+id,d.at,"Progrello",status?label+" · "+status:label,"Decision",lines(d.rationale,x.inbound?.[id]?.text));
  }
  for(const [id,a] of Object.entries(b.manager_advice||{})){
    if(!b.decision_cards?.some(c=>c.id===id)||x.decision_register?.[id]?.events?.length)
      add("advice"+id,a.at,"Progrello",a.summary,"AI Programme Manager",lines(a.next,x.inbound?.[id]?.text));
  }
  for(const [id,m] of Object.entries(x.inbound||{})){
    const h=x.handoffs?.[id];
    if(h){
      const status=h.confirmed_direct?"Confirmed via PO":h.hold||(h.partial_receipt?"Partial reply · check mailbox":h.answered?"Acknowledged":Object.values(h.issues||{})[0]||"Queued");
      const scope=h.decision_state==="approved"?"Decision recorded · notification only":h.restricted?"Status only · authority withheld":"";
      add(id+"route",h.at,"Progrello",[h.recipient,status,scope].filter(Boolean).join(" · "),"Handoff",h.message);
      if(h.answered)add(id+"ack",h.answered,h.recipient,h.summary,"Reply to PO");
      if(h.founder_at&&!h.confirmed_direct&&(!h.answered||h.partial_receipt))add(id+"late",h.founder_at,"Progrello",h.recipient+" has not confirmed receipt. The PO has been alerted.","Delivery overdue",h.message);
    }
    const record=x.decision_register?.[id];
    if(record?.events.length){
      const title=record.label||(record.state==="answered"?"Information request":founderContext({kind:"history",title:"PO",text:m.text}).title);
      add(id,m.at,"PO",title,"Original request",m.text);
      for(const [i,e] of record.events.entries()){
        const label=["conflict","partial","reopened"].includes(e.state)?"Review":"Resolved";
        const proof=x.inbound[e.source||e.evidence];
        const detail=lines(e.origin+" · "+record.ref,proof?.text,e.detail===proof?.text?"":e.detail);
        add(id+"resolution"+i,e.recorded,"Progrello",x.manager_cases?.[id]?.answer||title+" — "+outcomeLabel(e.state)+(e.option?" · "+e.option:""),label,detail);
      }
      continue;
    }
    const card=b.decision_cards?.find(c=>c.id===id);
    if(card){
      if(card.advice){
        add(id,m.at,"PO",m.text,card.routine?"Operational update":"Review");
        add("manager"+id,card.advice.at,"Progrello",card.advice.summary,"AI Programme Manager",card.advice.next);
        continue;
      }
      const brief=founderContext(card);
      add(id,m.at,"PO",brief.context,"Review",m.text);
      continue;
    }
    if(m.recovered||x.channel?.recovered===id){
      add(id,m.at,"PO",m.text.replace(/^Ref [a-f0-9]{12}\s+/i,""),"Recovered · Received "+new Date(m.received).toLocaleTimeString("en-GB",{timeZone:"Europe/London",hour:"2-digit",minute:"2-digit"}));
      continue;
    }
    add(id,m.at,"PO",m.text,({update:"Update",decision:"Reported decision",question:"Question",blocker:"Blocker"})[m.kind],"",m.kind==="update"&&!/^to\s*:/i.test(m.text)&&/\b(sprint|progress|on track|behind)\b/i.test(m.text));

  }
  for(const [id,m] of Object.entries(x.messages||{})){
    if(m.contact_check)add(id+"check",m.answered,"Progrello",m.contact_check.stage,"Coordination");
    for(const [key,f] of Object.entries(m.followups||{})){
      const topic=b.stories?.find(s=>s.id===f.story)?.title||"Sprint follow-up";
      add(id+key,m.answered,"Progrello",named(f.member,topic)+" · "+f.stage,"Coordination");
      if(f.reply)add(id+key+"reply",f.received,f.member,f.reply,"Team reply");
      if(f.summary)add(id+key+"po",f.reported,"PO",f.summary,"Follow-up");
    }
  }
  for(const f of b.review_flow||[]){
    add("flow"+f.revision,f.updated||f.at,"Progrello",named(f.recipient||f.owner,f.title)+" · "+f.stage,
        "Review handover",lines(f.summary,f.findings));
  }
  for(const [id,m] of Object.entries(x.status_requests||{}))
    add(id,m.at,"You",m.text,"Sprint check-in");
  for(const [id,hold] of Object.entries(x.manager_holds||{}).slice(-1))
    add("held"+id,(x.inbound?.[id]||x.status_requests?.[id]).at,"Progrello",hold,"Coordination held","Open Sprint settings → Delegated Authority.");
  for(const [id,c] of Object.entries(x.manager_cases||{})){
    if(c.answer){
      if(!x.decision_register?.[id]?.events?.length)add("answer"+id,c.at,"Progrello",c.answer,"Programme Manager");
      continue;
    }
    const waiting=(c.waiting||[]).map(n=>{
      const detail=c.delivery?.[n]||"";
      return /verification failed|request not sent|not delivered|mismatch|offline|failed|unavailable|sign.in|pairing|retry|rejected|permission|busy/i.test(detail)
        ?named(n,detail):"Awaiting "+n;
    }).join(" · ");
    const coverage=c.kind==="checkin"?String(c.replies?.length||0)+"/"+c.members.length+" fresh replies":"";
    add("follow"+id,c.at,"Progrello",[coverage,c.po_delivery||c.status,waiting,c.deadline&&"Due "+c.deadline].filter(Boolean).join(" · "),
        c.attention?"Overdue":c.risk?"Delivery risk":"Coordination",lines(c.title,...Object.entries(c.delivery||{}).map(([name,state])=>named(name,state))));
  }
  for(const [id,r] of Object.entries(x.consults||{})){
    if(!r.managed)add("ask"+id,r.at,r.availability?"Progrello":"PO",r.question,r.information_for?"Information request":r.preparation?"Preparation":r.handover||r.packet?"Handover":r.review?"Independent review":"Availability");
    if(r.reply)add("reply"+id,r.answered,r.member,r.reply,"Team reply");
  }
  for(const change of x.schedule_changes||[]){
    const title=b.stories.find(s=>s.id===change.story)?.title||"Story";
    add("start"+change.at,change.at,"Progrello",title+" · Start moved from "+change.previous+" to "+change.start,"Schedule",change.reason);
  }
  for(const [id,f] of Object.entries(x.forecasts||{})){
    const title=b.stories.find(s=>s.id===id)?.title||"Story";
    if(f.resolved)add("date"+id,f.resolved,"You",title+" · "+f.resolution,"Schedule decision");
    add("forecast"+id,f.at,"PO",title+" · Planned "+f.planned+" · Forecast "+f.end,"Schedule",f.evidence);
  }
  for(const [id,c] of Object.entries(x.autonomy?.cycles||{})){
    for(const [key,r] of Object.entries(c.results||{}))
      add(id+key,r.at,r.owner,r.summary,r.accepted?"Accepted locally":r.gap?"Changes requested":r.revision?"Correction":"Work update",lines(r.gap,r.accepted,r.evidence,r.tests,r.blocker,r.review));
    if(c.summary)add(id,c.updated||c.at,"PO",c.summary,"Work plan",lines(c.next,c.decision));
  }
  for(const [i,r] of (b.activity||[]).entries()){
    if(/ → (To do|In progress|In review|Done|Deployed to DEV|Deployed to PRD|Blocked)\b/.test(r.event)){
      add("story"+i,r.time,r.actor,r.event,"Story update");
    }
  }
  for(const [day,counts] of Object.entries(b.daily||{})){
    const text=Object.entries(counts).filter(([,n])=>n).map(([state,n])=>n+" "+state.toLowerCase()).join(" · ");
    if(text)items.push({id:"daily"+day,day,who:"Progrello",text,kind:"Daily progress",dayOnly:true});
  }
  return items.sort((a,b)=>(a.day||"").localeCompare(b.day||"")||Number(!!a.dayOnly)-Number(!!b.dayOnly)||(Date.parse(a.at)||0)-(Date.parse(b.at)||0));
}
function sprintHeadline(items,stories,today){
  const status=items.filter(m=>m.progress&&m.day===today).at(-1);
  const scope=stories.filter(s=>s.status!=="Deferred");
  const active=scope.filter(s=>s.status==="In progress");
  const blocked=scope.filter(s=>s.status==="Blocked");
  const focus=active.length?active:scope.filter(s=>s.status==="To do"&&s.start<=today&&s.end>=today);
  let line=status?.text.trim().split(/\n|(?<=[.!?])\s/)[0]||"";
  if(line.length>110)line="";
  if(!line||line.length>110)line="";
  return {text:line||[sprintScopeStats(scope).done+" of "+scope.length+" stories done",active.length+" in progress",blocked.length+" blocked"].join(" · "),
    at:line?status.at:null,focus:focus.slice(0,2).map(s=>s.title).join(" · ")+(focus.length>2?" +"+(focus.length-2):""),
    label:active.length?"In progress":"Planned today"};
}
function sprintScopeModel(stories){
  const groups=new Map(),deferred=[], committed=[];
  for(const s of stories){
    if(s.status==="Deferred"){deferred.push(s);continue}
    committed.push(s);
    const e=s.epic||"",f=s.feature||"";
    if(!groups.has(e))groups.set(e,{rows:[],features:new Map()});
    const group=groups.get(e);
    group.rows.push(s);
    if(!group.features.has(f))group.features.set(f,[]);
    group.features.get(f).push(s);
  }
  const featureCount=[...groups.values()].reduce((n,g)=>n+g.features.size,0);
  return {groups,deferred,committed,featureCount};
}
const deploymentStates=["Deployed to DEV","Deployed to PRD"];
const completedStates=["Done",...deploymentStates];
function sprintScopeStats(rows){
  const counts=new Map();
  for(const row of rows)counts.set(row.status,(counts.get(row.status)||0)+1);
  const done=completedStates.reduce((total,state)=>total+(counts.get(state)||0),0);
  return {counts,done,percent:rows.length?Math.round(done*100/rows.length):null,
    hours:rows.length&&rows.every(s=>Number.isFinite(s.hours))?rows.reduce((n,s)=>n+s.hours,0):null};
}
// Team-local presentation only. Session keys, evidence and form values stay unchanged.
function displayMembers(value,resolve){
  return String(value??"").replace(/\bMembers?\s+\d+(?:(?:,\s*(?:and\s+)?|\s+(?:and|&)\s+|\s*[-–]\s*)\d+)*\b/g,match=>{
    const ids=match.match(/\d+/g);
    if(ids.length===1)return resolve("Member "+ids[0]);
    if(/[-–]/.test(match)){
      if(ids.length!==2||+ids[1]<=+ids[0]||+ids[1]-ids[0]>50)return match;
      const group=Array.from({length:+ids[1]-ids[0]+1},(_,i)=>"Member "+(+ids[0]+i));
      return group.some(k=>resolve(k)===k)?match:group.map(resolve).join(", ");
    }
    return match.replace(/^Members?\s+/,"").replace(/\d+/g,id=>resolve("Member "+id));
  });
}

function teamLabels(team){
  if(typeof team==="string")team=P.teams.find(t=>t.id===team);
  const people=team?.named||[];
  const aliases=new Map(),used=new Set();
  const generated=p=>p.role&&(p.name==="PO"&&p.role==="Product Owner"||
    team.designed&&/^Member \d+$/.test(p.name));
  for(const p of people)if(!generated(p))used.add(p.name.toLowerCase());
  for(const p of people){
    if(!generated(p))continue;
    let label=p.role,index=1;
    while(used.has(label.toLowerCase()))label=p.role+" · "+(++index);
    used.add(label.toLowerCase());
    aliases.set(p.name,label);
  }
  const name=key=>aliases.get(key)??key;
  // Whole keys only, including in saved PO reports. Do not expand PO in ordinary prose.
  const text=value=>displayMembers(value,name).replace(/^PO(?= · )|(?<= · )PO$/g,name);
  const display=value=>esc(text(value));
  const member=key=>aliases.has(key)?esc(name(key)):display(key);
  return {name,text,display,member};
}

function allocationView(board,compose=false){
  if(!board?.stories?.length)return "";
  const {name:labelFor,display,member}=teamLabels(board.team);
  const rows=board.allocation||[],roles=board.role_review?.roles||[],matches=board.support_matches||[];
  const groups=new Map(),leads=new Set();
  const accepted=matches.filter(m=>m.reply?.agreed);
  const supportHours=accepted.reduce((n,m)=>n+m.reply.estimates.reduce((v,e)=>v+e.hours,0),0);
  let count=0,owned=0;
  const helper=(m,i)=>{
    const estimate=m.reply?.estimates?.find(x=>x.index===i);
    return m.reply?.agreed?chip(labelFor(m.member)+" · "+estimate.hours+"h · "+fmtd(estimate.start)+" – "+fmtd(estimate.end),"teal"):
      chip(labelFor(m.member)+" · awaiting agreement","amber");
  };
  board.stories.forEach((s,i)=>{
    if(s.status==="Deferred")return;
    count++;
    const owner=rows.filter(r=>r.name===s.owner);
    const valid=owner.length===1&&owner[0].status!=="Ambiguous"&&s.owner;
    if(valid){owned++;leads.add(s.owner)}
    const feature=F[s.feature]||F[S[s.id]?.feature],epic=E[s.epic]||E[feature?.epic];
    const group=epic?.title||s.epic_title||String(s.epic||"Unmapped").replace(/^EP-\S+\s+/,"");
    if(!groups.has(group))groups.set(group,[]);
    const help=matches.filter(m=>m.indexes.includes(i)&&(m.member||m.attempts.length));
    groups.get(group).push(`<details class="story-owner">
      <summary><span>${esc(s.title)}</span><span class="lead-labels">${chip(valid?labelFor(s.owner):"Needs owner",valid?"teal":"amber")}${help.filter(m=>m.reply?.agreed).map(m=>chip("+ "+labelFor(m.member)+" · "+m.role.split(" (")[0],"slate")).join("")}</span></summary>
      <small>${esc(feature?.title||s.feature_title||"Feature under review")} · ${s.hours??"—"}h ${s.start&&s.end?" · "+esc(fmtd(s.start))+" – "+esc(fmtd(s.end)):""}</small>
      ${help.map(m=>`<div>${esc(m.role)} ${m.member?helper(m,i):chip("No agreement","amber")}</div>`).join("")}
      ${S[s.id]?routeLink("story",s.id,"Story ↗"):""}</details>`);
  });
  const headings=[...groups].map(([name,list])=>`<h4>${esc(name)}</h4>${list.join("")}`).join("");
  const rolesUI=roles.map((r,i)=>{
    const match=matches.find(m=>m.role===r.role&&m.indexes.every(j=>r.work.includes(board.stories[j]?.title)));
    const status=match?.reply?.agreed?"Support agreed":match?.member?"Awaiting reply":match?.attempts.length?"No agreement":r.status==="covered"?"Covered":r.extra?"+"+r.extra+" suggested":"Unconfirmed";
    const names=labelFor(match?.member)||(match?.attempts.length?"No match":"")||r.members.map(labelFor).join(" · ")||"Needs match";
    return `<details class="role-review">
      <summary><b>${esc(r.role)}</b> ${esc(names)} ${chip(status,match?.reply?.agreed||r.status==="covered"?"teal":"amber")}</summary>
      ${[...(match?.attempts||[]),...(match?.reply?[{...match.reply,name:match.member}]:[])].map(a=>`<p>${member(a.name)} · ${display(a.unavailable?"Unavailable":a.agreed?a.basis:a.blockers||a.basis)}</p>${a.agreed&&a.blockers?`<p class="mut">${display(a.blockers)}</p>`:""}`).join("")}
      <p>PO assessment · ${display(r.reason)}</p>
      <ul>${r.work.map(w=>`<li>${esc(w)}</li>`).join("")}</ul>
      <p>Alternative · ${display(r.alternative)}</p>
      ${compose?`<div class="row">${["Discuss","Use existing team",...(r.extra?["Propose addition"]:[])].map(label=>`<button class="pi-button pi-secondary" type="button" data-role-reply="${i}">${label}</button>`).join("")}</div>`:""}</details>`;
  }).join("");
  return `<div class="allocation-wrap">
    <details class="founder-more story-map"><summary>Story owners · ${owned}/${count} ${owned===count?"assigned":"assigned · "+(count-owned)+" missing"}${supportHours?" · +"+supportHours+"h support proposed":""}</summary>
    ${headings}
    ${roles.length?`<details class="founder-more"><summary>Roles & coverage · ${roles.length} roles</summary>${rolesUI}</details>`:""}
    <details class="founder-more"><summary>Team workload · ${leads.size} leads${accepted.length?" + "+accepted.length+" support":""}</summary>
    ${rows.map(r=>{
      const match=matches.find(m=>m.member===r.name);
      const support=match?.reply?.agreed?match.reply:null;
      const hours=support?support.estimates.reduce((a,e)=>a+e.hours,0):board.capacity_forecast?.find(x=>x.name===r.name)?.used??r.assigned;
      const h=support?.available??r.net??r.reply.available,change=!support&&r.net!=null&&r.reply.available!=null&&r.net!==r.reply.available;
      const label=match?(support?"Support agreed":"Awaiting reply"):r.status==="Coordinator"?"PO coordination":r.work.length?r.work.length+" assigned":r.status!=="Enrolled"?r.status:r.reply.unavailable?"Unavailable":r.reply.at?"Unassigned":"No reply";
      return `<details class="session-load"><summary><strong>${member(r.name)}</strong> <span class="mut">${esc(label)}</span> <b>${hours==null?"":hours+" / "}${h==null?"—":h+"h"}</b></summary>
        <p class="mut">${labelFor(r.name)===r.role?"":esc(r.role)+" · "}${esc(r.status)}${r.reply.at?" · "+esc(new Date(r.reply.at).toLocaleString("en-GB",{timeZone:"Europe/London"})):""}</p>
        ${change?`<p class="warn">Survey ${r.reply.available}h · Plan ${r.net}h · Reconcile with PO</p>`:""}
        ${match?`<p>${esc(match.role)}</p>${match.indexes.map(j=>`<p>${esc(board.stories[j].title)} ${helper(match,j)}</p>`).join("")}`:""}
        ${r.work.map(w=>`<p>${esc(w.title)} <b>${w.hours??"—"}h</b> · ${esc(fmtd(w.start))} – ${esc(fmtd(w.end))}</p>`).join("")}
        ${r.reply.basis?`<details><summary>Capacity reply</summary><p>${display(r.reply.basis)}</p><p>${display(r.reply.blockers||"")}</p></details>`:""}
        </details>`;
    }).join("")}
    <small class="mut">Assigned / net hours. A dash means unknown. Unassigned hours are excluded.</small></details></details></div>`;
}

async function showTeamWork(){
  const slot=document.querySelector("[data-team-allocation]");
  if(!slot||!PI_LOCAL)return;
  const team=slot.dataset.teamAllocation;
  try{
    const data=await piRequest("sprints?team="+encodeURIComponent(team));
    if(!slot.isConnected)return;
    const today=calendarToday();
    const board=data.boards.find(b=>b.plan&&b.phase==="started"&&b.start<=today&&today<=b.end)||
      data.boards.filter(b=>b.plan&&b.phase==="review"&&b.end>=today).sort((a,b)=>a.start.localeCompare(b.start))[0];
    if(!board)return;
    const caption=board.phase==="review"?"Proposed":"In progress";
    slot.innerHTML=`<div class="section-title"><b>${esc(board.name)} · ${caption}</b>${routeLink("sprints",team,"Review →")}</div>`+allocationView(board);
    const header=document.querySelector(".team-performance .section-title");
    if(header)header.innerHTML=`<h2>${esc(board.name)}</h2><small>${esc(fmtd(board.start))} – ${esc(fmtd(board.end))}</small>`;
    const goal=document.querySelector(".team-performance .team-goal");
    if(goal)goal.innerHTML=`<small class="mut">${caption} · Sprint goal</small><br><strong>${teamLabels(team).display(board.plan.goal)}</strong>`;
    for(const node of document.querySelectorAll("[data-allocation-name]")){
      const r=board.allocation?.find(x=>x.name===node.dataset.allocationName);
      if(!r)continue;
      const help=board.support_matches?.find(m=>m.member===r.name);
      node.textContent=help?(help.reply?.agreed?help.role:"Support proposed"):r.work.length?`${board.capacity_forecast?.find(x=>x.name===r.name)?.used??r.assigned} / ${r.net??"?"}h`:r.status==="Enrolled"?(r.reply.at?"Unassigned":"No reply"):r.status;
    }
  }catch{if(slot.isConnected)slot.textContent="Sprint allocation unavailable";}
}
function decisionText(item,choice,index){
  const title=item.title.replace(/\s+/g," ").trim();
  const proposal=item.recommendation?.replace(/\s+/g," ").trim();
  const subject=proposal?title+" • PO proposes — "+proposal:title;
  const action={
    approve:proposal?"Accept the PO recommendation for planning":"Approve for planning only",
    recommend:"Recommend the best option and explain why",
    reject:proposal?"Reject the PO recommendation and propose an alternative":"Reject this option and propose an alternative",
    discuss:"Discuss the trade-offs with me before changing scope"
  }[choice];
  return (index+1)+". "+action+" — "+subject;
}

const decisionIntro="Apply approved planning decisions and report the impact. Raise only new questions. Keep other items open. No execution or release permissions are granted.";
function changeDecisionDraft(value,oldLine,newLine,last){
  const lines=value.split("\n");
  const pos=oldLine?lines.findIndex(line=>line===oldLine||line.startsWith(oldLine+" ")): -1;
  if(pos>=0){
    const suffix=lines[pos].slice(oldLine.length);
    if(newLine||suffix.trim())lines[pos]=(newLine+suffix).trim();
    else lines.splice(pos,1);
  }else if(newLine){
    if(!lines.includes(decisionIntro))lines.push(decisionIntro);
    lines.push(newLine);
  }
  if(last&&lines.includes(decisionIntro))lines.splice(lines.indexOf(decisionIntro),1);
  return lines.join("\n").replace(/^\n+|\n+$/g,"");
}

// Templates are generated for the selected proposal only. Never submit on selection.
function sprintSuggestions(brief,board){
  const window=board||brief.draft?.window;
  const name=window?[window.name,window.start||window.id,window.end].filter(Boolean):[];
  const context=name.length?name[0]+" ("+name.slice(1).join(" – ")+")":"the requested sprint";
  const issues=(board?.alignment?.rows||[]).filter(r=>r.gaps.length);
  const names=new Map((board?.stories||[]).map(r=>[r.id,r.title]));
  const holds=board?.holds||[];
  const overload=Object.entries(board?.follow_up?.changes||{}).filter(([n,h])=>Number.isFinite(h)&&board.plan.members[n].assigned>h);
  const limits=overload.map(([n,h])=>n+" has "+h+"h available for "+board.plan.members[n].assigned+"h of work.").join(" ");
  const proposal=board?.follow_up?.proposal;
  const choices=[
    ["Resolve all issues","Resolve all outstanding sprint alignment and definition issues. Verify all ten readiness checks with the team and report evidence or gaps, including PI objectives, INVEST, enablers, net hours, dependencies, measurable goals, story-point capacity, done criteria, confidence votes and environments, board and ceremonies. Reconcile the roadmap and milestone discrepancies, correct the acceptance criteria, and consult the relevant engineers if estimates change. Return a revised sprint for approval, highlighting any outstanding decisions that require my involvement.",issues,holds],
    ["Check strategy & backlog","Trace every scoped story through its feature and epic to a strategic theme and the portfolio goal. Compare the sprint with the approved backlog. Flag scope creep, missing links and duplicates. Propose deferrals for work outside the agreed scope.",issues.filter(r=>!r.linked||!r.strategy||r.gaps.includes("PO scope review"))],
    ["Reconcile roadmap","Check every story against the current milestone or release. Verify stale dates, identify missing links and explain any slippage. Recommend revised sequencing or deferral where needed. Keep unconfirmed targets clearly marked.",issues.filter(r=>r.gaps.some(g=>/target|roadmap/i.test(g)))],
    ["Rewrite definitions","Give each epic a measurable outcome and each feature a benefit and acceptance criteria. Write every story as “As a …, I want … so that …” with testable Given, When and Then criteria. Resolve discrepancies with the original backlog and flag any change to the agreed outcome.",issues.filter(r=>!r.quality||r.gaps.includes("PO scope review"))],
    [limits?"Rebalance scope":"Recheck capacity",limits&&proposal?limits+" Revise the draft with this PO proposal for my review: "+proposal+" Confirm the new scope and estimates with owners. Retain all other acceptance and approval requirements. No execution.":limits?limits+" Propose the smallest feasible scope reduction or reassignment. Preserve founder-mandated work and obtain explicit agreement from every affected owner. Show the trade-off before approval.":"Ask the assigned engineers to confirm effort, existing commitments, net available hours, owners and dates. Recalculate capacity per person and check dependencies. Identify any overload and propose a feasible scope."],
    ["Review deferred work","Review the deferred backlog against sprint priorities and available capacity. Explain what can be brought forward, what would have to move out and the impact on milestones. Preserve existing commitments until the trade-offs are approved."],
    ["Resolve blockers","Work with the team to resolve outstanding blockers and dependencies. Identify an owner, next action and target date for each remaining issue. Keep unresolved kickoff conditions visible.",[],holds],
    ["What if we add QA?","Compare the current plan with adding one QA engineer. Identify the tests and hours they could own, what dependencies would remain, and the likely effect on dates. Propose an alternative using the existing team. Do not enrol or start a session."],
    ["What if we add a developer?","Compare the current plan with adding one developer. Identify the work that can run in parallel, handovers, hours, dependencies and likely effect on dates. Do not enrol or start a session."],
    ["Review sprint roles","Assess the roles needed for each story. Compare the Teams roster with net capacity and availability. Recommend additional QA, development or specialist sessions only where justified. Give the number, work, timing, constraints and a redistribution alternative. Do not enrol or start agents."],
    ["Founder decisions","Separate decisions you can make with the team from those that need my approval. For each founder decision, give one recommendation, the alternatives, the deadline and the impact of waiting.",issues,holds]
  ];
  return choices.map(([label,task,rows=[],conditions=[]],i)=>{
    const first=task+"\n\nReview "+context+".";
    const last=(i?" Consult the relevant engineers if estimates change. Return a revised sprint for approval and highlight decisions that need my input.":"")+" Do not start work or assume approval.";
    const evidence=rows.map(r=>"• "+r.id+" — "+(names.get(r.id)||"Story")+" — "+r.gaps.join(", "))
      .concat(conditions.map(h=>"• "+h));
    let text=first;
    if(evidence.length){
      text+="\n\nReview notes from this proposal (reference only)\n";
      for(const [idx,line] of evidence.entries()){
        if(text.length+line.length+last.length+110>3000){
          text+="Plus "+(evidence.length-idx)+" further items. Review the full proposal.\n";
          break;
        }
        text+=line+"\n";
      }
    }
    return {label,text:(text+"\n"+last.trim()).trim()};
  });
}

// A founder message follows the brief across draft, estimation and review.
// Only retry an explicit pre-write version rejection, never a transport error.
async function sendPlanningUpdate(request,id,body,expectedStart,connected){
  const endpoint="sprints?team="+encodeURIComponent(body.team);
  for(let attempt=0;attempt<2;attempt++){
    const latest=await request(endpoint);
    const brief=latest.briefs.find(b=>b.id===id&&b.team===body.team);
    if(!brief)throw Error("This sprint request is no longer available.");
    const board=latest.boards.find(b=>b.id===brief.board);
    if(brief.board&&(!board||board.phase!=="review"||board.brief_id!==id||board.team!==body.team))
      throw Error("This sprint is no longer in planning. Your update was not sent.");
    const start=board?.start||brief.draft?.window?.id||brief.requested_start;
    if(expectedStart&&start&&expectedStart!==start)
      throw Error("The sprint dates changed. Review the new dates before sending.");
    if(!connected())throw Error("Planning view closed.");
    const update=board?{action:"revise",board:board.id,version:board.version}:
      {action:"reply_brief",brief_id:id,version:brief.version};
    try{
      return await request(endpoint,{team:body.team,note:body.note,...update});
    }catch(error){
      if(attempt||!["This plan changed. Refresh before reviewing.","The proposal changed. Review it again.",
        "The PO has already returned the sprint plan.","Item unavailable. Refresh the board."].includes(error.message))throw error;
    }
  }
}

// A proposal and its eventual board share one calendar slot. Keep both URLs usable.
function sprintTabs(data,requested,today,readiness=()=>({})){
  const slots=new Map(),aliases=new Map(),older=[];
  function add(board,brief){
    const period=board||brief.sprint||brief.draft?.window;
    const id=board?.id||brief.id;
    const end=period?.end;
    const key=end||id;
    let tab=slots.get(key);
    if(!tab){
      const state=brief?.planning?.state;
      const check=board?.phase==="review"&&brief?readiness(board,brief):{};
      const status=board?.phase==="completed"?"Completed":
        end&&end<today?"Ended":board?.phase==="started"?"Active":
        check.ready?"Ready to start":check.approvable?"Awaiting approval":
        state==="decision"?"Decision needed":state==="paused"?"Paused":
        state==="blocked"?"Blocked":state==="ended"?"Stopped":
        state==="running"?"Planning":board?"In review":"Draft";
      const priority=status==="Active"?0:status==="Ended"||status==="Completed"?3:
        period&&((period.calendar_start||period.start||period.id)<=today)&&end>=today?1:2;
      tab={id,board,brief,period,end,status,priority,name:period?.name||"Unscheduled"};
      slots.set(key,tab);
    }else if(brief)older.push(brief);
    for(const alias of [id,brief?.id,board?.brief_id])if(alias)aliases.set(alias,tab);
  }
  for(const board of data.boards){
    add(board,data.briefs.find(b=>b.id===board.brief_id||b.board===board.id));
  }
  for(const b of data.briefs){
    if(aliases.has(b.id))continue;
    if(!b.sprint&&!b.draft?.window&&!b.planning){older.push(b);continue}
    add(null,b);
  }
  const tabs=[...slots.values()].sort((a,b)=>a.priority-b.priority||
    (a.priority===3?-1:1)*(a.end||"9999").localeCompare(b.end||"9999"));
  return {tabs,selected:aliases.get(requested)||tabs[0],older};
}

function sprints(){
  if(!PI_LOCAL) return '<h1>Sprints</h1>Open the local Progrello planner to use Sprints.';
  const [, ,key,requested]=location.hash.split('/');
  const team=P.teams.find(t=>t.id===key)||P.teams[0];
  if(!team)return '<h1>Sprints</h1><a href="#/teams">Create or restore a team</a>';
  if(requested&&location.hash.endsWith("/settings/authority"))return authorityPage(team,requested);
  queueMicrotask(()=>sprintWorkspace(team,requested));
  return `<div class="section-title"><h1>Sprints</h1><div class="team-switch">${P.teams.map(t=>`<a href="#/sprints/${t.id}" ${team===t?'aria-current="true"':''}>${esc(t.name)}</a>`).join("")}</div></div>
  <section class="sp" id="workspace"><div id="spError" role="alert"></div><div id="spView">Loading team…</div></section>`;
}

const sprintProgressQuestion="How are we tracking against the sprint goal? Summarise progress, delays and the next action.";
function progressPending(board){
  return Object.values(board?.execution?.messages||{}).some(m=>m.note===sprintProgressQuestion&&!m.reply&&!m.isolated&&
    !Object.values(m.issues||{}).some(issue=>/exhausted|declined/i.test(issue)));
}
function mentionChoices(team,value,caret){
  const prefix=value.slice(0,caret);
  const token=prefix.match(/(?:^|[\s(,])@([^@,\n!?;:]{0,80})$/u);
  if(!token)return null;
  const labels=teamLabels(team),query=token[1].toLowerCase();
  const people=(team.named||[]).filter(p=>p.name).map(p=>({
    name:labels.name(p.name),role:p.role||"",key:p.name
  })).filter(p=>[p.name,p.role].some(s=>s.toLowerCase().includes(query)));
  return {start:caret-token[1].length-1,end:caret,people};
}
function sprintWorkspace(team,requested){
  const root=$("#workspace");
  if(!root)return;
  let data, busy=false, timer, askingProgress=false;
  const {name:labelFor,text:teamText,display,member}=teamLabels(team);
  const scopeTitles=new Map();
  const backlogLink=(id,label)=>scopeTitles.has(id)?`<a href="#/backlog">${esc(label)}</a>`:routeLink("story",id,label);
  const base="#/sprints/"+team.id;
  const dateLabel=d=>new Date(d+"T12:00:00").toLocaleDateString("en-GB",{day:"numeric",month:"short",year:"numeric"});
  const range=b=>esc(b.name)+" · "+dateLabel(b.calendar_start||b.start||b.id)+" – "+dateLabel(b.end)+
    (b.work_start&&b.work_start>b.calendar_start?" · Capacity from "+dateLabel(b.work_start):"");
  const states=["To do","In progress","Blocked","In review",...completedStates];
  const bar=(n,total)=>`<progress max="${total||1}" value="${n}"></progress>`;
  const sum=(arr,k)=>arr.reduce((a,b)=>a+b[k],0);
  const btn=(label,action,secondary=false)=>`<button class="pi-button ${secondary?"pi-secondary":""}" name="action" value="${action}">${label}</button>`;
  function connection(){
    const o=data.owner;
    return `<aside class="spbox"><small>Product owner</small><h2>${member(o?.name||"No PO connected")}</h2>
      <div data-po-health="${esc(team.id)}"></div>
      <p class="mut">${o?.run?"Planning requests go to this team’s PI inbox.": "The team’s PO bot checks its inbox for sprint requests."}</p>
      ${o?.run?`<a href="#/teams/${team.id}/pi">Open PI Planning →</a>`:`<details><summary>${o?"Replace sprint PO key":"Connect sprint PO"}</summary>
      <form data-sp><label>PO name<input name="name" required maxlength="100" value="${esc(o?.name)}"></label>
      ${o?"<p>The previous sprint key will stop working.</p>":""}${btn("Create private key","connect",true)}</form></details>`}</aside>`;
  }
  const field=(key,value)=>`<input type="hidden" name="${key}" value="${esc(value)}">`;
  const short=(value,n=125)=>{const text=teamText(value);return esc(text.length>n?text.slice(0,n).replace(/\s+\S*$/,"")+"…":text)};
  function alignmentMetrics(board){
    const a=board?.alignment||{},rows=a.rows||[];
    return [
      ["Strategy",rows.filter(r=>r.strategy).length],
      ["Backlog",rows.filter(r=>r.linked).length],
      ["Roadmap",rows.filter(r=>r.roadmap_ok).length],
      ["PO review",a.current&&!board.definition_request?rows.filter(r=>r.quality&&!r.gaps.includes("PO scope review")).length:null]
    ];
  }
  function sprintReadiness(board,brief,today=new Date().toLocaleDateString("sv-SE",{timeZone:"Europe/London"})){
    const names=["Refined backlog","Definition of Ready","Enablers & runway","Net capacity","Dependencies","Sprint goals","Story-point load","Definition of Done","Confidence vote","Environments & board"];
    const updating=!!(board?.definition_request||board?.readiness?.updating||board?.resolution_report?.reviewing&&board?.follow_up?.busy);
    const previous=updating&&board?.readiness?.previous_checks;
    const checks=previous||board?.readiness?.checks||brief?.readiness?.checks||names.map(label=>({label,status:"pending",reason:"Awaiting the team plan and PO evidence."}));
    const passed=checks.filter(c=>c.status==="pass").length;
    const expired=!!board&&board.end<today;
    const waived=checks.filter(c=>c.status==="exception").length;
    const complete=!updating&&checks.length===10&&passed+waived===10&&board?.readiness?.passed===true&&!board?.follow_up?.busy;
    const approvable=!!(board?.kickoff_policy?.eligible&&!updating&&!board.follow_up?.busy&&!brief?.saved_update&&brief?.planning?.state!=='running'&&!Object.values(board.planning_answers||{}).some(r=>!r.impact)&&!brief?.planning?.clarify?.length&&!brief?.planning?.decisions?.length&&board.phase==="review"&&board.plan&&!expired);
    const ready=approvable&&["goal","scope","capacity"].every(k=>board.approvals?.[k]);
    return {checks,passed,waived,approvable,updating,score:updating&&!previous?null:Math.round(100*passed/Math.max(1,checks.length-waived)),ready,expired,complete};
  }
  function resolverReport(board){
    const r=board?.resolution_report;
    if(!r?.checked)return "";
    const mapped=r.rows.filter(x=>x.coordinated).length;
    return `<details class="founder-more"><summary>Dependency review · ${mapped}/${r.rows.length} coordinated${r.reviewing?" · Updating":""}</summary>
      <p class="mut">${esc(londonTime(r.checked))} London · ${r.source_count} verified references · GitHub ${esc(r.repositories)}</p>
      ${(r.tests||[]).map(t=>`<p>${esc(board.stories.find(s=>s.id===t.story)?.title||"Test evidence")} · ${t.unavailable?"Report unavailable":t.passed+"/"+t.total+" tests passed · "+(t.case_passed?"Selected test passed":"Selected test unverified")}</p>`).join("")}
      ${(board.capacity_audit||[]).slice(-3).map(c=>`<p>${member(c.member)} · ${c.before}h → ${c.after}h available</p>`).join("")}
      ${r.rows.map(x=>`<details class="scope-group"><summary>${esc(x.title)} ${chip(x.coordinated?"Coordinated":"Open",x.coordinated?"teal":"amber")}</summary>
      <p>${member(x.owner||"Unassigned")} · ${display(readable(x.dependency||"Awaiting owner evidence"))}</p>
      ${x.sequence?`<p class="mut">${display(readable(x.sequence))}</p>`:""}</details>`).join("")}
      </details>`;
  }
  function storyReview(checks){
    const rows=checks.find(c=>c.id==="dor")?.assessments;
    if(!rows?.length)return "";
    const count=state=>rows.filter(x=>x.state===state).length;
    return `<details class="founder-more"><summary>Story readiness · ${count("ready")} ready · ${count("managed")} managed · ${count("blocked")} blocked</summary>
    ${rows.map(r=>`<details class="scope-group"><summary>${esc(r.title)} ${chip({ready:"Ready",managed:"Managed risk",blocked:"Blocked"}[r.state],r.state==="ready"?"teal":r.state==="blocked"?"red":"amber")}</summary>
    <p>${member(r.owner||"Unassigned")} · ${display(readable(r.reason))}</p>
    ${r.mitigation?`<p>${display(r.checkpoint)} · ${display(readable(r.mitigation))}</p>`:""}</details>`).join("")}</details>`;
  }
  function readinessCard({checks,score,updating,ready,expired,passed,waived,approvable},board){
    const follow=board?.follow_up;
    return `<section class="spbox founder-card score-card">
      <div class="section-title"><h2>Sprint readiness</h2>${chip(expired?"Sprint ended":updating?"Updating…":ready?"Ready to start":approvable?"Ready for approval":passed+" / "+(10-waived)+" passed",approvable?"teal":"amber")}</div>
      <div class="score-body">
        <div class="score-ring" style="--score:${score??0}%" role="img" aria-label="${score==null?'Awaiting review':'Sprint readiness '+score+' out of 100'}">
          <div><strong>${score??"—"}</strong><span>${updating?(score==null?"In review":"Last review"):"out of 100"}</span></div>
        </div>
        <ul>${checks.map(c=>`<li class="${esc(c.status)}"><span>${esc(c.label)}</span><b>${c.status==="pass"?"Passed":c.status==="fail"?"Failed":c.status==="exception"?"Exception":c.status==="undone"?"Undone":"Pending"}</b></li>`).join("")}</ul>
      </div>
      ${follow&&!approvable&&!expired?`<div class="follow-line">${display(follow.status)}${follow.due?" · "+esc(new Date(follow.due).toLocaleString("en-GB",{dateStyle:"medium",timeStyle:"short",timeZone:"Europe/London"})):""}</div>`:""}
      ${board?.kickoff_policy?`<small>${passed} / ${checks.length-waived} passed · ${board.kickoff_policy.minimum}% minimum</small>`:""}
      ${storyReview(checks)}
      ${resolverReport(board)}
      <details class="founder-more"><summary>Evidence & scoring</summary>
        ${(board?.pull_requests||[]).map(pr=>{
          const failed=(pr.checks||[]).filter(c=>["failure","timed_out","cancelled","action_required"].includes(c.conclusion));
          const status=pr.stale?"Stale":pr.merged?"Merged":pr.state==="open"?"Open":"Closed";
          const story=board.stories.find(s=>s.id===pr.story);
          return `<details><summary>${esc(story?.title||"Pull request")} · ${esc(status)}${failed.length?" · "+failed.length+" checks need attention":""}</summary>
            <p>${esc(pr.repo)} #${esc(String(pr.number))} · ${esc(londonTime(pr.checked))}</p>
            <p>${pr.checks?pr.checks.map(c=>esc(c.name)+" · "+esc(c.conclusion||c.status)).join("<br>"):"Check results unavailable"}</p></details>`;
        }).join("")}
        ${follow?.legacy.length?`<p>Estimate-only connector · ${esc(follow.legacy.map(labelFor).join(", "))}. Update the engineering connector to collect votes and agreement.</p>`:""}
        ${follow?.missing.length?`<p>Connection needed · ${esc(follow.missing.map(labelFor).join(", "))}</p>`:""}
        ${board?.readiness?.exception&&!follow?.busy&&!Object.keys(board.approvals||{}).length?`<form data-sp>${field("board",board.id)}${btn("Reinstate PI mapping","pi_exception",true)}</form>`:""}
        <p>Score = passed checks ÷ applicable checks. Approved exceptions are listed separately. Approval opens at ${board?.kickoff_policy?.minimum??75}%. Starting requires all three approvals.</p>
        ${checks.map(c=>`<details><summary>${esc(c.label)}</summary>${c.owner?`<p><b>${member(c.owner)}</b> · ${display(c.step)}</p>`:""}<p>${display(readable(c.reason))}</p>${c.rule&&c.rule!==c.reason?`<p class="mut">${display(c.rule)}</p>`:""}</details>`).join("")}
        ${board&&checks.some(c=>c.id==="goals"&&c.reason.startsWith("No published PI objectives"))?`<form data-sp>${field("board",board.id)}${btn("Mark PI planning undone","pi_undone",true)}</form>`:""}
      </details></section>`;
  }
  function alignmentPanel(board){
    const a=board.alignment,rows=a.rows,n=rows.length;
    const docs=a.current?board.definitions.answer:null;
    const gaps=rows.filter(r=>r.gaps.length);
    const themes=[...new Set(rows.flatMap(r=>r.themes))];
    const metrics=alignmentMetrics(board);
    return `<section class="align-panel">
      <div class="readiness">${metrics.map(([title,count])=>{
        const status=count===null?"pending":count===n?"clear":"attention";
        const value=count===null?"Pending":count===n?count+"/"+n:(n-count)+" to check";
        return `<span class="${status}">${title} <b>${value}</b></span>`;
      }).join("")}</div>
      <details class="alignment-details"><summary>View details</summary>
      <div class="align-themes">${themes.map(t=>`<span>${esc(t)} · ${rows.filter(r=>r.themes.includes(t)).length}</span>`).join("")}<a href="#/strategy">Strategy ↗</a></div>
      <div class="section-title"><h3>Roadmap contribution</h3><a href="#/roadmap">Roadmap ↗</a></div>
      ${a.targets.map(t=>{const p=t.progress||{},known=Number.isInteger(p.delivered)&&p.total>0;
        return `<div class="align-target"><div>${routeLink("roadmap",t.id,t.name)}<small>${t.count} in sprint</small></div>
        <div>${known?bar(p.delivered,p.total):""}<small>${known?p.delivered+" / "+p.total+" delivered":"Progress unknown"}</small></div>
        <div>${chip(t.late?t.late+" after "+dateLabel(t.end)+(t.stale?" · stale":""):t.stale?"Stale target":t.end?"Target "+dateLabel(t.end):"No target date",t.late||t.stale?"amber":"slate")}</div></div>`}).join("")}
      <p class="mut sm">Portfolio snapshot ${esc(a.generated?.slice(0,10)||"undated")} · Vision ${esc(a.vision||"unconfirmed")} · Delivery counts cover the full roadmap item.</p>
      ${gaps.map(r=>`<details class="scope-group"><summary>${esc(S[r.id]?.title||scopeTitles.get(r.id)||r.id)}</summary><p>${display(r.gaps.join(" · "))}</p><p>${display(readable(docs?.stories[r.id]?.reason||"Definition review needed."))}</p>${backlogLink(r.id,"Backlog ↗")}</details>`).join("")}
      ${Object.entries(docs?.epics||{}).filter(([id,d])=>/proposed|not approved/i.test(d.success)).map(([id,d])=>`<details class="scope-group"><summary>${esc(E[id]?.title||scopeTitles.get(id)||"Epic under review")} · Proposed success measure</summary><p>${display(readable(d.success))}</p></details>`).join("")}
      <details class="scope-group"><summary>Trace all stories · ${n}</summary>${rows.map(r=>`<p>${backlogLink(r.id,S[r.id]?.title||scopeTitles.get(r.id)||r.id)}<br>${esc(r.themes.join(", ")||"No theme")} → ${esc(r.targets.join(", ")||"Unmapped")}</p>`).join("")}</details>
      </details>
    </section>`;
  }
  const londonTime=value=>value?new Date(value).toLocaleString("en-GB",{timeZone:"Europe/London",hour:"2-digit",minute:"2-digit"}):"";
  const workNames={readiness:"sprint readiness",verify:"dependencies and estimates",brief:"the revision",route:"story assignments",estimate:"estimates",consolidate:"the sprint plan",definitions:"the alignment review"};
  function conversation(brief,board){
    return `<div class="change-thread" data-thread="${esc(brief.id)}" data-review="${esc(board?.id||"")}">
      <ol role="log" aria-label="Current conversation" data-messages></ol>
      <div data-live role="status" class="mut sm"></div>
    </div>`;
  }
  function chatEntry(m){
    const text=readable(m.text||m.goal||"").trim();
    const label=m.kind==="decision_reply"?"PO · Decision review":m.kind==="founder"?"You":m.kind==="draft"?"PO · Draft":m.kind==="plan"?"PO · Sprint plan":"PO";
    const summary=m.kind==="draft"&&m.goal?readable(m.goal):text;
    const body=text.length>150||text!==summary
      ?`<details><summary>${short(summary,140)}</summary><p>${display(text)}</p></details>`
      :`<p>${display(text)}</p>`;
    const stamp=m.at?new Date(m.at).toLocaleString("en-GB",{timeZone:"Europe/London",day:"numeric",month:"short",hour:"2-digit",minute:"2-digit"}):"";
    return `<li class="change-message ${m.kind==="founder"?"founder":"reply"}"><div class="change-byline"><b>${member(label)}</b> ${esc(stamp)}</div>${body}</li>`;
  }
  function restoreChat(thread,brief){
    const messages=brief.conversation||[];
    const list=thread.querySelector("[data-messages]");
    const signature=JSON.stringify(messages);
    if(list._rendered===signature)return;
    list._rendered=signature;
    const split=Math.max(0,messages.findLastIndex(m=>m.kind==="founder"),messages.length-2);
    const history=split?`<li class="chat-history"><details><summary>Earlier messages · ${split}</summary>
      <ol>${messages.slice(0,split).map(chatEntry).join("")}</ol></details></li>`:"";
    list.innerHTML=history+messages.slice(split).map(chatEntry).join("");
    list.scrollTop=0;
  }
  async function updateProgress(){
    if(!root.isConnected||!root.querySelector("[data-thread]"))return;
    try{
      const snapshot=data;
      const result=await piRequest("connections?team="+encodeURIComponent(team.id));
      if(data!==snapshot)return;
      const latest=data;
      for(const thread of root.querySelectorAll("[data-thread]")){
        const brief=latest.briefs.find(b=>b.id===thread.dataset.thread);
        if(!brief)continue;
        const refs=[brief.id,brief.board].filter(Boolean);
        const jobs=result.queue.filter(job=>refs.includes(job.ref));
        const active=jobs.find(job=>job.status==="Failed")||jobs.find(job=>job.status==="In flight")||jobs[0];
        let status="";
        if(active){
          const who=active.name==="PO"?"the "+labelFor("PO"):active.name;
          const statuses={
            "In flight":active.kind==="brief"?"Asking the PO…":"Checking "+(workNames[active.kind]||"the plan")+" with "+who+"…",
            "Queued":"Queued for "+who+"…",
            "Retry scheduled":"Retrying at "+londonTime(active.next)+".",
            "Waiting for connector":"Waiting for a connection to "+who+".",
            "Failed":"Delivery to "+who+" failed.",
            "Paused":"Delivery to "+who+" is paused."
          };
          status=statuses[active.status]||active.status;
          if(active.problem&&["Failed","Retry scheduled"].includes(active.status))status+=" "+active.problem;
          if(active.status==="Failed")status+=" Automatic attempts stopped. Check agent connections.";
        }else if(brief.planning?.state!=="running")status=brief.saved_update?"Saved for the next planning session.":brief.planning?.message||"";
        else if(brief.needs_followup)status="Waiting for the PO…";
        else if(brief.blockers?.length){
          const board=latest.boards.find(b=>b.id===brief.board);
          const count=founderDecisions(board).length+Number(!!board?.pi_undone&&!board?.readiness?.exception&&board?.readiness?.checks.some(c=>c.status==="undone"));
          status=board?(count?count+" founder decision"+(count===1?"":"s")+" pending. See Your decisions.":"Team evidence pending. See Open checks."):
            brief.waiting?"Planning paused. See Open checks.":"Waiting for team input.";
        }
        const live=thread.querySelector("[data-live]");
        live.textContent=teamText(status);
        if(active&&["Failed","Paused","Waiting for connector"].includes(active.status)){
          const link=document.createElement("a");
          link.href="#/settings/connections/"+encodeURIComponent(team.id);
          link.textContent=" Review connection ↗";
          live.append(link);
        }
      }
    }catch{
      for(const live of root.querySelectorAll("[data-live]"))live.textContent="Reconnecting…";
    }
  }
  let progressTimer,progressGeneration=0;
  async function pollProgress(generation){
    await updateProgress();
    if(root.isConnected&&generation===progressGeneration)progressTimer=setTimeout(()=>pollProgress(generation),5000);
  }

  function readable(text){
    return String(text??"").replace(/\b(?:EP|FT|ST)-[\w-]+\b/gi,id=>
      E[id.toUpperCase()]?.title||F[id]?.title||S[id]?.title||"unlinked item");
  }
  function founderDecisions(board){
    const decisions=[];
    for(const note of board?.holds||[]){
      if(Object.values(board.planning_answers||{}).some(r=>r.hold===note))continue;
      const owners=note.match(/\bowners?\s*:\s*([^.]+)/i);
      if(!/\bfounder\b/i.test(owners?.[1]||"")&&!/\(founder(?: or PO)?\)|^founder\b/i.test(note))continue;
      let title=note.split(/\bowners?\s*:/i)[0].trim();
      const due=note.match(/(?:before|by) \d+ [a-z]{3,}/i)?.[0];
      const story=board.stories[Number(note.match(/\bindex (\d+)/i)?.[1])];
      if(/test accounts/i.test(title)){
        const services=title.replace(/^.*?, plus /i,"for ").match(/(?:plus |and |for )([A-Za-z0-9, &-]{2,64}) test accounts/i)?.[1];
        title=services?"Authorise tests and provide "+services+" test accounts":"Authorise testing and provide test accounts";
      }else if(/merge approval for every story/i.test(title)){
        title="Approve each merge before DevOps deploys";
      }else if(/prod date/i.test(title)){
        title="Agree the production date and rehearsal"+(story?" for "+story.title.toLowerCase():"");
      }
      if(story&&/^index \d+:/i.test(title)){
        const issue=title.replace(/^index \d+:\s*/i,"");
        title=/whether it stays/i.test(issue)?"Keep this story in the sprint? "+story.title:
          /rehearsal/i.test(issue)?"Authorise the development rehearsal for "+story.title:issue+" · "+story.title;
      }
      decisions.push({source:{hold:note},hold:note,title:readable(title),due,note:readable(note),keep:story&&/whether it stays in sprint/i.test(note)?story.id:null});
    }
    for(const [name,h] of Object.entries(board?.follow_up?.changes||{})){
      const m=board.plan.members[name];
      if(Number.isFinite(h)&&m.assigned>h)decisions.push({source:{capacity:name},capacity:true,recommendation:board.follow_up.proposal,title:name+" · "+(m.assigned-h)+"h over capacity",note:(board.follow_up.proposal?"PO proposal · "+board.follow_up.proposal+" ":"Review scope or priority with the PO. ")+"Choose Rebalance scope below to prepare a request."});
    }
    return decisions;
  }
  function scopeOverview(groups,docs,total){
    return [...groups].map(([title,items])=>{
      const stories=[...items.values()].flat();
      const epic=E[stories[0].epic]||E[F[stories[0].feature]?.epic];
      const outcome=docs?.epics[epic?.id]?.outcome||epic?.outcome||[...items.keys()].join(" · ");
      const description=readable(outcome).split(/[:,](?= |$)/)[0];
      return `<div class="scope-line"><strong>${display(readable(title))}</strong>
        <span>${stories.length} ${stories.length===1?"story":"stories"}</span>
        <div class="scope-meter" aria-hidden="true"><i style="width:${100*stories.length/total}%"></i></div>
        <div class="mut">${short(description,115)}</div></div>`;
    }).join("");
  }
  function planningControls(b,board){
    const q=b.planning||{},active=q.state==="running",paused=q.state==="paused";
    const other=data.briefs.some(x=>x.id!==b.id&&x.planning?.state==="running");
    const labels={running:"Planning live",paused:"Planning paused",decision:"Decision needed",blocked:"Planning blocked",ended:"Planning ended",ready:"Ready for approval"};
    const title=b.saved_update?"Update saved":q.watch?"Auto follow-up":labels[q.state]||"Sprint planning";
    const disabled=board&&(Object.keys(board.approvals||{}).length||sprintReadiness(board,b).expired);
    const actions=active?btn("Pause","pause_planning",true)+btn("End session","end_planning",true):
      other?"Another sprint is in planning":paused?btn("Resume planning","resume_planning")+btn("End session","end_planning",true):
      disabled||q.state==="ready"&&!b.saved_update?"":board?.plan&&!b.saved_update?btn("Resolve readiness blockers","resolve_blockers")+(board.readiness?btn("Verify engineering","verify_engineering",true):"")+btn("Kick off sprint planning","start_planning",true):btn("Kick off sprint planning","start_planning");
    const note=active?q.message:paused||q.state==="ended"?q.message:
      disabled?"Review sprint dates and approvals":q.state==="ready"&&!b.saved_update?"Awaiting your approval":
      (q.state==="blocked"||q.watch)&&!b.saved_update?q.message:"Uses Claude for planning only. You control delivery.";
    return `<section class="spbox session-bar ${active?"is-live":""}" data-session="${esc(b.id)}">
      <div><b>${esc(title)}</b>${q.turns?`<small> · ${q.turns} requests</small>`:""}
      <div class="mut sm" role="status">${display(note)}</div></div>
      <form data-sp>${field("brief_id",b.id)}${field("session_version",String(q.revision||0))}${actions}${q.watch?btn("Stop follow-up","end_planning",true):""}</form>
      ${q.watch&&q.concerns?.length?`<details><summary>Open actions · ${q.concerns.length} · PO review by ${esc(new Date(q.review_by*1000).toLocaleString("en-GB",{dateStyle:"medium",timeStyle:"short",timeZone:"Europe/London"}))}</summary>
      ${q.concerns.map(c=>`<p><b>${esc(c.label)}</b> · ${esc(c.owners.map(labelFor).join(" + "))}<br>${display(readable(c.action))}</p><form data-sp>${field("brief_id",b.id)}${field("session_version",String(q.revision))}${field("check",c.check)}${btn(c.check==="dor"?"Reassess stories with PO":"Follow up now","clarify_check",true)}</form>`).join("")}</details>`:""}
      ${q.verification?.tasks?.length?`<details style="min-width:0;overflow-wrap:anywhere"><summary>Engineering verification · ${q.verification.tasks.filter(t=>t.review).length}/${q.verification.tasks.length} reviewed</summary>
      <p class="mut">Read-only · ${q.verification.checked?esc(londonTime(q.verification.checked))+" London":"Assigned by PO"}</p>
      ${q.verification.tasks.map(t=>`<details class="scope-group"><summary>${member(t.owner)} · ${esc(t.label)} ${chip(t.status||"Assigned",t.status==="Passed"?"teal":"amber")}</summary>
       <p>${esc(board?.stories.find(s=>s.id===t.story)?.title||"Story")} · ${display(t.finding||"Awaiting check")}</p><p class="mut">${display(t.review||"No owner finding recorded")}</p></details>`).join("")}
      ${(q.verification.handoffs||[]).map(h=>h.permission==="founder"?
        `<p>${chip("Founder approval","amber")} ${display(readable(h.hold))}</p>`:
        `<p>${chip("Change review","amber")} ${member(h.owner)} · ${esc(board?.stories.find(s=>s.id===h.story)?.title||"Failed check")}</p>`).join("")}
      <p class="mut">Changes require existing authorisation. Merges, deployments and restricted operations require separate founder approval.</p></details>`:""}
      ${q.log?.length?`<details><summary>Session activity</summary>${[...q.log].reverse().map(x=>`<div>${esc(londonTime(x.at))} · ${display(x.text)}</div>`).join("")}</details>`:""}</section>`;
  }
  function decisionHeading(title){
    // Legacy questions were clipped at 150 characters. Prefer a complete sentence.
    if(title.length!==150||/[.!?]$/.test(title))return title;
    const complete=title.match(/^.*[.!?](?=\s)/);
    return complete?complete[0]:title.replace(/\s+\S*$/,"")+"…";
  }
  function discussDecision(brief,board,item,history=null){
    const dialog=document.createElement("dialog");
    dialog.className="sp spbox decision-dialog";
    dialog.setAttribute("aria-labelledby","choice-heading");
    const source=item.source;
    const endpoint="sprints?team="+encodeURIComponent(team.id);
    let thread=history, key, pending=false, poll, previous="";
    const title=decisionHeading(item.title);
    dialog.innerHTML=`<header><div><small>${esc(team.name)} · ${esc(board.name)} · Planning</small>
      <h2 id="choice-heading">Discuss with PO</h2></div><button type="button" aria-label="Close discussion" data-close>✕</button></header>
      <div class="decision-scroll"><div class="decision-topic">${display(title)}
      ${item.recommendation?`<p><b>PO recommendation</b> ${display(item.recommendation)}</p>`:""}</div>
      <div role="log" aria-live="polite"></div></div>
      <div role="status"></div>
      <form><textarea rows="2" maxlength="1500" placeholder="Ask a follow-up…" aria-label="Message the PO"></textarea>
      <button class="pi-button" data-send>Send</button></form>
      <footer><small>${item.recommendation?"Accept the PO’s proposal for planning only. No work or release is authorised.":"Planning only"}</small><button type="button" class="pi-button pi-secondary" data-verdict="reject">Reject</button>
      <button type="button" class="pi-button" data-verdict="approve">${item.recommendation?"Approve recommendation":"Approve"}</button></footer>`;
    document.body.append(dialog);
    const el=s=>dialog.querySelector(s),note=el("textarea"),status=el("[role=status]");
    const changed=()=>dialog.close();
    dialog.onclose=async()=>{
      clearTimeout(poll);window.removeEventListener("hashchange",changed);dialog.remove();
      while(busy&&root.isConnected)await new Promise(resolve=>setTimeout(resolve,40));
      if(root.isConnected)refresh(null,null,true);
    };
    window.addEventListener("hashchange",changed);
    el("[data-close]").onclick=changed;
    dialog.showModal();
    function buttons(){
      const waiting=pending||!!thread?.pending;
      el("[data-send]").disabled=waiting||!note.value.trim();
      note.readOnly=pending;
      for(const button of dialog.querySelectorAll("[data-verdict]"))
        button.disabled=waiting||!key||!!note.value.trim()||thread?.messages.at(-1)?.by!=="PO";
    }
    function render(){
      const log=el("[role=log]");
      const html=thread.messages.map(m=>`<article class="${m.by==="You"?"mine":"theirs"}"><small>${member(m.by)} · ${esc(londonTime(m.at))}</small><div>${display(m.text)}</div></article>`).join("");
      if(html!==previous){
        log.innerHTML=html;previous=html;
        requestAnimationFrame(()=>{
          if(dialog.open&&log.lastElementChild)log.lastElementChild.scrollIntoView({block:"nearest"});
        });
      }
      status.textContent=thread.status||"";
      if(thread.verdict||history){
        el("form").hidden=el("footer").hidden=true;
        status.textContent=thread.verdict==="approve"?"Approved for planning":thread.verdict==="reject"?"Rejected · Alternative requested":"Previous discussion";
      }else if(thread.pending)poll=setTimeout(read,2200);
      buttons();
    }
    async function read(){
      try{
        const result=await piRequest(endpoint);
        if(!dialog.open)return;
        const b=result.briefs.find(b=>b.id===brief.id);
        thread=b?.decision_chats?.[key];
        if(!thread){status.textContent="Decision unavailable. Reopen the sprint.";return}
        render();
      }catch(e){if(dialog.open){status.textContent="Reconnecting…";poll=setTimeout(read,5000)}}
    }
    async function send(action,extra){
      if(pending)return;
      pending=true;buttons();
      status.textContent=action==="decision_chat"?"Connecting to PO…":"Sending decision…";
      try{
        const result=await piRequest(endpoint,{team:team.id,action,board:board.id,version:board.version,
          session_version:brief.planning?.revision||0,source,count:thread?.messages.length||0,thread:key,...extra});
        if(!dialog.open)return;
        if(action==="decision_verdict"){
          dialog.close();
          return;
        }
        thread=result.chat;key=result.thread;note.value="";render();
      }catch(e){status.textContent=e.message}
      finally{pending=false;buttons()}
    }
    note.oninput=buttons;
    note.onkeydown=e=>{
      if(e.key==="Enter"&&!e.shiftKey&&!e.isComposing){e.preventDefault();el("[data-send]").click()}
    };
    el("form").onsubmit=e=>{
      e.preventDefault();
      if(note.value.trim()&&!thread?.pending)send("decision_chat",{note:note.value.trim()});
    };
    for(const button of dialog.querySelectorAll("[data-verdict]")){
      button.onclick=()=>send("decision_verdict",{verdict:button.dataset.verdict});
    }
    if(history){render();return}
    send("decision_chat",{open:true,note:"What are you asking me to decide, why does it matter, and what are the trade-offs? Please give a short example and your recommendation."});
  }

  const decisionSets=new Map();
  function decisionCards(b,board,items,primary){
    decisionSets.set(b.id,items);
    const row=(d,i)=>{
      const options=[["approve",d.recommendation?"Approve recommendation":"Approve","Accept for planning"],["recommend","Recommend","Ask the PO to recommend an option"],["reject","Reject","Request an alternative"],["discuss","Discuss","Ask about trade-offs"]];
      const title=decisionHeading(d.title);
      const active=Object.values(b.decision_chats||{}).find(t=>!t.verdict&&JSON.stringify(t.source)===JSON.stringify(d.source));
      if(active)options[3][1]=active.pending?"Waiting for PO":active.messages.at(-1)?.by==="PO"?"View reply":"Discuss";
      return `<div class="answer-row">
        <details><summary><span>${i+1}</span>${display(title)}</summary>
          ${d.recommendation?`<p>PO · ${display(d.recommendation)}</p>`:""}${d.note&&d.note!==d.title?`<p>${display(d.note)}</p>`:""}
          ${d.keep?`<form data-sp>${field("board",board.id)}${field("story",d.keep)}${btn("Keep in sprint","keep_story")}</form>`:""}
          ${d.pi&&!board.follow_up?.busy&&!board.definition_request?`<form data-sp>${field("board",board.id)}${btn("Approve PI mapping exception","pi_exception",true)}</form>`:""}
        </details>
        ${d.recommendation?`<div class="rec-preview">PO · ${display(d.recommendation)}</div>`:""}
        ${d.recommendation?"<p>Adds this recommendation to your planning draft. Send it to the PO when ready.</p>":""}
        <div role="group" aria-label="Response to decision ${i+1}" class="answer-options">
        ${options.map(([key,label,help])=>`<button type="button" data-answer="${key}" data-index="${i}" title="${help}" aria-pressed="false">${label}</button>`).join("")}
        </div>
      </div>`;
    };
    const rows=items.map(row);
    const main=primary||items.length;
    return `<div class="answer-choices" data-choices="${esc(b.id)}">
      <div class="answer-tools"><span role="status" data-count>${primary?primary+(primary===1?" PO recommendation":" PO recommendations"):"Choose replies to draft a message"}</span><button type="button" data-review hidden>Review draft ↓</button></div>
      ${main>2?`<button type="button" class="next-answer" data-next-answer>Next unanswered ↓</button>`:""}
      <div class="answer-list">${rows.slice(0,main).join("")}</div>
      ${main<rows.length?`<details class="extra-choices"><summary>Other decisions & permissions · ${rows.length-main}</summary>${rows.slice(main).join("")}</details>`:""}
    </div>`;
  }
  function syncDecisions(form){
    const group=form.closest(".founder-grid")?.querySelector("[data-choices]");
    if(!group)return;
    const chosen=form._choices??=new Map();
    const lines=form.elements.note.value.split("\n");
    for(const [i,r] of chosen)if(!lines.some(x=>x===r.line||x.startsWith(r.line+" ")))chosen.delete(i);
    for(const button of group.querySelectorAll("[data-answer]"))
      button.setAttribute("aria-pressed",String(chosen.get(+button.dataset.index)?.choice===button.dataset.answer));
    const count=chosen.size;
    group.querySelector("[data-count]").textContent=count?count+" selected · Draft only":"Choose replies to draft a message";
    group.querySelector("[data-review]").hidden=!count;
    const next=group.querySelector("[data-next-answer]");
    if(next)next.hidden=count===group.querySelectorAll(".answer-row").length;
    const composer=form.closest("[data-conversation]");
    const reviewing=count>0||form.dataset.review==="yes"&&!!form.elements.note.value.trim();
    form.dataset.review=reviewing?"yes":"";
    composer.querySelector(".suggest-grid").hidden=reviewing;
    composer.querySelector("[data-review-caption]").hidden=!reviewing;
    form.classList.toggle("decision-compose",reviewing);
    const send=form.querySelector(".chat-send");
    if(!send.querySelector("span"))send.insertAdjacentHTML("afterbegin","<span>Send to PO</span>");
    send.title=reviewing?"Send to PO for review":send.dataset.normal;
    send.setAttribute("aria-label",send.title);
  }
  function proposal(b){
    const board=data.boards.find(x=>x.id===b.board);
    if(board&&board.phase!=="review")return `<a class="spbox sprint-link" href="${base}/${board.id}">${range(board)} · Open dashboard →</a>`;
    const draft=board?.plan||b.draft;
    const controls=planningControls(b,board);
    const planning=b.planning?.state==="running";
    const sendLabel=planning?"Send to PO":"Save for planning";

    const feedback=`<div class="sp-feedback" data-conversation="${esc(b.id)}">${conversation(b,board)}
      <div data-review-caption hidden>Editable draft · Send to PO starts a planning review</div>
      <div class="suggest-grid" role="group" aria-label="Suggested changes">
        ${sprintSuggestions(b,board).map(({label},i)=>`<button type="button" data-suggest="${i}" aria-pressed="false">${esc(label)}</button>`).join("")}
      </div><form data-sp data-feedback="${esc(b.id)}">
      ${board?field("board",board.id):field("brief_id",b.id)+field("version",b.version)}
      <textarea aria-label="Request changes from the PO" id="note-${esc(b.id)}" name="note" required rows="1" maxlength="3000" placeholder="${planning?"Message the PO…":"Add instructions for planning…"}"></textarea>
      <button class="chat-send" data-normal="${sendLabel}" name="action" value="${board?"revise":"reply_brief"}" aria-label="${sendLabel}" title="${sendLabel}" disabled>
        <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.3" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M12 20V4m-7 7 7-7 7 7"/></svg>
      </button></form></div>`;
    if(!draft)return controls+`<article class="spbox">${chip(b.waiting?"PO needs input":planning?"Waiting for PO":"Brief saved","amber")}
      <p>${short(b.brief)}</p><details><summary>View brief</summary>${display(b.brief)}</details>
      ${b.waiting?`<p>${display(b.waiting)}</p>`:""}${feedback}</article>`;
    const est=!board&&!b.needs_followup&&b.estimation;
    const leads=est?[...new Set(est.owners.filter((n,i)=>!est.deferred?.[i]))]:[];
    const results=est?Object.values(est.replies):[];
    const rows=(board?.stories||(est?draft.stories.map((s,i)=>{
      const owner=est.owners[i],reply=est.replies[owner];
      return {...s,owner,status:est.deferred?.[i]?"Deferred":s.status,hours:null,start:null,end:null,...reply?.estimates?.find(x=>x.index===i)};
    }):draft.stories)).filter(s=>s.status!=="Deferred");
    const groups=new Map();
    const features=new Set();
    let mapped=0;
    for(const s of rows){
      const ref=S[s.existing_id];
      const f=F[s.feature]||F[ref?.feature];
      const e=E[s.epic]||E[f?.epic]||E[ref?.epic];
      const epic=e?.title||scopeTitles.get(s.epic)||readable(s.epic),feature=f?.title||scopeTitles.get(s.feature)||readable(s.feature);
      if(epic&&feature)mapped++;
      if(feature)features.add([epic,feature].join("/"));
      const name=epic||"Epic to confirm";
      if(!groups.has(name))groups.set(name,new Map());
      const g=groups.get(name);
      const key=feature||"Feature to confirm";
      if(!g.has(key))g.set(key,[]);
      g.get(key).push(s);
    }
    const estimates=rows.filter(s=>s.hours);
    const timed=rows.filter(s=>s.start&&s.end&&(s.start!==draft.window?.id||s.end!==draft.window?.end));
    const forecast=board?.capacity_forecast||[];
    const members=Object.entries(draft.members||{}).map(([name,m])=>({...m,assigned:forecast.find(x=>x.name===name)?.used??m.assigned}));
    const docs=board?.alignment?.current?board.definitions.answer:null;
    const readiness=sprintReadiness(board,b),ready=readiness.ready;
    const approve=item=>board&&!readiness.approvable&&!board.approvals[item]?'<button class="pi-button" disabled>Review needed</button>':board?`<form data-sp>${field("board",board.id)}${field("item",item)}
      ${btn(board.approvals[item]?"✓ Approved":"Approve","approve",!!board.approvals[item])}</form>`:"";
    const deferred=board?.stories.filter(s=>s.status==="Deferred")||Object.entries(est?.deferred||{}).map(([i,note])=>({...draft.stories[i],note}));
    const scopeDetails=`<p>${display(readable(docs?.goal||draft.goal))}</p>      ${mapped<rows.length?chip((rows.length-mapped)+" stories need mapping","amber"):""}
      ${[...groups].map(([epic,items])=>`<details class="scope-group"><summary>${esc(epic)} <span>${[...items.values()].flat().length}</span></summary>
      ${docs?((d)=>d?`<p>${display(readable(d.outcome))}</p><details><summary>Success measure</summary><p>${display(readable(d.success))}</p></details>`:"")(docs.epics[[...items.values()][0][0].epic]):""}
      ${[...items].map(([name,stories])=>`<details><summary>${esc(name)} · ${stories.length}</summary>
        ${docs?((d)=>d?`<p>${display(readable(d.benefit))}</p><p class="mut">${display(readable(d.acceptance))}</p>`:"")(docs.features[stories[0].feature]):""}
        ${stories.map(s=>`<details><summary>${esc(s.title)}</summary>
          ${docs?.stories[s.id]?`<p>${display(readable(docs.stories[s.id].story))}</p><small>PO proposal · ${docs.stories[s.id].consistent?"Scope matched":"Scope change requires review"}</small><p>${display(readable(docs.stories[s.id].acceptance))}</p><p class="mut">${display(readable(docs.stories[s.id].reason))}</p><small>Original sprint acceptance</small>`:""}
          <p>${board?.holds?.length?"#"+board.stories.indexOf(s)+" · ":""}${display(readable(s.acceptance))}</p><p class="mut">${member(s.owner||"Owner pending")} · ${s.hours?s.hours+"h":"Estimate pending"}
          ${s.start?(board?"":s.start===draft.window.id&&s.end===draft.window.end?"Sprint window only · ":"Proposed · ")+dateLabel(s.start)+" – "+dateLabel(s.end):""}</p>${display(readable(s.approach))}</details>`).join("")}</details>`).join("")}</details>`).join("")}
      ${deferred.length?`<details><summary>${deferred.length} deferred</summary>${deferred.map(s=>`<p>${esc(s.title)} · ${display(readable(s.note))}</p>`).join("")}</details>`:""}
`;
    const teamDetails=`      ${board?`<strong>${sum(members,"assigned")} / ${sum(members,"available")} hours</strong>${bar(sum(members,"assigned"),sum(members,"available"))}
        <details><summary>${members.length} team member${members.length===1?"":"s"}</summary>${Object.entries(draft.members).map(([name,m])=>`<p>${member(name)} · ${forecast.find(x=>x.name===name)?.used??m.assigned}/${m.available}h</p>`).join("")}</details>`:
        `<p>${estimates.length?sum(estimates,"hours")+"h estimated":"Estimates pending"} · ${timed.length}/${rows.length} with specific dates</p>
        <p class="mut">${est?results.length+"/"+leads.length+" replies · "+est.policy.hours_per_day+"h/day calendar":b.team_input?b.team_input.replied+" replies · "+b.team_input.linked+" teammate inboxes connected":"Capacity pending"}</p>
        ${est&&Object.keys(est.offline||{}).length?'<p class="mut">Engineering connector unavailable. Queued requests have not reached the bots. Session status is unknown.</p>':""}
        ${leads.map(n=>{const r=est.replies[n];return `<p>${member(n)} · ${r?r.agreed?r.available+"h available":"Scope issue":est.offline?.[n]?"Queued":"Awaiting estimate"}</p>`}).join("")}
        ${b.waiting?short(b.waiting,180):""}
        <a href="#/settings/connections/${esc(team.id)}">Agent connections ↗</a> · <a href="#/teams/${team.id}/pi">Team check-in ↗</a>`}
      <details class="scope-group"><summary>Risks & dependencies</summary><p>${short(est&&results.length?results.find(r=>!r.agreed)?.blockers||"Awaiting PO risk review":draft.risks,130)}</p>
      ${b.estimation&&Object.keys(b.estimation.replies).length?`<details><summary>Engineering replies</summary>${Object.entries(b.estimation.replies).map(([n,r])=>`<details><summary>${member(n)} · ${r.agreed?"Confirmed":"Scope issue"}</summary><p>${display(readable(r.basis))}</p><p>${display(readable(r.blockers))}</p></details>`).join("")}</details>`:""}
      ${draft.dependencies?`<p>${short(draft.dependencies,90)}</p>`:""}
      </details><details><summary>Full PO response & brief</summary>${[b.brief,draft.goal,draft.success,draft.note,draft.risks,draft.dependencies,draft.confidence,draft.done,board?.reviewed,b.waiting].filter(Boolean).map(t=>`<p>${display(readable(t))}</p>`).join("")}</details>
`;
    const decisions=[];
    if(b.planning?.state==="decision"){
      for(const item of b.planning.decisions||[]){
        if(!decisions.some(x=>x.title===item.decision))decisions.push({source:item,title:readable(item.decision),note:item.new_evidence?readable([item.new_evidence,item.blocked_outcome].filter(Boolean).join(" · ")):"",recommendation:readable(item.recommendation)});
      }
    }
    const piChoice=board?.pi_undone&&!board.readiness.exception&&readiness.checks.some(c=>c.status==="undone");
    const primary=decisions.length;
    for(const d of founderDecisions(board)){
      if(d.capacity&&primary)continue;
      if(!decisions.some(x=>x.title===d.title))decisions.push(d);
    }
    if(piChoice)decisions.push({source:{pi:true},title:"Continue without PI mapping?",pi:true,note:"Only for this sprint. Refinement, strategy links and measurable goals still require evidence. Messaging the PO does not grant the exception."});
    const totalDecisions=planning?0:decisions.length;
    const issues=b.blockers||[];
    const resolved=board?.resolved_holds||[];
    const cleared=resolved.length?`<details class="founder-more"><summary>Resolved · ${resolved.length}</summary>
      ${resolved.map(x=>`<details><summary>${member(x.owner)} · ${short(readable(x.issue),88)}</summary><p>${display(readable(x.evidence))}</p></details>`).join("")}</details>`:"";
    const verified=Object.entries(board?.check_results||{});
    const answers=Object.entries(board?.team_answers||{});
    const confirmations=answers.length?`<details class="founder-more"><summary>Team follow-up · ${answers.length}</summary>
      ${answers.map(([name,r])=>`<details><summary>${member(name)} · ${r.legacy?"Estimate only":r.vote?"Confidence "+esc(String(r.vote))+"/5":"Evidence received"} · ${esc(londonTime(r.at))}</summary><p>${display(readable(r.basis))}</p><p>${display(readable(r.blockers))}</p></details>`).join("")}</details>`:verified.length?`<details class="founder-more"><summary>Team follow-up · ${verified.length}</summary>
      ${verified.map(([name,r])=>`<details><summary>${member(name)} · ${r.confirmed?"Revised estimate confirmed":r.changed?"Change reported":"Estimate confirmed"}</summary><p>${display(readable(r.basis))}</p><p>${display(readable(r.blockers))}</p></details>`).join("")}</details>`:"";
    const issueList=issues.length?`<details class="founder-more issue-list"><summary>Open checks · ${issues.length}</summary>
      ${issues.map(x=>`<div><b>${member(x.owner)}</b><p>${display(readable(x.issue))}</p><span class="mut">${display(readable(x.step))}</span></div>`).join("")}</details>`:"";
    const changes=Object.entries(board?.follow_up?.changes||{});
    const reported=board?Object.entries(draft.members).map(([name,m])=>({...m,available:Object.hasOwn(board.follow_up?.changes||{},name)?board.follow_up.changes[name]:m.available})):[];
    const capacityKnown=reported.every(m=>Number.isFinite(m.available));
    const pendingCapacity=changes.length||board?.holds?.some(h=>/capacity|gross or net/i.test(h));
    const hours=estimates.length?sum(estimates,"hours")+"h":"—";
    const decisionRows=totalDecisions?decisionCards(b,board,decisions,primary):"";
    const status=readiness.expired?"Sprint ended":ready?"Ready to start":readiness.approvable?"Ready for approval":b.needs_followup?"Revision requested":board?.holds?.length?"Kickoff on hold":
      board&&!readiness.complete?"Readiness pending":board?.alignment?.ready?"Ready to review":board?"Alignment review":b.waiting?"Input needed":"Planning";
    return controls+`<article class="founder-grid">
      ${readinessCard(readiness,board)}
      <section class="spbox founder-card">
        <div class="section-title"><h2>Sprint summary</h2>${chip(status,ready?"teal":"amber")}</div>
        <small>${range(board||draft.window)}</small>
        <div class="founder-numbers"><div><strong>${rows.length}</strong>Stories</div>
        <div><strong>${features.size}</strong>Features</div><div><strong>${hours}</strong>${estimates.length===rows.length?"Planned":"Estimated"}</div>
        <div><strong>${deferred.length}</strong>Deferred</div></div>
        ${scopeOverview(groups,docs,rows.length)}
        ${allocationView(board,true)}
        <details class="founder-more"><summary>Explore scope</summary>
        ${scopeDetails}</details>
      </section>
      <section class="spbox founder-card">
        <h2>Sprint alignment</h2>
        ${board?alignmentPanel(board):`<p>${mapped} of ${rows.length} stories mapped</p>${bar(mapped,rows.length||1)}`}
        ${board?`<div class="section-title"><b>${changes.length?"Reported capacity":"Capacity"}</b><span>${sum(members,"assigned")} / ${capacityKnown?sum(reported,"available"):"?"} h</span></div>
        ${capacityKnown?bar(sum(members,"assigned"),sum(reported,"available")):""}${changes.length?changes.map(([n,h])=>`<p class="mut">${member(n)} · ${h==null?"Estimate unconfirmed":esc(String(draft.members[n].assigned))+"h assigned / "+esc(String(h))+"h reported"}</p>`).join(""):pendingCapacity?chip("Capacity to confirm","amber"):""}`:
        `<p>${estimates.length} / ${rows.length} estimates received</p>${bar(estimates.length,rows.length||1)}`}
        ${forecast.length?`<details class="founder-more"><summary>Capacity by session · ${sum(forecast,"margin")}h remaining</summary>
        ${forecast.map(x=>`<details class="scope-group"><summary>${member(x.name)} · ${x.used} / ${x.net}h · ${x.margin}h spare</summary>
         ${bar(x.used,x.net)}<p>${x.daily}h/day · ${x.ceiling}h maximum remaining at review</p>
         <p>${x.gross}h forecast − ${x.deductions}h reserved = ${x.net}h available</p>
         <p>${x.lead}h stories + ${x.support}h sprint support</p>
         <p class="mut">${x.history.length?"Delivered estimates · "+x.history.map(h=>h.delivered+"h in "+h.days+" days").join(" · "):"No completed sprint history"} · Session estimate</p></details>`).join("")}</details>`:""}
        ${issueList}${cleared}${confirmations}
        <details class="founder-more"><summary>Team checks & risks</summary>${teamDetails}
          ${board?.future_conditions?.length?`<details><summary>Outside this sprint · ${board.future_conditions.length}</summary>${board.future_conditions.map(h=>`<p>${display(readable(h))}</p>`).join("")}</details>`:""}
        ${board?.holds?.length?`<ul>${board.holds.map(h=>`<li>${display(readable(h))}</li>`).join("")}</ul>`:""}</details>
      </section>
      <section class="spbox founder-card">
        <div class="section-title"><h2>Your decisions</h2>${chip(String(totalDecisions),totalDecisions?"amber":"slate")}</div>
        ${planning?"":decisionRows}
        ${Object.entries(b.decision_chats||{}).filter(([,t])=>t.verdict||!decisions.some(d=>JSON.stringify(d.source)===JSON.stringify(t.source))).map(([key,t])=>`<button type="button" class="next-answer" data-past-chat="${esc(key)}" data-brief="${esc(b.id)}">${t.verdict==="approve"?"Approved":t.verdict==="reject"?"Rejected":"Discussion"} · ${short(t.proposal||t.title,65)} ↗</button>`).join("")}
        ${Object.keys(board?.planning_answers||{}).length?`<details class="founder-more"><summary>Recorded decisions · ${Object.keys(board.planning_answers).length}</summary>${Object.values(board.planning_answers).map(r=>`<details><summary>${display(readable(r.decision))}</summary><p>${display(readable(r.instruction))}</p><p>${display(readable(r.impact||"Awaiting PO confirmation"))}</p></details>`).join("")}</details>`:""}
        ${planning?'<p class="mut">The PO is working through open checks.</p>':!totalDecisions?'<p class="mut">No founder decisions flagged</p>':""}
        ${readiness.approvable&&board.kickoff_policy.conditional?`<p class="mut">Conditional start · ${board.holds?.length||0} holds remain. Review Team checks &amp; risks. Separate permissions still apply.</p>`:""}
        ${!planning&&!b.saved_update&&readiness.approvable?`<div class="founder-approvals">${["goal","scope","capacity"].map(key=>`<div>${esc(key)}${approve(key)}</div>`).join("")}</div>`:""}
        ${board?`<form data-sp class="founder-start">${field("board",board.id)}<button class="pi-button" name="action" value="kickoff" ${ready&&!planning&&!b.saved_update?"":"disabled"}>Start sprint delivery${readiness.approvable?" · "+Object.keys(board.approvals).length+"/3 approvals":""}</button></form>`:""}
      </section>
      <section class="spbox founder-chat"><h2>Request changes</h2>${feedback}</section>
    </article>`;
  }
  function teamDetails(older){
    return `<div class="sprint-extras">
      <details class="spbox"><summary>PO connection</summary>${connection()}</details>
      ${older.length?`<details class="spbox"><summary>Earlier planning requests · ${older.length}</summary>
        ${older.map(b=>`<details class="other-sprint"><summary>${esc(b.draft?.window?.name||b.sprint?.name||"Unscheduled")} · ${esc(b.created?.slice(0,10))}</summary>${proposal(b)}</details>`).join("")}</details>`:""}
      ${(data.retrospectives||[]).map(r=>`<details class="spbox"><summary>Retrospective · ${range(r.window)} · ${r.stories.length} stor${r.stories.length===1?"y":"ies"} · ${sum(r.stories,"estimate")} h</summary>
        <p class="mut">Planning scenario · no remaining capacity or delivery commitment</p>
        ${r.stories.map(s=>`<p>${esc(s.title)} · ${s.estimate} h</p>`).join("")}</details>`).join("")}
      ${data.programme_board?.length?`<details class="spbox"><summary>Programme planning board · ${data.programme_board.length} stories</summary>
        ${[...data.programme_board].sort((a,b)=>a.start.localeCompare(b.start)).map(r=>{
          const lane=teamLabels(r.team);
          return `<details class="scope-group">
          <summary>${esc(r.team_name)} · ${esc(r.title)} ${chip(r.coordinated?"Coordinated":"Open",r.coordinated?"teal":"amber")}</summary>
          <p>${esc(r.start)} – ${esc(r.end)} · ${lane.member(r.owner)}</p><p>${lane.display(readable(r.dependency))}</p><p class="mut">${lane.display(readable(r.sequence))}</p></details>`}).join("")}
      </details>`:""}
      ${data.epics.length?`<details class="spbox"><summary>Previous backlog drafts</summary>
        ${data.epics.map(e=>`<h3>${esc(e.title)}</h3>${e.features.map(f=>`<details><summary>${esc(f.title)}</summary>
          ${f.stories.map(s=>`<p>${esc(s.title)}<br><span class="mut">${display(readable(s.acceptance))}</span></p>`).join("")}</details>`).join("")}`).join("")}
      </details>`:""}</div>`;
  }
  function card(s,b){
    return `<details class="spcard"><summary><small>${esc([s.epic,s.feature].filter(Boolean).join(" › "))}</small><strong>${esc(s.title)}</strong>
    ${s.owner?`<span>${member(s.owner)} · ${s.hours}h</span><span>${dateLabel(s.start)} – ${dateLabel(s.end)}</span>`:""}
    ${s.note?`<p>${s.note_at?`<small>PO · ${esc(dateLabel(s.note_at.slice(0,10)))} · ${esc(londonTime(s.note_at))}</small> `:""}${display(readable(s.note))}</p>`:""}</summary>
    ${b.execution?.forecasts?.[s.id]&&!b.execution.forecasts[s.id].resolution?`<p>Forecast ${dateLabel(b.execution.forecasts[s.id].end)} · ${display(b.execution.forecasts[s.id].evidence)}</p>`:""}
    ${s.existing_id?`<p class="mut">Existing story · ${esc(s.existing_id)}</p>`:""}<p>${b.holds?.length?"#"+b.stories.indexOf(s)+" · ":""}${display(readable(s.acceptance))}</p>${s.approach?`<p>${display(readable(s.approach))}</p>`:""}
    ${s.owner?`<form data-sp><input type="hidden" name="board" value="${b.id}"><input type="hidden" name="story" value="${s.id}">
    <label>Status<select name="status">${states.map(t=>`<option ${s.status===t?"selected":""}>${t}</option>`).join("")}</select></label>
    <label>Evidence · required for blocked, done or deployed<textarea name="note" maxlength="1000" rows="3" placeholder="Blocker, test or release reference"></textarea></label>
    ${btn("Update","sprint_update")}</form>`:""}</details>`;
  }
  function autonomyPanel(b){
    if(!b.execution||b.phase!=="started")return "";
    const a=b.execution.autonomy,c=a?.cycles[a.current],active=a?.enabled;
    const title=id=>b.stories.find(s=>s.id===id)?.title||"Story";
    const status={auto_plan:"PO reviewing scope",local_work:(c?.queue[0]?.revision?"Correction assigned to ":"Assigned to ")+(c?.queue[0]?.owner||"engineer"),auto_review:"PO reviewing evidence",waiting:"Awaiting next update"};
    const issues=Object.entries(c?.issues||{}).map(([name,msg])=>name+" · "+msg);
    const named=text=>display(b.stories.reduce((line,s)=>line.split(s.id).join(s.title),String(text)));
    const records=Object.values(a?.cycles||{}).flatMap(x=>Object.entries(x.results)).reverse();
    return `<section class="spbox autonomy-panel" style="overflow-wrap:anywhere">
      <div class="section-title"><h3>Autonomous execution</h3>${chip(active?teamText(status[c.phase]):a?"Paused":"Off",active?"teal":"amber")}</div>
      <small>Local work only · Pushes, merges and deployments need your approval</small>
      ${active&&issues.length?`<p>${display(issues.join(" · "))}</p>`:""}
      ${c?.summary?`<p>${named(c.summary.slice(0,230))}</p>`:""}
      ${c?.decision?`<p><strong>Your decision</strong> · ${named(c.decision)}</p>`:""}
      ${c?.next?`<p>Next · ${named(c.next)}</p>`:""}
      ${records.length?`<details><summary>Work evidence · ${records.length}</summary>${records.map(([id,r])=>`<h4>${esc(title(id))} · ${member(r.owner)}</h4>${[r.at,r.summary,r.evidence,r.tests,r.blocker,r.review,r.gap,r.accepted,r.workspace,...r.files].filter(Boolean).map(x=>`<p>${esc(x)}</p>`).join("")}`).join("")}</details>`:""}
      <form data-sp>${field("board",b.id)}${active?btn("Pause new work","pause_autonomy",true):btn(a?"Resume":"Enable local work","enable_autonomy")}
      ${active&&c.phase==="waiting"?btn("Ask PO to recheck","recheck_autonomy",true):""}</form>
    </section>`;
  }
  function chatStream(items,today){
    let day=null;
    return items.map(m=>{
      const divider=day===m.day?"":`<div class="po-date">${!m.day?"Planning":m.day===today?"Today":esc(dateLabel(m.day))}</div>`;
      day=m.day;
      const mine=m.who==="You",long=m.text.length>420;
      const preview=m.text.slice(0,280).replace(/\s+\S*$/,"").trimEnd();
      const content=long?`<details class="po-long" data-live-key="body-${esc(m.id)}"><summary><span class="po-preview">${display(preview)}…</span><span class="po-expand">Read more</span><span class="po-collapse">Show less</span></summary><p>${display(m.text)}</p></details>`:`<p>${display(m.text)}</p>`;
      return divider+`<article class="talk-row${mine?" mine":""}" data-message="${esc(m.id)}">
        ${mine?"":`<span aria-hidden="true" class="talk-avatar">${esc(m.who==="Progrello"?"P":m.who==="PO"?"PO":String(labelFor(m.who)).slice(0,2).toUpperCase())}</span>`}
        <div class="talk-body"><div class="po-meta"><strong>${member(m.who)}</strong>${m.kind?`<span>${display(m.kind)}</span>`:""}${m.at?`<time datetime="${esc(m.at)}">${esc(londonTime(m.at))}</time>`:""}</div>
        ${content}${m.extra?`<details data-live-key="extra-${esc(m.id)}"><summary>Details</summary><p>${display(m.extra)}</p></details>`:""}</div></article>`;
    }).join("")||'<p class="mut">Ask the team for a sprint update.</p>';
  }
  function conversationPosition(){
    const log=root.querySelector(".talk-log");
    if(!log||!log.clientWidth||log.scrollHeight-log.clientHeight-log.scrollTop<40)return null;
    const anchor=[...log.querySelectorAll("[data-message]")].find(n=>n.offsetTop+n.offsetHeight>log.scrollTop);
    return {id:anchor?.dataset.message,offset:(anchor?.offsetTop||0)-log.scrollTop,top:log.scrollTop};
  }
  let logResize;
  function restorePosition(pos){
    logResize?.disconnect();
    const log=root.querySelector(".talk-log");
    if(!log)return;
    const latest=root.querySelector("[data-latest]");
    const anchor=pos&&[...log.querySelectorAll("[data-message]")].find(n=>n.dataset.message===pos.id);
    log.scrollTop=anchor?anchor.offsetTop-pos.offset:pos?pos.top:log.scrollHeight;
    log.onscroll=()=>{latest.hidden=log.scrollHeight-log.scrollTop-log.clientHeight<45};
    log.onscroll();
    if(typeof ResizeObserver!=="undefined"){
      logResize=new ResizeObserver(()=>{
        if(log.clientWidth&&latest.hidden)log.scrollTop=log.scrollHeight;
      });
      logResize.observe(log);
    }
  }
  function executionLine(b,today){
    const x=b.execution,a=x.autonomy,m=x.monitor||{},c=a?.cycles[a.current],ch=x.channel;
    const ready=poHealth(b),connected=ready==="Two-way connected";
    const firstIssue=Object.values(c?.issues||{})[0];
    const issue=firstIssue==="Check terminal permissions"?"No reply confirmed. Check the assigned terminal for a prompt.":firstIssue;
    const recent=issue==="Recent draft activity";
    const activity=sprintActivity(b,today);
    const working=activity.filter(r=>r.tone==="work").length;
    const assigned=activity.filter(r=>["Assigned","Prep requested","Queued"].includes(r.label)).length;
    const strip=activity.map(r=>{
      const link=b.session_links.find(l=>l.name===r.name);
      const health=link.connected&&link.exchange;
      return `<div class="sprint-person ${r.tone}"><strong>${member(r.name)}</strong><span>${esc(r.label)}</span><small title="${display(r.detail)}">${display(r.detail)}</small>${health?`<small style="color:var(${health.verified?"--teal":"--mut"})" title="Mailbox · ${esc(health.at||"No test completed")}">${esc(health.state)}</small>`:""}</div>`;
    }).join("");
    const failedLinks=(b.session_links||[]).filter(l=>l.exchange?.attention);
    const overdue=Object.values(x.handoffs||{}).filter(h=>!h.confirmed_direct&&h.blocked_at&&(!h.answered||h.partial_receipt)&&!h.hold);
    const alerts=[...new Set(overdue.map(h=>h.recipient))];
    const stories=b.stories.filter(s=>s.status!=="Deferred"&&!completedStates.includes(s.status));
    const review=stories.filter(s=>s.status==="In review").length;
    const offline=activity.filter(r=>r.label==="Offline").length;
    const waiting=activity.filter(r=>["Held","Waiting","Blocked","Delivery held"].includes(r.label)).length;
    const issues=issue==="Awaiting reply"||recent?"":issue||(c?.phase==="waiting"?m.diagnosis:"");
    const state=today>b.end?"Ended":!a?.enabled?"Paused":issues?"Check progress":c?.phase==="waiting"?(assigned?"Coordinating":review?"Awaiting review":"Waiting"):c?.phase==="auto_review"?"PO reviewing":c?.phase==="auto_plan"?"PO coordinating":recent?"Working":working?"Assigned":"Queued";
    return `<div class="execution-line">${chip(state,state==="Check progress"?"amber":"teal")}<span>${working} live${activity.some(r=>r.tone==="reported")?" · "+activity.filter(r=>r.tone==="reported").length+" reported by PO":""} · ${assigned} assigned or queued</span><span>${review} in review</span><span>${waiting} waiting</span>${offline?`<span>${offline} offline</span>`:""}<button type="button" class="ib-jump" data-inbox-jump>Sprint inbox ↓</button><span>${display(ready)}</span>${m.checked?`<span>Checked ${esc(londonTime(m.checked))}</span>`:""}</div>
      ${alerts.length?`<a class="mut" href="#/settings/connections/${encodeURIComponent(b.team)}">${chip(overdue.some(h=>h.founder_at)?"Delivery overdue":"Delivery blocked","amber")} ${alerts.map(member).join(", ")} · Check connections ↗</a>`:""}
      ${failedLinks.length?`<a class="mut" href="#/settings/connections/${encodeURIComponent(b.team)}">${chip("Mailbox check failed","amber")} ${failedLinks.map(l=>member(l.name)+(l.exchange.read_only?" (read-only replies available)":"")).join(", ")} · Check connections ↗</a>`:""}
      <div class="sprint-people">${strip}</div>
      ${issues?`<small>${display(issues)}</small>`:""}`;
  }
  function sprintIntro(b,feed,today){
    const h=sprintHeadline(feed,b.stories,today);
    return `<header class="spbox sprint-intro"><div class="intro-top"><small>${esc(b.name)} · ${esc(dateLabel(b.start))} – ${esc(dateLabel(b.end))}</small>
      <nav aria-label="Sprint views">${[["home","Sprint"],["board","Board"],["settings","Settings"]].map(([id,label])=>`<button type="button" data-sprint-view="${id}" aria-pressed="${sprintView===id}">${label}</button>`).join("")}</nav></div>
      <div class="intro-line"><h2>${display(h.text)}</h2><span>${h.at?"PO · "+esc(londonTime(h.at)):"Board · "+esc(dateLabel(today))}</span></div>
      ${executionLine(b,today)}
      ${h.focus?`<div class="intro-focus"><strong>${h.label}</strong> ${display(h.focus)}</div>`:""}</header>`;
  }
  function decisionHistory(b){
    const x=b.execution;
    const entries=Object.entries(x.decision_register||{}).filter(([id,r])=>r.events.length&&x.inbound[id]);
    return entries.sort((a,b)=>b[1].at.localeCompare(a[1].at)).map(([id,r])=>{
        const m=x.inbound[id];
        const title=r.label||b.manager_advice?.[id]?.title||(r.state==="answered"?"Information request":founderContext({kind:"history",title:"PO",text:m.text}).title);
        return {key:"history-"+id,group:"history",title,meta:outcomeLabel(r.state),at:r.at,
          body:`
        ${[...r.events].reverse().map(e=>{
          const proof=x.inbound[e.source||e.evidence];
          return `<p><strong>${esc(outcomeLabel(e.state))} ${display(e.option)}</strong> · ${display(e.origin)} · ${esc(dateLabel(e.at.slice(0,10)))}<br>${display(e.detail)}</p>
          ${proof?`<details><summary>Supporting update · ${esc(dateLabel(proof.at.slice(0,10)))}</summary><p>${display(proof.text)}</p></details>`:""}`;
        }).join("")}<details data-live-key="question-${esc(id)}"><summary>Original question · ${esc(dateLabel(m.at.slice(0,10)))}</summary><p>${display(m.text)}</p><small>${esc(r.ref)}</small></details>`};
      });
  }
  function resolutionForm(b,c){
    const x=b.execution,r=x.decision_register?.[c.id];
    const sources=(r?.matches||[]).filter(k=>x.inbound[k]);
    return `<details class="resolve-choice" data-live-key="close-${esc(c.id)}"><summary>Already resolved</summary>
      <p class="mut">Record only. No work will be authorised.</p>
      ${c.kind==="message"?'<p class="mut">The PO is notified for the last two options.</p>':""}
      <label>Outcome<select data-outcome required><option value="">Choose an outcome…</option><option value="approved">Approved directly with PO</option><option value="external">Resolved elsewhere</option><option value="obsolete">No longer required</option></select></label>
      ${sources.map(k=>`<label class="decision-proof"><input type="radio" name="evidence-${esc(c.id)}" value="${esc(k)}"> Link PO update · ${esc(dateLabel(x.inbound[k].at.slice(0,10)))}<br>${display(x.inbound[k].text)}</label>`).join("")}
      ${c.kind==="message"?'<textarea data-resolution-note rows="1" maxlength="400" aria-label="Resolution note" placeholder="Optional note"></textarea>':""}
      <button type="button" class="pi-button" data-verdict="resolve">Record resolution</button></details>`;
  }
  function poDecisionCards(b){
    const cards=b.decision_cards||[];
    return cards.map(c=>{
      const brief=founderContext(c);
      const title=c.routine&&c.advice&&brief.title==="Clarify the request"?
        (c.advice.kind==="incident"?"Investigate a reported incident":"Gather information"):brief.title;
      return {key:"decision-"+c.id,group:inboxCategory(c),needs:!c.routine&&!c.lookup&&!c.checking,
        title,meta:brief.owner,at:c.at,body:`
      <div data-decision="${esc(c.id)}" data-revision="${esc(c.revision)}">
      ${c.simulation?'<small>Simulation only · No authority granted</small>':""}
      ${c.route?`<a href="#/sprints/${encodeURIComponent(c.route.team)}">Open ${esc(c.route.name)} ↗</a>`:""}
      ${c.related?.length?`<small>${c.related.length} linked reminder(s)</small>`:""}
      ${c.advice&&!c.checking?`<small>AI Programme Manager · ${esc(c.advice.kind.replace("_"," "))}</small>
      <p>${display(c.advice.summary)}</p><p class="decision-next">${display(c.advice.next)}</p>`:
      `<p>${display(brief.context)}</p>
      <p class="decision-next">${display(c.attention?outcomeLabel(c.attention)+" · Review the remaining decision.":brief.next)}</p>`}
      ${c.confirmation?.member?`<small>One time · Sent to the PO · No automatic execution</small><p>${display(c.confirmation.scope)}</p>`:c.confirmation?`<p>${display(c.confirmation.scope)}</p>`:""}
      ${c.kind==="message"?`<details class="decision-source" data-live-key="source-${esc(c.id)}"><summary>Original PO message</summary><p>${display(c.text)}</p></details>`:""}
      ${c.advice?.sources?.length?`<details><summary>Supporting records · ${c.advice.sources.length}</summary>${c.advice.sources.map(s=>`<p><small>${esc(s.type)} · ${esc((s.at||"").slice(0,10))}</small><br>${display(s.text)}</p>`).join("")}</details>`:""}
      ${c.reason&&!c.checking?`<p class="mut">${display(c.reason)}</p>`:""}
      ${c.record_only?`<p>Record only · No work, publication or spending authorised.</p>
      <div class="row"><button type="button" class="pi-button" data-verdict="record_yes">Approve${c.simulation?" in test":" on record"}</button>
      <button type="button" class="pi-button pi-secondary" data-verdict="record_no">Decline</button>
      <button type="button" class="pi-button pi-secondary" data-verdict="discuss">Discuss</button></div>`:c.lookup||c.simulation?"":`
      <div class="row">${c.confirmation?`<button type="button" class="pi-button" data-verdict="confirm_scope">${esc(c.confirmation.label||"Approve dev rehearsal")}…</button>`:""}${c.kind==="policy"?'<button type="button" class="pi-button" data-verdict="approve">Approve once</button>':c.can_assess?'<button type="button" class="pi-button" data-verdict="assess">Ask PO to check</button>':""}
      <button type="button" class="pi-button pi-secondary" data-verdict="decline">Decline</button>
      <button type="button" class="pi-button pi-secondary" data-verdict="discuss">Discuss</button></div>${c.kind==="plan"?"":resolutionForm(b,c)}`}</div>`};
    });
  }
  function scheduleChoices(b){
    return b.stories.filter(s=>{
      const f=b.execution.forecasts?.[s.id];
      return f&&!f.resolution&&s.status!=="Deferred"&&!completedStates.includes(s.status)&&s.end===f.planned;
    });
  }
  function scheduleCards(b,today){
    return scheduleChoices(b).map(s=>{
      const f=b.execution.forecasts[s.id];
      const allowed=f.end>=today&&f.end<=b.end&&f.end>=s.start;
      return {key:"date-"+s.id,group:"decision",needs:true,title:s.title,meta:"Schedule change",at:f.at,
        body:`<strong>${esc(dateLabel(s.end))} → ${esc(dateLabel(f.end))}?</strong>
        <p>${display(f.evidence)}</p><form class="row" data-sp>${field("board",b.id)}${field("story",s.id)}${field("forecast",f.end)}
        ${allowed?btn("Approve new date","accept_forecast"):"Replanning required"}${btn("Keep approved date","keep_commitment",true)}</form>`};
    });
  }
  function poHealth(b){
    const ch=b.execution.channel;
    if(!ch)return b.po_online?"Awaiting confirmation":"Offline";
    const exchange=b.session_links?.find(l=>l.is_po)?.exchange;
    if(exchange&&!exchange.verified)return "PO · "+exchange.state;
    if(ch.offline||ch.receipt_error||ch.pending?.failed||ch.problem||Object.values(ch.issues||{}).includes("Retries exhausted"))return "Communication failure";
    if(ch.checked&&(!ch.live||Date.now()/1000-ch.checked>150))return "Offline";
    return ch.checked&&ch.received&&!ch.pending?"Two-way connected":"Awaiting confirmation";
  }
  function needsFollowUp(s){
    return s.resolution?.length&&(!completedStates.includes(s.status)||s.resolution.at(-1).label==="Conflicting evidence");
  }
  function resolutionView(s,inbox=false){
    const rows=s.resolution||[],r=rows[rows.length-1];
    if(!r)return "";
    const when=at=>new Date(at).toLocaleString("en-GB",{timeZone:"Europe/London",day:"numeric",month:"short",hour:"2-digit",minute:"2-digit"});
    const log=changes=>changes.slice().reverse().map(h=>`<p><small>${esc(when(h.at))}</small> · ${esc(h.label)} · ${display(readable(h.detail))}</p>`).join("");
    const due=r.due?" · "+esc(when(r.due))+" London":"";
    if(inbox)return `<p>${display(readable(r.detail))}</p>
      ${r.action?`<p class="decision-next">${display(r.action)}${due}</p>`:due}
      ${rows.length>1?`<details data-live-key="prior-${esc(s.id)}"><summary>Earlier updates · ${rows.length-1}</summary>${log(rows.slice(0,-1))}</details>`:""}`;
    return `<details class="sp-resolution"><summary>${display(s.title)} · ${esc(r.label)}${r.action?" · "+esc(r.action):""}${due}</summary>${log(rows)}</details>`;
  }
  // One inbox per mounted sprint. Stable keys survive polling and reordering.
  const inboxLabels={needs:"Needs you",decision:"Decisions",approval:"Approvals",info:"Info requests",follow:"Follow-ups",history:"Decision history",chat:"Team chat"};
  const inboxIcons={
    needs:"M6 4h12l4 10v6H2v-6zM2 14h6l2 3h4l2-3h6",
    decision:"M12 21V12M12 14L5 7M12 14l7-7M5 12V5h6M13 5h6v7",
    approval:"M12 2l8 3v6q0 7-8 11-8-4-8-11V5zM8 11l3 3 5-6",
    info:"M4 4h16v13H9l-5 4zM10 9a2 2 0 1 1 3 1.7l-1 1M12 14h.01",
    follow:"M4 11a8 8 0 1 1 2 7M4 5v6h6M8 12l3 3 5-6",
    history:"M3 11a9 9 0 1 1 2 7M3 5v6h6M12 7v6l4 2",
    chat:"M20 12a8 8 0 0 1-8 8H4l1-5a8 8 0 1 1 15-3M8 11h8M8 14h4"
  };
  const inboxIcon=k=>`<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="${inboxIcons[k]}"/></svg>`;
  let inboxRows=[],inboxBoard,inboxGroup="needs",inboxKey,inboxPage="home";
  function sprintInbox(b,today,chat){
    if(inboxBoard!==b.id){
      inboxBoard=b.id;inboxGroup="needs";inboxPage="home";inboxKey=null;
    }
    inboxRows=[...poDecisionCards(b),...scheduleCards(b,today)];
    for(const s of b.stories){
      const gap=b.execution.board_gaps?.[s.id];
      if(!completedStates.includes(s.status)&&s.status!=="Deferred"&&gap?.question)
        inboxRows.push({key:"gap-"+s.id,group:"info",needs:true,title:s.title,meta:s.owner||"PO",at:gap.at,
          body:`<p>${display(gap.question)}</p><button type="button" class="pi-button" data-gap-reply>Reply in team chat</button>`});
      if(needsFollowUp(s))inboxRows.push({key:"auto-"+s.id,group:"follow",title:s.title,
        meta:s.resolution.at(-1).label,at:s.resolution.at(-1).at,body:resolutionView(s,true)});
    }
    for(const [id,a] of managerReviews(b)){
      const m=b.execution.inbound?.[id];
      if(!m||["approved","external","obsolete","declined","answered","duplicate","simulated","recorded"].includes(b.execution.decision_register?.[id]?.state))continue;
      inboxRows.push({key:"flag-"+id,group:"follow",title:a.title||a.summary,meta:"AI suggests review",at:m.at,
        body:`<p>${display(a.summary)}</p><p class="decision-next">${display(a.next)}</p><details><summary>Original message</summary>${display(m.text)}</details>`});
    }
    inboxRows.push(...decisionHistory(b));
    inboxRows.sort((a,b)=>String(b.at||"").localeCompare(String(a.at||"")));
    const count=k=>inboxSelection(inboxRows,k).matches.length;
    const n=count("needs");
    if(inboxPage==="home"){
      inboxGroup=n?"needs":inboxRows.find(r=>r.group!=="history")?.group||inboxRows[0]?.group||"needs";
      inboxKey=null;
    }
    const button=(k,hint="")=>`<button type="button" data-inbox-group="${k}">${inboxIcon(k)}<span>${inboxLabels[k]}${hint?`<small>${hint}</small>`:""}</span>${k==="chat"?"":`<b>${count(k)}</b>`}</button>`;
    const ask=`<button type="button" class="pi-button ib-ask" data-inbox-group="chat">${inboxIcon("chat")} Ask the team</button>`;
    const title=r=>`<strong>${display(r.title)}</strong>`;
    const next=inboxRows.find(r=>r.needs);
    const tag=r=>`<div class="ib-tag ib-${r.group}">${inboxIcon(r.group)}${({decision:"Decision",approval:"Approval",info:"Info request",history:"History",follow:"Follow-up"})[r.group]}${r.at?`<time>${esc(dateLabel(r.at.slice(0,10)))}</time>`:""}</div>`;
    return `<section class="sp-feedback po-chat ib" aria-label="Sprint inbox">
      <div class="ib-heading" tabindex="-1"><h2>Sprint inbox</h2><button type="button" data-inbox-group="needs" class="ib-count ${n?"":"ib-clear"}">${n?n+(n===1?" needs you":" need you"):"No action needed"}</button>${ask}</div>
      <div class="ib-layout">
        <nav class="ib-nav" aria-label="Sprint inbox categories">
          ${button("needs")}${button("decision","Choose a direction")}${button("approval","Grant permission")}
          ${button("info","Team questions")}${button("follow","Team activity")}${button("history")}${button("chat")}
          <div class="ib-next">${next?`<button type="button" data-inbox-group="needs">Up next <span>View all →</span></button>
          <button type="button" data-next-item="${esc(next.key)}">${inboxIcon(next.group)}<span>${title(next)}<small>${member(next.meta)}</small></span></button>`:""}${ask}</div>
        </nav>
        <button type="button" class="ib-back" data-inbox-back>‹ Inbox</button>
        <div class="ib-queue" tabindex="-1"><h3></h3>
          ${inboxRows.map(r=>`<button type="button" data-inbox-item="${esc(r.key)}">${tag(r)}${title(r)}<small>${member(r.meta)}</small></button>`).join("")}
          <p class="mut" data-ib-empty>No items here.</p>
        </div>
        <div class="ib-reader" tabindex="-1">
          ${inboxRows.map(r=>`<div class="ib-detail po-decisions" data-item="${esc(r.key)}" hidden>${tag(r)}<small>${member(r.meta)}</small><h3>${display(r.title)}</h3>${r.body}</div>`).join("")}
          <div class="ib-empty" data-ib-empty>${inboxIcon("needs")}<h3>Nothing waiting here</h3>${ask}</div>
        </div>
        <div class="ib-chat" hidden>${chat}</div>
      </div></section>`;
  }
  function updateInbox(){
    const box=root.querySelector(".ib");
    if(!box)return;
    const chat=inboxPage==="chat";
    const {matches,selected}=inboxSelection(inboxRows,inboxGroup,inboxKey);
    if(inboxPage==="detail"&&inboxKey!==selected?.key)inboxPage="list";
    inboxKey=selected?.key;
    box.dataset.page=inboxPage;
    const visible=new Set(matches.map(r=>r.key));
    box.querySelector(".ib-queue h3").textContent=inboxLabels[inboxGroup];
    box.querySelector(".ib-back").textContent=inboxPage==="detail"?"‹ "+inboxLabels[inboxGroup]:"‹ Inbox";
    box.querySelector(".ib-chat").hidden=!chat;
    for(const el of box.querySelectorAll(".ib-queue,.ib-reader"))el.hidden=chat;
    for(const el of box.querySelectorAll("[data-ib-empty]"))el.hidden=!!selected;
    for(const el of box.querySelectorAll(".ib-nav > button"))
      el.setAttribute("aria-pressed",String(el.dataset.inboxGroup===(chat?"chat":inboxGroup)));
    for(const el of box.querySelectorAll("[data-inbox-item]")){
      el.hidden=!visible.has(el.dataset.inboxItem);
      el.setAttribute("aria-pressed",String(el.dataset.inboxItem===inboxKey));
    }
    for(const el of box.querySelectorAll(".ib-detail"))el.hidden=el.dataset.item!==inboxKey;
  }
  function navigateInbox(page,group=inboxGroup,key=inboxKey){
    const box=root.querySelector(".ib");
    if(!box)return;
    inboxPage=page;inboxGroup=group;inboxKey=key;
    updateInbox();
    const target=box.querySelector(page==="chat"?".talk-log":page==="detail"?".ib-reader":page==="list"?".ib-queue":".ib-heading");
    if(page==="chat")restorePosition(null);
    if(page==="list")box.querySelector(".ib-queue").scrollTop=0;
    if(page==="detail"||page==="list"){
      const detail=box.querySelector(".ib-detail:not([hidden])");
      if(detail)detail.scrollTop=0;
    }
    target?.focus({preventScroll:true});
    if(box.getBoundingClientRect().top<0||box.getBoundingClientRect().bottom>innerHeight)
      box.scrollIntoView({block:"start"});
  }

  function sprintChat(b,feed,today){
    const pending=progressPending(b);
    const label=poHealth(b),online=label==="Two-way connected";
    return sprintInbox(b,today,`<div class="talk-head"><h2>Ask the team</h2>${chip(label,online?"teal":"amber")}</div>
      <div class="talk-window"><div class="talk-log" role="log" aria-label="Sprint conversation" tabindex="0" aria-live="polite">${chatStream(feed,today)}</div>
      <button type="button" data-latest hidden>↓ Latest</button></div>
      ${!b.po_online?"Connect your PO to receive replies.":today>b.end?"Sprint ended":today<b.start?"Sprint has not started.":`
      <div class="suggest-grid"><button type="button" data-ask-po="${esc(sprintProgressQuestion)}" data-progress-board="${esc(b.id)}" title="Send a progress request to your PO" ${pending?"disabled":""}>${pending?"Update requested":"Progress update"}</button>
      <button type="button" data-ask-po="What is blocked, who owns each blocker and what is the next step?">Blockers</button>
      <button type="button" data-inbox-group="needs">My decisions</button></div>
      <div data-discussion hidden><span></span> <button type="button" class="pi-button pi-secondary" data-stop-discussion>Cancel</button></div>
      <form data-sp data-po-chat><small data-send-state role="status" aria-live="polite" hidden></small>${field("board",b.id)}
      <div class="mention-menu" id="sprint-mentions" role="listbox" aria-label="Team members" hidden></div>
      <textarea name="note" aria-label="Message the team" aria-autocomplete="list" aria-controls="sprint-mentions" placeholder="Ask or @mention…" rows="1" maxlength="3000" required></textarea>
      <button name="action" value="sprint_chat" class="chat-send" aria-label="Send message" title="Send message"><svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M12 20V4m-7 7 7-7 7 7"/></svg></button></form>`}
    `);
  }
  function sprintSettings(b,today){
    const channel=b.execution.channel;
    const routing=b.execution.routing;
    const routes=Object.entries(b.execution.handoffs||{}).reverse();
    const attention=routes.filter(([,r])=>r.restricted||r.hold||(!r.answered&&Object.values(r.issues).includes("Retries exhausted"))).length;
    const candidate=Object.entries(b.execution.inbound||{}).reverse().find(([id,m])=>!b.execution.handoffs?.[id]&&/^(?:(?:founder action needed|your step)\s*:\s*)?(?:to\s*:|(?:please\s+)?(?:paste|post|send|forward)\s+)/i.test(m.text));
    const issue=channel?.offline||channel?.problem||channel?.issues?.PO;
    const label=poHealth(b),online=label==="Two-way connected";
    return `<section class="spbox"><div class="section-title"><h2>Delegated Authority</h2><a href="#/sprints/${encodeURIComponent(b.team)}/${encodeURIComponent(b.id)}/settings/authority">Review sprint limits ↗</a></div><p class="mut">${esc(b.authority_source||"Team policy not confirmed")} · <a href="#/settings/authority/${encodeURIComponent(b.team)}">Team settings ↗</a></p></section><section class="spbox"><h2>PO &amp; handoffs</h2>
      <p>${esc(b.po_peer||"Product owner")} · <a href="#/settings/connections/${encodeURIComponent(b.team)}">Team connections ↗</a></p>
      <div class="po-tools">
      ${today>=b.start&&today<=b.end&&b.po_online?`<div class="po-link">
        ${channel?chip(esc(label),online?"teal":"amber"):""}
        ${!channel||channel.problem||issue==="Retries exhausted"||issue==="Check the paired PO connector"?`<form data-sp>${field("board",b.id)}${btn(channel?"Reconnect PO":"Enable PO updates","connect_po_channel",true)}</form>`:""}
      </div>`:""}
      ${online&&today<=b.end?`<div class="po-link">
        <form data-sp>${field("board",b.id)}${routing?.enabled?btn("Pause handoffs","pause_handoffs",true):btn("Enable handoffs","enable_handoffs",true)}</form>
        ${routing?.enabled?chip(routing.answered?"PO notified":routing.issues.PO||"Notifying PO",routing.answered?"teal":"amber"):""}
        ${!routing?.enabled&&candidate?`<form data-sp>${field("board",b.id)}${field("include",candidate[0])}${btn("Enable & review last request","enable_handoffs",true)}</form>`:""}
      </div>`:""}
      </div>
      ${routes.length?`<details class="po-routes" data-live-key="po-routes"><summary>Handoffs · ${routes.length}${attention?` <span>· ${attention} need${attention===1?"s":""} review</span>`:""}</summary>
      ${routes.map(([id,r])=>`<details class="po-route" data-live-key="route-${esc(id)}"><summary>${member("PO")} → ${member(r.recipient)} · ${display(r.hold||(r.answered?"Acknowledged":Object.values(r.issues)[0]||"Queued"))}${r.restricted?" · Approval held":""}</summary>
        ${r.message?`<p>${display(r.message)}</p>`:""}${r.summary?`<p>${display(r.summary)}</p>`:""}
        <details data-live-key="original-${esc(id)}"><summary>Original PO request</summary><p>${display(b.execution.inbound[id].text)}</p></details></details>`).join("")}</details>`:""}
    </section>${autonomyPanel(b)}
      <section class="spbox"><h3>Team monitoring</h3>
      <form class="row" data-sp>${field("board",b.id)}
        <label>Local check (minutes)<input name="check" type="number" min="1" max="60" required value="${Number(b.coordination?.check||5)}"></label>
        <label>Ask PO after inactivity (minutes)<input name="stall" type="number" min="1" max="1440" required value="${Number(b.coordination?.stall||30)}"></label>
        ${btn("Save for this team","coordination_settings")}</form>
        <small>Local checks use no AI. Up to two reminders per unchanged work state each day.</small></section>`;
  }
  function dailyBrief(b){
    const d=b.daily_brief;
    if(!d)return "";
    const c=d.check, primary=d.risks[0], decisions=(b.decision_cards||[]).filter(v=>!v.routine);
    const item=r=>`<div class="brief-line"><div><strong>${display(r.title)}</strong>
      <small>${member(r.owner)} · ${esc(r.status)}${r.due?" · "+esc(dateLabel(r.due)):""}${r.forecast?" → "+esc(dateLabel(r.forecast)):""}</small>
      ${r.note?`<details><summary>Board note</summary>${display(r.note)}</details>`:""}</div>${chip(r.reason,"amber")}</div>`;
    return `<details class="spbox daily-brief" data-live-key="brief-${esc(b.id)}">
      <summary><span><small>Daily brief · ${esc(dateLabel(d.date))}</small>
      <strong>${primary?member(primary.owner)+" · "+display(primary.title):d.undated?d.undated+" missing target dates":d.done+" of "+d.total+" complete"}</strong></span>
      <span>${chip(d.outlook,d.outlook==="Complete"?"teal":primary?"amber":"slate")}
      ${primary?esc(d.risks.length)+" flagged":""}${c?" · "+esc(c.status):""}${decisions.length?" · "+decisions.length+" in register":""} ▾</span></summary>
      <div class="brief-line"><span>${d.done} of ${d.total} complete · ${d.undated} without targets</span>
      <span>Schedule outlook · ${esc(d.outlook)}</span></div>
      ${d.risks.map(item).join("")}
      ${c?`<div class="brief-line"><div><small>Recovery check · ${esc(dateLabel(c.at.slice(0,10)))} · ${esc(c.status)}</small>${c.reply?`<details data-live-key="recovery-${esc(b.id)}"><summary>Read PO update</summary>${display(c.reply)}</details>`:""}</div></div>`:""}
      ${d.dependencies.map(p=>`<details class="brief-peer"><summary>${esc(p.team)} · ${esc(p.status)} · ${esc(dateLabel(p.at.slice(0,10)))}</summary>
        ${p.assessment!=="Unknown"?chip(p.assessment,p.assessment==="At risk"?"amber":"slate"):""} ${display(p.detail||p.question)}</details>`).join("")}
      ${decisions.length?`<button type="button" class="pi-button pi-secondary" data-brief-decisions>Review decisions ↓</button>`:""}
    </details>`;
  }
  function sprintScope(b){
    const {groups,deferred,committed,featureCount}=sprintScopeModel(b.stories);
    const labels=["Done","In review","In progress","To do","Blocked",...deploymentStates];
    const number=(n,label)=>n+" "+label+(n===1?"":"s");
    const name=(v,fallback)=>scopeTitles.get(v)||String(v||"").replace(/^(?:EP|FT|ST)-[\w-]+\s*(?:[·:–—-]\s*)?/i,"").trim()||readable(v)||fallback;
    const key=(...parts)=>esc(JSON.stringify(["scope",b.id,...parts]));
    const mark=status=>`<i class="ss-dot ss-${labels.indexOf(status)}"></i>`;
    function meter(rows){
      const {counts,done,percent}=sprintScopeStats(rows);
      return `<span class="ss-progress"><span class="ss-track" role="img" aria-label="${esc([...counts].map(([state,n])=>state+' '+n).join(', '))}">${labels.map((state,i)=>counts.has(state)?`<i class="ss-${i}" style="flex:${counts.get(state)}"></i>`:"").join("")}</span><b>${percent??"–"}${percent===null?"":"%"}</b><span>${done}/${rows.length} done</span></span>`;
    }
    function story(s){
      const held=s.status==="Deferred",title=name(s.title,"Untitled story");
      const newerResult=s.result_record?.at>(b.execution?.board_gaps?.[s.id]?.at||s.updated||"")&&!completedStates.includes(s.status);
      const meta=held?[name(s.epic,"Unlinked epic"),name(s.feature,"Unlinked feature")]:
        [labelFor(s.owner)||"Unassigned",Number.isFinite(s.hours)?s.hours+"h":"Estimate pending",s.start&&s.end?dateLabel(s.start)+" – "+dateLabel(s.end):""];
      return `<details class="ss-story" data-live-key="${key("story",s.id)}"><summary>
        <span>${esc(title)}</span><span class="ss-state">${mark(s.status)}${esc(s.status)}</span></summary>
        <div class="ss-info">${esc(meta.filter(Boolean).join(" · "))}</div>
        ${s.note&&!newerResult&&!(b.execution?.board_gaps?.[s.id]?.at>(s.note_at||s.updated))?`<p>${s.note_at?`<small>PO · ${esc(dateLabel(s.note_at.slice(0,10)))} · ${esc(londonTime(s.note_at))}</small> `:""}${display(readable(s.note))}</p>`:""}
        ${s.previous_note?`<details><summary>Earlier story note</summary><p>${display(readable(s.previous_note))}</p></details>`:""}
        ${s.acceptance?`<small>Acceptance criteria</small><p>${display(readable(s.acceptance))}</p>`:""}
        ${s.result_record?`<details><summary>Evidence received · ${esc(londonTime(s.result_record.at))} London</summary><p>${display(s.result_record.text)}</p></details>`:""}
        ${resolutionView(s)}
        ${s.acceptance_history?.length?`<details><summary>Acceptance history</summary>${s.acceptance_history.map(a=>`<p>${esc(a.at.slice(0,10))} · PO · ${display(a.scope)}</p><p>${display(a.reason)}</p>`).join("")}</details>`:""}
        ${s.backlog_receipt?`<p><a href="#/backlog/decisions/${encodeURIComponent(s.backlog_receipt.id)}">PO backlog decisions · ${esc(s.backlog_receipt.count)} ↗</a></p>`:""}
        ${s.backlog_followups?`<a href="#/backlog/followups/${encodeURIComponent(b.id)}/${encodeURIComponent(s.id)}">Backlog follow-ups · ${Object.keys(s.backlog_followups).length} ↗</a>`:""}
        ${!newerResult&&b.execution?.board_gaps?.[s.id]?.at>=(s.note_at||s.updated)&&!completedStates.includes(s.status)?`<p>PO check · ${display(b.execution.board_gaps[s.id].reason)}</p>`:""}
        ${s.existing_id&&(S[s.existing_id]||scopeTitles.has(s.existing_id))?backlogLink(s.existing_id,"Backlog ↗"):""}</details>`;
    }
    function branch(level,title,rows,keys,inside){
      const {hours,counts}=sprintScopeStats(rows),blocked=counts.get("Blocked");
      return `<details class="ss-branch" data-live-key="${key(...keys)}"><summary>
        <span class="ss-name"><small>${level}</small><strong>${esc(title)}</strong></span>
        <span class="ss-meta">${blocked?`<span class="ss-state">${mark("Blocked")}${blocked} blocked</span>`:""}${hours===null?"":hours+"h"}</span>
        ${meter(rows)}</summary><div class="ss-children">${inside}</div></details>`;
    }
    const {counts}=sprintScopeStats(committed);
    return `<section class="spbox sprint-scope" aria-label="Sprint scope">
      <div class="ss-top"><h2>Sprint scope</h2><span>${number(groups.size,"epic")} · ${number(featureCount,"feature")} · ${committed.length} ${committed.length===1?"story":"stories"}</span></div>
      <div class="ss-key">${labels.filter(s=>counts.has(s)).map(s=>`<span>${mark(s)}${counts.get(s)} ${s.toLowerCase()}</span>`).join("")}</div>
      ${[...groups].map(([e,g])=>branch("Epic",name(e,"Unlinked epic"),g.rows,["epic",e],
        [...g.features].map(([f,rows])=>branch("Feature",name(f,"Unlinked feature"),rows,["feature",e,f],rows.map(story).join(""))).join(""))).join("")||"<p>No committed stories</p>"}
      ${deferred.length?`<details class="ss-deferred" data-live-key="${key("deferred")}"><summary>Deferred work · ${deferred.length}</summary><div class="ss-children">${deferred.map(story).join("")}</div></details>`:""}</section>`;
  }
  let sprintView=location.hash.endsWith("/settings")?"settings":"home";
  function boardView(b){
    if(b.phase==="review"){
      const brief=data.briefs.find(item=>item.board===b.id||item.id===b.brief_id);
      if(brief)return proposal(brief);
    }
    const today=new Intl.DateTimeFormat("sv-SE",{timeZone:"Europe/London"}).format(new Date());
    const plan=b.plan, members=Object.entries(plan?.members||{}), rows=Object.values(plan?.members||{});
    const group=status=>b.stories.filter(s=>s.status===status);

    const lane=t=>`<section class="splane" data-lane="${esc(t)}"><div>${chip(t+"  "+group(t).length,hc(t==="Blocked"?"Off track":completedStates.includes(t)?"Delivered":t==="In progress"?"At risk":"Unknown"))}</div>${group(t).map(s=>card(s,b)).join("")}</section>`;
    if(!b.execution||!plan)return `<section class="spbox"><small>${range(b)}</small><h2>${display(plan?.goal||"Sprint planning")}</h2><p>${display(b.waiting||plan?.success||"Waiting for PO")}</p></section>${plan?sprintScope(b):""}<div class="${plan?"splanes":"spproposed"}">${(plan?states:["Proposed"]).map(lane).join("")}</div>`;
    const brief=data.briefs.find(f=>f.id===b.brief_id);
    const feed=sprintFeed(b,brief,data.standups||[]);
    return `${sprintIntro(b,feed,today)}
      <div data-sprint-pane="home" ${sprintView==="home"?"":"hidden"}>${dailyBrief(b)}${sprintScope(b)}${sprintChat(b,feed,today)}</div>
      <div data-sprint-pane="board" ${sprintView==="board"?"":"hidden"}>
      <div class="spbox"><h2>Sprint goal</h2><p>${display(plan.goal)}</p><p>${display(plan.success)}</p></div>
      <div class="${plan?"splanes":"spproposed"}">${(plan?states:["Proposed"]).map(lane).join("")}</div>
      ${plan?`<div class="spgrid"><div class="spbox"><h2>Team capacity</h2>${members.map(([name,m])=>`<p>${member(name)}${labelFor(name)===m.role?"":" · "+esc(m.role)} · ${m.assigned}/${m.available}h${bar(m.assigned,m.available)}</p>`).join("")}</div>
      <div class="spbox">${b.reviewed?`<small>PO backlog review</small><p>${display(b.reviewed)}</p>`:""}${["risks","dependencies","confidence","done"].map(k=>`<small>${k==="done"?"Definition of done":k}</small><p>${display(plan[k])}</p>`).join("")}</div></div>${group("Deferred").length?lane("Deferred"):""}`:""}
      </div>
      <div data-sprint-pane="settings" ${sprintView==="settings"?"":"hidden"}>
      ${sprintSettings(b,today)}
      ${b.kickoff_review?.conditional?`<details class="spbox"><summary>Conditions at kickoff · ${b.kickoff_review.passed}/${b.kickoff_review.total} checks passed</summary>
        <p>Separate permissions still apply.</p>
        ${[...b.kickoff_review.open_checks,...b.kickoff_review.alignment.map(id=>"Alignment · "+(b.stories.find(s=>s.id===id)?.title||"Review needed")),...(b.holds||[])].map(x=>`<p>${display(readable(x))}</p>`).join("")}</details>`:""}
      <details class="spbox"><summary>Activity · ${b.activity.length}</summary>${b.activity.slice().reverse().map(a=>`<p>${esc(a.time)} · ${member(a.actor)} · ${display(a.event)}</p>`).join("")}</details></div>`;
  }
  function paint(){
    $("#fresh").textContent="Sprint data · "+new Date().toLocaleTimeString("en-GB");
    const savedThreads=new Map([...root.querySelectorAll("[data-thread]")].map(el=>[el.dataset.thread,el]));

    const today=new Date().toLocaleDateString("sv-SE",{timeZone:"Europe/London"});
    const {tabs,selected,older}=sprintTabs(data,requested,today,sprintReadiness);
    if(selected&&selected.id!==requested){
      requested=selected.id;
      history.replaceState(null,"",base+"/"+encodeURIComponent(requested)+(sprintView==="settings"?"/settings":""));
    }
    const links=tabs.map(tab=>{
      const repeat=tabs.some(t=>t!==tab&&t.name===tab.name);
      const title=repeat&&tab.end?tab.name+" · "+dateLabel(tab.end):tab.name;
      const tone=tab.status==="Active"?"active":tab.priority===3?"past":
        ["Decision needed","Blocked","Paused"].includes(tab.status)?"attention":"planning";
      return `<a href="${base}/${encodeURIComponent(tab.id)}" ${tab===selected?'aria-current="page"':""}
        title="${tab.end?range(tab.period):esc(tab.name)}"><b>${esc(title)}</b><span class="st-${tone}">· ${tab.status}</span></a>`;
    }).join("");
    const content=!selected?'<section class="spbox"><h2>No sprints yet</h2><p class="mut">Choose a sprint and ready stories to begin planning.</p><a href="#/backlog">Open backlog →</a></section>':
      selected.board?boardView(selected.board):proposal(selected.brief);
    $("#spView").innerHTML=`<nav class="sprint-tabs" aria-label="Team sprints">
      <button type="button" class="pi-button" data-choose-ready>+ Plan sprint</button>
      ${links}${selected?'<a class="st-backlog" href="#/backlog">Backlog ↗</a>':""}
      </nav>${content}${teamDetails(older)}`;
    updateInbox();
    const jump=root.querySelector("[data-inbox-jump]");
    if(jump){
      const n=inboxSelection(inboxRows,"needs").matches.length;
      jump.textContent="Sprint inbox"+(n?" · "+n:"")+" ↓";
    }
    for(const el of root.querySelectorAll("[data-conversation]")){
      const id=el.dataset.conversation;
      const brief=data.briefs.find(b=>b.id===id);
      const oldThread=savedThreads.get(id);
      if(oldThread){
        oldThread.dataset.review=brief?.board||"";
        el.querySelector("[data-thread]").replaceWith(oldThread);
      }
      restoreChat(el.querySelector("[data-thread]"),brief);
    }
  }
  async function refresh(body,id,force=false){
    if(!root.isConnected||busy)return;
    clearTimeout(timer);
    busy=true;
    try{
      const previous=id&&data.briefs.find(b=>b.id===id);
      const start=previous&&(data.boards.find(b=>b.id===previous.board)?.start||previous.draft?.window?.id||previous.requested_start);
      const result=id&&!(["send_decisions","review_staffing"].includes(body?.action))?await sendPlanningUpdate(piRequest,id,body,start,()=>root.isConnected):
        await piRequest("sprints?team="+encodeURIComponent(team.id),body);
      if(!root.isConnected)return;
      $("#spError").textContent="";
      if(result.selected&&requested!==result.selected){location.hash=base+"/"+result.selected;return}
      if(body?.action==="revise"&&requested&&!result.boards.some(b=>b.id===requested)){
        const previousBrief=data.briefs.find(b=>b.board===body.board);
        if(previousBrief){location.hash=base+"/"+encodeURIComponent(previousBrief.id);return}
      }
      const token=result.token;
      delete result.token;
      // The user may have started typing while the background read was in flight.
      const composer=root.querySelector("[data-po-chat]");
      const note=composer?.elements.note;
      const sending=body?.action==="sprint_chat"||body?.decision==="discuss";
      const focused=note&&document.activeElement===note;
      const position=sending?null:conversationPosition();
      const inboxOffsets=[...root.querySelectorAll(".ib-queue,.ib-detail:not([hidden])")].map(el=>[el.dataset.item,el.scrollTop]);
      const keepDraft=composer&&(askingProgress||!sending||note.value!==body.note);
      if(!body&&!force&&data&&[...root.querySelectorAll("[data-feedback] textarea")].some(el=>el.value||el===document.activeElement)){
        for(const thread of root.querySelectorAll("[data-thread]")){
          const brief=result.briefs.find(b=>b.id===thread.dataset.thread);
          if(brief){
            restoreChat(thread,brief);
            const card=thread.closest(".founder-grid")?.querySelector(".score-card");
            const board=result.boards.find(b=>b.id===brief.board);
            const bar=[...root.querySelectorAll("[data-session]")].find(x=>x.dataset.session===brief.id);
            if(bar&&!bar.querySelector("details[open]"))bar.outerHTML=planningControls(brief,board);
            if(card&&(!board||board.phase==="review")&&!card.querySelector("details[open]"))
              card.outerHTML=readinessCard(sprintReadiness(board,brief),board);
          }
        }
        return;
      }
      if(body||!data||JSON.stringify(result)!==JSON.stringify(data)){
        const drafts=new Map([...root.querySelectorAll("[data-feedback]")].filter(el=>el.dataset.feedback!==id).map(el=>[el.dataset.feedback,{text:el.elements.note.value,choices:el._choices,staffing:el.dataset.staffing,review:el.dataset.review}]));
        const expanded=new Set([...root.querySelectorAll(".execution-panel details[open],.sprint-scope details[open],.po-chat details[open]")].map(el=>el.dataset.liveKey));
        data=result;
        for(const brief of data.briefs)for(const s of brief.backlog_scope||[]){
          scopeTitles.set(s.id,s.title);
          scopeTitles.set(s.epic,s.epic_title);
          scopeTitles.set(s.feature,s.feature_title);
        }
        paint();
        for(const el of root.querySelectorAll(".execution-panel details[data-live-key],.sprint-scope details[data-live-key],.po-chat details[data-live-key]")){
          if(expanded.has(el.dataset.liveKey))el.open=true;
        }
        const freshComposer=root.querySelector("[data-po-chat]");
        if(keepDraft&&freshComposer&&composer.elements.board.value===freshComposer.elements.board.value){
          if(composer.dataset.request)root.querySelector("[data-discussion]").replaceWith(composer.closest(".po-chat").querySelector("[data-discussion]"));
          freshComposer.replaceWith(composer);
        }
        if(focused||sending)root.querySelector("[data-po-chat] textarea")?.focus({preventScroll:true});
        restorePosition(position);
        for(const el of root.querySelectorAll(".ib-queue,.ib-detail:not([hidden])"))
          el.scrollTop=inboxOffsets.find(([key])=>key===el.dataset.item)?.[1]||0;
        for(const f of root.querySelectorAll("[data-feedback]")){
          const value=drafts.get(f.dataset.feedback);
          if(value?.text){f._choices=value.choices;f.dataset.staffing=value.staffing||"";f.dataset.review=value.review||"";f.elements.note.value=value.text;f.elements.note.dispatchEvent(new Event("input",{bubbles:true}))}
        }
        if(id){
          const thread=[...root.querySelectorAll("[data-thread]")].find(el=>el.dataset.thread===id);
          if(thread){
            const parent=thread.closest(".other-sprint");
            if(parent)parent.open=true;
            thread.querySelector("[data-live]").textContent=result.briefs.find(b=>b.id===id)?.planning?.state==="running"?"Update saved for the PO…":"Saved for the next planning session.";
            thread.parentElement.scrollIntoView({block:"nearest"});
          }
        }
        showMailStatus();
        clearTimeout(progressTimer);
        void pollProgress(++progressGeneration);
      }
      if(token){
        const dialog=document.createElement("dialog");
        dialog.className="sp spbox";
        dialog.innerHTML=`<h2>Private sprint inbox</h2><p>Give only the selected PO bot these instructions. This key is shown once.</p><textarea readonly rows="7"></textarea><button class="pi-button">Close</button>`;
        dialog.querySelector("textarea").value="Poll "+location.origin+"/api/pi/bot with GET and Authorization: Bearer "+token+". Follow sprints.brief_instructions for founder briefs and POST plan and progress JSON to that same endpoint with the same authorization. Keep the key private.";
        dialog.querySelector("button").onclick=()=>dialog.close();
        dialog.onclose=()=>dialog.remove();
        document.body.append(dialog);dialog.showModal();
      }
    }catch(e){
      if(root.isConnected){
        const state=body?.action==="sprint_chat"&&root.querySelector("[data-send-state]");
        if(state){
          state.hidden=false;
          state.textContent="Send not confirmed. "+e.message;
          state.scrollIntoView({block:"nearest"});
        }else{$("#spError").textContent=e.message;$("#spError").scrollIntoView({block:"nearest"})}
      }
    }
    finally{
      busy=false;
      if(root.isConnected)timer=setTimeout(function poll(){
        if([...root.querySelectorAll(".resolve-choice[open]")].some(el=>el.getClientRects().length)||[...root.querySelectorAll("form:not([data-feedback]):not([data-po-chat]) textarea[name=note]")].some(n=>n.value)||root.querySelector("details[open]:not(.sp-feedback):not(.sp-feedback details):not(.execution-panel details):not(.sprint-scope details)")||root.querySelector("input:focus,textarea:focus:not([name=note])")||root.querySelector("textarea[name=brief]")?.value)timer=setTimeout(poll,3000);
        else refresh();
      },data?.briefs.some(b=>b.planning?.state==="running")?2000:7000);
    }
  }
  function closeMentions(note){
    const menu=note.form.querySelector(".mention-menu");
    menu.hidden=true;menu.replaceChildren();
    note.removeAttribute("aria-activedescendant");
    delete note._mention;
  }
  function showMentions(note){
    const match=mentionChoices(team,note.value,note.selectionStart);
    if(!match||note.selectionEnd!==note.selectionStart||!match.people.length)return closeMentions(note);
    const menu=note.form.querySelector(".mention-menu");
    note._mention={...match,index:0};
    menu.innerHTML=match.people.map((p,i)=>`<div id="sp-person-${i}" role="option" data-person="${i}" aria-selected="${i===0}">
      <b aria-hidden="true">${esc(p.name.slice(0,1).toUpperCase())}</b><span>${esc(p.name)}</span>${p.role&&p.name!==p.role?`<small>${esc(p.role)}</small>`:""}</div>`).join("");
    menu.hidden=false;menu.scrollTop=0;
    note.setAttribute("aria-activedescendant","sp-person-0");
  }
  function chooseMention(note,index){
    const match=note._mention,p=match?.people[index];
    if(!p)return;
    const text="@"+p.name+" ";
    if(note.value.length+text.length-match.end+match.start>note.maxLength)return;
    note.setRangeText(text,match.start,match.end,"end");
    note.focus({preventScroll:true});
    note.dispatchEvent(new Event("input",{bubbles:true}));
    closeMentions(note);
  }
  root.addEventListener("mousedown",e=>{if(e.target.closest("[data-person]"))e.preventDefault()});
  root.addEventListener("focusout",e=>{
    const note=e.target;
    if(note._mention)setTimeout(()=>{if(note.isConnected&&document.activeElement!==note)closeMentions(note)},180);
  });
  root.onclick=async e=>{
    if(e.target.closest("[data-inbox-jump]")){
      const home=root.querySelector('[data-sprint-view="home"]');
      if(sprintView!=="home")home.click();
      navigateInbox("home",inboxRows.some(r=>r.needs)?"needs":inboxRows[0]?.group||"needs",null);
      root.querySelector(".ib")?.scrollIntoView({block:"start"});
      return;
    }
    const ib=e.target.closest("[data-inbox-group],[data-brief-decisions],[data-inbox-item],[data-inbox-back],[data-next-item],[data-gap-reply]");
    if(ib){
      const group=ib.dataset.inboxGroup;
      if(ib.hasAttribute("data-gap-reply")){
        const note=root.querySelector("[data-po-chat] textarea");
        if(note?.form.dataset.request||note?.value.trim()){
          if(!confirm("Replace the current draft with a reply to this question?"))return;
          delete note.form.dataset.request;delete note.form.dataset.revision;
          root.querySelector("[data-discussion]").hidden=true;
        }
        if(note){
          note.value=ib.closest(".ib-detail").querySelector("h3").textContent+" — ";
          note.dispatchEvent(new Event("input",{bubbles:true}));
        }
        navigateInbox("chat");note?.focus();
      }else if(ib.hasAttribute("data-inbox-back"))navigateInbox(inboxPage==="detail"?"list":"home");
      else if(ib.dataset.nextItem)navigateInbox("detail","needs",ib.dataset.nextItem);
      else if(ib.dataset.inboxItem)navigateInbox("detail",inboxGroup,ib.dataset.inboxItem);
      else if(group==="chat")navigateInbox("chat");
      else navigateInbox("list",group||"needs",null);
      return;
    }
    const option=e.target.closest("[data-person]");
    if(option){chooseMention(option.closest("form").elements.note,Number(option.dataset.person));return}
    if(e.target.matches("[data-po-chat] textarea")&&e.target._mention)showMentions(e.target);
    const pane=e.target.closest("[data-sprint-view]");
    if(pane){
      sprintView=pane.dataset.sprintView;
      history.replaceState(null,"",base+"/"+encodeURIComponent(requested)+(sprintView==="settings"?"/settings":""));
      root.querySelectorAll("[data-sprint-view]").forEach(n=>n.setAttribute("aria-pressed",String(n===pane)));
      root.querySelectorAll("[data-sprint-pane]").forEach(n=>n.hidden=n.dataset.sprintPane!==sprintView);
      if(sprintView==="home")restorePosition(null);
      return;
    }
    if(e.target.closest("[data-latest]")){restorePosition(null);return}
    if(e.target.closest("[data-stop-discussion]")){
      const form=root.querySelector("[data-po-chat]");
      delete form.dataset.request;delete form.dataset.revision;
      form.elements.note.value="";root.querySelector("[data-discussion]").hidden=true;return;
    }
    const verdict=e.target.closest("[data-verdict]");
    if(verdict){
      const card=verdict.closest("[data-decision]"),decision=verdict.dataset.verdict;
      const request=card.dataset.decision,revision=card.dataset.revision;
      if(decision==="discuss"){
        const form=root.querySelector("[data-po-chat]");
        if(!form)return;
        const note=form.elements.note;
        if(note.value.trim()&&!confirm("Replace your current draft with a question about this request?"))return;
        navigateInbox("chat");
        const banner=form.closest(".po-chat").querySelector("[data-discussion]");
        banner.hidden=false;banner.querySelector("span").textContent="Discussing · "+card.closest(".ib-detail").querySelector("h3").textContent.slice(0,80);
        form.dataset.request=request;form.dataset.revision=revision;
        const current=data.boards.find(b=>b.id===requested)?.decision_cards?.find(c=>c.id===request);
        note.value=current?teamText(founderContext(current).question):"What do you recommend for this request?";
        note.dispatchEvent(new Event("input",{bubbles:true}));note.focus();
        return;
      }
      if(busy){$("#spError").textContent="Refreshing the sprint. Try again shortly.";return}
      if(decision==="record_yes"||decision==="record_no"){
        const item=data.boards.find(b=>b.id===requested)?.decision_cards?.find(c=>c.id===request&&c.revision===revision);
        if(!item?.record_only||!confirm((item.simulation?"Simulation only. ":"Record only. ")+(decision==="record_yes"?"Approve":"Decline")+" this proposal?\n\n"+(item.question||item.text)+"\n\nNo dispatch or spending."))return;
        refresh({team:team.id,board:requested,action:"po_decision",decision,request,revision});return;
      }
      if(decision==="confirm_scope"){
        const current=data.boards.find(b=>b.id===requested)?.decision_cards?.find(c=>c.id===request&&c.revision===revision);
        const approval=current?.confirmation;
        if(!approval)return;
        if(approval.member){
          if(!confirm(approval.label+"?\n\n"+approval.scope+"\n\nOriginal PO request\n"+current.text+"\n\nSend this decision to the PO? This does not start tests or change standing permissions."))return;
          refresh({team:team.id,board:requested,action:"po_decision",decision,request,revision,phrase:approval.phrase});return;
        }
        const phrase=prompt("Send this one-time decision to the PO?\n\n"+approval.scope+"\n\nOriginal request\n"+current.text+"\n\nType exactly: "+approval.phrase);
        if(phrase===null)return;
        if(phrase!==approval.phrase){$("#spError").textContent="Confirmation did not match. Nothing sent.";return}
        refresh({team:team.id,board:requested,action:"po_decision",decision,request,revision,phrase});return;
      }
      if(decision==="resolve"){
        const outcome=card.querySelector("[data-outcome]");
        if(!outcome.reportValidity())return;
        refresh({team:team.id,board:requested,action:"po_decision",decision,request,revision,resolution:outcome.value,
          evidence:card.querySelector(".decision-proof input:checked")?.value||"",note:card.querySelector("[data-resolution-note]")?.value||""});
        return;
      }
      if(decision==="assess"){
        refresh({team:team.id,board:requested,action:"po_decision",decision,request,revision});return;
      }
      const panel=card.closest(".ib-detail");
      const scope=[panel.querySelector("h3").textContent,panel.querySelector("small").textContent,
        panel.querySelector("time")?.textContent].filter(Boolean).join(" · ");
      if(!confirm((decision==="approve"?"Approve once? ":"Decline this request? ")+scope+" No push, merge, rehearsal or deployment."))return;
      refresh({team:team.id,board:requested,action:"po_decision",decision,request,revision});return;
    }
    const suggest=e.target.closest("[data-ask-po]");
    if(suggest){
      if(suggest.dataset.progressBoard){
        if(askingProgress||suggest.disabled)return;
        const board=suggest.dataset.progressBoard;
        askingProgress=true;
        suggest.disabled=true;
        suggest.textContent="Sending…";
        try{
          while(busy&&root.isConnected)await new Promise(resolve=>setTimeout(resolve,40));
          const current=data.boards.find(b=>b.id===board);
          if(!root.isConnected||!current||progressPending(current)||
              root.querySelector("[data-progress-board]")?.dataset.progressBoard!==board)return;
          await refresh({action:"sprint_chat",team:team.id,board,version:current.version,note:sprintProgressQuestion},undefined,true);
        }finally{
          askingProgress=false;
          const button=root.querySelector("[data-progress-board]");
          if(button?.dataset.progressBoard===board){
            button.disabled=progressPending(data.boards.find(b=>b.id===board));
            button.textContent=button.disabled?"Update requested":"Progress update";
          }
        }
        return;
      }
      const note=suggest.closest(".po-chat").querySelector("[data-po-chat] textarea");
      if(!note.value.trim())note.value=suggest.dataset.askPo;
      note.dispatchEvent(new Event("input",{bubbles:true}));
      note.focus();
      return;
    }
    const jump=e.target.closest("[data-next-answer]");
    if(jump){
      const group=jump.closest("[data-choices]");
      const rows=[...group.querySelectorAll(".answer-row")];
      const from=Number(group.dataset.last??-1);
      const row=rows.slice(from+1).concat(rows.slice(0,from+1)).find(el=>!el.querySelector('[aria-pressed="true"]'));
      if(row){
        group.dataset.last=String(rows.indexOf(row));
        const extra=row.closest(".extra-choices");
        if(extra)extra.open=true;
        row.scrollIntoView({block:"nearest"});
        row.querySelector("summary").focus({preventScroll:true});
      }
      return;
    }
    const past=e.target.closest("[data-past-chat]");
    if(past){
      const b=data.briefs.find(x=>x.id===past.dataset.brief),t=b.decision_chats[past.dataset.pastChat];
      discussDecision(b,data.boards.find(x=>x.id===b.board),{title:t.title,recommendation:t.proposal},t);return;
    }
    const choice=e.target.closest("[data-answer],[data-review]");
    if(choice){
      const group=choice.closest("[data-choices]");
      const form=group.closest(".founder-grid").querySelector("[data-feedback]");
      const note=form.elements.note;
      if(note.readOnly)return;
      if(choice.hasAttribute("data-review")){
        note.focus({preventScroll:true});
        form.scrollIntoView({block:"center",behavior:"smooth"});
        return;
      }
      const index=+choice.dataset.index;
      group.dataset.last=String(index);
      const item=decisionSets.get(group.dataset.choices)[index];
      const chosen=form._choices??=new Map(),old=chosen.get(index);
      const pick=choice.dataset.answer;
      if(pick==="discuss"){
        const b=data.briefs.find(x=>x.id===group.dataset.choices);
        if(old){
          note.value=changeDecisionDraft(note.value,old.line,"",chosen.size===1);
          chosen.delete(index);
          note.dispatchEvent(new Event("input",{bubbles:true}));
        }
        discussDecision(b,data.boards.find(x=>x.id===b.board),item);return;
      }
      const shown={...item,title:teamText(item.title),recommendation:teamText(item.recommendation)};
      const line=old?.choice===pick?"":decisionText(shown,pick,index);
      const updated=changeDecisionDraft(note.value,old?.line,line,!line&&chosen.size===1);
      if(updated.length>note.maxLength){
        group.querySelector("[data-count]").textContent="Draft full. Shorten it before adding another reply.";
        return;
      }
      if(line)chosen.set(index,{choice:pick,line,original:decisionText(item,pick,index),title:item.title.replace(/\s+/g," ").trim(),proposal:item.recommendation?.replace(/\s+/g," ").trim()||"",hold:item.hold});
      else chosen.delete(index);
      note.value=updated;
      form.dataset.review=chosen.size?"yes":"";
      note.dispatchEvent(new Event("input",{bubbles:true}));
      note.scrollTop=note.scrollHeight;
      return;
    }

    const role=e.target.closest("[data-role-reply]");
    if(role){
      const form=role.closest(".founder-grid").querySelector("[data-feedback]"),note=form.elements.note;
      const board=data.boards.find(b=>b.brief_id===form.dataset.feedback);
      const item=board?.role_review?.roles[Number(role.dataset.roleReply)];
      if(!item||note.readOnly)return;
      const question=role.textContent==="Propose addition"?`Propose adding ${item.extra} additional ${item.role} session(s) for my review.`:role.textContent==="Discuss"?`Discuss the need for ${item.role} support with me.`:`Cover ${item.role} with existing members and explain any remaining gap.`;
      const text=[note.value,question+" Check hours, story ownership, timing and dependencies. No enrolment or execution."].filter(Boolean).join("\n");
      if(text.length>note.maxLength)return;
      note.value=text;
      form.dataset.staffing="yes";
      note.dispatchEvent(new Event("input",{bubbles:true}));note.focus();return;
    }
    const tile=e.target.closest("[data-suggest]");
    if(tile){
      const container=tile.closest("[data-conversation]");
      const form=container.querySelector("form"),note=form.elements.note;
      if(note.readOnly)return;
      const brief=data.briefs.find(b=>b.id===container.dataset.conversation);
      const drafts=form._drafts??=new Map();
      const old=form.dataset.selected||"custom";
      drafts.set(old,note.value);
      const selected=old===tile.dataset.suggest?"custom":tile.dataset.suggest;
      form.dataset.selected=selected;
      const options=sprintSuggestions(brief,data.boards.find(b=>b.id===brief.board));
      note.value=drafts.get(selected)??teamText(options[selected]?.text);
      form.dataset.staffing=/^(What if we add|Review sprint roles)/.test(options[selected]?.label||"")?"yes":"";
      for(const button of container.querySelectorAll("[data-suggest]"))
        button.setAttribute("aria-pressed",String(button.dataset.suggest===selected));
      note.dispatchEvent(new Event("input",{bubbles:true}));
      note.focus();
      note.scrollTop=0;
      return;
    }
    if(e.target.closest("[data-choose-ready]"))chooseReady(team,data.briefs);
  };
  root.addEventListener("input",e=>{
    const note=e.target;
    if(note.matches("[data-po-chat] textarea")){
      const state=note.form.querySelector("[data-send-state]");
      if(state)state.hidden=true;
      showMentions(note);
      note.style.height="auto";
      note.style.height=Math.min(145,note.scrollHeight+2)+"px";
      return;
    }
    if(!note.matches("[data-feedback] textarea"))return;
    if(!note.value.trim())note.form.dataset.staffing="";
    syncDecisions(note.form);
    note.form.querySelector(".chat-send").disabled=!note.value.trim();
    note.style.height="auto";
    note.style.height=Math.min(note.form.dataset.review==="yes"?310:145,note.scrollHeight+2)+"px";
  });
  root.addEventListener("keydown",e=>{
    if(e.target.form?.dataset.review==="yes")return;
    const note=e.target,match=note._mention;
    if(match&&!e.isComposing){
      if(["ArrowDown","ArrowUp"].includes(e.key)){
        e.preventDefault();
        match.index=(match.index+(e.key==="ArrowDown"?1:-1)+match.people.length)%match.people.length;
        const menu=note.form.querySelector(".mention-menu");
        for(const [i,item] of [...menu.children].entries())item.setAttribute("aria-selected",String(i===match.index));
        const current=menu.children[match.index];
        note.setAttribute("aria-activedescendant",current.id);
        current.scrollIntoView({block:"nearest"});return;
      }
      if((e.key==="Enter"||e.key==="Tab")&&!e.shiftKey){e.preventDefault();chooseMention(note,match.index);return}
      if(["Escape","ArrowLeft","ArrowRight","Home","End"].includes(e.key)){closeMentions(note);return}
    }
    if(e.target.matches("[data-feedback] textarea,[data-po-chat] textarea")&&e.key==="Enter"&&!e.shiftKey&&!e.isComposing){
      e.preventDefault();
      const send=e.target.form.querySelector(".chat-send");
      if(!send.disabled)send.click();
    }
  });
  root.onsubmit=async e=>{
    e.preventDefault();
    const form=e.target;
    if(!e.submitter||e.submitter.disabled)return;
    const id=form.dataset.feedback;
    if(form.hasAttribute("data-po-chat")){
      if(askingProgress||!form.elements.note.value.trim())return;
      while(busy&&root.isConnected)await new Promise(resolve=>setTimeout(resolve,40));
      if(!form.isConnected)return;
    }
    if(busy&&!id)return;
    const body={...Object.fromEntries(new FormData(form,e.submitter)),team:team.id};
    if(form.dataset.request)Object.assign(body,{action:"po_decision",decision:"discuss",request:form.dataset.request,revision:form.dataset.revision});
    if(id&&form.dataset.review==="yes"){
      body.action="send_decisions";
      // Preserve the exact PO decision key for approvals, never reverse-map free text.
      const selected=[...(form._choices?.values()||[])];
      const originals=new Map(selected.map(c=>[c.line,c.original||c.line]));
      body.note=body.note.split("\n").map(line=>originals.get(line)??line).join("\n");
      body.choices=selected.filter(c=>c.choice==="approve").map(c=>({...c,line:c.original||c.line}));
      body.session_version=data.briefs.find(b=>b.id===id)?.planning?.revision||0;
    }
    if(id&&body.board&&form.dataset.staffing==="yes"&&!form._choices?.size){
      body.action="review_staffing";
      body.session_version=data.briefs.find(b=>b.id===id)?.planning?.revision||0;
    }
    if(body.session_version!=null)body.session_version=Number(body.session_version);
    if(["resolve_blockers","verify_engineering"].includes(body.action))body.version=data.boards.find(x=>x.brief_id===body.brief_id)?.version;
    if(body.brief_id&&body.version!=null)body.version=Number(body.version);
    if(body.board)body.version=data.boards.find(b=>b.id===body.board).version;
    if(body.action==="sprint_chat"){
      const state=form.querySelector("[data-send-state]");
      state.hidden=false;
      state.textContent="Sending…";
    }
    e.submitter.disabled=true;
    if(id){
      form.elements.note.readOnly=true;
      const live=form.closest("[data-conversation]").querySelector("[data-live]");
      live.textContent="Sending update…";
      while(busy&&root.isConnected)await new Promise(resolve=>setTimeout(resolve,40));
      if(!root.isConnected)return;
      live.textContent="";
    }
    await refresh(body,id);
    const sent=form.querySelector("[data-send-state]");
    if(sent?.textContent==="Sending…")sent.hidden=true;
    if(id&&form.isConnected)form.elements.note.readOnly=false;
    e.submitter.disabled=false;
  };
  refresh();
}
