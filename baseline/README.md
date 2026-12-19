# Environment baseline

This folder defines the baseline that one system applies to all repos.
Each repo owns its own env values. This folder owns the system.

## Files

- `templates/mise.toml`: exact tool versions for the repo. Copy it to the repo root.
- `templates/rust-toolchain.toml`: Rust toolchain pin, with rustfmt and clippy. Copied for `--lang rust`.
- `templates/.python-version`: Python pin. Copied for `--lang python`.
- `templates/dependabot.yml`: Dependabot config. Copy it to `.github/dependabot.yml`. It adds a cargo or pip block per `--lang`.
- `templates/settings.yml`: branch protection for `main` and security switches. Copy it to `.github/settings.yml`.
- `templates/pull_request_template.md`: PR body template. Copy it to `.github/pull_request_template.md`. Agents fill it for each PR.
- `workflows/*.yml`: caller workflows. Each calls one reusable workflow from this repo, pinned by commit sha.
- `scripts/adopt.py`: opens one adoption PR in a target repo.
- `scripts/status.py`: prints one status row per registered repo.
- `scripts/check_versions.py`: fails when a caller workflow pins a tool to a version other than `mise.toml`.
- `projects.toml`: registry of repos. One entry for each repo.
- `hooks/`: local pre-commit and pre-push checks, and the `local/checks` status. See `hooks/README.md`.

The reusable workflows live in `.github/workflows/reusable-*.yml`. GitHub calls a workflow from another repo only from that folder.

- `reusable-secrets.yml`: gitleaks and trufflehog. Gitleaks reads its version from the caller's `mise.toml`. Trufflehog reports verified and unknown results.
- `reusable-dependency-review.yml`: fails a pull request that adds a high severity advisory.
- `reusable-scorecard.yml`: OpenSSF Scorecard. Uploads SARIF to the Security tab.
- `reusable-drift.yml`: installs the mise tools, runs actionlint, fails on any action without a sha pin, and runs `check_versions.py`.
- `reusable-pr-body.yml`: runs ste-lint on the PR body. Fails on a hard finding or a local path. The caller template is `workflows/pr-body.yml`.
- `reusable-review-gate.yml`: runs `agent-review-gate/scripts/gate.py --roles-only` on one PR and posts the result as the `review-gate` commit status on the PR head. That status is the required context. The caller template is `workflows/review-gate.yml`, triggered by `pull_request` and `issue_comment` only.

The merge rule is `gate.py <pr> ... && gh pr merge`. Private repos on the free plan have no branch protection, so the orchestrator checks the gate before it merges.

## Languages

`adopt.py owner/repo --lang rust,python` picks the language files. The values are `rust` and `python`.
An empty `--lang` copies no language files. Any other value stops the script with exit code 2.

The dry run lists the files that a real run would add. A file that already exists in the target repo is skipped at run time. The dry run can therefore list more files than a real run adds.

## Versions

Tool versions come from the caller repo's `mise.toml`. The reusable workflows never set their own tool versions.
`reusable-drift.yml` fails when a caller workflow sets `GITLEAKS_VERSION` (or another `<TOOL>_VERSION`), or a `version:` input of a tool action, to a value that differs from `mise.toml`.

## Settings

The Settings app applies `.github/settings.yml` on every push to `main`.
`status.py` reports drift on demand. Its `settings` column compares the live required checks, `allow_force_pushes`, and `allow_deletions` with `settings.yml`. It prints `ok`, `drift: <field>`, or `n/a`.
The drift workflow does not compare settings. Its token cannot read branch protection.

## How a repo adopts the baseline

1. Add the repo to `projects.toml` in a PR.
2. Run `python3 baseline/scripts/adopt.py owner/repo --lang rust,python --dry-run` to list the files.
3. Run `python3 baseline/scripts/adopt.py owner/repo --lang rust,python`. It opens one PR on branch `chore/adopt-baseline`.
4. Review and merge that PR in the target repo. The script never pushes to `main`.

## How an agent fills a PR body

`cp .github/pull_request_template.md "$F"`, fill it, then `gh pr create --body-file "$F"`.
`gh` does not apply the template when `--body` or `--body-file` is given.

Existing files in the target repo are not overwritten. Resolve them by hand.

## How a pin moves

- An action or tool pin moves through a Dependabot PR. Review it and merge it.
- A factory pin moves with `features/pin-release/pin_drift.py`. The release workflow runs it for each repo in `projects.toml` that runs a release. See its [README](../features/pin-release/README.md).
- A reviewed PR can also change a pin in this repo. Callers pick up the new sha in their next adoption PR or Dependabot PR.
- Callers pin the reusable workflows to a full commit sha, not a tag. A tag can move. The sha is the reviewed version. The tag can stay in a comment.
- Never move a pin to a branch name or a tag alone. Use the full commit sha and keep the tag in a comment.

## Checks

- Unit tests: `python3 -m unittest discover baseline/scripts/tests`. `status.py` needs PyYAML (`pip install pyyaml`).
- Workflow lint: `actionlint -ignore 'property "workflow_sha" is not defined' .github/workflows/*.yml baseline/workflows/*.yml`. The ignore covers `job.workflow_sha`, which this actionlint version does not know.
- Writing check: `python3 ~/.hermes/skills/creative/asd-ste100/scripts/ste-lint.py baseline/README.md`
