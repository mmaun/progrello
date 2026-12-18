const assert=require("node:assert/strict"),fs=require("node:fs"),vm=require("node:vm");
// Exercise the actual sprint renderer without mounting a planner or dispatching requests.
const ctx={$:()=>({}),esc:v=>String(v??"").replaceAll("<","&lt;"),chip:()=>""};
const source=fs.readFileSync(__dirname+"/sprints.js","utf8");
vm.runInNewContext(source.replace("  let sprintView=location.hash", "  return {sprintInbox,rows:()=>inboxRows}; let sprintView=location.hash"),ctx);
const when="2030-01-01",team={id:"blue",named:[{name:"PO",role:"Product Owner"}]};
const workspace=ctx.sprintWorkspace(team);
function card(id,extra={}){
  return {id,revision:"rev-"+id,title:"PO · Review request",kind:"message",at:when,text:"Check the report",...extra};
}
const b={id:"one",stories:[{id:"task",title:"Example",status:"In review",start:when,end:"2030-01-10"}],
 end:"2030-01-12",execution:{inbound:{},forecasts:{task:{planned:"2030-01-10",end:"2030-01-11",evidence:"Evidence"}}},
 decision_cards:[card("permit",{confirmation:{member:"Tester",label:"Approve one read",scope:"Only the report"}}),
  card("simulation",{record_only:true,simulation:true}),card("routine",{routine:true}),card("lookup",{lookup:true,routine:true}),
  card("policy",{kind:"policy"}),card("review",{checking:true}),card("ordinary",{text:"<script>"})]};
const html=workspace.sprintInbox(b,when,"chat");
const rows=workspace.rows(),get=k=>rows.find(r=>r.key==="decision-"+k);
assert.match(html,/5 need you/);
assert.match(html,/Product Owner/);
assert.doesNotMatch(html,/<script>/);
assert.equal(ctx.inboxSelection(rows,"needs").matches.length,5);
assert.equal(ctx.inboxSelection(rows,"approval").matches.length,2);
assert.match(get("permit").body,/Only the report/);
assert.match(get("permit").body,/data-verdict="confirm_scope"/);
assert.match(get("permit").body,/data-revision="rev-permit"/);
assert.match(get("policy").body,/data-verdict="approve"/);
assert.match(get("simulation").body,/record_yes/);
for(const k of ["simulation","lookup","ordinary","review","routine"])
  assert.doesNotMatch(get(k).body,/data-verdict="(approve|confirm_scope)"/);
assert.equal(get("lookup").group,"info");
assert.equal(get("review").group,"follow");
assert.equal(ctx.inboxSelection([...rows].reverse(),"needs","decision-permit").selected.key,"decision-permit");
assert.match(html,/accept_forecast/);
b.stories[0].status="Done";
const clean=workspace.sprintInbox({...b,id:"two",decision_cards:[]},when,"chat");
assert.doesNotMatch(clean,/data-verdict=|accept_forecast/);
assert.equal(workspace.rows().length,0);
console.log("Inbox filtering, request revisions, approval controls and board isolation passed");
