# Review recovery

A verified response and a passing review are separate events. A completed review can still
leave the original acceptance criteria unmet.

## What the board does

- Independent review of a long draft uses consecutive sections. Each receipt identifies
  the revision, decisions, policy, reviewer and section. The next request resumes at the
  first missing section. Only a complete set of affirmative section results establishes
  a positive aggregate result. The highest priority for repeated findings wins.
- A positive PO scope check cannot override explicit unmet QA criteria on the same revision.
  P0 and P1 findings block sign-off. P2 and P3 findings go to the backlog. No finding grants
  permission to implement, accept risk or release anything.
- The card shows review progress, the reviewer, outstanding criteria and findings.
  A verified review held for team follow-up stays on the board. Open founder choices
  and permission gates still appear separately.
- The risk parser distinguishes revocation or other Given/When/Then scenario tables
  from risk tables. Duplicate or ambiguous risk IDs still prevent final presentation.
- A busy review session before delivery gets progressively less frequent retries,
  up to five minutes apart. Other cards and decisions can proceed. An ambiguous send
  or a failed identity check never triggers blind execution.

## Storage and recovery

The local planner writes Kanban peer and quality replies to private files under
the data directory in `.review-receipts` before applying them. Include this folder
in protected backups. It contains submitted evidence and is retained locally.
An interrupted job can resume from its own saved response after identity, policy and
scope checks. The planner applies a review to a copy before committing the result.
Original receipts stay available when validation fails.

For legacy length errors the planner looks for completed local relay records matching
the exact team, board, story, reviewer, assignment digest, document part, receipt and
current policy. It uses the newest matching response. Old drafts, changed pairings,
paused boards, manual holds and mismatched receipts are ineligible. An unverifiable
response requires investigation. Never edit receipt files or create an approval to
clear a delivery error.

## Size and access boundaries

Narrative text and findings in Sprint, Kanban, portfolio conversations, programme
coordination and backlog refinement use shared validation. Long findings are preserved.
The validator checks encoded size with a 2 MiB safety budget. The relay can impose a
smaller limit before parsing. Review sections use encoded JSON size so non-ASCII
text and single-line documents can be split without losing characters.

Short presentation previews, controlled fields such as IDs, execution instructions,
approval choices and user inputs retain separate constraints. Refinement still
limits the number of generated children and trims optional catalogue context.
A request whose mandatory context cannot fit must be split or reviewed separately.
The local receipt replay described above applies to Kanban QA, not arbitrary
execution, approval or release messages.
