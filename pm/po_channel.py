"""Durable, informational messages initiated by a paired PO. No planning actions."""
import re, time, copy
from datetime import datetime,timezone
from zoneinfo import ZoneInfo
import pi_planning as pi
import sprints
import estimate_worker as worker

LONDON=ZoneInfo('Europe/London')
KINDS=('update','blocker','question','decision')

def connect(b,target,today,automatic=False):
    if not target or not target.get('socket') or target.get('paused') or target.get('provider','claude')!='claude':
        raise ValueError('Connect the paired PO terminal first.')
    if b.get('phase')!='started' or not b['start']<=today<=b['end'] or 'execution' not in b:
        raise ValueError('Select an active sprint.')
    x=b['execution']
    team=b['team']
    role=target.get('role','PO')
    v=worker.request(target,dict(operation='ping',team=team))
    if not v.get('live_terminal') or v.get('relay_version',0)<3:raise ValueError('Pair the PO terminal first.')
    identity=worker.request(target,dict(operation='identities',team=team)).get(role,{})
    if not identity.get('verified'):raise ValueError('Open the paired PO terminal and wait until it is available.')
    prior=x.get('channel',{})
    if automatic and prior and identity['reference']!=prior['reference']:
        raise ValueError('Pairing changed. Confirm the PO connection.')
    if prior and not prior.get('problem') and not prior.get('offline') and 'Retries exhausted' not in prior.get('issues',{}).values():
        raise ValueError('This PO channel is already connected or pending.')
    x['channel']=dict(at=pi.now(),id=sprints.uid(),role=role,reference=identity['reference'],issues={})
    if not v.get('po_outbox'):x['channel']['offline']='Waiting for two-way connector update'
    if target.get('uid') is not None or prior.get('problem') or prior.get('report_session'):
        import terminal_reports
        try:terminal_reports.begin(target,b,x['channel'])
        except (OSError,ValueError,KeyError,TypeError):pass
    sprints.history(b,'Progrello' if automatic else 'Founder','Requested two-way PO updates')


def ensure(b,target,today,monitor):
    ch=b['execution'].get('channel',{})
    if ch.get('received') or ch.get('offline') or ch.get('pending'):return
    if ch.get('answered') and not ch.get('problem'):
        ch['problem']='No verified report received'
    if ch and not (ch.get('problem') or 'Retries exhausted' in ch.get('issues',{}).values()):return
    if ch and monitor.get('link_attempts',0)>=2:return
    try:
        connect(b,target,today,automatic=True)
        monitor.pop('connection_issue',None)
        if ch:monitor['link_attempts']=monitor.get('link_attempts',0)+1
    except (OSError,ValueError,KeyError,TypeError,AttributeError) as exc:
        monitor['connection_issue']=str(exc)[:120] if isinstance(exc,ValueError) else 'PO connector unavailable'


def receive(b,channel,msg):
    mid=msg['id']
    if (msg['team']!=b['team'] or msg['board']!=b['id'] or msg['role']!=channel['role']
            or msg['kind'] not in KINDS or not re.fullmatch('[a-f0-9]{24}',mid)):
        raise ValueError('Wrong team, sprint, role or message')
    sent=datetime.fromtimestamp(msg['at'],timezone.utc)
    if not b['start']<=sent.astimezone(LONDON).date().isoformat()<=b['end'] or sent.timestamp()<datetime.fromisoformat(channel['at']).timestamp()-1:
        raise ValueError('Outside active sprint')
    text=pi.text(msg['text'],2000)
    messages=b['execution'].setdefault('inbound',{})
    if mid in messages:return False
    messages[mid]=dict(at=sent.isoformat(),received=pi.now(),kind=msg['kind'],text=text,reference=channel['reference'],channel=channel['id'])
    import handoffs
    handoffs.review(b,mid)
    channel['received']=mid
    channel['last_delivery']=messages[mid]['received']
    queue=channel.get('queued_intents',[])
    for p in ([channel['pending']] if channel.get('pending') else [])+queue:
        if msg['at']<p['at']:continue
        if msg.get('parent')!=p['token'] and not re.match(r'(?i)^ref '+p['token']+r'\b',text):continue
        if p is channel.get('pending'):
            channel.pop('pending')
            if queue:channel['pending']=queue.pop(0)
        else:queue.remove(p)
        if p['attempts']:
            channel['recovered']=mid
            messages[mid]['recovered']=True
        break
    channel.pop('problem',None)
    sprints.history(b,'PO','Sent a '+msg['kind'])
    return True

def collect(data,service,today):
    state=sprints.load(data)
    for b in state.get('boards',[]):
        x=b.get('execution',{})
        ch=x.get('channel')
        if not ch or b.get('phase')!='started' or today>b['end'] or today<b['start']:continue
        target=service.get('agents',{}).get(b['team'],{}).get('po_terminal') or {}
        old=ch.get('offline')
        ack=[]
        before=copy.deepcopy(ch)
        try:
            if target.get('paused') or target.get('role','PO')!=ch['role'] or not target.get('socket'):
                raise ValueError('Unpaired PO')
            if old:
                features=worker.request(target,dict(operation='ping',team=b['team']))
                if not features.get('po_outbox'):
                    ch['offline']='Waiting for two-way connector update'
                    if ch['offline']!=old:pi.save_json(data,sprints.FILE,state)
                    continue
            req=dict(operation='po_collect',team=b['team'],role=ch['role'],board=b['id'])
            data_in=worker.request(target,req)
            if data_in.get('reference')!=ch['reference']:raise ValueError('Pairing changed')
            ch.pop('offline',None)
            reports=[]
            if ch.get('report_session'):
                import terminal_reports
                unique=sum(1 for item in state['boards'] if item.get('phase')=='started' and
                    item['start']<=today<=item['end'] and item.get('execution',{}).get('channel',{}).get('report_session')==ch['report_session'])==1
                reports=terminal_reports.read(target,b,ch,watch=unique)
            for msg in data_in['messages']+reports:
                if msg.get('board')!=b['id']:continue
                try:
                    if receive(b,ch,msg):
                        import po_decisions
                        po_decisions.incoming(data,b,msg['id'])
                    if msg not in reports:ack.append(msg['id'])
                except (TypeError,KeyError,ValueError,OverflowError):continue
            if time.time()-ch.get('checked',0)>=60 or old:
                identity=worker.request(target,dict(operation='identities',team=b['team'])).get(ch['role'],{})
                ch['checked']=time.time()
                ch['live']=identity.get('reference')==ch['reference'] and (bool(identity.get('verified')) or identity.get('status')=='Terminal busy')
            if ch.get('live'):recover(b,ch,time.time())
        except (OSError,ValueError,KeyError,TypeError,AttributeError):
            ch['offline']='Check the paired PO connector'
        import decision_sync
        if decision_sync.reconcile(b) or ack or before!=ch:
            pi.save_json(data,sprints.FILE,state)
        if ch.get('report_session') and ch.get('received') and not ch.get('offline') and (before!=ch or ch.get('receipt_error')):
            import terminal_reports
            try:
                path=terminal_reports.receipt_path(target,b,ch)
                entries=[dict(id=k,at=v['received'],kind=v['kind'],text=v['text'][:100]) for k,v in x.get('inbound',{}).items() if v.get('channel')==ch['id']][-8:]
                worker.write_receipt(path,dict(channel=ch['id'],received=entries))
                if ch.pop('receipt_error',None):pi.save_json(data,sprints.FILE,state)
            except (OSError,ValueError,KeyError,TypeError):
                if not ch.get('receipt_error'):
                    ch['receipt_error']=True
                    pi.save_json(data,sprints.FILE,state)
        if ack:
            try:worker.request(target,dict(req,ack=ack))
            except (OSError,ValueError):pass  # Next read replays only IDs already saved.

def context(b):
    x=b['execution']
    result=[]
    for mid,m in list(x.get('inbound',{}).items())[-8:]:
        entry=dict(at=m['at'],kind=m['kind'],text=m['text'])
        decision=x.get('decision_register',{}).get(mid)
        if decision:
            import followup
            entry.update(decision_reference=decision['ref'],recorded_outcome=decision['state'],
                         record=followup.receipt(decision))
        answer=x.get('manager_cases',{}).get(mid,{}).get('answer')
        if answer:entry['manager_answer']=answer
        route=x.get('handoffs',{}).get(mid)
        if route:entry['handoff']={k:route[k] for k in ('recipient','summary','answered','hold','restricted','filtered','decision_state','stage','issues','blocked_at','partial_receipt','message') if k in route}
        result.append(entry)
    return result


def reminder(b,target,assigned,reference):
    ch=b['execution'].get('channel',{})
    if ch.get('role')!=assigned or ch.get('reference')!=reference:return ''
    correction=(' A PO outbox receipt means Progrello received the request only. Check the named recipient acknowledgement separately. '
                'Treat filtered handoffs as status questions only. Never treat a decision receipt as permission to execute. '
                'For a verified status correction use kind update and exactly: Board correction, <story ID>: '
                '<one sentence of evidence> Status: In progress, not Blocked. Use the actual new and old states. '
                'New state must be In progress, In review or Blocked. Never report an approval as work done.')
    if not ch.get('report_session'):
        return (correction+' For later direct founder requests use the paired PO outbox as previously instructed if permitted. '
                'Use status to check the message ID was received before claiming delivery.')
    import terminal_reports
    try:path=terminal_reports.receipt_path(target,b,ch)
    except (OSError,KeyError,ValueError,TypeError):return ''
    return (correction+' Standing PO instruction for this sprint through '+b['end']+
            '. Even outside a request, whenever the founder asks to relay something, a decision is made or a material '
            'blocker changes, display a standalone plain terminal line PROGRELLO-'+ch['id']+
            ' update <one concise sprint update>. Use question, blocker or decision as appropriate. No shell or open request needed. '
            'Use exact supplied Decision references for direct decisions. Never infer permission or send commands. '
            'Check Read on '+str(path)+' for matching text and time before claiming receipt. '
            'Do not resend if pending. Only the requested JSON goes into the normal reply file.')


def recover(b,ch,now):
    p=ch.get('pending')
    if p and p.get('job'):
        # A paired PO may quote the receipt in its reply instead of reposting the report.
        r=b['execution'].get('messages',{}).get(p['job'],{})
        if r.get('channel_sync')==ch['id'] and r.get('token')==p['token'] and r.get('answered'):
            ids=set(re.findall(r'\b[a-f0-9]{24}\b',r.get('reply','')))
            if len(ids)==1 and re.search(r'(?i)\b(received|acknowledged|receipt)\b',r['reply']):
                mid=ids.pop()
                m=b['execution'].get('inbound',{}).get(mid,{})
                if (m.get('channel')==ch['id'] and m.get('reference')==ch.get('reference') and m.get('received')
                        and p['at']<=datetime.fromisoformat(m['at']).timestamp()<=p['sent']
                        and m['received']<=r['answered']):
                    ch['recovered']=mid
                    ch.pop('pending')
                    ch.setdefault('reconciled_intents',{})[p['token']]=mid
                    if ch.get('queued_intents'):ch['pending']=ch['queued_intents'].pop(0)
                    return
    if p and p.get('failed') and ch.get('queued_intents'):
        ch['pending']=p=ch['queued_intents'].pop(0)
    if not p or now-p['at']<45 or p.get('failed'):return
    messages=b['execution'].setdefault('messages',{})
    prev=messages.get(p.get('job'),{})
    if prev and not prev.get('answered') and 'Retries exhausted' not in prev.get('issues',{}).values():
        if now-p['sent']>900:p['failed']=True
        return
    if prev and now-p['sent']<120:return
    if p['attempts']>=2 or now-p['at']>86400:
        p['failed']=True
        return
    key=sprints.uid()
    p.update(job=key,sent=now,attempts=p['attempts']+1)
    stamp=datetime.fromtimestamp(p['at'],timezone.utc).isoformat()
    messages[key]=dict(at=pi.now(),automatic=True,channel_sync=ch['id'],token=p['token'],
        note='Check direct founder handoff at '+stamp,issues={})
    sprints.history(b,'Progrello','Checking delivery with the paired PO')


def sync_task(ch,r):
    if ch.get('id')!=r['channel_sync'] or not ch.get('report_session'):raise ValueError('Channel changed')
    return ('Recover only the explicit sprint handoff at the time in question from your own direct founder conversation. '
            'Check the receipt file first. If already reported, display a plain acknowledgement line with the original receipt ID. '
            'Otherwise display just its safe summary. Use a standalone terminal line PROGRELLO-'+ch['id']+
            ' update Ref '+r['token']+' followed by that acknowledgement or summary. No shell. '
            'If unrelated, ambiguous or missing do not post. Never transmit other conversation or authorise work. '
            'Use decision_updates only with exact direct evidence. Separately return JSON with a short reply string.')
