import http.client
import json
from pathlib import Path
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parent))
import pi_server as planner
import remote_access as remote


class PrivateAccess(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        server = self.server = planner.HTTPServer(("127.0.0.1", 0), planner.Handler)
        self.addCleanup(server.server_close)
        self.port = server.server_port
        server.host = f"127.0.0.1:{self.port}"
        server.url = "http://" + server.host
        server.key, server.session = "local-key", "local-secret"
        server.remote = remote.Access(self.folder, self.port)
        self.host = "laptop.example.ts.net"
        self.headers = {"Host": self.host, "Tailscale-User-Login":"owner", "Origin":"https://"+self.host}
        server.remote.save(dict(host=self.host, user="owner", devices={}))
        threading.Thread(target=server.serve_forever,args=(.01,),daemon=True).start()
        self.addCleanup(server.shutdown)

    def request(self, path, data=None, **extra):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=3)
        headers = {**self.headers, "Content-Type":"application/json", **extra}
        conn.request("POST" if data else "GET", path, json.dumps(data) if data else None, headers)
        r = conn.getresponse()
        out = r.status, r.getheader("Set-Cookie",""), r.read()
        conn.close()
        return out

    def test_remote_isolation(self):
        self.assertEqual(self.request("/", **{"Tailscale-User-Login":"other"})[0],403)
        self.assertEqual(self.request("/?key=local-key",Host=self.server.host)[0],403)
        status, cookie, page = self.request("/?key=local-key")
        self.assertIn(b"Pair this browser",page)
        self.assertFalse(cookie)
        self.assertEqual(self.request("/api/pi/runs", Cookie=f"pi_founder_{self.port}=local-secret")[0],403)
        self.assertEqual(self.request("/api/pi/remote",{"action":"pair"})[0],403)

    def test_lifetime_and_revocation(self):
        data = {"code":self.server.remote.configure("pair")["code"]}
        self.assertEqual(self.request("/pair",data,Origin="https://elsewhere.test")[0],403)
        status, cookie, _ = self.request("/pair",data)
        self.assertEqual(status,200)
        for attribute in ("Secure","HttpOnly","SameSite=Strict"):
            self.assertIn(attribute,cookie)
        self.assertEqual(self.request("/pair",data)[0],403)
        self.server.remote = remote.Access(self.folder,self.port)
        auth = dict(Cookie=cookie.split(";")[0])
        self.assertEqual(self.request("/api/pi/remote",**auth)[0],403)
        self.assertEqual(self.request("/api/pi/bot",**auth)[0],403)
        self.assertEqual(self.request("/api/pi/sprints",{"x":1},Origin="null",**auth)[0],403)
        with patch.object(planner.pi,"read_runs",return_value=[]):
            self.assertEqual(self.request("/api/pi/runs",**auth)[0],200)
            with patch.object(remote.time,"time",return_value=9999999999):
                self.assertEqual(self.request("/api/pi/runs",**auth)[0],403)
            self.server.remote.configure("revoke")
            self.assertEqual(self.request("/api/pi/runs",**auth)[0],403)

    def test_return_from_external_link(self):
        code = self.server.remote.configure("pair")["code"]
        _, cookie, _ = self.request("/pair", {"code":code})
        saved = self.server.remote.path.read_bytes()
        self.server.remote = remote.Access(self.folder,self.port)
        # External navigation omits the cookie. Same-site fetch includes it.
        status, new_cookie, page = self.request("/", **{"Sec-Fetch-Site":"cross-site"})
        self.assertEqual((status,new_cookie),(200,""))
        self.assertIn(b'<section hidden id="pairing">',page)
        self.assertIn(b'fetch("/pair/status"',page)
        auth = dict(Cookie=cookie.split(";")[0])
        self.assertEqual(self.request("/pair/status",**auth),(200,"",b'{"paired": true}'))
        self.assertEqual(self.request("/pair/status"),(200,"",b'{"paired": false}'))
        self.assertEqual(self.request("/pair/status",Cookie="__Host-progrello=invalid")[2],b'{"paired": false}')
        for headers in ({"Host":"other.example.ts.net"},{"Tailscale-User-Login":"other"}):
            self.assertEqual(self.request("/pair/status",**auth,**headers)[0],403)
        self.assertEqual(self.server.remote.path.read_bytes(),saved)
        with patch.object(remote.time,"time",return_value=9999999999):
            self.assertEqual(self.request("/pair/status",**auth)[2],b'{"paired": false}')
        self.server.remote.configure("revoke")
        self.assertEqual(self.request("/pair/status",**auth)[2],b'{"paired": false}')

    def test_attempt_limit_and_expiry(self):
        code = self.server.remote.configure("pair")["code"]
        for _ in range(5):
            self.assertIsNone(self.server.remote.redeem("bad"))
        self.assertIsNone(self.server.remote.redeem(code))
        code = self.server.remote.configure("pair")["code"]
        self.server.remote.pending[1] = 0
        self.assertIsNone(self.server.remote.redeem(code))

    def test_route_safety(self):
        access = self.server.remote
        for existing in ({"AllowFunnel":{"example":True}},{"TCP":{"443":{"HTTPS":True}}}):
            with patch.object(remote,"cli",return_value=json.dumps(existing)) as call:
                with self.assertRaises(ValueError):
                    access.route(self.host)
                call.assert_called_once_with("serve","status","--json")
        config={"TCP":{"443":{"HTTPS":True}},"Web":{self.host+":443":{"Handlers":{"/":{"Proxy":access.target}}}}}
        with patch.object(remote,"cli",return_value=json.dumps(config)):
            self.assertTrue(access.route(self.host))
