"""Queue due Calendar ceremonies in existing team PO inboxes."""
from datetime import time, datetime, timezone
from zoneinfo import ZoneInfo
from hashlib import sha256
import re

DEFAULT_TIMES = {
    "pi-planning": "09:00", "daily-scrum": "09:30", "sprint-planning": "10:00",
    "refinement": "11:00", "art-sync": "11:30", "po-sync": "11:30",
    "scrum-of-scrums": "12:00", "sprint-review": "14:00", "system-demo": "14:30",
    "sprint-retrospective": "15:00", "inspect-adapt": "15:30",
    "pre-pi-planning": "10:00", "post-pi-planning": "10:00", "solution-demo": "14:30",
}
PROMPT_KEYS = {
    "sprint-planning": "sprint-planning",
    "refinement": "backlog-refinement",
    "sprint-review": "sprint-review",
    "sprint-retrospective": "sprint-retrospective",
}
BRIEFS = {
    "sprint-planning": "Agree a Sprint Goal and work the team can take on. Return the proposed scope, capacity and dependencies.",
    "refinement": "Review upcoming backlog items. Return clarified scope, unresolved questions, dependencies and items ready to plan.",
    "sprint-review": "Review evidence of delivered work against the Sprint Goal. Return feedback, unfinished work and follow-ups.",
    "sprint-retrospective": "Ask what worked and what should change. Return a short list of improvements and owners.",
    "system-demo": "Gather evidence for the shared System Demo. Return what is integrated, demo readiness and open issues.",
    "art-sync": "Review progress towards PI objectives, escalations and cross-team dependencies.",
    "inspect-adapt": "Review PI outcomes, material problems, root causes and improvement actions.",
    "pi-planning": "Coordinate this team's PI Planning and bring open decisions and the draft to the founder.",
}


def event_key(event):
    if event.get("cadence_id"):
        return event["cadence_id"]
    parts = (event["type"], event.get("programme", "shared"), event["start"], event["title"])
    return "manual/" + sha256("\n".join(parts).encode()).hexdigest()[:24]


def event_time(event):
    """Accept structured times rendered by settings and simple London labels."""
    label = event.get("time", "").strip()
    if label:
        match = re.fullmatch(r"((?:[01]\d|2[0-3]):[0-5]\d)(?: (?:London time|Europe/London))?", label, re.I)
        return time.fromisoformat(match[1]) if match else None
    default = DEFAULT_TIMES.get(event["type"])
    return time.fromisoformat(default) if default else None


def predates_team(team, ceremony):
    """The cadence is London local time. Compare scheduled start, not enqueue time."""
    if not team.get("team_created_at") or not ceremony:
        return False
    try:
        created = datetime.fromisoformat(team["team_created_at"])
        if created.tzinfo is None:
            return False
        scheduled = datetime.fromisoformat(ceremony["date"]+"T"+ceremony["time"])
        scheduled = scheduled.replace(tzinfo=ZoneInfo("Europe/London"))
        return scheduled.astimezone(timezone.utc) < created
    except (KeyError,TypeError,ValueError):
        return False


def skip_early(runs, teams):
    changed = False
    for run in runs:
        team = teams.get(run["team"],{})
        for check in list(run.get("checkins",[])):
            if (check.get("stage")=="queued" and not check.get("replies") and not check.get("report")
                    and not check.get("planning_brief") and predates_team(team,check.get("ceremony"))):
                run.setdefault("skipped_checkins",[]).append(dict(check,stage="skipped",
                    reason="Scheduled before the team was created"))
                run["checkins"].remove(check)
                changed = True
    return changed


def run_clock(runs, portfolio, calendar, clock, pi, checkins, *, prompt_templates=None):
    """Process each due occurrence once. The caller persists the run changes atomically."""
    prompt_templates = prompt_templates or {}
    today = clock.date().isoformat()
    quarter = f"{clock.year}-Q{(clock.month - 1)//3+1}"
    seen = {(r["team"], c["ceremony"]["key"]) for r in runs for c in r.get("checkins", []) if c.get("ceremony")}
    teams = {t["id"]: t for t in portfolio.get("teams", [])}
    blockers = []
    changed = skip_early(runs, teams)
    due = []
    for event in calendar["events"]:
        if event["start"] != today or event["status"] in ("actual", "tentative"):
            continue
        planned = event_time(event)
        if planned is None:
            blockers.append({"ceremony": event["title"], "team": event.get("programme"), "reason": "London start time needed"})
        elif planned <= clock.time():
            due.append((planned, event))
    for planned, event in sorted(due, key=lambda pair: (pair[0], event_key(pair[1]))):
        key = event_key(event)
        # Keep the date on the calendar. The founder starts the actual planning session.
        if event["type"]=="sprint-planning":continue
        targets = [event["programme"]] if event.get("programme") else list(teams)
        for target in targets:
            if target not in teams or (target, key) in seen:
                continue
            team = teams[target]
            if predates_team(team,dict(date=today,time=planned.strftime("%H:%M"))):
                continue
            candidates = [p for p in team["named"] if p["role"] == "Product Owner"]
            if len(candidates) != 1:
                blockers.append({"ceremony": event["title"], "team": target, "reason": "Named Product Owner needed"})
                continue
            po_name = candidates[0]["name"]
            team_runs = [r for r in runs if r["team"] == target]
            current_run = next((r for r in team_runs if r["quarter"] == quarter), None)
            matching = [(r, p) for r in team_runs for p in r["people"]
                        if p["role"] == "Product Owner" and p["name"] == po_name]
            current_po = next((p for r, p in matching if r is current_run), None)
            reachable = [(r, p) for r, p in matching if p.get("connected") and p.get("token_hash")]
            if not current_run and (not reachable or event["type"] == "pi-planning"):
                current_run = pi.create_run(runs, portfolio, calendar, {"team": target, "quarter": quarter})
                current_po = next(p for p in current_run["people"] if p["role"] == "Product Owner")
                changed = True
            if current_po and (current_po.get("connected") or not reachable):
                inbox = current_run
            elif reachable:
                inbox = max(reachable, key=lambda pair: pair[0]["created"])[0]
            else:
                blockers.append({"ceremony": event["title"], "team": target, "reason": "PO roster differs from existing inbox"})
                continue

            line = "" if event["type"] == "daily-scrum" else BRIEFS.get(
                event["type"], f"Coordinate {event['title']} with the team and return outcomes, issues and actions.")
            template = prompt_templates.get(PROMPT_KEYS.get(event["type"]))
            if template:
                line = template["prompt"]
            if event["type"] == "pi-planning" and current_run is not inbox:
                line += f" Open the {quarter} PI run to prepare its formal plan."
            active = {f for epic in portfolio["epics"] if epic["id"] in team["active_epics"] for f in epic["features"]}
            backlog = [{"id": f["id"], "title": f["title"]} for f in portfolio["features"] if f["id"] in active]
            ceremony = dict(key=key, type=event["type"], title=event["title"], date=today,
                            time=planned.strftime("%H:%M"), quarter=quarter, sprint=event.get("sprint"))
            approve_against = current_run if current_run and current_run.get("published") else None
            checkins.queue(inbox, "standup" if event["type"] == "daily-scrum" else "ceremony", line, backlog, pi,
                           ceremony=ceremony, baseline_run=approve_against, standup_template=prompt_templates.get("standup"))
            seen.add((target, key))
            changed = True
    return changed, blockers
