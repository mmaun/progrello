# Progrello

[![Checks](https://github.com/mmaun/progrello/actions/workflows/checks.yml/badge.svg)](https://github.com/mmaun/progrello/actions/workflows/checks.yml)
[MIT licence](LICENSE)

Plan a portfolio, follow a sprint and see which decisions need a human. Progrello runs on your computer. You can explore a fictional team with Python alone, then optionally connect a product owner and engineering agents.

[Download the latest release](https://github.com/mmaun/progrello/releases/latest) · [Contribute](CONTRIBUTING.md) · [Report a bug](https://github.com/mmaun/progrello/issues/new/choose)

![Progrello showing three fictional room-booking epics, progress and a delivery risk](docs/overview.png)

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

## What you can explore

| Area | What to try |
| --- | --- |
| Portfolio | Compare strategic themes, delivery progress and risks. |
| Backlog and roadmap | Save a new initiative or expand an epic into features and stories. |
| Teams and calendar | Inspect team roles and scheduled ceremonies. |
| Sprints | Select refined backlog stories and explicitly kick off planning. |
| Settings | Explore prompt templates, agent connections and delegated authority. |

The demo keeps the scheduler and agent dispatch off. It creates fictional records only when `data/portfolio.json` is missing. Running it again preserves the existing portfolio and rebuilds the dashboard. To try a different portfolio, use a **separate copy** and adapt the example in `demo.py` before first launch.

## Limits and privacy

This is an early, single-user release. Keep the server on your own computer. Back up your private workspace before upgrades. Do not share generated dashboards, login links, agent credentials or local data. The optional terminal connector is experimental and requires a trusted project, verified sessions and potentially paid model access. Windows has not been verified.

## Guides

- [PI planning and product owner inboxes](PI_PLANNING.md)
- [Sprint readiness and blockers](READINESS.md)
- [Agent setup, sprint execution and decision history](OPERATIONS.md)
- [Security and private vulnerability reports](SECURITY.md)

## Join the project

Pick a [starter issue](https://github.com/mmaun/progrello/labels/good%20first%20issue), propose a change or help test a release. Read the [contributor guide](CONTRIBUTING.md), [governance](GOVERNANCE.md) and [code of conduct](CODE_OF_CONDUCT.md).

Released under the [MIT licence](LICENSE).
