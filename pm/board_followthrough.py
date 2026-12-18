"""Durable, read-only follow-through for approved sprints. Never issue work permissions."""
from datetime import datetime, timedelta, time, timezone
import re
import authority
import pi_planning as pi

PHASE='collect_result'
TASK="""Report existing evidence only for this exact story and revision. Do not inspect files or start work.
Return reply with result, evidence reference, scope and limitations. If you independently verified all
original criteria on the requested revision without exceptions, also return a result object with
story, revision, request (copy these exact fields from evidence), passed:true, all_met:true,
limitations:[], reference (your result reference). Otherwise omit result and describe the gap."""
HOLD="""On hold for missing existing evidence, include missing_from ("reviewer" or "owner") and the
exact artifact revision if known. Only if you have explicitly accepted the entire original scope,
already verified every criterion and ONLY the independent result receipt is missing, return
verdict:"awaiting_receipt", revision, source, scope, criteria_met:true, no_conflict:true,
unchanged_scope:true, followups:[], reason. Never use this for partial or limited results."""
FAIL=re.compile(r'(?i)\b(fail(?:ed|ure|s)?|partial\w*|untested|unverified|draft|mock|stand-ins?|offline only|not|except|unproven|pending|blocked|revoked|withdrawn|incomplete|reopen\w*)\b')


def split_results(b,add):
    """A pinned check-in can cover multiple cards. Never guess IDs from names or order."""
    import programme_v3 as v
    x=b['execution']
    ids=[s['id'] for s in b['stories'] if s.get('id')]
    if not ids:return
    pattern=re.compile(r'(?<![\w-])('+ '|'.join(map(re.escape,ids))+r')(?![\w-])')
    pins=v.pins(b)
    ch=x['channel']
    for key,r in x.get('consults',{}).items():
        if (r.get('story') or not r.get('answered') or r.get('denied') or r.get('cancelled')
                or r.get('scope')!=x['autonomy']['scope'] or not r.get('recipient_ref')
                or pins.get(r.get('member'))!=r['recipient_ref'] or r.get('channel')!=ch['id']
                or r.get('po_ref')!=ch['reference']):continue
        text=r.get('reply') or ''
        hits=list(pattern.finditer(text))
        for i,hit in enumerate(hits):
            sid=hit[1]
            if sum(h[1]==sid for h in hits)!=1:continue
            end=hits[i+1].start() if i+1<len(hits) else len(text)
            part=text[hit.start():end].strip()
            if len(part)<=len(sid)+6:continue
            prefix=text[:hits[0].start()].strip()
            add('result/'+key+'/'+sid,r['answered'],'member',prefix[:155]+' '+part,sid)


def party(state,b,s,kind):
    import programme_v3 as v
    members,support,_=v.coordination.roster_context(state,b)
    if kind=='owner':return s['owner'] if s['owner'] in members else None
    def qa(role):return re.search(r'(?i)quality|\bqa\b|review|test',role or '')
    assigned={r['member'] for r in support if r['story']==s['id'] and qa(r.get('role'))}
    options=(assigned or {k for k,role in members.items() if qa(role)})-{s['owner']}
    if len(options)==1 and options<=set(members):return next(iter(options))


def valid(state,b,t,j):
    import programme_v3 as v
    s=next((s for s in b['stories'] if s['id']==j['story']),None)
    return bool(s and s['status']=='In review' and not s.get('hold') and not s.get('blocked')
        and (j['context']['kind']!='reviewer' or j['pin']!=v.pins(b).get(s['owner']))
        and j['revision']==t['revision'] and j['context']['updated']==s.get('updated')
        and j['member']==party(state,b,s,j['context']['kind']) and j['pin']==v.pins(b).get(j['member'])
        and j['pin']!=b['execution']['channel']['reference'])


def log(s,label,detail,action='',due=''):
    record=dict(label=label,detail=detail,action=action,due=due)
    history=s.setdefault('resolution',[])
    if history and all(history[-1].get(k)==val for k,val in record.items()):return
    history.append(dict(record,at=pi.now()))
    del history[:-32]


def reset_at(now,global_limit):
    zone=timezone.utc if global_limit else now.tzinfo
    return datetime.combine(now.astimezone(zone).date()+timedelta(days=1),time(),zone).isoformat()


def conditional(b,s,j,r,rows):
    """Two independently pinned records plus an earlier explicit acceptance. No free-text inference."""
    import board_reconcile as br
    result=j.get('result')
    ctx=j['context']
    if (not isinstance(result,dict) or r.get('verdict')!='awaiting_receipt'
            or ctx['kind']!='reviewer' or not ctx['revision'] or r.get('revision')!=ctx['revision']
            or r.get('unchanged_scope') is not True or r.get('followups')!=[] or r.get('exception')
            or any(result.get(k)!=ctx[k] for k in ('story','request','revision'))
            or result.get('passed') is not True or result.get('all_met') is not True or result.get('limitations')!=[]
            or not isinstance(result.get('reference'),str) or not 4<=len(result['reference'])<=220
            or FAIL.search(' '.join(str(v) for v in (r.get('scope'),r.get('reason'),j['reply'])))
            or br.LIMIT.search(str(r.get('scope')))):return
    proof='job/'+j['ticket']
    src=rows.get(str(r.get('source')))
    if not src or not (src['story']==s['id'] or re.search(r'(?<![\w-])'+re.escape(s['id'])+r'(?![\w-])',src['text']) or s['title'].casefold() in src['text'].casefold()):return
    if FAIL.search(src['text']) or src['kind']!='po' or src['at']>j['at']:return
    if not re.search(r'(?i)\b(accepted|signed off)\b',src['text']):return
    if not re.search(r'(?i)\b(pass(ed)?|verified)\b',j['reply']):return
    review=dict(r,verdict='accepted',proof=proof)
    if br.validate(s,review,rows):return review


def step(state,b,t,s,rows,now,room,tickets,limit,global_full):
    import board_reconcile as br
    import programme_v3 as v
    from programme_manager import clean
    sid=s['id']
    today=str(now.date())
    gap=b['execution'].get('board_gaps',{}).get(sid,{})
    origin=t.get('jobs',{}).get(gap.get('ticket'),{})
    if origin.get('revision')!=t['revision'] or origin.get('pin')!=b['execution']['channel']['reference']:origin={}
    reviews=[r for r in origin.get('reviews',[]) if r.get('story')==sid]
    review=reviews[0] if len(reviews)==1 else {}
    reason=gap.get('reason','')
    if s['status']=='Blocked' or s.get('hold') or s.get('blocked'):
        if not s.get('resolution') or s['resolution'][-1]['label']!='Blocked':
            log(s,'Blocked',clean(s.get('note') or reason,230),'Await verified clearance')
        return False
    if s['status']!='In review':return False
    if gap.get('question'):
        log(s,'Decision required',gap['question'],'Await founder response')
        return False
    related={k:r for k,r in rows.items() if r['story']==sid and r['kind']=='member'
             and r['at']>=(s.get('updated') or '')}
    new=[k for k in related if k.startswith('result/') or k.startswith('job/') and
         t['jobs'].get(k[4:],{}).get('phase')==PHASE]
    if new:
        latest=max(new,key=lambda k:related[k]['at'])
        s['result_record']=dict(source=latest,at=related[latest]['at'],text=related[latest]['text'])
    else:
        s.pop('result_record',None)
    jobs=[j for j in t.get('jobs',{}).values() if j['phase']==PHASE and not j.get('cancelled')
          and j['story']==sid and valid(state,b,t,j)]
    for j in reversed(jobs):
        if not j.get('answered') or j['context']['origin']!=gap.get('ticket'):continue
        # Ignore our own receipt when comparing the immutable pre-request evidence.
        prior={k:r for k,r in rows.items() if k!='job/'+j['ticket']}
        if br.snapshot(b,[s],prior)!=j['baseline']:break
        if rows.get(str(review.get('source'))) != origin['context']['evidence'].get(str(review.get('source'))):break
        if origin.get('stale') or origin.get('cancelled') or not origin.get('processed'):break
        result=conditional(b,s,j,review,rows)
        if result:
            br.complete(b,s,result,j['ticket'])
            br.clear_routine(b,[s],j['ticket'])
            return True
        break
    kind=review.get('missing_from')
    if review.get('verdict')=='awaiting_receipt':kind='reviewer'
    if kind not in ('owner','reviewer'):
        needs=re.search(r'(?i)missing|await|pending|needs?|not (?:filed|supplied|received)|no .{0,30}result',reason)
        kind=None
        if needs and re.search(r'(?i)\bQA\b|reviewer|qualityassur',reason):kind='reviewer'
        elif needs and re.search(r'(?i)(?:owner|engineer).{0,40}(?:evidence|test result|report)',reason):kind='owner'
    if new:
        identity=authority.digest(sorted(set(related[k]['text'] for k in new)))
        if s.get('result_digest')!=identity:
            s['result_digest']=identity
            log(s,'Evidence received','Story result linked to the board.','Check scope and acceptance')
    # An owner's result is not the independent review. A checklist is not a result.
    if kind:
        requested=party(state,b,s,kind)
        def matching(key):
            if key.startswith('job/'):return t['jobs'][key[4:]].get('member')==requested
            if key.startswith(('result/','qa/')):
                return b['execution'].get('consults',{}).get(key.split('/')[1],{}).get('member')==requested
            return False
        related={k:r for k,r in related.items() if matching(k)}
        new=[k for k in related if k.startswith('job/') or re.search(r'(?i)\b(pass(?:ed)?|fail(?:ed)?|verified)\b',related[k]['text'])]
    if origin and new and all(k in origin['context']['evidence'] for k in new) and reason:
        log(s,'PO review outstanding',clean(reason,200),'Reassess on new evidence')
        return False
    if sum(j['day']==today and j['phase']==br.PHASE and sid in j.get('ids',[]) for j in t.get('jobs',{}).values())>=5 and room(b):
        log(s,'Story check limit reached','Five assessments today','Resume checks',reset_at(now,False))
        return False
    if not room(b):
        paused=limit==0
        log(s,'Checks paused' if paused else 'Daily limit reached',
            ('Result linked · ' if new else '')+('Programme allowance' if global_full else 'Sprint board allowance'),
            'Review settings' if paused else 'Resume checks', '' if paused else reset_at(now,global_full))
        return False
    if (not kind or new or not origin or origin.get('stale') or not reason or
            review.get('founder_question') or review.get('verdict') not in ('hold','awaiting_receipt')):
        return False
    member=party(state,b,s,kind)
    if not member or not v.pins(b).get(member) or (kind=='reviewer' and v.pins(b)[member]==v.pins(b).get(s['owner'])):
        log(s,'Waiting for verified '+kind,clean(reason,190),'Recheck pairing on the next cycle')
        return False
    if related and any(r['at']>=origin['answered'] for r in related.values()):return False
    if any(j.get('member')==member and j.get('story')==sid and j['day']==today and
           not j.get('answered') and not j.get('cancelled') and j['phase']!=PHASE for j in t['jobs'].values()):
        log(s,'Awaiting reply',member,'Check existing request')
        return True
    if any(r.get('member')==member and not r.get('answered') and not r.get('denied')
           and r.get('at','')[:10]==today and r.get('story') in (None,sid) for r in b['execution'].get('consults',{}).values()):
        return True
    rev=clean(review.get('revision'),100) if isinstance(review.get('revision'),str) else ''
    prior=[j for j in jobs if j['member']==member and j['context']['revision']==rev]
    if prior and prior[-1].get('answered'):
        log(s,'Evidence reply received',clean(prior[-1]['reply'],170),'PO assessment')
        return False
    if prior and prior[-1]['day']!=today and len({j['day'] for j in prior})>=2:
        log(s,'Reply overdue','Two days without a verified result','Ask the PO to check the handover')
        return False
    if origin.get('after',{}).get(sid) and origin['after'][sid]!=br.snapshot(b,[s],rows):
        return False
    attempts=[j for j in t.get('jobs',{}).values() if j['phase']==PHASE and j['day']==today
              and j.get('story')==sid and j['revision']==t['revision'] and j['member']==member
              and j['context']['revision']==rev and j['context']['updated']==s.get('updated')]
    if attempts:
        last=attempts[-1]
        due=datetime.fromisoformat(last['at'])+timedelta(minutes=15*2**(len(attempts)-1))
        if len(attempts)>=3:
            log(s,'Reply overdue',member,'Recheck delivery',reset_at(now,False))
            return True
        if now<due:
            log(s,'Awaiting '+kind,member,'Recheck delivery',due.isoformat())
            return True
        last['cancelled']=True
        last['superseded']=True
    request=authority.digest([b['team'],b['id'],sid,t['revision'],s.get('updated'),member,rev,today,len(attempts)])[:24]
    ctx=dict(story=sid,request=request,kind=kind,revision=rev,updated=s.get('updated'),origin=gap['ticket'])
    ticket=v.enqueue(state,b,today,PHASE,'result/'+request,story=sid,member=member,context=ctx)
    if ticket:
        t['jobs'][ticket].update(at=now.astimezone(timezone.utc).isoformat(),ticket=ticket,baseline=br.snapshot(b,[s],rows))
        tickets.append(ticket)
        log(s,'Requested '+kind+' evidence',v.coordination.roster_context(state,b)[0][member],'Recheck delivery',
            (now+timedelta(minutes=15*2**len(attempts))).isoformat())
    return True
