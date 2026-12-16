"""Recover active sprint work without granting permissions or replaying side effects."""
import json
import re
from datetime import datetime
import autonomy
import decision_sync
import delivery_runtime as delivery
import pi_planning as pi
import sprints


def words(value):
    return re.findall(r'[a-z0-9]+',value.casefold())


def reconcile(b,today):
    x=b['execution']
    a=x.get('autonomy',{})
    cycle=a.get('cycles',{}).get(a.get('current'),{})
    if cycle.get('phase') in ('local_work','auto_review'):return False
    changed=False
    for mid,m in decision_sync.verified(b).items():
        if m.get('kind')!='update' or mid in x.get('board_receipts',{}):continue
        # Require an explicit, single, exact story reference and status. No fuzzy matches.
        match=re.fullmatch(r'Board correction[, :] +([^:\n]+): (.+?) Status: (In progress|In review|Blocked)(?:, not (Blocked|In progress|In review|To do))?\.?',m['text'],re.I)
        if not match:continue
        title,note,status,old=match.groups()
        rows=[s for s in b['stories'] if words(title) in (words(s['title']),words(s['id']))]
        if len(rows)!=1 or len(note)<15 or len(note)>940:continue
        s=rows[0]
        if s['status'] not in ('To do','In progress','In review','Blocked') or not s.get('owner'):continue
        if old and old.lower()!=s['status'].lower():continue
        if not s.get('start') or not s['start']<=today<=s['end']:continue
        try:
            if datetime.fromisoformat(m['at'])<=datetime.fromisoformat(s.get('updated') or b['started']):continue
        except (ValueError,TypeError):continue
        target=status.capitalize()
        if target==s['status'] or (s['status']=='Blocked' and not old):continue
        if any(re.search(r'\b'+re.escape(key)+r'\b',note,re.I) for key in ('Status:', 'approve this','execute','run this')):continue
        sprints.progress(b,dict(story=s['id'],status=target,note='PO · '+note),'PO')
        x.setdefault('board_receipts',{})[mid]=dict(story=s['id'],at=pi.now(),status=target)
        changed=True
    return changed


def approvals(b):
    # An earlier, uniquely matched approval is evidence of local scope only.
    # Never reissue an authority token or infer completion from a PO message.
    x=b['execution']
    changed=False
    for key,c in x.get('autonomy',{}).get('cycles',{}).items():
        mid=c.get('request')
        if not mid or c.get('po_mapping') or len(c.get('eligible',[]))!=1:continue
        if mid not in decision_sync.verified(b) or c.get('channel')!=x['channel']['id']:continue
        if c.get('po')!=x['channel']['reference']:continue
        s=next((s for s in b['stories'] if s['id']==c['eligible'][0]),None)
        if not s or not c.get('targets',{}).get(s.get('owner')):continue
        label='Approved local preparation only · '+s['owner']+' · '+s['title']
        if not any(e.get('time')==c['at'] and e.get('actor')=='Founder' and e.get('event')==label for e in b['activity']):continue
        reg=decision_sync.record(x,mid)
        if reg.get('state') in ('declined','obsolete') or reg.get('local_receipt') or not reg:continue
        reg['local_receipt']=dict(at=c['at'],story=s['id'],owner=s['owner'],cycle=key)
        changed=True
        if reg.get('state')=='open':
            decision_sync.append(b,mid,'partial','Founder','local-'+key,c['at'],
                'Local preparation approved. Publication and environment changes remain separate.')
    return changed


def restore_submission(b,event,record,root,today):
    if event['kind']!='local_work' or not record.get('exhausted'):return False
    a=b['execution']['autonomy']
    if not a.get('enabled') or not autonomy.valid(b,today) or a['scope']!=autonomy.fingerprint(b):return False
    if event['id']!=b['id']:return False
    try:cycle=autonomy.record(b,event)
    except (ValueError,KeyError,IndexError):return False
    if cycle['date']!=today or cycle['signature']!=autonomy.inputs(b,today):return False
    eid=':'.join([event['kind'],event['id'],event['version'],event['story']])
    for attempt in reversed(range(min(record.get('attempts',0),8))):
        key=delivery.request_id(b['team'],eid,attempt)
        path=delivery.path_for(root,key)
        if not path.is_file() or path.is_symlink():continue
        try:
            reply=json.loads(path.read_text())['answer']
            if reply.get('story')!=event['story'] or not isinstance(reply.get('summary'),str):continue
            autonomy.accept(b,event,reply,today)
        except (OSError,ValueError,TypeError,KeyError,AttributeError):continue
        cycle['results'][event['story']]['recovered']=key
        sprints.history(b,'Progrello','Recovered saved submission for PO review · '+event['member'])
        return True
    return False


def isolate(b,event,cycle,record):
    """Quarantine a failed assignment. Retry planning, never reissue ambiguous work."""
    x=b['execution']
    kind=event['kind']
    if cycle.get('portfolio_for'):return False
    if cycle.get('isolated') and kind not in ('local_work','auto_review'):return False
    if kind not in ('auto_plan','local_work','auto_review','sprint_chat','peer_review'):return False
    a=x.get('autonomy',{})
    if not a.get('enabled'):return False
    key=':'.join([kind,event['version'],event.get('story','')])
    failures=x.setdefault('delivery_holds',{})
    if key in failures:return False
    reason=record.get('problem') or 'No verified delivery'
    failures[key]=dict(at=pi.now(),member=event.get('member','PO'),reason=reason,kind=kind,story=event.get('story'))
    if kind in ('sprint_chat','peer_review'):
        cycle['isolated']=True
    elif kind=='auto_plan':
        cycle.update(phase='waiting',isolated=True,summary='PO coordination interrupted. '+reason)
        if not cycle.get('request'):
            x.setdefault('monitor',{}).update(diagnosis=reason+' · PO coordination paused')
        else:a['refresh']=True
    else:
        sid=event['story']
        cycle['queue']=[q for q in cycle['queue'] if q['id']!=sid]
        a.setdefault('quarantined',{})[sid]=dict(at=pi.now(),reason=reason,event=key)
        if not cycle['queue']:
            cycle['phase']='waiting'
            a['refresh']=True
        elif kind=='auto_review':
            cycle['phase']='auto_review' if cycle.get('parallel') else 'waiting'
            if not cycle.get('parallel'):a['refresh']=True
    sprints.history(b,'Progrello','Delivery held · '+failures[key]['member']+' · '+reason)
    return True


def late_review(board,event,record,config,today,now):
    """Collect a delayed read-only reply for an unchanged active assignment."""
    if (event['kind']!='local_work' or record.get('problem')!='Awaiting terminal reply'
            or now<record.get('check_reply',0)):return False
    a=board['execution']['autonomy']
    if not a.get('enabled') or not autonomy.valid(board,today) or a['scope']!=autonomy.fingerprint(board):return False
    if event['id']!=board['id'] or event['version']!=a['current']:return False
    c=a['cycles'][a['current']]
    if c['signature']!=autonomy.inputs(board,today) or c['date']!=today:return False
    if not any(i['mode']=='inspect' and i['owner']==event['member'] and i['id']==event['story'] for i in c['queue']):return False
    target=config.get('engineering',{}).get('members',{}).get(event['member'],{})
    if not target.get('socket') or target.get('paused'):return False
    record['check_reply']=now+60
    import estimate_worker as worker
    try:
        team=board['team']
        if worker.request(target,dict(operation='ping',team=team)).get('relay_version',0)<7:return False
        ref=worker.request(target,dict(operation='identities',team=team))[event['member']]
        if not ref.get('verified') or (c.get('request') and c['targets'][event['member']]!=ref['reference']):return False
        eid=':'.join([event['kind'],event['id'],event['version'],event['story']])
        r=worker.request(target,dict(operation='collect_review',team=team,board=board['id'],
            member=event['member'],round_id=eid,bound_id=ref['reference']))
        if r.get('status')!='received':return False
        answer=r['answer']
        if answer.get('story')!=event['story']:return False
        autonomy.accept(board,event,answer,today)
        c['results'][event['story']]['late_review']=True
        return True
    except (OSError,ValueError,KeyError,TypeError,AttributeError,IndexError):return False


def recover_held(board,config,today,now,checks):
    """Route a delayed, verified inspection to PO review after retries have stopped."""
    x=board.get('execution',{})
    a=x.get('autonomy',{})
    active=a.get('cycles',{}).get(a.get('current'),{})
    if (not a.get('enabled') or active.get('phase')!='waiting' or active.get('queue')
            or any(active.get(k) for k in ('decision','request','hold_replan'))
            or not a.get('quarantined') or a.get('refresh') or not autonomy.valid(board,today)
            or a['scope']!=autonomy.fingerprint(board)):return False
    for sid,hold in list(a['quarantined'].items()):
        key=hold.get('event','')
        log=x.get('delivery_holds',{}).get(key,{})
        if (log.get('kind')!='local_work' or log.get('story')!=sid
                or hold.get('reason')!='Awaiting terminal reply'):continue
        version=key.split(':')[1]
        old=a['cycles'].get(version,{})
        if (old.get('date')!=today or old.get('request') or old.get('results')
                or old.get('inspection_context')!=autonomy.inspection_context(board,today,[dict(id=sid)])):continue
        member=log['member']
        if not any(s['id']==sid and s.get('owner')==member and autonomy.candidate(s,today) for s in board['stories']):continue
        token=(board['team'],board['id'],key)
        if now<checks.get(token,0):continue
        checks[token]=now+300
        import copy
        staged=copy.deepcopy(board)
        work=staged['execution']['autonomy']
        work['current']=version
        cycle=work['cycles'][version]
        cycle.update(phase='local_work',signature=autonomy.inputs(board,today),
            queue=[dict(id=sid,owner=member,mode='inspect',ready=True,
                instruction='Review existing evidence only. No new work.',prerequisites='Saved inspection reply')])
        event=dict(id=board['id'],kind='local_work',version=version,member=member,story=sid)
        if not late_review(staged,event,dict(problem=hold['reason']),config,today,now):continue
        if cycle['phase']!='auto_review':continue
        # Preserve the original failed attempt and use a new ID only for PO review.
        new=sprints.uid()
        cycle.update(at=pi.now(),recovered_from=version)
        a['cycles'][new]=cycle
        a['current']=new
        del a['quarantined'][sid]
        log['recovered']=pi.now()
        sprints.history(board,'Progrello','Received delayed inspection for PO review · '+member)
        return True
    return False
