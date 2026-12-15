"""Local PI planning state, validation and approved Calendar changes."""
from datetime import datetime, timezone
from hashlib import sha256
from pathlib import Path
import json
import os
import re
import secrets
import tempfile

from ceremony_schedule import iso_date, next_quarter, quarter_start

STATE_FILE = "pi_planning.json"
QUARTER = re.compile(r"(20\d{2})-Q([1-4])")


def read_runs(data):
    path = Path(data) / STATE_FILE
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else []


def save_json(data, filename, value):
    dest = Path(data) / filename
    fd, temp = tempfile.mkstemp(dir=dest.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as out:
            json.dump(value, out, ensure_ascii=False)
            out.flush()
            os.fsync(out.fileno())
        os.replace(temp, dest)
    finally:
        Path(temp).unlink(missing_ok=True)


def save_runs(data, runs):
    save_json(data, STATE_FILE, runs)


def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def token_hash(token):
    return sha256(token.encode()).hexdigest()


def text(value, limit=1000):
    if not isinstance(value, str) or not value.strip() or len(value) > limit:
        raise ValueError(f"Enter text up to {limit} characters.")
    return value.strip()


def rows(value, limit=20):
    if not isinstance(value, list) or len(value) > limit:
        raise ValueError(f"Expected a list of up to {limit} entries.")
    return value


def quarter_bounds(quarter):
    match = QUARTER.fullmatch(quarter or "")
    if not match:
        raise ValueError("Choose a quarter such as 2027-Q1.")
    start = iso_date(f"{match[1]}-{(int(match[2])-1)*3+1:02d}-01")
    return start, next_quarter(start)


def model_team(portfolio, team_id):
    team = next((t for t in portfolio.get("teams", []) if t["id"] == team_id), None)
    if team is None:
        raise ValueError("Choose a programme from Teams.")
    return team


def nominated_members(team):
    return [{"name": s["name"], "role": s["role"] or "Contributor"} for s in team["named"]]


def create_run(runs, portfolio, calendar, body):
    team = model_team(portfolio, body.get("team"))
    quarter = body.get("quarter")
    start, stop = quarter_bounds(quarter)
    if any(r["team"] == team["id"] and r["quarter"] == quarter for r in runs):
        raise ValueError("A run already exists for that team and quarter.")
    members = nominated_members(team)
    if len([m for m in members if m["role"] == "Product Owner"]) != 1:
        raise ValueError("The team needs one named Product Owner before planning can start.")
    epics = [e for e in portfolio["epics"] if e["id"] in team["active_epics"]]
    feature_ids = {f for e in epics for f in e["features"]}
    backlog = [{"id": f["id"], "title": f["title"]} for f in portfolio["features"] if f["id"] in feature_ids]
    ceremonies = [e for e in calendar["events"] if start.isoformat() <= e["start"] < stop.isoformat()
                  and e.get("programme") in (None, team["id"]) and e.get("cadence_id")]
    run = dict(id=secrets.token_hex(8), team=team["id"], name=team["name"], quarter=quarter,
               created=now(), version=0, stage="briefing", draft=None, published=None, brief=None,
               people=[dict(m, id=f"member-{index}", input=None, vote=None) for index, m in enumerate(members, 1)],
               decisions=[], context=dict(vision=portfolio["strategy"]["vision"],
                   priorities=[{"id": e["id"], "title": e["title"], "outcome": e.get("outcome")} for e in epics],
                   backlog=backlog,
                   ceremonies=[{k: e[k] for k in ("type", "title", "start", "end", "cadence_id", "programme", "sprint") if k in e}
                               for e in ceremonies if e["type"] != "daily-scrum"]))
    runs.append(run)
    return run


def public_run(run):
    return {**run, "people": [{k: v for k, v in p.items() if k != "token_hash"} for p in run["people"]]}


def issue_token(run, person_id):
    member = next((m for m in run["people"] if m["id"] == person_id), None)
    if member is None:
        raise ValueError("This inbox is unavailable.")
    token = secrets.token_urlsafe(32)
    member["token_hash"] = token_hash(token)
    member["invited"] = now()
    member.pop("connected", None)
    return token


def calendar_patch(run, proposed, calendar):
    """Resolve the reviewed Calendar proposal against current event IDs."""
    start, stop = quarter_bounds(run["quarter"])
    by_id = {e["cadence_id"]: e for e in calendar["events"] if e.get("cadence_id")}
    changes = []
    seen = set()
    scheduled = {(e["type"], e.get("programme"), e["start"]) for e in calendar["events"]}
    for event in rows(proposed, 40):
        key = event.get("cadence_id")
        old = by_id.get(key) if key else None
        if key and (not old or key in seen or old.get("programme") not in (None, run["team"])
                    or quarter_start(iso_date(old["start"])) != start
                    or old.get("status") == "actual" or old.get("pi_run")):
            raise ValueError("Choose an unpublished cadence occurrence from this quarter and team.")
        if key:
            seen.add(key)
        kind = old["type"] if old else event.get("type")
        if kind not in calendar["types"]:
            raise ValueError("Choose a ceremony type from Calendar.")
        programme = run["team"] if calendar["types"][kind]["scope"] == "Team" else None
        first = iso_date(event["start"])
        last = iso_date(event.get("end", event["start"]))
        if not start <= first <= last < stop:
            raise ValueError("Ceremony dates must be within the selected quarter.")
        slot = (kind, programme, first.isoformat())
        if slot in scheduled and (not old or old["start"] != slot[2]):
            raise ValueError("This ceremony already has an entry on that date.")
        scheduled.add(slot)
        change = dict(type=kind, title=old["title"] if old else text(event.get("title"), 140),
                      start=first.isoformat(), end=last.isoformat(), status="planned", pi_run=run["id"])
        if programme:
            change["programme"] = programme
        if old:
            change.update(cadence_id=key, previous_start=old["start"], previous_end=old.get("end", old["start"]))
            if old.get("sprint"):
                change["sprint"] = old["sprint"]
        for field in ("time", "sprint_goal"):
            if event.get(field):
                change[field] = text(event[field])
            elif old and old.get(field):
                change[field] = old[field]
        changes.append(change)
    return changes


def final_plan(run, body, calendar):
    objectives = [dict(outcome=text(o.get("outcome")), measure=text(o.get("measure")),
                       commitment=o.get("commitment")) for o in rows(body.get("objectives"), 12)]
    if not objectives or any(o["commitment"] not in ("committed", "uncommitted") for o in objectives):
        raise ValueError("Supply measurable objectives with committed or uncommitted classifications.")
    board = [dict(work=text(item.get("work"), 180), sprint=text(item.get("sprint"), 60),
                  owner=text(item.get("owner"), 100),
                  dependencies=[text(d, 260) for d in rows(item.get("dependencies", []), 10)])
             for item in rows(body.get("board"), 32)]
    if not board:
        raise ValueError("Include at least one work item and its planned sprint on the board.")
    risks = [dict(risk=text(item.get("risk")), disposition=item.get("disposition"),
                  owner=text(item.get("owner"), 100), action=text(item.get("action")))
             for item in rows(body.get("risks"))]
    if any(item["disposition"] not in ("resolved", "owned", "accepted", "mitigated") for item in risks):
        raise ValueError("Give each risk a ROAM disposition.")
    proposed = body.get("calendar", [])
    preview = calendar_patch(run, proposed, calendar)
    return dict(objectives=objectives, board=board, risks=risks, capacity=text(body.get("capacity")),
                load=text(body.get("load")), questions=[text(q) for q in rows(body.get("questions", []))],
                calendar=proposed, preview=preview)


PROTOCOL = {
    "open_breakout": {"brief": "planning instructions for the team", "assignments": {"member-id": "role-specific task"}},
    "input": {"capacity": "known capacity or unknown", "load": "suggested load or unknown", "notes": "recommendations and evidence",
              "dependencies": ["dependency or work item ID"], "risks": ["risk"]},
    "followup": {"person": "participant ID", "question": "clarification or revised request"},
    "invite": {"person": "teammate participant ID"},
    "draft": {"objectives": [{"outcome": "measurable outcome", "measure": "success criterion", "commitment": "committed or uncommitted"}],
              "board": [{"work": "backlog ID and title", "owner": "work owner", "sprint": "planned sprint", "dependencies": ["work ID or dependency"]}],
              "risks": [{"risk": "description", "disposition": "resolved, owned, accepted or mitigated", "owner": "responsible role", "action": "response"}],
              "capacity": "team capacity summary", "load": "planned load summary", "questions": ["unresolved founder question"],
              "calendar": [{"cadence_id": "existing occurrence to move", "start": "YYYY-MM-DD", "end": "optional inclusive YYYY-MM-DD",
                            "time": "optional time with timezone",
                            "_new": "For a new ceremony omit cadence_id and include type and title."}]},
    "vote": {"score": "integer 1–5", "reason": "required for a score below 3"},
}


def planning_message(run, member):
    po = member["role"] == "Product Owner"
    waiting = run["stage"] == "briefing" and not po
    if run["stage"] == "published":
        task = "Read the founder-approved plan. The planning run is complete."
    elif run["stage"] == "briefing" and po:
        task = "Coordinate your team. Review the planning context, write a team brief and assign each participant a planning task. Submit open_breakout to deliver their prompts."
    elif waiting:
        task = "Waiting for your Product Owner to open the team breakout."
    elif member["input"] is None:
        task = (member.get("assignment") or "Give the Product Owner your planning input.") + " Include capacity, likely load, dependencies, risks and trade-offs. Label unknowns."
    elif run["stage"] == "review" and member["vote"] is None:
        task = "Review this draft and submit your own confidence vote from 1 to 5. Explain any vote below 3."
    elif po and all(m["input"] is not None for m in run["people"]):
        task = "Synthesize team input and founder decisions into the plan. Request a team follow-up if needed or submit a draft with objectives, sprint board, ROAM risks and calendar proposals. Escalate open decisions through questions."
    else:
        task = "Your input is with the Product Owner. Check the inbox for any follow-up or a draft to review."
    actions = []
    if po and run["stage"] == "briefing":
        actions.append("open_breakout")
    if run["stage"] in ("collecting", "rework") and member["input"] is None:
        actions.append("input")
    if po and run["stage"] in ("collecting", "review", "rework"):
        actions.extend(("followup", "invite"))
        if all(p["input"] for p in run["people"]):
            actions.append("draft")
    if run["stage"] == "review" and member["vote"] is None:
        actions.append("vote")
    return dict(run=run["id"], programme=run["name"], quarter=run["quarter"], version=run["version"],
                role=member["role"], stage=run["stage"], task=task, context=None if waiting else run["context"],
                guidance="Use the context, replies and attachments as planning evidence. Handle only planning work in this inbox.",
                protocol={action: {"action": action, "version": run["version"], **PROTOCOL[action]} for action in actions},
                team_brief=run["brief"], participants=[{"id": m["id"],"role": m["role"],"name": m["name"]}
                    for m in run["people"] if m is not member] if po else [],
                decisions=run["decisions"], draft=run["draft"], published=run["published"],
                replies={m["id"]: m["input"] for m in run["people"] if m["input"] is not None}
                if po else {}, own_input=member["input"], own_vote=member["vote"])


def bot_action(run, member, body, calendar):
    if run["stage"] == "published":
        raise ValueError("This planning run is published.")
    if type(body.get("version")) is not int or body["version"] != run["version"]:
        raise ValueError("The plan changed. Read the inbox again.")
    action = body.get("action")
    po = member["role"] == "Product Owner"
    if action == "open_breakout" and po and run["stage"] == "briefing":
        assignments = body.get("assignments")
        others = {p["id"]: p for p in run["people"] if p is not member}
        if not isinstance(assignments, dict) or assignments.keys() != others.keys():
            raise ValueError("Assign a task to each of your team members.")
        run["brief"] = text(body.get("brief"), 2800)
        for key, person in others.items():
            person["assignment"] = text(assignments[key])
        run["stage"] = "collecting"
        run["version"] += 1
    elif action == "input" and run["stage"] in ("collecting", "rework") and member["input"] is None:
        member["input"] = dict(capacity=text(body.get("capacity")), load=text(body.get("load")),
                               notes=text(body.get("notes")), dependencies=[text(x) for x in rows(body.get("dependencies", []))],
                               risks=[text(x) for x in rows(body.get("risks", []))])
    elif action == "followup" and po and run["stage"] in ("collecting", "review", "rework"):
        person = next((p for p in run["people"] if p["id"] == body.get("person") and p is not member), None)
        if not person:
            raise ValueError("Choose a teammate for the follow-up.")
        person["assignment"] = text(body.get("question"))
        if person["input"] is not None:
            person.setdefault("prior_inputs", []).append(person["input"])
        person["input"] = None
        run["stage"] = "rework" if run["draft"] else "collecting"
        run["version"] += 1
    elif action == "draft" and po and run["stage"] in ("collecting", "review", "rework") and all(p["input"] for p in run["people"]):
        run["draft"] = final_plan(run, body, calendar)
        run["stage"] = "review"
        run["version"] += 1
        for p in run["people"]:
            p["vote"] = None
    elif action == "vote" and run["stage"] == "review" and member["vote"] is None:
        score = body.get("score")
        if type(score) is not int or not 1 <= score <= 5:
            raise ValueError("Vote with an integer from 1 to 5.")
        member["vote"] = dict(score=score, reason=text(body.get("reason")) if score < 3 or body.get("reason") else "")
    else:
        raise ValueError("That action is unavailable at this stage.")


def founder_action(run, body, calendar):
    if run["stage"] == "published":
        raise ValueError("This planning run is published.")
    if body.get("version") != run["version"]:
        raise ValueError("The plan changed. Reload it before making a decision.")
    action = body.get("action")
    if action in ("decision", "rework"):
        run["decisions"].append(dict(at=now(), kind=action, note=text(body.get("note"))))
        if run["draft"]:
            run["stage"] = "rework"
            run["version"] += 1
        return
    if action != "publish" or run["stage"] != "review" or run["draft"]["questions"]:
        raise ValueError("Resolve open founder questions and review the final draft before publishing.")
    votes = [p["vote"]["score"] for p in run["people"] if p["vote"] is not None]
    if len(votes) != len(run["people"]) or sum(votes) < 3*len(votes):
        raise ValueError("Publishing requires all confidence votes and an average of at least 3.")
    values = body.get("values")
    if (not isinstance(values, list) or len(values) != len(run["draft"]["objectives"])
            or any(type(v) is not int or not 1 <= v <= 10 for v in values)):
        raise ValueError("Assign a business value from 1 to 10 to each objective.")
    changes = calendar_patch(run, run["draft"]["calendar"], calendar)
    if changes != run["draft"]["preview"]:
        raise ValueError("Calendar changed since review. Ask the PO to submit an updated draft.")
    run["published"] = dict(at=now(), values=values, calendar=changes)
    run["stage"] = "published"


def published_calendar(calendar, runs):
    changes = [e for r in runs if r["published"] for e in r["published"]["calendar"]]
    replaced = {e["cadence_id"] for e in changes if e.get("cadence_id")}
    sprint_windows = {e["cadence_id"]: {"sprint_start": e["sprint_start"], "sprint_end": e["sprint_end"]}
                      for e in calendar["events"] if e.get("cadence_id") in replaced and e.get("sprint_start")}
    updated = [sprint_windows.get(e.get("cadence_id"), {}) | e for e in changes]
    return {**calendar, "events": [e for e in calendar["events"] if e.get("cadence_id") not in replaced] + updated}
