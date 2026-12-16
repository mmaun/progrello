function authorityPage(team,board){
  if(!team)return "<p>Add a team first.</p>";
  const q=new URLSearchParams({team:team.id,scope:board?"sprint":"team"});
  if(board)q.set("board",decodeURIComponent(board));
  queueMicrotask(()=>authorityEditor(q));
  return '<section class="da" id="authority"><p>Reading team permissions…</p></section>';
}
async function authorityEditor(q){
  const root=document.getElementById("authority");
  if(!root)return;
  const types={allow:"Manage independently",conditional:"Check conditions",ask:"Ask me first",deny:"Never allow"};
  const names={...types,unknown:"Unknown",once:"Approved once",decline:"Declined",confirm:"Confirmed",pause:"Paused",resume:"Resumed",revoke:"Revoked",inherit:"Using team policy"};
  const href=t=>"#/settings/authority/"+encodeURIComponent(t);
  let d,rules,sim,selected="",note="",busy=false,review="",draftText="",showSim=false;
  const btn=(id,text,kind="")=>`<button type="button" data-da="${esc(id)}" class="${kind}">${esc(text)}</button>`;
  const time=v=>new Date(v).toLocaleString("en-GB",{timeZone:"Europe/London",month:"short",day:"numeric",hour:"2-digit",minute:"2-digit"});
  const title=k=>d.catalogue.find(c=>c.key===k)?.title;
  const changed=()=>Object.keys(rules).filter(k=>rules[k]!==d.rules[k]);
  const reset=result=>{d=result;rules={...d.rules};sim=d.simulation;selected="";review="";draftText="";showSim=false};
  async function api(action,extra={}){
    return piRequest("authority",{team:d.team,board:d.board,scope:d.scope,revision:d.revision,action,rules,...extra});
  }
  function paint(){

    const team=d.scope==="team",label=team?"this team":"this sprint";
    const policy=d.policy,active=policy&&!policy.paused,changes=changed();
    const status=d.coordination?"Read-only":policy?.revoked?"Revoked":d.team_paused||policy?.paused?"Paused":!team&&!d.active?"Inactive":changes.length?"Draft":active?"Active":d.inherited?"Team policy":"Proposed";
    const editable=team||(d.team_confirmed&&!d.team_paused&&d.active);
    const restoring=review==="inherit";
    const choice=d.catalogue.find(c=>c.key===selected);
    const diffs=d.catalogue.filter(c=>d.proposal[c.key]!==rules[c.key]&&!c.fixed);
    const {member,display}=teamLabels(d.team);
    const teamName=P.teams.find(t=>t.id===d.team)?.name||"your team";
    const stats=sim.counts;
    const impact=sim.rows.length?[
      [stats.allow,"routine"],[stats.conditional,"conditional"],[stats.ask,"for review"],[stats.deny,"blocked"],[stats.unknown,"unknown"]
    ].filter(([n])=>n).map(([n,text])=>n+" "+text).join(" · "):"No recorded requests yet";
    const heading=changes.length?"Review your changes":policy?.paused?"Delegation is paused":active||d.inherited?"Your operating boundaries":"Recommended permissions for "+esc(teamName);
    const until=team?"Applies to current and future sprints.":"Until "+(d.end?new Date(d.end+"T12:00:00").toLocaleDateString("en-GB",{day:"numeric",month:"short",year:"numeric"}):"sprint end")+".";
    const rows=Object.entries(types).map(([k,name])=>{
      const group=d.catalogue.filter(c=>rules[c.key]===k);
      return `<section class="da-group" data-tone="${k}"><h3><i></i>${name}<span>${group.length}</span></h3>
        <div class="da-tags">${group.map(c=>btn("pick:"+c.key,c.title,selected===c.key?"picked":"")).join("")||'<span class="mut">None</span>'}</div></section>`;
    }).join("");
    const detail=choice?`<aside class="da-detail"><div class="da-row"><h3>${esc(choice.title)}</h3>${btn("close","Close")}</div>
      <p>${esc(choice.why)} ${esc(choice.evidence)}</p><p>${esc(choice.condition)}</p>
      ${["check","route"].includes(selected)?"<p>With checks enabled, recipients without an unblocked assignment due today need your approval.</p>":""}
      ${choice.fixed||!editable?'<small>Protected boundary</small>':`<div class="da-tags">${Object.keys(types).slice(Object.keys(types).indexOf(d.floor[selected])).map(k=>btn("level:"+k,types[k],rules[selected]===k?"picked":"")).join("")}</div>`}
      </aside>`:"";
    const confirm=review?`<section class="da-check" role="group" aria-label="Confirm permissions"><h3>${restoring?"Remove sprint limits and use team permissions?":review==="revoke"?"Revoke and stop new delegated actions?":review==="resume"?"Resume saved rules?":"Confirm for "+label+"?"}</h3>
      <p>${esc(until)} ${review==="revoke"?"A new proposal will be needed to restart.":"Existing session, scope and safety checks still apply."}</p>
      ${review==="revoke"?"":d.catalogue.filter(c=>!c.fixed).map(c=>`<div class="da-row"><span>${esc(c.title)}</span><strong>${types[(restoring?d.floor:rules)[c.key]]}</strong></div>`).join("")}
      <div class="da-tags">${btn("commit",restoring?"Use team policy":review==="revoke"?"Revoke authority":review==="resume"?"Resume authority":"Confirm permissions","primary")}${btn("cancel","Cancel")}</div></section>`:"";
    const limits=Object.keys(rules).filter(k=>rules[k]!==d.floor[k]);
    const sprintBack="#/sprints/"+encodeURIComponent(d.team)+"/"+encodeURIComponent(d.board)+"/settings";
    root.innerHTML=`${team?`<div class="team-switch">${P.teams.map(t=>`<a href="${href(t.id)}" ${d.team===t.id?'aria-current="true"':""}>${esc(t.name)}</a>`).join("")}</div>`:
      `<div class="da-row"><a href="${sprintBack}">← Sprint settings</a><a href="${href(d.team)}">Team policy ↗</a></div><h1>${esc(d.board_name)} · Delegated Authority</h1>`}
      <div class="da-row da-scope"><strong>${team?"Standing team policy":d.team_confirmed?"Inherited from "+esc(teamName)+(policy?" · Sprint limits":""):"No standing team policy"}</strong><span class="da-status">${status}</span></div>
      ${!team&&d.active&&!d.team_confirmed&&!policy&&!d.team_paused?`<section class="da-main"><h2>Read-only coordination</h2>
      <p>For this sprint, let the Programme Manager ask verified members for status and reviewer availability and report back to the PO. No changes or release permissions.</p>
      ${d.coordination?btn("disable_coordination","Stop coordination"):btn("enable_coordination","Allow for this sprint")}</section>`:""}
      ${!team&&!d.team_confirmed&&!d.coordination?`<section class="da-main"><h2>Standing permissions</h2><p>Confirm the standing permissions for ${esc(teamName)}. This sprint will inherit them automatically.</p><a href="${href(d.team)}">Review team recommendations ↗</a></section>`:""}
      ${d.pending.length?`<section class="da-check"><h3>Needs your decision · ${d.pending.length}</h3>${d.pending.map(r=>`<p>${member(r.member)} · ${esc(r.action)}</p><p>${display(r.note)}</p><div class="da-tags">${btn("once:"+r.id,"Approve once")}${btn("decline:"+r.id,"Decline")}${btn("pick:"+r.key,"Change rule")}</div>`).join("")}</section>`:""}
      ${team||d.team_confirmed||policy?`<section class="da-main"><h2>${team?heading:changes.length?"Review sprint limits":limits.length?"Limits for this sprint":"Using team permissions"}</h2>
      <p class="mut">${!policy&&!d.inherited?"No new access granted. ":""}${esc(until)}${d.inherited?" You can only tighten permissions here.":""}</p>
      ${d.repeated.map(k=>`<p>You've approved ${esc(title(k))} more than once. ${btn("pick:"+k,"Review this rule")}</p>`).join("")}
      ${team&&!policy&&!d.inherited&&!changes.length&&rules.check==="allow"&&rules.route==="allow"?'<p>May I collect team updates and relay questions for you? I’ll check scope and ownership before local work.</p>':""}
      <button type="button" data-da="simulate" class="da-impact"><span>Based on ${sim.rows.length} ${team?"team":"sprint"} records</span> ${esc(impact)} ↗</button>
      ${!team&&limits.length?`<div class="da-deltas">${limits.map(k=>`<div class="da-row"><span>${esc(title(k))}</span><strong>${types[d.floor[k]]} → ${types[rules[k]]}</strong></div>`).join("")}</div>`:""}
      <div class="da-grid">${rows}</div>${detail}
      ${changes.length?`<p>${changes.map(k=>esc(title(k))+" → "+types[rules[k]]).join(" · ")}</p>`:""}
      ${editable&&!changes.length&&(policy||d.inherited)&&diffs.length?`<details><summary>Suggested changes · ${diffs.length}</summary>${diffs.map(c=>`<p>${esc(c.title)} → ${types[d.proposal[c.key]]} ${btn("suggest:"+c.key,"Preview")}</p>`).join("")}</details>`:""}
      ${editable?`<div class="da-edit"><textarea rows="1" maxlength="800" aria-label="Change recommendation" placeholder="Try “Ask me before local coding”">${esc(draftText)}</textarea>${btn("edit","Preview change")}</div>
      <div class="da-tags da-prompts">${btn("example:Ask me before local coding","Ask before coding")}${btn("example:Block handoffs","Block handoffs")}${btn("example:Allow check-ins","Allow check-ins")}</div>
      `:""}<div class="da-note" role="status">${esc(note)}</div>
      <div class="da-tags da-actions">
      ${!review&&editable&&(team?(!policy||changes.length||policy.revoked):changes.length&&limits.length)?btn("review",changes.length?"Review changes":policy?.revoked?"Review new proposal":"Confirm recommendations","primary"):""}
      ${active&&editable?btn("pause","Pause"):""}${editable&&policy?.paused&&!policy.revoked&&!changes.length?btn("resume","Resume"):""}
      ${team&&policy&&!policy.revoked?btn("revoke","Revoke"):""}${!team&&editable&&policy&&!review?btn("inherit","Use team policy"):""}${changes.length?btn("reset","Discard changes"):""}
      ${btn("simulate",team?"Test against team history":"Test against sprint history")}</div>${confirm}
      <small>GitHub, PR approvals, pushes and merges stay with you. Changes affect future dispatches only.</small></section>`:""}
      ${showSim?`<section class="da-main da-sim"><h3>Policy preview · ${sim.rows.length} records</h3><p class="mut">No actions sent. Historical observations cannot prove that all conditions passed.</p>
      <div class="da-tags">${Object.entries(sim.counts).filter(([,n])=>n).map(([k,n])=>`<strong>${n} · ${names[k]}</strong>`).join("")}</div>
      ${sim.rows.map(r=>`<div class="da-row"><span>${esc(time(r.at))} · ${member(r.owner)} · ${esc(r.action)}</span><b>${r.held?"Review flag":names[r.outcome]}</b></div>`).join("")||"No matching records."}</section>`:""}
      <details class="da-main"><summary>Decision history · ${d.history.length+d.requests.length}</summary>
      ${[...d.history,...d.requests].sort((a,b)=>b.at.localeCompare(a.at)).map(h=>`<details><summary>${esc(time(h.at))} · ${member(h.member||h.scope)} · ${esc(names[h.status]||names[h.action]||h.action)}</summary><p>${display(h.note||"")} ${display(h.reason||"")}</p>${Object.entries(h.rules||{}).map(([k,v])=>`<p>${esc(title(k))} · ${types[v]}</p>`).join("")}</details>`).join("")||"No decisions yet."}</details>`;

  }
  root.onclick=async e=>{
    const button=e.target.closest("[data-da]");
    if(!button||busy)return;
    const [act,key]=button.dataset.da.split(":");
    const field=root.querySelector("textarea");
    draftText=field?.value||"";
    if(act==="example"){field.value=key;field.focus();return}
    busy=true;note="";
    try{
      if((act==="review"||act==="commit"&&review==="confirm")&&draftText.trim())throw Error("Preview or clear your typed change before confirming.");
      if(act==="commit"||["once","decline","pause","enable_coordination","disable_coordination"].includes(act)){
        const action=act==="commit"?review:act;
        reset(await api(action,{request:key}));note="Saved · "+(names[action]||"Read-only coordination updated");
      }else{
        review=({review:"confirm",resume:"resume",revoke:"revoke",inherit:"inherit"})[act]||"";
        if(act==="pick")selected=selected===key?"":key;
        if(act==="close")selected="";
        if(act==="reset")reset(d);
        if(act==="simulate")showSim=!showSim;
        if(["level","edit","suggest"].includes(act)){
          const next={...rules};
          if(act==="level")next[selected]=key;
          if(act==="suggest")next[key]=d.proposal[key];
          const res=await api(act==="edit"?"edit":"preview",{text:draftText,rules:next});
          rules=res.rules;sim=res.simulation;draftText="";note="Preview only. Confirm to apply.";
        }
      }
      paint();
      const focus=review?".da-main .da-check":act==="simulate"&&showSim?".da-sim":act==="pick"?".da-detail":null;
      if(focus)root.querySelector(focus)?.scrollIntoView({block:"nearest"});
      if(act==="commit"||act==="pause")root.scrollIntoView({block:"start"});
    }catch(err){root.querySelector(".da-note").textContent=err.message;root.querySelector(".da-note").scrollIntoView({block:"nearest"})}
    finally{busy=false}
  };
  root.onkeydown=e=>{if(e.target.matches("textarea")&&e.key==="Enter"&&!e.shiftKey&&!e.isComposing){e.preventDefault();root.querySelector('[data-da="edit"]').click()}};
  try{reset(await piRequest("authority?"+q));paint()}catch(err){root.textContent=err.message}
}
