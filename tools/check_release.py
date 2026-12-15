"""Check indexed paths and content before publication. Do not print matched values."""
from pathlib import Path
import re
import subprocess

root = Path(__file__).resolve().parents[1]
def git(*args):
    return subprocess.check_output(["git", *args], cwd=root)

forbidden = {"data", "dashboard", ".private", "understanding", ".gstack", ".claude", ".codex",
             "node_modules", ".venv", "__pycache__", "service.json", "connections.json", "delivery.json"}
patterns = {
    "private key": rb"-----BEGIN (?:[A-Z0-9]+ )*PRIVATE KEY-----",
    "credential": rb"(?:gh[pousr]_|github_pat_|sk-ant-|sk-proj-|AKIA)[A-Za-z0-9_-]{16,}",
    "private browser link": rb"127[.]0[.]0[.]1:[0-9]+/[?]key=[a-zA-Z0-9_-]{15,}",
    "home directory": rb"/(?:Users|home)/[A-Za-z0-9._-]+/",
}
errors = []
for item in git("ls-files", "-s", "-z").split(b"\0"):
    if not item:
        continue
    fields, path = item.split(b"\t", 1)
    mode, sha, _ = fields.split()
    name = Path(path.decode())
    if mode not in (b"100644", b"100755") or forbidden.intersection(name.parts) or name.name.startswith(".env") or name.suffix in {".log",".pem",".sqlite",".command",".pyc"}:
        errors.append(f"{name}: private or unsupported file")
        continue
    data = git("cat-file", "blob", sha.decode())
    for label, pattern in patterns.items():
        if re.search(pattern, data):
            errors.append(f"{name}: possible {label}")
if errors:
    raise SystemExit("\n".join(errors))
print("Indexed files passed release checks")
