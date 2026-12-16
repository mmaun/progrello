# Sprint communication

Open **Settings → Agent connections** to check each team. Use the existing verified terminal for each role. An account running an older connector must upgrade it in that desktop account. Retain the pairing and check again after reconnection.

- **Verified exchange** means the selected session completed a mailbox round trip. A test can consume a short agent turn. It does not grant any permission.
- **Terminal reply only** means Progrello received a matching read-only response in the paired terminal. Check mailbox permissions before relying on automated work.
- **PO reports progress** means the owner updated the PO directly. The board distinguishes this from observed live activity.
- **Acknowledged** applies to the particular message. It says nothing about whether the work is finished.

For unanswered, eligible PO handoffs, the monitor checks communication health at two minutes and targets a read-only retry at five. At ten minutes it asks the PO for evidence. At fifteen minutes it flags blocked delivery and at thirty it shows an overdue notice in the sprint. These are thresholds while the planner is running. Busy terminals, offline connectors and paused routes can delay delivery. There is no external paging service.

A PO answering an escalation can identify status questions fully answered directly by their owners. This retires those chases while preserving the missing delivery receipt. Partial replies remain visible. Approval notices require their own receipt. Never replay a command just because its receipt is missing.

A decision notification conveys a record only. Local execution uses the separate scoped work policy. Pushes, merges, deployments and environment operations require separate authority. If a terminal requests additional permissions, review the specific request before allowing it.
