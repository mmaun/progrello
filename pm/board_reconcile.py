"""Reconcile evidence with a fresh, pinned PO attestation. No execution or approval APIs."""
import json
import re
import authority
import board_followthrough as resolution
import review_flow
import autonomy
import board_events
import decision_sync
import pi_planning as pi
import sprints

PHASE = "board_review"
QUESTION = review_flow.GUIDE + "Return findings per story. Set blockers_verified true only when independent evidence verifies closure of prior P0/P1 issues. " + """Review the listed stories using the supplied records and your own prior conversations.
Reconcile conflicting reports by revision and recency. Never infer acceptance from a merge, plans or a test count.
Return JSON with reply and reviews (one object per story). Each object must include:
story (exact ID), verdict ("accepted" or "hold"), reason (what was verified against every criterion or exact missing evidence),
source (exact evidence key for explicit prior acceptance, not a plan or a decision ID), proof (different key for QA/results). At least one
must have story equal to this ID. Prefer the latest explicit accepting chat and a story-specific QA result.
Each accepted object also requires unchanged_scope (boolean, true only if no founder exception required),
scope (short delivered scope including limitations), criteria_met (boolean), no_conflict (boolean),
followups (array of separate short backlog item titles for ALL residual work, [] if none).
Separate tested criteria from excluded follow-up work. If QA reports limitations alongside a PASS,
include passed_evidence (exact positive QA sentence), excluded_evidence (exact remaining limitations)
and boundaries_confirmed:true only after checking each limitation is outside the original criteria.
If missing evidence is the only gap, name missing_from (owner or reviewer). Do not wait for a ceremony.
Only attest existing explicit PO acceptance when criteria and required QA passed. Never waive a criterion.
For a previously agreed limitation cite exception (key for a direct founder record or first-hand reviewer reporting founder acceptance).
For an exception reported by a reviewer also check the PO corroboration. Use the exact qa/ key for founder exceptions. If changed scope lacks that evidence, hold. Use hold for unmet criteria, stale, partial or conflicting evidence.
For holds give the specific next check and owner. Include founder_question only for an unresolved scope/criteria choice
after team options are exhausted. For an existing blocked story where the blocker has demonstrably cleared
and work is already underway, keep verdict hold until accepted and include blocker_cleared:true,
working:true, source (exact evidence key for the current work plan), and progress (short factual evidence).
When an old forecast request has been superseded, include obsolete_forecast:true and forecast_reason.
Regardless of acceptance, for each hold where work is already happening return observed_status ("In progress", "In review" for submitted work awaiting acceptance, or "Blocked"), confirmed:true, status_source (exact supplied evidence key), progress (verified facts). No assignment or planned date alone counts. Mark rework:true only for actual rework underway.
For completed offline work check the ORIGINAL criteria. Do not treat a mock as real proof. If PO acceptance is already recorded and every criterion is met within the agreed boundaries, cite the PO update and separate QA result. If only awaiting your own review, complete the assessment from existing records and report gaps. Never approve a new date. Do not ask the founder to move cards. No action or permissions requested."""
ACCEPT = re.compile(r'\b(accept(?:ance|ed|s)?|signed off|signoff|complete[d]?|done|meets?|satisfied|passed|approved)\b', re.I)
NEGATIVE = re.compile(r"\b(not (?:yet |been |being )?(?:accepted|done|met|complete|verified|tested|passed)|no (?:explicit )?(?:PO )?acceptance|not signed off|would be accepted|if accepted|never accepted|unaccepted|reopened|withdrawn|rejected by QA|failed acceptance|pending acceptance|hypothetical|simulation only)\b", re.I)
PROOF = re.compile(r'\b(test\w*|verif\w*|passed|passes|review\w*|checked|validated|evidence|demonstrated|confirmed)\b',re.I)
LIMIT = re.compile(r'\b(only|limited to|exception|waiv\w*|excluding|untested|draft|mock|partial)\b', re.I)


def evidence(b, track):
    """Keep original source identities, dates and story links. Never send a different team's chat."""
    from programme_manager import clean
    x=b['execution']
    ch=x['channel']
    rows={}
    def add(key, at, kind, text, story=None):
        if not isinstance(text,str) or not text or not isinstance(at,str) or at < ch.get('at','') or not b['start']<=at[:10]<=b['end'] or at>pi.now():
            return
        rows[key]=dict(at=at,kind=kind,story=story,text=clean(text,950 if key.startswith('result/') else 550))
    for key,m in decision_sync.verified(b).items():
        if m.get('channel') and m.get('kind') in ('decision','update','review','blocker'):
            add('in/'+key,m['at'],'po',m['text'])
    for key,m in x.get('messages',{}).items():
        if (not any(m.get(k) for k in ('cancelled','portfolio_for','dependency_from','dependency_to','local_lookup'))
                and m.get('reference',ch['reference'])==ch['reference'] and m.get('channel',ch['id'])==ch['id']):
            add('chat/'+key,m.get('answered'),'po',m.get('reply'))
    for key,c in x['autonomy'].get('cycles',{}).items():
        if c.get('summary') and not c.get('request'):
            add('plan/'+key,c.get('updated'),'plan',c['summary'])
        for sid,r in c.get('results',{}).items():
            if r.get('accepted'):
                add('review/'+key+'/'+sid,c.get('updated'),'po','Accepted locally. '+r['accepted'],sid)
    for key,m in x.get('consults',{}).items():
        if (m.get('scope')==x['autonomy']['scope'] and not m.get('denied') and m.get('story')
                and m.get('channel',ch['id'])==ch['id'] and m.get('po_ref',ch['reference'])==ch['reference']):
            add('qa/'+key,m.get('answered'),'member',m.get('reply'),m['story'])
    resolution.split_results(b,add)
    import programme_v3 as v
    for key,m in track.get('jobs',{}).items():
        if m['phase']==resolution.PHASE and m.get('pin')!=v.pins(b).get(m.get('member')):continue
        if m.get('revision')==track.get('revision') and m.get('story') and not m.get('cancelled') and m['phase']!=PHASE:
            add('job/'+key,m.get('answered'),'member' if m.get('member') else 'po',m.get('reply'),m['story'])
    for s in b['stories']:
        add('card/'+s['id'],s.get('updated'),'card',s.get('note'),s['id'])
    return rows


def candidates(b):
    return [s for s in b['stories'] if s['status'] in ('In review','Blocked','In progress','To do')
            and s.get('owner') and s.get('acceptance') and (s.get('updated') or isinstance(b.get('started'),str))]


def snapshot(b,stories,rows):
    return authority.digest([autonomy.fingerprint(b),[(s['id'],s.get('updated'),s['status'],s.get('note'),b['execution'].get('forecasts',{}).get(s['id'])) for s in stories],
                             sorted({(v['kind'],v['story'] or '',v['text']) for v in rows.values()
                                     if any(board_events.concerns(v,s) for s in stories) or
                                     (not v['story'] and NEGATIVE.search(v['text']))})])


def packet(b,stories,rows):
    from programme_manager import clean
    result=dict(stories=[dict(id=s['id'],title=clean(s['title'],200),criteria=clean(s['acceptance'],1000),
                              owner=s['owner'],status=s['status'],review_blockers=s.get('review_blockers',[]),labels=s.get('backlog_labels',[])) for s in stories], evidence={})
    for item in result['stories']:
        forecast=b['execution'].get('forecasts',{}).get(item['id'])
        if forecast and not forecast.get('resolution'):
            item['forecast_request']=dict(at=forecast.get('at'),proposed=forecast.get('end'),reason=clean(forecast.get('evidence'),300))
    ids={s['id'] for s in stories}
    ordered=sorted(rows.items(),key=lambda p:p[1]['at'],reverse=True)
    chosen={}
    for key,row in ordered:
        if key.startswith('result/') and row['story'] in ids:
            chosen.setdefault(('checkin',row['story']),key)
    for s in stories:
        for key,row in ordered:
            if row['kind'] in ('member','po') and board_events.concerns(row,s) and (PROOF.search(row['text']) or ACCEPT.search(row['text'])):
                chosen.setdefault((s['id'],row['kind']),key)
    for key,row in ordered:
        if not row['story'] and key.startswith('in/') and len(chosen)<4:
            chosen[key]=key
    # Reserve a source per story and type before filling with recent conversation.
    for key,row in ordered:
        if row['story'] in ids or not row['story']:
            chosen.setdefault((row['story'],row['kind']),key)
    for key,row in ordered:
        if key.startswith('in/') and not row['text'].startswith('Decision D-') and re.search(r'accepted locally|PO acceptance',row['text'],re.I) and len(chosen)<15:
            chosen.setdefault(key,key)
    for key,row in ordered:
        if not row['story'] and ACCEPT.search(row['text']) and len(chosen)<16:
            chosen.setdefault(key,key)
    for key in dict.fromkeys([*chosen.values(),*(k for k,r in ordered if not r['story'] or r['story'] in ids)]):
        result['evidence'][key]=rows[key]
        if len(json.dumps(result))>8350:
            del result['evidence'][key]
    return result


def scoped_pass(s,r,proof,records):
    """A negative in an explicitly separated residual finding needs corroboration."""
    if (not isinstance(s.get('acceptance'),str) or not isinstance(r.get('scope'),str) or proof.get('kind')!='member' or proof.get('story')!=s['id'] or r.get('unchanged_scope') is not True
            or not r.get('followups') or r.get('exception') or proof['at']<s.get('updated','')
            or not isinstance(r.get('reason'),str)):
        return False
    text=proof['text']
    if re.search(r'(?i)\b(fail(?:ed|s)?(?: the)? (?:test|review|criterion)|reopened|rejected|withdrawn|simulation|hypothetical|not accepted|not passed|acceptance criteria|criterion (?:failed|not met))\b',text):
        return False
    if not str(r.get('proof','')).startswith(('qa/','result/')):return False
    if r.get('boundaries_confirmed') is True:
        positive=r.get('passed_evidence')
        excluded=r.get('excluded_evidence')
        if not all(isinstance(v,str) and len(v.strip())>=12 for v in (positive,excluded)):return False
        if positive not in text or not text.endswith(excluded) or positive not in text[:-len(excluded)]:return False
        head=text[:-len(excluded)]
    else:
        # Older signed reviews used labelled offline sections instead of separate fields.
        if any(k in r for k in ('boundaries_confirmed','passed_evidence','excluded_evidence')):return False
        parts=re.split(r'(?i)(?=\b(?:Partly|Not met or not verified|Not proven):)',text,maxsplit=1)
        if len(parts)!=2 or 'offline' not in r['scope'].lower() or 'offline' not in text.lower():return False
        head,excluded=parts
        if not any(k.startswith('in/') and k!=r.get('source') and row['kind']=='po'
                   and row['at']>=proof['at'] and not NEGATIVE.search(row['text'])
                   and board_events.concerns(row,s) and re.search(r'(?i)\baccepted\b',row['text'])
                   and 'offline' in row['text'].lower() for k,row in records.items()):return False
    if NEGATIVE.search(head) or not re.search(r'\bPASS\b',head) or not NEGATIVE.search(excluded):return False
    if re.search(r'(?i)\b(fail|failed(?:[.;]|$)|fails|rejected|not working|unmet|mandatory|required|in scope|not denied|not logged|does not work)\b',excluded):
        return False
    # If an explicit obligation is also described as missing, leave the story open.
    terms=lambda x:set(re.findall(r'\w{5,}',x.casefold()))-{'given','where','which','should','agent','after','before','these','their','there'}
    original=terms(s['acceptance'])
    if len(original & terms(head))<2 or len(original & terms(r['reason']))<2:return False
    if not (original & terms(excluded)) <= terms(head+' '+r['reason']+' '+r['scope']):return False
    for clause in re.split(r'[.;]',excluded):
        if NEGATIVE.search(clause) and len(original & terms(clause))>=2:return False
    return True


def validate(s,r,records):
    try:
        review_flow.budget(r)
        if review_flow.blockers(review_flow.findings(r)):return False
    except ValueError:
        return False
    if s.get('review_blockers') and (not isinstance(r.get('findings'),list) or r.get('blockers_verified') is not True):
        return False
    if (r.get('verdict')!='accepted' or r.get('criteria_met') is not True or r.get('no_conflict') is not True
            or len(s['acceptance'])>1000 or not s['acceptance'].strip()):
        return False
    source,proof=(records.get(str(r.get(k))) for k in ('source','proof'))
    if (not source or not proof or source['kind'] not in ('po','plan') or source['text']==proof['text']
            or source['text'].startswith('Decision D-') or not re.search(r'(?i)\b(accepts|accepted|acceptance is met|approved as complete|signed off|done|meets? (?:all |both |its )?(?:the )?(?:acceptance )?criteria)\b',source['text']) or source['at']<s.get('updated','') or not ACCEPT.search(source['text']) or NEGATIVE.search(source['text'])
            or not PROOF.search(proof['text']) or (NEGATIVE.search(proof['text']) and not scoped_pass(s,r,proof,records))
            or any(t['story'] and t['story']!=s['id'] for t in (source,proof))):
        return False
    if any(v.get('story')==s['id'] and v['at']>source['at'] and NEGATIVE.search(v['text']) for v in records.values()):
        return False
    if not any(t['story']==s['id'] or s['id'] in t['text'] or s['title'].lower() in t['text'].lower()
               for t in (source,proof)):
        # A PO may refer to several titles in a single message. Require a shared distinctive
        # title term in BOTH citations and an exact story ID on the pinned assessment.
        terms=set(re.findall(r'\w{5,}',(' '.join([s['title'],*s.get('backlog_labels',[])])).casefold()))-{'review','story','change','agent','system','feature','request'}
        if not all(terms & set(re.findall(r'\w+',v['text'].casefold())) for v in (source,proof)):
            return False
    if not all(isinstance(r.get(k),str) and 2<=len(r[k].strip())<=600 for k in ('scope','reason')):
        return False
    if NEGATIVE.search(r['reason']) or r.get('founder_question'):
        return False
    if source['story'] is None and not any(
            w in source['text'].lower() for w in re.findall(r'[a-z0-9]{4,}',' '.join([s['title'],*s.get('backlog_labels',[])]).lower())
            if w not in ('with','from','this','that','story','review','test','testing')):
        return False
    if not isinstance(r.get('unchanged_scope'),bool):
        return False
    if r.get('unchanged_scope') is not True or r.get('exception'):
        if not exception_verified(s,r,records):
            return False
    if any(v['kind']=='member' and v['story']==s['id'] and re.search(r'founder.{0,60}accept',v['text'],re.I)
           for v in records.values()) and LIMIT.search(r['scope']) and not exception_verified(s,r,records):
        return False
    if re.search(r'(?i)founder.{0,35}accept|accept\w* by (?:you|the founder)',r['reason']+' '+r['scope']):
        if not exception_verified(s,r,records):
            return False
    items=r.get('followups')
    return (isinstance(items,list) and len(items)<=20 and all(isinstance(a,str) and 4<=len(a.strip()) for a in items)
            and (bool(items) or not LIMIT.search(r['scope'])))


def exception_verified(s,r,records):
    rec=records.get(str(r.get('exception')))
    return bool(rec and rec['kind']=='member' and rec['story']==s['id'] and not NEGATIVE.search(rec['text'])
                and re.search(r'founder.{0,60}\baccept\w*\b',rec['text'],re.I))


def complete(b,s,r,ticket):
    x=b['execution']
    review_flow.record(b,s,review_flow.findings(r),ticket)
    s.pop('review_blockers',None)
    now=pi.now()
    links={}
    for title in r['followups']:
        key=authority.digest([b['team'],b['id'],s['id'],re.findall(r'\w+',title.casefold())])[:20]
        links[key]=dict(id=key,title=title.strip(),owner=s['owner'],status='Open',created=now)
    receipt=dict(at=now,prior=s['status'],previous_note=s.get('note'),scope=r['scope'],reason=r['reason'],
                 ticket=ticket,sources=[k for k in (r['source'],r['proof'],r.get('exception')) if k],
                 followups=list(links))
    sprints.progress(b,dict(story=s['id'],status='Done',note=(r['scope']+' · '+r['reason'])[:950]),'PO')
    for k,v in links.items():
        s.setdefault('backlog_followups',{}).setdefault(k,v)
    s.setdefault('acceptance_history',[]).append(receipt)
    forecast=x.get('forecasts',{}).get(s['id'])
    if forecast and not forecast.get('resolution'):
        forecast.update(resolution='Obsolete',resolved=now,reason='Accepted on board')
    x.get('board_gaps',{}).pop(s['id'],None)
    resolution.log(s,'Done',r['scope'],'Track remaining follow-ups' if links else '')


def consume(b,j,ticket,rows):
    stories=[s for s in candidates(b) if s['id'] in j['ids']]
    j['processed']=pi.now()
    # A change on one card cannot invalidate all the other reviews in the batch.
    current=[]
    for s in stories:
        if (j['fingerprints'].get(s['id'])==snapshot(b,[s],rows)
                and not any(rows.get(k)!=v for k,v in j['context']['evidence'].items()
                            if v.get('story')==s['id'] or board_events.concerns(v,s))):
            current.append(s)
    j['superseded']=[sid for sid in j['ids'] if not any(s['id']==sid for s in current)]
    stories=current
    if not stories:
        j['stale']=True
        return
    x=b['execution']
    completed=[]
    for s in stories:
        matches=[r for r in j.get('reviews',[]) if r.get('story')==s['id']]
        r=matches[0] if len(matches)==1 else {}
        conflicts=any(row['story']==s['id'] and row['at']>rows.get(str(r.get('source')),{}).get('at','')
                      and NEGATIVE.search(row['text']) for row in rows.values())
        citations=[str(r.get(k)) for k in ('source','proof','exception') if r.get(k)]
        conflicts=conflicts or any(rows.get(k)!=j['context']['evidence'].get(k) for k in citations)
        proof_key=str(r.get('proof',''))
        if proof_key.startswith(('qa/','result/')) and NEGATIVE.search(rows.get(proof_key,{}).get('text','')):
            import programme_v3 as v
            member_row=x.get('consults',{}).get(proof_key.split('/')[1],{})
            member=member_row.get('member')
            if (not member or member==s.get('owner') or member_row.get('cancelled')
                    or not member_row.get('recipient_ref') or member_row['recipient_ref']!=v.pins(b).get(member)):
                conflicts=True
        if not conflicts and matches and r:
            try:
                findings=review_flow.findings(r)
            except ValueError:
                conflicts=True
            else:
                review_flow.record(b,s,findings,ticket)
                if review_flow.blockers(findings):
                    s['review_blockers']=review_flow.blockers(findings)
                    r=dict(r,verdict='hold',reason='PO to resolve · '+' · '.join(s['review_blockers']))
        if not conflicts and validate(dict(s,updated=s.get('updated') or b['started']),r,j['context']['evidence']):
            complete(b,s,r,ticket)
            completed.append(s)
        else:
            from programme_manager import clean
            reason=clean(r.get('reason'),400) if r.get('verdict') in ('hold','awaiting_receipt') else ''
            if reason:
                board_events.change_status(b,s,r,j,ticket)
                update_hold(b,s,r,j,ticket)
            gap=dict(at=j['answered'],ticket=ticket,reason=reason or ('PO accepted. Recheck the cited evidence and scope before closing.' if r.get('verdict')=='accepted' else 'PO confirmation or supporting evidence missing.'))
            if (reason and r.get('founder_question') and s['id'] in j.get('rechecks',[])
                    and not re.search(r'(?i)move.{0,80}(done|board)|file.{0,40}results?|update.{0,25}board',str(r['founder_question']))):
                gap['question']=clean(r['founder_question'],300)
            x.setdefault('board_gaps',{})[s['id']]=gap


    if completed:
        clear_routine(b,[s for s in b['stories'] if s.get('acceptance_history') and s['status'] in sprints.COMPLETED],ticket)
    x['last_reconciliation']=dict(at=j['processed'],ticket=ticket,checked=len(stories),
                                  completed=[s['id'] for s in completed])


def update_hold(b,s,r,j,ticket):
    from programme_manager import clean
    x=b['execution']
    f=x.get('forecasts',{}).get(s['id'])
    if (f and not f.get('resolution') and f.get('at','')<j['at'] and r.get('obsolete_forecast') is True
            and isinstance(r.get('forecast_reason'),str) and len(r['forecast_reason'].strip())>=16
            and any(item.get('forecast_request') and item['id']==s['id'] for item in j['context']['stories'])):
        f.update(resolution='Obsolete',reason=clean(r['forecast_reason'],400),resolved=pi.now(),ticket=ticket)
        sprints.history(b,'PO','Superseded forecast withdrawn · '+s['title'])
    if (s['status']!='Blocked' or r.get('blocker_cleared') is not True or r.get('working') is not True
            or not isinstance(r.get('progress'),str) or len(r['progress'].strip())<16):
        return
    record=j['context']['evidence'].get(str(r.get('source')))
    if not record or record['kind'] not in ('po','plan') or record['at']<=s['updated']:
        return
    terms=set(re.findall(r'\w{4,}',record['text'].lower())) & set(re.findall(r'\w{4,}',s['title'].lower()))
    if record['story']!=s['id'] and (record['story'] or len(terms)<2):
        return
    if not re.search(r'(?i)\b(no longer blocked|unblocked|blocker (?:is )?(?:cleared|resolved)|resumed|back in progress)\b',record['text']):
        return
    note=clean(r['progress'],500)
    s.setdefault('blocker_history',[]).append(dict(at=pi.now(),previous=s.get('note'),ticket=ticket,evidence=note))
    sprints.progress(b,dict(story=s['id'],status='In progress',note=note),'PO')



ROUTINE = re.compile(r"^(?:will you|can (?:you|we)|may (?:we|i)|should (?:we|i)|please) (?:move|mark) (.{2,350}?) (?:to|as) done(?: on the board)?(?:,? with (?:their )?follow-ups tracked separately)?[?.]?$",re.I)


def clear_routine(b,completed,ticket):
    """Only retire a pure status question if every named card has just closed."""
    def matches(text):
        match=ROUTINE.fullmatch(text.strip())
        if not match:
            return False
        parts=re.split(r',\s*(?:and )?| and ',match[1].lower())
        for name in parts:
            words=set(re.findall(r'\w+',name))-{'the','story'}
            hits=[s for s in b['stories'] if words and words<=set(re.findall(r'\w+',s['title'].lower()))]
            if len(hits)!=1 or hits[0] not in completed:
                return False
        return True
    x=b['execution']
    a=x['autonomy']
    c=a.get('cycles',{}).get(a.get('current'),{})
    if not c.get('request') and matches(c.get('decision') or ''):
        c['resolved_question']=dict(text=c.pop('decision'),ticket=ticket,at=pi.now())
    for mid,m in decision_sync.verified(b).items():
        if matches(m['text']) and not decision_sync.closed(x,mid) and decision_sync.record(x,mid).get('state','open')=='open':
            decision_sync.append(b,mid,'obsolete','Programme Manager',ticket,pi.now(),'Board updated. No authority granted.')


def deduplicate(b,t):
    # An open question may be retransmitted. Preserve distinct scopes, choices and any decisions.
    x=b['execution']
    seen={}
    for mid,m in sorted(decision_sync.verified(b).items(),key=lambda item:item[1]['at']):
        reg=decision_sync.record(x,mid)
        if (reg.get('state')!='open' or reg.get('events') or m['kind']!='question'
                or mid in x.get('handoffs',{}) or mid in x.get('reviews',{})):
            continue
        key=(m['at'][:10],m['text'].strip())
        if key in seen:
            original=seen[key]
            decision_sync.append(b,mid,'duplicate','Programme Manager',original,pi.now(),
                                 'Repeated question. No authority granted.')
            t.setdefault('duplicates',{})[mid]=original
        else:
            seen[key]=mid


def advance(state,b,t,today,room,tickets,managed=(),now=None,limit=board_events.LIMIT,global_full=lambda:False):
    import programme_v3 as v
    deduplicate(b,t)
    rows=evidence(b,t)
    jobs=[(k,j) for k,j in t.get('jobs',{}).items() if j['phase']==PHASE and not j.get('cancelled')
          and j.get('revision')==t['revision'] and j.get('pin')==b['execution']['channel']['reference']]
    waiting=set()
    for s in b['stories']:
        if s['status']!='Done' or not s.get('acceptance_history'):continue
        accepted=s['acceptance_history'][-1]['at']
        if any(r['story']==s['id'] and r['at']>accepted and NEGATIVE.search(r['text']) for r in rows.values()):
            resolution.log(s,'Conflicting evidence','A later result contradicts acceptance.','PO review required')
    for ticket,j in jobs:
        if j.get('answered') and not j.get('processed'):
            if set(managed).intersection(j['ids']):
                j.update(stale=True,processed=pi.now())
            else:
                consume(b,j,ticket,rows)
                if not j.get('stale'):
                    current=evidence(b,t)
                    j['after']={s['id']:snapshot(b,[s],current) for s in candidates(b) if s['id'] in j['ids'] and s['id'] not in j.get('superseded',[])}
        if j['day']==today and not j.get('answered'):
            waiting.update(j['ids'])
    if now:
        rows=evidence(b,t)
        for s in candidates(b):
            if s['id'] in managed:continue
            if s['id'] in waiting:
                resolution.log(s,'PO review requested','Awaiting assessment','Check reply on the next cycle')
                continue
            if s.get('resolution') and s['resolution'][-1]['label']=='PO review requested':
                gap=b['execution'].get('board_gaps',{}).get(s['id'],{})
                if gap and t['jobs'].get(gap.get('ticket'),{}).get('answered'):
                    resolution.log(s,'PO assessment received',gap.get('reason','')[:230],'Review remaining evidence')
            if resolution.step(state,b,t,s,rows,now,room,tickets,limit,global_full()):
                waiting.add(s['id'])
    if not room(b):return
    pending=[]
    for s in candidates(b):
        if s["id"] in managed or s["id"] in waiting:continue
        if s['status']=='To do' and not any(board_events.concerns(v,s) for v in board_events.event_rows(rows,b).values()):continue
        prior=[j for _,j in jobs if s['id'] in j['ids'] and s['id'] not in j.get('superseded',[]) and j.get('processed') and not j.get('stale')]
        if prior:
            last=prior[-1]
            unchanged=last.get('after',{}).get(s['id'],last['fingerprints'][s['id']])==snapshot(b,[s],rows)
            if unchanged and any(r.get('story')==s['id'] and r.get('verdict') in ('accepted','awaiting_receipt')
                                 for r in last.get('reviews',[])):
                continue
            if last['day']==today and unchanged and last.get('retry') and s['id'] in last.get('rechecks',[]):
                continue
            if unchanged and any(r.get('story')==s['id'] and r.get('verdict')=='hold'
                                 and not r.get('founder_question') and r.get('reason') for r in last.get('reviews',[])):
                continue
        if len([j for _,j in jobs if s['id'] in j['ids'] and j['day']==today])>=5:
            continue
        pending.append(s)
    if not pending:
        return
    pending.sort(key=lambda s:sum(s["id"] in j['ids'] and j['day']==today for _,j in jobs))
    batch=pending[:4]
    context=packet(b,batch,rows)
    gaps=b['execution'].get('board_gaps',{})
    retry=any(s['id'] in gaps for s in batch)
    if retry:
        for item in context['stories']:
            if item['id'] in gaps:item['recheck']=gaps[item['id']]['reason'][:160]
    sig=snapshot(b,batch,rows)
    key=v.enqueue(state,b,today,PHASE,'board/'+sig+'/'+str(len(jobs)),context=context)
    if key:
        t['jobs'][key].update(snapshot=sig,rechecks=[s['id'] for s in batch if s['id'] in gaps],ids=[s['id'] for s in batch],retry=retry,
                              fingerprints={s['id']:snapshot(b,[s],rows) for s in batch})
        tickets.append(key)
