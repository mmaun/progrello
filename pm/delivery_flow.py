"""Pull ready submissions into the existing verified, read-only coordination queue."""
import authority
import autonomy
import coordination
import followup
import sprints

TASKS = {
    'flow_intake': (
        'Assess the supplied submission against each criterion now. Return a concrete finding, remaining '
        'gaps, who can clear them and what can progress today. If independent evidence review helps, '
        'return reviewer (exact candidate key). If prerequisites are missing name them. Do not assume a '
        'planned review date is a hard constraint. Respect fixed dates, access holds and permissions.'),
    'flow_handover': (
        'Supply missing handover evidence from existing records only: revision, test results, remaining '
        'dependencies and owner. Identify any input you cannot confirm. Do not open files or run tests.'),
    'flow_review': (
        'Acknowledge with received true. First check your independence, available time, prerequisites and '
        'holds. If unavailable or a hard start applies, return available false and explain. Otherwise set '
        'available true and assess the supplied text now. Return findings with concrete evidence references '
        'in evidence, any gaps and the next owner in reply. This is preliminary evidence review only. '
        'No file reads, commands, testing, formal acceptance or permissions. Do not wait for a suggested date.'),
    'flow_return': (
        'Reconcile the independent findings against acceptance criteria now. Identify the next owner and '
        'remaining dependencies. Return correction only for a specific, evidenced in-scope local defect '
        'requiring the original developer. Do not mark anything done or approve release.'),
    'flow_gap': (
        'Acknowledge the PO finding. Identify the safe next local step, earliest time and dependencies '
        'from existing evidence. This is a status request only. No changes or execution.')
}


def revision(s, result):
    return authority.digest([s['id'],s.get('acceptance'),s.get('owner'),
                             [result.get(k) for k in ('at','workspace','files','tests','evidence','review')]])


def submitted(s, result):
    return (s.get('status')=='In review' and s.get('acceptance') and not s.get('fixed_start')
            and not s.get('hold') and not s.get('blocked') and not s.get('requires_approval')
            and not s.get('approval_required') and not s.get('fixed_review_start')
            and not s.get('review_hold') and not result.get('accepted') and not result.get('blocker')
            and result.get('owner')==s.get('owner') and result.get('mode')=='implement'
            and result.get('outcome')=='review' and result.get('review') and result.get('at'))


def resolve(name, roster):
    if name in roster:return name
    matches=[n for n,role in roster.items() if role==name]
    return matches[0] if len(matches)==1 else None


def reserved(b, today):
    x=b['execution']
    a=x['autonomy']
    cycle=a.get('cycles',{}).get(a.get('current'),{})
    people={r['owner'] for r in cycle.get('queue',[])}
    people.update(s['owner'] for s in autonomy.scope(b) if s['status']=='In progress')
    people.update(c['member'] for c in x.get('consults',{}).values()
                  if c.get('date')==today and not c.get('reply'))
    return people


def valid(state,b,t,job,s,today):
    import programme_v3 as v
    result=coordination.latest(b).get(s['id'],{})
    if not submitted(s,result) or revision(s,result)!=job.get('submission'):return False
    member=job.get('member')
    if not member:return job['phase'] in ('flow_return','flow_intake')
    if (member not in coordination.roster_context(state,b)[0] or v.pins(b).get(member)!=job['pin']
            or member in reserved(b,today)):return False
    if job['phase']=='flow_review':
        return (t.get('reviews') and member!=s['owner'] and job['pin']!=v.pins(b).get(s['owner'])
                and list(v.pins(b).values()).count(job['pin'])==1
                and member in v.specialists(state,b,s,today))
    return job['phase'] in ('flow_handover','flow_gap') and member==s['owner']


def evidence(result):
    import programme_manager as pm
    return {k:pm.clean(result.get(k),limit) for k,limit in (
        ('at',40),('summary',650),('evidence',1200),('tests',700),('review',500),('files',500))}


def run(state,b,now,room,tickets):
    import programme_v3 as v
    today=now.date().isoformat()
    t=v.track(state,b)
    latest=coordination.latest(b)
    roster,slots,_=coordination.roster_context(state,b)
    busy=reserved(b,today)
    jobs=t.setdefault('jobs',{})
    busy.update(j['member'] for j in jobs.values() if j.get('member') and j['day']==today
                and not j.get('cancelled') and not j.get('answered'))
    rows=sorted((s for s in autonomy.scope(b) if submitted(s,latest.get(s['id'],{}))),
                key=lambda s:(s.get('end') or b['end'],s['id']))
    # Previously nominated reviewers and completed exchanges take priority over new enquiries.
    offered={j['story'] for j in jobs.values() if j.get('answered') and not j.get('cancelled')
             and (j.get('reviewer') or j['phase'] in TASKS)}
    rows.sort(key=lambda s:s['id'] not in offered)
    flow=t.setdefault('flow',{})
    previous={k:dict(row) for k,row in flow.items()}
    for sid in list(flow):
        if not any(s['id']==sid for s in rows):del flow[sid]
    for s in rows:
        sid=s['id']
        result=latest[sid]
        token=revision(s,result)
        topic='submission/'+token
        if flow.get(sid,{}).get('revision')!=token:
            flow[sid]=dict(revision=token,title=s['title'],owner=s['owner'],stage='Submitted',at=result['at'])
        item=flow[sid]
        turns={j['phase']:j for j in jobs.values() if j['topic']==topic and not j.get('cancelled')
               and j.get('pin')==(v.pins(b).get(j['member']) if j['member'] else b['execution']['channel']['reference'])}
        pending=next((j for j in turns.values() if not j.get('answered') and j['day']==today),None)
        if pending:
            item.update(stage=next(iter(pending['issues'].values()),'Assigned · awaiting reply'),
                        recipient=pending['member'] or 'PO')
            continue
        turns={k:j for k,j in turns.items() if j.get('answered')}
        def send(phase,member='',**context):
            who=member or 'PO'
            item['recipient']=who
            if member and any(j.get('member')==member and not j.get('cancelled') and not j.get('answered')
                              and j['day']==today for j in jobs.values()):
                item['stage']='Waiting for availability'
                return
            if not room(b):
                item['stage']='Daily limit reached'
                return
            if member and (member not in roster or not v.pins(b).get(member)):
                item['stage']='Check pairing'
                return
            if member in busy:
                item['stage']='Waiting for availability'
                return
            ticket=v.enqueue(state,b,today,phase,topic,sid,member,context=context)
            if ticket:
                t['jobs'][ticket]['submission']=token
                tickets.append(ticket)
                item['stage']='Assigned · awaiting reply'
                if member:busy.add(member)
        hand=turns.get('flow_handover')
        if not hand and not all(result.get(k) for k in ('evidence','tests','files')):
            send('flow_handover',s['owner'])
            continue
        packet=evidence(result)
        if hand:packet['handover']=hand['reply']
        intake=turns.get('flow_intake')
        review=turns.get('flow_review')
        returned=turns.get('flow_return')
        gap=turns.get('flow_gap')
        if gap or returned:
            answer=gap or returned
            item.update(stage='Owner replied' if gap else 'PO assessed findings',summary=answer['reply'],
                        recipient=s['owner'] if gap else 'PO')
            if not gap and returned.get('correction'):
                send('flow_gap',s['owner'],finding=returned['correction'])
            continue
        if review:
            item.update(summary=review['reply'],recipient=review['member'])
            if review.get('denied'):
                item['stage']='Held by policy'
                continue
            if not (review.get('received') and review.get('available') and review.get('evidence')):
                item['stage']='Acknowledged · findings pending' if review.get('received') else 'Review unverified'
                if review['day']==today:continue
            else:
                item.update(stage='Evidence reviewed',findings=review['evidence'])
                send('flow_return',submission=packet,reviewer=review['member'],findings=review['evidence'],reply=review['reply'])
                continue
        plan=next((j for j in reversed(list(jobs.values())) if j['phase']=='plan' and j.get('answered')
                   and j.get('reviewer') and not j.get('cancelled') and j['story']==sid
                   and j['at']>=result['at'] and j['revision']==t['revision']),{})
        nominee=resolve((intake or plan).get('reviewer'),roster)
        matching=[p for p in slots if p['story']==sid and p['member']!=s['owner']]
        if not nominee and not intake and len(matching)==1 and not t.get('reviews'):
            nominee=matching[0]['member']
        if not nominee and intake:nominee=resolve(plan.get("reviewer"),roster)
        if not intake and not nominee:
            send('flow_intake',submission=packet,candidates=v.specialists(state,b,s,today),support=matching)
            continue
        if intake:item['summary']=intake['reply']
        if not nominee:
            item.update(stage='PO assessed · no independent reviewer confirmed',recipient='PO')
            continue
        item['recipient']=nominee
        if not t.get('reviews'):
            item['stage']='Independent review off'
            continue
        if nominee not in v.specialists(state,b,s,today):
            item['stage']='Check availability or pairing'
            continue
        send('flow_review',nominee,submission=packet,planned_window=[p for p in matching if p['member']==nominee])


    for sid,item in flow.items():
        if previous.get(sid)!=item:item['updated']=now.isoformat()


def ready_pool(state,b,today):
    """Only a PO may assign work. Surface one opportunity per free owner."""
    import programme_v3 as v
    a=b["execution"]["autonomy"]
    c=a.get("cycles",{}).get(a.get("current"),{})
    if c.get("phase")!="waiting" or c.get("queue") or c.get("request") or c.get("isolated"):return {}
    if c.get("decision") or c.get("hold_replan") or a.get("refresh"):return {}
    pins=v.pins(b)
    unavailable=reserved(b,today)
    seen=autonomy.attempted(a,c,today)
    pool={}
    for s in sorted(autonomy.scope(b),key=lambda r:r.get("end") or b["end"]):
        n=s["owner"]
        if not pins.get(n) or n in unavailable or n in pool or s['id'] in seen:continue
        if s.get('status')!='To do' or s.get('hold') or s.get('blocked'):continue
        if autonomy.candidate(s,today) or coordination.early_candidate(b,s,today):
            pool[n]=s['id']
    return pool


def wake(state,b,store,today):
    """Refresh the existing planner once per changed opportunity, without creating work rights."""
    import programme_v3 as v
    t=v.track(state,b)
    a=b['execution']['autonomy']
    pool=ready_pool(state,b,today)
    corrections={k:r['revision'] for k,r in t.get('flow',{}).items() if r['stage']=='Owner replied'}
    cycle=a.get('cycles',{}).get(a.get('current'),{})
    if not pool and not corrections:return
    if (cycle.get('phase')!='waiting' or cycle.get('decision') or cycle.get('hold_replan')
            or cycle.get('queue') or cycle.get('request') or a.get('refresh')):return
    policies=authority.manager_policies(store,b)
    rules=authority.effective(*policies)
    if not any(rules.get(k) in ('conditional','allow') for k in ('implement','inspect')):return
    stamp=authority.digest([today,pool,corrections,[(s['id'],s['status']) for s in autonomy.scope(b)]])
    if t.get('opportunity')==stamp:return
    t['opportunity']=stamp
    if corrections:a['manual_review']=True
    a['refresh']=True
    b['execution'].setdefault('monitor',{})['reason']='Available owner · check ready work now'
