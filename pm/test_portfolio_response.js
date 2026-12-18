const assert=require("node:assert/strict"),fs=require("node:fs"),vm=require("node:vm");
const tpl=fs.readFileSync(__dirname+"/portfolio.tpl.html","utf8");
const ctx={available:true,missing:()=>[],when:()=>"Now",teamLabels:()=>({name:v=>v.replace("Member 1","Taylor"),display:v=>v.replace("Member 1","Taylor")})};
const scripts=fs.readFileSync(__dirname+"/sprints.js","utf8");
vm.runInNewContext(scripts.slice(scripts.indexOf("function displayMembers("),scripts.indexOf("function teamLabels("))+tpl.match(/^const esc=.*$/m)[0]+"\n"+tpl.slice(tpl.indexOf("  function reportText(q,text)"),tpl.indexOf("  async function refresh(body)",tpl.indexOf("  function reportText(q,text)"))),ctx);
const p={board:"a",name:"Studio",sprint:"Q1",status:"Queued"};
const q={id:"review",question:"Review?",participants:[p]};
const render=(limit=false,comparing=false)=>ctx.row(q,limit,comparing);
assert.match(render(),/pg-pulse/);
p.status="Check connection or permission";
assert.doesNotMatch(render(),/pg-pulse/);
Object.assign(p,{reply:"Private raw transcript",status:"PO replied"});
assert.match(render(true,true),/Reviewing the evidence/);
assert.doesNotMatch(render(true),/pg-pulse/);
q.answer={summary:"On track",evidence:"Reviewed",next:"Confirm date"};
assert.match(render(),/Confirm date/);
assert.doesNotMatch(render(),/Private raw transcript|pg-pulse/);
q.answer.forecasts={a:{confidence:"Medium",counts:{done:1,total:3,blocked:0,review:1},reason:"Member 1 checking",capacity:"Known",recovery:"None",decisions:[],risks:[]}};
assert.match(render(),/Taylor checking/);
assert.doesNotMatch(render(),/Private raw transcript|pg-pulse|PO replied|Confirm date/);
console.log("Portfolio final answers and progress checks passed");
delete q.answer.forecasts;
q.answer.summary="Member 1 checked.";
q.answer.sections=[{title:"Outstanding decisions",items:["Member 1 to review","<script>test</script>"]}];
assert.match(render(),/Outstanding decisions/);
assert.match(render(),/Taylor to review/);
assert.doesNotMatch(render(),/Member 1|<script>|Private raw transcript/);
assert.doesNotMatch(ctx.row(q,false,false,false),/data-reassess/);

// Exercise the actual submit handler in isolation. The transport is only a local spy.
const formCtx={active:"saved",current:{id:"saved",answer:{},participants:[{board:"left"},{board:"right"}]},
  selected:()=>["left","right"],remaining:()=>[],send:{disabled:false},form:{},token:"token",
  field:{value:"Who owns that?"},refresh:body=>{formCtx.last=body}};
const start=tpl.indexOf('function startPortfolio()');
const area=tpl.slice(start);
vm.runInNewContext(area.slice(area.indexOf('  const follows='),area.indexOf('  function missing('))+
  area.slice(area.indexOf('  form.onsubmit='),area.indexOf('  log.onclick=')),formCtx);
formCtx.form.onsubmit({preventDefault(){}});
assert.equal(formCtx.last.parent,"saved");
formCtx.selected=()=>["left"];
formCtx.form.onsubmit({preventDefault(){}});
assert.equal(formCtx.last.parent,"");

const interim=ctx.row({id:"partial",question:"Assess",participants:[p,{board:"b",name:"West",status:"Relay process failed"}],
  interim:[{name:"West",done:3,total:7,blocked:["<script>"],review:2,updated:"2026-12-17",offline:true}]},false,false);
assert.match(interim,/3\/7 done/);
assert.match(interim,/PO unconfirmed/);
assert.match(interim,/Relay process failed/);
assert.doesNotMatch(interim,/<script>|Private raw transcript/);
