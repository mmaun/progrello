const assert=require("node:assert/strict"),fs=require("node:fs"),vm=require("node:vm");
const read=file=>fs.readFileSync(__dirname+"/"+file,"utf8");
const template=read("portfolio.tpl.html");
const team={id:"alpha",designed:true,named:[
  {name:"PO",role:"Product Owner"},{name:"Member 1",role:"Builder <A>"},
  {name:"Member 2",role:"QA"},{name:"Member 3",role:"QA"},{name:"Member 10",role:"Writer"},
  {name:"Mina",role:"Designer"}
]};
const other={id:"beta",designed:true,named:[{name:"Member 1",role:"Integration"}]};
const ctx={P:{teams:[team,other]},E:{},F:{},S:{},fmtd:String};
vm.runInNewContext(template.match(/^const esc=.*$/m)[0]+"\n"+template.match(/^function chip.*$/m)[0]+"\n"+read("sprints.js"),ctx);
const original=JSON.stringify(ctx.P);
const a=ctx.teamLabels("alpha");
assert.equal(a.name("PO"),"Product Owner");
assert.equal(a.text("Review · PO"),"Review · Product Owner");
assert.equal(a.text("PO · Draft"),"Product Owner · Draft");
assert.equal(a.name("Mina"),"Mina");
assert.equal(a.name("Member 2"),"QA");
assert.equal(a.name("Member 3"),"QA · 2");
assert.equal(a.display("Member 10 and Member 1, not Member 11"),"Writer and Builder &lt;A&gt;, not Member 11");
assert.equal(a.text("PO report · Member 1 checked with Member 2"),"PO report · Builder <A> checked with QA");
assert.equal(ctx.teamLabels("beta").name("Member 1"),"Integration");
assert.equal(ctx.teamLabels("missing").name("Member 1"),"Member 1");
assert.equal(ctx.teamLabels({named:[{name:"Member 1",role:"Real name"}]}).name("Member 1"),"Member 1");
const board={team:"alpha",allocation:[{name:"Member 1",role:"Builder <A>",work:[],reply:{},status:"Enrolled"}],
 stories:[{title:"First",owner:"Member 1"}],support_matches:[{member:"Member 2",role:"Test",indexes:[0],reply:{agreed:true,estimates:[{index:0,hours:3}]}}]};
const before=JSON.stringify(board);
const html=ctx.allocationView(board);
assert.match(html,/1\/1 assigned/);
assert.match(html,/Builder &lt;A&gt;/);
assert.match(html,/QA · Test/);
assert.doesNotMatch(html,/Member \d|Builder <A>/);
assert.equal(JSON.stringify(board),before);
assert.equal(JSON.stringify(ctx.P),original);
vm.runInNewContext(template.slice(template.indexOf("function piList("),template.indexOf("function piPage(")),ctx);
Object.assign(ctx,{calendarFormat:String});
const check=ctx.piCheckins({id:"test",team:"alpha",people:[{id:"u",name:"Member 2"}],
 checkins:[{at:"2026-01-01",kind:"standup",stage:"reported",baseline:{source:"Sprint"},
 replies:{u:{yesterday:"Member 1",today:"Test",blockers:"Member 10"}}}]});
assert.match(check,/QA/);
assert.match(check,/Writer/);
assert.doesNotMatch(check,/Member \d/);
console.log("Team names, assignment integrity, duplicate roles, isolation and stand-ups passed");
const options=(s,t=team)=>ctx.mentionChoices(t,s,s.length);
assert.equal(options("@").people.length,team.named.length);
assert.equal(options("Ask @qa").people[1].name,"QA · 2");
assert.equal(options("Ask @QA and @wri").people[0].key,"Member 10");
assert.equal(options("x@example.com"),null);
assert.equal(options("@QA",other).people.length,0);
assert.equal(a.text('Members 2 and 3'), 'QA and QA · 2');
assert.equal(a.text('Members 2–3'), 'QA, QA · 2');
