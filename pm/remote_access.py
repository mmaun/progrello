"""Private Tailscale Serve access for one local planner. No public listener."""
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import subprocess
import tempfile
import time
from http.cookies import SimpleCookie, CookieError

COOKIE = "__Host-progrello"
LIFETIME = 30 * 86400


def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()


def cli(*args):
    exe = next((p for p in (shutil.which("tailscale"), "/usr/local/bin/tailscale",
                "/opt/homebrew/bin/tailscale", "/Applications/Tailscale.app/Contents/MacOS/Tailscale")
                if p and Path(p).is_file()), None)
    if not exe:
        raise ValueError("Install Tailscale and sign in on this computer first.")
    try:
        result = subprocess.run([exe, *args], capture_output=True, text=True, timeout=6)
    except subprocess.TimeoutExpired:
        raise ValueError("Check Tailscale Serve and HTTPS permissions, then try again.") from None
    if result.returncode:
        raise ValueError("Check that Tailscale is connected and private Serve is enabled.")
    return result.stdout


class Access:
    def __init__(self, private, port):
        self.path = private / f"remote-{port}.json"
        self.target = f"http://127.0.0.1:{port}"
        self.pending = None
        self.state = json.loads(self.path.read_text()) if self.path.exists() else {}

    def save(self, state):
        self.path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(dir=self.path.parent, delete=False, mode="w") as f:
            json.dump(state, f)
        os.replace(f.name, self.path)
        self.state = state

    def route(self, host):
        cfg = json.loads(cli("serve", "status", "--json") or "{}") or {}
        key = host + ":443"
        tcp = (cfg.get("TCP") or {}).get("443")
        web = (cfg.get("Web") or {}).get(key)
        if any((cfg.get("AllowFunnel") or {}).values()):
            raise ValueError("Public Funnel is active. Check your Tailscale settings first.")
        if not tcp and not web:
            return False
        if tcp != {"HTTPS": True} or web != {"Handlers": {"/": {"Proxy": self.target}}}:
            raise ValueError("Another service uses HTTPS port 443. Its settings have been left alone.")
        return True

    def configure(self, action):
        if action == "enable":
            status = json.loads(cli("status", "--json"))
            node = status.get("Self") or {}
            host = node.get("DNSName", "").rstrip(".").lower()
            user = (status.get("User") or {}).get(str(node.get("UserID")), {}).get("LoginName")
            if not user or not node.get("Online") or not re.fullmatch(r"[a-z0-9.-]+\.ts\.net", host):
                raise ValueError("Sign in to Tailscale on this computer and enable MagicDNS.")
            if not self.route(host):
                cli("serve", "--bg", "--https=443", self.target)
                if not self.route(host):
                    raise ValueError("Private routing could not be verified.")
            if self.state.get("host") != host or self.state.get("user") != user:
                self.pending = None
                self.save(dict(host=host, user=user, devices={}))
        elif action in ("disable", "revoke"):
            old = self.state
            self.pending = None
            self.save({} if action == "disable" else {**old, "devices": {}})
            if action == "disable" and old.get("host") and self.route(old["host"]):
                cli("serve", "--https=443", "off")
        elif action == "pair" and self.state.get("host"):
            code = f"{secrets.randbelow(10**8):08d}"
            self.pending = [digest(code), time.monotonic() + 300, 5]
            return dict(self.summary(), code=code)
        elif action != "status":
            raise ValueError("Enable private access first.")
        return self.summary()

    def summary(self):
        host = self.state.get("host")
        return dict(url="https://" + host + "/" if host else "",
                    count=sum(t > time.time() for t in self.state.get("devices", {}).values()))

    def redeem(self, code):
        if not self.pending or self.pending[1] <= time.monotonic() or self.pending[2] <= 0:
            return None
        self.pending[2] -= 1
        if not secrets.compare_digest(self.pending[0], digest(str(code))):
            return None
        self.pending = None
        token = secrets.token_urlsafe(32)
        devices = {k: t for k, t in self.state["devices"].items() if t > time.time()}
        devices[digest(token)] = time.time() + LIFETIME
        self.save({**self.state, "devices": devices})
        return token

    def gate(self, h, url, write):
        host = self.state.get("host")
        if (not host or h.headers.get_all("Host") != [host]
                or h.headers.get_all("Tailscale-User-Login") != [self.state["user"]]
                or (write and h.headers.get_all("Origin") != ["https://" + host])
                or url.path in ("/api/pi/remote", "/api/pi/bot") or url.netloc):
            h.reply(403, {"error": "Private access unavailable."})
            return False
        if url.path == "/pair" and write:
            token = self.redeem(h.request_data().get("code"))
            if token:
                h.deliver(200, b'{}', "application/json", [("Set-Cookie",
                    f"{COOKIE}={token}; Secure; HttpOnly; Path=/; SameSite=Strict; Max-Age={LIFETIME}")])
            else:
                h.reply(403, {"error": "Invalid or expired pairing code."})
            return False
        try:
            cookie = SimpleCookie(h.headers.get("Cookie", "")).get(COOKIE)
        except CookieError:
            cookie = None
        paired = bool(cookie and self.state["devices"].get(digest(cookie.value), 0) > time.time())
        # A Strict cookie may be withheld on an external navigation. Check again
        # from our own origin without issuing a token or consuming a pairing code.
        if url.path == "/pair/status" and not write:
            h.reply(200, {"paired": paired})
            return False
        if paired:
            return True
        if url.path in ("/", "/index.html") and not write:
            h.deliver(200, PAIR_PAGE.encode(), "text/html; charset=utf-8")
        else:
            h.reply(403, {"error": "Open Progrello and pair this browser again."})
        return False


PAIR_PAGE = """<!doctype html><html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1"><title>Pair with Progrello</title>
<style>body{background:#0b1423;color:#eef4ff;font:17px/1.5 system-ui;margin:0;padding:8vw}
main{max-width:24rem;margin:12vh auto}b{color:#2dd4bf}input,button{box-sizing:border-box;width:100%;
padding:15px;border:0;border-radius:16px;margin:6px 0;font:inherit}input{letter-spacing:.3em;text-align:center}
button{background:#2dd4bf;color:#0b1423;font-weight:bold}</style>
<main><b>Progrello</b>
<p id="checking" role="status">Checking this browser…</p>
<button hidden id="retry">Retry connection</button>
<section hidden id="pairing"><h1>Pair this browser</h1><p>Use the same browser and profile you paired. If this is a new browser, open Settings → Remote Access and select Pair a device on your computer.</p>
<form><input aria-label="Eight-digit pairing code" required inputmode="numeric" autocomplete="one-time-code"
pattern="[0-9]{8}" maxlength="8" placeholder="00000000"><button>Connect</button></form>
<p role="status">Use a personal device. This browser gets founder access for 30 days.</p></section></main>
<script>
const form=document.querySelector("form"), pairing=document.getElementById("pairing"),
      checking=document.getElementById("checking"), retry=document.getElementById("retry"),
      message=pairing.querySelector("[role=status]");
let busy=false;
async function connect(code){
  if(busy)return;
  busy=true;
  retry.hidden=true;
  form.querySelector("button").disabled=true;
  const controller=new AbortController(), timer=setTimeout(()=>controller.abort(),10000);
  const options={credentials:"same-origin",cache:"no-store",signal:controller.signal};
  try{
    if(code){
      const result=await fetch("/pair",{...options,method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({code})});
      if(result.status===403){
        message.textContent="Check your code or generate a new one on your computer.";
        return;
      }
      if(!result.ok)throw Error();
      form.reset();
    }
    const r=await fetch("/pair/status",options);
    if(!r.ok)throw Error();
    const data=await r.json();
    if(data.paired===true){
      // A different path forces a full same-site navigation even with a hash route.
      // Bound redirects if a browser accepts cookies only on fetch requests.
      const now=Date.now(), key="pgResumeAttempts";
      const recent=(sessionStorage.getItem(key)||"").split(",").map(Number)
        .filter(t=>t>now-5000 && t<=now);
      if(!code && recent.length>=3)throw Error();
      sessionStorage.setItem(key,[...recent,now].join(","));
      location.replace((location.pathname==="/" ? "/index.html" : "/")+location.hash);
      return;
    }
    if(data.paired!==false)throw Error();
    checking.hidden=true;
    pairing.hidden=false;
    if(code)message.textContent="This browser could not save your pairing. Check your cookie settings.";
  }catch{
    checking.hidden=false;
    checking.textContent="Couldn’t check this browser. Reconnect Tailscale and retry.";
    retry.hidden=false;
  }finally{
    clearTimeout(timer);
    form.querySelector("button").disabled=false;
    busy=false;
  }
}
retry.onclick=()=>{sessionStorage.removeItem("pgResumeAttempts");connect()};
form.onsubmit=e=>{e.preventDefault();connect(form.querySelector("input").value)};
window.addEventListener("online",()=>{if(!retry.hidden)connect()});
window.addEventListener("pageshow",e=>{if(e.persisted)connect()});
connect();
</script></html>"""
