"""One PO routing decision, one scoped estimate per assigned participant, one PO review."""
from datetime import date
import pi_planning as pi
import sprints as s

def routing(brief, run, policy):
    draft = brief['draft']
    return dict(task='As product owner assign every candidate story to exactly one lead for estimation. Use roster names verbatim. Return JSON with owners (one name per story in order) and defer (list of {index,reason} for candidates the draft explicitly excludes or defers). Keep these visible without requesting estimates. Do not estimate or start work.',
                team=run['team'], policy=policy, goal=draft['goal'], window=draft['window'],
                stories=draft['stories'], draft_decisions=draft.get('note'), roster=[dict(name=p['name'],role=p['role']) for p in run['people'] if p['role']!='Product Owner'])

def assign(brief,run,policy,answer):
    names = answer['owners']
    roster = [p['name'] for p in run['people'] if p['role']!='Product Owner']
    s.require(isinstance(names,list) and len(names)==len(brief['draft']['stories']) and
              all(roster.count(n)==1 for n in names),'Invalid PO assignment')
    deferred={}
    for row in s.bounded(answer.get('defer',[]),60):
        i=row['index']
        s.require(type(i) is int and 0<=i<len(names) and str(i) not in deferred,'Invalid deferred story')
        deferred[str(i)]=pi.text(row['reason'])
    s.require(len(deferred)<len(names),'No stories selected for estimation')
    brief['estimation']=dict(deferred=deferred,run=run['id'],revision=brief['version'],policy=policy,owners=names,replies={},at=pi.now())

def job(brief,name,state):
    est=brief['estimation']
    draft=brief['draft']
    policy=dict(est['policy'])
    limits=policy.pop('limits',{})
    policy['hours_per_day']=min(policy['hours_per_day'],limits.get(name,24))
    import team_capacity
    at=pi.now()
    w=draft['window']
    return dict(team=brief['team'],member=name,policy=policy,window=w,
                capacity_window=team_capacity.window_budget(w['id'],w['end'],at,policy['hours_per_day']),
                previous_concerns=est.get('initial_replies',{}).get(name,{}).get('blockers'),
                requested_at=pi.now(),goal=draft['goal'],
                stories=[dict(row,index=i) for i,row in enumerate(draft['stories']) if est['owners'][i]==name and str(i) not in est.get('deferred',{})],
                commitments=[{k:row.get(k) for k in ('title','hours','start','end','status')}
                  for b in state['boards'] if b['team']==brief['team'] and b['end']>=draft['window']['id']
                  for row in b['stories'] if row.get('owner')==name and row['status'] not in s.COMPLETED + ('Deferred',)])

def explanation(value):
    import json
    if isinstance(value,(list,dict)) and value:
        value=json.dumps(value,ensure_ascii=False)
    return pi.text(value,12000)

def record(brief,name,answer):
    e=brief['estimation']
    s.require(name in e['owners'] and name not in e['replies'] and type(answer['agreed']) is bool,'Unexpected estimate')
    result=dict(agreed=answer['agreed'],basis=explanation(answer['basis']),blockers=explanation(answer.get('blockers') or 'No blocker information supplied'),at=pi.now())
    if result['agreed']:
        w=brief['draft']['window']
        hours=min(e['policy']['hours_per_day'],e['policy'].get('limits',{}).get(name,24))
        days=lambda start,end:(date.fromisoformat(end)-date.fromisoformat(start)).days+1
        available=s.hours(answer['available'])
        ceiling=days(w['id'],w['end'])*hours
        if brief.get('backlog_scope') and brief.get('planning',{}).get('started'):
            import team_capacity
            ceiling=team_capacity.window_budget(w['id'],w['end'],brief['planning']['started'],hours)['ceiling']
        s.require(available<=ceiling,'Invalid net capacity')
        required={i for i,n in enumerate(e['owners']) if n==name and str(i) not in e.get('deferred',{})}
        rows=[]
        daily={}
        for row in s.bounded(answer['estimates'],60):
            i=row['index']
            s.require(type(i) is int and i in required,'Unexpected estimate index')
            required.remove(i)
            a,b=s.day(row['start']),s.day(row['end'])
            s.require(w['id']<=a<=b<=w['end'],'Estimate outside sprint')
            effort=s.hours(row['hours'])
            for d in range(days(a,b)):
                slot=date.fromisoformat(a).toordinal()+d
                daily[slot]=daily.get(slot,0)+effort/days(a,b)
                s.require(daily[slot]<=hours,'Daily capacity exceeded')
            rows.append(dict(index=i,hours=effort,start=a,end=b))
        s.require(not required and sum(r['hours'] for r in rows)<=available,'Incomplete or overloaded estimate')
        result.update(available=available,estimates=rows)
    e['replies'][name]=result

def validate(brief,body):
    e=brief['estimation']
    names=set(active(e))
    replies=e['replies']
    s.require(e['revision']==brief['version'] and all(replies.get(n,{}).get('agreed') for n in names),'Awaiting agreement')
    s.require({m['name']:m['available'] for m in body['members']}=={n:replies[n]['available'] for n in names},'Capacity changed')
    draft=brief['draft']
    s.require(body['start']==draft['window']['id'] and len(body['work'])==len(e['owners']),'Scope changed')
    for i,row in enumerate(body['work']):
        name=e['owners'][i]
        original=draft['stories'][i]
        if str(i) in e.get('deferred',{}):
            s.require(row.get('defer')==e['deferred'][str(i)] and all(row.get(k)==original.get(k) for k in ('title','acceptance','existing_id','epic','feature')),'Deferred work changed')
            continue
        estimate=next(x for x in replies[name]['estimates'] if x['index']==i)
        s.require(all(row.get(k)==original.get(k) for k in ('title','acceptance','existing_id','epic','feature')) and
                  not row.get('defer') and row['owner']==name and
                  all(row[k]==estimate[k] for k in ('hours','start','end')),'Work differs from agreement')

def confirmed_scope(brief,run):
    """Keep the agreed work immutable while the PO writes the delivery plan."""
    e=brief['estimation']
    roles={p['name']:p['role'] for p in run['people'] if p['role']!='Product Owner'}
    replies=e['replies']
    if not all(replies.get(n,{}).get('agreed') and n in roles for n in active(e)):
        return None
    members=[dict(name=n,role=roles[n],available=replies[n]['available']) for n in active(e)]
    work=[]
    for i,row in enumerate(brief['draft']['stories']):
        name=e['owners'][i]
        if str(i) in e.get('deferred',{}):
            work.append(dict(row,index=i,defer=e['deferred'][str(i)]))
            continue
        estimate=next(x for x in replies[name]['estimates'] if x['index']==i)
        work.append(dict(row,owner=name,**estimate))
    return dict(members=members,work=work,start=brief['draft']['window']['id'])

def assemble(brief,run,answer):
    scope=confirmed_scope(brief,run)
    s.require(scope and answer.get('team_agreed') is True,'Missing agreement')
    approaches=answer['approaches']
    s.require(isinstance(approaches,list),'Expected delivery approaches')
    s.require(len(approaches)==len(scope['work']),'Incomplete PO delivery plan')
    for i,row in enumerate(scope['work']):
        if not row.get('defer'):
            row['approach']=pi.text(approaches[i])
            s.require(row['approach'].casefold()!='deferred','Approach misaligned')
    return dict(answer,**scope)


def active(est):
    return list(dict.fromkeys(n for i,n in enumerate(est['owners']) if str(i) not in est.get('deferred',{})))

def reduce_scope(brief,answer):
    est=brief['estimation']
    s.require(est.get('rounds',0)<3,'Scope review limit reached')
    rejected={n for n in active(est) if est['replies'][n]['agreed'] is False}
    deferred={}
    for row in s.bounded(answer['defer'],60):
        i=row['index']
        s.require(type(i) is int and 0<=i<len(est['owners']) and str(i) not in deferred,'Unknown story')
        s.require(str(i) not in est.get('deferred',{}) and est['owners'][i] in rejected,'Keep confirmed assignments')
        deferred[str(i)]=pi.text(row['reason'])
    s.require(deferred and len(set(deferred)|set(est.get('deferred',{})))<len(est['owners']),'No viable scope')
    for name in rejected:
        s.require(any(est['owners'][int(i)]==name for i in deferred),'Resolve each rejected assignment')
    est['deferred']={**est.get('deferred',{}),**deferred}
    est['reduced']=True
    est['rounds']=est.get('rounds',0)+1
    est.setdefault('initial_replies',{}).update({n:est['replies'].pop(n) for n in rejected})
    brief['version']+=1
    est['revision']=brief['version']
    brief.pop('waiting',None)
    est.pop('reviewed',None)

def review_request(brief,run,protocol):
    """Request a founder-review proposal while keeping delivery gates explicit."""
    return dict(task='As PO resolve planning decisions under your authority. Return a conditional sprint_plan for founder review only, with a nonempty holds list of unresolved pre-kickoff decisions. This does not start work or approve external actions. Restate goal only for included scope. Confirm the named estimation leads as proposed owners for this plan if appropriate. A prior backlog owner may be empty. Estimates came from read-only forks with shell intentionally disabled. This says nothing about execution session access. Do not assert access, deploy permissions, dependency readiness or CSO approval. Flag unverified dependencies, ownership, required founder decisions and excluded scope. The team agreed the estimates, and execution remains blocked until conditions are resolved. Use team_agreed true only for actual agreed estimates. Return one approach string per original index in order, using Deferred for deferred work. If no responsible proposal is possible return sprint_wait with note.',
                brief_id=brief['id'],version=brief['version'],prior=brief['waiting'],
                scope=confirmed_scope(brief,run),window=brief['draft']['window'],
                replies=brief['estimation']['replies'],protocol=protocol)
