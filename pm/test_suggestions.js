const assert=require("node:assert/strict");
const fs=require("node:fs");
const vm=require("node:vm");
const ctx={};
vm.runInNewContext(fs.readFileSync(__dirname+"/sprints.js","utf8"),ctx);
const board={name:"Sprint 1",start:"2030-03-01",end:"2030-03-14",stories:[{id:"ST-X",title:"Check orders"}],
 alignment:{rows:[{id:"ST-X",gaps:["No direct roadmap link"],linked:true,strategy:true,quality:true}]},holds:["Confirm release"]};
const opts=ctx.sprintSuggestions({},board);
assert.equal(opts.length,11);
assert.match(opts[0].text,/Resolve all outstanding sprint alignment/);
assert.match(opts[0].text,/ST-X — Check orders/);
assert.match(opts[0].text,/Confirm release/);
assert.match(opts[2].text,/No direct roadmap link/);
assert.doesNotMatch(opts[3].text,/ST-X/);
assert.ok(opts.every(o=>o.text.includes("Sprint 1")&&o.text.includes("approval")));
board.holds=Array(25).fill("a".repeat(1400));
assert.ok(ctx.sprintSuggestions({},board).every(o=>o.text.length<=3000&&o.text.endsWith("assume approval.")));
assert.ok(ctx.sprintSuggestions({}).every(o=>!o.text.includes("ST-X")));
console.log("Prompt selection, scope, length and fallback checks passed");

board.plan={members:{Taylor:{assigned:9}}};
board.follow_up={changes:{Taylor:6}};
const rebalance=ctx.sprintSuggestions({},board).find(x=>x.label==="Rebalance scope");
assert.match(rebalance.text,/Taylor has 6h available for 9h/);
assert.match(rebalance.text,/Do not start work/);
board.follow_up.proposal="Move the analytics dashboard to next sprint.";
assert.match(ctx.sprintSuggestions({},board)[4].text,/Move the analytics dashboard/);
const decision={title:"Which release?",recommendation:"Defer it."};
const line=ctx.decisionText(decision,"approve",0);
const line2=ctx.decisionText(decision,"discuss",1);
const draft1=ctx.changeDecisionDraft("My note",null,line,false);
const draft2=ctx.changeDecisionDraft(draft1,null,line2,false);
assert.ok(draft2.includes("My note")&&draft2.includes(line)&&draft2.includes(line2));
const changed=ctx.changeDecisionDraft(draft2,line,ctx.decisionText(decision,"reject",0),false);
assert.ok(!changed.includes(line)&&changed.includes(line2)&&changed.includes("Reject"));
assert.equal(ctx.changeDecisionDraft(draft1,line,"",true),"My note");
assert.match(ctx.decisionText(decision,"recommend",0),/Recommend the best/);
Object.assign(ctx,{esc:String,chip:t=>t,E:{e:{title:"Delivery"}},F:{},S:{},fmtd:String});
const staffing=ctx.allocationView({allocation:[{name:"Sam",work:[],reply:{},status:"Enrolled"}],
 stories:[{epic:"e",owner:"Sam",title:"Check records"},{epic:"e",title:"Second story"},{status:"Deferred",title:"Later"}],
 support_matches:[{member:"Tester",role:"QA",indexes:[0],reply:{agreed:true,estimates:[{index:0,hours:2,start:"2030-02-01",end:"2030-02-01"}]}}]});
assert.match(staffing,/1\/2 assigned/);
assert.match(staffing,/Tester · QA/);
assert.match(staffing,/Needs owner/);
assert.match(staffing,/2h support proposed/);
assert.doesNotMatch(staffing,/Later/);
const source=fs.readFileSync(__dirname+"/sprints.js","utf8");
vm.runInNewContext(source.slice(source.indexOf("  function sprintReadiness("),source.indexOf("  function readinessCard(")),ctx);
const review={phase:"review",end:"2030-12-31",definition_request:"now",plan:{},alignment:{ready:true},readiness:{updating:true,passed:false,
 previous_checks:Array.from({length:10},(_,i)=>({status:i<3?"pass":i===3?"exception":"pending"}))}};
assert.equal(ctx.sprintReadiness(review,{},"2030-01-01").score,33);
review.readiness.previous_checks.forEach(c=>c.status="pass");
assert.equal(ctx.sprintReadiness(review,{},"2030-01-01").approvable,false);
delete review.readiness.previous_checks;
assert.equal(ctx.sprintReadiness(review,{},"2030-01-01").score,null);
const partial={phase:"review",plan:{},end:"2030-12-31",holds:["Permission required"],alignment:{ready:false},
  kickoff_policy:{eligible:true,minimum:75},readiness:{checks:Array.from({length:10},(_,i)=>({status:i<6?"pass":i<8?"pending":"exception"}))}};
const evaluate=()=>ctx.sprintReadiness(partial,{},"2030-01-01");
assert.equal(evaluate().score,75);
assert.equal(evaluate().approvable,true);
assert.equal(evaluate().ready,false);
partial.approvals={goal:true,scope:true,capacity:true};
assert.equal(evaluate().ready,true);
partial.kickoff_policy.eligible=false;
assert.equal(evaluate().ready,false);
