"""Build a portable updater for an already installed per-user Progrello worker."""
import base64,sys,json
from pathlib import Path

def build(destination,live=False,pair=None):
    source=Path(__file__).with_name('estimate_worker.py').read_bytes()
    if live:source=source.replace(b'LIVE_TERMINALS = False',b'LIVE_TERMINALS = True')
    compile(source,'worker.py','exec')
    payload=base64.b64encode(source).decode()
    binding=base64.b64encode(json.dumps(pair).encode()).decode()
    dest=Path(destination)
    with dest.open('x') as f:
        f.write("""#!/bin/zsh
set -eu
/usr/bin/python3 -I - <<'PYTHON'
import os,base64,subprocess,tempfile,shutil,pwd,time
from pathlib import Path
uid=os.getuid()
root=Path(pwd.getpwuid(uid).pw_dir)/'Library/Application Support/ProgrelloAgent'
agent=root/'worker.py'
if not uid or not agent.is_file() or agent.is_symlink() or root.is_symlink() or root.stat().st_uid!=uid or agent.stat().st_uid!=uid:
    raise SystemExit("Open this in the engineering account where Progrello Agent is installed.")
unit='user/'+str(uid)+'/local.progrello.agent'
def launch(*args):
    subprocess.run(['/bin/launchctl',*args,unit],check=True,stdout=subprocess.DEVNULL)
launch('print')
source=base64.b64decode('"""+payload+"""')
compile(source,'worker.py','exec')
import json
binding=json.loads(base64.b64decode('"""+binding+"""'))
settings=root/'connections.json'
if settings.is_symlink() or settings.stat().st_uid!=uid:raise SystemExit('Invalid connector settings')
cfg=json.loads(settings.read_text())
if uid!=cfg['worker_uid']:raise SystemExit('Wrong engineering account')
def store(path,content):
    with tempfile.NamedTemporaryFile(dir=root,delete=False) as out:out.write(content)
    os.replace(out.name,path)
if binding:
    team,role,peer,ref,web=binding
    bots=cfg['teams'][team]
    cli=next(b['cli'] for b in bots.values() if b.get('cli'))
    listing=json.loads(subprocess.check_output([cli,'agents','--json'],timeout=15))
    current=[x for x in listing if x.get('name')==peer and x.get('kind')=='interactive']
    if not current:
        current=[x for x in listing if x.get('kind')=='interactive' and not x.get('name') and ((x.get('sessionId') or '').startswith(ref) or x.get('sessionId')==web)]
    if not current:
        print('Visible local terminals:')
        for x in listing:
            if x.get('kind')=='interactive':print(x.get('name'),x.get('sessionId'),x.get('cwd'))
        print('If the intended PO is listed, type its full local session ID. Enter skips.')
        with open('/dev/tty') as tty:chosen=tty.readline().strip()
        current=[x for x in listing if chosen and x.get('sessionId')==chosen and x.get('kind')=='interactive']
        if len(current)==1:peer=current[0].get('name') or peer
    if len(current)==1 and current[0].get('sessionId') and current[0].get('cwd'):
        match=current[0]
        sid=match['sessionId']
        print('PO terminal:',peer,' | local ID:',sid,' | folder:',match['cwd'])
        approved=sid.startswith(ref) or sid==web
        if not approved:
            print('The local ID differs from the supplied peer reference',ref)
            print('Only if this is the PO you intend to pair, type its first 8 local ID characters. Enter skips.')
            with open('/dev/tty') as tty:approved=tty.readline().strip()==sid[:8]
        if approved and not any(n!=role and v.get('session')==sid for n,v in bots.items()):
            bots[role]=dict(cli=cli,session=sid,peer=peer,cwd=match['cwd'],provider='claude')
            print('PO pinned:',sid[:8])
        else:print('PO pairing skipped')
    else:print('No unique interactive PO by that name. PO stays offline.')
    for name,bot in bots.items():
        alias=bot.get('peer',name)
        matches=[x for x in listing if x.get('kind')=='interactive' and (x.get('name')==alias or (not x.get('name') and bot.get('peer') and bot.get('session')==x.get('sessionId')))]
        if len(matches)!=1:
            print(name,'not uniquely open')
            continue
        a=matches[0]
        if bot.get('session')!=a.get('sessionId') or bot.get('cwd')!=a.get('cwd'):
            print(name,'session mismatch. Current:',a.get('sessionId'),'folder:',a.get('cwd'))
            print('To replace the old binding, type the first 8 characters of the correct local ID. Enter skips.')
            with open('/dev/tty') as tty:confirm=tty.readline().strip()
            if a.get('sessionId') and confirm==a['sessionId'][:8] and not any(n!=name and v.get('session')==a['sessionId'] for n,v in bots.items()):
                bot.update(session=a['sessionId'],cwd=a['cwd'])
        bot.pop('follow_named_session',None)
        print(name,'pinned to',bot.get('session','')[:8])
    original=settings.read_bytes()
    store(root/('connections-'+str(time.time_ns())+'.bak'),original)
    store(settings,json.dumps(cfg).encode())
with tempfile.NamedTemporaryFile(dir=root,delete=False) as f:
    f.write(source)
backup=root/('worker-backup-'+str(time.time_ns())+'.py')
shutil.copy2(agent,backup)
os.replace(f.name,agent)
try:
    launch('kickstart','-k')
except Exception:
    if binding:store(settings,original)
    os.replace(backup,agent)
    launch('kickstart','-k')
    raise
print("Progrello connector updated. Session IDs are checked before delivery.")
PYTHON
""")
    dest.chmod(0o755)
if __name__=='__main__':build(sys.argv[1],live='--live' in sys.argv[2:],pair=sys.argv[sys.argv.index('--pair')+1:] if '--pair' in sys.argv else None)
