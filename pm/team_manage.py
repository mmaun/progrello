"""Founder edits over generated teams. Keep delivery records and terminal identities intact."""
from datetime import datetime
from zoneinfo import ZoneInfo
from pathlib import Path
import hashlib
import json
import secrets

import pi_planning as pi
import team_host

FILE = "team_edits.json"


def edits(data):
    path = Path(data)/FILE
    return json.loads(path.read_text()) if path.exists() else {}


def deleted(data):
    return {key for key,entry in edits(data).items() if entry.get("deleted")}


def overlay(team, entry):
    if not entry:
        return team
    result = dict(team)
    for field in ("name","mission"):
        if field in entry:
            result[field] = entry[field]
    roles = entry.get("roles",{})
    people = entry.get("members",team.get("named",[]))
    result["named"] = [dict(p,role=roles.get(p["name"],p.get("role"))) for p in people]
    return result


def revision(team, entry):
    value = [team["name"],team.get("mission"),[(p["name"],p.get("role")) for p in team["named"]],
             entry.get("version")]
    return hashlib.sha256(json.dumps(value).encode()).hexdigest()


def active(data,key):
    import sprints
    state = sprints.load(Path(data))
    today = datetime.now(ZoneInfo("Europe/London")).date().isoformat()
    if any(b["team"]==key and b.get("phase")=="started" and (b.get("end") or today)>=today
           for b in state["boards"]):
        return "This team has a running sprint. Finish it before deleting the team."
    if any(b["team"]==key and b.get("planning",{}).get("state")=="running"
           for b in state.get("briefs",[])):
        return "Finish or pause sprint planning before deleting this team."
    return ""


def api(server,data,portfolio,saved,body):
    records = edits(data)
    action = body["action"]
    key = body.get("team")
    entry = records.get(key,{})
    if action=="deleted":
        return dict(teams=[dict(id=k,name=e["deleted_name"],version=e["version"])
                           for k,e in records.items() if e.get("deleted")])
    if action=="restore":
        if not entry.get("deleted") or entry["version"]!=body.get("version"):
            raise ValueError("Refresh the deleted teams list.")
        if any(t["name"].casefold()==entry["deleted_name"].casefold() for t in portfolio["teams"]):
            raise ValueError("Another team has this name. Rename it before restoring.")
        entry.pop("deleted")
        entry["version"]=secrets.token_hex(12)
        pi.save_json(data,FILE,records)
        if saved.get(key,{}).get("guided"):
            import team_wizard, team_design
            server.prompt_worker.submit(team_wizard.restore,{key:saved[key]},team_design.local_account(),team_design.probe)
        return dict(team=key)
    team = pi.model_team(portfolio,key)
    item = saved.get(key,{})
    connected = bool(item.get("host") or (server.dispatcher and
                     server.dispatcher.service.get("agents",{}).get(key)))
    locked = active(data,key)
    if key in getattr(server,"team_jobs",{}):
        raise ValueError("Wait for the team launch to finish.")
    version = revision(team,entry)
    if action=="manage":
        return dict(name=team["name"],mission=team.get("mission") or "",version=version,
                    people=[dict(name=p["name"],role=p.get("role") or "") for p in team["named"]],
                    linked=connected,locked=locked,designed=bool(item))
    if body.get("version")!=version:
        raise ValueError("This team changed. Reopen the editor to see the latest version.")
    if action=="delete":
        if body.get("confirm") is not True:
            raise ValueError("Confirm deletion first.")
        if locked:
            raise ValueError(locked)
        dispatch=server.dispatcher
        if connected and dispatch and (getattr(dispatch,"active",None) or getattr(dispatch,"parallel",{})):
            raise ValueError("A delivery is in progress. Retry once it returns.")
        entry.update(deleted=pi.now(),deleted_name=team["name"])
    elif action=="edit":
        name=team_host.clean(body["name"],64)
        mission=body["mission"]
        if not isinstance(mission,str) or len(mission)>1800:
            raise ValueError("Use a mission of up to 1,800 characters.")
        if any(t["id"]!=key and t["name"].casefold()==name.casefold() for t in portfolio["teams"]):
            raise ValueError("Another team already has this name.")
        old={p["name"]:p for p in team["named"]}
        people=body["people"]
        if not isinstance(people,list) or len(people)>max(100,len(old)):
            raise ValueError("Invalid roster.")
        roles={}
        members=[]
        for person in people:
            member=team_host.clean(person["name"],80)
            if member.casefold() in {n.casefold() for n in roles}:
                raise ValueError("Give each member a different name.")
            role=person["role"]
            if role=="" and member in old and not old[member].get("role"):
                role=None
            else:
                role=team_host.clean(role,48)
                if role.casefold() in ("po","product owner"):
                    role="Product Owner"
            roles[member]=role
            members.append(dict(old.get(member,dict(name=member,basis="approved",agent="claude",
                                                    programme=None,last_seen=None)),role=role))
        if list(roles.values()).count("Product Owner")>1:
            raise ValueError("Choose one Product Owner.")
        if locked and [(n,p.get("role")) for n,p in old.items()]!=list(roles.items()):
            raise ValueError("Roster changes are locked during active planning or a sprint.")
        if connected and (list(roles)!=list(old) or any((r=="Product Owner")!=(old[n].get("role")=="Product Owner")
                                                       for n,r in roles.items())):
            raise ValueError("Keep the paired sessions and Product Owner unchanged.")
        if item and not connected:
            team_host.roster(list(roles.values()))
            for i,p in enumerate(members):
                p["name"]="PO" if not i else f"Member {i}"
            roles={p["name"]:p["role"] for p in members}
        if [p["name"] for p in members]!=list(old) or "members" in entry:
            entry["members"]=members
        overrides=entry.get("roles",{}).copy()
        overrides.update({n:r for n,r in roles.items() if n not in old or r!=old[n].get("role")})
        entry.update(name=name,mission=" ".join(mission.split()),roles={n:r for n,r in overrides.items() if n in roles})
    else:
        raise ValueError("Unknown team change.")
    records[key]=dict(entry,version=secrets.token_hex(12))
    pi.save_json(data,FILE,records)
    return dict(team=key)
