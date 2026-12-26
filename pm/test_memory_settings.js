const assert=require('node:assert/strict'),vm=require('node:vm'),fs=require('node:fs');
const src=fs.readFileSync(process.argv[2]||__dirname+'/portfolio.tpl.html','utf8');
const functions=['async function programmePanel(', 'function settings()'].map(start=>{
 const i=src.indexOf(start);
 assert.ok(i>=0);
 return src.slice(i,src.indexOf('\n}',i)+2);
}).join('\n');
const teams=[{id:'a',name:'Team A'},{id:'b',name:'Team B'}];
const historyForm={elements:{team:{value:'b'},query:{value:''}}};
const results={querySelectorAll:()=>[]};
const root={dataset:{},isConnected:true,querySelector:s=>({
 '#pm-learning':{querySelector:()=>({})},'#pm-recall':historyForm,'#pm-results':results
}[s])};
const calls=[];
let run;
const context={P:{teams},PI_LOCAL:true,location:{hash:'#/settings/memory/b'},PROMPT_LABELS:{},promptSettings:{},
 strategyIcon:()=>'',esc:String,settingsReturn:'#/',queueMicrotask:f=>{run=f},$:()=>root,
 piRequest:async(path,body)=>{
   if(path==='programme-brief')return {teams:[],overrides:{}};
   if(!body)return {runs:[],learning:{enabled:true},enabled:true};
   calls.push(body.team);
   return {records:[],lessons:[],adjustments:[],modes:{},total:8};
 }};
(async()=>{
 const page=vm.runInNewContext(functions+'\nsettings()',context);
 assert.match(page,/href="#\/settings\/memory\/b" aria-current="page"/);
 await run();
 assert.match(root.innerHTML,/Team history/);
 assert.match(root.innerHTML,/value="b" selected/);
 assert.match(results.innerHTML,/8 records/);
 historyForm.elements.team.value='a';
 historyForm.elements.team.onchange();
 assert.deepEqual(calls,['b','a']);
 console.log('Settings navigation, direct recall and team switch passed');
})().catch(e=>{console.error(e);process.exitCode=1});
