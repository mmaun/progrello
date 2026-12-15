# How Progrello is governed

Progrello is an MIT-licensed project for local portfolio and sprint planning. Anyone can use it, fork it, report a bug, propose a feature, review a change or submit a pull request.

## Who decides

[@mmaun](https://github.com/mmaun) is the initial maintainer, repository administrator and release owner. Only the maintainer can merge changes, publish releases or grant repository access. CODEOWNERS routes reviews to the maintainer. Contributors keep copyright in their contributions and license them under MIT.

## Decisions and review

* Small fixes can start as pull requests. For significant product changes, data migrations or new agent capabilities, open an issue describing the problem, alternatives, privacy implications and rollback plan before implementation.
* Discuss proposals in public. The maintainer records the outcome and rationale in the issue or pull request. If a decision misses evidence, ask for reconsideration on that thread.
* Changes to main go through pull requests with passing required checks and resolved review conversations. The maintainer reviews external contributions. While there is one maintainer, the maintainer can merge their own pull requests after checks. An independent review is encouraged for changes to permissions and data handling.
* Never use a contributor's branch with real accounts, keys or production data. Workflow changes, connector trust, execution rights and the release process need explicit maintainer scrutiny. Automation cannot approve or merge changes.
* Report vulnerabilities privately under [Security](SECURITY.md). Keep sensitive details out of public discussions.

## Maintainers and releases

A regular contributor can be nominated in an issue with examples of reviews and accepted work. The current maintainer confirms consent, scope and access through a governance pull request before granting privileges. Remove access on departure or immediately if compromised. Update this document and CODEOWNERS whenever responsibility changes. Require an independent approving review before extending merge rights to another maintainer.

Release from a checked main commit. Tag versions as vMAJOR.MINOR.PATCH, document breaking changes and publish source, checksums and release notes. During the 0.x preview, back up local data before upgrades. Security fixes target the latest release. See [release checklist](docs/RELEASING.md).

Propose changes to these rules through an issue and a pull request. The [code of conduct](CODE_OF_CONDUCT.md) applies in all project spaces.
