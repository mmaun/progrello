const assert=require("node:assert/strict"),fs=require("node:fs"),vm=require("node:vm");
const ctx={};
vm.runInNewContext(fs.readFileSync(__dirname+"/sprints.js","utf8"),ctx);
const day="2026-06-05",at=day+"T10:00:00Z";
const stories=[{id:"A",title:"Review tests",status:"To do",start:day,end:day},{status:"Deferred"}];
const b={stories,start:day,end:"2026-06-11",daily:{[day]:{"To do":1}},execution:{
  messages:{q:{note:"What's the latest?",at,answered:day+"T10:05:00Z",reply:"On track. A second sentence."}},
  inbound:{p:{at:day+"T10:04:00Z",kind:"question",text:"What next?"}},
  handoffs:{p:{recipient:"QA",at,answered:day+"T10:01:00Z",summary:"Confirmed"}},
  rounds:{a:{title:"Check-in",at,replies:{QA:{at,today:"Testing",stories:{A:{status:"To do",artifact:"test detail"}}}}}}}};
const rows=ctx.sprintFeed(b,{conversation:[{kind:"founder",text:"Original plan",at:"2026-06-04T12:00:00Z"}]},
  [{at,summary:"Daily meeting"},{at:"2026-06-01T10:00:00Z",summary:"Other sprint"}]);
assert.equal(rows[0].text,"Original plan");
assert(rows.some(m=>m.kind==="Daily progress"));
assert(rows.some(m=>m.kind==="Daily Scrum"));
assert(rows.some(m=>m.who==="QA"&&m.extra?.includes("test detail")));
assert(rows.some(m=>m.text==="Confirmed"));
assert(!rows.some(m=>m.text==="Other sprint"));
assert.equal(ctx.sprintHeadline(rows,stories,day).text,"On track.");
assert.equal(ctx.sprintHeadline(rows,stories,day).focus,"Review tests");
assert.match(ctx.sprintHeadline(rows,stories,"2026-06-06").text,/0 of 1/);
assert.equal(ctx.sprintHeadline([],[],day).at,null);
assert.equal(ctx.sprintFeed({execution:{},stories:[]},null).length,0);
console.log("Sprint conversation and headline checks passed");
const sample={id:"r",title:"Developer · Review request",text:"To: Developer | approve test edit src/test-rehearsal.py:10 under the founder go. Push 29cd385 to branch. No merge. Save full diff, I could not find the commit."};
const brief=ctx.founderContext(sample);
assert.match(brief.title,/pre-production/);
assert.match(brief.context,/earlier approval/);
assert.match(brief.next,/No merge/);
assert.doesNotMatch(brief.context+brief.next+brief.title,/29cd385|src\//);
assert.match(brief.question,/No new approval/);
const history=ctx.sprintFeed({execution:{inbound:{r:{at,text:sample.text}}},decision_cards:[sample]},null);
assert.equal(history[0].text,brief.context);
assert.equal(history[0].extra,sample.text);
assert.equal(ctx.founderContext({...sample,kind:"policy"}).context,sample.text);
assert.doesNotMatch(ctx.founderContext({...sample,text:"No push. Test edit."}).next,/publish/);
assert.match(ctx.founderContext({...sample,text:"Rehearsal stopped. Database uses the wrong role. Nothing was written.",can_assess:true}).context,/No data/);
assert.doesNotMatch(ctx.founderContext({...sample,text:"Check this."}).context,/approv/);
console.log("Decision summaries and original messages verified");
const mapped=ctx.founderContext({kind:"policy",title:"QA · Local coding & tests",story_title:"Fix account access",text:"Prepare regression tests"});
assert.equal(mapped.title,"Fix account access");
assert.equal(mapped.owner,"QA");
assert.doesNotMatch(ctx.founderContext({...sample,can_assess:true,text:"Fix needs approval"}).next,/choose|select/i);
const resolved=ctx.sprintFeed({execution:{inbound:{q:{text:"Sample issue",at}},decision_register:{q:{ref:"D-1",state:"approved",events:[{state:"approved",origin:"Founder",recorded:at,option:"Option A"}]}}}},null);
assert.equal(resolved.filter(r=>r.kind==="Resolved").length,1);
assert.match(resolved.at(-1).text,/Approved directly with PO · Option A/);
for(const [fields,label] of [[{accepted:"Checked offline"},"Accepted locally"],[{gap:"Add test"},"Changes requested"],[{revision:true},"Correction"]]){
  const r={at,owner:"Dev",summary:"Report",...fields};
  const feed=ctx.sprintFeed({stories,execution:{autonomy:{cycles:{x:{results:{A:r}}}}}},null);
  assert.equal(feed[0].kind,label);
  if(r.gap||r.accepted)assert(feed[0].extra.includes(r.gap||r.accepted));
}
const updates=ctx.sprintFeed({stories,execution:{consults:{qa:{question:"Check evidence",member:"QA",review:true,at,reply:"Reviewed",answered:at}},forecasts:{A:{at,planned:day,end:"2026-06-08",evidence:"Engineer estimate"}}}},null);
assert(updates.some(m=>m.kind==="Schedule"&&m.text.includes("2026-06-08")));
assert(updates.some(m=>m.who==="QA"&&m.text==="Reviewed"));
const recovered=ctx.sprintFeed({start:day,end:day,stories,execution:{channel:{recovered:"r"},inbound:{r:{text:"Ref 123456789abc Check the plan",kind:"update",at,received:at}},messages:{sync:{channel_sync:"s",note:"private"}}}});
assert.equal(recovered.length,1);
assert.equal(recovered[0].text,"Check the plan");
assert.match(recovered[0].kind,/Recovered/);
const active={enabled:true,current:"a",cycles:{a:{phase:"local_work",queue:[{id:"A",owner:"Dev"}],issues:{Dev:"Awaiting reply"},results:{}}}};
const team={stories,end:day,session_links:[{name:"Dev",connected:true}],execution:{autonomy:active}};
assert.equal(ctx.sprintActivity(team,day)[0].label,"Assigned");
active.cycles.a.issues.Dev="Recent draft activity";
assert.equal(ctx.sprintActivity(team,day)[0].label,"Working");
active.cycles.a.results.A={};
assert.equal(ctx.sprintActivity(team,day)[0].label,"PO review");
