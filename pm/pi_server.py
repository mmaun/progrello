#!/usr/bin/env python3
"""On-demand loopback dashboard and PI Planning mailboxes (stdlib only)."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from time import monotonic
from zoneinfo import ZoneInfo
from http.cookies import CookieError, SimpleCookie
from http.server import BaseHTTPRequestHandler, HTTPServer
import json
from pathlib import Path
import secrets
import sys
from urllib.parse import parse_qs, urlsplit
import webbrowser

BASE = Path(__file__).resolve().parent
sys.path.insert(0, str(BASE))
import build
import remote_access
import team_design
import initiatives
import kanban
import refinement
import team_manage
import pi_planning as pi
import pi_checkin as checkins
import ceremony_runner
import sprints
import po_monitor as monitor
import prompt_repository as prompts
from ceremony_schedule import TEAM_CEREMONIES_FILE, load_team_settings, update_team_settings

DATA = BASE.parent / "data"
MAX_BODY = 160_000


class PlannerServer(HTTPServer):
    """Run the scheduler on the same thread as inbox writes."""

    def service_actions(self):
        team_design.finish(self, DATA)
        initiatives.finish(self, DATA)
        try:
            refinement.tick(self, DATA)
        except (OSError,ValueError,KeyError,TypeError) as error:
            print("Backlog refinement paused",type(error).__name__,file=sys.stderr)
        if monotonic() < getattr(self, "_retry_after", 0):
            return
        if self.dispatcher and (self.dispatcher.has_reply() or
                                any(f.done() for f in getattr(self, 'kanban_jobs', {}).values())):
            self.next_tick = 0
        if not self.scheduler_enabled or monotonic() < self.next_tick:
            return
        self.next_tick = monotonic() + 20
        try:
            self.tick()
            if getattr(self,'programme',None):
                self.programme.dispatcher=self.dispatcher
                self.programme.tick()
        except Exception as error:
            # Keep serving requests if a background delivery fails. Never log message contents.
            self._retry_after = monotonic() + 20
            self.scheduler_status = {"active": True, "error": "Background processing interrupted. Retrying in 20 seconds."}
            import traceback
            traceback.print_tb(error.__traceback__)
            print(type(error).__name__, file=sys.stderr)

    def tick(self):
        try:
            portfolio = initiatives.overlay(DATA, team_design.merge(DATA, json.loads((DATA / "portfolio.json").read_text(encoding="utf-8"))))
            calendar = build.calendar_schedule({team["id"] for team in portfolio["teams"]})
            runs = pi.read_runs(DATA)
            clock = datetime.now(ZoneInfo("Europe/London"))
            changed, blocked = ceremony_runner.run_clock(
                runs, portfolio, calendar, clock, pi, checkins, prompt_templates=prompts.load(DATA))
            if changed:
                pi.save_runs(DATA, runs)
            if self.dispatcher:
                finishing=bool(self.dispatcher.active)
                self.dispatcher.tick(DATA, portfolio, calendar, runs)
                kanban.tick(self, DATA, portfolio)
                if finishing and not self.dispatcher.active:self.next_tick=0
            self.scheduler_status = {"active": True, "checked_at": clock.isoformat(timespec="seconds"), "blocked": blocked}
        except (OSError, ValueError, TypeError, KeyError) as error:
            self.scheduler_status = {"active": True, "error": f"Calendar data unavailable ({type(error).__name__})."}

    def calendar_view(self, calendar):
        status = self.scheduler_status.copy()
        planned = []
        for event in calendar["events"]:
            start = ceremony_runner.event_time(event)
            if start and not event.get("time") and event["status"] not in ("actual", "tentative"):
                event = {**event, "time": start.strftime("%H:%M") + " London time"}
            planned.append(event)
        return {**calendar, "events": planned, "scheduler": status}


class Handler(BaseHTTPRequestHandler):
    def setup(self):
        self.request.settimeout(10)
        super().setup()

    def log_message(self, *args):
        # Request URLs may contain the one-user browser entry key.
        pass

    def deliver(self, status, content, kind, headers=()):
        self.send_response(status)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(content)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("X-Frame-Options", "DENY")
        for key, value in headers:
            self.send_header(key, value)
        self.end_headers()
        self.wfile.write(content)

    def reply(self, status, value):
        self.deliver(status, json.dumps(value).encode(), "application/json; charset=utf-8")

    def founder(self):
        try:
            cookie = SimpleCookie(self.headers.get("Cookie", "")).get(f"pi_founder_{self.server.server_port}")
        except CookieError:
            return False
        return cookie is not None and secrets.compare_digest(cookie.value, self.server.session)

    def request_data(self):
        if self.headers.get_content_type() != "application/json":
            raise ValueError("Send a JSON object.")
        length = int(self.headers.get("Content-Length", "0"))
        if not 0 < length <= MAX_BODY:
            raise ValueError("The request is empty or too large.")
        body = json.loads(self.rfile.read(length))
        if not isinstance(body, dict):
            raise ValueError("Send a JSON object.")
        return body

    def portfolio(self):
        return initiatives.overlay(DATA, team_design.merge(DATA, json.loads((DATA / "portfolio.json").read_text(encoding="utf-8"))))

    def sprint_mailbox(self,team,owner,body,runs):
        portfolio = self.portfolio()
        calendar = build.calendar_schedule({t["id"] for t in portfolio["teams"]})
        context = sprints.team_context(portfolio,team,runs,calendar)
        return sprints.mailbox(DATA,team,owner,body,context)

    def dispatch(self, write):
        url = urlsplit(self.path)
        remote = self.headers.get_all("Host") != [self.server.host]
        if remote:
            access = getattr(self.server, "remote", None)
            if not access:
                return self.reply(403, {"error": "Use the local dashboard address."})
            if not access.gate(self, url, write):
                return
        elif any(k.lower().startswith(("tailscale-", "x-forwarded-", "forwarded")) for k in self.headers):
            return self.reply(403, {"error": "Direct local access required."})
        if url.path in ("/", "/index.html") and not write:
            key = parse_qs(url.query).get("key", [""])[0]
            if not remote and key.isascii() and secrets.compare_digest(key, self.server.key):
                return self.deliver(303, b"", "text/plain", [
                    ("Location", "/#/teams"), ("Set-Cookie",
                     f"pi_founder_{self.server.server_port}={self.server.session}; Path=/; HttpOnly; SameSite=Strict"),
                ])
            if not remote and not self.founder():
                return self.deliver(403, b"Open the dashboard from the local PI Planning launcher.", "text/plain")
            html = (BASE.parent / "dashboard" / "index.html").read_bytes()
            if remote:
                html = html.replace(b"/*__REMOTE__*/false", b"true")
            teams = team_design.merge(DATA, json.loads((DATA / "portfolio.json").read_text(encoding="utf-8")))["teams"]
            html = html.replace(b"/*__TEAM_LIST__*/null", json.dumps(teams).replace("<",r"\u003c").encode())
            return self.deliver(200, html, "text/html; charset=utf-8")
        if not url.path.startswith("/api/pi/"):
            return self.reply(404, {"error": "Page unavailable."})

        bot = url.path == "/api/pi/bot"
        if bot:
            bearer = self.headers.get("Authorization", "").removeprefix("Bearer ")
            if not bearer or self.headers.get("Origin"):
                return self.reply(403, {"error": "A local inbox token is required."})
        elif not remote and (not self.founder() or (write and self.headers.get_all("Origin") != [self.server.url])):
            return self.reply(403, {"error": "Open the dashboard with the local PI Planning launcher."})

        if url.path == "/api/pi/remote":
            action = self.request_data().get("action") if write else "status"
            return self.reply(200, self.server.remote.configure(action))

        if url.path == "/api/pi/team-host.zip" and not write:
            import io, zipfile
            bundle = io.BytesIO()
            with zipfile.ZipFile(bundle,"w",zipfile.ZIP_DEFLATED) as archive:
                for filename in ("team_host.py","estimate_worker.py"):
                    archive.write(BASE / filename, "progrello-host/pm/" + filename)
                if (BASE.parent / "LICENSE").is_file():
                    archive.write(BASE.parent / "LICENSE","progrello-host/LICENSE")
            return self.deliver(200,bundle.getvalue(),"application/zip",
                                [("Content-Disposition","attachment; filename=progrello-host.zip")])

        if url.path == "/api/pi/refinement":
            body = self.request_data() if write else dict(action="alerts")
            return self.reply(200, refinement.api(self.server, DATA, self.portfolio() if write else {}, body))

        if url.path == "/api/pi/kanban":
            body = self.request_data() if write else {"team": parse_qs(url.query).get("team", [""])[0]}
            return self.reply(200, kanban.api(self.server, DATA, self.portfolio(), body))

        if url.path == "/api/pi/initiatives":
            body = self.request_data() if write else {}
            return self.reply(200,initiatives.api(self.server,DATA,self.portfolio(),body))

        if url.path == "/api/pi/team-design" and write:
            return self.reply(200,team_design.api(self.server,DATA,self.portfolio(),self.request_data()))

        if url.path == "/api/pi/portfolio-chat":
            manager=getattr(self.server,'programme',None)
            if not manager:raise ValueError('Programme Manager unavailable.')
            if write and not self.server.scheduler_enabled:raise ValueError('Automatic processing is disabled.')
            result=manager.portfolio(self.portfolio(),self.request_data() if write else None,
                                     parse_qs(url.query).get('view',[None])[0])
            if write:self.server.next_tick=0
            records=getattr(getattr(self.server,'dispatcher',None),'records',{})
            for turn in result['thread']:
                for p in turn['participants']:
                    if p['status'] not in ('Retry scheduled','Retries exhausted'):continue
                    item=records.get(monitor.event_id(dict(kind='sprint_chat',id=p['board'],version=turn['id'])),{})
                    if item.get('failure') and item.get('problem'):
                        p['status']=item['problem']+' · '+p['status']
                        if not item.get('exhausted') and item.get('next'):
                            p['status']+=datetime.fromtimestamp(item['next'],ZoneInfo('UTC')).strftime(' at %H:%M UTC')
            return self.reply(200,dict(result,running=self.server.scheduler_enabled))

        if url.path == "/api/pi/programme-brief":
            import programme_v3
            manager=getattr(self.server,'programme',None)
            if not manager:raise ValueError("Programme Manager unavailable.")
            body=self.request_data() if write else None
            teams=[t["id"] for t in self.portfolio()["teams"]] if write else []
            result=programme_v3.api(DATA,manager,self.server.scheduler_enabled,body,teams)
            if write:self.server.next_tick=0
            return self.reply(200,result)

        if url.path == "/api/pi/programme":
            manager=getattr(self.server,'programme',None)
            if not manager:raise ValueError('Local manager unavailable. Check write access to the data directory.')
            if write and not self.server.scheduler_enabled:raise ValueError('Automatic processing is disabled on this server.')
            body=self.request_data() if write else None
            result=manager.api(body)
            if write and body.get('action') not in ('recall','lesson','learning'):self.server.next_tick=0
            return self.reply(200,dict(result,running=self.server.scheduler_enabled))

        if url.path == "/api/pi/authority":
            import authority
            body=self.request_data() if write else {k:v[0] for k,v in parse_qs(url.query).items() if k in ('team','board','scope')}
            result=authority.api(DATA,self.portfolio(),body)
            if write and body.get('action') not in ('preview','edit'):self.server.next_tick=0
            return self.reply(200,result)

        if url.path == "/api/pi/connections":
            import connections
            body=self.request_data() if write else {"team":parse_qs(url.query).get("team",[""])[0]}
            return self.reply(200,connections.api(self.server.dispatcher,self.portfolio(),
                pi.read_runs(DATA),sprints.load(DATA),body))

        if url.path == "/api/pi/monitor" and not write:
            dispatcher = self.server.dispatcher
            return self.reply(200, monitor.summary(
                self.portfolio(), pi.read_runs(DATA), sprints.load(DATA),
                dispatcher.service if dispatcher else {}, dispatcher.records if dispatcher else {}))

        if url.path == "/api/pi/prompts/generate":
            job = self.server.prompt_job
            if write:
                if job and not job[1].done():
                    return self.reply(409, {"error": "A draft is already being generated."})
                body = self.request_data()
                key = prompts.template_key(body.get("key", "standup"))
                basis = body.get("prompt")
                if basis == "":
                    basis = prompts.load(DATA)[key]["prompt"]
                basis = prompts.clean_field(basis, prompts.PROMPT_LIMIT, "Ceremony prompt")
                job_id = secrets.token_hex(8)
                self.server.prompt_job = (job_id, self.server.prompt_worker.submit(prompts.draft_prompt, key, basis))
                return self.reply(202, {"job": job_id})
            job_id = parse_qs(url.query).get("job", [""])[0]
            if not job or job[0] != job_id:
                return self.reply(404, {"error": "Draft unavailable. Generate a new draft."})
            if not job[1].done():
                return self.reply(200, {"status": "generating"})
            return self.reply(200, {"status": "ready", "prompt": job[1].result()})

        if url.path == "/api/pi/prompts":
            repository = prompts.load(DATA)
            if write:
                body = self.request_data()
                key = prompts.template_key(body.get("key", "standup"))
                repository[key] = prompts.validate_prompt(body, key)
                pi.save_json(DATA, prompts.FILE, repository)
            return self.reply(200, repository)

        runs = pi.read_runs(DATA)
        if url.path == "/api/pi/sprints":
            body = self.request_data() if write else {"team": parse_qs(url.query).get("team", [""])[0]}
            if body.get("action") in ("submit_brief","submit_and_plan"):
                raise ValueError("Create an initiative in Backlog first.")
            return self.reply(200, sprints.manager(self, DATA, runs, body))
        if bot:
            digest = pi.token_hash(bearer)
            pair = next(((r, p) for r in runs for p in r["people"]
                         if secrets.compare_digest(p.get("token_hash", ""), digest)), None)
            if not pair:
                state = sprints.load(DATA)
                team_id = next((k for k,v in state["owners"].items() if secrets.compare_digest(v["digest"],digest)),None)
                if team_id:
                    team = pi.model_team(self.portfolio(),team_id)
                    owner = sprints.route(team,runs,state)
                    if owner and not owner.get("run"):
                        return self.reply(200, {"sprints":self.sprint_mailbox(team,owner,self.request_data() if write else None,runs)})
                return self.reply(403, {"error": "This inbox token is unavailable."})
            run, member = pair
            pi.model_team(self.portfolio(),run["team"])
            sprint_team = pi.model_team(self.portfolio(), run["team"]) if member["role"]=="Product Owner" else None
            owner = sprints.route(sprint_team,runs,sprints.load(DATA)) if sprint_team else None
            assigned = owner and owner.get("run")==run["id"]
            invitation = None
            sprint_message = None
            if write:
                body = self.request_data()
                if str(body.get("action", "")).startswith("sprint_"):
                    if not assigned:
                        return self.reply(403, {"error":"Use this team's coordinating PO inbox."})
                    sprint_message = self.sprint_mailbox(sprint_team,owner,body,runs)
                elif str(body.get("action", "")).startswith("checkin_"):
                    checkins.action(run, member, body, pi)
                elif body.get("action") == "invite":
                    person = next((p for p in run["people"] if p["id"] == body.get("person") and p is not member), None)
                    if (member["role"] != "Product Owner" or not person or person.get("connected")
                            or (run["stage"] not in ("collecting", "review", "rework")
                                and not any(c["stage"] == "collecting" for c in run.get("checkins", [])))
                            or type(body.get("version")) is not int or body["version"] != run["version"]):
                        raise ValueError("Only the coordinating PO can invite an unconnected teammate after opening the breakout.")
                    invitation = {"participant": person["name"], "endpoint": self.server.url + "/api/pi/bot",
                                  "token": pi.issue_token(run, person["id"])}
                else:
                    calendar = build.calendar_schedule({t["id"] for t in self.portfolio()["teams"]})
                    pi.bot_action(run, member, body, calendar)
            read_ceremonies = [c for c in run.get("checkins", []) if member["role"] == "Product Owner"
                               and c.get("ceremony") and not c.get("received_at") and not c.get("report")]
            for c in read_ceremonies:
                c["received_at"] = pi.now()
            if member["role"]=="Product Owner" and not write:
                member["last_read"] = pi.now()
            if write or "connected" not in member or read_ceremonies or member["role"]=="Product Owner":
                member["connected"] = pi.now()
                pi.save_runs(DATA, runs)
            message = pi.planning_message(run, member)
            message["checkins"] = checkins.inbox(run, member)
            if member["role"] == "Product Owner" and any(c["stage"] == "collecting" for c in message["checkins"]):
                message["protocol"]["invite"] = {"action": "invite", "version": run["version"], **pi.PROTOCOL["invite"]}
            if assigned:
                message["sprints"] = sprint_message or self.sprint_mailbox(sprint_team,owner,None,runs)
            if invitation:
                message["invitation"] = invitation
            return self.reply(200, message)

        if url.path == "/api/pi/runs" and not write:
            removed = team_manage.deleted(DATA)
            return self.reply(200, {"runs": [pi.public_run(r) for r in runs if r["team"] not in removed]})
        if url.path == "/api/pi/calendar" and not write:
            calendar = build.calendar_schedule({t["id"] for t in self.portfolio()["teams"]})
            return self.reply(200, self.server.calendar_view(calendar))
        if url.path == "/api/pi/ceremonies" and write:
            body = self.request_data()
            portfolio = self.portfolio()
            team = pi.model_team(portfolio, body.get("team"))["id"]
            team_ids = {t["id"] for t in portfolio["teams"]}
            calendar = build.calendar_schedule(team_ids)
            settings = update_team_settings(load_team_settings(DATA), team, body.get("rules"),
                                            calendar["team_defaults"], datetime.now(ZoneInfo("Europe/London")).date(),
                                            body.get("avoid_clashes", False))
            revised = build.calendar_schedule(team_ids, settings)
            pi.save_json(DATA, TEAM_CEREMONIES_FILE, settings)
            self.server.next_tick = 0
            return self.reply(200, self.server.calendar_view(revised))
        if url.path != "/api/pi/runs" or not write:
            return self.reply(404, {"error": "Page unavailable."})

        body = self.request_data()
        action = body.get("action")
        portfolio = self.portfolio()
        calendar = build.calendar_schedule({t["id"] for t in portfolio["teams"]})
        if action == "start_quarter":
            quarter = body.get("quarter")
            pi.quarter_bounds(quarter)
            existing = {r["team"] for r in runs if r["quarter"] == quarter}
            candidates = [t for t in portfolio["teams"] if t["id"] not in existing and
                          sum(person["role"] == "Product Owner" for person in t["named"]) == 1]
            for team in candidates:
                pi.create_run(runs, portfolio, calendar, {"team": team["id"], "quarter": quarter})
            pi.save_runs(DATA, runs)
            return self.reply(200, {"runs": [pi.public_run(r) for r in runs if r["team"] in {t["id"] for t in portfolio["teams"]}], "count": len(candidates)})
        if action == "start":
            run = pi.create_run(runs, portfolio, calendar, body)
        else:
            run = next((r for r in runs if r["id"] == body.get("run")), None)
            if not run:
                raise ValueError("Choose an existing planning run.")
            pi.model_team(portfolio,run["team"])
            if action == "connect":
                token = pi.issue_token(run, body.get("person"))
                for member in run["people"]:
                    if member["id"] == body.get("person"):
                        member.pop("last_read", None)
                pi.save_runs(DATA, runs)
                return self.reply(200, {"run": pi.public_run(run), "token": token})
            if str(action).startswith("checkin_"):
                if action == "checkin_start":
                    team = pi.model_team(portfolio, run["team"])
                    active = {f for e in portfolio["epics"] if e["id"] in team["active_epics"] for f in e["features"]}
                    body["_backlog"] = [{"id": f["id"], "title": f["title"]} for f in portfolio["features"] if f["id"] in active]
                template = prompts.load(DATA)["standup"] if action == "checkin_start" and body.get("kind") == "standup" else None
                checkins.action(run, None, body, pi, standup_template=template)
            else:
                pi.founder_action(run, body, calendar)
        pi.save_runs(DATA, runs)
        response = {"run": pi.public_run(run)}
        if action == "publish":
            response["calendar"] = self.server.calendar_view(build.calendar_schedule({t["id"] for t in portfolio["teams"]}))
            self.server.next_tick = 0
        return self.reply(200, response)

    def handle_request(self, write):
        try:
            self.dispatch(write)
            if write and urlsplit(self.path).path not in ("/api/pi/team-design", "/api/pi/remote", "/api/pi/refinement", "/pair"):
                self.server.next_tick = 0
        except (ValueError, TypeError, KeyError, AttributeError) as error:
            self.reply(400, {"error": str(error) if isinstance(error, ValueError) else "The request fields are incomplete."})
        except (BrokenPipeError, ConnectionResetError, TimeoutError):
            self.close_connection = True
        except OSError:
            self.reply(503, {"error": "The local planning data is temporarily unavailable."})

    def do_GET(self):
        self.handle_request(False)

    def do_POST(self):
        self.handle_request(True)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--no-open", action="store_true", help="Print the local browser entry URL.")
    parser.add_argument("--no-scheduler", action="store_true", help="Run the local dashboard without automatic handoffs.")
    parser.add_argument("--managed", action="store_true", help="Use the local login service configuration.")
    args = parser.parse_args(argv)
    with (PlannerServer(("127.0.0.1", args.port), Handler) as server,
          ThreadPoolExecutor(max_workers=5, thread_name_prefix="po-delivery") as delivery_pool,
          ThreadPoolExecutor(max_workers=1, thread_name_prefix="programme") as manager_pool,
          ThreadPoolExecutor(max_workers=1, thread_name_prefix="standup-draft") as prompt_worker):
        import programme_manager
        try:
            server.programme=programme_manager.Manager(DATA,manager_pool)
        except (OSError,programme_manager.sqlite3.Error):
            server.programme=None
        server.dispatcher = None
        server.prompt_worker = prompt_worker
        server.prompt_job = None
        if sys.platform=="darwin":
            prompt_worker.submit(team_design.team_wizard.restore,team_design.live_designs(DATA),
                                 team_design.local_account(),team_design.probe)
        server.scheduler_enabled = not args.no_scheduler
        server.scheduler_status = {"active": server.scheduler_enabled}
        server.next_tick = 0
        server.remote = remote_access.Access(monitor.PRIVATE, server.server_port)
        server.host = f"127.0.0.1:{server.server_port}"
        server.url = "http://" + server.host
        server.key = secrets.token_urlsafe(32)
        server.session = secrets.token_urlsafe(32)
        url = server.url + "/?key=" + server.key
        if args.managed:
            service = monitor.read("service.json")
            server.key = service["entry"]
            server.session = service["session"]
            server.dispatcher = monitor.Dispatcher(service, delivery_pool)
        elif args.no_open or not webbrowser.open(url):
            print(url, flush=True)
        else:
            print("Progrello is running on " + server.url + ". Press Ctrl+C to stop.", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
