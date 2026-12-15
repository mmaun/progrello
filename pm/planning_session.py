"""Founder-controlled planning sessions, persisted with the brief across revisions."""
import team_capacity
from datetime import datetime
from zoneinfo import ZoneInfo
import pi_planning as pi
import decision_register as register
import sprint_readiness as readiness

ACTIONS={'clarify_check','verify_engineering','resolve_blockers','start_planning','pause_planning','resume_planning','end_planning'}
LABELS={'support':'Confirming support role','staffing':'Assessing sprint roles','availability':'Checking capacity','brief':'Building draft','route':'Assigning stories','estimate':'Estimating work',
        'consolidate':'Reconciling scope','definitions':'Reviewing readiness',
        'verify':'Checking dependencies','readiness':'Collecting team evidence'}

def running(brief):
    return brief.get('planning',{}).get('state')=='running'

def linked(state,key,ref):
    return next((b for b in state.get('briefs',[]) if b['team']==key and ref in (b['id'],b.get('board'))),None)

def transition(brief,status,message):
    session=brief['planning']
    session.update(state=status,message=message,updated=pi.now(),revision=session['revision']+1)

def change(handler,state,team,runs,body,brief):
    import sprints as sp
    key=team['id']
    action=body['action']
    last=brief.get('planning',{})
    sp.require(brief['team']==key and last.get('revision',0)==body.get('session_version',0),
               'Planning session changed. Refresh the sprint.')
    board=sp.find(state['boards'],brief['board']) if brief.get('board') else None
    if board:
        sp.require(board['team']==key and board['phase']=='review' and board['brief_id']==brief['id'],'This sprint is no longer in planning.')
    if action in ('pause_planning','end_planning'):
        sp.require(running(brief) or (action=='end_planning' and (last.get('state')=='paused' or last.get('watch'))),'Session already stopped.')
        last.pop('watch',None)
        transition(brief,'paused' if action=='pause_planning' else 'ended','No new requests. An active turn may finish.')
        return
    server=getattr(handler,'server',None)
    dispatch=getattr(server,'dispatcher',None)
    sp.require(dispatch and server.scheduler_enabled and dispatch.service.get('agents',{}).get(key),
               'Connect this team’s PO in Agent connections before planning.')
    sp.require((sp.route(team,runs,state) or {}).get('run'),'Connect a PO planning inbox for this team.')
    sp.require(not any(running(b) for b in state.get('briefs',[]) if b['team']==key),'Another planning session is already running for this team.')
    sp.require(not board or (not board.get('approvals') and board['end']>=datetime.now(ZoneInfo('Europe/London')).date().isoformat()),
               'Reopen approvals or select a current sprint before planning.')
    if not board and brief.get('backlog_scope'):
        import initiatives
        taken=initiatives.allocated(state,brief['id'])
        sp.require(not any(s['id'] in taken for s in brief['backlog_scope']),
                   'A selected story is reserved by another sprint.')
    if action=='clarify_check':
        import blockers
        sp.require(board and last.get('watch'),'No open review.')
        blockers.clarify(brief,board,dispatch.service['agents'][key],body.get('check'),body.get('context',''))
        register.reconcile_planning_holds(board)
        transition(brief,'running','Checking the outstanding action')
        server.next_tick=0
        return
    if action in ('resolve_blockers','verify_engineering'):
        sp.require(board and board.get('plan') and board['version']==body.get('version') and not brief.get('saved_update')
            and last.get('state')!='paused' and not board.get('definition_request')
            and board.get('pursuit',{}).get('stage')!='collecting','Refresh the plan or finish the current review first.')
        roster=team_capacity.roster(team,dispatch.service['agents'][key])
        preserve={k:last[k] for k in ('availability','staffing','support','po_hours','decisions','clarify') if k in last}
        brief['planning']=dict(preserve,id=sp.uid(),revision=last.get('revision',0),started=pi.now(),turns=0,rounds=0,
            team_roster=roster,seen=[],log=[],resolve=dict(stage='checking',version=board['version']))
        transition(brief,'running','Checking sources and team access')
        if action=='verify_engineering':
            sp.require(board.get('definitions') and board.get('readiness_review'),'Review the sprint first.')
            brief['planning']['resolve']['stage']='commission'
            brief['planning']['message']='Asking PO to assign verification'
        brief['managed']=True
        server.next_tick=0
        return
    if action=='start_planning' and last.get('state')=='blocked' and not board and not brief.get('saved_update'):
        waiting=[r for k,r in getattr(dispatch,'records',{}).items() if k.startswith(last['id']+':')]
        if waiting and all(r.get('problem')=='Terminal busy' and not r.get('task') for r in waiting):
            for r in waiting:
                r.update(offline=False,next=0)
            transition(brief,'running','Rechecking terminal availability')
            server.next_tick=0
            return
    if action=='resume_planning':
        sp.require(last.get('state')=='paused','No paused session.')
        transition(brief,'running','Resuming team review')
        if board and last.get('resolve',{}).get('stage')=='review' and not brief.get('saved_update'):
            policy=team_capacity.session_policy(dispatch.service['agents'][key].get('engineering',{}))
            current=board.get('pursuit',{})
            if (policy.get('target_hours_per_session')!=current.get('policy',{}).get('target_hours_per_session')
                    and current.get('stage')!='collecting' and not dispatch.active and not dispatch.parallel):
                board.pop('definition_request',None)
                board['definition_followup']={'session':'Session target changed. Reconcile fresh estimates for each owner independently.'}
                sp.history(board,'Progrello','Requested new estimates after a capacity policy change')
                last.update(resolve=dict(stage='checking',version=board['version']),message='Refreshing individual session budgets')
    else:
        sp.require(last.get('state')!='paused','Resume the paused session.')
        brief['planning']=dict(id=sp.uid(),revision=last.get('revision',0),started=pi.now(),turns=0,rounds=0,seen=[],log=[])
        transition(brief,'running','Preparing the PO review')
        if board:
            loop=board.get('pursuit',{})
            if loop.get('stage')!='collecting' and not board.get('definition_request'):
                board.update(definition_request=pi.now(),definition_followup={'session':'Reassess each outstanding issue. Work on independent actions now.'})
                sp.history(board,'Founder','Started sprint planning')
        elif brief.get('waiting') or (brief.get('estimation') or {}).get('reviewed') or (brief.get('draft') and not brief.get('auto_estimate')):
            brief.update(needs_followup=True,version=brief['version']+1)
    brief['planning']['team_roster']=team_capacity.roster(team,dispatch.service['agents'][key])
    brief['managed']=True
    if brief.pop('saved_update',False) and board:
        brief['prior_plan'] = register.snapshot(board)
        brief.pop('board')
        brief.update(version=brief['version']+1,needs_followup=True)
        state['boards'].remove(board)
    server.next_tick=0

def log(brief,event):
    q=brief['planning']
    q['turns']+=1
    who=event.get('member','PO')
    title=LABELS[event['kind']]+' · '+who
    q.update(message=title,updated=pi.now())
    q['log']=(q['log']+[dict(at=pi.now(),text=title)])[-20:]

def guide(payload,brief):
    if not running(brief):return
    session=brief['planning']
    if session.get('review_note'):
        payload['founder_decision_review']=dict(message=session['review_note'],previous=session['prior_decisions'])
        payload['task']+=(" Review the latest founder_decision_review.message. The prior questions are context only. "
            "Return decision_reply as a concise plain-language string under 800 characters. Address each response, "
            "state what can change and what still needs an answer. Keep unaddressed decisions open. "
            "Apply recorded approved_planning instructions. No operational permissions, PI exceptions, unrelated scope edits, "
            "sprint approval or execution. Propose any revision for review. Use story names, no IDs. ")
    payload['session_round']=brief['planning']['rounds']+1
    payload['task']+=("""
You coordinate a live sprint planning session. Resolve each open check independently now.
Do not stop other work for a founder decision. Use the actual owner evidence. For each unresolved
item try a safe alternative within existing scope and authority. Negotiate feasible assignments,
clarify acceptance, resolve objections and ask for missing estimates or votes. Return additional
top-level planning_actions as a list of {check,owner,question} for specific unanswered questions.
check must be a readiness criterion ID or alignment. owner must be an exact enrolled participant
name or PO. Give only actionable questions that have not been answered. When a prior answer is
incomplete, name the exact gap. Do not re-ask for unavailable access, grants, or published facts.
Return founder_decisions as a list of {decision,recommendation} ONLY for unresolved business trade-offs
requiring a new founder choice. Use short plain language without IDs. Report external waits
separately in readiness evidence. No approval, execution, scope change or invented evidence.""")
    payload['enrolled_participants']=brief['planning'].get('members',[])

def reviewed(brief,board,report,ctx,answer,config):
    """Queue the next PO-directed set of independent questions. Never reopen completed checks."""
    import sprints
    import readiness_loop as loop
    q=brief['planning']
    q['rounds']+=1
    checks=readiness.inspect(board,report,ctx)
    if q.get('resolve'):
        import blockers, time
        blockers.followups(q,board,checks['checks'],time.time())
    gaps={c['id'] for c in checks['checks'] if c['status'] in ('pending','fail')}
    if not report['ready'] or board.get('holds'):gaps.add('alignment')
    raw=answer.get('founder_decisions')
    q['decisions']=[dict(decision=x['decision'][:1000],recommendation=x['recommendation'][:800],
        **{k:x[k][:300] for k in ('supersedes','new_evidence','blocked_outcome') if isinstance(x.get(k),str)})
        for x in (raw if isinstance(raw,list) else []) if isinstance(x,dict)
        and all(isinstance(x.get(k),str) and x[k].strip() for k in ('decision','recommendation'))][:30]
    separate_advice(q)
    register.review(board,q,answer)
    # An independent evidence reply cannot silently settle a founder decision.
    for prior in q.pop('pending_founder',[]):
        if not any(register.norm(d['decision'])==register.norm(prior['decision']) for d in q['decisions']):
            q['decisions'].append(prior)
    missing=register.outstanding(board)
    if q['state']=='ended':return
    if not q.get('clarify') and not missing and report['ready'] and checks['passed'] and not board.get('holds') and not q['decisions']:
        transition(brief,'ready','Ready for founder approval')
        return
    if q['state'] not in ('running','paused'):return
    p=board.get('pursuit',{})
    if p.get('stage')=='collecting':return
    members=config.get('engineering',{}).get('members',{})
    enabled=[n for n in ctx['voters'] if n in members and not members[n].get('paused')]
    live={k:[] for k in enabled+['PO']}
    raw=answer.get('planning_actions')
    questions=raw if isinstance(raw,list) else []
    for row in questions:
        if not isinstance(row,dict):continue
        n,k,msg=(row.get(f) for f in ('owner','check','question'))
        if not all(isinstance(v,str) and v.strip() for v in (n,k,msg)) or n not in live or k not in gaps:continue
        if q.get('resolve'):
            import alignment
            fingerprint=alignment.digest([n,k,' '.join(msg.lower().split())])
            if fingerprint in q.setdefault('asked',[]):continue
            q['asked'].append(fingerprint)
        live[n].append((k,msg[:500]))
    # One direct clarification when the PO names an owner but omits the question.
    if q.get('resolve') and 'setup' in gaps and not q.get('asked_setup'):
        setup=board.get('readiness_review',{}).get('checks',{}).get('setup')
        follow=setup.get('follow_up') if isinstance(setup,dict) else None
        owner=follow.get('owner') if isinstance(follow,dict) else None
        if isinstance(owner,str) and owner in enabled:
            q['asked_setup']=True
            if not any(k=='setup' for k,_ in live[owner]):
                live[owner].append(('setup',blockers.SETUP_QUESTION))
    if q.get('resolve') and 'runway' in gaps and not q.get('asked_runway'):
        runway=board.get('readiness_review',{}).get('checks',{}).get('runway')
        follow=runway.get('follow_up') if isinstance(runway,dict) else None
        owner=follow.get('owner') if isinstance(follow,dict) else None
        if isinstance(owner,str) and owner in enabled:
            q['asked_runway']=True
            if not any(k=='runway' for k,_ in live[owner]):
                live[owner].append(('runway','Provide your formal written planning assessment for the current scope. Identify any required design, infrastructure or architecture work. Confirm which work is unnecessary now or explicitly give the responsible owner and feasible date for each required task and contingency. Distinguish planned rechecks from unresolved prerequisites. Keep unsupported items open.'))
    if q.get('clarify') and not q.get('challenged_decisions'):
        live['PO'].append(('decisions','Keep all feasible approved choices. Drop optional alternatives. Supply new_evidence and blocked_outcome only for essential new decisions: '+str(q['clarify'])[:1200]))
        q['challenged_decisions']=True
    if missing and not q.get('retried_actions'):
        live['PO'].append(('actions','Return decision_actions with id and impact for: '+', '.join(missing)))
        q['retried_actions']=True
    # Refresh owner terms only when the reply covers exactly the selected stories.
    if board.get('planning_answers') and not q.get('terms_checked'):
        updated=[]
        for name in loop.changes(board,p.get('replies',{})):
            if register.propose_terms(board,name,p['replies'][name]):updated.append(name)
        if updated:
            q['terms_checked']=True
            p.update(scope=loop.signature(board,ctx),changes=loop.changes(board,p['replies']))
            board.update(definition_request=pi.now(),definition_followup={'reconcile':updated})
            sprints.history(board,'Progrello','Sent updated owner estimates for PO confirmation')
            return
    # Ask newly upgraded connections once even if a previous estimate was already recorded.
    for name in loop.upgraded({n:dict(m,_team=board['team']) for n,m in members.items()},enabled,p.get('replies',{})):
        if name not in q.setdefault('upgraded',[]):
            live[name].append(('team','Supply formal readiness, Done agreement, confidence and point capacity.'))
            q['upgraded'].append(name)
    # Require a current owner response, even if the PO forgot to ask.
    first=q['rounds']==1
    if first and gaps.difference({'backlog','goals'}):
        for n in enabled:
            if not live[n] and not (board.get('planning_answers') and n in p.get('replies',{})):
                live[n].append(('team','Confirm open acceptance, net capacity and constraints. Give your own vote and Done agreement where supported.'))
    if not any(live.values()) and gaps and ((first and not board.get('planning_answers')) or not isinstance(raw,list)):
        live['PO'].append(('review','For each unresolved item, attempt a different feasible option. Give exact team questions or document why the team cannot resolve it.'))
    # Rephrasing an identical request cannot keep a session running forever.
    chosen={}
    for n,items in live.items():
        for k,msg in items:
            if n!='PO' and k in ('vote','done') and p.get('replies',{}).get(n,{}).get('legacy'):continue
            # An unrelated readiness change cannot give an estimate-only inbox new access.
            repeats=sum(1 for x in q['seen'] if x[:2]==[n,k])
            if n!='PO' and repeats>=2:continue
            signature=[n,k,sorted(gaps)]
            if q['seen'].count(signature)>=2 or repeats>=4:continue
            if k not in chosen.setdefault(n,{}):
                chosen[n][k]=msg
                q['seen'].append(signature)
    if not chosen:
        if p:p['due']=None
        return
    if q.get('decisions'):q['pending_founder']=list(q['decisions'])
    po=chosen.pop('PO',{})
    board['definition_followup']=dict(team_questions=chosen,po_actions=po)
    if chosen:
        old=p.get('replies',{})
        scope=loop.signature(board,ctx)
        if p.get('scope')!=scope:old={}
        board['pursuit']=dict(scope=scope,at=pi.now(),stage='collecting',owners=list(chosen),
            missing=[n for n in ctx['voters'] if n not in enabled and n!=ctx.get('po')],
            checks=sorted(gaps-{'alignment'}),round=p.get('round',0)+1,policy=team_capacity.session_policy(config['engineering']),
            replies={n:v for n,v in old.items() if n not in chosen},previous=old,questions=chosen,reconciled=True)
        sprints.history(board,'PO','Requested targeted readiness answers')
    else:
        board['definition_request']=pi.now()
        sprints.history(board,'Progrello','Asked PO to resolve outstanding questions')

def separate_advice(q):
    """Keep explicit non-blocking suggestions without granting any permission."""
    if not q.get('resolve'):return
    optional={'no mandatory outcome is blocked','no required outcome is blocked',
              'no sprint outcome is blocked','no outcome is blocked'}
    q['advice']=[x for x in q['decisions'] if not x.get('supersedes')
                 and x.get('blocked_outcome','').partition('.')[0].strip().lower() in optional]
    q['decisions']=[x for x in q['decisions'] if x not in q['advice']]

def settle(brief,board,events,records,event_id):
    if not running(brief):return False
    if events:
        if not all(any(records.get(event_id(e),{}).get(k) for k in ('exhausted','offline','paused')) for e in events):return False
        transition(brief,'blocked','Delivery failed. Review Agent connections before retrying.')
    elif board and (register.outstanding(board) or brief['planning'].get('clarify')):
        transition(brief,'blocked','Waiting for the PO to account for approved decisions')
    elif board and (brief['planning'].get('decisions') or register.pending_holds(board)):
        transition(brief,'decision','Founder input needed')
    else:
        transition(brief,'blocked','Waiting for evidence or team access')
    return True

def skip_unreachable(board,events,records,event_id,config):
    """Return missing member evidence to the PO so other checks can continue."""
    import readiness_loop
    p=board.get('pursuit',{})
    if p.get('stage')!='collecting':return False
    changed=False
    for event in events:
        if event['kind']!='readiness':continue
        name=event['member']
        rec=records.get(event_id(event),{})
        if not (rec.get('exhausted') or rec.get('offline') or config.get('engineering',{}).get('members',{}).get(name,{}).get('paused')):continue
        p['owners'].remove(name)
        if name not in p['missing']:p['missing'].append(name)
        changed=True
    if changed and all(n in p['replies'] for n in p['owners']):readiness_loop.submit(board)
    return changed


def record_reply(state,brief,answer):
    import sprints
    q=brief['planning']
    if not q.get('review_note'):return
    if q.get('answered'):
        if not answer.get('decision_actions') or not isinstance(answer.get('decision_reply'),str):return
        latest=answer['decision_reply'].strip()[:800]
        if latest and latest!=q.get('last_reply'):
            sprints.append_message(state,brief,dict(kind='decision_reply',text=latest,at=pi.now()))
            q['last_reply']=latest
        return
    reply=pi.text(answer.get('decision_reply'),1500)
    sprints.append_message(state,brief,dict(kind='decision_reply',text=reply,at=pi.now()))
    q.update(answered=pi.now(),last_reply=reply)
