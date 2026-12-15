# Security

## Report privately

[Report a vulnerability](https://github.com/mmaun/progrello/security/advisories/new) to the maintainer. Include the affected version, operating system, impact and minimal reproduction using fictional data. Do not publish exploit details or send secrets, private links, agent transcripts or customer records. The maintainer will assess the issue privately, coordinate a fix and publish an advisory when appropriate. The latest published release receives security fixes.

## Run safely

* Progrello is a single-user local application. Keep it on loopback. Do not expose the server through a proxy, tunnel or shared network.
* The browser launch URL, cookies, bot invitations and local configuration grant access. Treat them as credentials. Protect the whole workspace and its backups. The generated HTML embeds portfolio data.
* Use a fresh copy for the demo. Never attach trusted accounts to unreviewed forks. Do not run downloaded agent installers unless you have reviewed their permissions and configuration.
* The quick start keeps agent dispatch and the scheduler off. Optional integrations may read local files, contact a model or use paid services when configured. Dictation depends on the browser and its speech service.
* A decision recorded in the dashboard does not grant release authority. Keep approval for publishing, merges and environment changes outside the local worker.
* If you shared a private URL, stop the demo and restart it. Revoke exposed bot invitations and rotate any compromised credentials at their source. Removing a file from Git does not revoke a leaked credential.
