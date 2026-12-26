# Backlog refinement

Open **Backlog**, select a team and choose **New idea**. Submitting the form sends a planning request to the team's paired PO and consumes agent allowance. **Portfolio backlog** opens the previous initiatives and hierarchy.

## Navigate the hierarchy

Select an epic to see its features and outstanding stories. Select a feature for just its own priorities and stories. Use the breadcrumb to go up a level or **All backlog** to reset. On phones use **Details** to open the selected parent.

Epics stay in Epic definition and features stay in Feature definition. Green indicates a completed definition. Delivery progress counts finished stories and enablers separately from that approval. A feature with no stories or an epic with no features cannot close automatically.

**Archive** shows completed work. Closing the last outstanding story closes its feature and then its epic if all features are complete. Reopening a story on the delivery board or adding another child restores the relevant parents. Open follow-ups remain independent. Counts refresh from the linked boards without starting agent work.

## How to progress

1. Review the PO's interpretation and possible matches. If the idea overlaps existing work, explain what distinguishes it.
2. Approve the result and drag the ticket to Strategic alignment, or open it and choose **Move**. Each move starts the next review. **Strategy & OKRs** stores a versioned portfolio-wide planning reference, initially taken from the portfolio. Editing this reference does not rewrite the source strategy.
3. Check the assessment and move to Epic definition. Read the business case, scope, MVP, risks and KPIs. Approving the epic records a planning decision only.
4. Move the epic to Feature definition. Approving the breakdown queues scoring for each feature. For an older approved initiative with provisional scores, open a feature and choose **Start prioritisation** once. Progrello keeps the original story IDs and skips assigned, completed and already reviewed work.
5. After a validated score, Progrello queues team refinement automatically. Each request uses your paired sessions and their allowance. **Why this priority?** shows the scoring evidence.
6. Contributors review the feature. The PO writes user stories with a role, capability and benefit, and observable Given / When / Then criteria. Technical enablers describe the intended outcome.
7. Each story advances independently. Its owner and team estimate the work. The PO reconciles estimates and records assumptions, hours, complexity and indicative cost.
8. **Security, risk & governance** checks the written story and acceptance criteria against recorded planning decisions. Only critical (P0) or high (P1) defects in the wording block this review. Each finding must quote the affected text, explain its impact and suggest a correction. P2 and lower findings do not hold up planning. Trials, proof of implementation and permissions for delivery belong to later steps. **Board settings → Security** selects the independent reviewer. Without a designated specialist the planner can use independent QA or architecture. A missing or invalid review does not count as clearance. Open **Needs attention** to discuss corrections or review a planning choice. Approval here never authorises a build, spending, access, a push, a merge or a deployment.
9. The PO checks the parent scope, estimates, dependencies and testability. Progrello validates supporting records and configured criteria. The progress bar tracks review stages and replies, not elapsed time. Automatic checks are recorded separately from founder decisions.
10. Cleared stories appear under **Ready for delivery**. Choose **Send to Kanban** or **Assign to sprint**. Only unassigned stories appear here. Assigning to a sprint saves a draft for planning. Refinement cannot start delivery or authorise spending, pushes, merges or deployment.

## How Progrello recommends work

WSJF divides the sum of business value, time criticality and risk reduction or opportunity by job size. Scores use 1, 2, 3, 5, 8, 13 and 20. When effort is recorded, the planner rounds up to the next size on that scale at eight hours per point, capped at 20. A feature uses the total of its remaining stories when all estimates are available. This is a sizing convention independent of daily session capacity.

- **PO** identifies a supplied assessment. New scoring requests include the team's strategy. An assessment made under an older strategy is flagged for review.
- **Provisional** means the economic inputs are incomplete. The local estimate maps High, Medium and Low to 8, 5 and 3. A shared strategy term can raise value by one step. Urgency defaults to 3. Risk reduction defaults to 3, rising to 5 for possible links or 8 for known dependencies, enablers or recorded risks. Unknown size defaults to 5. These assumptions are visible on the card.
- **Founder** identifies a manual adjustment. Choose **Adjust priority** and enter a reason. **Restore automatic** records a separate change. Both actions preserve the previous values and leave permissions unchanged.

Pickup order combines 60% story score and 40% feature score. Stories without a scored parent use their own score. A prerequisite can inherit the urgency of dependent work. Exact IDs or unique complete titles, separated by semicolons, establish dependencies. Open prerequisites and dependency loops prevent pickup. Shorthand suggestions inform the ordering and go to the PO for verification. They cannot clear a hold or establish readiness.

The board recalculates from saved records on refresh, planning and pickup. It keeps completed work in history and respects existing assignments. Kanban checks the highest-ranked eligible ticket with available capacity, respecting a manual first choice. Priority changes never start sprint planning, override a decision, interrupt work or authorise a release.

## Security review limit

Progrello counts each completed team review once, when the PO consolidates the findings. A retry, discussion or individual reviewer reply does not count as another round. A clean review advances immediately. After three completed reviews, the planner stops requesting more. Existing reviews count towards the limit.

If a P0 or P1 remains, open the story to inspect the findings. **Override → Definition of Ready** requires a reason and explicit confirmation. The override applies only to that story and its reviewed version. Progrello retains the findings and your reason in the history. Readiness checks, delivery assignment and operational approvals remain separate.

## Controls and recovery

- Only the selected team's configured, verified sessions receive requests. The planner uses the existing planning transport. Refinement never performs engineering work or grants operational authority.
- Each ticket has a stage, an execution status and an activity history. The programme overview shows team counts. The header links to tickets needing attention. Use **Scope & traceability** to inspect the parent chain.
- The planner stores the board and historical decisions locally in data/refinement.json. Include it in private backups. A restart during delivery blocks an uncertain attempt. Check the original terminal before retrying.
- Duplicate suggestions use up to 60 relevant existing titles. WSJF context includes up to 30 competing feature summaries. A long request may reduce the supplied catalogue further. A suggested match requires human judgement.
- Additional criteria are assessed by the agent and checked for a positive result with evidence. The planner independently enforces sequence, acknowledgement of results, mandatory fields, readiness flags and outstanding remediation.

### Existing tickets

The board reads existing portfolio and initiative records alongside sprint, delivery Kanban and follow-up records. Linked cards show their original status. Filter by type or search by title, parent, ID or status. Select a linked ticket to open its source for changes. A matching sprint or delivery card overrides older backlog information, using the original ticket ID. Completed records stay in delivery history and are hidden from refinement. Open follow-ups remain visible. Only individual eligible stories can be sent to Kanban.

For records without a saved refinement stage, the board infers the column from the available evidence. Open follow-ups appear in the inbox, unrefined stories under team refinement, and deferred sprint stories under readiness for reassessment. These placements do not grant approval, dispatch agents or copy tickets into the work queue.

## Automatic planning recovery (V4.2)

The existing planner checks the queue on changes and scheduled retries. Pausing the team's queue stops new recovery work. Recovery uses the current team's planning connection, with no separate model or paid service. Normal PO and contributor reviews continue to use the configured agent allowance.

- For an oversized packet, keep the original ticket, checks and figures. Omit secondary background and, only if necessary, mark excerpts from estimate comments. Full replies stay in the history. If mandatory context still cannot fit, stop.
- For an incomplete response or interrupted planner, check the original request ID, member and payload before retrieving a saved answer. Never resend an uncertain assignment automatically. Trim stray spaces in estimation field names and reject ambiguous duplicates.
- At readiness, compare reported gaps with the team's backlog. Show matching ticket IDs and recorded owners to the PO. A possible match does not clear a dependency. Allow one additional reconciliation per readiness pass when new ownership evidence appears after consultation. Give queued dependencies priority without rewriting WSJF scores.
- Record the result in ticket history. The memory page shows recovery outcomes when learning is enabled. Technical holds stay with the team. Founder decisions remain separate.

Recovery cannot grant permissions, bypass the security review limit, change scope or dispatch ready stories to delivery.
