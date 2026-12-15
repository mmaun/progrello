# Contributing to Progrello

A good first contribution is a small reproducible bug fix, a new fictional example or a clearer step in the setup guide. Browse [starter issues](https://github.com/mmaun/progrello/labels/good%20first%20issue) or [open an issue](https://github.com/mmaun/progrello/issues/new/choose). Please read the [code of conduct](CODE_OF_CONDUCT.md) and [governance](GOVERNANCE.md).

## Set up a fork

Fork the repository on GitHub. Replace YOUR-USERNAME with your GitHub handle.

```sh
git clone https://github.com/YOUR-USERNAME/progrello.git
cd progrello
git switch -c fix/short-description
python3 -I start.py
```

Use Python 3.11 or later and Node.js 22 for JavaScript checks. Press Ctrl+C to stop the demo. Work in a fresh copy with fictional data and no connected agents.

## Where to make changes

| Area | Start here |
| --- | --- |
| Demo data and launcher | `demo.py`, `start.py` |
| Dashboard and navigation | `pm/portfolio.tpl.html`, `pm/portfolio.css`, `pm/build.py` |
| Sprint board and chat | `pm/sprints.py`, `pm/sprints.js`, `pm/sprints.css` |
| Decision history and permissions | `pm/decision_sync.py`, `pm/po_decisions.py`, `pm/authority.py` |
| Server and agent delivery | `pm/pi_server.py`, `pm/po_monitor.py`, `pm/estimate_worker.py` |

The launcher regenerates the dashboard. Edit source templates and rebuild by running the launcher again. It preserves the existing portfolio. To test a new demo seed, use a fresh checkout.

## Submit a change

1. Keep the change focused and include a regression test. Cover missing evidence and team boundaries for planning changes. For UI work, check desktop and narrow layouts.
2. Run the commands below from the repository root. The smoke test uses a temporary folder and a loopback port.
3. Stage specific files, run the release check and inspect the staged diff. Exclude generated dashboards, credentials, logs, agent receipts, private conversations and real project data.
4. Push the branch to your fork and open a pull request against `mmaun/progrello:main`. Link the issue, explain the user impact and list the checks you ran. Review any AI-assisted work yourself.

```sh
python3 -I tools/smoke.py
python3 -I -m unittest discover -s pm
for test in pm/test_*.js; do node "$test" || exit 1; done
python3 -I tools/check_release.py
git diff --cached --check
```

Contributions are accepted under the [MIT licence](LICENSE). Submit only work you have the right to share. For vulnerabilities use [private reporting](SECURITY.md).
