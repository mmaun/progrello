# AI Programme Manager

### Memory and learning (V4.0 and V4.1)

Open **Settings → Memory & learning**. Choose a team to search by topic or ticket keyword, inspect outcomes, mute a lesson or check the permission history. The programme manager must be running and enabled. Switching off memory clears its derived index. Original work records and existing decision history remain intact.

The local planner indexes saved sprint, Kanban and refinement records on a scheduler cycle. It stores categories, outcomes and team-specific fingerprints of ticket terms in SQLite. Raw conversations are excluded from this index. Search uses FTS5 when available and falls back to SQL. Corrected records replace earlier snapshots. A disagreement between a story and its latest resolution appears as a conflict. Historical events remain labelled separately.

Automatic recall requires existing read-only check-in and routing permissions. Sprint delegation stays within the sprint. Team-wide refinement advice requires team delegation. A pause, revocation or expiry takes precedence. Recall can change the order of evidence already in a sprint request. Planning can favour a successful technique or avoid an ineffective one. Both use existing requests. Learning creates no new AI calls, changes no delegation records and cannot authorise execution, spending, pushes, merges or deployments.

Lessons summarise observed outcomes. For example, a story closing after repeated PO checks does not establish that the checks caused closure. Confidence equals successes plus one divided by the number of known outcomes plus two, using the latest 32 known results. Two consecutive failures or fewer than half succeeding retires a technique. At least two results and 65% confidence qualify it as useful. Lessons expire after 90 days without fresh outcomes. A muted tip stays muted until restored. Mandatory corrections still apply.

With sharing enabled, a predefined planning tip may be suggested to another eligible team if two other delegated teams found it useful and the receiving team has no local results for it. No ticket text, decisions, permissions or identifiers transfer. This is local feedback, with no model training or automatic source edits.

### Founder briefing

Open **Overview → Founder briefing** for the current sprint outlook, changes since yesterday morning, outstanding decisions and risks. Expand a team to see recovery steps, handover status and historical delivery measures. The existing local manager records the morning snapshot on its first run after 08:00 London time. It needs to be running. There is no external notification.

### Continuous delivery

For each opted-in sprint, the manager checks for ready work when assignments finish or the board changes. It asks the PO to allocate independent work to available owners. An earlier start requires PO evidence, owner confirmation and a clear schedule. Fixed starts, unresolved dependencies, holds and founder approval gates still apply. The finish date remains unchanged.

Submitted local drafts trigger handover checks. Missing evidence goes back to the original owner. The PO can nominate a verified independent reviewer. When the sprint allows independent evidence review, the reviewer can assess supplied material before the planned review date, subject to their availability. No file reads, test runs or releases are authorised by this feature. The PO receives findings and can return specific gaps to the owner for replanning through the normal execution controls.

The sprint conversation and founder briefing distinguish requests, receipts and evidenced findings. A reply alone cannot complete a story. New revisions invalidate outstanding review requests. The same coordination limits apply across these checks.

### Enable coordination

In **Settings → AI Programme Manager**, enable the manager and clarification. Under **Coordination**, save programme defaults for current and future sprints. Choose a team or active sprint in the same menu to turn off individual features or reduce daily board checks. **Use inherited** removes that override. Each active sprint needs approved execution, delegation for check-ins and routing, and a verified PO. Before defaults are saved, new sprints start with coordination off. Previously disabled sprints retain their restrictions. A change in PO or approved scope requires verification before coordination can resume. The optional evidence review permission is separate. Switching coordination off cancels pending V3 requests and leaves existing sprint automation unchanged.

- The manager investigates up to two risks per sprint per day, asks the PO for alternatives, checks with the owner and returns evidence to the PO. It can follow up after 90 minutes if still blocked. Board evidence determines closure.
- The PO can nominate an available teammate for an independent review of supplied evidence. The teammate must confirm capacity first. Hiring, new sessions and changes to story ownership require human action.
- For the same confirmed dependency on two opted-in sprints, the POs exchange expected dates and readiness, check receipt and propose recovery if needed. Their private replies stay with their own teams.
- Each sprint can queue up to eight read-only requests per London calendar day within the shared manager limit. Requests use the configured Claude allowance. Spending, pushes, merges, deployments, permissions and scope decisions remain with the founder. A response cannot grant authority.
- Observations start when monitoring runs. Dated completions, recorded blocks and measured hours inform future planning for the same team. With three or more dated completions the median delay can advance risk warnings by up to seven days. Missing actual hours remain unknown.

### Review requests in sprint chat

Select a teammate with @ and ask them to review an item. Progrello asks the verified teammate to acknowledge the request, estimate timing and identify blockers. The team reply and the PO summary appear in the sprint conversation. This does not grant file access or start testing.

With V3 coordination enabled, the PO can return up to three structured requests per ordinary founder chat reply. Each requires an enrolled member, an open story in the same sprint and a status or review enquiry. When Progrello recognises a promise without those details, it asks the PO once for clarification. If the recipient or story remains unclear it reports the gap. The same member, story and purpose reuse the same exchange within the day. The shared and per-sprint limits still apply.

An explicitly information-only coordination enquiry can move to answered after fresh replies from every requested member and a matching PO receipt. Separate approval requests remain open.

## Programme review

The optional manager reviews incoming PO reports in active sprints. A delivery failure can mention an old approval without asking for a new one. The manager compares each report with same-sprint evidence. It can ask verified members for facts and send their replies back to the PO under your delegation policy.

## Getting started

1. Use a local planner with its existing scheduler enabled. The offline demo keeps automatic processing disabled.
2. Sign in to Claude Code with a subscription in the account running the planner. The manager looks for the Claude CLI on the planner's path or in the user-local bin directory. No dedicated Programme Manager terminal is needed.
3. Open **Settings → AI Programme Manager**. Enable message review, select a daily limit and save. New installations start with reviews and clarification off.
4. Open an active sprint. Look in the PO conversation and expand **Operational follow-up** or **Needs your decision**. Review the original message and supporting records before acting.
5. In Settings, choose **Refresh** for usage and recent assessments. Disable review to stop new reasoning calls. Calls already started may finish.

## Boundaries

The planner stores selected conversations, story status, decisions, local preparation receipts and history in a private SQLite database under the ignored data directory. Treat it as sensitive. It is local and unencrypted. Disabling processing retains the memory. Stop the planner and archive or remove the data/.programme-manager directory to reset memory and settings. This does not remove source sprint records.

Reasoning uses Claude online. Selected same-sprint text is sent to the provider, with common secret patterns and URLs redacted. Redaction is incomplete by nature. Only enable this option if you can share the underlying records. The model runs without built-in tools, project MCP servers or a saved interactive session. Its output must reference supplied records. A valid citation does not guarantee the interpretation is correct.

When first enabled, the manager reviews outstanding registered items and up to three recent PO messages per active sprint. Subsequent verified inbound reports and linked decision changes trigger new assessments. The planner checks the local queue on its existing clock. Idle checks make no model call. Each call can batch up to eight reports. The UTC daily limit counts attempted manager calls across all teams. Token counts include reported cache usage and exclude other agent activity. Failed and interrupted calls require manual retry. Original cards remain available when advice is missing.

Optional clarification uses the existing verified PO route and a fixed read-only question, at most once per eligible recent report under confirmed check-in authority. Other PO and engineering turns consume their own allowance. The manager cannot grant permissions, approve decisions, dispatch code changes, authorise spending, push, merge or deploy. A direct report is distinct from a delivery receipt.

## Founder decisions and historical checks

The manager can request clarification for any assessment marked as missing evidence, including an update. Routine questions are eligible for 15 minutes. An update linked to a disputed local receipt can trigger a read-only history check for up to 24 hours. The check uses the existing verified PO, links to the original request, and asks for the exact founder wording and evidence. The agent cannot grant a permission. Unmatched evidence remains visible for review.

A corroborated completed request moves to **Resolved elsewhere**. The original receipt and any recorded conflict remain in history. This outcome grants no authority. A development rehearsal requires its own decision. A verified direct decision followed by acceptance on the same revision can retire a stale rehearsal request without repeating it.

A scoped rehearsal card offers typed confirmation only for an explicit, bounded development-only rerun with an identified change and revision, synthetic data, stop conditions and a matching confirmation phrase. Confirming records the decision and informs the paired PO. The dashboard does not run the rehearsal. Work-plan questions without a sufficiently specific scope can be discussed or declined. Pushes, merges and deployments remain under founder control.

## Reading the sprint inbox

**Needs your decision** counts actionable founder cards. Schedule changes and AI suggestions appear separately. A recognised governance test offers **Approve in test**, **Decline** and **Discuss**. The first two save a simulated choice in sprint history without sending it. Discuss sends your question to the PO as a hypothetical. For real record-only proposals, recording a choice does not grant execution authority. Review the original wording before choosing.

The manager can link a simulated proposal to a cited earlier choice. Budget comparisons check the subject, currency, amount, direction and test status, including rewordings such as allowance. A simulation never grants real authority. The PO receives the saved choice, time and scope. A button selection carries no typed founder quote. Explicit repeat references group related information lookups. The original messages remain available. A linked PO answer can retire an information question. A lookup naming another team links to that team's sprint page for a separate enquiry. The manager does not retrieve that team's records or send the question across teams.

### Read-only coordination

In **Settings → AI Programme Manager**, enable message review and read-only clarification. If a team has no standing policy, open **Sprint → Settings → Delegated Authority** and select **Allow for this sprint**. This grant expires with the sprint and is bound to the current PO channel. Stop it from the same screen. Standing policies take precedence. Disabling coordination prevents new managed requests. A message already sent may still receive a reply.

For a recent report, the manager checks cited sprint stories and resolves the names and roles against the enrolled roster. Requests with an ambiguous recipient or story remain unsent. The supported enquiries cover story status, reviewer availability and an indicative development environment estimate. Up to four named participants can be consulted about a review. The dispatcher sends fixed questions to verified sessions only. It checks the pairing again at dispatch. Read-only coordination cannot assign engineering work, change dates, spend money, push, merge or deploy.

The conversation shows the difference between a queued question, a member reply and acknowledgement by the PO. Acknowledgement records receipt only. It never marks a blocker resolved or a story accepted. The existing scheduler checks pending requests after restart. Reports older than 30 minutes cannot start new enquiries. After five minutes without complete replies the manager can ask the PO for existing evidence once. At 15 minutes it flags overdue follow-up in the conversation. Late member replies can still be reported. A fresh founder decision requires a separate request.

**Example** — Ask the PO to contact the named architect and reviewer for availability on a specific registration story. Check the conversation for each reply and the PO acknowledgement. A second risk report about the same open enquiry should reuse the existing requests.


### Acceptance reports

With review enabled, a verified PO decision in an active sprint can move a uniquely matched story from In progress or In review to Done. Use the following format with a story title and evidence.

> PO acceptance: Export summary. Acceptance is met for development. The reviewer confirmed the sample export matches the specification.

Matching ignores a version suffix or a scope suffix after a middle dot. Ambiguous titles, stale reports and unverified channels leave the board unchanged. A completion records the PO's assertion and retains the previous status and note. It does not certify a release or independently rerun tests.

### Ask for a sprint update

In **Ask your PO**, type `@` to see the selected team's roster. Filter by name or role. Click a person or use the arrow keys and Enter or Tab. Escape dismisses the list. Repeat to include more people, then send when ready.

> @Alex @Sam please report sprint progress, blockers and confidence.

With read-only coordination enabled, sprint check-ins go to the selected verified members. The PO receives their fresh replies for a summary. You can also ask for a whole-team update. A check-in needs no story assignment. Duplicate requests can share the same active check-in. Mentions grant no approval or engineering permissions. Other questions continue through the PO.

For a deadline check, include the date in your question. Members receive the original sprint check-in with the request date in London time. The sprint end is provided separately. A second question to the same people opens a separate check-in when its wording changes.

For a blocker, ask the PO to contact the people involved and establish what is missing, who owns the next step and when it can happen. A read-only enquiry can reach named teammates without a story assignment when the Programme Manager identifies the same recipients in the verified request. Members answer from existing knowledge. An unconfirmed access report does not establish that access is denied.

### Connection recovery

When an enrolled Claude session is enabled or a team is attached, the planner checks the existing session identity and return channel. Active sprints also check connections in the background. A recent mailbox receipt for the same terminal can satisfy verification. A new connector instance or a return from an observed disconnection requires a fresh challenge. A changed session ID or project requires pairing again.

An unsuccessful check is retried after 30 seconds and then 90 seconds, subject to planner activity and terminal availability. After three failed checks the sprint shows a link to connection settings. The planner continues checking for recovery without continually waking an unchanged, unresponsive session.

If the pinned terminal reads the mailbox challenge and returns its exact value in the terminal, a read-only sprint check-in can proceed for 15 minutes. This limited route still requires the sprint's delegated check-in and routing permissions. It does not verify mailbox writes, change permissions, start engineering work or approve a release. Previously received answers are kept while outstanding recipients reconnect.

### Work plan delivery and requested consultations

The PO receives a bounded work plan with a maximum of 18,000 characters in the serialized terminal request, including escaped characters. Eligible stories retain their full acceptance criteria. Other stories retain their identity, owner, dates and status. Progrello retains holds, dependencies, revision instructions and recorded decisions. It groups check results by outcome and adds recent evidence as whole records while space allows. The original evidence remains in local storage.

The PO must affirm that the assignment was readable and return its end marker. The dispatcher rejects missing, partial and mismatched acknowledgements before applying assignments. A retry carries less optional history. If essential data alone exceeds the limit, the planner holds the round after bounded retries. A valid receipt confirms that the PO returned the marker and attested to reading the assignment. It cannot guarantee comprehension.

In Ask your PO, a request such as “Work with Design and QA to establish the prerequisites, owners and earliest completion date” uses the current sprint roster and read-only coordination permissions. Use @mentions for similar names. Each requested participant has a separate receipt. The PO receives the combined results after fresh replies arrive. If a participant cannot be reached, the follow-up reports the gap. Historical answers do not count as replies to a new enquiry.

### Ask another team's Product Owner about dependencies

In the active sprint chat, explicitly name the other team and ask for a dependency assessment. For example, “Coordinate with the Design Product Owner to check integration dependencies, availability and risks.” Both teams must have read-only coordination enabled and paired POs. The named team must have one active sprint.

The other PO receives your question with its own sprint context. Include only information you want to share with that team. Its answer appears in the original chat and goes to your PO for comparison. Neither team receives the other team's full decision register or conversation history. The exchange does not grant authority to change work or priorities.


## Daily brief and recovery checks

Open an active sprint and expand **Daily brief** for the current board outlook, owners, target dates, PO response and linked team enquiries. The forecast is a schedule warning based on evidence. It does not estimate a probability or assume throughput.

- Blocked work, missed deadlines and forecasts beyond the agreed target show **At risk**. An open story due today or tomorrow, or work still unstarted after its start date, shows **Watch**. Missing dates remain unknown. Deferred stories are excluded.
- With read-only clarification, active sprint execution, verified PO pairing, check and route permissions and available manager budget, the existing monitor requests a recovery plan once per London day when needed. It includes up to six priority stories and three active dependency reports. The board is checked afresh each cycle. A reply does not close a story. The next daily check follows unresolved risks.
- Ask for a dependency check by naming the other team's Product Owner. Each PO checks their own records. The initiating PO compares replies. The brief tracks the latest exchange per linked sprint. Older free-text replies have no structured assessment. Open a fresh enquiry to refresh them.
- In **Ask your PO**, type `Decision history` followed by a decision reference to retrieve a verified outcome locally. A simulation or historical receipt never authorises action. Unverified or conflicting evidence requires review.
- No recovery check can grant spending, push, merge or deployment authority. Those decisions remain with the founder. No new scheduler or connector is required.

## Ask Progrello

Choose **Ask Progrello** in the portfolio navigation, select active sprints and ask a read-only question. Each selected PO receives the same question and their own sprint context. Include only text suitable for all selected teams. The Programme Manager compares the independent answers with available board, backlog and roadmap evidence. You see one consolidated answer. For delivery forecasts, expand **Risks and recovery plan** for threatened stories, staffing constraints and suggested next steps.

**Chat history** reopens the saved conversation. **Send follow-up** uses the same selected sprint boards, including after a reload. Changing the selection or choosing **New chat** starts a separate conversation. **Reassess** compares the latest answer with current boards using existing PO reports.

The Programme Manager receives the selected sprints’ decision registers, including dated events, local preparation receipts and planning choices. The model receives redacted excerpts and up to six earlier questions and assessments. Each PO receives only prior questions and its own replies from the same paired channel. Long exchanges may be shortened to fit. Earlier messages and simulated outcomes cannot authorise operations. Consult the original decision record before acting on a disputed or expired approval.

Team labels are resolved for display without changing the connection keys. Older summaries with ambiguous member numbers do not identify a person unless a unique match is available. New briefings group the findings and next steps under short headings.

If a connection drops, keep the tab open while the planner reconnects. If delivery remains unconfirmed, retry the unchanged question with the same team selection in that tab. The planner uses the same request identifier to avoid a duplicate.

The local planner, Programme Manager, read-only clarification, paired POs and sprint check and route permissions must be enabled. The comparison uses the configured Claude subscription and the manager's daily limit. The conversation is stored in local sprint data. Stop waiting cancels further processing but cannot recall delivered questions. Retry assessment reuses collected evidence. This channel cannot start work, grant approvals or edit the board.

### V3.2.1 board reconciliation

For an active approved sprint, enable Programme Manager, read-only clarification, sprint execution and V3 coordination with a paired Product Owner. Existing delegation, daily limits and pause controls apply. Reconciliation uses the verified PO session and can consume the connected account’s allowance. It never grants permission to spend, publish, merge, deploy or change access.

Progrello checks existing and incoming evidence in batches of up to four stories. The PO must identify the accepted scope, confirm the criteria and cite prior acceptance and a separate supporting record. The planner checks story links, evidence and freshness. A hold keeps the story open. Superseded replies cannot close stories. A confirmed clearance with work underway can move a blocked story to In progress. Closing a story withdraws outstanding date requests without changing the agreed dates.

Open **Sprint scope** and expand a story for acceptance history and linked follow-ups. **Backlog → Backlog follow-ups** lists residual work outside the sprint commitment. Update an item with evidence to track it through review and resolution. These records are not automatically scheduled for implementation.

Checks run on the existing planner cycle. In **Settings → AI Programme Manager**, set **Daily board checks per sprint** for all teams. The default is eight per London day. Choose 0–100. Zero pauses new board checks. Saving keeps today’s usage and existing requests. Checks include backlog recording and verification and count towards the overall AI call budget, which resets at midnight UTC. Each story can appear in up to five status batches per day. Each backlog recording and verification step has at most two attempts a day. A busy or offline PO, missing evidence or exhausted budget may delay updates. Recorded test results are evidence from the team. The planner does not run those tests itself.

New evidence triggers a check on the next planner cycle with available allowance. A verified PO can report work underway, a submission for review or a blocker with a dated source. Planned dates alone never move cards. A hold records missing evidence for reassessment when records change or on a later day. Ask for the relevant owners and reviewers by story title or use explicit mentions to choose recipients.

When a story in review requires recorded backlog decisions, include that requirement in its criteria and note. The PO can append existing clarifications and deferrals to the linked team feature. Progrello requests a separate readback against the saved receipt before closing. Open the receipt from Sprint scope. An unmatched or busy backlog, a changed version, missing evidence or a rejected readback can delay completion. The record preserves the original scope.

To identify the full source directory for a team, run `python3 -I pm/board_events.py TEAM_ID /absolute/project/directory` under the planner account. Use the team ID from its Teams URL. This records a local path in private settings and grants no file or command access. Without a configured directory, the planner flags the source as unknown.

### V3.2.2 continuous resolution

For opted-in sprints the planner connects verified check-ins, PO assessments, missing evidence, board transitions and existing downstream readiness checks. Open **Sprint → Automatic follow-up** for active checks, or expand a story for its last 32 changes. A check-in spanning several stories must identify each once by exact ID. Progrello retains the original reply and attaches excerpts to the matching stories. A narrative pass alone cannot close a story.

If a PO assessment identifies missing owner or reviewer evidence, the planner requests existing results from a uniquely identified, paired member. It cannot request test execution or access. Requests can retry after 15 and 30 minutes, with up to three attempts per day within the shared limits. The connector handles transport retries separately. A changed pairing, stale revision or paused authority prevents dispatch. Pending checks persist in the sprint record. New evidence and the next allowance window are considered on planner cycles, with no guarantee of a response time.

When the PO has explicitly accepted the original scope and attested all criteria, with just the independent test receipt outstanding, the planner can match a structured receipt for that story, request and revision without calling Claude again. It checks for conflicting evidence, changed scope or limitations. More complex cases require a new PO assessment. Developer updates alone, forecasts, acknowledgements and test counts never grant approval. A later contradiction flags a completed story for review without silently reopening it. Existing work and release controls still apply.

### Sprint evidence and check-ins (3.2.3)

Blocked-story enquiries use the current sprint's blocked cards. Check-ins carry bounded story context and never confer permission to execute work. An exhausted connection can receive one fresh verification attempt for a new outstanding request. Check Agent Connections if the paired session remains unavailable. An unanswered request is never a receipt.

A missing owner report or independent review can trigger a targeted evidence request within the team's policy and allowance. Combined replies must identify each story explicitly. A scoped pass requires corroborating PO acceptance, matching evidence and separate follow-ups for limitations. An unmet criterion, changed scope or conflicting result keeps the review open. Offline acceptance provides no authority for live operations.

The planner evaluates changes per story, preserves earlier notes behind verified publication updates and suppresses repeat assessments of unchanged evidence. Spending, pushes, merges, deployments and stop instructions keep their existing controls.

### Delivery recovery and sprint follow-ups (3.2.4)

Ask Progrello shows an interim board summary during a partial multi-team enquiry. Each team's last story update and reply status are separate. A team without a fresh reply remains unconfirmed. The combined assessment requires all verified responses and uses the existing AI budget. Cancelling stops the enquiry.

The local Claude connector (protocol revision 9) serialises relay startup and rechecks the pinned session. A terminal-only challenge supports read-only coordination. It does not grant file permissions or establish mailbox access. Existing installations running a separate worker must update it under its own desktop account. A fresh verified exchange can bring forward an existing portfolio retry without increasing the retry budget.

In an active coordinated sprint, explicitly ask the PO to “consolidate duplicate follow-ups and create missing backlog items using existing evidence”. Progrello validates structured edits against the current team, original story links and roster before saving. Only unscheduled follow-ups under Done stories are eligible. New items require a supporting quotation and acceptance criteria. Consolidation keeps the original records and connects both stories to one active item. A stale request, missing evidence or changed policy prevents the write. Earlier conversations are never replayed as edit instructions.


### Sprint reviews

The PO and assigned independent reviewers report findings together by priority. P0 and P1 block sign-off. P2 and P3 become unscheduled backlog follow-ups. Missing evidence and unmet criteria still prevent acceptance. Progrello allows one automatic local correction by the original owner under the existing team policy. The reviewer verifies the correction. Any remaining high-priority findings go to the PO for resolution. A new day or another planning check does not grant a second correction. Existing founder approval requirements still apply.
