"""Sprint-local founder instructions. Never confer operational permissions."""
import hashlib
import re
import alignment
import pi_planning as pi

def norm(text):
    return ' '.join(re.findall(r'\w+',text.casefold()))

def record(board,note,choices):
    """Only bind intact button lines. Edited instructions remain free text for PO review."""
    if not isinstance(choices,list):raise ValueError('Invalid decision list')
    for choice in choices:
        if not isinstance(choice,dict):continue
        title,proposal,line=(choice.get(k,'') for k in ('title','proposal','line'))
        if not all(isinstance(v,str) for v in (title,proposal,line)) or not title or line not in note.splitlines():continue
        expected=('Accept the PO recommendation for planning — '+title+' • PO proposes — '+proposal
                  if proposal else 'Approve for planning only — '+title)
        if re.sub(r'^\d+\. ','',line)!=expected:continue
        keep(board,title,proposal,choice.get('hold'))

def keep(board,title,proposal='',hold=None):
    key=hashlib.sha256((board['id']+'\n'+norm(title)+'\n'+norm(proposal)).encode()).hexdigest()[:16]
    row=dict(id=key,decision=title,instruction=proposal or title,at=pi.now())
    if hold and hold in board.get('holds',[]):row['hold']=hold
    board.setdefault('planning_answers',{}).setdefault(key,row)

def guide(payload,board):
    answers=board.get('planning_answers')
    if not answers:return
    payload['approved_planning']=[{k:v for k,v in row.items() if k in ('id','decision','instruction')} for row in answers.values()]
    payload['pi_mapping_exception']=bool(board.get('pi_exception') and board['pi_exception']['scope']==alignment.digest([board['id'],board['team'],board['start'],board['end'],board['plan'],board['stories']]))
    payload['task']+=("""
approved_planning is binding for this sprint. Apply these choices now in the revised goal,
acceptance, estimates review and readiness evidence. Supersede older conflicting assumptions.
Return decision_actions as a list of {id,impact} for EACH approved id. Give one short concrete
change or remaining dependency. Do not ask again about settled scope, team-owned evidence,
improved capacity that fits the plan, or future operational gates. Preserve these gates in risks.
For EVERY founder_decisions item supply new_evidence (specific new fact) and blocked_outcome
(which mandatory outcome cannot proceed under the current choices). For a changed decision
also include supersedes (approved id). If the approved choice remains possible, do not ask.
Extra margin is never a reason to restore deferred work. An unverified condition is a team
follow-up, not a new decision. If no new business decision is essential return [].
Respect an existing PI mapping exception without claiming PI completion. Never grant one.
For epics lacking portfolio metrics put ONLY the concrete proposed sprint test in success.
Do not repeat answered team questions or ask estimate-only sessions to perform live checks.
No execution authority. Keep decision_reply under 300 characters. Report applied outcomes and team-owned blockers. Exclude later execution gates from founder asks.
Do not claim external work happened or mark a check passed without evidence.""")

def review(board,q,answer):
    saved=board.get('planning_answers',{})
    if not saved:return
    actions=answer.get('decision_actions')
    for a in actions if isinstance(actions,list) else []:
        if not isinstance(a,dict) or not isinstance(a.get('id'),str):continue
        row=saved.get(a['id'])
        if row and isinstance(a.get('impact'),str) and a['impact'].strip():
            row.update(impact=a['impact'].strip()[:300],reviewed=pi.now())
    remaining=[]
    q['clarify']=[]
    for item in q['decisions']:
        old=saved.get(item.get('supersedes',''))
        if not old:
            old=next((row for row in saved.values() if norm(item['decision'])==norm(row['decision'])),None)
        if old and not item.get('new_evidence','').strip():
            q.setdefault('repeated',[]).append(item)
        elif not all(item.get(k,'').strip() for k in ('new_evidence','blocked_outcome')):
            q['clarify'].append(item)
        else:remaining.append(item)
    q['decisions']=remaining

def pending_holds(board):
    answered={v.get('hold') for v in board.get('planning_answers',{}).values()}
    return any('founder' in h.lower() and h not in answered for h in board.get('holds',[]))

def propose_terms(board,owner,reply):
    """Adopt exact, complete owner estimates in review. Still require PO confirmation."""
    from datetime import date
    import sprint_readiness as readiness
    if (board.get('phase')!='review' or board.get('approvals') or
        reply.get('agreed') is not True or not readiness.number(reply.get('available'))):return False
    rows=board['stories']
    expected={i for i,r in enumerate(rows) if r.get('owner')==owner and r.get('status')!='Deferred'}
    estimates=reply.get('estimates')
    if not expected or not isinstance(estimates,list) or len(expected)!=len(estimates):return False
    for e in estimates:
        if not isinstance(e,dict) or type(e.get('index'))!=int or e['index'] not in expected:return False
        if type(e.get('hours'))!=int or e['hours']<=0:return False
        try:
            if not date.fromisoformat(board['start'])<=date.fromisoformat(e.get('start'))<=date.fromisoformat(e.get('end'))<=date.fromisoformat(board['end']):return False
        except (TypeError,ValueError):return False
        expected.remove(e['index'])
    load=sum(e['hours'] for e in estimates)
    if load>reply['available']:return False
    member=board['plan']['members'][owner]
    for e in estimates:rows[e['index']].update({k:e[k] for k in ('hours','start','end')})
    previous=member.get('available')
    member.update(assigned=load,available=reply['available'])
    carry_capacity_only(board,owner,previous)
    board.setdefault('check_results',{})[owner]=dict(reply,changed=True,proposed=True,confirmed=False)
    gate='Estimate changed. Reconcile hours and dates before approval. Owner: '+owner
    if gate not in board.setdefault('holds',[]):board['holds'].append(gate)
    return True

def snapshot(board):
    return dict(plan=board['plan'],stories=board['stories'],approvals=board['approvals'],
                window=[board['team'],board['brief_id'],board['start'],board['end']],
                answers=board.get('planning_answers',{}))

def restore(board,brief):
    prior=brief.get('prior_plan',{})
    if prior.get('answers') and prior.get('window')==[board['team'],board['brief_id'],board['start'],board['end']]:
        # Revalidate the impact on a replacement draft. Never inherit waivers or approvals.
        board['planning_answers']={k:{f:v for f,v in row.items() if f not in ('impact','reviewed')}
                                   for k,row in prior['answers'].items()}

def outstanding(board):
    return [r['id'] for r in board.get('planning_answers',{}).values() if not r.get('impact')]

def carry_capacity_only(board,owner,previous):
    """Keep a current PI mapping exception only when nothing except availability changed."""
    exception=board.get('pi_exception')
    if not exception:return False
    from copy import deepcopy
    prior=deepcopy(board['plan'])
    prior['members'][owner]['available']=previous
    def scope(plan):
        return alignment.digest([board['id'],board['team'],board['start'],board['end'],plan,board['stories']])
    if exception['scope']!=scope(prior):return False
    exception.update(scope=scope(board['plan']))
    return True
