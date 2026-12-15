# Resolving sprint blockers

In Sprints, open a draft team plan and choose **Resolve readiness blockers**. A connected team PO, managed delivery and a current unapproved sprint are required. Planning uses the connected agent accounts. Pause stops new requests after active turns finish.

The resolver gathers configured evidence, builds a sprint backlog and dependencies by owner, asks enrolled owners to review the evidence and sends the results to the PO. The PO can request bounded follow-ups. The dashboard separates planning from permission to execute, release or deploy. An unavailable source does not count as proof. Team members must independently report point capacity. The resolver never converts hours into story points.

A lower net capacity is applied to a draft only when the owner's explicit net value matches the PO's deductions and still fits the assigned hours. The audit appears in **Dependency review**. Scope, estimates and permissions stay subject to review. After the team runs out of actionable questions, Auto follow-up checks configured sources hourly through the existing local planner. Keep the planner running. A new verified reference, test report or change to a selected pull request or its checks can start another review using connected agent allowances. Timestamps, reordered checks and unavailable evidence alone do not trigger agent calls.

Choose **Stop follow-up** to stop waiting. During an active review use **End session**. A changed plan, approval, sprint expiry or missing PO route stops the watch. After three automatic reviews use **Resolve readiness blockers** to start a new cycle. For unconfigured sources or a purely verbal update, supply the new evidence to the PO directly. The monitor does not run tests, inspect clusters or grant access.

## Decisions during readiness review

When an engineer can answer a pending question, a separate founder decision can stay open. If the PO names an environment owner without asking them a question, the resolver requests a read-only report once per review cycle. **Open actions** shows outstanding checks. **Follow up now** asks the recorded owner or the PO for a current answer.

The resolver records a planning confirmation as resolved when it can match a saved approval to the condition and the PO explicitly reports it applied. It retains the original condition and evidence under **Resolved**. Unmatched decisions and operational permissions stay open.

For a quarter without published objectives, choose **Mark PI planning undone**. A separate **Approve PI mapping exception** applies to that sprint scope only. Each exception is excluded from the score only after its remaining checks are satisfied. Changing the plan can invalidate the exception. Approval and delivery are separate actions.

## Local operator setup

The following JSON is illustrative. Keep real configuration, board data and credentials out of Git. Only use trusted local configuration files. GitHub access uses the locally authenticated GitHub CLI and read-only requests. Use a dedicated account with access limited to relevant repositories. No bot can specify a command, repository or file path through its answer.

In data/evidence_sources.json list the pull requests for each team. The story field connects evidence to a selected story. Successful checks do not verify a deployment.

```json
{"studio":[{"story":"reservation","repo":"example/calendar","number":42}]}
```

In .private/readiness_sources.json optionally select an existing GitHub CLI account and attach verified planning references or CI reports. Replace each placeholder with the local value. Omit unused fields. The operator supplies the interpretation of each reference. A matching digest verifies unchanged source content, not the interpretation. No raw file content goes into planning requests.

```json
{
  "studio": {
    "github_account":"example",
    "records":[{"board":"draft-id","path":"/path/to/evidence.md","line":3,"sha256":"hex-digest","finding":"Reviewed dependency order","expires":"2030-01-01T00:00:00Z"}],
    "reports":[{"board":"draft-id","story":"reservation","repo":"example/calendar","artifact":123,"sha":"full-commit-hash","report":"junit.xml","suite":"tests.booking","case":"test_availability"}]
  }
}
```

Use a one-based line number with SHA-256 over UTF-8 excluding the line ending, or omit line to hash the entire file. Supply an expiry on temporary findings such as deployment snapshots. No automatic cluster login or changes are made. Live environment checks require separate operator access. The resolver checks the artifact digest, commit, exact test class and case name in memory. A missing, skipped, failed or duplicated case cannot establish a pass. Reports must be available and unexpired. The dashboard displays open dependencies separately from founder choices.

The founder’s Programme planning board combines the saved dependency rows from current draft sprints. It excludes deferred stories and rows with ambiguous or mismatched owners. Only a team's own lane is supplied to its PO. A newly complete lane can trigger one PO verification within the automatic review limit. Mapping does not establish coordination, PI approval or delivery.

## Engineering verification

In a draft sprint with a completed readiness review, choose **Verify engineering**. This starts a new planning session and uses connected agent allowances. The PO selects read-only checks from a local catalogue. Each selected check stays with the story owner. The local planner runs the configured evidence readers, asks the assigned engineers to review the findings and vote again, then returns results to the PO. Expand **Engineering verification** for the individual findings. A review count measures responses, not passing tests.

The verifier cannot run arbitrary bot commands. It reads pull requests, test artefacts, pinned CI job logs and approved local snapshots. It never executes repository code. It checks the configured GitHub job ID and head against the current PR before reading a log, and only passes configured findings for matching markers on failed jobs. Skipped or missing checks are incomplete. A record is evidence of its stated observation only. Deployment observations require a fresh operator-provided snapshot with an expiry. No live cluster permissions are delegated to agents.

To add a diagnostic job, add a jobs array to the private team configuration. Each entry contains board, story, repo, number (configured pull request), job (integer), sha (40 lowercase hexadecimal characters), markers (nonempty array of exact log fragments) and finding (brief explanation). Add story and label to a dated record to offer it for verification. Keep these operator files private. Checks use the existing team evidence sources and follow-up limits.

Failed checks are grouped by story under change review. The existing delivery process must authorise technical changes. Founder holds stay separate. Neither a finding, a vote nor a PO reply grants permission to edit, merge, deploy or perform a restricted operation. No automated remediation is enabled.

## Session capacity

The team policy can set target_hours_per_session to a daily planning target from 1 to 24. Each enrolled session gets its own budget, including weekends. Lower session limits take precedence. The capacity window uses London dates and includes only time remaining on the first day. Each member forecasts achievable active time and records leave, operational reserves and other commitments. Sprint support that has not already been deducted is added to that member’s own story load. Shared model and tool limits can reduce capacity. No bot is kept running by this policy.

For teams without historical point velocity, the PO can use hours after all assigned owners explicitly confirm no velocity, net hours and additional support. Missing or conflicting evidence remains pending. Each member must fit individually. Teams with established point history keep their point check. For comparison the dashboard lists estimated hours of completed stories from up to three previous sprints, not measured session time.

Unresolved checks are assigned to the PO and relevant owners. While follow-up is enabled, unresolved actions go back to the PO after 24 hours without resolution. The same three-review limit applies to evidence changes and overdue actions.

Open actions lists the owners and next step for each pending or failed check. **Follow up now** requests clarification from the PO-designated connected owner, or from the PO when no current owner can be reached. It reuses the other members’ replies. It does not bypass the approval process.

### Story readiness

Use **Reassess stories with PO** in the open actions for Definition of Ready. The PO focuses on unresolved stories and checks the complete selected scope. Deferred work is excluded. Expand **Story readiness** to see each owner and reason.

A managed risk needs a mitigation, coordinated dependencies and a checkpoint by the story deadline. Missing planning prerequisites block readiness. A planning review never grants permission to deploy, merge or run a rehearsal. Older reviews retain their original result until reassessed.

### Conditional kickoff

Approval opens at **75% or more** of applicable checks, using the exact fraction before rounding. Six of eight or eight of ten qualifies. Approved exceptions are excluded. Pending and failed checks stay visible. A current review and the founder’s goal, scope and capacity approvals are required. Active reviews and unresolved planning decisions still pause approval.

The delivery board records outstanding conditions at kickoff. Starting a sprint grants no permission to push, merge, deploy or run restricted work. Confirm each permission separately before the affected work proceeds.
