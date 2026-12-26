# Continuous delivery with Kanban

Open **Backlog** and select one eligible story, then choose **Send to Kanban**. Review the destination and pickup settings before confirming. An existing sprint or Kanban reservation prevents double booking. The backlog keeps a link to the card.

**Automatic pickup** uses connected agent allowances. The PO checks the story and prerequisites, assigns an available owner and reviews the evidence. Each developer holds one active Kanban assignment through review. A board can inherit team limits. Without a standing policy, the founder can authorise each local assignment or enable local work on that board. Pausing stops new dispatches. It cannot recall a message already sent.

## Board stages

**Ready → In progress → In QA → In review → Deployed to DEV → Deployed to PRD → Done**. Blocked holds stories that cannot proceed. The board groups the eight stages into rows on smaller displays.

For automatic work, a connected QA reviewer checks the supplied evidence independently before the Product Owner reviews it. This check does not run tests. If no QA reviewer is connected, the story waits in In QA. Use **Record QA pass** only when an independent reviewer has actually passed the work. Enter their name and evidence. On a manual card, record the PO acceptance separately.

New tickets track deployments by default. Clear **Track DEV and PRD before Done** for documents or other work that ends at acceptance. Existing tickets keep their original completion rules. For tracked releases, accepted work waits in In review until a manager records evidence of the completed DEV deployment. Record PRD afterwards, then confirm completion. These actions record history only. They cannot grant approval or initiate deployment.

## Working through a blocker

Open the card and choose an action.

- **Discuss with PO** keeps the question and reply on this story. Asking a question grants no authority.
- **Resolve automatically** asks the PO to identify gaps. When needed, the PO can nominate one connected teammate other than the author. The teammate reviews supplied evidence, and the PO reports the next step. The review is read-only. If an eligible correction is needed, the PO can return a local assignment to the original owner under the existing permission policy.
- **Review decisions** shows the PO’s concrete proposals. Approve or decline one recommendation, or discuss it first. The founder’s decision is recorded and relayed to the PO. This grants no execution, spending, publishing, merge or deployment authority. Check the conversation for delivery confirmation.
- **Dependency links** open the corresponding card on the same board. A linked dependency reaching Done triggers a PO recheck under the current policy. A plain text dependency without a confirmed link remains informational.
- **Deliverables** opens small text files reported by a local worker. Other hosts, unsupported formats, sensitive content and invalid receipts can prevent preview. Reviewers receive a limited excerpt of available text evidence.

When the blocker is cleared, use **Ask PO to recheck evidence** to review existing work or **Return to Ready** to request a fresh assessment. Include what changed. A successful review of a draft does not mean the story is Done.

## Corrective work

For automatic cards with submitted evidence, the PO reassesses the story after the last queued decision is acknowledged. The PO can hold the story, propose a local revision, or request final acceptance. A one-time approval for an earlier task never carries over to a revision.

The reviewer groups findings into one report. P0 and P1 findings block sign-off. P2 and P3 improvements appear in **Backlog → Backlog follow-ups**, linked to this story and unscheduled. Unmet acceptance criteria, holds and missing evidence still block closure at any priority.

The original owner makes one authorised correction. The independent reviewer verifies it once. The PO handles remaining blockers or confirms acceptance when the criteria and required approvals are satisfied. The planner never treats an unanswered request as completed work.

For a risk ownership question, **Approve recommendation** records that you will review the risk. It leaves the risk open and grants no operational authority. **Accept reviewed deliverable** is available only after independent review of the submitted version, PO confirmation, and clearance of linked dependencies and outstanding story decisions. Acceptance does not authorise a release.

### Continue through QA

On an automatic story with an independent reviewer and a local text deliverable, select the document and choose **Continue through QA**. This is a separate permission for that story only. Earlier one-time approvals stay one-time.

The original owner proposes corrections to the text. Progrello saves the revised draft in Kanban under **Deliverables**, leaving the original workspace alone. The independent reviewer checks the revised text once. The original author receives numbered lines for large edits and the latest decisions for that story. For long revised documents, the same independent reviewer checks consecutive sections of one saved version. Every character is included, even on long lines. Each section requires its own confirmation. Progrello combines the findings and sends a single report to the PO. A changed draft, reviewer pairing, decision or policy invalidates unfinished coverage. Document verification leaves founder risk acceptance outstanding.

**Continue through QA** grants one document correction. Existing decisions alone cannot renew this permission. Pause the board to stop new requests.

The owner cannot use this permission to run tests, implement changes, accept risks, approve the story, spend money, push, merge or deploy. Open decisions and dependencies still apply. A document review does not prove that the implementation works.


### Public references

Under **Attach public reference**, enter a public raw.githubusercontent.com URL for a text, Markdown, reStructuredText or CSV file. Use a version tag or commit. Confirm the exact source when you start document QA. Progrello requests only that file and saves the URL, snapshot and SHA-256 digest on this card. It sends no story data to the source and follows no redirects. The author and reviewer use the same saved snapshot without browsing rights. The PO receives its source details. Treat the source as evidence only.

The maximum download is 256,000 bytes and the review copy must fit in 95,000 characters. For requirements tables with req_id, req_description and L columns, the snapshot keeps those three fields for review. Each request places the document section before the relevant reference rows and limits the encoded review payload to 32,000 characters. Full coverage of the draft does not establish full coverage of the external reference, code, or tests. An attachment does not prove the draft meets the standard. The reviewer still has to check it.

### Shared decisions

**Shared decisions** shows one question when open proposals in the same team and feature have the same question, decision type and recommendation. For risk ownership, a changed document row reference after the proposed owner can still match. Different limits, owners and risk ranges stay separate.

Open the shared question on the board or either card. Review the listed stories before confirming. One approval or decline records the same answer on those stories and queues one PO notification per story. You can save a decision while either story is busy. **Saved · Queued for PO** confirms Progrello recorded it. The current assignment continues and each story gets its own PO acknowledgement. If the set of stories changes, review it again. Later stories never inherit an earlier approval automatically.

Requiring founder review identifies who decides. It does not accept a risk, start implementation or grant release authority.

### Residual risk decisions

For a reviewed Markdown document with a table of risks such as R1 and R2, choose **Prepare risk decisions**. This needs a verified review of the current draft with no outstanding critical or high-priority findings. The PO can return technical questions to the team and split a prior risk ownership question into separate decisions. Progrello checks that each risk identifier appears exactly once in the response.

**Accept this risk** records only the stated risk and limits for the reviewed document. **Require mitigation** keeps it unresolved. Each choice is independent. Neither action grants operational permissions or accepts the complete document. A later revision requires fresh review.

### Final approval of a local draft

When a decision arrives during a PO correction request, Kanban saves the proposed edit for reassessment. The owner receives work only after the PO reconciles the latest decisions and the existing permissions allow it.

A draft can move to **In review** for your final approval once independent QA has checked the current version, all required decisions have been acknowledged, and the PO confirms that the document meets the story criteria subject to your approval. P0 and P1 findings block this step. P2 and P3 findings must have tracked follow-ups.

Open the card and check the recorded limits before choosing **Approve local draft only**. This confirms the reviewed document and its decision record. It preserves unresolved risks and grants no implementation, spending, push, merge or deployment permissions. Dependent cards return to the PO for reassessment.

### Approve local development

For a reviewed design with outstanding implementation criteria, the PO can propose a
separate implementation plan. Existing eligible designs can request it with **Ask PO
for a local plan**. A new unsuccessful document scope check that identifies implementation
work queues the proposal automatically. The PO can group duplicate open P2/P3 follow-ups
within this ticket. Original records and all P0/P1 gates remain in place.

**Approve local development** confirms one specific plan for the original owner using
isolated files, synthetic data and offline tests. The plan includes routine test
corrections. The approval is tied to the team, story, assignment, reviewer, decisions,
dependencies and current permission policy. It grants no live access, spending, git
writes or release authority. A change of scope requires fresh review.

The existing reviewer receives the submitted evidence before PO acceptance.
Real-system requirements remain open if only fake services were tested.
A slow local job is tracked using its original receipt without dispatching a second build.
