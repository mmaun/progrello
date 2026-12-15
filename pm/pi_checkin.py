"""Progress check and PO-led standup messages attached to a planning run."""
import secrets

from prompt_repository import DEFAULT_STANDUP, PROMPT_LIMIT, STANDUP_ANSWER_FIELDS, standup_text


def queue(run, kind, note, backlog, pi, *, ceremony=None, baseline_run=None, standup_template=None):
    plan = baseline_run["draft"] if baseline_run and baseline_run.get("published") else None
    check = dict(id=secrets.token_hex(8), kind=kind, at=pi.now(), stage="queued", note=note,
                 baseline=dict(source="Approved PI plan", board=plan["board"], objectives=plan["objectives"])
                 if plan else dict(source="Backlog snapshot at request time", backlog=backlog),
                 replies={}, report=None)
    if kind == "standup":
        check["standup_template"] = standup_template or DEFAULT_STANDUP
    if ceremony:
        check["ceremony"] = ceremony
    run.setdefault("checkins", []).append(check)
    return check



def action(run, member, body, pi, *, standup_template=None):
    request = body.get("action")
    founder = member is None
    po = not founder and member["role"] == "Product Owner"
    entries = run.setdefault("checkins", [])
    if founder and request == "checkin_start":
        kind = body.get("kind")
        if kind not in ("progress", "standup"):
            raise ValueError("Choose a progress check or daily standup.")
        if any(r["kind"] == kind and not r.get("report") for r in entries):
            raise ValueError("This run already has an open request of that type.")
        queue(run, kind, pi.text(body["note"]) if body.get("note") else "",
              body.get("_backlog", []), pi, baseline_run=run, standup_template=standup_template)
        return
    check = next((r for r in entries if r["id"] == body.get("checkin")), None)
    if check is None:
        raise ValueError("Choose an existing check-in.")
    if founder and request == "checkin_approve" and check["stage"] == "reported":
        if not check["report"]["changes"]:
            raise ValueError("There are no proposed updates to approve.")
        check["approved"] = pi.now()
        check["stage"] = "recorded"
    elif po and request == "checkin_open" and check["kind"] in ("standup", "ceremony") and check["stage"] == "queued":
        if check["kind"] == "standup":
            custom = body.get("prompt")
            template = check.get("standup_template", DEFAULT_STANDUP)
            check["prompt"] = pi.text(custom) if custom and custom != standup_text(template) else ""
        else:
            check["prompt"] = pi.text(body.get("prompt"), PROMPT_LIMIT)
        check["stage"] = "collecting"
    elif not founder and request == "checkin_reply" and check["stage"] == "collecting":
        if member["id"] in check["replies"]:
            raise ValueError("Your update has already been received.")
        fields = STANDUP_ANSWER_FIELDS if check["kind"] == "standup" else ("work", "progress", "next", "blockers")
        if check["kind"] == "standup" and any(not body.get(field) for field in fields):
            raise ValueError("Answer yesterday, today and blockers. Use ‘None’ when there are no blockers.")
        check["replies"][member["id"]] = {field: pi.text(body.get(field)) for field in fields}
    elif po and request == "checkin_report" and ((check["kind"] == "progress" and check["stage"] == "queued")
                                                  or check["stage"] == "collecting"):
        missing = [p["name"] for p in run["people"] if p["id"] not in check["replies"]]
        if check["kind"] in ("standup", "ceremony") and missing and not body.get("missing_reason"):
            raise ValueError("Collect every team reply or explain who is still missing and why.")
        changes = [dict(work=pi.text(row.get("work"), 180), update=pi.text(row.get("update")))
                   for row in pi.rows(body.get("changes", []), 20)]
        check["report"] = dict(summary=pi.text(body.get("summary"), 2200),
                               blockers=pi.text(body.get("blockers")), changes=changes,
                               delays=pi.text(body["delays"]) if body.get("delays") else "",
                               reported_at=pi.now(),
                               missing=missing if check["kind"] in ("standup", "ceremony") else [],
                               missing_reason=pi.text(body["missing_reason"]) if body.get("missing_reason") else "")
        check["stage"] = "reported"
    else:
        raise ValueError("That check-in action is unavailable for this role or stage.")


def inbox(run, member):
    po = member["role"] == "Product Owner"
    result = []
    for check in run.get("checkins", []):
        if check["stage"] not in ("queued", "collecting") or (check["stage"] == "queued" and not po):
            continue
        key = check["id"]
        protocol = {}
        standup = check["kind"] == "standup"
        prompt = check.get("prompt")
        template = check.get("standup_template", DEFAULT_STANDUP) if standup else None
        if template:
            standard = standup_text(template)
            prompt = standard
            if check.get("prompt") and check["prompt"] != standard:
                prompt += "\nAdditional focus: " + check["prompt"]
        if po and check["stage"] == "queued" and check["kind"] in ("standup", "ceremony"):
            protocol["open"] = dict(action="checkin_open", checkin=key, prompt=standard if template else check["note"] or "Ask each teammate about their work against the plan, next step and blockers.")
        if check["stage"] == "collecting" and member["id"] not in check["replies"]:
            fields = template.get("questions", STANDUP_ANSWER_FIELDS) if template else {
                "work": "Plan or backlog item IDs", "progress": "Evidence or unknown",
                "next": "Next step", "blockers": "Blockers or none known",
            }
            protocol["reply"] = dict(action="checkin_reply", checkin=key, **fields)
        if po and "open" not in protocol:
            protocol["report"] = dict(action="checkin_report", checkin=key, summary="Progress against the baseline", blockers="Material blockers or none known",
                delays="Known delays or none reported",
                changes=[{"work": "Existing plan or backlog item", "update": "Proposed evidence-based status or next step"}],
                missing_reason="Required when team replies are outstanding")
        result.append(dict(id=key, kind=check["kind"], stage=check["stage"], note=check["note"],
                           baseline=check["baseline"], prompt=prompt, questions=template.get("questions", {}) if template else {}, ceremony=check.get("ceremony"),
                           replies=check["replies"] if po else {},
                           participants=[{"id": p["id"], "name": p["name"], "role": p["role"]} for p in run["people"]] if po else [],
                           protocol=protocol))
    return result
