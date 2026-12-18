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
    finish_links(dispatch)
    if action=='discover':check_links(dispatch,key,force=True)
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
    elif action=='test_session':
        name=body.get('name')
        ref=body.get('reference')
        known=available.get('found',{}).get(name,{})
        sprints.require(known.get('verified') and ref and known.get('reference')==ref,
                        'Session changed. Refresh Agent Connections.')
        sprints.require((key,name) not in dispatch.link_tests,'A check is already in progress.')
        check_links(dispatch,key,force=True,only=(name,ref))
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
        if action in ('pause','enable'):
            dispatch.links.pop((key,name),None)
            dispatch.link_due.pop((key,name),None)
        if action=='enable':check_links(dispatch,key)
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
    directory=dispatch.health.get(key,{})
    items=[]
    for p in run.get('people',[]):
        name=p['name']
        po=p['role']=='Product Owner'
        target=agent.get('po_terminal',{}) if po else members.get(name,{})
        item=directory.get('found',{}).get(name,{})
        link='Not paired' if not target else item.get('link','Check required')
        if target.get('socket') and not Path(target['socket']).is_socket():
            link='Connector unavailable'
        items.append(dict(name=name,exchange=health(dispatch,key,name),reference=item.get('reference'),verified=item.get('verified',False),candidate=candidates.get(name,{}).get('token'),role=p['role'],provider=item.get('provider',target.get('provider','claude' if target else '—')),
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
    return dict(conversation_details=details,conversations=conversations,people=items,queue=queue,checking=key in probes,checked=directory.get('checked'),
                history=[r for r in reversed(dispatch.records.get('_history',[])) if r['team']==key][:25])


def challenge(target,team,member,reference,instance):
    """A fresh nonce must come back through the selected open terminal."""
    challenge=secrets.token_hex(16)
    job=dict(operation='terminal',kind='channel_probe',team=team,member=member,
             board='connection',round_id='probe-'+challenge,bound_id=reference,
             payload=dict(challenge=challenge,read_only=True,release=False))
    mid=secrets.token_hex(24)
    try:
        result=transport.unwrap(transport.request(target,transport.envelope(job,mid)),job,mid)
        if (result.get('challenge')!=challenge or result.get('acknowledged') is not True
                or result.get('channel') not in ('mailbox','terminal')):raise ValueError('No verified reply')
        channel=result['channel']
        return dict(state='Verified exchange' if channel=='mailbox' else 'Terminal reply only',
                    verified=channel=='mailbox',terminal_proof=channel=='terminal',at=pi.now(),reference=reference,instance=instance)
    except (OSError,KeyError,AttributeError,TypeError,ValueError) as exc:
        state=str(exc) if str(exc) in ('Terminal busy','Mailbox read unavailable','Reply received but invalid',
             'Claude sign-in required','No confirmed live dispatch','Awaiting terminal reply','Relay process failed',
             *transport.RELAY_ERRORS.values()) else 'No verified reply'
        return dict(state=state,verified=False,at=pi.now(),reference=reference,instance=instance)


def verification_pool(dispatch,team):
    """Slow mailbox checks may occupy both workers for several minutes."""
    from concurrent.futures import ThreadPoolExecutor
    if not hasattr(dispatch,'team_checks'):return dispatch.link_pool
    if team not in dispatch.team_checks:
        dispatch.team_checks[team]=ThreadPoolExecutor(max_workers=2,thread_name_prefix='mailbox')
    return dispatch.team_checks[team]


def check_links(dispatch,key,force=False,priority=(),only=None):
    if not hasattr(dispatch,'link_tests'):return
    agent=dispatch.service['agents'].get(key,{})
    if agent.get('paused'):return
    targets=dict(agent.get('engineering',{}).get('members',{}))
    po=agent.get('po_terminal',{})
    # Check the coordinator before any slow engineering mailbox tests.
    if po:
        role=po.get('role','PO')
        targets.pop(role,None)
        targets={role:po,**targets}
    for name,t in targets.items():
        if only and only[0]!=name:continue
        if not t.get('socket') or t.get('paused') or t.get('provider','claude')!='claude':continue
        identifier=(key,name)
        previous=dispatch.links.get(identifier,{})
        urgent=name in priority and hasattr(dispatch,'request_checks')
        # One bounded recheck per new request. Never retarget or race a pending exchange.
        request=priority.get(name) if isinstance(priority,dict) else None
        renewed=dispatch.__dict__.setdefault('renewed_requests',{})
        age=time.time()-pi.datetime.fromisoformat(previous['at']).timestamp() if previous.get('at') else 0
        renew=bool(urgent and request and previous.get('exhausted') and previous.get('reference')
                   and previous.get('instance') and renewed.get(identifier)!=request
                   and age>=(900 if previous.get('terminal_proof') else 30))
        pending=dispatch.link_tests.get(identifier)
        if only:previous=dict(previous,expected_ref=only[1])
        if pending is not None:
            # Move only work that has not begun. Never send a second live challenge.
            if not urgent or getattr(pending,'prioritised',False) or not pending.cancel():continue
            dispatch.link_tests.pop(identifier)
        elif not force and not renew and time.monotonic()<dispatch.link_due.get(identifier,0):continue
        coordinator=t is po
        if coordinator and hasattr(dispatch,'coordinator_checks'):pool=dispatch.coordinator_checks
        elif urgent and not coordinator:pool=dispatch.request_checks
        else:pool=verification_pool(dispatch,key)
        delay=30 if coordinator and previous.get('state')=='Terminal busy' else 120
        dispatch.link_due[identifier]=time.monotonic()+delay
        if renew:renewed[identifier]=request
        future=pool.submit(check_target,t,key,name,previous,force or renew)
        if hasattr(future,'cancel'):future.target=t
        if urgent and hasattr(future,'cancel'):future.prioritised=True
        dispatch.link_tests[identifier]=future


def check_target(target,key,name,previous,force):
    try:
        info=transport.request(target,dict(operation='ping',team=key))
        if info.get('relay_version',0)<8 or not info.get('live_terminal'):
            return dict(state='Connector update required',verified=False)
        instance=info['instance']
        row=transport.request(target,dict(operation='identities',team=key))[name]
        reference=row.get('reference')
        if not row.get('verified') or not reference:
            return dict(state=row.get('status') or 'Pairing required',verified=False)
        if previous.get('expected_ref') and previous['expected_ref']!=reference:
            return dict(state='Session changed',verified=False)
        if row.get('signed_in') is False:
            return dict(state='Claude sign-in required',verified=False,instance=instance,
                        reference=reference,at=pi.now(),auth_hold=True)
        if previous.get('auth_hold') and row.get('signed_in') is not True and previous.get('instance')==instance:
            return previous
        same=previous.get('instance')==instance and previous.get('reference')==reference
        proof=info.get('exchanges',{}).get(name) or {}
        latest=info.get('terminal_status',{}).get(name)
        now=time.time()
        # The connector can outlive a planner restart. Never race an in-flight relay.
        if latest in ('Message submitted · awaiting terminal reply','Checking enrolled terminal','File present · waiting for pinned confirmation'):
            return dict(state='Exchange in progress',verified=False)
        if not force and info['relay_version']>=9:
            # A passive tick cannot spend a second permission or revive an old proof.
            seen=proof.get('at',0)
            if (not previous.get('auth_hold') and proof.get('reference')==reference and
                    latest=='Terminal replied' and (same or not previous or not previous.get('instance'))
                    and info['relay_version']>=10 and proof.get('attested') is True):
                if proof.get('channel') in ('mailbox','terminal') and 0<=now-seen<(900 if proof['channel']=='terminal' else 86400):
                    mailbox=proof['channel']=='mailbox'
                    return dict(state='Verified exchange' if mailbox else 'Terminal reply only',
                                verified=mailbox,terminal_proof=not mailbox,
                                at=pi.datetime.fromtimestamp(seen,pi.timezone.utc).isoformat(),
                                instance=instance,reference=reference)
            if same and previous.get('verified') and not previous.get('auth_hold') and latest=='Terminal replied' and previous.get('at') and 0<=now-pi.datetime.fromisoformat(previous['at']).timestamp()<86400:
                return previous
            if same and previous.get('auth_hold') and row.get('signed_in') is True:
                return dict(state='Signed in · check session',verified=False,instance=instance,reference=reference)
            state='Check session' if not latest or latest=='Terminal replied' else latest
            return dict(state=state,verified=False,instance=instance,reference=reference,passive=True)
        if not force and not previous.get("auth_hold"):
            # A verified terminal nonce is enough for read-only check-ins only.
            # Don't continually prompt an agent for the same missing file permission.
            if (same and previous.get('terminal_proof') and previous.get('at') and
                    latest=='Terminal replied' and proof.get('channel')=='terminal' and
                    proof.get('reference')==reference and 0<=now-pi.datetime.fromisoformat(previous['at']).timestamp()<900):
                return previous
            if (not (previous and not same) and proof.get('reference')==reference and latest=='Terminal replied'
                    and proof.get('channel')=='mailbox' and now-86400<proof.get('at',0)<=now):
                return dict(state='Verified exchange',verified=True,
                            at=pi.datetime.fromtimestamp(proof['at'],pi.timezone.utc).isoformat(),
                            reference=reference,instance=instance)
            if same and latest not in ('Mailbox read unavailable','Reply received but invalid','Awaiting terminal reply'):
                if previous.get('verified') and not (latest=='Terminal replied' and proof.get('channel')!='mailbox'):
                    if now-86400<pi.datetime.fromisoformat(previous['at']).timestamp()<=now:
                        return previous
            # Keep checking identity passively after the retry budget is spent.
            if same and previous.get('exhausted'):
                return previous
        return challenge(target,key,name,reference,instance)
    except (OSError,ValueError,TypeError,AttributeError,KeyError):
        return dict(state='Connector unavailable',verified=False)


RETRY_SECONDS=(30,90)
def finish_links(dispatch):
    for key,test in list(getattr(dispatch,'link_tests',{}).items()):
        if not test.done():continue
        dispatch.link_tests.pop(key)
        agent=dispatch.service['agents'].get(key[0],{})
        po=agent.get('po_terminal',{})
        target=po if po and key[1]==po.get('role','PO') else agent.get('engineering',{}).get('members',{}).get(key[1])
        if not target or target is not getattr(test,'target',target) or target.get('paused') or agent.get('paused'):
            dispatch.links.pop(key,None)
            dispatch.link_due.pop(key,None)
            continue
        try:result=test.result()
        except Exception:result=dict(state='Check failed',verified=False)
        previous=dispatch.links.get(key,{})
        delay=120
        if result.get('passive'):
            result=dict(result,attempts=0,exhausted=True)
            delay=45
        elif result.get('auth_hold'):
            result=dict(result,attempts=0,exhausted=False)
            delay=30
        elif result.get('state')=='Exchange in progress':
            delay=30
        elif result.get('terminal_proof') and result.get('at'):
            result=dict(result,attempts=0,exhausted=False)
            delay=900
        elif not result.get('verified'):
            same=all(previous.get(k)==result.get(k) for k in ('instance','reference'))
            attempts=min(len(RETRY_SECONDS)+1,1+(previous.get('attempts',0) if same else 0))
            result=dict(result,attempts=attempts,exhausted=attempts>len(RETRY_SECONDS))
            if not result['exhausted']:delay=RETRY_SECONDS[attempts-1]
        dispatch.links[key]=result
        if result.get('state')=='Terminal busy':delay=30
        dispatch.link_due[key]=time.monotonic()+delay
    pending={team for team,_ in getattr(dispatch,'link_tests',{})}
    for team,pool in list(getattr(dispatch,'team_checks',{}).items()):
        if team not in pending:
            dispatch.team_checks.pop(team).shutdown(wait=False)


def health(dispatch,key,name):
    item=getattr(dispatch,'links',{}).get((key,name),{})
    return dict(state=item.get('state','Testing' if (key,name) in getattr(dispatch,'link_tests',{}) else 'Untested'),
                verified=item.get('verified',False),at=item.get('at'),
                attention=bool(item.get('exhausted') or item.get('auth_hold')),
                read_only=bool(item.get('terminal_proof') and item.get('at') and
                               0<=time.time()-pi.datetime.fromisoformat(item['at']).timestamp()<900))
