# Progrello

[![Checks](https://github.com/mmaun/progrello/actions/workflows/checks.yml/badge.svg)](https://github.com/mmaun/progrello/actions/workflows/checks.yml)
[MIT licence](LICENSE)

**Open-source, AI-native programme management for teams of people and AI agents.**

Describe what you want to deliver. Progrello connects your product owner with engineering agents to refine the backlog, estimate the work and bring you a sprint plan for approval. During delivery, you can ask what’s blocked, review evidence and decide what happens next.

[Explore the website](https://progrello.com/) · [Run the demo](#run-the-demo) · [Download the latest release](https://github.com/mmaun/progrello/releases/latest) · [Contribute](CONTRIBUTING.md)

[![Progrello product tour showing strategy, teams, sprint delivery and PO chat across 13 screens](docs/progrello.gif)](docs/tour.md)

[Browse all 13 screenshots at your own pace](docs/tour.md) · [Open the interactive carousel](https://progrello.com/)

## Features

| What you want to do | How Progrello helps |
| --- | --- |
| **See where delivery is heading** | Connect strategic themes and value streams to epics. Expand the roadmap to see features, stories and milestones. |
| **Build an AI team** | Describe a mission, review the suggested roles and edit the team chart. On macOS, open approved Claude Code sessions in named tabs and verify who receives each assignment. |
| **Turn an idea into a backlog** | Give the product owner a brief. Review the proposed epics, features and stories, then choose which features the team should refine and estimate. |
| **Plan a sprint** | Pick a scheduled sprint. Check remaining capacity, assignments, dependencies and readiness. Discuss open decisions with the product owner before kickoff. |
| **Ask Progrello** | Compare selected teams’ delivery forecasts, risks and dependencies in one read-only briefing. Reopen past answers from chat history. |
| **Triage sprint messages** | The optional AI Programme Manager uses Claude to review PO reports against local decision history and recommend follow-up. |
| **Follow the work** | Ask the product owner for an update in sprint chat. Track each story on the board through review, completion and deployment to DEV and PRD. |
| **Resolve review findings** | With local execution enabled, the product owner can return a specific gap to the original engineer, request fresh tests and review the revised files. Corrections can continue while the team shows progress. Repeated unresolved attempts trigger a PO investigation. |
| **Coordinate independent work** | See assignments, recent draft activity and review status by team member. Specialists can prepare checklists while engineers work. |
| **Stay connected** | A paired PO can report blockers between check-ins. On supported local hosts, Progrello can recover missed handovers and confirm receipt. |
| **Run team ceremonies** | Schedule daily scrums, planning, refinement, reviews and retrospectives. Customise prompts and track blockers across teams. |
| **Control what agents can do** | Set standing permissions and narrow them for a sprint. Pushes, merges and deployments remain under human control. Board updates only record deployment evidence. |

**Which version should I try?** The [v0.1.0 release](https://github.com/mmaun/progrello/releases/tag/v0.1.0) introduces the portfolio demo and sprint decisions. This README describes the current source, including newer team design, backlog refinement, review corrections and deployment tracking. Use the source from this branch to try the latest changes.

The dashboard runs locally. The fictional demo works offline. AI-assisted planning and execution require [configured agents](OPERATIONS.md) and may use a paid model allowance.

## Run the demo

Use **Python 3.11 or newer** on macOS or Linux with time zone data installed. No API key, account, Node.js or Python package installation is needed for the demo.

1. [Download the source ZIP](https://github.com/mmaun/progrello/archive/refs/heads/main.zip), extract it and open a terminal in the folder containing `start.py`.
2. Run this command.

   ```sh
   python3 -I start.py
   ```

3. Your browser opens **Teams** with the fictional Studio team. Select **Overview**, open **Accessible venues**, then follow a feature to its stories. Try **Risks & Decisions** to see what could delay the pilot.

Prefer Git? Clone and start in one terminal.

```sh
git clone https://github.com/mmaun/progrello.git
cd progrello
python3 -I start.py
```

Press **Ctrl+C** to stop. Restart with the same command. If the browser doesn't open, add `--no-open` and open the private link printed in your terminal. Keep the terminal open while using the app. Each start selects a free loopback port. Use `--port 8765` to request a fixed port.

## Design a team

Open **Teams → New team**. Describe the outcome, review the proposed roles and ask for changes or edit the chart. For local AI suggestions, start Ollama with the `qwen2.5:7b` model installed. You can also build a team manually.

**Connect later** saves the roster without opening any terminals. On your Mac, select **Choose project folder** and confirm the folder. Review the team before approving one Claude Code session per role. See [team setup](OPERATIONS.md#team-designer) for other desktop accounts. This optional step requires a trusted project, a signed-in desktop account and explicit approval. The demo leaves automated sprint delivery off.

### Manage an existing team

Select **Teams → Edit team** to change the name, mission or roles. Add and remove members before pairing. Active sprints and planning lock the roster. Paired teams keep their session identities and Product Owner. Role changes apply to future planning, leaving existing terminal instructions and sprint records unchanged.

**Delete team** asks for confirmation and removes a team from active views and scheduling. Use **Deleted teams → Restore** to bring it back. Deletion preserves sprint history and leaves open terminals running. It does not erase private data.

## Demo data

The demo keeps the scheduler and agent dispatch off. It creates fictional records only when `data/portfolio.json` is missing. Running it again preserves the existing portfolio and rebuilds the dashboard. To try a different portfolio, use a **separate copy** and adapt the example in `demo.py` before first launch.

## Limits and privacy

This is an early, single-user release. Keep the server on your own computer. Back up your private workspace before upgrades. Do not share generated dashboards, login links, agent credentials or local data. The optional terminal connector is experimental and requires a trusted project, verified sessions and potentially paid model access. Windows has not been verified.

## Guides

- [AI Programme Manager, usage and privacy](docs/programme-manager.md)
- [PI planning and product owner inboxes](PI_PLANNING.md)
- [Sprint readiness and blockers](READINESS.md)
- [Agent setup, sprint execution and decision history](OPERATIONS.md)
- [Security and private vulnerability reports](SECURITY.md)

## Join the project

Pick a [starter issue](https://github.com/mmaun/progrello/labels/good%20first%20issue), propose a change or help test a release. Read the [contributor guide](CONTRIBUTING.md), [governance](GOVERNANCE.md) and [code of conduct](CODE_OF_CONDUCT.md).

Released under the [MIT licence](LICENSE).
