const assert=require("node:assert/strict"),fs=require("node:fs"),vm=require("node:vm");
const ctx={};
vm.runInNewContext(fs.readFileSync(__dirname+"/sprints.js","utf8"),ctx);
const today="2030-02-06";
const sprint={name:"Sprint 2",id:"2030-02-01",end:"2030-02-14"};
const brief={id:"brief",sprint,planning:{state:"running"}};
const board={id:"board",brief_id:"brief",name:sprint.name,start:sprint.id,end:sprint.end,phase:"review"};
const model=(boards,briefs,id,check)=>ctx.sprintTabs({boards,briefs},id,today,check);
assert.equal(model([],[]).tabs.length,0);
assert.equal(model([],[brief]).selected.status,"Planning");
const linked={...brief,board:board.id};
for(const id of [undefined,brief.id,board.id]){
  const view=model([board],[linked],id);
  assert.equal(view.tabs.length,1);
  assert.equal(view.selected.id,"board");
  assert.equal(view.selected.status,"Planning");
}
assert.equal(model([board],[linked],null,()=>({approvable:true})).selected.status,"Awaiting approval");
const active={...board,phase:"started"};
const next={id:"later",draft:{window:{name:"Sprint 3",id:"2030-02-15",end:"2030-02-28"}}};
const old={...active,id:"old",brief_id:"old-request",end:"2029-10-02"};
const view=model([old,active],[next,linked]);
assert.equal(view.tabs.length,3);
assert.equal(view.selected.status,"Active");
assert.equal(view.tabs[2].status,"Ended");
assert.equal(model([active],[next,linked],"later").selected.status,"Draft");
assert.equal(model([active],[linked,{...brief,id:"legacy"}]).tabs.length,1);
assert.equal(model([],[{...brief,planning:{state:"paused"}}]).selected.status,"Paused");
console.log("Sprint status tabs, routing and transitions passed");
