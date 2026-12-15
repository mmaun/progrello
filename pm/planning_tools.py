"""Read-only team MCP tools. Run with python3 -I pm/planning_tools.py TEAM."""
import json,re,sys,subprocess
from pathlib import Path
from datetime import datetime,timezone,timedelta
DATA=Path(__file__).resolve().parent.parent/'data'

def read(root,name,default):
    path=root/name
    return json.loads(path.read_text()) if path.is_file() else default

def pick(row,fields):
    return {k:row[k] for k in fields.split() if k in row}

def cli():
    import shutil
    return shutil.which('gh') or ('/opt/homebrew/bin/gh' if Path('/opt/homebrew/bin/gh').is_file() else '/usr/local/bin/gh')

def github(repo,n,env=None):
    # Only local operator configuration selects a repo or PR, never model input.
    if not isinstance(repo,str) or not re.fullmatch(r'[A-Za-z0-9_-]+/[A-Za-z0-9_][A-Za-z0-9_.-]*',repo) or type(n)!=int or n<=0:
        raise ValueError('Invalid repository or pull request')
    def get(path):
        return json.loads(subprocess.run([cli(),'api','--hostname','github.com','--method','GET','repos/'+repo+'/'+path],
            env=env,timeout=12,capture_output=True,check=True,text=True).stdout)
    pr=get('pulls/'+str(n))
    sha=pr['head']['sha']
    if not re.fullmatch('[0-9a-f]{40}',sha) or pr['number']!=n:raise ValueError('Unexpected response')
    result=dict(repo=repo,number=n,head=sha,merged=pr['merged'],merged_at=pr['merged_at'],
                state=pr['state'],base=pr['base']['ref'],url=pr['html_url'],checks=None,
                checked=datetime.now(timezone.utc).isoformat())
    try:
        checks=get('commits/'+sha+'/check-runs?per_page=100')
        result.update(checks=[pick(c,'name status conclusion') for c in checks['check_runs']],
                      total=checks['total_count'])
    except (OSError,subprocess.SubprocessError,ValueError,KeyError):pass
    return result

def refresh(data,team):
    import tempfile,os
    cfg=read(data,'evidence_sources.json',{}).get(team,[])
    if not cfg:raise ValueError('No configured pull requests')
    values=[]
    for item in cfg:
        values.append(dict(story=item['story'],**github(item['repo'],item['number'])))
    cache=read(data,'verified_evidence.json',{})
    cache[team]=values
    with tempfile.NamedTemporaryFile(dir=data,mode='w',delete=False) as tmp:
        json.dump(cache,tmp)
    os.replace(tmp.name,data/'verified_evidence.json')

def evidence(root,team,board):
    ids={s['id'] for s in board.get('stories',[]) if s.get('status')!='Deferred'}
    if board.get('team')!=team:raise ValueError('Wrong team')
    result=[]
    for row in read(root,'verified_evidence.json',{}).get(team,[]):
        if row['story'] not in ids:continue
        age=datetime.now(timezone.utc)-datetime.fromisoformat(row['checked'])
        result.append(dict(row,stale=not timedelta(0)<=age<timedelta(hours=2)))
    return dict(board=board['id'],selected_story_ids=sorted(ids),pull_requests=result)

TOOLS={'backlog':'Team epics, features and stories','roadmap':'Team milestones and dates',
       'sprint':'Current sprint goals, scope, recorded planning decisions and blockers',
       'evidence':'Latest configured pull requests and check results, with timestamps',
       'readiness':'Calculated readiness and outstanding conditions'}
def call(root,key,name):
    p=read(root,'portfolio.json',{})
    team=next(t for t in p['teams'] if t['id']==key)
    epics=set(team['active_epics']+team.get('completed_epics',[]))
    features=[f for f in p['features'] if f.get('epic') in epics]
    ids={f['id'] for f in features}
    stories=[s for s in p['stories'] if s.get('feature') in ids]
    if name=='backlog':
        return dict(epics=[pick(e,'id title outcome') for e in p['epics'] if e['id'] in epics],
                    features=[pick(f,'id title epic') for f in features],
                    stories=[pick(s,'id title feature delivery acceptance') for s in stories])
    if name=='roadmap':
        refs={s['id'] for s in stories}
        return [dict(pick(m,'id name start end'),stories=sorted(refs.intersection(m.get('story_refs') or [])))
                for m in p['milestones'] if refs.intersection(m.get('story_refs') or [])]
    boards=[b for b in read(root,'sprints.json',{}).get('boards',[]) if b['team']==key and b.get('phase')=='review']
    if name=='sprint':
        return [dict(pick(b,'id name start end holds plan'),stories=[pick(s,'id title owner status start end hours') for s in b['stories']],
                    decisions=[pick(d,'id instruction impact') for d in b.get('planning_answers',{}).values()]) for b in boards]
    if name=='evidence':return [evidence(root,key,b) for b in boards]
    if name=='readiness':
        import alignment,build,sprint_readiness
        runs=build.read_runs(root)
        cal=build.calendar_schedule({t['id'] for t in p['teams']})
        return {b['id']:sprint_readiness.inspect(b,alignment.inspect(p,b),sprint_readiness.context(b,runs,cal)) for b in boards}
    raise ValueError('Unknown tool')

def rpc(root,team,msg):
    base=dict(jsonrpc='2.0',id=msg.get('id'))
    method=msg.get('method')
    if 'id' not in msg:return
    if method=='initialize':
        result=dict(protocolVersion='2025-06-18',capabilities={'tools':{}},serverInfo=dict(name='progrello',version='0.1.0'))
    elif method=='ping':result={}
    elif method=='tools/list':
        result=dict(tools=[dict(name=k,description=v,inputSchema=dict(type='object',properties={},additionalProperties=False),
                                annotations=dict(readOnlyHint=True)) for k,v in TOOLS.items()])
    elif method=='tools/call':
        params=msg.get('params',{})
        if not isinstance(params,dict) or params.get('name') not in TOOLS or params.get('arguments',{})!={}:
            return dict(base,error=dict(code=-32602,message='Unknown tool or arguments'))
        try:result=dict(content=[dict(type='text',text=json.dumps(call(root,team,params['name'])))])
        except (ValueError,KeyError,OSError,StopIteration,TypeError):result=dict(isError=True,content=[dict(type='text',text='Team data unavailable')])
    else:return dict(base,error=dict(code=-32601,message='Unknown method'))
    return dict(base,result=result)

if __name__=='__main__':
    sys.path.insert(0,str(Path(__file__).resolve().parent))
    if len(sys.argv)==3 and sys.argv[1]=='--refresh-github':
        refresh(DATA,sys.argv[2])
        sys.exit()
    if len(sys.argv)!=2:raise SystemExit('Expected team ID')
    for line in sys.stdin:
        try:
            msg=json.loads(line)
            if not isinstance(msg,dict) or msg.get('jsonrpc')!='2.0':raise ValueError()
            reply=rpc(DATA,sys.argv[1],msg)
        except (TypeError,ValueError):reply=dict(jsonrpc='2.0',id=None,error=dict(code=-32700,message='Invalid request'))
        if reply:print(json.dumps(reply),flush=True)
