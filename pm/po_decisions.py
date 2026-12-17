"""Founder decisions and single-request reviews using the existing local work queue."""
import re
import triage
import decision_sync as sync
import authority as auth
import autonomy
import handoffs
import pi_planning as pi
import sprints

ASK=re.compile(r'\b(?:approv(?:e|al)|go ahead|founder (?:go|decision|approval)|typed go|permission|authori[sz]ation)\b',re.I)
LOCAL=re.compile(r'\b(?:fix(?:es)?|bug|defect|patch|implement|coding|code|tests?|investigate|inspect)\b',re.I)
EXTERNAL=re.compile(r'\b(?:push\w*|deploy\w*|rehears\w*|merg\w*|release|PR|prod|pre-PRD|rebase|live|publish|delete|shell|bypass|spend)\b|[;`$]|https?://',re.I)

def source(b,mid):
    x=b['execution']
    m=x.get('inbound',{}).get(mid)
    ch=x.get('channel',{})
    if mid in x.get('manager_cases',{}) and x['manager_cases'][mid].get('answer'):return
    if not m or m.get('channel',ch.get('id'))!=ch.get('id') or not ch.get('reference') or m['reference']!=ch['reference'] or m['at']<ch['at']:return
    h=x.get('handoffs',{}).get(mid,{})
    if h and (h.get('channel')!=ch['id'] or not h.get('restricted')):return
    if handoffs.SENSITIVE.search(m['text']):return
    if h:
        return m if h.get('hold')=='Needs founder review' or re.search(
            r'\b(?:please approve|approval required|need(?:s)? (?:your |founder )?approval)\b',m['text'],re.I) else None
    if m['kind']=='decision' and not m['text'].rstrip().endswith('?'):return
    if ASK.search(m['text']) and (m['kind'] in ('question','blocker') or re.search(
            r'\b(?:needs?|requires?|awaiting|waiting for|pending|please|can you|could you)\s+(?:a |the |your |founder.s? |founder )?(?:founder go|go|approv\w*|permission|decision)\b',m['text'],re.I)):
        return m

def candidates(b,store,mid):
    x=b['execution']
    ch=x['channel']
    r=x.get('routing',{})
    a=x.get('autonomy',{})
    parent,own=auth.policies(store,b['team'],b['id'])
    if (not a.get('enabled') or not autonomy.valid(b,auth.today()) or a['scope']!=autonomy.fingerprint(b)
            or not r.get('enabled') or r.get('channel')!=ch['id'] or ch.get('offline') or r['reference']!=ch['reference']
            or any(p and p.get('paused') for p in (parent,own))):return []
    h=x.get('handoffs',{}).get(mid,{})
    rows=[s for s in b['stories'] if autonomy.candidate(s,auth.today()) and r['targets'].get(s['owner'])
            and (not h or (s['owner']==h['recipient'] and r['targets'][s['owner']]==h['reference']))]

    return rows

def can_assess(b,store,mid):
    m=source(b,mid)
    if not m or triage.TEST.search(m['text']) or triage.LOOKUP.search(m['text']) or not LOCAL.search(m['text']):return False
    text=m['text']
    if re.search(r'\b(?:do not|decline|refuse|stop|never|unauthori[sz]ed|already approved|under the founder|founder go, typed|push only|approval to push|bypass|destructive|delete|disable safeguards)\b',text,re.I):return False
    # A mixed request needs an explicit local task. A release or test reference alone is insufficient.
    if EXTERNAL.search(text) and not re.search(r'\b(?:fix|implement|investigate|inspect|patch|regression test)\b',text,re.I):return False
    if not candidates(b,store,mid):return False
    rules=auth.effective(*auth.policies(store,b['team'],b['id']))
    return any(rules[k]!='deny' for k in ('inspect','implement'))

def revision(b,store,mid):
    x=b['execution']
    return auth.digest([auth.revision(store,b['team'],b),x['inbound'][mid],x['channel']['id'],
                        x.get('routing',{}).get('targets'),x.get('reviews',{}).get(mid),sync.record(x,mid),autonomy.fingerprint(b)])

def incoming(data,b,mid):
    x=b['execution']
    if sync.closed(x,mid) or mid in x.get('reviews',{}) or not source(b,mid):return
    if not can_assess(b,auth.load(data),mid):return
    if any(other['text']==x['inbound'][mid]['text'] for k,other in x['inbound'].items() if k!=mid):return
    enqueue(b,mid)

def enqueue(b,mid):
    b['execution'].setdefault('reviews',{})[mid]=dict(status='queued',at=pi.now(),automatic=True,po_mapping=True)

def schedule(data,b):
    x=b.get('execution',{})
    a=x.get('autonomy',{})
    if not x.get('reviews') or not a.get('enabled') or a['cycles'][a['current']]['phase']!='waiting':return False
    for mid,d in x.get('reviews',{}).items():
        if d['status']!='queued' or sync.record(x,mid).get('state','open')!='open':continue
        store=auth.load(data)
        rows=candidates(b,store,mid) if source(b,mid) else []
        if not d['automatic']:rows=[s for s in rows if s['id']==d['story']]
        if not rows or (d.get('policy') and d['policy']!=auth.revision(store,b['team'],b)):
            d.update(status='review',reason='Scope or permissions changed. Review again.')
            return True
        a['refresh']=True
        autonomy.sync(b,auth.today())
        c=a['cycles'][a['current']]
        c.update(request=mid,po_mapping=d.get('po_mapping',False),eligible=[s['id'] for s in rows],targets=dict(x['routing']['targets']),
                 channel=x['channel']['id'],po=x['channel']['reference'])
        d.update(status='checking',cycle=a['current'])
        return True
    return False

def present(b,store,state=None):
    x=b['execution']
    rev=auth.revision(store,b['team'],b)
    cards=[]
    receipts=[]
    b.update(decision_cards=[],decision_receipts=[],decision_progress=[])
    if not auth.active(b):return
    for rid,r in store['requests'].items():
        if r['team']!=b['team'] or r['board']!=b['id']:continue
        if r['status']=='ask' and r['revision']==rev:
            if r.get('story') and x.get('autonomy',{}).get('current')!=r['cycle']:continue
            story=next((s['title'] for s in b['stories'] if s.get('id')==r.get('story') and s.get('owner')==r['member']),None)
            cards.append(dict(id=rid,revision=rev,kind='policy',at=r['at'],text=r['note'],story_title=story,
                title=r['member']+' · '+r['action'],reason=r['reason']))
        elif r['status']!='ask':
            receipts.append(dict(id=rid,at=r.get('decided',r['at']),status=r['status'],resolution=r.get('resolution'),title=r['member']+' · '+r['action'],note=r['note']))
    for mid in x.get('inbound',{}):
        m=source(b,mid)
        reg=sync.record(x,mid)
        if not m or sync.closed(x,mid):continue
        if reg.get('local_receipt') and reg.get('state') in ('partial','conflict'):
            receipt=reg['local_receipt']
            receipts.append(dict(id=mid,at=receipt['at'],status='once',title=receipt['owner']+' · Local preparation only',
                note='Previously approved. No publication, rerun or deployment authorised.'))
            if reg['state']=='partial' and reg['events'][-1]['evidence']=='local-'+receipt['cycle']:continue
        if reg.get('state') in ('partial','conflict'):
            last=reg['events'][-1]
            cards.append(dict(id=mid,revision=revision(b,store,mid),kind='message',at=last['at'],text=m['text'],
                title='PO · Review request',reason=last['detail'] or (
                    'Local preparation was approved earlier. Ask the PO to clarify any additional action.'
                    if reg.get('local_receipt') else 'Ask the PO to clarify the outstanding decision.'),attention=reg['state'],can_assess=False))
            continue
        d=x.get('reviews',{}).get(mid,{})
        if d.get('status') in ('queued','checking','assigned','declined'):
            a=x.get('autonomy',{})
            c=a.get('cycles',{}).get(d.get('cycle'),{})
            if d['status']=='declined' or c.get('results'):continue
            if d['status']=='queued' or d.get('cycle')==a.get('current'):
                if c.get('phase')!='waiting':
                    status=next(iter(c.get('issues',{}).values()),None) or ('Queued for PO review' if not c else 'Checking with PO' if d['status']=='checking' else 'Checking assignment')
                    b['decision_progress'].append(dict(id=mid,at=d['at'],status=status))
                continue
        cards.append(dict(id=mid,revision=revision(b,store,mid),kind='message',at=m['at'],text=m['text'],
            title=x.get('handoffs',{}).get(mid,{}).get('recipient','PO')+' · Review request',
            reason=d.get('reason','') or ('Possible PO confirmation found. Check the linked update under Already resolved.' if reg.get('matches') else ''),can_assess=can_assess(b,store,mid)))
    for card in cards:
        scope=rehearsal_scope(b,card) or review_scope(b,card,state)
        if scope and scope.get('member'):
            card['revision']=auth.digest([card['revision'],scope])
        if scope:card.update(confirmation=scope,can_assess=False)
    question=plan_card(b,store)
    if question:cards.append(question)
    for card in cards:triage.decorate(card)
    b['decision_cards']=sorted(cards,key=lambda c:c['at'],reverse=True)
    b['decision_receipts']=receipts

def respond(data,b,body,portfolio):
    import execution
    store=auth.load(data)
    preview=dict(b)
    state=sprints.load(data)
    present(preview,store,state)
    card=next((c for c in preview.get('decision_cards',[]) if c['id']==body['request'] and c['revision']==body.get('revision')),None)
    if not card:raise ValueError('Decision changed. Refresh the sprint.')
    x=b['execution']
    mid=card['id']
    action=body['decision']
    if 'story' in body or 'owner' in body:raise ValueError('Only the PO can propose an assignment.')
    if action in ('record_yes','record_no'):
        if not card.get('record_only'):raise ValueError('No record-only decision available.')
        state='simulated' if card.get('simulation') else 'recorded'
        choice='Approve' if action=='record_yes' else 'Decline'
        detail=choice+' · '+(card.get('question') or card['text'])[:400]+' · Record only. No authority granted.'
        if card['kind']=='plan':
            x.setdefault('plan_answers',{})[mid]=dict(at=pi.now(),state=state,text=card['text'],detail=detail)
        else:
            sync.append(b,mid,state,'Founder','choice-'+mid,pi.now(),detail,choice)
            sync.record(x,mid)['label']=card.get('label','Founder choice')
        return
    if (card.get('simulation') or card.get('record_only')) and action!='discuss':
        raise ValueError('Simulation only. No dispatch or real approval.')
    if action=='confirm_scope':
        return relay_founder_scope(b,card,body,store,state)
    if card['kind']=='plan' and action not in ('discuss','decline'):
        raise ValueError('Ask the PO for a separate, scoped request.')
    if action=='resolve':
        if card['kind']=='policy':
            if body.get('resolution') not in ('approved','external','obsolete'):raise ValueError('Choose a resolution.')
            auth.api(data,portfolio,dict(team=b['team'],board=b['id'],scope='sprint',request=mid,
                revision=card['revision'],action='closed',resolution=body['resolution']))
        else:
            sync.manual(b,mid,body)
        return
    if action=='assess' and card.get('can_assess'):
        enqueue(b,mid)
        return
    if action not in ('approve','decline','discuss'):raise ValueError('Choose a decision.')
    if action=='approve' and card['kind']!='policy':
        raise ValueError('The PO must confirm the assignment before approval.')
    if action=='discuss':
        note='Discuss only. No approval. '+pi.text(body['note'],700)
    else:
        note=('Approved once within existing limits.' if action=='approve' else 'Declined. Do not proceed with this request.')
        if card['kind']=='message':
            x.setdefault('reviews',{})[mid]=dict(status='declined',at=pi.now())
            sync.append(b,mid,'declined','Founder','decline-'+mid,pi.now())
    if card.get('simulation'):note='Hypothetical discussion only. No action or permission. '+note
    execution.ask_po(b,note+' Decision '+sync.ref(b,mid)+'. Request for context only: '+card['text'][:2000])
    msg=list(x['messages'].values())[-1]
    msg.update(decision_for=mid,display=note,reference=x.get('channel',{}).get('reference'))
    if card['kind']=='plan' and action=='decline':
        x.setdefault('plan_answers',{})[mid]=dict(at=msg['at'],state='declined',text=card['text'])
    if card['kind']=='policy' and action!='discuss':
        auth.api(data,portfolio,dict(team=b['team'],board=b['id'],scope='sprint',request=mid,
            revision=card['revision'],action='once' if action=='approve' else 'decline'))


def plan_card(b,store):
    """Surface the current PO question once. Never turn free text into execution authority."""
    x=b['execution']
    a=x.get('autonomy',{})
    cycle=a.get('cycles',{}).get(a.get('current'),{})
    text=cycle.get('decision')
    ch=x.get('channel',{})
    if not text or cycle.get('request') or not ch.get('reference') or not ch.get('id'):return
    words=' '.join(text.lower().split())
    mid='plan-'+auth.digest([b['team'],b['id'],ch['id'],ch['reference'],words])[:24]
    if x.get('plan_answers',{}).get(mid):return
    if any(' '.join(m['text'].lower().split())==words for m in sync.verified(b).values()):return
    proposal=triage.budget(text)
    if proposal:
        matches=[k for k,m in sync.verified(b).items() if triage.budget(m['text'])==proposal
                 and (source(b,k) or sync.closed(x,k)) and
                 sync.record(x,k).get('state')!='duplicate']
        if any(v.get('kind')=='duplicate' and k in sync.verified(b) and
               triage.budget(x['inbound'][k]['text'])==proposal for k,v in x.get('manager_cases',{}).items()):return
        if len(matches)==1:return
    return dict(kind='plan',id=mid,text=text,title='PO · Review request',at=cycle.get('updated') or cycle['at'],
                revision=auth.digest([auth.revision(store,b['team'],b),mid,a['current'],text]))


def review_scope(b,card,state):
    """One founder decision sent to the paired PO. Never an executable assignment."""
    import coordination, programme_v3
    x=b['execution']
    mid=card['id']
    msg=sync.verified(b).get(mid)
    if (not state or card['kind']!='message' or not msg or msg.get('kind')!='question'
            or sync.record(x,mid).get('state')!='open' or mid in x.get('handoffs',{})
            or x['channel'].get('offline') or not x['channel'].get('received')
            or not all(b.get('approvals',{}).get(k) for k in sprints.APPROVALS)):return
    text=' '.join(msg['text'].split())
    question,_,context=text.partition('?')
    if (triage.TEST.search(text) or triage.LOOKUP.search(text) or EXTERNAL.search(question)
            or EXTERNAL.search(context.replace(';',',')) or '?' in context
            or re.search(r'(?i)\b(?:cancel\w*|withdraw\w*|supersed\w*|denied by|already approved|'
                         r'password\w*|credential\w*|secret\w*|token\w*|production|network|external|'
                         r'execute|admin|sudo|grant|upload|download|write|edit|install|modify|buy|pay|all files|do not|never|decline|reject|refuse|revoked|online|remote|send|transfer|export|copy|database|billing)\b'
                         r'|[/\\<>|&{}]|\.\.',text)):return
    # Resolve against the enrolled roster and verified session keys. Ambiguous roles fail closed.
    roster=coordination.roster_context(state,b)[0]
    pins=programme_v3.pins(b)
    matches={(n,alias) for n,role in roster.items() for alias in (n,role)
             if alias and re.fullmatch(r'[\w .-]{1,64}',alias)
             and re.search(r'(?i)(?<!\w)'+re.escape(alias)+r'(?!\w)',text)}
    if len(matches)!=1:return
    member,name=matches.pop()
    pin=pins.get(member)
    if not pin or pin==x['channel']['reference'] or list(pins.values()).count(pin)!=1:return
    # Bind to this exact question. Do not copy a PO's prose, paths or commands into the grant.
    if any(m['at']>msg['at'] and re.search(r'(?i)\b(?:withdrawn|cancelled|superseded|revoked)\b',m['text'])
           and (name.lower() in m['text'].lower() or sync.ref(b,mid) in m['text'])
           for m in sync.verified(b).values()):return
    if not re.match(r'(?i)^founder (?:decision|approval) (?:needed|required|requested)(?: today)?: ',text):return
    who=re.escape(name)
    read=re.search(r'(?i)(?:may |can |: )'+who+r' (?:says .*?\bone read attempt on |(?:make )?one read attempt on |read )',text)
    if not read:return
    tests=re.search(r'(?i)\band run (?:the )?(?:[\w-]+ ){0,5}tests\?',text)
    if tests:
        if not re.search(r'(?i)\b(?:folder|schema|draft|handover|work files)\b',text[:tests.start()]):return
        label='Approve reads and tests'
        scope='One read of the specified local work and draft materials and one offline run of the named tests only. Skip checks requiring separate access. No other files or tests.'
    else:
        if not re.search(r'(?i)\b(?:handover|folder|document|file|draft|schema)\b',text) or re.search(r'(?i)\b(?:run|tests?|testing)\b',text):return
        label='Approve one read'
        scope='One read attempt on the specified local handover materials only. Report the result. No tests or further access.'
    scope=(name+' only. '+scope+
           ' Existing holds remain. No permission changes, source edits, spending, push, merge or deployment.'
           ' Stop if the target or revision is unclear.')
    return dict(label=label,scope=scope,phrase='approve '+sync.ref(b,mid),member=member,
                binding=auth.digest([pin,member,b['team'],b['id'],x['channel']['reference']]))


def rehearsal_scope(b,card):
    """Only an explicit, single-target sandbox rehearsal has a typed confirmation."""
    x=b['execution']
    mid=card['id']
    message=sync.verified(b).get(mid)
    if (card['kind']!='message' or not message or message.get('kind')!='question'
            or sync.record(x,mid).get('state')!='open' or mid in x.get('handoffs',{})
            or x['channel'].get('offline')):return
    text=message['text']
    # No model text or free-form commands are ever copied into a grant.
    match=re.search(r'(?i)\bdev rehearsal from (#\d{1,9}) head ([0-9a-f]{7,40})\b',text)
    if not match:return
    pr,head=match.groups()
    phrase='go rerun '+pr+' dev rehearsal'
    if not (re.search(r'(?i)^founder go needed: rerun [\w -]+dev rehearsal',text)
            and 'scope: dev only' in text.lower() and 'synthetic' in text.lower()
            and 'stop on the first error' in text.lower()
            and 'no pre-prd, no prod, no merge' in text.lower()
            and text.rstrip('.').endswith('To approve, the founder types: '+phrase)
            and re.findall(r'#\d+',text)==[pr,pr]):return
    rest=text.lower().replace('no pre-prd, no prod, no merge','')
    if re.search(r'\b(?:prod\w*|pre-prd|push\w*|merg\w*|deploy\w*|live|real|delete|release|shell|credential\w*)\b|[;`$]|https?://',rest):return
    if any(m['at']>message['at'] and pr in m['text'] and re.search(r'(?i)\b(rehearsal|withdrawn|cancelled|superseded)\b',m['text'])
           for m in sync.verified(b).values()):return
    return dict(phrase=phrase,scope='One development rehearsal on synthetic data only, '+pr+' at '+head+
                '. Stop on the first error. No push, merge, deployment, pre-production or production change. No other work.')


def relay_founder_scope(b,card,body,store,state=None):
    import execution
    x=b['execution']
    mid=card['id']
    ch=x['channel']
    scope=rehearsal_scope(b,card) or review_scope(b,card,state)
    policies=auth.manager_policies(store,b)
    if (not scope or scope!=card.get('confirmation') or body.get('phrase')!=scope['phrase']
            or any(p and (p.get('paused') or p.get('revoked')) for p in policies)):
        raise ValueError('The scope or confirmation changed. Review the original request.')
    note=scope['phrase']+'. '+scope['scope']
    execution.ask_po(b,note)
    msg=list(x['messages'].values())[-1]
    msg.update(decision_for=mid,display=note,reference=ch['reference'],channel=ch['id'],founder_scope=True)
    sync.append(b,mid,'approved','Founder','scoped-'+mid,pi.now(),scope['scope'])
    if scope.get('member'):
        msg['review_question']=card['text']
        sync.record(x,mid)['label']=scope['label']+' · '+scope['member']
