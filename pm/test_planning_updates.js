const assert=require('node:assert/strict');
const fs=require('node:fs'),vm=require('node:vm');
const ctx={};
vm.runInNewContext(fs.readFileSync(__dirname+'/sprints.js','utf8'),ctx);
const brief={team:"test",id:"a",version:2,draft:{window:{id:"2030-02-01"}}};
const board={team:"test",brief_id:"a",id:"b",phase:"review",version:7,start:"2030-02-01"};
const draft={briefs:[brief],boards:[]},review={briefs:[{...brief,board:"b"}],boards:[board]};
const send=fn=>ctx.sendPlanningUpdate(fn,"a",{team:"test",note:"Updated requirement"},"2030-02-01",()=>true);
(async()=>{
  for(const [before,after,error,action,version] of [
    [draft,review,"The PO has already returned the sprint plan.","revise",7],
    [review,draft,"Item unavailable. Refresh the board.","reply_brief",2],
    [review,review,"This plan changed. Refresh before reviewing.","revise",7],
    [draft,draft,"The proposal changed. Review it again.","reply_brief",2]]){
    let attempts=0;
    const saved=await send(async(_,body)=>{
      if(!body)return attempts?after:before;
      if(++attempts===1)throw Error(error);
      return body;
    });
    assert.equal(saved.note,"Updated requirement");
    assert.equal(saved.action,action);
    assert.equal(saved.version,version);
    assert.equal(attempts,2);
  }
  let writes=0;
  for(const next of [{...board,phase:"started"},{...board,start:"2031-01-01"},{...board,team:"other"}]){
    await assert.rejects(send(async(_,body)=>{if(body)writes++;return {...review,boards:[next]}}));
  }
  assert.equal(writes,0);
  await assert.rejects(send(async(_,body)=>{if(!body)return draft;writes++;throw Error("Network error")}));
  assert.equal(writes,1);
  console.log("Planning update checks passed");
})().catch(e=>{console.error(e);process.exitCode=1});
