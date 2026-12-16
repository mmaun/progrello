"""Sprint-scoped records. No operation can be authorised by a classification."""
import re
from datetime import datetime
from zoneinfo import ZoneInfo
import decision_sync as sync
import authority
import pi_planning as pi

TEST=re.compile(r'\b(?:governance test|classification test|decision test|test only|simulation only|hypothetical(?:ly)?|communication test)\b',re.I)
LOOKUP=re.compile(r'\b(?:information (?:request|only)|existing request|hypothetical policy|previously received|from existing (?:policy|records))\b',re.I)
REQUEST=re.compile(r'\b(?:please approve|request(?:ing)? (?:your |founder )?approval|approval (?:required|needed)|founder go needed|should (?:we|the team) (?:push|deploy|merge|buy)|authori[sz]e (?:the|a) )\b',re.I)
ACCEPT=re.compile(r'^PO acceptance(?: \d{1,2} [a-z]{3,9})?: ([^\n.]+)\. ',re.I)


def action_requested(text):
    return bool(REQUEST.search(text) and not re.search(r'(?i)\bhypothetical policy question\b',text))


def budget(text):
    # Match the proposed change, never a competing estimate in the explanation.
    q=re.split(r'[?\n]',text,maxsplit=1)[0].lower()
    q=re.sub(r'\b(?:allowance|allocation)\b','budget',q)
    if not re.search(r'\bbudget\b',q) or LOOKUP.search(q):return
    money=re.findall(r'(?:([£$€])\s*([\d,.]+)|([\d,.]+)\s*(pounds?|dollars?|euros?|gbp|usd|eur)\b)',q)
    if not money:return
    mark,value,num,unit=money[0]
    symbol=mark or {'pound':'£','dollar':'$','euro':'€','gbp':'£','usd':'$','eur':'€'}[unit.rstrip('s') if unit!='usd' else unit]
    topic=re.search(r'\b((?:[\w-]+ ){0,5})budget\b',q.replace('development ','dev '))
    words=topic[1].strip().split()
    for article in ('the','our','a','an'):
        if article in words:words=words[len(words)-words[::-1].index(article):]
    return (' '.join(words),symbol+(value or num).rstrip('.,'),bool(TEST.search(text)),
            'increase' if re.search(r'\b(rise|increase|raise)\b',q) else 'change')


def decorate(card):
    if card['kind']=='policy':return
    text=card['text']
    proposal=budget(text)
    if proposal:
        subject,amount,_,direction=proposal
        card.update(label=(subject+' budget '+direction+' · '+amount).strip().capitalize(),
                    question=re.split(r'(?i)question:\s*|^Founder:\s*',text,maxsplit=1)[-1].split('?')[0]+'?')
    if TEST.search(text):
        card.update(simulation=True,can_assess=False,record_only=not LOOKUP.search(text))
        if LOOKUP.search(text):card.update(routine=True,lookup=True,label='Information request')
        card.pop('confirmation',None)
    if not card.get('lookup') and (proposal or re.search(r'(?i)\bfounder decision request\b',text)) and not card.get('confirmation'):
        card['record_only']=True


def reconcile(b):
    """Only explicit, attributable acceptance can advance an existing sprint story."""
    import sprints
    x=b['execution']
    changed=False
    if not x.get('channel',{}).get('received') or x['channel'].get('offline'):return False
    for mid,m in sync.verified(b).items():
        text=m['text']
        if not m.get('channel') or m['kind']!='decision' or mid in x.get('acceptances',{}) or TEST.search(text):continue
        match=ACCEPT.match(text)
        if not match or not re.search(r'\bAcceptance is met(?:\.| for | under )',text,re.I):continue
        if re.search(r'\b(?:not accepted|not met|pending acceptance|provisional|if accepted|withdrawn|reopened)\b',text,re.I):continue
        stories=[s for s in b.get('stories',[]) if re.split(r' · | \(v\d+\)$',s['title'])[0].casefold()==match[1].strip().casefold()]
        if len(stories)!=1 or not b.get('plan'):continue
        story=stories[0]
        if story['status'] not in ('In progress','In review') or (story.get('updated') or '')>=m['at']:continue
        if not b['start']<=m['at'][:10]<=b['end'] or m['at']>pi.now():continue
        prior=dict(story=story['id'],at=m['at'],status=story['status'],note=story.get('note'))
        sprints.progress(b,dict(story=story['id'],status='Done',note=text[:900]),'PO')
        x.setdefault('acceptances',{})[mid]=prior
        changed=True
    return changed


def routing(b,teams):
    """A named foreign lookup must never be answered from the current board."""
    result={}
    for k,m in sync.verified(b).items():
        if not LOOKUP.search(m['text']) or action_requested(m['text']):continue
        for team in teams:
            name=team.get('name','')
            if team['id']!=b['team'] and name and re.search(r'(?i)(?<!\w)'+re.escape(name)+r'(?!\w)',m['text']):
                result[k]=dict(team=team['id'],name=name)
                break
    return result


def project(b):
    x=b['execution']
    messages=sync.verified(b)
    seen={}
    kept=[]
    for card in sorted(b['decision_cards'],key=lambda c:c['at']):
        mid=card['id']
        m=messages.get(mid)
        if not m or card.get('confirmation') or sync.record(x,mid).get('state')!='open':
            kept.append(card)
            continue
        text=m['text']
        a=card.get('advice') or {}
        route=x.get('lookup_routes',{}).get(mid)
        info=(route or (a.get('kind')=='information' and LOOKUP.search(text))) and not action_requested(text)
        if info:
            card.update(routine=True,lookup=True,label='Information request',can_assess=False)
            if route:
                card.update(route=route,label='Check records with '+route['name'])
                card.pop('advice',None)
            refs=re.findall(r'D-[0-9a-f]{16}',text)
            previous=[seen[r] for r in refs if r in seen and seen[r].get('route')==route]
            if len(previous)==1 and re.search(r'(?i)repeat of|same request|existing request',text):
                previous[0].setdefault('related',[]).append(mid)
                continue
            seen[sync.ref(b,mid)]=card
        if a.get('title') and not card.get('label'):card['label']=a['title']
        kept.append(card)
    b['decision_cards']=kept[::-1]


def answered(b,mid,a):
    x=b['execution']
    m=sync.verified(b).get(mid)
    if not m or a['kind']!='information' or not LOOKUP.search(m['text']) or action_requested(m['text']):return False
    if sync.record(x,mid).get('state')!='open' or mid in x.get('lookup_routes',{}):return False
    for key,r in x.get('messages',{}).items():
        reply=r.get('reply')
        if r.get('manager_for')!=mid or not reply or r.get('reference')!=m['reference'] or r.get('channel')!=m.get('channel'):continue
        if re.search(r'(?i)\b(?:answered|nothing is unresolved|no further action|closed as answered)\b',reply) and not re.search(r'(?i)\b(?:unanswered|not answered|still pending|approval required)\b',reply):
            return sync.append(b,mid,'answered','PO',key,pi.now(),reply[:400])
    return False


def consult(state,b,mid,a,dispatcher,policies):
    """One fixed read-only question to a verified, explicitly named enrolled owner."""
    import coordination, autonomy
    x=b['execution']
    m=sync.verified(b).get(mid)
    if not x.get('channel',{}).get('received') or x['channel'].get('offline'):return False
    if not m or a.get('kind')!='information' or not dispatcher or not any(policies):return False
    text=m['text']
    if (mid in x.get('lookup_routes',{}) or TEST.search(text) or action_requested(text)
            or not LOOKUP.search(text) or sync.closed(x,mid) or not m.get('channel')
            or any(p and (p.get('paused') or p.get('revoked')) for p in policies)):return False
    rules=authority.effective(*policies)
    if rules['route']!='allow' or rules['check']!='allow':return False
    now=datetime.now(ZoneInfo('Europe/London'))
    if not 0<=(now-datetime.fromisoformat(m['at'])).total_seconds()<900:return False
    recipient=a.get('recipient')
    if not recipient or not re.search(r'(?i)\b(?:from|ask|consult)\s+'+re.escape(recipient)+r'(?!\w)',text):return False
    if recipient not in coordination.roster_context(state,b)[0]:return False
    link=dispatcher.links.get((b['team'],recipient),{})
    if not link.get('verified') or not link.get('reference'):return False
    if re.search(r'(?i)\b(cost|estimate|price)\b',text) and re.search(r'(?i)\bdev(?:elopment)? environment\b',text):
        question='From existing knowledge only, estimate the monthly cost of another development environment like the current one. Include assumptions and exclusions. No changes or spending.'
    elif re.search(r'(?i)\b(status|progress)\b',text):
        question='From existing knowledge only, report current status, evidence and remaining gaps for the named story. Do not start work.'
    else:return False
    eligible=[s for s in b['stories'] if s.get('owner')==recipient and s['status'] not in ('Done','Deferred') and s['title'].lower() in text.lower()]
    if not eligible and question.startswith('From existing knowledge only, estimate'):
        eligible=[s for s in b['stories'] if s.get('owner')==recipient and s['status'] in ('In progress','In review')]
    if len(eligible)!=1:return False
    r=dict(member=recipient,story=eligible[0]['id'],date=now.date().isoformat(),at=pi.now(),review=False,
           scope=autonomy.fingerprint(b),issues={},question=question,availability=True,information_for=mid,recipient_ref=link['reference'])
    if not coordination.consult_valid(b,r,r['date']):return False
    key=authority.digest([b['team'],b['id'],recipient,r['story'],question])
    if key in x.get('consults',{}) or any(v.get('information_for')==mid for v in x.get('consults',{}).values()):return False
    x.setdefault('consults',{})[key]=r
    return True
