"""Exercise the same startup and browser login users get in a fresh download."""
import base64
import http.client
from contextlib import closing
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
from urllib.parse import urlsplit

root = Path(__file__).resolve().parents[1]
with tempfile.TemporaryDirectory() as folder:
    base = Path(folder)
    for script in ("start.py", "demo.py"):
        shutil.copy(root / script, base)
    shutil.copytree(root / "pm", base / "pm", ignore=shutil.ignore_patterns("__pycache__"))
    proc = subprocess.Popen([sys.executable, "-I", str(base / "start.py"), "--no-open"],
                            cwd=base, stdout=subprocess.PIPE, text=True)
    try:
        link = next((urlsplit(line.strip()) for line in proc.stdout if line.startswith("http://")), None)
        assert link and link.hostname == "127.0.0.1" and link.port
        def get(path, headers=None):
            with closing(http.client.HTTPConnection(link.hostname, link.port, timeout=10)) as client:
                client.request("GET", path, headers=headers or {})
                response = client.getresponse()
                return response.status, response.headers, response.read()
        assert get("/")[0] == 403
        code, headers, _ = get("/?" + link.query)
        assert code == 303 and headers["Location"] == "/#/teams"
        session = {"Cookie": headers["Set-Cookie"].split(";")[0]}
        code, _, html = get("/", session)
        assert code == 200 and b"Community rooms" in html
        assert b'__BRAND_' not in html
        assert b'rel="icon" type="image/x-icon"' in html and b'rel="apple-touch-icon"' in html
        for name in ("progrello-logo-dark.svg", "progrello-logo-light.svg", "favicon.ico", "apple-touch-icon-180x180.png"):
            assert base64.b64encode((base / "pm" / "brand" / name).read_bytes()) in html
        code, _, data = get("/api/pi/sprints?team=studio", session)
        assert code == 200 and json.loads(data)["boards"] == []
        print("Demo startup, private login, dashboard and sprint API passed")
    finally:
        proc.terminate()
        proc.wait(timeout=10)
