"""Founder-confirmed, local-only controls for the existing sprint dispatcher."""
import hashlib
import json
import re
from datetime import datetime
from zoneinfo import ZoneInfo
import pi_planning as pi
import sprints

FILE='delegated_authority.json'
LEVELS=('allow','conditional','ask','deny')
ORDER={v:i for i,v in enumerate(LEVELS)}
RULES={
 'check':('Team check-ins','Collect updates from assigned owners at kickoff and ceremonies.','Only the enrolled owner may report on their assigned stories. No execution rights.'),
 'route':('PO handoffs','Send short status questions to the named engineer.','The PO and recipient must be paired. Restricted requests remain filtered. No instructions to change systems.'),
 'inspect':('Local investigation','Let the assigned engineer examine local evidence for a due story.','Requires an approved sprint, an eligible story, confirmed prerequisites and a read-only PO assignment.'),
 'implement':('Local coding & tests','Prepare changes and run offline tests in the private work folder.','Requires the original owner, approved scope, an eligible date, PO clearance and recorded prerequisites. No edits to source repositories.'),
 'environment':('Environment changes','Keep live tests, pre-PRD runs and deployments with you.','No environment commands are available through this policy.'),
 'cost':('Additional spending','You decide whether to buy capacity or add infrastructure.','The planner cannot authorise expenditure.'),
 'scope':('Sprint scope changes','You decide whether to add, remove or redefine committed work.','New scope must go through the existing planning review.'),
 'safety':('Bypass safeguards','Never weaken checks or override an existing hold.','No delegated action can waive a higher-level restriction.'),
 'destructive':('Destructive operations','Prevent data deletion and destructive infrastructure changes.','These actions are outside the local worker protocol.')}
FIXED=dict(environment='ask',cost='ask',scope='ask',safety='deny',destructive='deny')
DEFAULT=dict(check='allow',route='allow',inspect='conditional',implement='conditional',**FIXED)
EVENTS=('delivery','po_route','local_work','peer_review')
def today():
    return datetime.now(ZoneInfo('Europe/London')).date().isoformat()

def load(data):
    path=data/FILE
    return json.loads(path.read_text()) if path.is_file() else dict(teams={},sprints={},history=[],requests={})

def digest(value):
    return hashlib.sha256(json.dumps(value,sort_keys=True).encode()).hexdigest()

def scope_id(team,board):
    return digest([team,board])

def policies(store,team,board):
    return store['teams'].get(team),store['sprints'].get(scope_id(team,board))

def combine(parent,child):
    return {k:max(parent[k],child[k],key=ORDER.get) for k in DEFAULT}

def effective(parent,own):
    baseline=parent['rules'] if parent else DEFAULT
    if not own:return baseline.copy()
    # Older, fully specified sprint policies remain conservative limits.
    return combine(baseline,{**DEFAULT,**own['rules']})

def manager_policies(store,b):
    parent,own=policies(store,b['team'],b['id'])
    if parent or own:return parent,own
    grant=store.get('coordination',{}).get(scope_id(b['team'],b['id']))
    ch=b.get('execution',{}).get('channel',{})
    if (grant and active(b) and grant.get('channel')==ch.get('id') and grant.get('po')==ch.get('reference')
            and grant.get('end')==b.get('end')):
        return None,grant
    return None,None


def description(store,team,b):
    parent,own=policies(store,team,b['id'])
    if not active(b):return 'Sprint inactive'
    if parent and parent.get('revoked'):return 'Team authority revoked'
    if parent and parent.get('paused'):return 'Team authority paused'
    if own and own.get('paused'):return 'Paused for this sprint'
    if own:return 'Sprint limits applied' if parent else 'Existing sprint policy'
    if not parent and manager_policies(store,b)[1]:return 'Read-only coordination for this sprint'
    return 'Inherited from team settings' if parent else 'Team policy not confirmed'

def validate(rules,parent=None):
    if not isinstance(rules,dict) or set(rules)!=set(DEFAULT):raise ValueError('Review all permissions first.')
    for k,v in rules.items():
        if v not in LEVELS or (k in FIXED and v!=FIXED[k]) or ORDER[v]<ORDER[DEFAULT[k]]:
            raise ValueError('This change exceeds the operating limits.')
    if parent and combine(parent,rules)!=rules:raise ValueError('The team policy is more restrictive.')
    return rules

def facts(b):
    x=b.get('execution',{})
    events=[]
    for r in x.get('rounds',{}).values():
        for owner,a in r.get('replies',{}).items():
            events.append(('check',owner,a['at'],False))
    for h in x.get('handoffs',{}).values():
        events.append(('route',h['recipient'],h['at'],bool(h.get('restricted') or h.get('hold'))))
    for c in x.get('autonomy',{}).get('cycles',{}).values():
        for r in c['results'].values():
            events.append(('local',r.get('owner',''),r.get('at',c['at']),False))
        for r in c.get('queue',[]):
            if r['id'] not in c['results']:
                events.append((r['mode'],r['owner'],c['at'],False))
    return sorted(events,key=lambda x:x[2],reverse=True)

def preview(events,rules):
    counts=dict(allow=0,conditional=0,ask=0,deny=0,unknown=0)
    rows=[]
    for k,owner,at,held in events:
        outcome='ask' if held else rules.get(k,'unknown')
        counts[outcome]+=1
        rows.append(dict(action=RULES[k][0] if k in RULES else 'Local work',owner=owner,at=at,outcome=outcome,held=held))
    return dict(counts=counts,rows=rows)

def suggest(b,events):
    x=b.get('execution',{})
    scoped=[s for s in b.get('stories',[]) if s['status']!='Deferred']
    members={s.get('owner') for s in scoped if s.get('owner')}
    blocked=sum(s['status']=='Blocked' for s in scoped)
    routed=sum(k=='route' for k,*_ in events)
    held=sum(held for _,_,_,held in events)
    rules=DEFAULT.copy()
    if not x.get('routing',{}).get('enabled'):rules['route']='ask'
    if not x.get('autonomy',{}).get('enabled') or not scoped:
        rules.update(inspect='ask',implement='ask')
    if not members:rules['check']='ask'
    evidence=dict(check=f"{len(members)} assigned owners across {len(scoped)} committed stories.",
        route=f"{routed} recorded handoffs. {held} flagged for review." if routed else 'No prior handoffs on this sprint.',
        inspect=f"{blocked} blocked out of {len(scoped)} stories. Blocked work stays excluded.",
        implement=f"{len(b.get('holds',[]))} recorded sprint conditions. Existing holds still apply.")
    return rules,evidence

def edit(text,rules,parent):
    aliases={'check-ins':'check','team check-ins':'check','handoffs':'route','po handoffs':'route',
        'local investigation':'inspect','investigation':'inspect','local coding':'implement',
        'coding':'implement','local coding and tests':'implement','coding and tests':'implement'}
    modes={'ask me before':'ask','ask me for':'ask','ask before':'ask','always ask me before':'ask','allow':'allow',
           'never allow':'deny','deny':'deny','block':'deny','require checks for':'conditional'}
    out=rules.copy()
    for sentence in re.split(r'[.\n;,]+',pi.text(text,800).lower().replace('check ins','check-ins').replace('checkins','check-ins')):
        phrase=' '.join(sentence.strip().split())
        phrase=phrase.removeprefix('please ').replace('always ask me for ','ask me for ')
        phrase=phrase.replace('before you code','before coding').replace('do not allow ','deny ').replace("don't allow ",'deny ')
        if not phrase:continue
        for prefix,mode in modes.items():
            if phrase.startswith(prefix+' ') and phrase[len(prefix)+1:] in aliases:
                key=aliases[phrase[len(prefix)+1:]]
                out[key]='conditional' if mode=='allow' and key in ('inspect','implement') else mode
                break
        else:raise ValueError('Nothing changed. Try “Ask me before local coding” or select a permission to customise it.')
    return validate(out,parent)

def revision(store,team,b):
    parent,own=policies(store,team,b.get('id'))
    grant=store.get('coordination',{}).get(scope_id(team,b.get('id')))
    return digest([today(),parent,own,*([grant] if grant else []),b.get('holds'),b.get('id'),b.get('start'),b.get('end'),b.get('phase'),b.get('approvals'),
                   [(s.get('id'),s.get('owner'),s.get('status')) for s in b.get('stories',[])]])

def active(b):
    return b.get('phase')=='started' and b.get('started') and b['start']<=today()<=b['end']

def api(data,portfolio,body):
    team=body['team']
    pi.model_team(portfolio,team)
    boards=[b for b in sprints.load(data)['boards'] if b['team']==team]
    boards.sort(key=lambda b:(bool(active(b)),b.get('start','')),reverse=True)
    action=body.get('action')
    scope=body.get('scope','sprint' if body.get('board') else 'team')
    if scope not in ('team','sprint'):raise ValueError('Choose a team or sprint.')
    is_team=scope=='team'
    b={} if is_team else next((v for v in boards if v['id']==body.get('board')),None)
    if b is None:raise ValueError('Select a sprint belonging to this team.')
    bid=b.get('id')
    store=load(data)
    parent,own=policies(store,team,bid)
    target=store['teams'] if is_team else store['sprints']
    key=team if is_team else scope_id(team,bid)
    current=target.get(key)
    floor=parent['rules'] if not is_team and parent else DEFAULT
    if is_team:
        events=sorted((e for v in boards for e in facts(v)),key=lambda e:e[2],reverse=True)
        sample=[v for v in boards if active(v)] or boards[:1]
        context=dict(stories=[s for v in sample for s in v.get('stories',[])],
                     holds=[h for v in sample for h in v.get('holds',[])],
                     execution={k:dict(enabled=any(v.get('execution',{}).get(k,{}).get('enabled') for v in sample))
                                for k in ('routing','autonomy')})
        proposal,reasons=suggest(context,events)
        rules=current['rules'].copy() if current else proposal.copy()
    else:
        events=facts(b)
        proposal,reasons=suggest(b,events)
        proposal=combine(floor,proposal)
        rules=effective(parent,own) if parent or own else proposal.copy()
    rev=revision(store,team,b)
    if action:
        if scope=='sprint' and body.get('board')!=bid:raise ValueError('Choose an exact sprint.')
        if body.get('revision')!=rev:raise ValueError('The sprint or policy changed. Reload before confirming.')
        if action in ('preview','edit','confirm'):
            rules=validate(body['rules'],floor)
            if action=='edit':rules=edit(body['text'],rules,floor)
        if action in ('preview','edit'):return dict(rules=rules,simulation=preview(events,rules))
        if action in ('enable_coordination','disable_coordination'):
            if is_team or not active(b) or parent or own:raise ValueError('Use the existing team policy.')
            grants=store.setdefault('coordination',{})
            if action=='disable_coordination':grants.pop(key,None)
            else:
                ch=b.get('execution',{}).get('channel',{})
                if not ch.get('id') or not ch.get('reference') or not ch.get('received'):
                    raise ValueError('Pair the sprint PO first.')
                grants[key]=dict(channel=ch['id'],po=ch['reference'],end=b['end'],at=pi.now(),paused=False,
                                 rules=dict(DEFAULT,inspect='deny',implement='deny'))
        elif action=='confirm':
            if body.get('scope')!=scope:raise ValueError('Select a delegation scope.')
            if scope=='sprint' and not active(b):raise ValueError('Only active sprints can delegate work.')
            if not is_team:
                if not parent or parent.get('revoked') or parent.get('paused'):
                    raise ValueError('Confirm or resume standing team authority first.')
                limits={k:v for k,v in rules.items() if v!=floor[k]}
                if not limits:raise ValueError('Choose a stricter limit or use the team policy.')
                target[key]=dict(rules=limits,at=pi.now(),id=sprints.uid(),paused=False)
            else:
                target[key]=dict(rules=rules,at=pi.now(),id=sprints.uid(),paused=False)
        elif action=='inherit' and not is_team and current and parent and not parent.get('paused') and active(b):
            target.pop(key)
        elif action in ('pause','resume') and current and not current.get('revoked'):
            current.update(paused=action=='pause',id=sprints.uid())
        elif action=='revoke' and current:
            target[key]=dict(rules={k:FIXED.get(k,'ask') for k in DEFAULT},paused=True,revoked=True,at=pi.now(),id=sprints.uid())
        elif action in ('once','decline','closed'):
            req=store['requests'].get(body['request'])
            if not req or req['team']!=team or req['board']!=bid or req['revision']!=rev or not active(b) or req['status']!='ask' or any(p and p['paused'] for p in (parent,own)):
                raise ValueError('Request is no longer current.')
            if action=='closed':
                if body.get('resolution') not in ('approved','external','obsolete'):raise ValueError('Choose a resolution.')
                req['resolution']=body['resolution']
            req.update(status=action,decided=pi.now())
        else:raise ValueError('Unsupported decision.')
        store['history'].append(dict(team=team,board=bid if scope=='sprint' else None,scope=scope,action=action,at=pi.now(),
                                     rules=target.get(key,{}).get('rules'),request=body.get('request')))
        pi.save_json(data,FILE,store)
        return api(data,portfolio,dict(team=team,board=bid,scope=scope))
    history=[h for h in store['history'] if h['team']==team and h['board']==bid]
    requests=[dict(r,id=rid) for rid,r in store['requests'].items() if r['team']==team and (is_team or r['board']==bid)]
    pending=[] if is_team else [r for r in requests if r['status']=='ask' and r['revision']==rev and active(b)]
    repeated=[k for k in DEFAULT if rules[k]=='ask' and k not in FIXED and
              len([r for r in requests if r['key']==k and r['status']=='once'])>=2 and floor[k]!='ask']
    return dict(coordination=bool(not is_team and not parent and not own and manager_policies(store,b)[1]),
                repeated=repeated,team=team,board=bid,scope=scope,board_name=b.get('name'),team_confirmed=bool(parent and not parent.get('revoked')),
        active=bool(active(b)),end=b.get('end'),revision=rev,policy=current,inherited=bool(scope=='sprint' and parent),
        team_paused=bool(parent and parent['paused']),rules=rules,floor=floor,proposal=proposal,
        catalogue=[dict(key=k,title=v[0],why=v[1],condition=v[2],fixed=k in FIXED,evidence=reasons.get(k)) for k,v in RULES.items()],
        simulation=preview(events,rules),history=history[::-1],pending=pending,requests=requests[::-1])

def gate(data,b,event,payload,reference):
    if event['kind'] not in EVENTS:return None
    store=load(data)
    team=b['team']
    parent,own=policies(store,team,b['id'])
    cycle=b.get('execution',{}).get('autonomy',{}).get('cycles',{}).get(event.get('version'),{}) if event['kind']=='local_work' else {}
    review=b['execution']['reviews'][cycle['request']] if cycle.get('request') else None
    if event['kind']=='peer_review' and (event.get('v3') or b['execution'].get('consults',{}).get(event.get('version'),{}).get('managed')):
        parent,own=manager_policies(store,b)
        if not (parent or own):return 'Read-only coordination permission required'
    if not (parent or own) and not review:return None
    if review and review['automatic'] and not parent and not cycle.get('po_mapping'):return 'Team authority unavailable'
    if any(p and p['paused'] for p in (parent,own)):return 'Delegated authority paused'
    if not active(b) or not all(b.get('approvals',{}).get(k) for k in sprints.APPROVALS) or not reference:
        return 'Check sprint approval and terminal pairing'
    rules=effective(parent,own)
    kind=event['kind']
    key={'delivery':'check','po_route':'route','peer_review':'route'}.get(kind,payload.get('mode'))
    if key not in ('check','route','inspect','implement'):return 'Outside delegated authority'
    member=event['member']
    if kind=='local_work':
        a=payload['assignment']
        if cycle.get('po_mapping') and (cycle['targets'].get(member)!=reference or not review.get('rationale')
                or review.get('story')!=event['story'] or event['story'] not in cycle['eligible']):
            return 'PO assignment verification required'
        rows=payload.get('stories',[])
        if len(rows)!=1 or rows[0].get('owner')!=member or rows[0].get('id')!=event.get('story') or a.get('id')!=event.get('story'):
            return 'Check the assigned story'
        if rows[0].get('status') not in ('To do','In progress') or not rows[0].get('start') or not rows[0].get('end') or not rows[0]['start']<=today()<=rows[0]['end']:
            return 'Story outside approved window'
        if not (a['owner']==member and a['ready'] is True and a['prerequisites'].strip() and
                payload['local_only'] is True and payload['release'] is False and payload['po_ready'] is True and payload['approved'] is True):
            return 'PO verification required'
    if key=='check' and (not payload.get('stories') or any(s.get('owner')!=member for s in payload['stories'])):
        return 'Check story ownership'
    if kind=='peer_review':
        lookup=b['execution'].get('consults',{}).get(event.get('version'),{})
        if lookup.get('information_for') and (lookup['recipient_ref']!=reference or not parent and not own
                or rules['check']!='allow' or rules['route']!='allow'):
            return 'Check lookup recipient and authority'
    if key=='route' and (payload.get('read_only') is not True or payload.get('release') is not False):
        return 'Read-only routing required'
    rev=revision(store,team,b)
    rid=digest([team,b['id'],event,reference,rev,today(),payload.get('assignment'),payload.get('message'),payload.get('instruction')])
    req=store['requests'].get(rid)
    if not req:
        level=rules[key]
        if cycle.get('po_mapping') and not parent and level!='deny':level='ask'
        if review and not review['automatic']:
            if review['story']!=event['story'] or review['policy']!=rev:
                level='deny'
            elif level!='deny' and key=='implement':
                level='once'
        if level=='conditional' and key in ('route','check'):
            if not any(s.get('owner')==member and s.get('status') not in sprints.COMPLETED + ('Deferred','Blocked') and
                       s.get('start') and s.get('end') and s['start']<=today()<=s['end'] for s in b['stories']):
                level='ask'
        note=payload.get('message') or payload.get('assignment',{}).get('instruction') or payload.get('instruction') or 'Collect team update'
        req=dict(story=None if kind=='peer_review' else event.get('story'),cycle=event.get('version'),team=team,board=b['id'],revision=rev,at=pi.now(),member=member,reference=reference,key=key,
                 status=level,action=RULES[key][0],note=str(note)[:2000],reason=RULES[key][2])
        store['requests'][rid]=req
        pi.save_json(data,FILE,store)
    if req['status'] in ('allow','conditional','once'):return None
    return {'ask':'Founder decision needed · Delegated Authority','deny':'Declined by policy','decline':'Declined by founder','closed':'Closed without dispatch'}.get(req['status'],'Authority unavailable')
