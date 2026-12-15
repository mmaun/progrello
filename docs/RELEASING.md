# Release checklist

1. Review the changes and migration impact since the last tag. Check that main passed the required workflows. Confirm the intended version and commit.
2. From a clean checkout of that commit, run the [contributor checks](../CONTRIBUTING.md). Review all tracked paths for sensitive data, including images. Keep private workspaces separate.
3. Tag the checked commit. Build from that tag with `git archive --prefix=progrello/ --format=zip -o progrello.zip HEAD`. Use `shasum -a 256 progrello.zip > SHA256SUMS` or an equivalent SHA-256 tool.
4. Extract the archive into an empty directory, start the demo and check the browser and a story. Never package your working directory.
5. Publish GitHub release notes, the ZIP and SHA256SUMS. Document known limitations and any upgrade steps. Download the public file and verify its checksum and startup.
6. If a release is broken, identify the affected version and publish a corrected version. Do not silently move version tags. Follow the [security policy](../SECURITY.md) for sensitive problems.
