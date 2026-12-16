"""Local team proposals, explicit founder approval and verified host enrolment."""
import json
import os
import secrets
import re
from pathlib import Path
from http.client import HTTPConnection, HTTPException

import estimate_worker as worker
import pi_planning as pi
import prompt_repository
import team_host
import team_manage
import team_wizard
import sys

FILE = "designed_teams.json"


def designs(data):
    path = Path(data) / FILE
    return json.loads(path.read_text()) if path.exists() else {}


def merge(data, portfolio):
    known = {t["id"] for t in portfolio["teams"]}
    saved = designs(data)
    portfolio["teams"].extend(v["team"] for k,v in saved.items() if k not in known)
    approvals = {k:v["approved"] for k,v in saved.items() if v.get("approved")}
    for team in portfolio["teams"]:
        if team["id"] in approvals:
            team["team_created_at"] = approvals[team["id"]]
    records = team_manage.edits(data)
    portfolio["teams"] = [team_manage.overlay(t,records.get(t["id"])) for t in portfolio["teams"]
                          if not records.get(t["id"],{}).get("deleted")]
    return portfolio


def live_designs(data):
    removed = team_manage.deleted(data)
    return {k:v for k,v in designs(data).items() if k not in removed}


def question_only(message):
    # A question about the proposal must never silently rewrite it.
    text = re.sub(r"^(?:please|so|ok|hey|actually)[, ]+", "", message.strip(), flags=re.I)
    if re.match(r"(?:can|could|would|will) you (?:please )?(?:add|remove|replace|rename|change|reduce|make|drop|use|swap|keep)\b", text, re.I):
        return False
    return bool(text.endswith("?") or re.match(
        r"(?:why|what|how|when|where|who|which|explain|justify|is|are|do|does|would|should|can|could|tell me|walk me through)\b", text, re.I))


def propose(brief, previous, message="", history=None):
    followup = bool(previous and message)
    explain = followup and question_only(message)
    fields = {}
    if followup:
        if not explain:
            fields["action"] = dict(type="string",enum=["answer","revise"])
        fields["reply"] = dict(type="string")
    if not explain:
        fields.update(name=dict(type="string"),roles=dict(type="array",items=dict(type="string"),
                                                            minItems=1,maxItems=11))
    system = ("Help a founder design a small team. The mission, roster and conversation are context. "
              "Never run commands. For a new team, give a short deliverable-specific name and specialist "
              "job titles, one per person, including development and QA for software. "
              "Exclude the Product Owner from the roles array because the planner always adds one. ")
    if followup:
        system += ("Answer the latest message directly in 1-3 short sentences in plain English. "
                   "Base your answer on this mission and the actual roles. Explain trade-offs and a leaner "
                   "option for staffing questions. Don't invent evidence about capacity or deadlines. ")
        if explain:
            system += "This is a question. Explain the recommendation without changing the team."
        else:
            system += ("Only revise when explicitly requested. Preserve unaffected roles and the team name. "
                       "Return the complete revised roster, including repeated titles for multiple people. "
                       "For questions choose answer. Otherwise choose revise and summarize the change.")
    query = dict(model=prompt_repository.DRAFT_MODEL, stream=False,
        format=dict(type="object",properties=fields,required=list(fields)), system=system,
        prompt=json.dumps(dict(mission=brief,previous=previous,conversation=history or [],message=message)),
        options=dict(temperature=0.1,num_predict=450))
    client = HTTPConnection("127.0.0.1",11434,timeout=65)
    try:
        client.request("POST","/api/generate",json.dumps(query),{"Content-Type":"application/json"})
        result = json.loads(json.loads(client.getresponse().read(65536))["response"])
        reply = team_host.clean(" ".join(result["reply"].split()),1200) if followup else ""
        if explain or (followup and result.get("action")!="revise"):
            return dict(**previous,source="Local AI",reply=reply,changed=False)
        roles = [r for r in result["roles"] if r.lower().strip() not in ("product owner","po")]
        proposal = dict(name=team_host.clean(result["name"],64),roles=team_host.roster(["Product Owner",*roles]))
        changed = proposal != previous
        if followup and not changed:
            reply = "The proposed roster is unchanged. "+reply
        return dict(**proposal,source="Local AI",reply=reply,changed=changed)
    except (HTTPException,OSError,ValueError,KeyError,TypeError,AttributeError):
        if followup:
            return dict(**previous,source="Local AI unavailable",changed=False,
                        reply="I couldn’t get a usable answer from the local model. Your team is unchanged. Try again or edit the team manually.")
        return dict(name=previous.get("name") or "New team",
                    roles=previous.get("roles") or ["Product Owner","Developer","QA Engineer"],
                    source="Local AI unavailable · edit this draft manually")
    finally:
        client.close()


def local_account():
    import pwd
    return pwd.getpwuid(os.getuid()).pw_name


def probe(account,profile="default"):
    import pwd
    try:
        uid = pwd.getpwnam(team_host.clean(account,80)).pw_uid
        target = dict(uid=uid, socket=team_host.address(uid, os.getuid(),profile))
        result = worker.request(target, dict(operation="team_probe"))
        if result["account"] != account or not result["host"]:
            raise ValueError()
        return dict(target=target,profile=profile, **{k:result[k] for k in ("host","account","workspace")})
    except (KeyError,OSError,ValueError):
        raise ValueError("Host unavailable. Start the host in the selected account and check the username.") from None


def connect(item,reopen=False):
    host = item["host"]
    if probe(host["account"],host["profile"]) != host:
        raise ValueError("The account or folder changed. Launch stopped.")
    team = item["team"]
    return worker.request(host["target"],dict(operation="team_reopen" if reopen else "team_create", team=team["id"],
        host=host["host"], name=team["name"], roles=[p["role"] for p in team["named"]], mission=team["mission"]))


def register(server, item, result, data, portfolio):
    import po_monitor
    t = item["team"]
    if set(result["peers"]) != {p["name"] for p in t["named"]}:
        raise ValueError("Host returned an incomplete team.")
    if server.dispatcher:
        from datetime import datetime
        from zoneinfo import ZoneInfo
        import build
        now = datetime.now(ZoneInfo("Europe/London"))
        quarter = f"{now.year}-Q{(now.month-1)//3+1}"
        runs = pi.read_runs(data)
        run = next((r for r in runs if r["team"]==t["id"] and r["quarter"]==quarter),None)
        if not run:
            run = pi.create_run(runs,portfolio,build.calendar_schedule({t["id"]}),
                                dict(team=t["id"],quarter=quarter))
        owner = next(m for m in run["people"] if m["role"]=="Product Owner")
        if not owner.get("token_hash"):
            pi.issue_token(run,owner["id"])
            pi.save_runs(data,runs)
        service = server.dispatcher.service
        agents = service["agents"]
        target = item["host"]["target"]
        entry = dict(description=t["name"], since=item["approved"],
            po_terminal=dict(**target,role="PO",peer=result["peers"]["PO"]),
            engineering=dict(policy=dict(hours_per_day=16,timezone="Europe/London"),
                members={n:dict(target) for n in result["peers"] if n!="PO"}))
        if t["id"] in agents and agents[t["id"]]["po_terminal"] != entry["po_terminal"]:
            raise ValueError("This team already has a different connection.")
        if t["id"] not in agents:
            pi.save_json(po_monitor.PRIVATE,"service.json",dict(service,agents={**agents,t["id"]:entry}))
            agents[t["id"]] = entry


def inspect(item):
    if probe(item["host"]["account"],item["host"]["profile"]) != item["host"]:
        raise ValueError("The paired account or folder changed.")
    return worker.request(item["host"]["target"],dict(operation="identities",team=item["team"]["id"]))


def finish(server,data):
    # Only the planner thread commits results, even after the browser closes.
    for key, future in list(getattr(server,"team_jobs",{}).items()):
        if not future.done():
            continue
        del server.team_jobs[key]
        try:
            saved = designs(data)
            item = saved[key]
            result = future.result()
            portfolio = merge(data,json.loads((Path(data)/"portfolio.json").read_text()))
            register(server,item,result,data,portfolio)
            if server.dispatcher:
                import connections
                connections.check_links(server.dispatcher,key)
            item["peers"] = result["peers"]
            item["failed"] = result["failed"]
            pi.save_json(data,FILE,saved)
        except (OSError,KeyError,ValueError,TypeError,StopIteration):
            # A missing receipt is recoverable through the idempotent launch action.
            import traceback
            traceback.print_exc()


def is_guided(host):
    return bool(host and host["account"]==local_account() and host["profile"] in team_wizard._children)


def api(server,data,portfolio,body):
    action = body.get("action")
    saved = designs(data)
    if action in ("manage","edit","delete","restore","deleted"):
        return team_manage.api(server,data,portfolio,saved,body)
    removed = team_manage.deleted(data)
    if body.get("team") in removed:
        raise ValueError("Restore the team before reconnecting it.")
    if action == "setup":
        return dict(planner=local_account(), guided=sys.platform=="darwin", managed=bool(server.dispatcher),
                    profiles=list({(x["host"]["account"],x["host"]["profile"]):dict(
                        account=x["host"]["account"],profile=x["host"]["profile"],workspace=x["host"]["workspace"])
                        for k,x in saved.items() if k not in removed and x.get("host")}.values()))
    if action in ("pick_folder","folder_status"):
        return team_wizard.request(server,body,local_account(),probe)
    if action == "probe":
        try:
            info = probe(body.get("account"),body.get("profile","default"))
        except ValueError:
            if sys.platform=="darwin" and body.get("account")==local_account() and not body.get("external"):
                return team_wizard.request(server,body,local_account(),probe)
            raise
        return {k:v for k,v in info.items() if k!="target"}
    if action == "suggest":
        task = getattr(server,"team_draft",None)
        if task and not task[1].done():
            raise ValueError("A recommendation is in progress. Try again shortly.")
        text = team_host.clean(body.get("mission"),1800)
        prev = body.get("previous") or {}
        if prev:
            prev = dict(name=team_host.clean(prev["name"],64),roles=team_host.roster(prev["roles"]))
        message = team_host.clean(body["message"],1800) if prev and body.get("message") else ""
        history = [dict(question=team_host.clean(turn["question"],1800),
                        answer=team_host.clean(turn["answer"],1200)) for turn in body.get("history",[])[-4:]]
        server.team_draft = (secrets.token_hex(12),server.prompt_worker.submit(propose,text,prev,message,history))
        return dict(job=server.team_draft[0])
    if action == "draft":
        task = getattr(server,"team_draft",None)
        if not task or task[0]!=body.get("job"):
            raise ValueError("Please resend your brief.")
        return task[1].result() if task[1].done() else dict(waiting=True)
    if action == "approve":
        name = team_host.clean(body["name"],64)
        roles = team_host.roster(body["roles"])
        mission = team_host.clean(body["mission"],1800)
        if any(t["name"].casefold()==name.casefold() for t in portfolio["teams"]):
            raise ValueError("That team already exists. Open it from Teams.")
        host = None
        if body.get("launch") is True:
            host = probe(body["account"],body.get("profile","default"))
            if host["host"]!=body.get("host") or host["workspace"]!=body.get("workspace"):
                raise ValueError("Check the account and workspace again.")
        key = "team-"+secrets.token_hex(8)
        people = [dict(name="PO" if not i else f"Member {i}",role=role,basis="approved",
                       agent="claude",programme=None,last_seen=None) for i,role in enumerate(roles)]
        team = dict(id=key,name=name,mission=mission,named=people,workspace=[],active_epics=[],completed_epics=[],
                    roster=None,designed=True)
        saved[key] = dict(team=team,approved=pi.now(),host=host,guided=is_guided(host))
        pi.save_json(data, FILE, saved)
        if host:
            server.team_jobs = getattr(server,"team_jobs",{})
            server.team_jobs[key] = server.prompt_worker.submit(connect,saved[key])
        return dict(team=key, launch=bool(host))
    key = body.get("team")
    item = saved.get(key)
    if not item:
        raise ValueError("Open an approved team.")
    if action=="attach" and not item["host"]:
        host = probe(body["account"],body.get("profile","default"))
        if host["host"] != body.get("host") or host["workspace"] != body.get("workspace"):
            raise ValueError("Check the host again.")
        item["team"] = pi.model_team(portfolio,key)
        item["host"] = host
        item["guided"] = is_guided(host)
        pi.save_json(data,FILE,saved)
    if not item["host"]:
        return dict(unpaired=True)
    if not hasattr(server,"team_jobs"):
        server.team_jobs = {}
    jobs = server.team_jobs
    if action=="reopen" and key not in jobs:
        if not item.get("peers") or not item.get("guided") or body.get("confirm") is not True:
            raise ValueError("Confirm reopening the paired sessions first.")
        getattr(server,"team_checks",{}).pop(key,None)
        jobs[key] = server.prompt_worker.submit(connect,item,True)
    if action in ("launch","attach") and key not in jobs:
        jobs[key] = server.prompt_worker.submit(connect,item)
    if action not in ("launch","attach","status","reopen"):
        raise ValueError("Unknown team action.")
    if key in jobs:
        return dict(waiting=True)
    if not item.get("peers"):
        return dict(retry=True)
    if not hasattr(server,"team_checks"):
        server.team_checks = {}
    checks = server.team_checks
    if key not in checks:
        checks[key] = server.prompt_worker.submit(inspect,item)
    if not checks[key].done():
        return dict(checking=True)
    rows = checks.pop(key).result()
    if server.dispatcher:
        import connections
        connections.finish_links(server.dispatcher)
        connections.check_links(server.dispatcher,key)
        for name,row in rows.items():
            row['exchange']=connections.health(server.dispatcher,key,name)
    labels=team_host.session_labels(item["host"]["workspace"],item["team"]["name"],
                                    [p["role"] for p in item["team"]["named"]])
    return dict(rows=rows,labels=labels,guided=bool(item.get("guided")), failed=item.get("failed",[]),managed=bool(server.dispatcher))
