"""Founder decisions and single-request reviews using the existing local work queue."""
import re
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
    if not m or not LOCAL.search(m['text']):return False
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

def present(b,store):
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
        if reg.get('state') in ('partial','conflict'):
            last=reg['events'][-1]
            cards.append(dict(id=mid,revision=revision(b,store,mid),kind='message',at=last['at'],text=m['text'],
                title='PO · Review request',reason=last['detail'],attention=reg['state'],can_assess=False))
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
    b['decision_cards']=sorted(cards,key=lambda c:c['at'],reverse=True)
    b['decision_receipts']=receipts

def respond(data,b,body,portfolio):
    import execution
    store=auth.load(data)
    preview=dict(b)
    present(preview,store)
    card=next((c for c in preview.get('decision_cards',[]) if c['id']==body['request'] and c['revision']==body.get('revision')),None)
    if not card:raise ValueError('Decision changed. Refresh the sprint.')
    x=b['execution']
    mid=card['id']
    action=body['decision']
    if 'story' in body or 'owner' in body:raise ValueError('Only the PO can propose an assignment.')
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
    execution.ask_po(b,note+' Decision '+sync.ref(b,mid)+'. Request for context only: '+card['text'][:2000])
    msg=list(x['messages'].values())[-1]
    msg.update(decision_for=mid,display=note,reference=x.get('channel',{}).get('reference'))
    if card['kind']=='policy' and action!='discuss':
        auth.api(data,portfolio,dict(team=b['team'],board=b['id'],scope='sprint',request=mid,
            revision=card['revision'],action='once' if action=='approve' else 'decline'))
