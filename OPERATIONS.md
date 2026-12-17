# Planning and optional agent connections

Start with the [local demo](README.md). These workflows require additional setup.

## Sprint staffing

During planning, the PO identifies roles needed for the stories and compares them with the Teams roster. Only uniquely named enrolled participants can be asked for availability. Open **Sprint summary → Story owners** to see the lead for every selected story, grouped by epic. Expand **Roles & coverage** or **Team workload** for details. During review, Progrello requests a separate support estimate from an unassigned session recommended by the PO or a volunteer for the same stories. If a session declines, another suitable candidate can be asked. Support estimates stay separate from committed lead hours and grant no execution permissions. Use **Request changes** to ask about extra QA, development or other roles. Suggestions are editable. An additional session needs separate setup and confirmation before its hours count.

An updating readiness card shows prior checks only while the same plan and evidence context still match. Approval stays locked during review.

See [Resolve readiness blockers](READINESS.md) for team review, optional evidence sources and read-only CI checks.

## Optional connectors

This is a single-user prototype. A roster entry alone cannot contact a bot. Managed mode requires local configuration and existing agent sessions. The demo does not install a background service. Agent turns can use paid allowances.

* The read-only planning tools run over standard input/output with `python3 -I pm/planning_tools.py TEAM_ID`. Use the team ID from the portfolio.
* For managed operation, first connect the PO inbox as described in [PI planning](PI_PLANNING.md). The local operator supplies .private/service.json with independent random entry and session secrets, an ISO UTC since timestamp and an agents object keyed by team ID. Set po_terminal to the worker socket, uid and role for the designated PO. Put member connectors under engineering.members keyed by exact roster name. The worker owns the full local Claude IDs, CLI paths and working directories. See pm/po_monitor.py and pm/connections.py for the configuration and policy checks.
* Use `python3 -I pm/pi_server.py --managed` and, from another terminal, `python3 -I pm/po_monitor.py open` on port 8765. Advanced adapters include a local A2A subset and a macOS worker. These require operator setup. External interoperability is experimental.

Keep data, generated dashboards, credentials, receipts and session histories private. See [Security](SECURITY.md).

## Sprint Execution Manager

With the managed planner, scheduler and enrolled team connections running, starting an approved sprint queues the PO handoff. Open **Sprint** for the latest status, scope and scrollable PO conversation. Scroll up for planning, assignments, check-ins, daily reports, handoffs and replies. Select **Details** for supporting evidence. Use **Board** for story updates and capacity, or **Settings** for connections, handoffs and autonomous execution. Every eligible team uses the same workflow.

- At kickoff the PO returns instructions for each non-deferred story owner. Only enrolled, unpaused owners receive their stories. The PO and engineers use their paired interactive terminals for planning, check-ins and delivery.
- Ask your PO on the active board to request updates or reply to a report. Messages persist across refreshes. The scheduler asks for a midpoint report at noon London time on the middle date of the sprint, rounding down for even lengths. If the application is offline, it requests the missed update while the sprint is active. A chat message cannot approve a deployment or edit scope.
- After the PO opens a scheduled Daily Scrum, refinement, review, retrospective or system demo during the sprint, the manager requests fresh owner updates. The PO receives the previous summary, missing responses and available evidence. The dashboard shows partial reports and outstanding decisions. A scheduled planning reminder never starts another sprint.
- The manager checks local connection availability and retries failed deliveries with the existing dispatcher. It requests a partial recap after 15 minutes without complete replies. An unavailable worker can reconnect during the round. The next ceremony requests a fresh update. The scheduler must be running, and Claude turns use the connected account's allowance.
- Acknowledgement alone never starts a story. The manager requires a reported artifact for progress, preserves newer board edits and never automatically marks work Done. Review the submitted artifacts separately. The manager only knows the evidence it receives.

### Pairing a Claude Code terminal

For an installed worker generate an account updater with the PO's exact roster name, terminal name, local reference and web ID. Use the full local session ID when available.

```sh
python3 -I pm/update_engineering_connector.py Pair.command --live --pair TEAM_ID PO_ROLE TERMINAL_NAME LOCAL_REFERENCE WEB_ID
```

Run the generated command in the account that owns the live sessions. It backs up existing settings and displays the local terminal IDs. Confirm a replacement only after checking the intended account, name, project folder and ID. A web link alone cannot identify a local process. In **Agent connections** use **Discover & test** to compare the ID prefix. The worker checks the full saved session ID and project before dispatch. Missing, renamed, duplicate, mismatched or busy terminals leave work waiting. Pair explicitly when changing sessions.

Keep each uniquely named Claude Code terminal open in its enrolled working directory. Use `/list-agents` to check local peer availability. The relay uses [Claude Code cross-session messaging](https://code.claude.com/docs/en/cross-session-messaging) to request a visible turn. It sends a notice pointing to private assignment and reply files in the worker’s receipts directory. Review any permission prompts there. The live terminal retains its existing tool permissions. Ordinary check-ins limit work to reading local evidence, preparing drafts and writing the reply. Those instructions do not sandbox the terminal.

A reply is recorded only when the assigned terminal returns the expected story IDs and valid update fields. A pending request, blocked permission or missing session does not count as progress. A live handoff consumes Claude usage for the relay and the recipient. The relay is a separate non-persistent message sender restricted to peer discovery and messaging. It never resumes the PO or an engineer. The live recipient owns the conversation. Earlier forked conversations remain historical data. The planner does not merge their histories or silently reopen them.

### Autonomous execution

Opt in per approved, started sprint through **Enable local work**. A paired live worker v4 is required for engineering. For an existing installation, generate an updater with `python3 -I pm/update_engineering_connector.py Enable.command --live` and run it in the account that owns the paired sessions. Keep terminals open. A missing or busy session waits for the enrolled identity.

The existing planner asks the PO to review eligible work on activation, on a new London date, after board updates or a PO reply, and on explicit recheck. The PO must confirm prerequisites and select the original owner. Deferred, blocked, expired and future work stays out. The planner can dispatch independent local assignments in parallel to distinct owners when the PO marks the entire group independent. The PO reviews each result. An earlier start requires a clear schedule, a PO proposal and confirmation from the assigned owner. **Pause new work** stops further dispatch. An existing terminal turn can finish.

The engineer receives instructions to inspect locally or prepare changes and offline tests in a private work folder. Open **Work evidence** for file paths and reported results. The connector checks reported files. Human review is still required to establish correctness. The terminal keeps its existing permissions. Use restricted accounts and tool permissions for enforced isolation. Progrello issues no authorization for repository changes, pushes, merges, deployments or rehearsals. These require separate human action.

### Two-way PO updates

In an active sprint open **Settings → Enable PO updates**. Each sprint has its own channel. Generate the v5 updater using the live installation command above and run it as the terminal owner. The existing managed planner detects the update and sends the paired PO one connection test with instructions for that sprint. It does not launch a second PO. Claude may request permission to run the local posting command.

The PO can initiate an update, blocker, question or reported decision from the paired interactive session. The command is specific to the team, PO role and sprint. Use the supplied command followed by the message type and one quoted plain text argument of up to 2,000 characters, or use status alone for pending and received IDs. Avoid confidential material. The helper verifies the sending account, terminal ancestry, local session ID, name and project folder. It requires the default local Claude session registry and a supported local socket peer PID. This is a local pairing check. Keep mutually untrusted operators in separate OS accounts.

The worker queues posts on disk. The planner checks the local queue on its existing clock, normally every 20 seconds, with no model turn for empty checks. After saving each message it acknowledges the unique ID. Replayed IDs have no further effect. Proactive posts appear in the sprint conversation and subsequent replies carry recent PO context. Reported decisions are informational. They cannot grant approvals, lift holds or move stories. A connected channel does not itself keep an idle PO thinking or allow messages from another session.

### Engineering handoffs

On an active two-way sprint, choose **Settings → Enable handoffs**. To include the most recent addressed request, use **Enable & review last request** instead. The planner tells the paired PO which terminals are enrolled. Use one outbox update per recipient, for example `To: QA | What is the latest test result?`. The planner also recognises direct requests such as “Paste this into the QA tab” followed by a colon and the message. Handoff routing uses messages received through the paired channel. See the reporting and recovery details below.

Routing uses exact team member names and the enrolled session identities. Busy terminals wait. The dashboard records the request, delivery state and acknowledgement. Information goes to a read-only reporting turn, with no execution authority. The rule-based review holds ambiguous recipients, apparent sensitive messages and repeated identical requests. For recognised restricted requests with PR numbers, it sends only a status enquiry referencing those numbers. Keep private data out of handoffs. Release decisions and engineering commands must use the separate approval process. Pause handoffs to stop new dispatches. Existing turns can finish.

### Delegated Authority

Open **Settings → Delegated Authority** and select a team. Confirm the standing policy once for that team. Current and future sprints inherit it. In **Sprint → Settings → Review sprint limits**, you can tighten specific permissions for that sprint. Other permissions follow the team policy, and stricter team rules always win. Choose **Use team policy** to remove sprint limits. Without a confirmed policy, existing dispatch behaviour continues. The proposal alone grants nothing.

Select a permission to inspect its evidence and available settings. Type or dictate short changes such as “Ask me before local coding” or “Block handoffs. Allow check-ins.” The local parser accepts supported phrases and rejects ambiguous changes. Compare the draft with recorded check-ins, handoffs and available assignment records. This is a retrospective classification, not a count of saved approvals. Only the final confirmation applies the rules.

The policy check runs before dispatch to the paired engineer. It covers owner check-ins, informational handoffs, local investigation and private offline coding and tests. It cannot enable a disabled workflow, lift existing holds, create a new terminal or permit external operations. A conditional check-in or handoff requires an eligible assignment that day or a separate decision. Local work still requires the original eligible story, owner, scope and PO prerequisites. Policies do not change terminal tool permissions. GitHub, PRs, deployments, live tests, spending and scope changes remain outside delegated execution.

Open **Sprint → Ask your PO** to review decisions. **Discuss** prepares a question in the composer. Sending it grants nothing. **Decline** records a refusal and queues a reply to the PO. **Approve once** releases a matching policy request. The PO must identify the sprint story and assigned owner, explain the match and confirm prerequisites. **Ask PO to check** requests another assessment without granting approval. A request with no eligible local action offers discussion or decline only.

With two-way handoffs, active autonomous execution and a confirmed policy, new recognised local requests in the PO outbox can trigger a scoped PO assessment. Progrello checks the exact assignment before dispatch. Mixed requests can be assessed for local work alone. Publishing and environment changes remain separate. Detection uses wording and can miss requests or include historical ones. Approval does not imply delivery or completion. The planner never reads unrelated terminal conversations.

Approval applies to the matching request, session, date and policy revision. Pause stops new covered dispatches. Revocation keeps them paused until a replacement policy is confirmed. In-flight work can finish. Decisions are stored locally in data/delegated_authority.json. Keep this file private.

### Keeping founder decisions in sync

Each sprint stores a decision register with its original PO requests, references, outcomes and evidence in private sprint data. The planner checks paired PO updates on collection and during its regular sprint refresh. The PO receives open references at check-ins and in chat. It can return a list of decision reports in `decision_updates` or use its paired outbox with kind `decision`. Use the exact supplied reference. For example, `Decision D-0123456789abcdef | approved | Option A`. For questions without options use `approved` or `declined`. Use `partial | remaining action` or `conflict | reason` when the decision is incomplete or disputed.

A clear reference and confirmed outcome close an informational question. A unique contextual match requests confirmation from the paired PO. Ambiguous or conflicting decisions remain open. No model is invoked for routine matching. Confirmations may use the existing PO allowance. Unreported conversations are invisible to the planner.

In **Sprint → Ask your PO → Already resolved**, choose an outcome and optionally link the matching evidence. **Decision history** shows the original question and updates. Closing a decision never authorises a job, removes a hold or changes scope. A separate execution request still requires its own policy check. Work already underway is unaffected.

## Team designer

1. Open **Teams → New team**. Describe the outcome. Local recommendations use Ollama on the planner computer with the same model as ceremony drafts. Keep credentials and confidential customer data out of the brief. If the model is unavailable, edit the labelled starter manually.
2. Review the chart. Ask for a change, or edit the name, mission and roles directly. A team has one Product Owner and one to eleven other sessions. Repeated roles are allowed. Use **Choose where to run → Connect later** to approve just the roster.
3. On the current Mac, click **Choose project folder**. Progrello checks Claude sign-in. Select the project in the Mac folder picker and confirm **Connect folder**. Review the exact account, folder and number of roles. **Approve & open sessions** starts Claude. On supported Macs, Progrello opens a team window with a named Terminal tab per role. Allow Terminal automation when prompted. Older versions and denied automation access can open separate windows. Existing sessions stay where they are. Approved local hosts reconnect when the planner restarts. They do not automatically replace missing terminals.

### Separate desktop account or Linux

1. For live terminals, choose the desktop username on this computer that owns the Claude Code login. Use a unique lowercase workspace label per project. The person controlling that account should run the host from a trusted copy of Progrello or extract the host ZIP in their account. Sign in to Claude Code first. Use Python 3.11+ and a Claude Code installation supporting named sessions, explicit session IDs and local agent discovery.
2. In Terminal, from the folder containing `pm`, run the command shown by the designer. Choose a trusted project directory when prompted, or add `--workspace "/absolute/path/to/project"`. Use a separate project copy for experiments. All members of this team share the selected folder. Review tool permissions, avoid concurrent edits to the same files and grant access only to a planner account you trust.
3. Confirm the host prompt and leave it running. In Progrello select **Check connection**. Review the actual account, path and session count. Approval opens one Claude session per role and records the identities. Check each window for Claude sign-in, trust and permission prompts. Sessions wait for assignments. Claude use can consume a paid allowance.
4. Use **Teams → Claude sessions** to check identity and availability. The managed planner also prepares the PO inbox and registers team members. No sprint is approved or started by team creation. The standalone demo has no automatic dispatch. Use the same account and label to restart the host. Stop it with Ctrl+C. This does not close existing terminals. A closed or mismatched session is not silently replaced.

The terminal host uses a local Unix socket with account checks. Anyone controlling the planner account can ask a running host to open terminals and deliver work with the host account's permissions. This is not an isolation boundary for mutually untrusted users. The host stores private role files, session identities and receipts under `~/.progrello-teams/`. The dashboard stores team designs under `data/`. Keep both private. Use macOS Terminal. Linux terminal launching with `x-terminal-emulator` is experimental. Windows is unsupported.

### Identify a session

On a Mac, the launcher labels each tab with its project, team and role, for example `Studio-Platform-PO`. Repeated roles are numbered. The Claude sessions panel shows the same labels. Labels describe the original pairing. The connector verifies the full saved session ID and working directory before dispatch.

For wizard-connected teams, **Claude sessions → Open missing tabs** asks for confirmation before opening closed sessions. It skips existing peers and recently launched sessions. It uses the saved session ID and requests a resume when local Claude history exists. Older teams keep their internal peer names. This does not automatically start a sprint.

## From initiative to sprint

1. In **Backlog → New initiative**, select a team, describe the desired outcome and save. Drafts persist locally in the planner’s sprint data. Saving sends nothing.
2. **Generate backlog** contacts the paired PO with the brief and team context. This needs a configured dispatcher, a verified PO terminal and enrolled engineers. The standalone demo supports drafts only.
3. Expand epics, features and stories to review value, priority, acceptance, dependencies and preliminary hours. **Discuss** asks a question. **Request changes** asks for a replacement proposal. **Reject** ends review. **Approve backlog** confirms scope only.
4. **Refine with team** opens a feature picker. Select one or more features. **Refine selected** requests estimates and dependency checks from the assigned engineers, then a PO review of only the selected pending stories. Only stories with positive confirmed hours and both checks can be selected. Recheck remaining work after blockers clear. If a request is interrupted, check the paired terminal before retrying. Live requests use your agent allowance.
5. In **Sprints → + Plan sprint**, choose a scheduled sprint and select scope. Dates come from the team calendar. Current sprints use only the remaining time, including any partial day. Upcoming sprints use the full window. Any displayed session ceiling precedes individual commitments and availability checks. Past sprints save local retrospective scenarios for selected ready stories, with no agent contact, reservation or delivery. **Kick off sprint planning** starts team planning. Selected work is reserved. Unselected and explicitly deferred stories remain available. Sprint approval and starting delivery are separate actions.

Existing plans are preserved. Scope already selected for a sprint is locked against replacement. Use a follow-up initiative for additional work. The planner adds refined records to the team’s planning context without rewriting the portfolio snapshot.

Each sprint has one status tab. The active sprint opens first. Draft, approval and delivery views use the same tab. Repeated sprint names include a date.

### Resolve refinement blockers

In Backlog, open **Resolve blockers**, select affected features and optionally supply context or a decision. **Resolve selected** contacts the paired PO and the assigned engineers for previously reviewed, blocked stories only. The context is shared with those recipients. Keep credentials and sensitive records out of it.

The PO proposes clarifications and may consult enrolled owners from the selected features in dependency order. Each reviewer receives the preceding replies. Expand **Team confirmations** to read the latest exchange. Assigned engineers reassess estimates and dependencies, and the PO checks their replies. Follow-up rounds require a concrete revised proposal and stop after three engineering rounds. These requests use your agent allowance. A missing confirmation keeps a story blocked. Expand **Blockers** for the issue, engineering owner and next action. Founder questions appear separately. When needed, include your answer as context on the next pass.

The review saves planning notes and confirmed estimates. It does not approve changes to scope, perform implementation, start a sprint or grant operational permissions.

### Discuss a sprint decision

In **Your decisions**, select **Discuss** to send a single explanation request to that team’s connected PO. Reopen the thread to read the saved response. Type a follow-up and press Enter to send. Shift+Enter adds a line. Closing the conversation leaves the choice open.

**Approve** accepts the displayed proposal for planning. **Reject** asks for an alternative. Either sends the decision immediately and starts a PO readiness review. Neither starts delivery, grants operational permissions or approves a release. Keep unrelated changes in the separate draft composer.

## Local source for sprint assignments

A verified terminal can be open in a different folder from the application. For connectors running under the planner's desktop account, an operator can supply a fixed source snapshot per team and sprint. From a trusted project Git root, list individual files you have reviewed for secrets and permission to share with the team.

```sh
python3 -I /path/to/progrello/pm/project_source.py TEAM_ID BOARD_ID src/example.py tests/test_example.py
```

Use the team and board identifiers from the sprint URL. The command copies selected regular source files from the local HEAD commit into a private, read-only directory under `~/.progrello-sources`. Uncommitted edits are excluded. The snapshot stays local until removed by the operator. File permissions protect against accidental edits. Processes running as the same account share its trust boundary.

Set up the snapshot before starting local work. If execution is already waiting, request a PO recheck. An inspection reviewed as in progress can advance to implementation once on a manual recheck that day. The PO must verify prerequisites again. Only the isolated work folder is available for implementation, and the original checkout stays untouched. Review the returned files and test evidence before authorising any publication.

## Review and corrections

With local work enabled, the PO can return specific acceptance gaps to the original owner. The previous files are reference material. Each new assignment gets an isolated work folder, fresh prerequisites, the same terminal checks and the normal authority policy. A change of scope, a blocked story or an expired work window prevents dispatch.

For older drafts in review, use **Ask PO to recheck** once. The PO identifies the remaining gaps. Subsequent actionable corrections trigger another PO planning pass after the safe queue drains. A decision, a missing prerequisite or a stopped queue can leave execution waiting. After three unresolved submissions without evidence of progress, the planner asks the PO to investigate. It compares reported tests and file lists with the prior submission and considers the gap and the PO’s evidence of progress.

Local acceptance requires the engineer’s files, test report and evidence plus the PO’s acceptance evidence. It stays **In review** for final sign-off. The PO can plan newly eligible work within the approved dates. Pushes, merges and deployments always remain separate.

## Sprint coordination

Starting a managed sprint requests two-way reporting from its paired product owner. **Two-way connected** means Progrello has received an actual report. The connector checks identity and keeps each sprint separate. A changed identity requires confirmation. A disconnected host can resume with the same pairing. No replacement terminal is created.

If the normal reporting command fails on a same-account team host, Progrello can ask the verified PO to print a sprint-specific status line instead. The local planner scans new output in that paired Claude session’s JSONL file from the time the fallback starts. Only explicitly marked assistant lines for this channel become sprint messages. When the session maps to one active sprint, the planner also checks short direct user turns for relay requests and decisions. It keeps a timestamp and deduplication key for recovery. If a matching report is missing after 45 seconds, it can ask the same PO to recover the handoff up to twice. The PO can read a private receipt file with recent message IDs, times and previews. A report is evidence, never a release instruction. Other accounts need a functioning connector outbox. Agent requests can consume model allowance.

**Sprint → Settings → Team monitoring** controls local checks and the inactivity interval for all sprints on that team. With local execution enabled, defaults are five and thirty minutes. A local check does not call an AI model. New reports, review results and due dependencies can trigger PO coordination. Idle reminders are capped at two per unchanged work state per London day. New evidence can trigger additional coordination and consume model allowance. The existing planner must be running.

Enrolled specialists can prepare planning checklists before their review window. The PO may request availability from enrolled specialists. Independent evidence review requires an agreed support slot and respects its dates. No consultation grants implementation rights or changes story ownership. The sprint conversation shows the replies. Forecasts are recorded separately from commitments. A manager can keep the approved date or explicitly adopt a forecast inside the sprint when execution is idle. Dates outside the sprint require replanning.

## Private remote access

Keep Progrello running on an awake computer. Install Tailscale on the host and your personal device, sign into the same account on both and enable MagicDNS and HTTPS for private Serve. The host needs the Tailscale CLI. A public certificate record will include the computer's DNS name. Leave Funnel off and reserve HTTPS port 443 for Progrello.

1. On the host, open **Settings → Remote Access** and select **Enable private access**. If Tailscale requires administrator consent, enable Serve in Tailscale and retry.
2. Open the displayed HTTPS address on the second device with Tailscale connected.
3. On the host select **Pair a device**. Enter the eight-digit code on the second device within five minutes. A code works once and allows five attempts.

Pair only trusted browsers. Each paired browser has founder privileges for 30 days, including the ability to make decisions under the existing approval rules. On the host, **Revoke all** invalidates paired sessions and outstanding codes. **Turn off** also requests removal of the matching Serve route. Check `tailscale serve status` if removal fails. Keep the local `.private` directory confidential and outside version control.
