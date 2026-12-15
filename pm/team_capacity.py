"""Consult named, enrolled Teams members before the PO allocates sprint work."""
from datetime import date
import alignment
import sprints
import pi_planning as pi

def roster(team,config):
    members=config.get('engineering',{}).get('members',{})
    rows=[]
    for p in team.get('named',[]):
        name=p['name']
        if not name:continue
        target=members.get(name)
        status=('Ambiguous' if sum(x['name']==name for x in team['named'])>1 else
                'Coordinator' if p.get('role')=='Product Owner' and config else
                'Not connected' if not target else 'Paused' if target.get('paused') else 'Enrolled')
        rows.append(dict(name=name,role=p.get('role') or 'Role unconfirmed',status=status))
    return rows

def snapshot(brief,board):
    plan=board or brief.get('draft') or {}
    window=dict(id=board.get('work_start',board['start']),end=board['end']) if board else plan.get('window')
    stories=[dict(index=i,title=r['title'],owner=r.get('owner'),hours=r.get('hours'))
             for i,r in enumerate(plan.get('stories',[])) if r.get('status')!='Deferred']
    return window,stories

def key(brief,board):
    window,stories=snapshot(brief,board)
    if window and 'calendar_start' in window:
        window={k:v for k,v in window.items() if k!='calendar_start'}
    return alignment.digest([brief['team'],brief['id'],window,[(x['index'],x['title']) for x in stories]])

def events(brief,board):
    q=brief.get('planning',{})
    window,stories=snapshot(brief,board)
    if not window or not stories or not q.get('team_roster'):return
    scope=key(brief,board)
    for row in q['team_roster']:
        if row['status']!='Enrolled' or row['name'] in q.get('availability',{}).get(scope,{}):continue
        yield dict(kind='availability',id=brief['id'],version=scope,member=row['name'],at=q['started'],session=q['id'])

def job(brief,board,name,policy,state):
    q=brief['planning']
    person=next(r for r in q['team_roster'] if r['name']==name and r['status']=='Enrolled')
    window,items=snapshot(brief,board)
    assigned=[i for i in items if i['owner']==name]
    other=[dict(title=s['title'],hours=s.get('hours')) for b in state['boards']
           if b['team']==brief['team'] and b is not board and b['start']<=window['end'] and b['end']>=window['id']
           for s in b['stories'] if s.get('owner')==name and s['status'] not in sprints.COMPLETED + ('Deferred',)]
    return dict(operation='estimate',team=brief['team'],member=name,role=person['role'],window=window,
                policy=dict(target_hours_per_session=policy.get('target_hours_per_session'),hours_per_day=min(policy.get('hours_per_day',24),policy.get('limits',{}).get(name,24))),
                capacity_window=window_budget(window['id'],window['end'],q['started'],min(24,policy.get('hours_per_day',24),policy.get('limits',{}).get(name,24))),
                recent_completed_estimate_hours=history(state,brief['team'],name,window['id']),
                requested_at=q['started'],commitments=other,stories=assigned or items,
                actual_assignment=bool(assigned),availability_only=True,
                goal=(board or brief['draft']).get('goal') or (board or {}).get('plan',{}).get('goal'),
                evidence_needed='PO capacity survey only. Start with the remaining 24/7 calendar ceiling including weekends. Treat target_hours_per_session as a separate daily target for YOU, including weekends; never split the team target. Report shortfalls. Estimate feasible active hours using known shared quota, concurrency limits, tool availability and recent delivered work. Never assume extra sessions add allowance. Give assumptions for unknown limits, never invent measured usage. Deduct non-overlapping commitments and reserves once. State net available whole hours after other work, leave and outages. Unknown is null. In basis give one short sentence about what you could do in your role. If actual_assignment is false these are only candidates. Do not claim ownership. Give estimates only for relevant work, or an empty list if none. No execution.')

def collect(brief,board,event,answer):
    if event['version']!=key(brief,board):raise ValueError('Sprint changed')
    window,items=snapshot(brief,board)
    days=(date.fromisoformat(window['end'])-date.fromisoformat(window['id'])).days+1
    n=answer.get('available')
    if n is not None and (type(n)!=int or not 0<=n<=24*days):raise ValueError('Invalid capacity')
    indexes={x['index'] for x in items}
    proposals=[x['index'] for x in (answer.get('estimates') or []) if isinstance(x,dict) and type(x.get('index'))==int and x['index'] in indexes]
    row=dict(available=n,basis=pi.text(answer.get('basis'),12000),at=pi.now(),suggested=proposals,
             blockers=str(answer.get('blockers') or '')[:1600])
    brief['planning'].setdefault('availability',{}).setdefault(event['version'],{}).setdefault(event['member'],row)

def view(brief,board,rows):
    q=brief.get('planning',{})
    evidence=q.get('availability',{}).get(key(brief,board),{})
    result=[]
    for person in rows:
        name=person['name']
        estimate=evidence.get(name,{})
        terms=(board or {}).get('plan') or {}
        load=terms.get('members',{}).get(name,{})
        work=[{k:s.get(k) for k in ('title','hours','start','end','status')} for s in (board or {}).get('stories',[])
            if s.get('owner')==name and s.get('status')!='Deferred']
        result.append(dict(person,reply=estimate,work=work,assigned=load.get('assigned'),net=load.get('available')))
    return result

def guide(payload,brief,board):
    rows=brief['planning'].get('team_roster')
    ctx=payload.get('readiness',{}).get('context',{})
    if 'voters' in ctx:
        voters=set(ctx['voters'])
        if payload.get('session_policy',{}).get('target_hours_per_session'):
            payload['task']+=(' Use the same per-session target for your own coordination budget, separately from engineers. Do not pool hours between sessions. ')
        payload['enrolled_participants']=[name for name in payload.get('enrolled_participants',[]) if name in voters]
        payload['task']+=(' For this review use exactly readiness.context.voters for the confidence vote and Done agreement. '
            'Only readiness.context.plan.members contribute committed capacity. The Teams roster and staffing survey include potential helpers. '
            'Do not require votes, Done responses or capacity from nonparticipants. Check unresolved concerns separately. '
            'Use the latest formal owner confirmation over an earlier availability survey for the same scope. ')
    if not rows:return
    payload['role_review']=brief['planning'].get('staffing',{}).get(key(brief,board))
    payload['support_assignments']=coverage(brief,board)
    payload['task']+=(' For every story specify a single responsible lead. Match open roles to existing unassigned sessions first, '
        'including cross-role volunteers. Only agreed support replies are proposed assignments. Keep their estimates separate from '
        'lead hours. Include those handoffs in the review. A decline or unanswered request is never coverage. ')
    payload['teams_roster']=view(brief,board,rows)
    payload['task']+=(' Review staffing recommendations with the founder. Do not assume approval to add sessions. Teams is the source for roles and availability. Report your own net PO coordination hours in po_capacity_hours or null if unknown. '
        'Match the work to enrolled team members by role and net capacity. Survey replies are proposals only. Do not count unassigned hours or missing replies. '
        'Do not change agreed work without re-estimation. Raise any overload. Use current assignments for the review.')

def staffing_job(brief,board):
    window,items=snapshot(brief,board)
    q=brief['planning']
    return dict(founder_question=q.get('staffing_request',{}).get('note'),task="""Answer founder_question, if present, in summary (a concise string under 450 characters). Always compare the proposed scenario with remaining on current staffing. As team PO, determine the skills needed to deliver the sprint before assuming the current roster is sufficient.
Cover every candidate story. Consider engineering, QA, operations and any specialist work. Distinguish an actual shortage from a dependency, missing access or unknown capacity. Do not assume another Claude session adds throughput or allowance. Prefer feasible redistribution. For missing support roles give exact suitable unassigned roster names even when their normal role differs. Split roles by story where necessary. Leave uncertain matches unknown for direct confirmation. Compare survey replies with previously planned hours. If figures conflict, use a conservative supported basis and request reconciliation. Do not change assignments or grant access.
Return JSON with po_capacity_hours (your own net coordination hours or null), and roles, a nonempty list of
{role, indexes, members, status, extra, reason, alternative}. indexes are exact story indexes. members are exact suitable roster names. status must be covered, gap or unknown. extra is the nonnegative integer number of additional sessions you recommend for founder consideration. Only suggest additions for real gaps. Give one short reason including expected work and one short alternative without additional sessions. No execution or enrolment.""",
                window=window,scope=items,teams_roster=view(brief,board,q['team_roster']),
                decisions=list((board or {}).get('planning_answers',{}).values()),
                updates=brief.get('founder_updates',[])[-2:])

def save_staffing(brief,board,event,answer):
    q=brief['planning']
    if event['version']!=key(brief,board):raise ValueError('Stale staffing assessment')
    window,items=snapshot(brief,board)
    indexes={i['index']:i['title'] for i in items}
    names={r['name'] for r in q['team_roster']}
    covered=set()
    roles=[]
    for r in pi.rows(answer['roles'],100):
        status=r['status']
        extra=r['extra']
        if status not in ('covered','gap','unknown') or type(extra)!=int or extra<0 or (extra and status!='gap'):
            raise ValueError('Suggest additions only for identified staffing gaps')
        ids=pi.rows(r['indexes'],60)
        members=pi.rows(r['members'],len(names))
        if not all(type(i)==int and i in indexes for i in ids) or not set(members)<=names:
            raise ValueError('Use exact roster names and story indexes')
        covered.update(ids)
        roles.append(dict(role=pi.text(r['role'],100),status=status,extra=extra,members=members,
            indexes=ids,work=[indexes[i] for i in ids],reason=pi.text(r['reason'],650),alternative=pi.text(r['alternative'],650)))
    if covered!=set(indexes):raise ValueError('Cover every selected story with at least one role')
    summary=answer.get('summary')
    if q.get('staffing_request') and event.get('request') and not isinstance(summary,str):raise ValueError('Include a scenario summary')
    q.setdefault('staffing',{})[event['version']]=dict(roles=roles,at=pi.now(),summary=summary[:500] if isinstance(summary,str) else '')

def needs_staffing(brief,board):
    q=brief['planning']
    window,items=snapshot(brief,board)
    if q.get('staffing_request'):return bool(window and items)
    return (window and items and any(r['role']!='Product Owner' for r in q.get('team_roster',[]))
        and key(brief,board) not in q.get('staffing',{}))


def coverage(brief,board):
    """Match one available session to each open support role without moving story leads."""
    if not board:return []
    q=brief.get('planning',{})
    scope=key(brief,board)
    review=q.get('staffing',{}).get(scope,{})
    offers=q.get('availability',{}).get(scope,{})
    roster=[p['name'] for p in q.get('team_roster',[]) if p['status']=='Enrolled']
    active={i:s for i,s in enumerate(board['stories']) if s.get('status')!='Deferred'}
    busy={s.get('owner') for s in active.values()}|set(board['plan'].get('members',{}))
    result=[]
    for idx,r in enumerate(review.get('roles',[])):
        ids=r.get('indexes')
        if ids is None: # Older reviews stored titles only. Never guess an ambiguous ID.
            ids=[i for i,s in active.items() if s['title'] in r['work']]
        if not ids or len(ids)!=len(r['work']) or any(i not in active for i in ids):continue
        if 'indexes' not in r and len({active[i]['title'] for i in ids})!=len(ids):continue
        token=alignment.digest([scope,review['at'],idx,r['role'],[(i,active[i].get('id'),active[i].get('owner'),
            active[i].get('acceptance'),active[i].get('hours'),active[i].get('start'),active[i].get('end')) for i in ids]])
        item=dict(role=r['role'],indexes=ids,version=token,attempts=[])
        result.append(item)
        if r['status']=='covered' or any(n in busy or any(p['name']==n and p['status']=='Coordinator'
                for p in q['team_roster']) for n in r['members']):continue
        # Explicit PO matches first, then volunteers for the same stories, even in another role.
        eligible=[n for n in roster if n not in busy and offers.get(n,{}).get('available')!=0
                  and not offers.get(n,{}).get('unavailable') and n in offers and
                  (n in r['members'] or set(ids)<=set(offers[n].get('suggested',[])))]
        answers=q.get('support',{}).get(token,{})
        for n in sorted(eligible,key=lambda n:(not answers.get(n,{}).get('agreed'),n not in r['members'],n)):
            answer=answers.get(n)
            if answer is not None and not answer.get('agreed'):
                item['attempts'].append(dict(name=n,**answer))
                continue
            item.update(member=n,reply=answer)
            busy.add(n)
            break
    return result


def support_events(brief,board):
    q=brief['planning']
    if not board or board['phase']!='review' or board.get('approvals'):return
    for match in coverage(brief,board):
        if match.get('member') and not match.get('reply'):
            yield dict(kind='support',member=match['member'],id=brief['id'],version=match['version'],
                       at=q['started'],session=q['id'],indexes=match['indexes'],role=match['role'])


def support_job(brief,board,event,policy,state):
    request=job(brief,board,event['member'],policy,state)
    stories=[dict(index=i,**{k:board['stories'][i].get(k) for k in ('title','acceptance','owner','start','end')})
             for i in event['indexes']]
    request.update(role=event['role'],stories=stories,availability_only=False,actual_assignment=False,
        evidence_needed='Proposed sprint support role only. Confirm you can perform this role, including any role change. '
        'Estimate only your independent support work, not the lead’s hours. Give net capacity, inclusive dates and '
        'one estimate per listed index. If skills, access or hours are uncertain decline with agreed=false and give the reason. '
        'Do not take over the story, execute work or change permissions.')
    return request


def support_reply(brief,board,event,policy,answer):
    import engineering
    if event not in list(support_events(brief,board)):raise ValueError('Stale support offer')
    name=event['member']
    # Reuse the same net capacity, date, unique index and daily checks as lead estimates.
    draft=dict(window=snapshot(brief,board)[0])
    est=dict(owners=[name if i in event['indexes'] else None for i in range(len(board['stories']))],
             policy=dict({'hours_per_day':24},**policy),replies={})
    engineering.record(dict(draft=draft,estimation=est),name,answer)
    brief['planning'].setdefault('support',{}).setdefault(event['version'],{})[name]=est['replies'][name]


def session_policy(engineering):
    return dict(engineering.get('policy',{}),limits={
        n:r['daily_limit'] for n,r in engineering.get('members',{}).items() if 'daily_limit' in r})


def window_budget(start,end,at,daily=24):
    """Actual calendar hours, including weekends and London clock changes."""
    from datetime import datetime, time, timedelta
    from zoneinfo import ZoneInfo
    tz=ZoneInfo('Europe/London')
    day=date.fromisoformat(start)
    last=date.fromisoformat(end)
    current=datetime.fromisoformat(at).timestamp()
    hours=ceiling=0
    while day<=last:
        first=datetime.combine(day,time.min,tz).timestamp()
        day+=timedelta(days=1)
        stop=datetime.combine(day,time.min,tz).timestamp()
        remaining=max(0,stop-max(first,current))/3600
        hours+=remaining
        ceiling+=min(remaining,daily)
    return dict(calendar=round(hours,1),ceiling=round(ceiling,1),daily=daily)


def history(state,team,name,before):
    """Historical throughput in estimated work hours, never elapsed runtime."""
    rows=[]
    for b in sorted(state.get('boards',[]),key=lambda x:x.get('end',''),reverse=True):
        if b['team']!=team or not b.get('started') or b['end']>=before:continue
        stories=[s for s in b['stories'] if s.get('owner')==name and s.get('status')!='Deferred']
        if not stories or not all(isinstance(s.get('hours'),(float,int)) for s in stories):continue
        rows.append(dict(end=b['end'],days=(date.fromisoformat(b['end'])-date.fromisoformat(b['start'])).days+1,
                         delivered=sum(s['hours'] for s in stories if s['status'] in sprints.COMPLETED)))
        if len(rows)==3:break
    return rows


def forecast(board,state):
    import sprint_readiness as sr
    checks={c['id']:c['status'] for c in board.get('readiness',{}).get('checks',[])}
    if checks.get('capacity')!='pass':return []
    loop=board.get('pursuit',{})
    policy=loop.get('policy',{})
    review=board['readiness_review']['checks']
    hours=review['capacity']['hours']
    rows=[]
    for name,m in board['plan']['members'].items():
        reply=loop.get('replies',{}).get(name,{})
        if not reply.get('at') or reply.get('legacy'):return []
        daily=min(24,policy.get('hours_per_day',24),policy.get('limits',{}).get(name,24))
        budget=window_budget(board['start'],board['end'],reply['at'],min(daily,policy.get('target_hours_per_session',24)))
        extra=sr.owner_hours(reply,'Extra sprint support')
        if extra is None or sr.owner_hours(reply,'Net')!=m['available']:return []
        rows.append(dict(name=name,at=reply['at'],**budget,gross=hours[name]['gross'],net=m['available'],
                         deductions=hours[name]['gross']-m['available'],lead=m['assigned'],support=extra,
                         used=m['assigned']+extra,margin=m['available']-m['assigned']-extra,
                         history=history(state,board['team'],name,board['start'])))
    return rows
