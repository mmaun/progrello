"""Generate the local calendar's workday-based planning cadence."""
from datetime import date, timedelta
from pathlib import Path
from collections import defaultdict
import json
import re

DAY = timedelta(days=1)
SLOTS = {"first", "middle", "last", "daily", "weekly"}
TEAM_CEREMONIES_FILE = "team_ceremonies.json"


def load_team_settings(data):
    path = Path(data) / TEAM_CEREMONIES_FILE
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}


def update_team_settings(settings, team, submitted, defaults, today, avoid_clashes=False):
    if not isinstance(submitted, dict) or submitted.keys() != defaults.keys():
        raise ValueError("Choose settings for each team ceremony.")
    if type(avoid_clashes) is not bool:
        raise ValueError("Choose whether to resolve ceremony clashes automatically.")
    normalized = {}
    for kind, rule in submitted.items():
        if not isinstance(rule, dict):
            raise ValueError("Choose a valid ceremony rule.")
        slots = {"daily", "calendar-daily"}
        if kind != "daily-scrum":
            slots.update(("first", "middle", "last"))
        slot = rule.get("slot")
        time = rule.get("time", "")
        if slot not in slots | {"off"} or not isinstance(time, str) or (
                time and not re.fullmatch(r"(?:[01][0-9]|2[0-3]):[0-5][0-9]", time)):
            raise ValueError("Choose a valid sprint day and optional time.")
        normalized[kind] = {"slot": slot, "time": time}
    date_key = today.isoformat()
    history = [entry for entry in settings.get(team, []) if entry["from"] != date_key]
    return {**settings, team: [*history, {"from": date_key, "rules": normalized, "avoid_clashes": avoid_clashes}]}



def iso_date(value):
    day = date.fromisoformat(value)
    if day.isoformat() != value:
        raise ValueError("use YYYY-MM-DD")
    return day


def quarter_start(day):
    return day.replace(month=(day.month - 1) // 3 * 3 + 1, day=1)


def next_quarter(day):
    return date(day.year + 1, 1, 1) if day.month == 10 else day.replace(month=day.month + 3)


def dates_between(start, stop):
    """Return dates in the half-open interval [start, stop)."""
    return [start + offset * DAY for offset in range((stop - start).days)]


def workdays(start, stop, holidays):
    return [day for day in dates_between(start, stop) if day.weekday() < 5 and day not in holidays]


def slot_days(slot, days):
    if slot == "daily":
        return days
    if slot == "weekly":
        return days[1::5] or days[:1]
    index = {"first": 0, "middle": len(days) // 2, "last": -1}[slot]
    return [days[index]]


def generate(schedule, team_ids, today, team_settings=None):
    cadence = schedule.get("cadence", {})
    if not cadence.get("enabled"):
        return []
    start = iso_date(cadence["first_quarter"])
    if start != quarter_start(start):
        raise ValueError("calendar.json first_quarter must be the first day of a quarter")
    weeks = cadence["sprint_weeks"]
    pi_days = cadence["pi_planning_workdays"]
    ahead = cadence["future_quarters"]
    if any(type(value) is not int or not 1 <= value <= limit
           for value, limit in ((weeks, 6), (pi_days, 10), (ahead, 8))):
        raise ValueError("calendar.json sprint weeks, PI Planning days or future quarters out of range")

    holidays = {iso_date(day) for day in cadence["holidays"]}
    rules = cadence["sprint_events"]
    types = schedule["types"]
    for kind, slot in rules.items():
        if kind not in types or types[kind]["scope"] == "Solution" or slot not in SLOTS:
            raise ValueError(f"calendar.json invalid sprint rule for {kind}")

    # Keep the current quarter and the configured number after it. Retain the
    # starting quarter so past cadence dates can still be reviewed.
    stop = max(start, quarter_start(today))
    for _ in range(ahead + 1):
        stop = next_quarter(stop)

    events = []
    team_settings = team_settings or {}
    programmes = sorted(team_ids)

    def add(key, kind, first, last=None, programme=None, sprint=None, time="", sprint_range=None):
        event = dict(cadence_id=key, type=kind, title=types[kind]["title"],
                     start=first.isoformat(), status="cadence")
        if last is not None and last != first:
            event["end"] = last.isoformat()
        if programme is not None:
            event["programme"] = programme
        if sprint is not None:
            event["sprint"] = f"Sprint {sprint}"
        if sprint_range:
            event["sprint_start"], event["sprint_end"] = (day.isoformat() for day in sprint_range)
        if time:
            event["time"] = time + " London time"
        events.append(event)

    quarter = start
    while quarter < stop:
        boundary = next_quarter(quarter)
        days = workdays(quarter, boundary, holidays)
        prefix = f"{quarter.year}-Q{(quarter.month - 1) // 3 + 1}"
        if len(days) > pi_days:
            add(f"{prefix}/pi-planning", "pi-planning", days[0], days[pi_days - 1])
            add(f"{prefix}/inspect-adapt", "inspect-adapt", days[-1])
            # Keep a fixed week cadence, shifting individual ceremonies away
            # from non-working days within each complete sprint.
            anchor = days[pi_days]
            duration = timedelta(weeks=weeks)
            sprint = 1
            while anchor + duration <= boundary:
                end = anchor + duration
                sprint_dates = dates_between(anchor, end)
                sprint_days = [d for d in sprint_dates if d.weekday() < 5 and d not in holidays]
                if sprint_days:
                    team_rules = {
                        team: next((e["rules"] for e in reversed(team_settings.get(team, []))
                                    if e["from"] < anchor.isoformat()), {})
                        for team in programmes
                    }
                    for kind, slot in rules.items():
                        participants = programmes if types[kind]["scope"] == "Team" else [None]
                        for programme in participants:
                            preference = team_rules.get(programme, {}).get(kind, {})
                            placement = preference.get("slot", slot)
                            if placement == "off":
                                continue
                            days = sprint_dates if placement == "calendar-daily" else slot_days(placement, sprint_days)
                            for number, day in enumerate(days, 1):
                                key = f"{prefix}/S{sprint}/{kind}/{programme or 'shared'}/{number}"
                                add(key, kind, day, programme=programme, sprint=sprint, time=preference.get("time", ""),
                                    sprint_range=(anchor, end - DAY))
                anchor += duration
                sprint += 1
        quarter = boundary
    return events


def apply_overrides(events, overrides):
    """Replace or cancel a generated occurrence without duplicating it."""
    result = []
    fields = {"title", "start", "end", "time", "status", "source", "sprint_goal", "cancelled"}
    for key, change in overrides.items():
        if (not isinstance(change, dict) or change.keys() - fields
                or type(change.get("cancelled", False)) is not bool):
            raise ValueError(f"calendar.json invalid override for {key}")
    for event in events:
        change = overrides.get(event["cadence_id"], {})
        if change.get("cancelled"):
            continue
        if not change:
            result.append(event)
            continue
        updated = event | {key: value for key, value in change.items() if key != "cancelled"}
        if "start" in change and "end" not in change and "end" in event:
            span = iso_date(event["end"]) - iso_date(event["start"])
            updated["end"] = (iso_date(change["start"]) + span).isoformat()
        result.append(updated)
    return result


def sprint_preferences(history, sprint_start):
    return next((entry for entry in reversed(history) if entry["from"] < sprint_start), {})


def resolve_team_clashes(calendar, schedule, team_settings, today, team_ids, runs=()):
    """Allocate generated ceremonies around shared, manual and already queued events."""
    current = today.isoformat()
    cadence = schedule["cadence"]
    cutoff = cadence.get("clash_resolution_from")
    if cutoff:
        iso_date(cutoff)
    defaults = cadence.get("sprint_events", {})
    types = calendar["types"]
    original = calendar["events"]
    holidays = set(cadence.get("holidays", []))
    pinned_ids = set(schedule.get("overrides", {}))
    queued = {(run["team"], c["ceremony"]["key"]): c["ceremony"]["date"]
              for run in runs for c in run.get("checkins", []) if c.get("ceremony")}
    # If a cadence date was already handed off, keep its recorded date even
    # when a later configuration change would otherwise move it.
    original = [{**e, "start": queued[(e.get("programme"), e.get("cadence_id"))]}
                if (e.get("programme"), e.get("cadence_id")) in queued else e for e in original]
    replaced = {}
    adjustments = {}

    for team in sorted(team_ids):
        history = team_settings.get(team, [])
        if not cutoff and not any(entry.get("avoid_clashes") for entry in history):
            continue

        def enabled(entry, day):
            return entry.get("avoid_clashes", bool(cutoff)) and (not cutoff or day >= cutoff)

        movable = defaultdict(list)
        fixed = defaultdict(list)
        for event in original:
            if event.get("programme") not in (None, team):
                continue
            start = event.get("sprint_start")
            entry = sprint_preferences(history, start) if start else {}
            key = event.get("cadence_id")
            if (event.get("programme") == team and start and enabled(entry, event["start"])
                    and event["type"] != "daily-scrum" and types[event["type"]]["scope"] == "Team"
                    and event["status"] == "cadence" and key not in pinned_ids and (team, key) not in queued):
                movable[start].append(event)
            else:
                for day in dates_between(iso_date(event["start"]), iso_date(event.get("end", event["start"])) + DAY):
                    fixed[day.isoformat()].append(event["type"])

        summary = {"moved": 0, "unscheduled": 0, "fixed_conflicts": 0, "examples": [], "by_date": {}}

        def note(kind, change, target=None):
            day = change["start"]
            if day >= current:
                summary[kind] += 1
                info = dict(kind=kind, title=change["title"], date=day, target=target)
                summary["by_date"].setdefault(day, []).append(info)
                if len(summary["examples"]) < 6:
                    summary["examples"].append(info)

        def has_room(day):
            return not fixed[day] or fixed[day] == ["daily-scrum"]

        for day, ceremonies in sorted(fixed.items()):
            if day >= current and enabled(sprint_preferences(history, day), day) and (
                    len(ceremonies) > 2 or (len(ceremonies) == 2 and ceremonies.count("daily-scrum") != 1)):
                note("fixed_conflicts", {"start": day, "title": "Fixed calendar events"})

        occupied = set()
        carry = []
        for start, events in sorted(movable.items()):
            entry = sprint_preferences(history, start)
            dates = dates_between(iso_date(max(start, cutoff) if cutoff else start), iso_date(events[0]["sprint_end"]) + DAY)
            slots = {d.isoformat() for d in dates if has_room(d.isoformat())}
            business = {d.isoformat() for d in dates if d.weekday() < 5 and d.isoformat() not in holidays}

            def placement(event):
                return entry.get("rules", {}).get(event["type"], {}).get("slot", defaults[event["type"]])

            def priority(event):
                slot = placement(event)
                return slot in ("daily", "calendar-daily"), slot == "calendar-daily", event["start"], event["cadence_id"]

            pending = []
            for event in sorted(events, key=priority):
                requested = event["start"]
                if requested in slots:
                    slots.remove(requested)
                    occupied.add(requested)
                else:
                    pending.append(event)

            for event in pending:
                key = event["cadence_id"]
                requested = event["start"]
                slot = placement(event)
                eligible = slots if slot == "calendar-daily" else slots & business
                if eligible:
                    requested_day = iso_date(requested)
                    chosen = min(eligible, key=lambda day: (abs((iso_date(day) - requested_day).days), day))
                    replaced[key] = {**event, "start": chosen, "adjusted_from": requested}
                    note("moved", event, chosen)
                    slots.remove(chosen)
                    occupied.add(chosen)
                elif cutoff and start < cutoff and slot not in ("daily", "calendar-daily"):
                    carry.append(event)
                else:
                    replaced[key] = None
                    note("unscheduled", event)

        # The rollout can cut into a sprint with no dates left. Preserve its
        # outstanding one-off ceremonies by using spare days in the following sprint.
        rank = {"sprint-review": 0, "sprint-retrospective": 1}
        for event in sorted(carry, key=lambda e: (e["start"], rank.get(e["type"], 2), e["type"])):
            start = iso_date(event["sprint_end"]) + DAY
            days = workdays(start, start + timedelta(weeks=cadence["sprint_weeks"]), {iso_date(d) for d in holidays})
            chosen = next((d.isoformat() for d in days if d.isoformat() not in occupied and has_room(d.isoformat())), None)
            key = event["cadence_id"]
            if chosen:
                replaced[key] = {**event, "start": chosen, "adjusted_from": event["start"]}
                occupied.add(chosen)
                note("moved", event, chosen)
            else:
                replaced[key] = None
                note("unscheduled", event)
        adjustments[team] = summary

    events = (replaced.get(e.get("cadence_id"), e) for e in original)
    return {**calendar, "events": [e for e in events if e is not None], "clash_adjustments": adjustments}
