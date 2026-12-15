"""Local A2A 0.3 client. Endpoints are operator-registered and never chosen by model output."""
import http.client,json,time
from urllib.parse import urlsplit

def exchange(target,body=None):
    url=urlsplit(target['endpoint'])
    if (url.scheme!='http' or url.hostname!='127.0.0.1' or not url.port or url.username
            or url.password or url.query or url.fragment):
        raise ValueError('Expected a pinned loopback endpoint')
    conn=http.client.HTTPConnection('127.0.0.1',url.port,timeout=75)
    headers={'Content-Type':'application/json','Accept':'application/json'}
    if target.get('bearer'):headers['Authorization']='Bearer '+target['bearer']
    try:
        if body is None:conn.request('GET','/.well-known/agent-card.json',headers=headers)
        else:conn.request('POST',url.path or '/',json.dumps(body).encode(),headers)
        res=conn.getresponse()
        if res.status!=200:raise ValueError('Agent unavailable')
        raw=res.read(500001)
        if len(raw)>500000:raise ValueError('Agent response too large')
        result=json.loads(raw)
        if not isinstance(result,dict):raise ValueError('Invalid agent response')
        if body is None:return result
        if result.get('jsonrpc')!='2.0' or result.get('id')!=body['id'] or not isinstance(result.get('result'),dict):
            raise ValueError('Unexpected A2A response')
        return result['result']
    finally:conn.close()

def discover(target):
    card=exchange(target)
    if card.get('protocolVersion')!='0.3.0' or card.get('url')!=target['endpoint']:
        raise ValueError('Unexpected agent card')
    if not any(s.get('id')==target['skill'] for s in card.get('skills',[])):
        raise ValueError('Planning skill unavailable')
    return card

def invoke(target,job,mid):
    discover(target)
    msg=dict(kind='message',role='user',messageId=mid,parts=[dict(kind='data',data=job)])
    req=dict(jsonrpc='2.0',id=mid,method='message/send',params=dict(message=msg,
        configuration=dict(blocking=True,acceptedOutputModes=['application/json'])))
    result=exchange(target,req)
    until=time.monotonic()+200
    task=result.get('id')
    while result.get('kind')=='task' and result['status']['state'] in ('submitted','working'):
        if not task or time.monotonic()>=until:raise TimeoutError('Waiting for A2A task')
        time.sleep(2)
        result=exchange(target,dict(jsonrpc='2.0',id=mid,method='tasks/get',params=dict(id=task)))
        if result.get('id')!=task:raise ValueError('Wrong task')
    if result.get('kind')=='message' and result.get('role')=='agent':parts=result['parts']
    elif result.get('kind')=='task' and result['status']['state']=='completed':
        parts=[p for a in result['artifacts'] for p in a['parts']]
    else:raise ValueError('Planning answer unavailable')
    data=[p['data'] for p in parts if p.get('kind')=='data']
    if len(data)!=1 or not isinstance(data[0],dict):raise ValueError('One structured result required')
    return data[0]
