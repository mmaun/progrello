"""Explicit PO status lines from a pinned same-account team host. No shell or tool calls."""
import hashlib
import json
import os
from pathlib import Path
import re
from datetime import datetime


def host(target,team,role):
    uid=os.getuid()
    match=re.fullmatch(fr'/tmp/progrello-team-{uid}-{uid}-([\w-]+)/host.sock',target['socket'])
    if not match or target.get('uid')!=uid:raise ValueError('Different host')
    folder=Path.home()/'.progrello-teams'/str(uid)/match[1]
    config=folder/'connections.json'
    for p in (folder,config):
        if p.is_symlink() or p.stat().st_uid!=uid or p.stat().st_mode & 0o077:raise ValueError('Private host required')
    cfg=json.loads(config.read_text())
    if cfg['socket']!=target['socket']:raise ValueError('Host changed')
    return folder,cfg['teams'][team][role]


def recent_work(target,team,event,round_id,now):
    # Check timestamps only, never read draft contents or follow links.
    try:
        folder,bot=host(target,team,event['member'])
        key=[team,event['id'],round_id,bot['peer'],bot['session']]
        path=folder/'receipts'/('live-'+hashlib.sha256(json.dumps(key).encode()).hexdigest())/'work'
        if path.resolve()!=path or path.stat().st_uid!=os.getuid() or path.stat().st_mode & 0o077:return False
        for i,f in enumerate(path.glob('**/*')):
            if i>=200:break
            if not f.is_symlink() and f.is_file() and 0<=now-f.stat().st_mtime<300 and f.stat().st_size:
                return True
    except (ValueError,KeyError,OSError,TypeError,RuntimeError):pass
    return False


def source(target,team,channel):
    uid=os.getuid()
    _,bot=host(target,team,channel['role'])
    sid=bot['session']
    if not re.fullmatch('[0-9a-f-]{36}',sid) or sid[:8]!=channel['reference']:raise ValueError('Session changed')
    projects=Path.home()/'.claude/projects'
    files=list(projects.glob('*/'+sid+'.jsonl'))
    if len(files)!=1:raise ValueError('Session evidence unavailable')
    p=files[0]
    if p.is_symlink() or not p.resolve().is_relative_to(projects.resolve()) or p.stat().st_uid!=uid:
        raise ValueError('Unsafe evidence')
    return p,bot


def begin(target,b,ch):
    p,bot=source(target,b['team'],ch)
    ch.update(report_session=bot['session'],offset=p.stat().st_size)


def instruction(ch):
    return ('Reporting only. No shell. For proactive updates for this sprint, display a single plain text line '
        'in this terminal in the exact format PROGRELLO-'+ch['id']+' update <one short sentence>. '
        'Use blocker, question or decision instead of update where appropriate. Only these explicitly marked '
        'lines are reported to the dashboard. Never include secrets, commands or approvals. '
        'Now display one such line about actual progress, without markdown. Separately write the requested '
        'reply JSON {"receipt":"reported"} or {"problem":"reason"} using the normal reply protocol.')


def receipt_path(target,b,ch):
    folder,bot=host(target,b['team'],ch['role'])
    directory=folder/'receipts'
    if (bot['session']!=ch['report_session'] or not re.fullmatch('[a-f0-9]{12}',ch['id'])
            or directory.resolve()!=directory or directory.stat().st_uid!=os.getuid()
            or directory.stat().st_mode & 0o077):raise ValueError('Private receipt folder required')
    return directory/('reports-'+ch['id']+'.json')


def remember(row,ch,stamp):
    # Retain only the request time and a deduplication key, never transcript text.
    text=row['message']['content']
    if (not isinstance(text,str) or len(text)>500 or '\n' in text or row.get('isMeta')
            or row.get('isCompactSummary') or row['message']['role']!='user'):return
    if not re.match(r"(?i)^(?:(?:please|just|can you|could you|ok)\s+)*(?:(?:send|relay|forward|pass|post|tell|inform|notify|update|share)\b.{0,150}\bprogrello\b|(?:i\s+)?(?:approve|decline|reject)(?:d)?\b)",text.strip()):return
    token=hashlib.sha256((ch['id']+row['uuid']).encode()).hexdigest()[:12]
    if token in ch.get('seen_intents',[]) or token==ch.get('last_intent') or stamp<datetime.fromisoformat(ch['at']).timestamp():return
    item=dict(token=token,at=stamp,attempts=0)
    ch['last_intent']=token
    ch['seen_intents']=(ch.get('seen_intents',[])+[token])[-128:]
    if ch.get('pending') and not ch['pending'].get('failed'):
        ch.setdefault('queued_intents',[]).append(item)
    else:ch['pending']=item


def read(target,b,ch,watch=False):
    p,bot=source(target,b['team'],ch)
    if bot['session']!=ch['report_session']:raise ValueError('Pairing changed')
    marker='PROGRELLO-'+ch['id']+' '
    data=[]
    with p.open('rb') as f:
        if f.seek(0,2)<ch['offset']:raise ValueError('Session log changed')
        f.seek(ch['offset'])
        for i in range(500):
            line=f.readline(4_000_000)
            if not line or not line.endswith(b'\n'):break
            ch['offset']=f.tell()
            if marker.encode() not in line and not (watch and b'\"user\"' in line):continue
            try:
                row=json.loads(line)
                if row.get('isSidechain') or row['sessionId']!=bot['session'] or row.get('cwd')!=bot['cwd']:continue
                stamp=datetime.fromisoformat(row['timestamp']).timestamp()
                if watch and row.get('type')=='user':
                    remember(row,ch,stamp)
                    continue
                if row.get('type')!='assistant' or row['message']['role']!='assistant':continue
                for part in row['message']['content']:
                    if part.get('type')!='text':continue
                    for text in part['text'].splitlines():
                        if not text.startswith(marker):continue
                        kind,_,body=text[len(marker):].partition(' ')
                        if kind not in ('update','blocker','question','decision') or not 0<len(body.strip())<=2000:continue
                        mid=hashlib.sha256((ch['id']+row['uuid']+text).encode()).hexdigest()[:24]
                        parent=hashlib.sha256((ch['id']+str(row.get('parentUuid'))).encode()).hexdigest()[:12]
                        data.append(dict(team=b['team'],board=b['id'],role=ch['role'],kind=kind,text=body,at=stamp,id=mid,parent=parent))
            except (TypeError,KeyError,ValueError,AttributeError):continue
    return data


def replay(target,b,ch,when):
    """Recover a specific missed direct request without rewinding the normal reader."""
    import time
    stamp=datetime.fromisoformat(when).timestamp()
    if not 0<=time.time()-stamp<=86400 or ch.get('pending'):raise ValueError('Choose a recent missed request.')
    path,bot=source(target,b['team'],ch)
    if bot['session']!=ch['report_session']:raise ValueError('Pairing changed')
    with path.open('rb') as f:
        f.seek(max(0,ch['offset']-16_000_000))
        while f.tell()<ch['offset']:
            raw=f.readline(4_000_000)
            if not raw:break
            if b'"user"' not in raw:continue
            try:
                row=json.loads(raw)
                if (row.get('type')!='user' or row.get('isSidechain') or row['sessionId']!=bot['session']
                        or row.get('cwd')!=bot['cwd']):continue
                at=datetime.fromisoformat(row['timestamp']).timestamp()
                if int(at)==int(stamp):
                    remember(row,ch,at)
                    if ch.get('pending'):return
            except (KeyError,ValueError,TypeError,AttributeError):continue
    raise ValueError('No matching explicit PO handoff.')
