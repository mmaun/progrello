"""Install a user-level launch agent from an operator-approved local connection file."""
import json,os,plistlib,pwd,subprocess,sys,tempfile
from pathlib import Path

def install(source,config):
    cfg=json.loads(config.read_text())
    uid=os.getuid()
    if not uid or uid!=cfg['worker_uid']:
        raise SystemExit('Run this installer in the engineering account.')
    home=Path(pwd.getpwuid(uid).pw_dir)
    app=home/'Library/Application Support/ProgrelloAgent'
    label='local.progrello.agent'
    plist=home/'Library/LaunchAgents'/(label+'.plist')
    plist.parent.mkdir(exist_ok=True,parents=True)
    app.mkdir(mode=0o700,parents=True,exist_ok=True)
    def write(path,raw):
        with tempfile.NamedTemporaryFile(dir=path.parent,delete=False) as f:
            f.write(raw)
        os.replace(f.name,path)
    script=app/'worker.py'
    settings=app/'connections.json'
    write(script,source.read_bytes())
    write(settings,json.dumps(cfg).encode())
    write(plist,plistlib.dumps(dict(Label=label,ProgramArguments=[sys.executable,'-I',str(script),str(settings)],
          LimitLoadToSessionType="Background",RunAtLoad=True,KeepAlive=True,ThrottleInterval=15,WorkingDirectory=str(app),
          EnvironmentVariables=dict(PATH=str(home/'.local/bin')+':/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin',HOME=str(home)),
          StandardErrorPath=str(app/'errors.log'),StandardOutPath=str(app/'service.log'))))
    domain='user/'+str(uid)
    subprocess.run(['/bin/launchctl','bootout',domain+'/'+label],capture_output=True)
    subprocess.run(['/bin/launchctl','bootstrap',domain,str(plist)],check=True)
    print('Progrello Agent installed')

if __name__=='__main__':
    install(Path(sys.argv[1]).resolve(),Path(sys.argv[2]).resolve())
