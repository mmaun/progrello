"""Durable, informational messages initiated by a paired PO. No planning actions."""
import re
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
    if prior.get('problem') or prior.get('report_session'):
        import terminal_reports
        try:terminal_reports.begin(target,b,x['channel'])
        except (OSError,ValueError,KeyError,TypeError):pass
    sprints.history(b,'Progrello' if automatic else 'Founder','Requested two-way PO updates')


def ensure(b,target,today,monitor):
    ch=b['execution'].get('channel',{})
    if ch.get('received') or ch.get('offline'):return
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
        before=ch.get('offset')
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
                reports=terminal_reports.read(target,b,ch)
            for msg in data_in['messages']+reports:
                if msg.get('board')!=b['id']:continue
                try:
                    if receive(b,ch,msg):
                        import po_decisions
                        po_decisions.incoming(data,b,msg['id'])
                    if msg not in reports:ack.append(msg['id'])
                except (TypeError,KeyError,ValueError,OverflowError):continue
        except (OSError,ValueError,KeyError,TypeError,AttributeError):
            ch['offline']='Check the paired PO connector'
        import decision_sync
        if decision_sync.reconcile(b) or ack or before!=ch.get('offset') or old!=ch.get('offline'):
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
        if decision:entry.update(decision_reference=decision['ref'],recorded_outcome=decision['state'])
        route=x.get('handoffs',{}).get(mid)
        if route:entry['handoff']={k:route[k] for k in ('recipient','summary','answered','hold','restricted') if k in route}
        result.append(entry)
    return result
