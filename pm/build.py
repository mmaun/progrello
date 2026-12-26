#!/usr/bin/env python3
"""Builds dashboard/index.html (self-contained) and understanding/PROGRAMMES.md from data/*.json."""
from datetime import datetime
from zoneinfo import ZoneInfo
import json, os, sys

WS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(WS, "data")
sys.path.insert(0, os.path.join(WS, "pm"))
from ceremony_schedule import apply_overrides, generate, iso_date, load_team_settings, resolve_team_clashes
from pi_planning import published_calendar, read_runs
import prompt_repository as prompts
import team_design
import branding


def load(name, default):
    try:
        return json.load(open(os.path.join(DATA, name)))
    except (OSError, ValueError):
        return default


def calendar_schedule(team_ids, team_settings=None):
    """Read manual events and generate the configured local cadence."""
    with open(os.path.join(WS, "pm", "calendar.json"), encoding="utf-8") as source:
        schedule = json.load(source)
    today = datetime.now(ZoneInfo("Europe/London")).date()
    if team_settings is None:
        team_settings = load_team_settings(DATA)
    generated = apply_overrides(generate(schedule, team_ids, today, team_settings), schedule.get("overrides", {}))
    for index, event in enumerate([*schedule["events"], *generated], 1):
        try:
            if not event["title"].strip() or event["type"] not in schedule["types"]:
                raise ValueError("a title and a known type are required")
            start = event["start"]
            end = event.get("end", start)
            if iso_date(end) < iso_date(start):
                raise ValueError("use YYYY-MM-DD with end on or after start")
            valid_statuses = {"planned", "tentative", "actual"}
            if "cadence_id" in event:
                valid_statuses.add("cadence")
            if event.get("status", "planned") not in valid_statuses:
                raise ValueError("status must be planned, tentative or actual")
            if "programme" in event and event["programme"] not in team_ids:
                raise ValueError("programme must be a known team ID")
            for field in ("source", "time", "sprint", "sprint_goal"):
                if field in event and not isinstance(event[field], str):
                    raise ValueError(f"{field} must be text")
            if event.get("source") and not os.path.isabs(event["source"]):
                raise ValueError("source must be an absolute local document path")
        except (KeyError, TypeError, AttributeError, ValueError) as error:
            raise ValueError(f"calendar.json event {index}: {error}") from error
    cadence = schedule.get("cadence", {})
    calendar = dict(types=schedule["types"], events=[*schedule["events"], *generated],
                    cadence={key: cadence[key] for key in ("enabled", "holidays_through", "holiday_region",
                                                            "sprint_weeks", "first_quarter") if key in cadence})
    calendar["team_defaults"] = {kind: slot for kind, slot in cadence.get("sprint_events", {}).items()
                                 if schedule["types"][kind]["scope"] == "Team"}
    calendar["team_settings"] = {team: entries[-1] for team, entries in team_settings.items() if entries}
    runs = read_runs(DATA)
    return resolve_team_clashes(published_calendar(calendar, runs), schedule, team_settings, today, team_ids, runs)


PTEMPLATE = branding.embed(open(os.path.join(WS, "pm", "portfolio.tpl.html")).read())


PORTFOLIO_CSS = open(os.path.join(WS, "pm", "portfolio.css")).read()


PTEMPLATE = PTEMPLATE.replace("/*__TEAM_JS__*/", open(os.path.join(WS,"pm","team_design.js")).read())
PORTFOLIO_CSS += open(os.path.join(WS,"pm","team_design.css")).read()
PTEMPLATE = PTEMPLATE.replace("/*__REFINEMENT_JS__*/", open(os.path.join(WS,"pm","refinement.js")).read())
PORTFOLIO_CSS += open(os.path.join(WS,"pm","refinement.css")).read()
PTEMPLATE = PTEMPLATE.replace("/*__INITIATIVES_JS__*/", open(os.path.join(WS,"pm","initiatives.js")).read())
PORTFOLIO_CSS += open(os.path.join(WS,"pm","initiatives.css")).read()
PTEMPLATE = PTEMPLATE.replace("/*__SPRINT_JS__*/", open(os.path.join(WS,"pm","sprints.js")).read())
PTEMPLATE = PTEMPLATE.replace("/*__AUTHORITY_JS__*/", open(os.path.join(WS,"pm","authority.js")).read())
PORTFOLIO_CSS += open(os.path.join(WS,"pm","authority.css")).read()
PORTFOLIO_CSS += open(os.path.join(WS,"pm","sprints.css")).read()
PTEMPLATE = PTEMPLATE.replace("/*__KANBAN_JS__*/", open(os.path.join(WS,"pm","kanban.js")).read())
PORTFOLIO_CSS += open(os.path.join(WS,"pm","kanban.css")).read()


with open(os.path.join(WS, "pm", "voice.html"), encoding="utf-8") as source:
    voice_controls = source.read()

PTEMPLATE = PTEMPLATE.replace("</body>", voice_controls + "</body>")


def main():
    pf=load("portfolio.json",None)
    if not pf:raise SystemExit("Supply a local data/portfolio.json or run demo.py")
    team_design.merge(DATA,pf)
    calendar=calendar_schedule({team['id'] for team in pf['teams']})
    pay=dict(p=pf,meta={},paths={},decision_headlines={},calendar=calendar,prompt_repository=prompts.load(DATA))
    html=PTEMPLATE.replace("/*__PORTFOLIO_CSS__*/", PORTFOLIO_CSS).replace("/*__DATA__*/null", json.dumps(pay).replace("<",r"\u003c"))
    os.makedirs(os.path.join(WS,"dashboard"),exist_ok=True)
    with open(os.path.join(WS,"dashboard","index.html"),"w",encoding="utf-8") as out:out.write(html)
if __name__=="__main__":main()
