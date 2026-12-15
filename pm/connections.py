"""Founder-only, redacted views and controls for registered local connectors."""
import time
import secrets
import subprocess
from pathlib import Path
import estimate_worker as transport
import pi_planning as pi
import sprints
import po_monitor as monitor

def discover(key,members,agent=None,roster=()):
    found={}
    cache={}
    registered=dict(members)
    if agent and agent.get('po_terminal'):
        target=agent['po_terminal']
        registered[target.get('role','PO')]=target
    for name,target in registered.items():
        try:
            if target.get('provider')=='a2a':
                import a2a_http
                a2a_http.discover(target)
                found[name]=dict(link='A2A · '+target['skill'],activity='Available',provider='a2a')
            elif 'socket' in target:
                endpoint=(target['socket'],target['uid'])
                if endpoint not in cache:
                    info=transport.request(target,dict(operation='ping',team=key))
                    cache[endpoint]=transport.request(target,dict(operation='identities',team=key)) if info.get('relay_version',0)>=3 else {}
                item=cache[endpoint].get(name,{})
                found[name]=dict(link=item.get('status','Pairing required'),activity=item.get('peer','Unknown'),
                    reference=item.get('reference'),verified=item.get('verified',False),provider='Claude Code')
            else:
                adapter=transport.ADAPTERS[target.get('provider','claude')]
                _,activity=adapter.resolve(name,target,adapter.discover(target))
                found[name]=dict(link='Local adapter',activity=activity,provider=target.get('provider','claude'))
        except (OSError,ValueError,TypeError,KeyError,subprocess.SubprocessError):
            found[name]=dict(link='Unavailable',activity='Unknown',provider=target.get('provider','Unknown'))
    candidates={}
    if agent and agent.get('cli') and not agent.get('po_terminal'):
        try:
            sessions=transport.Claude.discover(agent)
            for person in roster:
                name=person['name']
                if name in members or person['role']=='Product Owner':
                    continue
                match=[a for a in sessions if a.get('name')==name and a.get('sessionId')
                       and a['sessionId']!=agent.get('session') and a.get('cwd') and Path(a['cwd']).is_dir()]
                if len(match)==1:
                    candidates[name]=dict(token=secrets.token_hex(16),target=dict(cli=agent['cli'],provider='claude',
                        session=match[0]['sessionId'],cwd=match[0]['cwd']))
        except (OSError,ValueError,TypeError,subprocess.SubprocessError):
            pass
    return dict(checked=pi.now(),directory_due=time.monotonic()+30,found=found,candidates=candidates,expires=time.monotonic()+300)

def audit(dispatch,key,member,status,event):
    history=dispatch.records.setdefault('_history',[])
    history.append(dict(team=key,name=member,at=pi.now(),status=status,kind=event['kind'],ref=event.get('id')))
    del history[:-300]

def api(dispatch,portfolio,runs,state,body):
    if not dispatch:
        raise ValueError('Start the managed planner to use agent connections.')
    key=body['team']
    team=pi.model_team(portfolio,key)
    agent=dispatch.service['agents'].get(key,{})
    settings=agent.get('engineering',{})
    members=settings.get('members',{})
    owner=sprints.route(team,runs,state)
    run=next((r for r in runs if owner and r['id']==owner.get('run') and r['team']==key),{})
    events=list(monitor.session_jobs(team,runs,state,dispatch.service.get('since','')))
    jobs={monitor.event_id(e):e for e in events if e['kind'] in ('estimate','route','consolidate','brief','definitions','verify','readiness','availability','support','staffing','delivery','assignment_check','handoff','recap','sprint_chat','auto_plan','auto_review','local_work','po_route','route_notice','po_link')}
    action=body.get('action')
    probes=dispatch.probes
    probe=probes.get(key)
    if probe and probe.done():
        dispatch.health[key]=probe.result()
        probes.pop(key)
    available=dispatch.health.get(key,{})
    candidates=available.get('candidates',{}) if time.monotonic()<available.get('expires',0) else {}
    if action=='discover' or (not action and agent.get('po_terminal') and time.monotonic()>=available.get('directory_due',0)):
        if agent and key not in probes:
            probes[key]=dispatch.pool.submit(discover,key,dict(members),agent,run.get('people',[]))
    elif action=='connect':
        name=body.get('name')
        candidate=candidates.get(name)
        sprints.require(candidate and name not in members and body.get('token')==candidate['token']
                        and any(p['name']==name and p['role']!='Product Owner' for p in run.get('people',[])),
                        'Run discovery again before connecting.')
        settings=agent.setdefault('engineering',dict(policy=dict(hours_per_day=24,timezone='Europe/London')))
        members=settings.setdefault('members',{})
        members[name]=dict(candidate['target'],paused=True)
        pi.save_json(monitor.PRIVATE,'service.json',dispatch.service)
        candidates.pop(name)
        audit(dispatch,key,name,'Connected · paused',dict(kind='settings'))
    elif action in ('pause','enable','capacity'):
        name=body.get('name')
        sprints.require(name in members,'Select an enrolled member.')
        target=members[name]
        if action=='capacity':
            limit=body['hours']
            sprints.require(type(limit) is int and 1<=limit<=24,'Enter 1–24 hours.')
            target['daily_limit']=limit
        else:
            target['paused']=action=='pause'
        pi.save_json(monitor.PRIVATE,'service.json',dispatch.service)
        audit(dispatch,key,name,action,dict(kind='settings'))
    elif action=='retry':
        eid=body.get('job')
        sprints.require(eid in jobs and dispatch.records.get(eid,{}).get('failure') and
                         not dispatch.busy(eid),'Only failed requests can be retried.')
        previous=dispatch.records.pop(eid)
        if previous.get('correction'):
            dispatch.records[eid]=dict(correction=previous['correction'],attempts=0)
        audit(dispatch,key,jobs[eid].get('member','PO'),'Retry requested',jobs[eid])
    elif action:
        raise ValueError('Unknown connection action.')
    if action:
        pi.save_json(monitor.PRIVATE,'delivery.json',dispatch.records)
    health=dispatch.health.get(key,{})
    items=[]
    for p in run.get('people',[]):
        name=p['name']
        po=p['role']=='Product Owner'
        target=agent.get('po_terminal',{}) if po else members.get(name,{})
        item=health.get('found',{}).get(name,{})
        link='Not paired' if not target else item.get('link','Check required')
        if target.get('socket') and not Path(target['socket']).is_socket():
            link='Connector unavailable'
        items.append(dict(name=name,reference=item.get('reference'),verified=item.get('verified',False),candidate=candidates.get(name,{}).get('token'),role=p['role'],provider=item.get('provider',target.get('provider','claude' if target else '—')),
            link=link,activity=item.get('activity','Unknown') if link!='Connector unavailable' else 'Unknown',
            last=p.get('last_read'),enabled=name in members,paused=target.get('paused',False),
            limit=target.get('daily_limit',settings.get('policy',{}).get('hours_per_day',24))))
    queue=[]
    for eid,event in jobs.items():
        r=dispatch.records.get(eid,{})
        name=event.get('member',owner['name'] if owner else 'PO')
        busy=dispatch.busy(eid)
        status=('In flight' if busy else 'Paused' if members.get(name,{}).get('paused') else
                'Failed' if r.get('exhausted') else 'Retry scheduled' if r.get('failure') else
                'Policy hold' if r.get('authority') else 'Waiting for connector' if r.get('offline') else 'Queued')
        queue.append(dict(id=eid,ref=event['id'],name=name,kind=event['kind'],status=status,
                          next=pi.datetime.fromtimestamp(r['next'],pi.timezone.utc).isoformat()
                          if status=='Retry scheduled' and r.get('next') else None,retry=bool(r.get('failure') and not busy),
                          problem=r.get('problem') if not busy else None))
    conversations={}
    details={}
    for brief in state.get('briefs',[]):
        if brief['team']==key:
            replies=brief.get('estimation',{}).get('replies',{})
            conversations[brief['id']]=[dict(name=name,agreed=r['agreed'],at=r.get('at'),blockers=r.get('blockers'))
                                         for name,r in replies.items()]
            draft=brief.get('draft',{})
            details[brief['id']]=dict(draft=draft.get('note'),goal=draft.get('goal'),received=brief.get('received'),
                                     waiting=brief.get('waiting'),checked=brief.get('followed_up') or brief.get('received'),
                                     replies=conversations[brief['id']])
    return dict(conversation_details=details,conversations=conversations,people=items,queue=queue,checking=key in probes,checked=health.get('checked'),
                history=[r for r in reversed(dispatch.records.get('_history',[])) if r['team']==key][:25])
