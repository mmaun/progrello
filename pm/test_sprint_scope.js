const assert=require("node:assert/strict"),fs=require("node:fs"),vm=require("node:vm");
const ctx={};
vm.runInNewContext(fs.readFileSync(__dirname+"/sprints.js","utf8"),ctx);
const rows=["Done","Blocked","To do","Deferred","In review","In progress"].map((status,i)=>({
  id:String(i),status,hours:2,epic:i<3?"A":"B",feature:i===2?"Search":"Shared"
}));
const model=ctx.sprintScopeModel(rows);
assert.equal(model.groups.size,2);
assert.equal(model.featureCount,3);
assert.equal(model.deferred.length,1);
assert.equal(model.committed.length,5);
assert.equal(ctx.sprintScopeStats(model.committed).percent,20);
assert.equal(ctx.sprintScopeStats(model.committed).hours,10);
assert.equal(ctx.sprintScopeStats(model.groups.get("A").features.get("Shared")).percent,50);
assert.equal(ctx.sprintScopeStats([]).percent,null);
assert.equal(ctx.sprintScopeStats([{status:"To do"}]).hours,null);
assert.equal(ctx.sprintScopeModel([{status:"Deferred"}]).groups.size,0);
assert.equal(ctx.sprintScopeModel([{status:"To do"}]).committed.length,1);
console.log("Scope grouping, completion and deferral checks passed");
const stages=["Done","Deployed to DEV","Deployed to PRD","In progress"].map(status=>({status}));
assert.equal(ctx.sprintScopeStats(stages).done,3);
assert.equal(ctx.sprintScopeStats(stages).percent,75);
assert.equal(ctx.sprintScopeStats(stages).counts.get("Deployed to PRD"),1);
assert.equal(ctx.sprintScopeStats(Array.from({length:7},(_,i)=>({status:i<3?"Done":"In review"}))).percent,43);
