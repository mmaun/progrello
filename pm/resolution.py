"""Planning-only corrective feedback and live issue register."""
import engineering
import re
import pi_planning as pi
import sprints
import alignment
import sprint_readiness as readiness

def reduction(brief):
    est=brief['estimation']
    eligible=[]
    protected=[]
    for i,name in enumerate(est['owners']):
        if str(i) in est.get('deferred',{}):
            continue
        row=dict(index=i,owner=name,title=brief['draft']['stories'][i]['title'])
        (protected if est['replies'][name]['agreed'] else eligible).append(row)
    return dict(task=(
        'As PO resolve the declined estimates only. The validator protects every confirmed assignment, '
        'even when there are dependencies or approval gates. Keep those risks for the plan. '
        'Return {"action":"sprint_reduce","defer":[{"index":integer,"reason":"brief reason"}]}. '
        'Use only eligible indices, at least one per declining owner. Never renumber. '
        'If only one eligible item and confirmed work remains, propose deferring just that item. '
        'Remaining assignments for declining owners will be re-estimated. '
        'If no viable scope remains return {"action":"sprint_wait","note":"specific decision and owner"}. '
        'Do not start work or approve anything.'),
        eligible=eligible,protected=protected,window=brief['draft']['window'],
        declines={n:r['blockers'] for n,r in est['replies'].items() if not r['agreed']},
        updates=brief.get('founder_updates',[]))

# Only known validation messages are returned to agents. Never echo a raw exception.
FIXES={
 'Keep confirmed assignments':'Remove protected stories from defer. Use only the listed eligible indices.',
 'Unknown story':'Use the original eligible integer indices once each.',
 'Resolve each rejected assignment':'Defer at least one eligible story per declining owner.',
 'No viable scope':'Keep at least one viable story or return sprint_wait with the missing decision.',
 'Invalid PO assignment':'Return exactly one roster name per original story, including deferred stories.',
 'Invalid deferred story':'Use unique zero-based indices from the supplied story list.',
 'Incomplete PO delivery plan':'Return one approach per original index, including Deferred in every deferred slot.',
 'Approach misaligned':'Match approaches to the original indices. Do not defer any agreed work.',
 'Missing agreement':'Use only confirmed estimates. If agreement is missing, return sprint_wait.',
 'Incomplete definition coverage':'Use exactly the IDs in the snapshot for each group, including all selected story IDs.',
 'Malformed PO definition':'Use strings for definition text and a boolean for consistent.',
 'PO goal missing':'Provide a concrete measurable sprint goal.',
 'Conditional plan must retain gates':'List all unresolved kickoff conditions with accountable owners in holds.',
 'Work differs from agreement':'Keep original scope, owners, dates and hours. Return approaches only for delivery detail.',
 'Expected plan or blocker':'Use the requested plan action or return sprint_wait with reason and owner.',
 'Incomplete or overloaded estimate':'Include all assigned indices within net capacity, or decline with the shortfall.',
 'Estimate outside sprint':'Keep every date inside the sprint window or decline with a reason.',
 'Unexpected estimate index':'Return only the assigned integer indices, each exactly once.',
 'Invalid net capacity':'Recalculate net hours after all deductions within the supplied daily limit.',
 'Daily capacity exceeded':'Respect each daily limit or decline with the shortfall.',
 'No JSON action in PO response':'Return a single valid JSON object matching the protocol.',
}

def advice(error):
    if isinstance(error,KeyError):
        field=error.args[0]
        if field in ('action','owners','index','defer','goal','note','stories','features','epics','estimates','approaches','reviewed','confidence','dependencies','done','risks','success','team_agreed'):
            return 'Include the required field '+field+' in the requested JSON format.'
    return FIXES.get(str(error))

def guide(payload,record):
    correction=record.get('correction')
    if not correction:return
    payload['validation_feedback']=correction
    if 'task' in payload:
        payload['task']+=' Correct the rejected response. '+correction
        if record.get('attempts',0)>=2:
            payload['task']+=' Check every returned key against the supplied schema. Return minimal JSON. Omit commentary.'

def register(brief,board=None):
    items=[]
    def add(key,owner,issue,step,stage='open'):
        items.append(dict(id=key,owner=owner,issue=issue,step=step,status=stage))
    if brief.get('needs_followup'):
        add('revision','PO','Founder update received','Reconcile with existing commitments','working')
        return items
    est=brief.get('estimation',{})
    if not board:
        if brief.get('waiting'):
            add('wait','PO',brief['waiting'],'Resolve the missing input or request a decision')
        if est:
            for n in engineering.active(est):
                r=est['replies'].get(n)
                if not r:
                    add('estimate:'+n,n,'Estimate pending','Confirm net hours and dates','working')
                elif not r['agreed']:
                    add('decline:'+n,'PO',r['blockers'],'Resolve declined scope with '+n)
            if not items:
                add('plan','PO','Confirmed estimates received','Prepare the sprint plan','working')
        elif not items:
            add('route','PO','Awaiting team assignments','Confirm owners and estimates','working')
        return items
    for name in board.get('check_owners',[]):
        if name not in board.get('check_results',{}):
            add('verify:'+name,name,'Rechecking estimate and dependencies','Confirm remaining capacity and constraints','working')
    for i,note in enumerate(board.get('holds',[])):
        owner=re.search(r'\bowners?\s*:\s*([^.]+)',note,re.I)
        add('hold:'+str(i),owner[1] if owner else 'PO',note,'Confirm clearance against the original condition')
    for row in board['alignment']['rows']:
        if row['gaps']:
            story=next(s for s in board['stories'] if s['id']==row['id'])
            add('scope:'+row['id'],'PO',story['title'],', '.join(row['gaps']))
    for c in board['readiness']['checks']:
        if c['status'] not in ('pass','exception'):
            add(c['id'],c.get('owner','PO'),c['label'],c.get('step',c['reason']))
    return items

def review_inputs(board,brief):
    return dict(resolutions=board.get('resolved_holds',[]),founder_updates=brief.get('founder_updates',[]),
                estimates=brief.get('estimation',{}).get('replies',{}),
                prior_checks=board.get('readiness_review',{}).get('checks',{}))

def followup(board,report,ctx):
    checks=readiness.inspect(board,report,ctx)
    gaps=[dict(id=r['id'],issues=r['gaps']) for r in report['rows'] if r['gaps']]
    missing=[dict(id=c['id'],reason=c['reason']) for c in checks['checks'] if c['status']!='pass']
    return dict(story_gaps=gaps,missing_evidence=missing) if gaps or missing else None

def fingerprint(portfolio,board,ctx):
    return alignment.digest([alignment.snapshot(portfolio,board),ctx])


def prepare_review(portfolio,board,brief,ctx,config,today):
    """One estimate check per affected participant per proposal. Revisit changed evidence only."""
    if (board.get('phase')!='review' or board.get('definition_request') or not board.get('definitions')
            or board.get('end','')<today or not brief.get('auto_estimate')):
        return False
    if any(n not in board.get('check_results',{}) for n in board.get('check_owners',[])):return False
    if additional_capacity(board,brief,config):return True
    if rounding_review(board):return True
    if owner_clearances(board):
        board.update(definition_request=pi.now(),approvals={},definition_followup={'cleared':'Check remaining issues only.'})
        return True
    if reconcile(board,brief):return True
    key=fingerprint(portfolio,board,ctx)
    old=board.get('review_inputs')
    if old and old!=key:
        board.update(review_inputs=key,definition_request=pi.now(),approvals={})
        sprints.history(board,'Progrello','Evidence changed. Rechecking the proposed sprint.')
        return True
    if board.get('checks_requested') or board.get('approvals') or not board.get('holds'):
        return False
    members=config.get('engineering',{}).get('members',{})
    names=[n for n in board['plan']['members'] if n in members and not members[n].get('paused')
           and n in brief.get('estimation',{}).get('replies',{}) and
           any(n.casefold() in h.casefold() for h in board['holds'])]
    if not names:return False
    board.update(checks_requested=pi.now(),check_owners=names,check_results={},review_inputs=key)
    sprints.history(board,'Progrello','Asked estimate owners to verify dependencies and remaining capacity.')
    return True


def verification(brief,board,name,state):
    job=engineering.job(brief,name,dict(boards=[b for b in state['boards'] if b['id']!=board['id']]))
    job.update(prior_estimate=board.get('earlier_estimates',{}).get(name) or brief['estimation']['replies'][name],
               dependencies_to_verify=[h for h in board['holds'] if name.casefold() in h.casefold()],
               evidence_needed='Net capacity after deductions, feasibility of agreed dates, current dependency evidence and remaining concerns. Planning only.')
    if board.get('capacity_question'):
        job['capacity_question']=board['capacity_question']
        job['evidence_needed']='Capacity correction. In basis itemise GROSS scheduled hours, leave, holidays, support and other deductions, then NET. Each deduction must appear once. Do not subtract already excluded commitments from net. Explain changed assumptions. Never invent a breakdown. Reconfirm the assigned estimates or decline if they cannot fit.'
        job['current_planning_evidence']=board.get('resolved_holds',[])
    return job


def collect(board,brief,name,answer):
    from copy import deepcopy
    if name not in board['check_owners'] or name in board['check_results']:
        raise ValueError('Unexpected estimate')
    trial=deepcopy(brief)
    previous=trial['estimation']['replies'].pop(name)
    engineering.record(trial,name,answer)
    result=trial['estimation']['replies'][name]
    def terms(reply):
        return (reply.get('available'),sorted((r['index'],r['hours'],r['start'],r['end']) for r in reply.get('estimates',[])))
    result['changed']=not result['agreed'] or terms(result)!=terms(previous)
    board['check_results'][name]=result
    hold='Estimate changed. Reconcile hours and dates before approval. Owner: '+name
    if result['changed'] or hold in board.get('holds',[]):
        result['changed']=True
        board['approvals']={}
        if hold not in board.setdefault('holds',[]):board['holds'].append(hold)
    owner_clearances(board)
    if all(n in board['check_results'] for n in board['check_owners']) and not reconcile(board,brief):
        board['definition_request']=pi.now()
        board['definition_followup']={'team_check':'Use the refreshed estimates. Explicitly flag differences. Do not rewrite confirmed assignments.'}
    sprints.history(board,name,'Updated estimate requires reconciliation' if result['changed'] else 'Reconfirmed sprint estimate')


def resolve_holds(board,answer):
    """Close only team conditions with verbatim evidence from a matching owner."""
    holds=list(board.get('holds',[]))
    closed=set()
    records=answer.get('resolved_holds')
    for row in records if isinstance(records,list) else []:
        if not isinstance(row,dict):continue
        i=row.get('index')
        if type(i)!=int or i in closed or not 0<=i<len(holds):continue
        owner=row.get('owner')
        if not isinstance(owner,str) or not holds[i].strip().rstrip('.').endswith('Owner: '+owner):continue
        result=board.get('check_results',{}).get(owner)
        if not result or result['changed'] or not result['agreed']:continue
        if re.search(r'founder|approv|deploy|security|release|authori[sz]|merge|permission|production|sign.off|estimate changed',holds[i],re.I):continue
        proof=row.get('quote')
        if not alignment.populated(proof) or len(proof)<24 or proof not in re.split(r'(?<=[.!?])\s+|\n',result['basis']):continue
        if not re.search(r'\b(verified|resolved|completed|confirmed)\b',proof,re.I):continue
        words=lambda t:set(re.findall(r'[a-z0-9]{4,}',t.lower()))-{'confirmed','verified','owner','before','after','sprint','estimate','index','review'}
        if len(words(holds[i].split('Owner:')[0]) & words(proof))<2:continue
        if re.search(r'\b(not|unknown|unconfirmed|pending|if|until|cannot|unable|unverified|assume|needs?|awaiting|unless)\b',proof,re.I):continue
        closed.add(i)
        board.setdefault('resolved_holds',[]).append(dict(issue=holds[i],owner=owner,evidence=proof,at=pi.now()))
    if closed:
        board['holds']=[h for i,h in enumerate(holds) if i not in closed]

def reconcile(board,brief):
    """Refresh a review draft only. Keep all assignments, scope, gates and original estimates."""
    from copy import deepcopy
    if board.get('phase')!='review' or board.get('approvals'):return []
    owners=board.get('check_owners',[])
    results=board.get('check_results',{})
    if not owners or any(name not in results for name in owners):return []
    updated=[]
    for name in owners:
        result=results[name]
        if not result['changed'] or not result['agreed'] or result.get('proposed'):continue
        if name not in board['plan']['members']:continue
        rows=board['stories']
        assigned={i for i,s in enumerate(rows) if s.get('owner')==name and s.get('status')!='Deferred'}
        if not assigned or assigned!={r['index'] for r in result['estimates']}:continue
        if any(rows[i]['title']!=brief['draft']['stories'][i]['title'] for i in assigned):continue
        # Independently recheck the full estimate before replacing the proposed dates.
        trial=deepcopy(brief)
        trial['estimation']['replies'].pop(name,None)
        engineering.record(trial,name,result)
        member=board['plan']['members'][name]
        result['previous']=dict(member=deepcopy(member),estimates=[dict(index=i,**{k:rows[i][k] for k in ('hours','start','end')}) for i in sorted(assigned)])
        for item in result['estimates']:
            rows[item['index']].update({k:item[k] for k in ('hours','start','end')})
        member.update(assigned=sum(row['hours'] for row in result['estimates']),available=result['available'])
        result['proposed']=True
        updated.append(name)
    if updated:
        board['definition_request']=pi.now()
        board['definition_followup']={'reconcile':updated}
        sprints.history(board,'Progrello','Submitted revised estimates to the PO for '+', '.join(updated))
    return updated


def accept_terms(board,answer):
    confirmed=answer.get('confirmed_estimate_owners')
    if confirmed is None and isinstance(answer.get('readiness'),dict):
        confirmed=answer['readiness'].get('confirmed_estimate_owners')
    if not isinstance(confirmed,list):return
    for name,result in board.get('check_results',{}).items():
        if name not in confirmed or not result.get('proposed') or not result['agreed'] or result.get('confirmed'):continue
        hold='Estimate changed. Reconcile hours and dates before approval. Owner: '+name
        if hold not in board.get('holds',[]):continue
        board['holds'].remove(hold)
        result['confirmed']=True
        board.setdefault('resolved_holds',[]).append(dict(issue=hold,owner=name,evidence='PO accepted updated team estimate',at=pi.now()))


def decision(state,board,body):
    """Apply a scope-only decision without replacing the plan or authorising operations."""
    brief=sprints.find(state['briefs'],board['brief_id'])
    sprints.require(brief.get('board')==board['id'] and brief['team']==board['team'],'Plan mismatch.')
    if body['action']=='keep_story':
        story=sprints.find(board['stories'],body['story'])
        i=board['stories'].index(story)
        rule=r'Index '+str(i)+r': founder decision on whether it stays in '+re.escape(board['name'])+r'\. Owner: founder\.?'
        match=next((h for h in board.get('holds',[]) if re.fullmatch(rule,h,re.I)),None)
        sprints.require(match and story['status']!='Deferred','A separate scope decision is required.')
        note='Keep '+story['title']+' in '+board['name']+'. Scope only. No rehearsal, push, merge or deployment is authorised.'
        board['holds'].remove(match)
        board.setdefault('resolved_holds',[]).append(dict(issue=match,owner='Founder',evidence=note,at=pi.now()))
    else:
        sprints.require(body['action']=='pi_undone' and not board.get('pi_undone'),'Decision already recorded.')
        board['pi_undone']=True
        note='PI planning was not done for this sprint. Continue all other checks without assuming PI alignment.'
    sprints.founder_message(state,brief,note)
    board['approvals']={}
    sprints.history(board,'Founder',note)
    if body['action']=='keep_story' and not any(n not in board.get('check_results',{}) for n in board.get('check_owners',[])):
        board['definition_request']=pi.now()


def owner_clearances(board):
    """Accept a named owner's explicit, indexed completion with a concrete reason.
    Never treat a changed estimate, a generic 'done' or a third-party claim as clearance.
    """
    changed=False
    for hold in list(board.get('holds',[])):
        item=re.fullmatch(r'Index (\d+): (.+?)\. Owner: ([^.]+)\.?',hold,re.I)
        if not item:continue
        index,subject,name=item.groups()
        result=board.get('check_results',{}).get(name,{})
        if not result.get('agreed') or int(index)>=len(board['stories']):continue
        if re.search(r'founder|approv|deploy|security|release|authori[sz]|merge|permission|production|sign.off|credentials?|access|estimate|\band\b',subject,re.I):continue
        rows=result.get('blockers','').splitlines()
        same=[line for line in rows if re.match(r'^Index '+index+r'\b',line,re.I)]
        if len(same)!=1:continue
        proof=same[0]
        match=re.fullmatch(r'Index \d+ \(([^)]+)\): (?:satisfied|resolved|completed|verified), (?:since|because) (.{12,})',proof,re.I)
        if not match or match[1].casefold() not in subject.casefold():continue
        if len(match[1].split())<2 or re.search(r'\b(no|not|unknown|pending|if|until|cannot|unable|unverified|assume|needs?|unless|unconfirmed)\b',proof,re.I):continue
        board['holds'].remove(hold)
        board.setdefault('resolved_holds',[]).append(dict(issue=hold,owner=name,evidence=proof,at=pi.now()))
        sprints.history(board,name,'Confirmed dependency for '+board['stories'][int(index)]['title'])
        changed=True
    return changed


def verify_cut(board,entries):
    """Recheck curated local build citations. A cut cannot authorise a release."""
    import hashlib
    from pathlib import Path
    changed=False
    for entry in entries:
        if entry.get('board')!=board['id'] or entry.get('team')!=board['team']:continue
        if entry.get('kind') in ('artifact','milestone'):
            changed=apply_citations(board,entry) or changed
            continue
        hold=entry['issue']
        if 'merged and cut before' not in hold.lower() or re.search('founder|approval|production|deploy|release|authori[sz]',hold,re.I):continue
        ids=set(re.findall(r'#\d+',hold))
        source=Path(entry['file'])
        if not ids or source.suffix!='.md':continue
        try:
            line=source.read_text(encoding='utf-8').splitlines()[entry['line']-1]
        except (OSError,IndexError,UnicodeError):
            line=''
        valid=bool(line and hashlib.sha256(line.encode()).hexdigest()==entry['digest']
                   and ids<=set(re.findall(r'#\d+',line)) and 'MERGED' in line and 'NEW_CUT' in line)
        records=board.setdefault('resolved_holds',[])
        old=next((r for r in records if r.get('citation')==entry['digest'] and r['issue']==hold),None)
        if valid and hold in board.get('holds',[]) and not old:
            board['holds'].remove(hold)
            records.append(dict(issue=hold,owner='Progrello',citation=entry['digest'],at=pi.now(),
                                evidence='Development cut verified · '+source.name+' line '+str(entry['line'])))
            sprints.history(board,'Progrello','Verified development cut against the cited record.')
            changed=True
        elif not valid and old:
            board['holds'].append(hold)
            records.remove(old)
            sprints.history(board,'Progrello','Build citation changed. Reopened dependency.')
            changed=True
    return changed


def apply_citations(board,entry):
    from pathlib import Path
    import hashlib
    def matches(ref):
        path=Path(ref['file'])
        try:
            raw=path.read_text().splitlines()[ref['line']-1].encode() if ref['line'] else path.read_bytes()
            return hashlib.sha256(raw).hexdigest()==ref['digest']
        except (OSError,IndexError,UnicodeError):
            return False
    refs=entry.get('references',[])
    valid=bool(refs) and all(matches(ref) for ref in refs)
    key=alignment.digest(refs)
    if entry['kind']=='milestone':
        links=board.setdefault('sprint_links',[])
        old=next((x for x in links if x['story']==entry['story']),None)
        if valid and not old and any(s.get('existing_id')==entry['story'] for s in board['stories']):
            links.append(dict(story=entry['story'],target=entry['target'],citation=key,evidence=entry['evidence']))
            sprints.history(board,'Progrello','Verified the sprint milestone link from source records.')
            return True
        if not valid and old and old.get('citation')==key:
            links.remove(old)
            return True
    elif entry['kind']=='artifact':
        issue=entry['issue']
        if not re.search(r'\balready exist\b',issue,re.I) or re.search(r'approval|founder|deploy|permission|production|security',issue,re.I):return False
        records=board.setdefault('resolved_holds',[])
        old=next((r for r in records if r.get('citation')==key and r['issue']==issue),None)
        if valid and not old and issue in board.get('holds',[]):
            board['holds'].remove(issue)
            records.append(dict(issue=issue,owner='Progrello',citation=key,at=pi.now(),evidence=entry['evidence']))
            sprints.history(board,'Progrello','Confirmed the requested files exist.')
            return True
        if not valid and old:
            board['holds'].append(issue)
            records.remove(old)
            return True
    return False


def additional_capacity(board,brief,config):
    """A single clarification round after a PO capacity rejection."""
    if board.get('capacity_question') or board.get('approvals') or not board.get('check_results'):return False
    checks=board.get('readiness_review',{}).get('checks',{})
    capacity=checks.get('capacity',{})
    if not isinstance(capacity,dict) or capacity.get('status') not in ('pending','fail'):return False
    roster=config.get('engineering',{}).get('members',{})
    missing=[n for n,x in board['check_results'].items() if x.get('proposed') and not x.get('confirmed')
             and n in roster and not roster[n].get('paused') and n in brief.get('estimation',{}).get('replies',{})]
    if not missing:return False
    board.update(capacity_question='Reconcile the latest net capacity and sprint dates with a full gross-to-net breakdown.',
                 check_owners=missing,checks_requested=pi.now())
    board['earlier_estimates']={n:board['check_results'].pop(n) for n in missing}
    sprints.history(board,'Progrello','Requested itemised capacity after PO review.')
    return True


def rounding_review(board):
    """Give the PO one opportunity to reconcile a documented conservative reserve."""
    if board.get('approvals') or board.get('rounding_reviewed'):return False
    c=board.get('readiness_review',{}).get('checks',{}).get('capacity',{})
    if not isinstance(c,dict) or c.get('status')!='pending' or not isinstance(c.get('hours'),dict):return False
    notes=[]
    for name,result in board.get('check_results',{}).items():
        if not result.get('confirmed') or not result.get('agreed'):continue
        h=c['hours'].get(name)
        if not isinstance(h,dict) or not all(readiness.number(h.get(k)) for k in ('gross','leave','holidays','support','other')):continue
        net=h['gross']-sum(h[k] for k in ('leave','holidays','support','other'))
        available=board['plan']['members'].get(name,{}).get('available')
        if not readiness.number(available) or not 0<net-available<1:continue
        pattern=rf'(?<![\d.]){re.escape(str(net))}\s*(?:h(?:ours?)?)?,?\s+rounded down to {re.escape(str(available))}\s*h\b'
        if re.search(pattern,str(result.get('basis','')),re.I):
            notes.append(dict(member=name,net=net,reserve=net-available,available=available))
    if not notes:return False
    board.update(rounding_reviewed=True,definition_request=pi.now(),definition_followup={'rounding':notes})
    sprints.history(board,'Progrello','Asked PO to verify explicit rounding in capacity.')
    return True
