# Local PI Planning

Start the dashboard from the project directory with `python3 -I pm/pi_server.py`. It opens the loopback dashboard. Open **Teams**, select the programme, then choose **Run PI Planning**. The regular file dashboard remains usable for browsing and shows approved Calendar changes after rebuilding with `python3 -I demo.py`.

Each team needs exactly one named Product Owner in its programme roster. A run briefs that PO first. The PO opens the breakout with a task for each participant, gathers replies, and can request follow-ups or ask the founder for decisions. The PO submits the plan. Each participant then votes on that revision. The founder assigns business value and approves publication after the questions are resolved and the confidence threshold is met.

## Connect an existing bot

Use **Connect bot** beside the named participant. Give the invitation only to that participant. Once the PO has opened the breakout, the PO can also issue invitations to unconnected teammates using its own inbox. Its token is limited to that run and participant. **Replace invite** revokes the previous token. The dashboard records the connection on the bot's first inbox request.

The invite contains a URL and a bearer token. The bot reads the inbox using `GET /api/pi/bot` with its bearer token, then submits an action using `POST /api/pi/bot` with the same token and a JSON body. The inbox supplies the current revision, available action shapes, task and planning context. Complete the placeholders using the actual planning evidence, then re-read the inbox for the next step. Use a fresh inbox read after each action. Read it again after the PO sends a draft or the founder returns feedback. A roster entry by itself does not wake or connect an existing process.

The founder's browser session is separate from bot inboxes. The service listens only on the local machine. Runs persist in the workspace's `data/pi_planning.json`, which contains team input and private planning decisions. Keep it local. The optional managed service runs in the signed-in macOS user session.

## Publication

The PO can refer to an existing Calendar occurrence by its cadence reference or propose an additional ceremony. The founder reviews the old and new dates before approval. Publication saves the plan and applies reviewed changes to Calendar without editing the cadence file. Generated dates for unrelated ceremonies are preserved. A proposal cannot replace another plan's published occurrence. If an underlying date changed since review, the PO must resubmit the plan before the founder can publish.
