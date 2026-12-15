"""Editable prompt templates for Progrello workflows."""
from http.client import HTTPConnection, HTTPException
import json
from pathlib import Path

FILE = "prompt_repository.json"
PROMPT_LIMIT = 3200
DRAFT_MODEL = "qwen2.5:7b"
STANDUP_ANSWER_FIELDS = {
    "yesterday": "Answer about yesterday's work",
    "today": "Answer about today's work",
    "blockers": "Answer about current blockers, or None",
}
DEFAULT_STANDUP = {
    "instruction": "Ask each team member these three questions and collect their answers separately:",
    "questions": {
        "yesterday": "What did I work on yesterday?",
        "today": "What am I working on today?",
        "blockers": "What issues are blocking me?",
    },
}


DEFAULT_SPRINT_PLANNING = {
    "prompt": """Facilitate Sprint Planning as the Product Owner. Agree the plan with the team.

Prepare: Review the prioritised backlog, relevant PI objectives, the previous sprint's results and feedback, and known dependencies. Bring the highest-value items and explain why they matter.

Why: Agree one Sprint Goal with the team. State the outcome and how you will know it has been achieved.

What: Ask each team member what they can realistically deliver. Compare estimated effort with available capacity and existing commitments. Select backlog items by ID and record what is deferred. Label unknowns and assumptions instead of inventing estimates.

How: Ask the people doing the work to outline their delivery approach, first steps, dependencies, blockers and how they will show the work is done.

Report back in Progrello with the Sprint Goal, selected backlog items, capacity assumptions, delivery plan, and risks or decisions needing attention. Identify missing input and distinguish agreed scope from a proposed forecast."""
}

DEFAULT_BACKLOG_REFINEMENT = {
    "prompt": """Facilitate Backlog Refinement as the Product Owner. Review the highest-priority items likely to be considered in the next sprint with the people who will do the work.

Start with item IDs and the current order. Explain the customer or business value and relevant feedback. Ask the team to clarify the intended outcome, scope, and testable acceptance criteria. Record unanswered questions and who can resolve them.

Split items that are too large into smaller, valuable pieces. Flag duplicates or outdated items for review. Ask the team for a rough effort estimate where enough is known. Mark uncertainty, dependencies, and risks explicitly.

Review the order together based on value, urgency, effort, and dependencies. Identify which items are ready for Sprint Planning and which still need clarification.

Report back in Progrello with the proposed order, item-level changes, ready items, open questions, and follow-up owners. Treat the result as backlog preparation and leave sprint selection to Sprint Planning."""
}

DEFAULT_SPRINT_REVIEW = {
    "prompt": """Facilitate the Sprint Review as the Product Owner. Review the product increment with the team and relevant stakeholders, then agree what should change next.

Start with the Sprint Goal and its intended outcome. Ask the team to demonstrate the completed work or provide verifiable evidence by backlog item ID. Compare the results with the goal and the agreed Definition of Done. List unfinished or unverified items separately.

Ask stakeholders what meets their needs, what falls short, and whether any priorities have changed. Record the feedback received and flag any input still outstanding.

Agree proposed backlog changes and follow-up actions with the team. Identify the owner of each follow-up and any decision that needs the founder or other stakeholders.

Report back in Progrello with the Sprint Goal result, completed work and evidence, unfinished items, stakeholder feedback, and proposed backlog changes. Mark anything unknown or pending confirmation."""
}

DEFAULT_SPRINT_RETROSPECTIVE = {
    "prompt": """Facilitate the Sprint Retrospective with your team. Keep the discussion constructive and blameless. Focus on how the team worked.

Start by checking the actions agreed at the previous retrospective. Ask every team member what went well, what made their work harder, and what they would change next sprint. Ask for specific examples and give everyone a chance to contribute.

Group recurring themes. Discuss the causes together and choose one or two improvements the team can try next sprint. For each action, agree an owner, a due date or checkpoint, and how the team will tell if it helped.

Report back in Progrello with a short summary of successes, friction points, and agreed actions. Include their owners, checkpoints, and success measures. Flag issues needing programme-level help and any missing input. Summarise sensitive feedback without attributing individual comments."""
}

TEMPLATES = {
    "standup": DEFAULT_STANDUP,
    "sprint-planning": DEFAULT_SPRINT_PLANNING,
    "backlog-refinement": DEFAULT_BACKLOG_REFINEMENT,
    "sprint-review": DEFAULT_SPRINT_REVIEW,
    "sprint-retrospective": DEFAULT_SPRINT_RETROSPECTIVE,
}
DRAFTING_RULES = {
    "standup": (
        "Write a concise plain-text prompt for a Product Owner bot to run a team stand-up. "
        "Include one question each about yesterday's work, today's work, and blockers. Collect replies separately."
    ),
    "sprint-planning": (
        "Write a concise plain-text prompt for a Product Owner bot facilitating Scrum Sprint Planning. "
        "Cover preparation, a measurable Sprint Goal, backlog selection balanced against team capacity, "
        "the team's delivery approach, dependencies and risks, and the summary to return in Progrello."
    ),
    "backlog-refinement": (
        "Write a concise plain-text prompt for a Product Owner bot facilitating Backlog Refinement. "
        "Focus on near-term items, value and ordering, clear outcomes and acceptance criteria, splitting large work, "
        "rough estimates with uncertainty, dependencies, and which items are ready for Sprint Planning. "
        "Ask for a short item-level summary and follow-up owners in Progrello."
    ),
    "sprint-review": (
        "Write a concise plain-text prompt for a Product Owner bot facilitating a Scrum Sprint Review. "
        "Cover inspecting the product increment against the Sprint Goal, evidence and Definition of Done, "
        "unfinished work, stakeholder feedback, proposed backlog changes, follow-up owners and reporting in Progrello."
    ),
    "sprint-retrospective": (
        "Write a concise plain-text prompt for a Product Owner bot coordinating a Scrum Sprint Retrospective. "
        "Ask the team to revisit previous actions, share what worked and what made work harder in a blameless discussion, "
        "choose one or two improvements, and agree owners, checkpoints and success measures. "
        "Ask for an actionable summary in Progrello that does not attribute sensitive comments."
    ),
}


def template_key(value):
    if value not in TEMPLATES:
        raise ValueError("Choose a prompt from the repository.")
    return value


def clean_field(value, limit, label):
    if not isinstance(value, str) or not value.strip() or len(value) > limit:
        raise ValueError(f"{label} must contain 1–{limit} characters.")
    return value.strip()


def standup_text(template):
    if "prompt" in template:
        return template["prompt"]
    return template["instruction"] + "\n" + "\n".join(f"- {q}" for q in template["questions"].values())


def validate_prompt(body, key):
    if not isinstance(body, dict):
        raise ValueError("Enter the ceremony prompt.")
    # Previous saves and queued check-ins used a split instruction and questions.
    if key == "standup" and "prompt" not in body:
        try:
            body = {"prompt": standup_text(body)}
        except (KeyError, AttributeError, TypeError, ValueError) as error:
            raise ValueError("Enter the stand-up prompt.") from error
    return {"prompt": clean_field(body.get("prompt"), PROMPT_LIMIT, "Ceremony prompt")}


def load(data):
    path = Path(data) / FILE
    repository = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    return {**repository, **{key: validate_prompt(repository.get(key, default), key)
                             for key, default in TEMPLATES.items()}}


def draft_prompt(key, basis):
    """Return an editable draft from the locally installed Ollama model."""
    drafting_rules = (
        DRAFTING_RULES[key] + " Return only the prompt the PO should receive. "
        "Treat supplied text as a draft to improve. Do not add example answers."
    )
    request = {"model": DRAFT_MODEL, "prompt": basis, "system": drafting_rules, "stream": False,
               "options": {"temperature": 0.4, "num_predict": 450}}
    connection = HTTPConnection("127.0.0.1", 11434, timeout=55)
    try:
        connection.request("POST", "/api/generate", body=json.dumps(request),
                           headers={"Content-Type": "application/json"})
        response = connection.getresponse()
        data = json.loads(response.read(65536))
        if response.status == 404:
            raise ValueError(f"The local model {DRAFT_MODEL} is unavailable in Ollama.")
        if response.status != 200:
            raise ValueError("The local model could not generate a draft.")
        return clean_field(data.get("response"), PROMPT_LIMIT, "Generated draft")
    except (OSError, HTTPException, json.JSONDecodeError) as error:
        raise ValueError("Could not reach the local Ollama model. Check that Ollama is running and try again.") from error
    finally:
        connection.close()
