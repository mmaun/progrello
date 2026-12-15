"""Same-account setup. No browser-supplied path or command is executed."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time
import threading

import team_host

_children = {}
_lock = threading.Lock()


def environment():
    env = dict(os.environ)
    env["PATH"] = os.pathsep.join([str(Path.home()/".local/bin"),"/opt/homebrew/bin",
                                    "/usr/local/bin",os.defpath,env.get("PATH","")])
    return env


def preflight():
    env = environment()
    cli = shutil.which("claude",path=env["PATH"])
    if not cli:
        raise ValueError("Claude Code isn’t installed for this account. Install it or connect later.")
    try:
        status = subprocess.run([cli,"auth","status","--json"],env=env,capture_output=True,
                                cwd=Path.home(),timeout=12)
        signed_in = json.loads(status.stdout).get("loggedIn") is True
    except (OSError,ValueError,subprocess.SubprocessError,AttributeError):
        raise ValueError("Couldn’t check Claude Code. Check the installation and try again.") from None
    if not signed_in:
        raise ValueError("Sign in to Claude Code on this Mac, then try again.")


def choose_folder():
    # Native selection avoids passing arbitrary paths from the web app to Claude.
    script = '''activate
set chosen to choose folder with prompt "Progrello — choose the project for this team"
set folderPath to POSIX path of chosen
display dialog "Allow Progrello to connect to this project as your current desktop account?" & return & return & folderPath & return & return & "Claude sessions will wait for your team approval." buttons {"Cancel", "Connect folder"} default button "Connect folder" cancel button "Cancel" with title "Progrello"
return folderPath'''
    try:
        result = subprocess.run(["/usr/bin/osascript","-e",script],capture_output=True,
                                text=True,timeout=180)
    except (OSError,subprocess.SubprocessError):
        raise ValueError("The folder picker timed out. Choose your folder again.") from None
    if result.returncode or not result.stdout.strip():
        if "-128" in result.stderr:
            raise ValueError("Folder selection cancelled. Your team draft is still here.")
        raise ValueError("The Mac folder picker couldn’t open. Check desktop access and retry.")
    folder = Path(result.stdout.rstrip("\n")).resolve(strict=True)
    if not folder.is_dir() or folder in (Path("/"),Path.home()) or not os.access(folder,os.R_OK|os.X_OK):
        raise ValueError("Choose a readable project folder, not your entire home folder or disk.")
    return str(folder)


def start(account,profile,folder,probe):
    import pwd
    if account != pwd.getpwuid(os.getuid()).pw_name or not os.getuid():
        raise ValueError("Use the current desktop account.")
    team_host.profile_name(profile)
    with _lock:
        try:
            current = probe(account,profile)
        except ValueError:
            current = None
        if current:
            if current["workspace"] != folder:
                raise ValueError("The connected folder changed. Select the project again.")
            return current
        proc = _children.get(profile)
        if not proc or proc.poll() is not None:
            proc = subprocess.Popen([sys.executable,"-I",str(Path(team_host.__file__).resolve()),
                "--planner",account,"--profile",profile,"--workspace",folder,"--wizard"],
                cwd=Path.home(),env=environment(),stdin=subprocess.PIPE,
                stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
            _children[profile] = proc
        for _ in range(100):
            if proc.poll() is not None:
                break
            try:
                info = probe(account,profile)
            except ValueError:
                time.sleep(.2)
                continue
            if info["workspace"] != folder:
                raise ValueError("The workspace did not match your selection.")
            return info
    raise ValueError("The host couldn’t start. Check Claude Code and access to the project folder.")


def run(account,probe):
    preflight()
    folder = choose_folder()
    profile = "mac-"+hashlib.sha256(folder.encode()).hexdigest()[:16]
    return start(account,profile,folder,probe)


def request(server,body,account,probe):
    if sys.platform != "darwin":
        raise ValueError("Use the separate host setup on this platform.")
    legacy = body["action"]=="probe"
    job = getattr(server,"folder_job",None)
    if job is None:
        if body["action"]=="folder_status":
            raise ValueError("Choose the project folder again.")
        from concurrent.futures import ThreadPoolExecutor
        if not hasattr(server,"folder_pool"):
            server.folder_pool = ThreadPoolExecutor(max_workers=1,thread_name_prefix="team-picker")
        job = server.folder_job = server.folder_pool.submit(run,account,probe)
    if not job.done():
        if legacy:
            raise ValueError("Choose the folder in the Mac window, select Connect folder, then click Check connection again.")
        return dict(waiting=True)
    server.folder_job = None
    try:
        info = job.result()
    except OSError:
        raise ValueError("Unable to access the selected project. Choose another folder.") from None
    return {k:v for k,v in info.items() if k!="target"}


def restore(saved, account, probe):
    """Restart only previously approved local helpers with matching saved identities."""
    for item in saved.values():
        info = item.get("host")
        if not info or info["account"] != account or not item.get("guided"):
            continue
        try:
            profile = team_host.profile_name(info["profile"])
            directory = Path(info["workspace"])
            if not directory.is_dir() or directory.resolve()!=directory:
                continue
            path = Path.home()/".progrello-teams"/str(os.getuid())/profile/"connections.json"
            config = json.loads(path.read_text())
            if config["host"]["id"]==info["host"] and config["host"]["cwd"]==str(directory):
                start(account,profile,str(directory),probe)
        except (OSError,ValueError,KeyError,TypeError):
            continue
