"""PO-commissioned checks. Remote inputs never select commands, paths or credentials."""
import json, re, subprocess, hashlib
from datetime import datetime, timezone
import planning_tools as tools
import pi_planning as pi
import alignment


def identity(kind,x):
    fields={'pull':['repo','number'],'test':['suite','case'],'job':['job'],'record':['label','finding']}
    return alignment.digest([x[k] for k in fields[kind]])


def catalogue(data,private,b):
    ids={s['id']:s['owner'] for s in b['stories'] if s['status']!='Deferred' and s.get('owner')}
    cfg=tools.read(private,'readiness_sources.json',{}).get(b['team'],{})
    menu=[]
    def add(kind,x,label):
        if x.get('story') in ids:
            menu.append(dict(id='V'+str(len(menu)+1),story=x['story'],owner=ids[x['story']],kind=kind,label=label,ref=identity(kind,x)))
    for x in tools.read(data,'evidence_sources.json',{}).get(b['team'],[]):
        add('pull',x,'Check change #'+str(x['number'])+' and CI')
    for x in cfg.get('reports',[]):
        if x.get('board')==b['id']:add('test',x,'Check test '+str(x['case'])[:80])
    for x in cfg.get('jobs',[]):
        if x.get('board')==b['id']:add('job',x,'Inspect job '+str(x['job']))
    for x in cfg.get('records',[]):
        if x.get('board')==b['id'] and x.get('label'):add('record',x,x['label'][:100])
    return menu


def commission(data,private,b,session,target,ask):
    import delivery_runtime as delivery
    menu=catalogue(data,private,b)
    if not menu:return dict(error='No scoped checks configured')
    request=dict(team=b['team'],board=b['id'],window=[b['start'],b['end']],menu=menu,
        stories=[dict(id=s['id'],title=s['title'],owner=s.get('owner')) for s in b['stories'] if s['status']!='Deferred'],
        gaps={k:x.get('evidence','')[:500] for k,x in b.get('readiness_review',{}).get('checks',{}).items()
              if isinstance(x,dict) and x.get('status') in ('pending','fail')},
        task='As PO commission all relevant read-only checks for this sprint including supported tests, deployment records, failed jobs and merge dependencies. Return {"checks":["V1","V2"]} with exact menu IDs only. Assigned engineers are fixed. No execution, approval or operational instructions.')
    key=delivery.request_id(b['team'],session+alignment.digest(menu),0)
    delivery.path_for(private,key).parent.mkdir(mode=0o700,exist_ok=True,parents=True)
    result=delivery.run(private,key,ask,target,request)
    selected=result.get('checks')
    if not isinstance(selected,list) or not selected or not all(isinstance(x,str) and x in {m['id'] for m in menu} for x in selected):
        return dict(error='PO did not return a valid verification assignment')
    return dict(tasks=[m for m in menu if m['id'] in selected],at=pi.now())


def read_job(x,pulls,env):
    sha=x['sha']
    number=x['job']
    repo=x['repo']
    if not (type(number)==int and number>0 and re.fullmatch(r'[A-Za-z0-9_-]+/[A-Za-z0-9_][A-Za-z0-9_.-]*',repo)
            and re.fullmatch('[a-f0-9]{40}',sha)
            and any(p['repo']==repo and p['story']==x['story'] and p['number']==x['number'] and p['head']==sha for p in pulls)):
        raise ValueError('Job not tied to current head')
    def get(suffix):
        return subprocess.run([tools.cli(),'api','--hostname','github.com','--method','GET',
            'repos/'+repo+'/actions/jobs/'+str(number)+suffix],env=env,timeout=20,capture_output=True,check=True).stdout
    meta=json.loads(get(''))
    if meta['head_sha']!=sha or meta['id']!=number:raise ValueError('Job mismatch')
    raw=get('/logs')
    if len(raw)>8000000:raise ValueError('Oversized log')
    markers=x['markers']
    matched=bool(markers) and all(isinstance(m,str) and m and m.encode() in raw for m in markers)
    return dict(job=number,story=x['story'],head=sha,conclusion=meta['conclusion'],
                failed_steps=[s['name'][:90] for s in meta['steps'] if s.get('conclusion')=='failure'][:5],
                digest=hashlib.sha256(raw).hexdigest(),matched=matched,
                observation=x['finding'][:350] if matched and meta['conclusion']=='failure' else '')


def assess(task,info):
    kind=task['kind']
    rows=[x for x in info.get(dict(pull='pulls',test='test_reports',job='jobs',record='records')[kind],[])
          if x.get('story')==task['story'] and not x.get('unavailable')]
    for x in rows:
        if identity(kind,x)!=task['ref']:continue
        if kind=='pull' and task['label']=='Check change #'+str(x['number'])+' and CI':
            checks=x.get('checks') or []
            failed=[c for c in checks if c['conclusion'] in ('failure','cancelled','timed_out','action_required')]
            complete=checks and len(checks)==x.get('total') and all(c['conclusion']=='success' for c in checks)
            return ('Failed' if failed else 'Passed' if complete else 'Incomplete',
                    ('Merged' if x['merged'] else x['state'])+' · '+x['head'][:8]+' · '+str(sum(c['conclusion']=='success' for c in checks))+'/'+str(len(checks))+' checks passed')
        if kind=='test' and task['label']=='Check test '+str(x['case'])[:80]:
            return ('Passed' if x['case_passed'] else 'Unconfirmed',x['commit'][:8]+' · '+str(x['passed'])+'/'+str(x['total'])+' suite cases')
        if kind=='job' and task['label']=='Inspect job '+str(x['job']):
            return ('Failed' if x['conclusion']=='failure' else 'Inspected',x['observation'] or 'Log inspected · '+str(x['conclusion']))
        if kind=='record' and x.get('label')==task['label']:
            return ('Recorded',x['finding'])
    return ('Unavailable','No matching current evidence')


def bind(q,info):
    order=q.get('verification')
    if not order:return
    order['checked']=pi.now()
    for t in order['tasks']:
        t['status'],t['finding']=assess(t,info)
        t.pop('review',None)
        t.pop('reviewed_at',None)
        if t['kind']=='record':
            t['expires']=next((x.get('expires') for x in info['records'] if identity('record',dict({'label':None},**x))==t['ref']),None)


def guide(payload,q,kind):
    order=q.get('verification')
    if not order:return
    tasks=[dict(t) for t in order['tasks']]
    for t in tasks:
        if t.get('expires') and datetime.fromisoformat(t['expires'])<=datetime.now(timezone.utc):
            t.update(status='Expired',finding='Recheck required')
            t.pop('review',None)
    if kind=='readiness':
        own=[x for x in tasks if x['owner']==payload['member']]
        if not own:return
        payload['verification_results']=own
        payload['po_questions']['verification']=('The read-only verifier performed your PO assignments. Independently review each verification_results finding against the story. Include one line per assignment in basis exactly like V1: short conclusion, stating what remains unverified. Use your own assigned IDs. Never claim you ran a check yourself. Reassess blockers and give a fresh confidence vote. No changes or operations.')
    elif kind=='definitions':
        payload['verification_results']=tasks
        payload['task']+=(' Reconcile verification_results with owner replies. Failed, incomplete, stale and unavailable checks cannot prove readiness. A skipped test is not a pass. A CI pass never grants release or proves isolation. Distinguish verified failure cause from an implemented fix. Respect standing permissions. Record any remaining operational waits as evidence. Return planning_actions=[] unless a genuinely new answer is possible. ')


def accept(q,owner,reply):
    if reply.get('legacy'):return
    for t in q.get('verification',{}).get('tasks',[]):
        if t['owner']!=owner:continue
        match=re.search(r'(?im)^\s*[-*]?\s*'+re.escape(t['id'])+r'(?:[ \t]*\([^()\n]{1,140}\)|,[^:\n]{1,120})?:[ \t]*([^\n]+)',reply['basis'])
        if match:
            t['review']=match[1][:300]
            t['reviewed_at']=reply.get('at')


def handoffs(order,board):
    """Return deduplicated work for existing change and founder approval processes."""
    owners={s['id']:s.get('owner') for s in board.get('stories',[]) if s.get('status')!='Deferred'}
    pending={}
    for task in order.get('tasks',[]):
        if task.get('status')!='Failed' or owners.get(task['story'])!=task['owner']:continue
        row=pending.setdefault(task['story'],dict(story=task['story'],owner=task['owner'],
            permission='controlled',checks=[]))
        row['checks'].append(task['id'])
    return list(pending.values())+[dict(permission='founder',hold=h) for h in board.get('holds',[])
        if isinstance(h,str) and 'founder' in h.casefold()]


def present(q,board):
    order=q.get('verification')
    if not order or not board:return
    # Render a copy. The original findings remain in the session audit trail.
    order=dict(order,tasks=[dict(t) for t in order['tasks']])
    q['verification']=order
    for name,reply in board.get('pursuit',{}).get('replies',{}).items():
        if order.get('checked') and reply.get('at','')>=order['checked']:
            accept(q,name,reply)
    owners={s['id']:s.get('owner') for s in board.get('stories',[]) if s.get('status')!='Deferred'}
    for t in order['tasks']:
        if owners.get(t['story'])!=t['owner']:
            t.update(status='Superseded',finding='Story or assignment changed')
            t.pop('review',None)
        elif t.get('expires') and datetime.fromisoformat(t['expires'])<=datetime.now(timezone.utc):
            t.update(status='Expired',finding='New evidence needed')
            t.pop('review',None)
    order['handoffs']=handoffs(order,board)
