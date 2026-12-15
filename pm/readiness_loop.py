"""One evidence round per sprint snapshot, with a bounded follow-up.
The dispatcher owns writes. All work is planning-only and scoped to registered members.
"""
import re
from datetime import datetime,timedelta
import time
import alignment
import subprocess
import pi_planning as pi
import sprint_readiness as readiness
import sprints
import estimate_worker as worker

_capabilities={}
def upgraded(members,active,replies):
    # Cheap local capability check only. Never trigger a model on a timer.
    ready=[]
    for name in active:
        if not replies.get(name,{}).get('legacy'):continue
        target=members[name]
        if 'socket' not in target:
            ready.append(name)
            continue
        key=(target['socket'],target['uid'],target.get('_team'))
        when,enabled=_capabilities.get(key,(0,False))
        if time.monotonic()>=when:
            try:enabled=bool(worker.request(target,dict(operation='ping',team=target['_team'])).get('readiness'))
            except (ValueError,KeyError,OSError,AttributeError,subprocess.SubprocessError):enabled=False
            _capabilities[key]=(time.monotonic()+300,enabled)
        if enabled:ready.append(name)
    return ready

def changes(b,replies):
    updates={}
    for name,m in b['plan']['members'].items():
        r=replies.get(name,{})
        if not r.get('legacy'):
            if r.get('conflict'):updates[name]=r['conflict'].get('available')
            continue
        expected=[(i,s['hours'],s['start'],s['end']) for i,s in enumerate(b['stories']) if s.get('owner')==name and s.get('status')!='Deferred']
        rows=r.get('estimates')
        terms=[(x.get('index'),x.get('hours'),x.get('start'),x.get('end')) for x in rows if isinstance(x,dict)] if isinstance(rows,list) else []
        if r.get('agreed') is not True or m['available']!=r.get('available') or len(expected)!=len(terms) or not all(x in terms for x in expected):
            updates[name]=r.get('available') if readiness.number(r.get('available')) else None
    return updates


STEPS={
 'backlog':'Review prioritisation and link stories to published objectives.',
 'dor':'Confirm acceptance, ownership and estimates for each story.',
 'runway':'Verify design, architecture and infrastructure prerequisites.',
 'capacity':'Reconcile deductions with the assigned load.',
 'dependencies':'Confirm sequencing, external owners and remaining release gates.',
 'goals':'Verify measurable outcomes against the strategy.',
 'load':'Confirm velocity or check each owner’s hours including additional sprint support.',
 'done':'Collect explicit agreement on testing, review and integration.',
 'vote':'Collect a sprint vote. Address low confidence before a new vote.',
 'setup':'Verify access, test environments and ceremony dates.'}

def signature(board,ctx):
    return alignment.digest([board['team'],board['id'],board['start'],board['end'],board['plan'],
        [s for s in board['stories'] if s['status']!='Deferred'],ctx['voters']])

def start(b,ctx,config,report,today):
    if (b.get('phase')!='review' or b.get('approvals') or b.get('definition_request')
        or b['end']<today or not report['current'] or not b.get('readiness_review')
        or any(n not in b.get('check_results',{}) for n in b.get('check_owners',[]))):return False
    checks=readiness.inspect(b,report,ctx)['checks']
    gaps=[c['id'] for c in checks if c['status'] in ('fail','pending')]
    sig=signature(b,ctx)
    old=b.get('pursuit',{})
    members=config.get('engineering',{}).get('members',{})
    active=[n for n in ctx['voters'] if n in members and not members[n].get('paused')]
    missing=[n for n in ctx['voters'] if n not in active and n!=ctx.get('po')]
    fresh=old.get('scope')!=sig
    now=pi.now()
    policy=config.get('engineering',{}).get('policy',{})
    recheck=False
    if not fresh:
        if old['stage']!='waiting':return False
        if old.get('manual') and not set(gaps).difference({'backlog','goals'}):
            old.pop('manual',None)
            submit(b)
            sprints.history(b,'Progrello','Asked PO to check remaining sprint evidence')
            return True
        connected=set(old['missing']).intersection(active)
        due=old.get('due') and now>=old['due']
        changed=changes(b,old['replies'])
        recheck=bool(changed and not old.get('reconciled') and set(changed).intersection(active))
        available=upgraded({n:dict(m,_team=b['team']) for n,m in members.items()},active,old['replies'])
        if not (connected or due or old.get('manual') or available or recheck):return False
        if not (due or old.get('manual')):
            active=sorted(set(available)|connected|(set(changed).intersection(active) if recheck else set()))
    if not gaps and not any(r['gaps'] for r in report['rows']) and not b.get('holds'):return False
    if not set(gaps).difference({'backlog','goals'}) and not b.get('holds') and not any(r['gaps'] for r in report['rows']):return False
    loop=dict(scope=sig,at=now,stage='collecting',owners=active,missing=missing,checks=gaps,
              round=1 if fresh else old['round']+1,replies={} if fresh else dict(old['replies']))
    loop['policy']=dict(policy,limits={n:m['daily_limit'] for n,m in members.items() if 'daily_limit' in m})
    loop['reconciled']=recheck or (not fresh and old.get('reconciled',False))
    if not fresh:
        loop['previous']=old['replies']
        loop['audit']=(old.get('audit',[])+[dict(at=old.get('reviewed'),round=old['round'],checks=old['checks'],owners=old['owners'])])[-12:]
    for n in active:loop['replies'].pop(n,None)
    b['pursuit']=loop
    sprints.history(b,'Progrello','Requested sprint readiness evidence from the team' if active else 'Requested PO review of open checks')
    if not active:submit(b)
    return True

def events(b):
    loop=b.get('pursuit',{})
    if loop.get('stage')=='collecting':
        for name in loop['owners']:
            if name not in loop['replies']:
                yield dict(kind='readiness',id=b['id'],version=str(loop['round'])+'-'+loop['at'],member=name,at=loop['at'])

def job(b,name):
    loop=b['pursuit']
    rows=[dict(s,index=i) for i,s in enumerate(b['stories']) if s['status']!='Deferred']
    policy=dict(loop.get('policy',{}))
    policy['hours_per_day']=min(policy.get('hours_per_day',24),policy.pop('limits',{}).get(name,24))
    policy['calendar']='All calendar days including weekends. This is an upper bound only. Deduct actual outages, commitments and support.'
    checks=b['readiness_review']['checks']
    goals=checks.get('goals')
    # Send the actual proposal even when only alignment is being queried.
    measure=goals.get('measure') if isinstance(goals,dict) else None
    epics=b['definitions']['answer'].get('epics',{})
    import team_capacity
    requested=pi.now()
    target=min(policy['hours_per_day'],policy.get('target_hours_per_session',24))
    budget=team_capacity.window_budget(b['start'],b['end'],requested,target)
    if policy.get('target_hours_per_session'):
        policy['directive']=(f'Founder target is {target} active hours per calendar day for EACH session independently, including weekends. '
            f'For this session alone, start from {int(budget["ceiling"])} whole hours gross remaining, including the partial first day. '
            'Use this target rather than previous weekday or human defaults. Deduct real constraints and reserves, explain any shortfall. Count only remaining commitments. '
            'Elapsed time is already excluded. Use whole net hours rounded down, document any rounding reserve. This forecast is not a quota guarantee. '
            'Do not increase scope. State Session target: N h on a separate basis line with your actual daily target.')
    return dict(requested_at=requested,capacity_window=budget,goals=dict(measure=measure),
        epic_measures={key:value.get('success') for key,value in epics.items() if isinstance(value,dict)},
        approved_planning=[dict(id=r['id'],instruction=r['instruction'],decision=r['decision']) for r in b.get('planning_answers',{}).values()],
        planning_rule='Use approved planning decisions as binding for scope. Do not request reconfirmation. No operational permission.',
        sprint_success=b['plan'].get('success'),
        policy=policy,po_questions=dict(loop.get('questions',{}).get(name,{}),capacity_policy=(
            'Use capacity_window.ceiling as a maximum including weekends. Explain gross active hours by day, quoting known shared model limits, tool windows, concurrency and other commitments. Label unknowns, do not invent telemetry. Do not subtract elapsed time twice. '
            'Hours apply when the team has no historical point velocity. In basis include these FOUR standalone lines, replacing placeholders: '
            'Velocity: none (or established or unknown; use none only when there is no team point history); '
            'Net: N h (your latest net hours after deductions); Extra sprint support: N h (hours on others’ stories beyond your assigned work and not deducted already, 0 h if none); '
            'Delivery objection: none (only if you can commit with mitigations, otherwise state the actual objection). '
            'Never include parentheses on these lines. Give a fresh vote and describe how earlier concerns are mitigated, who acts and when. Distinguish blockers to commitment from conditions for a higher vote. '
            'Independently confirm your assigned hours, acceptance, handoffs, design needs and environment gaps. Keep prior confirmations where still valid.')),prior_owner_reply=loop.get('previous',{}).get(name),
        confirmed_basis=b.get('check_results',{}).get(name,{}).get('basis'),
        acceptance_context={s['id']:b['definitions']['answer']['stories'].get(s['id'],{}) for s in rows if s['owner']==name},
        operation='readiness',team=b['team'],member=name,window=dict(id=b['start'],end=b['end']),
        goal=b['plan']['goal'],done=b['plan'].get('done'),capacity=b['plan']['members'].get(name),
        stories=[s for s in rows if s['owner']==name],scope=[(s['title'],s['owner']) for s in rows],
        issues=b.get('holds',[]),checks={k:STEPS[k] for k in loop['checks']},
        previous_findings={k:str(v.get('evidence',''))[:850] for k,v in b['readiness_review']['checks'].items()
                           if k in loop['checks'] and isinstance(v,dict)})

def deliver(target,payload):
    if 'socket' not in target:
        return worker.ADAPTERS[target.get('provider','claude')].run(target,payload)
    info=worker.request(target,dict(operation='ping',team=payload['team']))
    if info.get('readiness'):return worker.request(target,payload)
    if not payload['stories']:return dict(legacy=True,basis='Estimate-only connector. Voting unavailable.')
    # Legacy workers supply estimates only. They cannot sign off or vote.
    legacy=dict(payload,operation='estimate',
        evidence_needed='Reconcile previous estimate with calendar days including weekends. Give exact gross hours, leave, holidays, support and other commitments then net. Explain differences with prior owner reply. Consider linked acceptance and report missing criteria. No forced agreement. Include in the estimate basis independent relative story point estimates by story ID and net point capacity if known, never derive points from hours. Identify acceptance criteria included in estimates and unresolved dependency, access or environment risks. No execution.')
    result=worker.request(target,legacy)
    if not isinstance(result.get('agreed'),bool):raise ValueError('Missing estimate response')
    return dict(legacy=True,basis=result['basis'],blockers=result.get('blockers'),agreed=result['agreed'],
                estimates=result.get('estimates'),available=result.get('available'))

def collect(b,name,result):
    loop=b['pursuit']
    sprints.require(loop['stage']=='collecting' and name in loop['owners'] and name not in loop['replies'],'Unexpected readiness reply')
    sprints.require(isinstance(result,dict) and alignment.populated(str(result.get('basis',''))[:3000]),'Missing readiness evidence')
    item=dict(at=pi.now(),basis=pi.text(result['basis'],12000),blockers=str(result.get('blockers') or '')[:3000])
    if result.get('legacy'):
        item.update(legacy=True,agreed=result.get('agreed'),available=result.get('available'),estimates=result.get('estimates'))
    else:
        prior=loop.get('previous',{}).get(name)
        if prior and name in changes(b,{name:prior}):
            item['conflict']=dict(available=changes(b,{name:prior})[name])
        vote=result.get('vote')
        sprints.require(vote is None or (type(vote)==int and 1<=vote<=5),'Invalid confidence vote')
        item.update(vote=vote,done=result.get('done') if type(result.get('done')) is bool else None,
                    points=result.get('points'),limit=result.get('limit'))
    loop['replies'][name]=item
    loop['changes']=changes(b,loop['replies'])
    sprints.history(b,name,'Returned estimates only' if item.get('legacy') else 'Returned readiness evidence')
    if all(n in loop['replies'] for n in loop['owners']):submit(b)

def submit(b):
    loop=b['pursuit']
    loop['stage']='review'
    b['definition_request']=pi.now()
    b.setdefault('definition_followup',{}).update(checks=loop['checks'],missing=loop['missing'])

def guide(b,payload):
    loop=b.get('pursuit')
    if not loop:return
    payload['team_evidence']=loop['replies']
    if loop.get('policy',{}).get('target_hours_per_session'):
        payload['session_policy']=loop['policy']
        payload['task']+=(' The founder set a separate daily active-hours target PER SESSION including weekends. Use current formal forecasts for the remaining window. '
            'The board may still show old net hours. Return current capacity.hours including deductions; the server reconciles verified target changes after your reply. '
            'Never count elapsed time twice or assume unlimited shared quota. If current owner math is verified and fits, pass capacity using those figures. Do not change scope. ')
    payload['estimate_discrepancies']=changes(b,loop['replies'])
    payload['task']+=(' team_evidence is the most recent evidence. A change to terms requires reconciliation, never mark capacity passed while estimates differ. '
      'If overloaded, propose the smallest coherent deferral for founder review in capacity.evidence using story titles and a separate capacity.proposal string of up to 350 characters without IDs. Preserve mandatory scope. ')
    payload['task']+=(' If you are a voter listed as context.po, provide your own vote in votes and set vote.self_attested true only for your own vote. '
        'Set done.self_attested true only if you personally accept the definition. Never answer for another member. Coordinate the open checks from team_evidence. Legacy replies are estimates only, never votes or agreement to done. '
        'Use actual story points and net point capacity only when evidenced by the team. Highlight changed estimates or conflicts. '
        'Keep verified capacity and other prior passes where still supported. Never silently change approved scope or terms. '
        'Confirm actual architecture and UX needs, external dependencies, acceptance and board readiness. '
        'Write a positive measurable sprint contribution for each epic using its actual theme ID. '
        'When objectives are unavailable, separately report backlog.refined and goals.measurable booleans, backlog.sprints and goals.measure from real strategy evidence. No fabricated PI links. '
        'Report precise remaining owner and next step per check. Do not grant exceptions or operational permissions.')

def finish(b,report,ctx):
    loop=b.get('pursuit')
    if not loop:return
    if loop.get('stage')=='collecting':return
    loop.update(stage='waiting',reviewed=pi.now(),due=None)
    gaps=[c['id'] for c in readiness.inspect(b,report,ctx)['checks'] if c['status'] in ('pending','fail')]
    # A single timed retry for moving dependencies; thereafter wait for changed evidence.
    if loop['stage']=='waiting' and loop['round']==1 and set(gaps).intersection({'dependencies','setup','runway'}) and not any('founder' in h.lower() for h in b.get('holds',[])) and loop['owners']:
        due=datetime.fromisoformat(pi.now())+timedelta(hours=24)
        if due.date().isoformat()<=b['end']:loop['due']=due.isoformat()

def decorate(b):
    loop=b.get('pursuit')
    if not loop:return
    collecting=loop['stage']=='collecting'
    remaining=[n for n in loop['owners'] if n not in loop['replies']]
    legacy=[n for n,v in loop['replies'].items() if v.get('legacy')]
    status=('PO reviewing evidence' if b.get('definition_request') else
            'Waiting for '+', '.join(remaining) if collecting else
            'Team follow-up scheduled' if loop.get('due') else 'Waiting for new evidence')
    replies={**(loop.get('previous',{}) if collecting else {}),**loop['replies']}
    corrected=changes(b,replies)
    if not collecting and legacy and not b.get('definition_request'):status='Connector update needed for team votes'
    if not collecting and corrected and not b.get('definition_request'):status='Revised estimates need review'
    if loop.get('manual'):status='Team follow-up requested'
    b['team_answers']={n:{k:v.get(k) for k in ('at','basis','blockers','vote','done','legacy')} for n,v in replies.items()}
    cap=b.get('readiness_review',{}).get('checks',{}).get('capacity',{})
    proposal=None
    if corrected and isinstance(cap,dict) and cap.get('status')=='fail' and not collecting and not b.get('definition_request'):
        text=cap.get('proposal')
        if not isinstance(text,str):
            match=re.search(r'PROPOSED [^:]{0,70}DEFERRAL[^:]{0,40}: ([^.]{10,390})\.',str(cap.get('evidence','')),re.I)
            text=match[1]+'.' if match else ''
        if 0<len(text)<=420:
            proposal=re.sub(r'\b(?:ST|EP|FT)-[\w-]+\s*','',text,flags=re.I).strip()
    b['follow_up']=dict(proposal=proposal,changes=corrected,busy=bool(collecting or loop.get('manual') or b.get('definition_request')),status=status,missing=loop['missing'],legacy=legacy,due=loop.get('due'),reviewed=loop.get('reviewed'))
    for c in b['readiness']['checks']:
        if c['status'] in ('pass','exception'):continue
        owner='PO'
        if c['id'] in ('done','vote','load','dor','capacity','setup','dependencies','runway'):
            owner='PO + '+', '.join(b['plan']['members'])
        step=STEPS[c['id']]
        if c['status']=='undone':
            owner='Founder'
            step='Decide whether to waive PI mapping for this sprint.'
        if c['id'] in ('vote','done') and legacy:
            owner='Connector administrator'
            step='Update the estimate-only connector for '+', '.join(legacy)+'.'
        c.update(owner=owner,step=step,next=loop.get('due'))
    b.pop('pursuit',None)
