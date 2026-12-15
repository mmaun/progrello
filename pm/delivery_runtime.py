"""Durable request/reply boundary. Only the dispatcher commits business state."""
import json,hashlib,threading
import a2a_http
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
import estimate_worker as worker
import pi_planning as pi

def request_id(team,event,attempt):
    return hashlib.sha256(json.dumps([team,event,attempt]).encode()).hexdigest()

def path_for(root,key):
    return Path(root)/'tasks'/(key+'.json')

def acknowledged(root,key):
    return bool(key and path_for(root,key).is_file())

# Legacy daemons can only answer one request at a time, including capability checks.
transport_locks=[threading.Lock() for _ in range(127)]

def run(root,key,fn,target,job):
    path=path_for(root,key)
    if path.exists():return json.loads(path.read_text())['answer']
    if target.get('provider')=='a2a':
        answer=a2a_http.invoke(target,job,key)
    elif 'member' in job and 'socket' in target:
        with transport_locks[hash(target['socket'])%len(transport_locks)]:
            info=worker.request(target,dict(operation='ping',team=job['team']))
            modern=info.get('a2a')=='0.3.0' and info.get('parallel')
            if target.get('provider','claude')=='claude' and (not modern or not info.get('live_terminal')
                    or info.get('relay_version',0)<3 or job.get('operation') not in ('terminal','delivery')):
                raise ValueError('Verified interactive connector required')
            if job.get('kind')=='local_work' and (info.get('relay_version',0)<4 or not info.get('local_work')):
                raise ValueError('Local work connector update required')
            if not modern:answer=fn(target,job)
        if modern:
            req=worker.envelope(job,key)
            response=worker.request(target,req)
            answer=worker.unwrap(response,job,key)
    else:answer=fn(target,job)
    if not isinstance(answer,dict):raise ValueError('Expected structured agent response')
    pi.save_json(path.parent,path.name,dict(at=pi.now(),answer=answer))
    return answer

def submit(pool,root,key,fn,target,payload):
    if not isinstance(pool,ThreadPoolExecutor):return pool.submit(fn,target,payload)
    root=Path(root)
    path=path_for(root,key)
    path.parent.mkdir(mode=0o700,parents=True,exist_ok=True)
    return pool.submit(run,root,key,fn,target,payload)
